"""BIO-SIM endpoints: models, simulations, sensitivity, scenarios, results."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, Response, status

from ...biosim.engine import (
    QuorumSimulationEngine,
    SimulationError,
    SimulationResult,
    SimulationSettings,
)
from ...biosim.export import result_to_csv
from ...biosim.parameters import ParameterError
from ...biosim.scenarios import Scenario, compare_scenarios
from ...biosim.sensitivity import available_metrics, local_sensitivity
from ...core.audit import record_event
from ...core.registry import ModelNotFound, registry
from ...db.models import SimulationParameter, SimulationResultRecord, SimulationRun
from ...logging_conf import get_logger
from ...schemas.biosim import (
    ModelSummary,
    ScenarioComparisonRequest,
    SensitivityRequest,
    SimulationRequest,
    SolverSettingsIn,
)
from ..deps import ActorDep, SessionDep, SettingsDep

router = APIRouter(prefix="/biosim", tags=["BIO-SIM"])
logger = get_logger("api.biosim")


def _resolve(model_id: str, version: str | None) -> QuorumSimulationEngine:
    try:
        return registry.build(model_id, version)
    except ModelNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


def _settings(payload: SolverSettingsIn, limits) -> SimulationSettings:
    if payload.duration > limits.max_simulation_duration_hours:
        raise HTTPException(
            status_code=422,
            detail=(
                f"duration {payload.duration} exceeds the configured maximum "
                f"{limits.max_simulation_duration_hours} hours"
            ),
        )
    if payload.n_points > limits.max_simulation_points:
        raise HTTPException(
            status_code=422,
            detail=(
                f"n_points {payload.n_points} exceeds the configured maximum "
                f"{limits.max_simulation_points}"
            ),
        )
    try:
        return SimulationSettings(
            duration=payload.duration,
            n_points=payload.n_points,
            method=payload.validated_method(),
            rtol=payload.rtol,
            atol=payload.atol,
            max_step=payload.max_step,
        )
    except (SimulationError, ValueError) as exc:
        raise HTTPException(
            status_code=422, detail=str(exc)
        ) from exc


def _run(engine: QuorumSimulationEngine, conditions, parameters, settings) -> SimulationResult:
    try:
        return engine.simulate(conditions, parameters, settings)
    except (SimulationError, ParameterError) as exc:
        raise HTTPException(
            status_code=422, detail=str(exc)
        ) from exc


def _persist(session: SessionDep, result: SimulationResult, actor: str) -> uuid.UUID:
    run = SimulationRun(
        model_id=result.model_id,
        model_version=result.model_version,
        run_hash=result.run_hash,
        initial_conditions=result.initial_conditions,
        settings=result.settings.to_dict(),
        environment=result.environment,
        solver_success=result.solver_success,
        stability_ok=result.stability.ok,
        stability_report=result.stability.to_dict(),
        weakest_evidence_level=result.evidence_level.value,
        quantitative_claim_supported=result.quantitative_biological_claim_supported,
    )
    session.add(run)
    session.flush()
    for name, parameter in result.parameters.items():
        session.add(
            SimulationParameter(
                run_id=run.id,
                name=name,
                value=parameter.value,
                unit=parameter.unit,
                evidence_level=parameter.evidence_level.value,
                data_source=parameter.provenance.source,
                method=parameter.provenance.method,
                provenance_metadata=parameter.provenance.to_dict(),
            )
        )
    summary = result.summary()
    for variable in result.states:
        session.add(
            SimulationResultRecord(
                run_id=run.id, variable=variable, kind="state", summary=summary[variable]
            )
        )
    for variable in result.algebraic:
        session.add(
            SimulationResultRecord(
                run_id=run.id,
                variable=variable,
                kind="algebraic",
                summary=summary[variable],
            )
        )
    record_event(
        session,
        action="biosim.simulation.run",
        actor=actor,
        entity_type="simulation_run",
        entity_id=str(run.id),
        detail={"run_hash": result.run_hash, "model_id": result.model_id},
    )
    return run.id


@router.get("/models", response_model=list[ModelSummary])
def list_models(_: ActorDep) -> list[dict]:
    """Every registered model, latest version first."""
    return registry.list_models()


@router.get("/models/{model_id}")
def describe_model(model_id: str, _: ActorDep, version: str | None = None) -> dict:
    """A model's components, state variables and full parameter schema."""
    engine = _resolve(model_id, version)
    description = engine.describe()
    description["available_metrics"] = sorted(available_metrics(engine))
    return description


@router.post("/simulations", status_code=status.HTTP_201_CREATED)
def run_simulation(
    payload: SimulationRequest,
    session: SessionDep,
    actor: ActorDep,
    limits: SettingsDep,
) -> dict:
    """Run one simulation and, by default, record it."""
    engine = _resolve(payload.model_id, payload.model_version)
    settings = _settings(payload.settings, limits)
    result = _run(engine, payload.initial_conditions, payload.parameters, settings)
    body = result.to_dict(include_series=payload.include_series)
    if payload.persist:
        body["persisted_run_id"] = str(_persist(session, result, actor))
    else:
        body["persisted_run_id"] = None
    return body


@router.post("/sensitivity")
def run_sensitivity(
    payload: SensitivityRequest,
    session: SessionDep,
    actor: ActorDep,
    limits: SettingsDep,
) -> dict:
    """One-at-a-time local sensitivity around the supplied parameter point."""
    engine = _resolve(payload.model_id, payload.model_version)
    settings = _settings(payload.settings, limits)
    try:
        report = local_sensitivity(
            engine=engine,
            initial_conditions=payload.initial_conditions,
            parameter_values=payload.parameters,
            metric=payload.metric,
            relative_step=payload.relative_step,
            settings=settings,
            parameters_to_vary=payload.parameters_to_vary,
        )
    except (ValueError, SimulationError, ParameterError) as exc:
        raise HTTPException(
            status_code=422, detail=str(exc)
        ) from exc
    record_event(
        session,
        action="biosim.sensitivity.run",
        actor=actor,
        entity_type="model",
        entity_id=payload.model_id,
        detail={"metric": payload.metric, "relative_step": payload.relative_step},
    )
    return report.to_dict()


@router.post("/scenarios/compare")
def compare(
    payload: ScenarioComparisonRequest,
    session: SessionDep,
    actor: ActorDep,
    limits: SettingsDep,
) -> dict:
    """Run a baseline and several scenarios under identical numerics."""
    if len(payload.scenarios) > limits.max_scenarios_per_request:
        raise HTTPException(
            status_code=422,
            detail=(
                f"{len(payload.scenarios)} scenarios requested; the configured "
                f"maximum is {limits.max_scenarios_per_request}"
            ),
        )
    engine = _resolve(payload.model_id, payload.model_version)
    settings = _settings(payload.settings, limits)
    scenarios = [
        Scenario(
            name=item.name,
            description=item.description,
            parameter_values=item.parameters,
            initial_conditions=item.initial_conditions,
        )
        for item in payload.scenarios
    ]
    try:
        comparison = compare_scenarios(
            engine=engine,
            baseline_initial_conditions=payload.initial_conditions,
            scenarios=scenarios,
            baseline_parameter_values=payload.parameters,
            settings=settings,
            metrics=payload.metrics,
        )
    except (ValueError, SimulationError, ParameterError) as exc:
        raise HTTPException(
            status_code=422, detail=str(exc)
        ) from exc

    body = comparison.to_dict()
    if payload.include_series:
        body["series"] = {
            name: {
                "time": result.time.tolist(),
                **{k: v.tolist() for k, v in result.states.items()},
                **{k: v.tolist() for k, v in result.algebraic.items()},
            }
            for name, result in comparison.results.items()
        }
    record_event(
        session,
        action="biosim.scenarios.compare",
        actor=actor,
        entity_type="model",
        entity_id=payload.model_id,
        detail={"scenarios": [s.name for s in scenarios]},
    )
    return body


@router.post("/simulations/export.csv")
def export_simulation_csv(
    payload: SimulationRequest, actor: ActorDep, limits: SettingsDep
) -> Response:
    """Run a simulation and return CSV with a traceable metadata header."""
    engine = _resolve(payload.model_id, payload.model_version)
    settings = _settings(payload.settings, limits)
    result = _run(engine, payload.initial_conditions, payload.parameters, settings)
    csv_text = result_to_csv(result)
    filename = f"quoromex_{result.model_id.replace('.', '_')}_{result.run_hash[:12]}.csv"
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/results")
def list_runs(
    session: SessionDep,
    _: ActorDep,
    limit: int = Query(default=50, ge=1, le=500),
    model_id: str | None = None,
) -> dict:
    """Recorded simulation runs, most recent first."""
    query = session.query(SimulationRun).order_by(SimulationRun.created_at.desc())
    if model_id:
        query = query.filter(SimulationRun.model_id == model_id)
    runs = query.limit(limit).all()
    return {
        "count": len(runs),
        "runs": [
            {
                "id": str(run.id),
                "model_id": run.model_id,
                "model_version": run.model_version,
                "run_hash": run.run_hash,
                "created_at": run.created_at.isoformat(),
                "solver_success": run.solver_success,
                "stability_ok": run.stability_ok,
                "weakest_evidence_level": run.weakest_evidence_level,
                "quantitative_claim_supported": run.quantitative_claim_supported,
            }
            for run in runs
        ],
    }


@router.get("/results/{run_id}")
def get_run(run_id: uuid.UUID, session: SessionDep, _: ActorDep) -> dict:
    """One recorded run with its parameters, units and provenance."""
    run = session.get(SimulationRun, run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"no run {run_id}"
        )
    return {
        "id": str(run.id),
        "model_id": run.model_id,
        "model_version": run.model_version,
        "run_hash": run.run_hash,
        "created_at": run.created_at.isoformat(),
        "initial_conditions": run.initial_conditions,
        "settings": run.settings,
        "environment": run.environment,
        "solver_success": run.solver_success,
        "stability": run.stability_report,
        "weakest_evidence_level": run.weakest_evidence_level,
        "quantitative_claim_supported": run.quantitative_claim_supported,
        "parameters": [
            {
                "name": p.name,
                "value": p.value,
                "unit": p.unit,
                "evidence_level": p.evidence_level,
                "source": p.data_source,
                "method": p.method,
            }
            for p in run.parameters
        ],
        "results": [
            {"variable": r.variable, "kind": r.kind, "summary": r.summary}
            for r in run.results
        ],
    }


__all__ = ["router"]
