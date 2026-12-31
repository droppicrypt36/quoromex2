"""Export of simulation results in reproducible, self-describing formats."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from .engine import INTERPRETATION_NOTICE, SimulationResult


def result_to_csv(result: SimulationResult, include_header_metadata: bool = True) -> str:
    """CSV of the time series, with the run's identity in comment lines.

    The metadata header means a CSV that has been emailed around can still be
    traced back to the exact model, parameters and software versions that
    produced it.
    """
    buffer = io.StringIO()
    if include_header_metadata:
        meta = [
            f"# model_id: {result.model_id}",
            f"# model_version: {result.model_version}",
            f"# run_hash: {result.run_hash}",
            f"# evidence_level: {result.evidence_level.value}",
            f"# quantitative_biological_claim_supported: "
            f"{result.quantitative_biological_claim_supported}",
            f"# solver: {result.settings.method} rtol={result.settings.rtol} "
            f"atol={result.settings.atol}",
            f"# stability_ok: {result.stability.ok}",
            "# parameters: "
            + ", ".join(
                f"{name}={p.value} [{p.unit}] ({p.evidence_level.value})"
                for name, p in result.parameters.items()
            ),
            "# initial_conditions: "
            + ", ".join(f"{k}={v}" for k, v in result.initial_conditions.items()),
            "# environment: "
            + ", ".join(f"{k}={v}" for k, v in result.environment.items()),
            f"# notice: {INTERPRETATION_NOTICE}",
        ]
        buffer.write("\n".join(meta) + "\n")

    series = {**result.states, **result.algebraic}
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["time_h", *series.keys()])
    for i, t in enumerate(result.time):
        writer.writerow([f"{t:.10g}", *(f"{values[i]:.10g}" for values in series.values())])
    return buffer.getvalue()


def result_to_json(result: SimulationResult, include_series: bool = True) -> str:
    """Full JSON record: inputs, outputs, diagnostics and provenance."""
    return json.dumps(result.to_dict(include_series=include_series), indent=2)


def result_manifest(result: SimulationResult) -> dict[str, Any]:
    """The minimum needed to reproduce a run, without the data itself."""
    return {
        "model_id": result.model_id,
        "model_version": result.model_version,
        "run_hash": result.run_hash,
        "parameters": result.parameters.values_dict(),
        "parameter_units": {
            name: p.unit for name, p in result.parameters.items()
        },
        "parameter_evidence": {
            name: p.evidence_level.value for name, p in result.parameters.items()
        },
        "initial_conditions": result.initial_conditions,
        "settings": result.settings.to_dict(),
        "environment": result.environment,
    }


__all__ = ["result_to_csv", "result_to_json", "result_manifest"]
