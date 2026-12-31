"""Bacterial population dynamics."""

from __future__ import annotations

from collections.abc import Sequence

from ..parameters import ParameterSet, ParameterSpec
from .base import DerivativeComponent


class LogisticPopulationModel(DerivativeComponent):
    """Logistic growth: ``dN/dt = r*N*(1 - N/K)``.

    An abstract growth law. It is not calibrated to any organism, and ``N`` is
    an abstract population measure rather than a validated cell count.
    """

    component_id = "population.logistic"
    name = "Logistic population growth"
    description = (
        "Abstract logistic growth of a bacterial population. Dimensionless in "
        "spirit: N is expressed in the same abstract units as the carrying "
        "capacity K and carries no organism-specific calibration."
    )
    state_variable = "N"

    @property
    def parameter_specs(self) -> Sequence[ParameterSpec]:
        return (
            ParameterSpec(
                name="r",
                unit="1/h",
                description="Intrinsic (maximum) specific growth rate.",
                minimum=0.0,
                maximum=10.0,
                default=0.8,
            ),
            ParameterSpec(
                name="K",
                unit="a.u.",
                description="Carrying capacity in abstract population units.",
                minimum=0.0,
                maximum=1e9,
                default=1.0,
                strictly_positive=True,
            ),
        )

    def derivative(self, state: dict[str, float], p: ParameterSet) -> float:
        n = state["N"]
        r = p.value("r")
        k = p.value("K")
        return r * n * (1.0 - n / k)


class ExponentialPopulationModel(DerivativeComponent):
    """Unbounded exponential growth: ``dN/dt = r*N``.

    Provided for boundary testing and for short-horizon scenarios in which the
    carrying capacity is irrelevant. Numerically unstable over long horizons by
    construction, which the stability checker will report.
    """

    component_id = "population.exponential"
    name = "Exponential population growth"
    description = (
        "Unbounded exponential growth. Intended for short horizons and for "
        "testing; it has no steady state."
    )
    state_variable = "N"

    @property
    def parameter_specs(self) -> Sequence[ParameterSpec]:
        return (
            ParameterSpec(
                name="r",
                unit="1/h",
                description="Specific growth rate.",
                minimum=0.0,
                maximum=10.0,
                default=0.5,
            ),
        )

    def derivative(self, state: dict[str, float], p: ParameterSet) -> float:
        return p.value("r") * state["N"]


class StaticPopulationModel(DerivativeComponent):
    """Held population: ``dN/dt = 0``.

    Isolates signal and response dynamics from growth, which is how the signal
    submodel is usually tested.
    """

    component_id = "population.static"
    name = "Static population"
    description = "Population held constant; dN/dt = 0. No parameters."
    state_variable = "N"

    @property
    def parameter_specs(self) -> Sequence[ParameterSpec]:
        return ()

    def derivative(self, state: dict[str, float], p: ParameterSet) -> float:
        return 0.0


__all__ = [
    "LogisticPopulationModel",
    "ExponentialPopulationModel",
    "StaticPopulationModel",
]
