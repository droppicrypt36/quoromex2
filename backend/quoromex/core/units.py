"""Unit declaration and validation for scientific parameters.

QUOROMEX does not implement a full dimensional-analysis system. It implements
something narrower and more important for scientific traceability: every
parameter in the platform MUST carry either an explicit unit string or an
explicit declaration that it is dimensionless. A parameter with no declared
unit is a validation error, not a default.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class UnitError(ValueError):
    """Raised when a unit declaration is missing, malformed or inconsistent."""


DIMENSIONLESS = "dimensionless"

#: Unit strings recognised by the platform. The registry is deliberately small
#: and explicit: adding a unit is a reviewed decision, not an accident.
KNOWN_UNITS: frozenset[str] = frozenset(
    {
        DIMENSIONLESS,
        # time
        "h",
        "min",
        "s",
        # reciprocal time (rates)
        "1/h",
        "1/min",
        "1/s",
        # abstract population / concentration units
        "cells/mL",
        "OD600",
        "a.u.",  # arbitrary units (abstract model variable)
        "nM",
        "uM",
        "mM",
        "M",
        # composite production rates
        "nM/(cell*h)",
        "a.u./(a.u.*h)",
        "a.u./h",
        "nM/h",
        # molecular descriptors
        "g/mol",
        "A^2",
    }
)

#: Canonical conversion factors to the platform's base time unit (hours).
_TIME_TO_HOURS: dict[str, float] = {"h": 1.0, "min": 1.0 / 60.0, "s": 1.0 / 3600.0}
_RATE_TO_PER_HOUR: dict[str, float] = {"1/h": 1.0, "1/min": 60.0, "1/s": 3600.0}


class UnitKind(StrEnum):
    """Coarse classification used for sanity checks on model parameters."""

    DIMENSIONLESS = "dimensionless"
    TIME = "time"
    RATE = "rate"
    CONCENTRATION = "concentration"
    POPULATION = "population"
    COMPOSITE = "composite"
    OTHER = "other"


def classify(unit: str) -> UnitKind:
    """Return the coarse :class:`UnitKind` of a validated unit string."""
    validate_unit(unit)
    if unit == DIMENSIONLESS:
        return UnitKind.DIMENSIONLESS
    if unit in _TIME_TO_HOURS:
        return UnitKind.TIME
    if unit in _RATE_TO_PER_HOUR:
        return UnitKind.RATE
    if unit in {"nM", "uM", "mM", "M"}:
        return UnitKind.CONCENTRATION
    if unit in {"cells/mL", "OD600"}:
        return UnitKind.POPULATION
    if "/" in unit or "*" in unit:
        return UnitKind.COMPOSITE
    return UnitKind.OTHER


def validate_unit(unit: str | None) -> str:
    """Validate a unit declaration.

    ``None`` and the empty string are rejected: a parameter must declare its
    unit or declare itself dimensionless. Use :data:`DIMENSIONLESS` for the
    latter.
    """
    if unit is None or unit == "":
        raise UnitError(
            "missing unit declaration; use units.DIMENSIONLESS to declare a "
            "parameter explicitly dimensionless"
        )
    if unit not in KNOWN_UNITS:
        raise UnitError(
            f"unknown unit {unit!r}; register it in quoromex.core.units.KNOWN_UNITS "
            "before use"
        )
    return unit


def to_hours(value: float, unit: str) -> float:
    """Convert a duration to hours. Raises :class:`UnitError` for non-time units."""
    if unit not in _TIME_TO_HOURS:
        raise UnitError(f"{unit!r} is not a time unit")
    return value * _TIME_TO_HOURS[unit]


def rate_to_per_hour(value: float, unit: str) -> float:
    """Convert a first-order rate to 1/h. Raises :class:`UnitError` otherwise."""
    if unit not in _RATE_TO_PER_HOUR:
        raise UnitError(f"{unit!r} is not a rate unit")
    return value * _RATE_TO_PER_HOUR[unit]


@dataclass(frozen=True, slots=True)
class Quantity:
    """A numeric value with a mandatory, validated unit declaration."""

    value: float
    unit: str

    def __post_init__(self) -> None:
        validate_unit(self.unit)

    @property
    def kind(self) -> UnitKind:
        return classify(self.unit)

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        if self.unit == DIMENSIONLESS:
            return f"{self.value} (dimensionless)"
        return f"{self.value} {self.unit}"
