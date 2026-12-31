"""Molecular interaction analysis: an extensible interface, honestly empty.

Docking and binding-free-energy engines (AutoDock Vina, OpenMM) are optional
research integrations. This module defines the interface they plug into and the
record their output takes, and it refuses to produce a number when no engine is
configured.

The rule the whole platform is built around applies most sharply here: a docking
score is a scoring-function value, not a binding affinity. The record type makes
that distinction structural rather than a matter of remembering to mention it.
"""

from __future__ import annotations

import datetime as _dt
import uuid
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..core.provenance import EvidenceLevel


class InteractionMethod(str, Enum):
    DOCKING = "docking"
    MD_SIMULATION = "md_simulation"
    PHARMACOPHORE = "pharmacophore"
    ML_PREDICTION = "ml_prediction"
    EXPERIMENTAL_ASSAY = "experimental_assay"


class EngineUnavailable(RuntimeError):
    """Raised when the requested interaction engine is not configured."""


class InteractionAnalysis(BaseModel):
    """The result of one interaction analysis, with its interpretation bound in."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    compound_id: uuid.UUID
    protein_id: uuid.UUID
    method: InteractionMethod
    engine: str
    engine_version: str | None = None

    score: float | None = Field(
        default=None,
        description=(
            "Raw engine score in the engine's own units. For docking this is a "
            "scoring-function value, NOT a measured binding affinity."
        ),
    )
    score_units: str | None = None
    uncertainty: float | None = Field(
        default=None, description="Engine-reported or replicate-derived spread."
    )
    replicates: int | None = Field(default=None, ge=1)
    parameters: dict[str, Any] = Field(default_factory=dict)
    evidence_level: EvidenceLevel = EvidenceLevel.PREDICTED
    computed_at: _dt.datetime = Field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc)
    )
    notes: str | None = None

    @property
    def is_experimental(self) -> bool:
        return self.method is InteractionMethod.EXPERIMENTAL_ASSAY

    def interpretation(self) -> str:
        if self.evidence_level is EvidenceLevel.EXPERIMENTAL:
            return (
                "Experimentally measured. Usable as evidence for a quantitative "
                "biological claim if the assay is documented."
            )
        return (
            "Computational prediction. It ranks hypotheses for further study and "
            "is not evidence of binding, potency or biological effect."
        )

    def to_dict(self) -> dict[str, Any]:
        payload = self.model_dump(mode="json")
        payload["interpretation"] = self.interpretation()
        return payload


class InteractionEngine(ABC):
    """Interface for a docking or simulation engine integration."""

    name: str = "abstract"
    method: InteractionMethod = InteractionMethod.DOCKING

    @property
    @abstractmethod
    def available(self) -> bool: ...

    @property
    def version(self) -> str | None:
        return None

    @abstractmethod
    def analyse(
        self,
        compound_id: uuid.UUID,
        protein_id: uuid.UUID,
        ligand_smiles: str,
        receptor_reference: str,
        **options: Any,
    ) -> InteractionAnalysis: ...

    @abstractmethod
    def configuration_requirements(self) -> dict[str, str]:
        """What an operator must provide to enable this engine."""


class AutoDockVinaEngine(InteractionEngine):
    """AutoDock Vina integration point.

    The interface and its configuration contract are defined; the execution
    path is not implemented. Calling :meth:`analyse` raises rather than
    returning a fabricated score.
    """

    name = "autodock_vina"
    method = InteractionMethod.DOCKING

    def __init__(self, binary_path: str | None = None) -> None:
        self.binary_path = binary_path

    @property
    def available(self) -> bool:
        # Deliberately conservative: a configured path alone does not prove a
        # working installation, and the platform must not claim one.
        return False

    def analyse(self, *args: Any, **kwargs: Any) -> InteractionAnalysis:
        raise EngineUnavailable(
            "AutoDock Vina integration is not implemented in this build. "
            "The interface, record schema and configuration contract exist; the "
            "execution path does not. See configuration_requirements()."
        )

    def configuration_requirements(self) -> dict[str, str]:
        return {
            "QUOROMEX_VINA_BINARY": "Absolute path to the vina executable.",
            "receptor_pdbqt": "Prepared receptor structure (PDBQT).",
            "search_box": "Centre (x, y, z) and size (x, y, z) in angstroms.",
            "exhaustiveness": "Search exhaustiveness; report it with every score.",
            "seed": "Random seed, required for reproducible scores.",
        }


class InteractionRegistry:
    """Registry of available interaction engines."""

    def __init__(self) -> None:
        self._engines: dict[str, InteractionEngine] = {}

    def register(self, engine: InteractionEngine) -> None:
        self._engines[engine.name] = engine

    def get(self, name: str) -> InteractionEngine:
        try:
            return self._engines[name]
        except KeyError:
            raise EngineUnavailable(
                f"no interaction engine named {name!r}; "
                f"registered: {sorted(self._engines)}"
            ) from None

    def status(self) -> list[dict[str, Any]]:
        return [
            {
                "name": engine.name,
                "method": engine.method.value,
                "available": engine.available,
                "version": engine.version,
                "implemented": engine.available,
                "configuration_requirements": engine.configuration_requirements(),
            }
            for engine in self._engines.values()
        ]


interaction_registry = InteractionRegistry()
interaction_registry.register(AutoDockVinaEngine())


__all__ = [
    "InteractionAnalysis",
    "InteractionEngine",
    "InteractionMethod",
    "InteractionRegistry",
    "AutoDockVinaEngine",
    "EngineUnavailable",
    "interaction_registry",
]
