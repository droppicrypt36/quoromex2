"""Scientific reporting: assembling a traceable record of what was done."""

from __future__ import annotations

import datetime as _dt
from collections.abc import Sequence
from typing import Any

from ..biosim.engine import SimulationResult
from ..biosim.export import result_manifest
from ..core.provenance import EvidenceLevel
from ..molecular.candidates import Candidate
from .hypotheses import BiologicalHypothesis
from .parameter_gate import claim_permitted


def build_report(
    title: str,
    hypothesis: BiologicalHypothesis | None = None,
    simulations: Sequence[SimulationResult] = (),
    candidates: Sequence[Candidate] = (),
    author: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Assemble a report from what is actually on record.

    Every section states its own evidential standing. The report deliberately
    has no "conclusion" field: a conclusion is a human judgement, and the
    platform's job is to make the basis for one inspectable.
    """
    weakest = EvidenceLevel.EXPERIMENTAL
    for simulation in simulations:
        if simulation.evidence_level.rank < weakest.rank:
            weakest = simulation.evidence_level
    if not simulations:
        weakest = EvidenceLevel.ASSUMED

    permitted, reason = claim_permitted(weakest)

    unstable = [s.run_hash for s in simulations if not s.stability.ok]

    return {
        "title": title,
        "author": author,
        "generated_at": _dt.datetime.now(_dt.UTC).isoformat(),
        "evidential_standing": {
            "weakest_parameter_evidence": weakest.value,
            "quantitative_biological_claim_permitted": permitted,
            "reason": reason,
        },
        "hypothesis": hypothesis.to_dict() if hypothesis else None,
        "simulations": [
            {
                "manifest": result_manifest(simulation),
                "summary": simulation.summary(),
                "stability": simulation.stability.to_dict(),
                "evidence_level": simulation.evidence_level.value,
            }
            for simulation in simulations
        ],
        "candidates": [candidate.to_dict() for candidate in candidates],
        "negative_and_contradicting_evidence": [
            {
                "candidate": candidate.compound_name,
                "records": [
                    record.model_dump(mode="json")
                    for record in candidate.contradicting_evidence
                ],
            }
            for candidate in candidates
            if candidate.contradicting_evidence
        ],
        "numerical_warnings": {
            "runs_with_stability_problems": unstable,
            "count": len(unstable),
        },
        "limitations": _limitations(simulations, candidates, permitted),
        "notes": notes,
    }


def _limitations(
    simulations: Sequence[SimulationResult],
    candidates: Sequence[Candidate],
    permitted: bool,
) -> list[str]:
    limitations: list[str] = []
    if not permitted:
        limitations.append(
            "Simulation parameters are assumed or predicted. Trajectories "
            "describe the model's behaviour, not a measured biological system."
        )
    if simulations:
        limitations.append(
            "Models are abstract: state variables are not calibrated to any "
            "organism, strain or growth condition."
        )
    if any(c.safety is not None and c.safety.value == "not_assessed" for c in candidates):
        limitations.append(
            "One or more candidates have no safety assessment on record."
        )
    if any(c.model_uncertainty is None for c in candidates):
        limitations.append(
            "One or more candidates carry computational values with unquantified "
            "uncertainty."
        )
    if not candidates:
        limitations.append("No molecular candidates are attached to this report.")
    limitations.append(
        "Computational prioritization ranks research effort, not efficacy. No "
        "statement here establishes that any candidate works."
    )
    return limitations


__all__ = ["build_report"]
