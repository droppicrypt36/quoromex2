"""Downstream biological response models."""

from __future__ import annotations

from collections.abc import Sequence

from ..parameters import ParameterSet, ParameterSpec
from .base import DerivativeComponent


class FirstOrderResponseModel(DerivativeComponent):
    """``dV/dt = beta*R(S) - gamma*V``.

    ``V`` is an abstract response variable (an expression level, a virulence
    proxy, a biofilm index). The platform does not assign it a biological
    meaning: that is the job of an explicit, documented calibration.
    """

    component_id = "response.first_order"
    name = "First-order biological response"
    description = (
        "Response produced in proportion to the detection function and removed "
        "by first-order turnover. V is abstract and uncalibrated."
    )
    state_variable = "V"
    requires_algebraic = ("R",)

    @property
    def parameter_specs(self) -> Sequence[ParameterSpec]:
        return (
            ParameterSpec(
                name="beta",
                unit="a.u./h",
                description="Maximum response production rate at full induction.",
                minimum=0.0,
                maximum=1e6,
                default=1.0,
            ),
            ParameterSpec(
                name="gamma",
                unit="1/h",
                description="First-order response turnover rate.",
                minimum=0.0,
                maximum=1e3,
                default=0.5,
            ),
        )

    def derivative(self, state: dict[str, float], p: ParameterSet) -> float:
        response = state.get("R", 0.0)
        return p.value("beta") * response - p.value("gamma") * state["V"]


class QuenchedResponseModel(DerivativeComponent):
    """``dV/dt = beta*R(S)*(1 - q) - gamma*V``.

    ``q`` is a dimensionless *in-silico* quenching efficacy in [0, 1]. It is an
    exploratory knob for asking "what would a quencher of efficacy q do to this
    abstract model", and nothing more: a docking score or a predicted affinity
    may not be converted into ``q`` without an explicit calibration, which the
    Discovery Bridge enforces.
    """

    component_id = "response.first_order_quenched"
    name = "First-order response with quenching term"
    description = (
        "As the first-order response, with a dimensionless exploratory "
        "quenching efficacy q in [0, 1]. q is not a measured potency."
    )
    state_variable = "V"
    requires_algebraic = ("R",)

    @property
    def parameter_specs(self) -> Sequence[ParameterSpec]:
        from ...core import units as u

        return (
            ParameterSpec(
                name="beta",
                unit="a.u./h",
                description="Maximum response production rate at full induction.",
                minimum=0.0,
                maximum=1e6,
                default=1.0,
            ),
            ParameterSpec(
                name="gamma",
                unit="1/h",
                description="First-order response turnover rate.",
                minimum=0.0,
                maximum=1e3,
                default=0.5,
            ),
            ParameterSpec(
                name="q",
                unit=u.DIMENSIONLESS,
                description=(
                    "Exploratory in-silico quenching efficacy, 0 (none) to 1 "
                    "(complete). Not a measured potency."
                ),
                minimum=0.0,
                maximum=1.0,
                default=0.0,
            ),
        )

    def derivative(self, state: dict[str, float], p: ParameterSet) -> float:
        response = state.get("R", 0.0)
        return (
            p.value("beta") * response * (1.0 - p.value("q"))
            - p.value("gamma") * state["V"]
        )


__all__ = ["FirstOrderResponseModel", "QuenchedResponseModel"]
