"""Parameters, parameter specifications and validated parameter sets."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from ..core import units as u
from ..core.provenance import EvidenceLevel, Provenance, assumed


class ParameterError(ValueError):
    """Raised when a parameter value or declaration is invalid."""


@dataclass(frozen=True, slots=True)
class ParameterSpec:
    """The declaration of a model parameter: name, unit, admissible range.

    A spec is static metadata about the model. It is what lets the platform
    validate a user-supplied value before any integration is attempted.
    """

    name: str
    unit: str
    description: str
    minimum: float | None = 0.0
    maximum: float | None = None
    default: float | None = None
    strictly_positive: bool = False

    def __post_init__(self) -> None:
        u.validate_unit(self.unit)
        if (
            self.minimum is not None
            and self.maximum is not None
            and self.minimum > self.maximum
        ):
            raise ParameterError(
                f"{self.name}: minimum {self.minimum} exceeds maximum {self.maximum}"
            )

    def validate(self, value: float) -> float:
        """Validate ``value`` against this spec, returning it unchanged."""
        try:
            numeric = float(value)
        except (TypeError, ValueError) as exc:
            raise ParameterError(f"{self.name}: not a number: {value!r}") from exc
        if numeric != numeric or numeric in (float("inf"), float("-inf")):
            raise ParameterError(f"{self.name}: value must be finite, got {numeric}")
        if self.strictly_positive and numeric <= 0:
            raise ParameterError(f"{self.name}: must be strictly positive, got {numeric}")
        if self.minimum is not None and numeric < self.minimum:
            raise ParameterError(
                f"{self.name}: {numeric} below minimum {self.minimum} ({self.unit})"
            )
        if self.maximum is not None and numeric > self.maximum:
            raise ParameterError(
                f"{self.name}: {numeric} above maximum {self.maximum} ({self.unit})"
            )
        return numeric

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "unit": self.unit,
            "description": self.description,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "default": self.default,
            "strictly_positive": self.strictly_positive,
            "dimensionless": self.unit == u.DIMENSIONLESS,
        }


@dataclass(frozen=True, slots=True)
class Parameter:
    """A validated parameter value with unit and provenance."""

    spec: ParameterSpec
    value: float
    provenance: Provenance

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", self.spec.validate(self.value))

    @property
    def name(self) -> str:
        return self.spec.name

    @property
    def unit(self) -> str:
        return self.spec.unit

    @property
    def evidence_level(self) -> EvidenceLevel:
        return self.provenance.evidence_level

    def with_value(self, value: float, provenance: Provenance) -> Parameter:
        return replace(self, value=value, provenance=provenance)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "provenance": self.provenance.to_dict(),
        }


class ParameterSet(Mapping[str, Parameter]):
    """An immutable, validated mapping of parameter name to :class:`Parameter`."""

    __slots__ = ("_items",)

    def __init__(self, parameters: Iterable[Parameter]) -> None:
        items: dict[str, Parameter] = {}
        for parameter in parameters:
            if parameter.name in items:
                raise ParameterError(f"duplicate parameter {parameter.name!r}")
            items[parameter.name] = parameter
        self._items = items

    # -- Mapping protocol -------------------------------------------------
    def __getitem__(self, key: str) -> Parameter:
        try:
            return self._items[key]
        except KeyError:
            raise ParameterError(f"unknown parameter {key!r}") from None

    def __iter__(self):
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    # -- Convenience ------------------------------------------------------
    def value(self, key: str) -> float:
        return self[key].value

    def values_dict(self) -> dict[str, float]:
        return {name: p.value for name, p in self._items.items()}

    @property
    def weakest_evidence(self) -> EvidenceLevel:
        """The weakest evidence level present, which bounds any claim made."""
        if not self._items:
            return EvidenceLevel.ASSUMED
        return min((p.evidence_level for p in self._items.values()), key=lambda e: e.rank)

    def supports_quantitative_biological_claim(self) -> bool:
        """True only when every parameter is calibrated or experimental."""
        return all(
            p.evidence_level.supports_quantitative_biological_claim()
            for p in self._items.values()
        )

    def replace_value(
        self, name: str, value: float, provenance: Provenance | None = None
    ) -> ParameterSet:
        """Return a new set with ``name`` set to ``value``.

        Without an explicit provenance the new value is recorded as
        ``ASSUMED``: silently inheriting a calibrated provenance for a value
        nobody calibrated would be a scientific integrity failure.
        """
        current = self[name]
        new_provenance = provenance or assumed(
            source="parameter override",
            notes=f"value overridden from {current.value} to {value}",
        )
        updated = dict(self._items)
        updated[name] = current.with_value(value, new_provenance)
        return ParameterSet(updated.values())

    def to_dict(self) -> dict[str, Any]:
        return {name: p.to_dict() for name, p in self._items.items()}

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        inner = ", ".join(f"{n}={p.value}{'' if p.unit == u.DIMENSIONLESS else ' ' + p.unit}" for n, p in self._items.items())
        return f"ParameterSet({inner})"


def build_parameters(
    specs: Iterable[ParameterSpec],
    values: Mapping[str, float] | None = None,
    provenance: Mapping[str, Provenance] | None = None,
    default_provenance: Provenance | None = None,
) -> ParameterSet:
    """Build a :class:`ParameterSet` from specs, applying defaults and validation.

    Unknown keys in ``values`` are an error: a typo in a parameter name must not
    be silently ignored while the simulation runs with the default.
    """
    specs = list(specs)
    known = {spec.name for spec in specs}
    values = dict(values or {})
    unknown = set(values) - known
    if unknown:
        raise ParameterError(
            "unknown parameter(s): " + ", ".join(sorted(unknown)) + f"; expected one of {sorted(known)}"
        )
    provenance = dict(provenance or {})
    fallback = default_provenance or assumed(
        source="model default",
        notes="declared default value; not an experimentally validated constant",
    )
    parameters: list[Parameter] = []
    for spec in specs:
        if spec.name in values:
            raw = values[spec.name]
            prov = provenance.get(
                spec.name,
                assumed(
                    source="user-supplied simulation input",
                    notes="supplied for an exploratory run; carries no biological claim",
                ),
            )
        else:
            if spec.default is None:
                raise ParameterError(f"{spec.name}: no value supplied and no default declared")
            raw = spec.default
            prov = provenance.get(spec.name, fallback)
        parameters.append(Parameter(spec=spec, value=raw, provenance=prov))
    return ParameterSet(parameters)
