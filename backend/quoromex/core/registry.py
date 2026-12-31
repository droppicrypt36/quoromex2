"""The configurable model registry.

Models are registered under a stable identifier and a version. Nothing in the
platform constructs a model by importing a class directly: the API, the tests
and the frontend all resolve models through this registry, so a model's
identity is one thing and is recorded with every run.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from ..biosim.engine import QuorumSimulationEngine


class ModelNotFound(KeyError):
    """Raised when a model id or version is not registered."""


class ModelAlreadyRegistered(ValueError):
    """Raised on an attempt to overwrite an existing model version."""


@dataclass(frozen=True, slots=True)
class RegisteredModel:
    model_id: str
    version: str
    title: str
    summary: str
    factory: Callable[[], QuorumSimulationEngine]
    tags: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        return f"{self.model_id}@{self.version}"

    def build(self) -> QuorumSimulationEngine:
        return self.factory()

    def to_dict(self, include_schema: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model_id": self.model_id,
            "version": self.version,
            "title": self.title,
            "summary": self.summary,
            "tags": list(self.tags),
        }
        if include_schema:
            payload.update(self.build().describe())
        return payload


class ModelRegistry:
    """An in-process registry of model versions."""

    def __init__(self) -> None:
        self._models: dict[tuple[str, str], RegisteredModel] = {}
        self._latest: dict[str, str] = {}

    def register(
        self,
        model_id: str,
        version: str,
        title: str,
        summary: str,
        factory: Callable[[], QuorumSimulationEngine],
        tags: tuple[str, ...] = (),
        set_latest: bool = True,
    ) -> RegisteredModel:
        key = (model_id, version)
        if key in self._models:
            raise ModelAlreadyRegistered(
                f"{model_id}@{version} is already registered; bump the version "
                "rather than redefining a published model"
            )
        model = RegisteredModel(
            model_id=model_id,
            version=version,
            title=title,
            summary=summary,
            factory=factory,
            tags=tags,
        )
        self._models[key] = model
        if set_latest or model_id not in self._latest:
            self._latest[model_id] = version
        return model

    def get(self, model_id: str, version: str | None = None) -> RegisteredModel:
        if version is None:
            if model_id not in self._latest:
                raise ModelNotFound(
                    f"no model registered under {model_id!r}; "
                    f"available: {sorted(self._latest)}"
                )
            version = self._latest[model_id]
        try:
            return self._models[(model_id, version)]
        except KeyError:
            raise ModelNotFound(f"{model_id}@{version} is not registered") from None

    def build(self, model_id: str, version: str | None = None) -> QuorumSimulationEngine:
        return self.get(model_id, version).build()

    def versions(self, model_id: str) -> list[str]:
        return sorted(v for (m, v) in self._models if m == model_id)

    def __iter__(self) -> Iterator[RegisteredModel]:
        return iter(self._models.values())

    def __len__(self) -> int:
        return len(self._models)

    def list_models(self) -> list[dict[str, Any]]:
        latest = []
        for model_id, version in sorted(self._latest.items()):
            model = self._models[(model_id, version)]
            payload = model.to_dict()
            payload["versions"] = self.versions(model_id)
            payload["is_latest"] = True
            latest.append(payload)
        return latest


#: The process-wide registry. Populated by ``quoromex.biosim.catalog``.
registry = ModelRegistry()


__all__ = [
    "ModelRegistry",
    "RegisteredModel",
    "ModelNotFound",
    "ModelAlreadyRegistered",
    "registry",
]
