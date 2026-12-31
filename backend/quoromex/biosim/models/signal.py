"""Signal molecule production and turnover."""

from __future__ import annotations

from collections.abc import Sequence

from ..parameters import ParameterSet, ParameterSpec
from .base import DerivativeComponent


class LinearSignalProductionModel(DerivativeComponent):
    """``dS/dt = alpha*N - delta*S``.

    Per-capita constitutive production with first-order turnover. ``alpha`` and
    ``delta`` are abstract model parameters: they lump biosynthesis, export,
    dilution and abiotic degradation into single coefficients and must not be
    reported as measured biosynthesis or degradation rates.
    """

    component_id = "signal.linear_production_decay"
    name = "Linear production with first-order decay"
    description = (
        "Per-capita constitutive signal production minus first-order signal "
        "turnover. Lumped coefficients; not measured biosynthesis rates."
    )
    state_variable = "S"

    @property
    def parameter_specs(self) -> Sequence[ParameterSpec]:
        return (
            ParameterSpec(
                name="alpha",
                unit="a.u./(a.u.*h)",
                description="Per-capita signal production coefficient.",
                minimum=0.0,
                maximum=1e6,
                default=1.0,
            ),
            ParameterSpec(
                name="delta",
                unit="1/h",
                description=(
                    "First-order signal turnover: abiotic degradation, dilution "
                    "and enzymatic quenching lumped together."
                ),
                minimum=0.0,
                maximum=1e3,
                default=0.3,
            ),
        )

    def derivative(self, state: dict[str, float], p: ParameterSet) -> float:
        return p.value("alpha") * state["N"] - p.value("delta") * state["S"]


class AutoinducedSignalProductionModel(DerivativeComponent):
    """``dS/dt = N*(alpha_basal + alpha_induced*R) - delta*S``.

    Positive feedback: once the population detects its own signal, production
    rises. ``R`` is supplied by the detection component, so this model requires
    a detection component to be present in the same system.
    """

    component_id = "signal.autoinduced"
    name = "Auto-induced signal production"
    description = (
        "Basal production plus response-dependent induction, with first-order "
        "turnover. Requires a detection component providing R."
    )
    state_variable = "S"
    requires_algebraic = ("R",)

    @property
    def parameter_specs(self) -> Sequence[ParameterSpec]:
        return (
            ParameterSpec(
                name="alpha_basal",
                unit="a.u./(a.u.*h)",
                description="Per-capita basal (uninduced) production coefficient.",
                minimum=0.0,
                maximum=1e6,
                default=0.2,
            ),
            ParameterSpec(
                name="alpha_induced",
                unit="a.u./(a.u.*h)",
                description="Additional per-capita production at full induction.",
                minimum=0.0,
                maximum=1e6,
                default=1.5,
            ),
            ParameterSpec(
                name="delta",
                unit="1/h",
                description="First-order signal turnover.",
                minimum=0.0,
                maximum=1e3,
                default=0.3,
            ),
        )

    def derivative(self, state: dict[str, float], p: ParameterSet) -> float:
        response = state.get("R", 0.0)
        production = state["N"] * (
            p.value("alpha_basal") + p.value("alpha_induced") * response
        )
        return production - p.value("delta") * state["S"]


__all__ = ["LinearSignalProductionModel", "AutoinducedSignalProductionModel"]
