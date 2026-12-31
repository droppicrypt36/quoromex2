"""Signal detection (quorum threshold) models."""

from __future__ import annotations

import math
from collections.abc import Sequence

from ...core import units as u
from ..parameters import ParameterSet, ParameterSpec
from .base import AlgebraicComponent


class HillDetectionModel(AlgebraicComponent):
    """``R(S) = S^n / (Ks^n + S^n)``.

    A phenomenological switch, not a mechanistic receptor binding model.
    ``Ks`` is the signal level at half-maximal response of *this model*; it is
    not a dissociation constant and must never be reported as one.
    """

    component_id = "detection.hill"
    name = "Hill detection function"
    description = (
        "Phenomenological sigmoidal response R(S) = S^n/(Ks^n + S^n). Ks is the "
        "half-maximal point of the model, not a measured binding constant."
    )
    output_name = "R"

    @property
    def parameter_specs(self) -> Sequence[ParameterSpec]:
        return (
            ParameterSpec(
                name="Ks",
                unit="a.u.",
                description="Signal level giving half-maximal model response.",
                minimum=0.0,
                maximum=1e9,
                default=0.5,
                strictly_positive=True,
            ),
            ParameterSpec(
                name="n",
                unit=u.DIMENSIONLESS,
                description="Hill coefficient (steepness of the switch).",
                minimum=0.1,
                maximum=20.0,
                default=2.0,
            ),
        )

    def evaluate(self, state: dict[str, float], p: ParameterSet) -> float:
        s = state["S"]
        if s <= 0.0:
            return 0.0
        n = p.value("n")
        ks = p.value("Ks")
        # Computed in log space to stay finite for large n and large S/Ks.
        try:
            ratio_log = n * (math.log(ks) - math.log(s))
        except ValueError:  # pragma: no cover - guarded by strictly_positive
            return 0.0
        if ratio_log > 700:  # (Ks/S)^n overflows -> response is effectively 0
            return 0.0
        if ratio_log < -700:  # response saturated
            return 1.0
        return 1.0 / (1.0 + math.exp(ratio_log))


class LinearDetectionModel(AlgebraicComponent):
    """``R(S) = min(S/Ks, 1)``: a saturating linear detector.

    A deliberately crude alternative used to test how much a conclusion depends
    on the sigmoidal shape assumption.
    """

    component_id = "detection.linear_saturating"
    name = "Saturating linear detection"
    description = "R(S) = min(S/Ks, 1). Shape-assumption control for the Hill model."
    output_name = "R"

    @property
    def parameter_specs(self) -> Sequence[ParameterSpec]:
        return (
            ParameterSpec(
                name="Ks",
                unit="a.u.",
                description="Signal level at which the response saturates.",
                minimum=0.0,
                maximum=1e9,
                default=0.5,
                strictly_positive=True,
            ),
        )

    def evaluate(self, state: dict[str, float], p: ParameterSet) -> float:
        s = max(state["S"], 0.0)
        return min(s / p.value("Ks"), 1.0)


__all__ = ["HillDetectionModel", "LinearDetectionModel"]
