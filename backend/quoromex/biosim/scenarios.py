"""Scenario definition and comparison."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .engine import QuorumSimulationEngine, SimulationResult, SimulationSettings
from .sensitivity import available_metrics


@dataclass(frozen=True, slots=True)
class Scenario:
    """A named set of inputs: what changes, against a baseline."""

    name: str
    parameter_values: Mapping[str, float] = field(default_factory=dict)
    initial_conditions: Mapping[str, float] | None = None
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameter_values": dict(self.parameter_values),
            "initial_conditions": dict(self.initial_conditions or {}),
        }


@dataclass(frozen=True, slots=True)
class ScenarioComparison:
    model_id: str
    baseline_name: str
    results: dict[str, SimulationResult]
    metrics: tuple[str, ...]

    def metric_table(self) -> dict[str, dict[str, float]]:
        metric_fns = available_metrics_for(self.results)
        table: dict[str, dict[str, float]] = {}
        for scenario_name, result in self.results.items():
            table[scenario_name] = {
                metric: float(metric_fns[metric](result)) for metric in self.metrics
            }
        return table

    def relative_to_baseline(self) -> dict[str, dict[str, float | None]]:
        """Fractional change of each metric against the baseline scenario."""
        table = self.metric_table()
        base = table[self.baseline_name]
        out: dict[str, dict[str, float | None]] = {}
        for scenario_name, row in table.items():
            out[scenario_name] = {}
            for metric, value in row.items():
                reference = base[metric]
                if reference == 0 or not np.isfinite(reference):
                    out[scenario_name][metric] = None
                else:
                    out[scenario_name][metric] = (value - reference) / reference
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "baseline": self.baseline_name,
            "metrics": list(self.metrics),
            "metric_table": self.metric_table(),
            "relative_to_baseline": self.relative_to_baseline(),
            "runs": {
                name: {
                    "run_hash": result.run_hash,
                    "stability_ok": result.stability.ok,
                    "evidence_level": result.evidence_level.value,
                }
                for name, result in self.results.items()
            },
            "notice": (
                "Scenario differences describe this model's behaviour under "
                "different inputs. They are not predicted experimental outcomes."
            ),
        }


def available_metrics_for(results: Mapping[str, SimulationResult]):
    """Metric callables derived from the variables actually present in results."""
    sample = next(iter(results.values()))
    names = (*sample.states.keys(), *sample.algebraic.keys())

    def final(name):
        return lambda r: float((r.states.get(name) if name in r.states else r.algebraic[name])[-1])

    def peak(name):
        return lambda r: float(np.max(r.states.get(name) if name in r.states else r.algebraic[name]))

    metrics = {}
    for name in names:
        metrics[f"final_{name}"] = final(name)
        metrics[f"peak_{name}"] = peak(name)
    return metrics


def compare_scenarios(
    engine: QuorumSimulationEngine,
    baseline_initial_conditions: Mapping[str, float],
    scenarios: Sequence[Scenario],
    baseline_parameter_values: Mapping[str, float] | None = None,
    settings: SimulationSettings | None = None,
    metrics: Sequence[str] | None = None,
    baseline_name: str = "baseline",
) -> ScenarioComparison:
    """Run a baseline plus a list of scenarios under identical numerics.

    Every scenario is integrated with the same solver settings, so differences
    between scenarios cannot be artefacts of different tolerances.
    """
    settings = settings or SimulationSettings()
    base_values = dict(baseline_parameter_values or {})

    results: dict[str, SimulationResult] = {
        baseline_name: engine.simulate(
            baseline_initial_conditions, base_values, settings
        )
    }
    for scenario in scenarios:
        if scenario.name == baseline_name:
            raise ValueError(
                f"scenario name {scenario.name!r} collides with the baseline name"
            )
        if scenario.name in results:
            raise ValueError(f"duplicate scenario name {scenario.name!r}")
        values = base_values | dict(scenario.parameter_values)
        conditions = scenario.initial_conditions or baseline_initial_conditions
        results[scenario.name] = engine.simulate(conditions, values, settings)

    if metrics is None:
        chosen = tuple(
            f"final_{name}" for name in (*engine.state_names, *engine.algebraic_names)
        )
    else:
        valid = set(available_metrics(engine))
        unknown = set(metrics) - valid
        if unknown:
            raise ValueError(f"unknown metric(s): {sorted(unknown)}")
        chosen = tuple(metrics)

    return ScenarioComparison(
        model_id=engine.model_id,
        baseline_name=baseline_name,
        results=results,
        metrics=chosen,
    )


__all__ = ["Scenario", "ScenarioComparison", "compare_scenarios"]
