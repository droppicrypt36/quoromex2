"""Numerical stability checks applied to every simulation result."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

#: States are expected to stay non-negative. Integrators legitimately dip a
#: hair below zero near zero; anything beyond this is reported.
NEGATIVE_TOLERANCE = 1e-8

#: Above this magnitude a trajectory is treated as diverging rather than large.
DIVERGENCE_THRESHOLD = 1e12


@dataclass(frozen=True, slots=True)
class StabilityReport:
    """What the integrator produced, and whether it can be trusted."""

    ok: bool
    solver_success: bool
    completed_horizon: bool
    non_finite_states: tuple[str, ...] = ()
    diverging_states: tuple[str, ...] = ()
    negative_states: tuple[str, ...] = ()
    max_abs_value: float = 0.0
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "solver_success": self.solver_success,
            "completed_horizon": self.completed_horizon,
            "non_finite_states": list(self.non_finite_states),
            "diverging_states": list(self.diverging_states),
            "negative_states": list(self.negative_states),
            "max_abs_value": self.max_abs_value,
            "warnings": list(self.warnings),
        }


def check_stability(
    time: np.ndarray,
    states: Mapping[str, np.ndarray],
    requested_points: int,
    solver_success: bool,
) -> StabilityReport:
    """Inspect an integrated trajectory for numerical trouble.

    This answers "is this output numerically sound", never "is this output
    biologically correct". A perfectly stable integration of an uncalibrated
    model is still an uncalibrated model.
    """
    non_finite: list[str] = []
    diverging: list[str] = []
    negative: list[str] = []
    warnings: list[str] = []
    max_abs = 0.0

    completed = len(time) >= requested_points

    for name, series in states.items():
        array = np.asarray(series, dtype=float)
        if array.size == 0:
            warnings.append(f"{name}: empty trajectory")
            continue
        finite_mask = np.isfinite(array)
        if not finite_mask.all():
            non_finite.append(name)
        finite_values = array[finite_mask]
        if finite_values.size:
            series_max = float(np.max(np.abs(finite_values)))
            max_abs = max(max_abs, series_max)
            if series_max > DIVERGENCE_THRESHOLD:
                diverging.append(name)
            minimum = float(np.min(finite_values))
            if minimum < -NEGATIVE_TOLERANCE:
                negative.append(name)
                warnings.append(
                    f"{name}: reached {minimum:.3e}, below the non-negativity "
                    "tolerance; tighten rtol/atol or revisit the parameters"
                )

    if not solver_success:
        warnings.append("solver reported failure; the trajectory is incomplete")
    if not completed:
        warnings.append(
            f"integration stopped after {len(time)} of {requested_points} "
            "requested output points"
        )
    if non_finite:
        warnings.append(
            "non-finite values present in: " + ", ".join(sorted(non_finite))
        )
    if diverging:
        warnings.append(
            "trajectory magnitude exceeded "
            f"{DIVERGENCE_THRESHOLD:.0e} in: " + ", ".join(sorted(diverging))
        )

    ok = (
        solver_success
        and completed
        and not non_finite
        and not diverging
        and not negative
    )
    return StabilityReport(
        ok=ok,
        solver_success=solver_success,
        completed_horizon=completed,
        non_finite_states=tuple(sorted(non_finite)),
        diverging_states=tuple(sorted(diverging)),
        negative_states=tuple(sorted(negative)),
        max_abs_value=max_abs,
        warnings=tuple(warnings),
    )


__all__ = ["StabilityReport", "check_stability", "NEGATIVE_TOLERANCE", "DIVERGENCE_THRESHOLD"]
