"""Local sensitivity analysis over simulation outputs."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .engine import QuorumSimulationEngine, SimulationResult, SimulationSettings

#: Scalar summaries available as sensitivity targets.
Metric = Callable[[SimulationResult], float]


def _final(name: str) -> Metric:
    def metric(result: SimulationResult) -> float:
        series = result.states.get(name)
        if series is None:
            series = result.algebraic[name]
        return float(series[-1])

    return metric


def _peak(name: str) -> Metric:
    def metric(result: SimulationResult) -> float:
        series = result.states.get(name)
        if series is None:
            series = result.algebraic[name]
        return float(np.max(series))

    return metric


def _time_to_half_max(name: str) -> Metric:
    def metric(result: SimulationResult) -> float:
        series = result.states.get(name)
        if series is None:
            series = result.algebraic[name]
        peak = float(np.max(series))
        if peak <= 0:
            return float("nan")
        crossing = np.flatnonzero(np.asarray(series) >= 0.5 * peak)
        if crossing.size == 0:  # pragma: no cover - unreachable when peak > 0
            return float("nan")
        return float(result.time[crossing[0]])

    return metric


def available_metrics(engine: QuorumSimulationEngine) -> dict[str, Metric]:
    """Metrics valid for a given model, derived from its own variables."""
    metrics: dict[str, Metric] = {}
    for name in (*engine.state_names, *engine.algebraic_names):
        metrics[f"final_{name}"] = _final(name)
        metrics[f"peak_{name}"] = _peak(name)
        metrics[f"time_to_half_max_{name}"] = _time_to_half_max(name)
    return metrics


@dataclass(frozen=True, slots=True)
class SensitivityEntry:
    parameter: str
    unit: str
    baseline_value: float
    perturbed_low: float
    perturbed_high: float
    metric_low: float
    metric_high: float
    absolute_sensitivity: float
    """(metric_high - metric_low) / (value_high - value_low), a finite difference."""

    normalised_sensitivity: float
    """Elasticity: relative change in metric per relative change in parameter."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "parameter": self.parameter,
            "unit": self.unit,
            "baseline_value": self.baseline_value,
            "perturbed_low": self.perturbed_low,
            "perturbed_high": self.perturbed_high,
            "metric_low": self.metric_low,
            "metric_high": self.metric_high,
            "absolute_sensitivity": self.absolute_sensitivity,
            "normalised_sensitivity": self.normalised_sensitivity,
        }


@dataclass(frozen=True, slots=True)
class SensitivityReport:
    model_id: str
    metric_name: str
    baseline_metric: float
    relative_step: float
    entries: tuple[SensitivityEntry, ...]
    skipped: tuple[str, ...] = ()
    """Parameters that could not be perturbed without leaving their valid range."""

    def ranked(self) -> list[SensitivityEntry]:
        """Entries ordered by absolute elasticity, most influential first."""
        return sorted(
            self.entries,
            key=lambda e: abs(e.normalised_sensitivity)
            if np.isfinite(e.normalised_sensitivity)
            else -1.0,
            reverse=True,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "metric": self.metric_name,
            "baseline_metric": self.baseline_metric,
            "relative_step": self.relative_step,
            "entries": [e.to_dict() for e in self.ranked()],
            "skipped_parameters": list(self.skipped),
            "method": "one-at-a-time central finite difference",
            "notice": (
                "Local sensitivity around one point in parameter space. It does "
                "not explore interactions and is not a global sensitivity analysis."
            ),
        }


def local_sensitivity(
    engine: QuorumSimulationEngine,
    initial_conditions: Mapping[str, float],
    parameter_values: Mapping[str, float] | None = None,
    metric: str = "final_V",
    relative_step: float = 0.05,
    settings: SimulationSettings | None = None,
    parameters_to_vary: Sequence[str] | None = None,
) -> SensitivityReport:
    """One-at-a-time central finite-difference sensitivity.

    Each parameter is moved up and down by ``relative_step`` of its baseline
    value, with the others held fixed. Parameters whose perturbation would fall
    outside their declared admissible range are skipped and reported, never
    silently clamped.
    """
    if not 0 < relative_step < 1:
        raise ValueError(f"relative_step must lie in (0, 1), got {relative_step}")

    metrics = available_metrics(engine)
    if metric not in metrics:
        raise ValueError(
            f"unknown metric {metric!r}; available: {sorted(metrics)}"
        )
    metric_fn = metrics[metric]
    settings = settings or SimulationSettings()

    baseline_params = engine.build_parameter_set(parameter_values)
    baseline_result = engine.simulate(
        initial_conditions, baseline_params.values_dict(), settings
    )
    baseline_metric = metric_fn(baseline_result)

    targets = list(parameters_to_vary or baseline_params.keys())
    unknown = set(targets) - set(baseline_params.keys())
    if unknown:
        raise ValueError(f"unknown parameter(s) to vary: {sorted(unknown)}")

    entries: list[SensitivityEntry] = []
    skipped: list[str] = []
    specs = {spec.name: spec for spec in engine.parameter_specs}

    for name in targets:
        base_value = baseline_params.value(name)
        if base_value == 0:
            skipped.append(name)
            continue
        low = base_value * (1.0 - relative_step)
        high = base_value * (1.0 + relative_step)
        spec = specs[name]
        try:
            spec.validate(low)
            spec.validate(high)
        except Exception:
            skipped.append(name)
            continue

        values_low = baseline_params.values_dict() | {name: low}
        values_high = baseline_params.values_dict() | {name: high}
        metric_low = metric_fn(engine.simulate(initial_conditions, values_low, settings))
        metric_high = metric_fn(
            engine.simulate(initial_conditions, values_high, settings)
        )

        delta_value = high - low
        absolute = (metric_high - metric_low) / delta_value if delta_value else float("nan")
        if baseline_metric != 0 and np.isfinite(baseline_metric):
            normalised = absolute * base_value / baseline_metric
        else:
            normalised = float("nan")

        entries.append(
            SensitivityEntry(
                parameter=name,
                unit=spec.unit,
                baseline_value=base_value,
                perturbed_low=low,
                perturbed_high=high,
                metric_low=metric_low,
                metric_high=metric_high,
                absolute_sensitivity=absolute,
                normalised_sensitivity=normalised,
            )
        )

    return SensitivityReport(
        model_id=engine.model_id,
        metric_name=metric,
        baseline_metric=baseline_metric,
        relative_step=relative_step,
        entries=tuple(entries),
        skipped=tuple(skipped),
    )


__all__ = [
    "local_sensitivity",
    "available_metrics",
    "SensitivityReport",
    "SensitivityEntry",
]
