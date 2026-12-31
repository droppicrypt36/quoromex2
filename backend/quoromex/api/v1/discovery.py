"""DISCOVERY BRIDGE endpoints: hypotheses, parameter derivation, reports."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from ...biosim.parameters import ParameterError
from ...bridge.hypotheses import BiologicalHypothesis, HypothesisStatus
from ...bridge.parameter_gate import (
    CalibrationRecord,
    ProvenanceViolation,
    claim_permitted,
    derive_parameter,
)
from ...bridge.reporting import build_report
from ...core.audit import record_event
from ...core.provenance import EvidenceLevel, ValidationStatus
from ...core.registry import ModelNotFound, registry
from ...db.models import BiologicalHypothesisRecord, SimulationRun
from ..deps import ActorDep, SessionDep

router = APIRouter(prefix="/discovery", tags=["DISCOVERY BRIDGE"])


class HypothesisIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    statement: str = Field(min_length=1, max_length=4000)
    rationale: str | None = None
    candidate_ids: list[uuid.UUID] = Field(default_factory=list)
    protein_ids: list[uuid.UUID] = Field(default_factory=list)
    supporting_evidence_ids: list[uuid.UUID] = Field(default_factory=list)
    contradicting_evidence_ids: list[uuid.UUID] = Field(default_factory=list)
    model_id: str | None = None
    simulation_run_hashes: list[str] = Field(default_factory=list)
    proposed_experimental_test: str | None = None
    notes: str | None = None


class ParameterDerivationIn(BaseModel):
    """A request to turn a molecular finding into a simulation parameter."""

    model_config = ConfigDict(extra="forbid")

    model_id: str
    model_version: str | None = None
    parameter_name: str = Field(min_length=1)
    value: float
    source_evidence: EvidenceLevel
    source_description: str = Field(min_length=1)
    method: str | None = None
    calibration: CalibrationRecord | None = Field(
        default=None,
        description=(
            "Required when source_evidence is 'calibrated' or 'experimental'. "
            "Without it the request is refused."
        ),
    )


class ReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    hypothesis_id: uuid.UUID | None = None
    simulation_run_ids: list[uuid.UUID] = Field(default_factory=list)
    author: str | None = None
    notes: str | None = None


@router.post("/hypotheses", status_code=status.HTTP_201_CREATED)
def create_hypothesis(
    payload: HypothesisIn, session: SessionDep, actor: ActorDep
) -> dict:
    """Record a falsifiable hypothesis linking molecular evidence to a model."""
    hypothesis = BiologicalHypothesis(
        title=payload.title,
        statement=payload.statement,
        rationale=payload.rationale,
        candidate_ids=payload.candidate_ids,
        protein_ids=payload.protein_ids,
        supporting_evidence_ids=payload.supporting_evidence_ids,
        contradicting_evidence_ids=payload.contradicting_evidence_ids,
        model_id=payload.model_id,
        simulation_run_hashes=payload.simulation_run_hashes,
        proposed_experimental_test=payload.proposed_experimental_test,
        notes=payload.notes,
        status=(
            HypothesisStatus.SIMULATED_EXPLORATORY
            if payload.simulation_run_hashes
            else HypothesisStatus.PROPOSED
        ),
    )
    row = BiologicalHypothesisRecord(
        id=hypothesis.id,
        title=hypothesis.title,
        statement=hypothesis.statement,
        rationale=hypothesis.rationale,
        status=hypothesis.status.value,
        validation_status=hypothesis.validation_status.value,
        model_id=hypothesis.model_id,
        proposed_experimental_test=hypothesis.proposed_experimental_test,
        linked_ids={
            "candidates": [str(i) for i in hypothesis.candidate_ids],
            "proteins": [str(i) for i in hypothesis.protein_ids],
            "supporting_evidence": [str(i) for i in hypothesis.supporting_evidence_ids],
            "contradicting_evidence": [
                str(i) for i in hypothesis.contradicting_evidence_ids
            ],
            "simulation_run_hashes": hypothesis.simulation_run_hashes,
        },
    )
    session.add(row)
    session.flush()
    record_event(
        session,
        action="bridge.hypothesis.create",
        actor=actor,
        entity_type="hypothesis",
        entity_id=str(row.id),
        detail={"falsifiable": hypothesis.is_falsifiable},
    )
    body = hypothesis.to_dict()
    if not hypothesis.is_falsifiable:
        body["warning"] = (
            "No proposed experimental test recorded. A hypothesis without a test "
            "that could refute it is not yet usable research."
        )
    return body


@router.get("/hypotheses")
def list_hypotheses(
    session: SessionDep, _: ActorDep, limit: int = Query(default=100, ge=1, le=1000)
) -> dict:
    rows = (
        session.query(BiologicalHypothesisRecord)
        .order_by(BiologicalHypothesisRecord.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "count": len(rows),
        "hypotheses": [
            {
                "id": str(row.id),
                "title": row.title,
                "statement": row.statement,
                "status": row.status,
                "validation_status": row.validation_status,
                "model_id": row.model_id,
                "falsifiable": bool(row.proposed_experimental_test),
                "linked": row.linked_ids,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ],
    }


@router.post("/parameters/derive")
def derive(payload: ParameterDerivationIn, session: SessionDep, actor: ActorDep) -> dict:
    """Pass a molecular value through the provenance gate.

    Returns the parameter as the gate classified it, or 409 when the request
    claims evidential weight the record does not support.
    """
    try:
        engine = registry.build(payload.model_id, payload.model_version)
    except ModelNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    specs = {spec.name: spec for spec in engine.parameter_specs}
    spec = specs.get(payload.parameter_name)
    if spec is None:
        raise HTTPException(
            status_code=422,
            detail=(
                f"model {payload.model_id} has no parameter "
                f"{payload.parameter_name!r}; it declares {sorted(specs)}"
            ),
        )
    try:
        derived = derive_parameter(
            spec=spec,
            value=payload.value,
            source_evidence=payload.source_evidence,
            source_description=payload.source_description,
            calibration=payload.calibration,
            method=payload.method,
        )
    except ProvenanceViolation as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ParameterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    record_event(
        session,
        action="bridge.parameter.derive",
        actor=actor,
        entity_type="parameter",
        entity_id=f"{payload.model_id}:{payload.parameter_name}",
        detail={
            "exploratory": derived.exploratory,
            "source_evidence": payload.source_evidence.value,
        },
    )
    return derived.to_dict()


@router.get("/claim-check")
def check_claim(evidence_level: EvidenceLevel, _: ActorDep) -> dict:
    """Whether a given weakest evidence level permits a quantitative claim."""
    permitted, reason = claim_permitted(evidence_level)
    return {
        "evidence_level": evidence_level.value,
        "quantitative_biological_claim_permitted": permitted,
        "reason": reason,
    }


@router.post("/reports", status_code=status.HTTP_201_CREATED)
def create_report(payload: ReportIn, session: SessionDep, actor: ActorDep) -> dict:
    """Assemble a scientific report from recorded runs and hypotheses.

    Only recorded material is included. Simulations are referenced by their
    stored manifests, so the report states what was actually run.
    """
    hypothesis = None
    if payload.hypothesis_id:
        row = session.get(BiologicalHypothesisRecord, payload.hypothesis_id)
        if row is None:
            raise HTTPException(
                status_code=404, detail=f"no hypothesis {payload.hypothesis_id}"
            )
        hypothesis = BiologicalHypothesis(
            id=row.id,
            title=row.title,
            statement=row.statement,
            rationale=row.rationale,
            status=HypothesisStatus(row.status),
            validation_status=ValidationStatus(row.validation_status),
            model_id=row.model_id,
            proposed_experimental_test=row.proposed_experimental_test,
            simulation_run_hashes=(row.linked_ids or {}).get(
                "simulation_run_hashes", []
            ),
        )

    runs = []
    for run_id in payload.simulation_run_ids:
        run = session.get(SimulationRun, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"no run {run_id}")
        runs.append(run)

    weakest = EvidenceLevel.EXPERIMENTAL
    for run in runs:
        level = EvidenceLevel(run.weakest_evidence_level)
        if level.rank < weakest.rank:
            weakest = level
    if not runs:
        weakest = EvidenceLevel.ASSUMED
    permitted, reason = claim_permitted(weakest)

    report = build_report(title=payload.title, hypothesis=hypothesis, author=payload.author, notes=payload.notes)
    report["evidential_standing"] = {
        "weakest_parameter_evidence": weakest.value,
        "quantitative_biological_claim_permitted": permitted,
        "reason": reason,
    }
    report["simulations"] = [
        {
            "run_id": str(run.id),
            "model_id": run.model_id,
            "model_version": run.model_version,
            "run_hash": run.run_hash,
            "initial_conditions": run.initial_conditions,
            "settings": run.settings,
            "environment": run.environment,
            "stability": run.stability_report,
            "evidence_level": run.weakest_evidence_level,
            "results": [
                {"variable": r.variable, "kind": r.kind, "summary": r.summary}
                for r in run.results
            ],
            "parameters": [
                {
                    "name": p.name,
                    "value": p.value,
                    "unit": p.unit,
                    "evidence_level": p.evidence_level,
                    "source": p.data_source,
                }
                for p in run.parameters
            ],
        }
        for run in runs
    ]
    record_event(
        session,
        action="bridge.report.create",
        actor=actor,
        entity_type="report",
        entity_id=payload.title[:60],
        detail={"runs": len(runs)},
    )
    return report


__all__ = ["router"]
