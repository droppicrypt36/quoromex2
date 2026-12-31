"""Request and response schemas for the BIO-SIM API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..biosim.engine import SUPPORTED_METHODS


class SolverSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    duration: float = Field(default=48.0, gt=0, description="Horizon in hours.")
    n_points: int = Field(default=481, ge=2, le=50_000)
    method: str = Field(default="LSODA")
    rtol: float = Field(default=1e-8, gt=0, lt=1)
    atol: float = Field(default=1e-10, gt=0)
    max_step: float | None = Field(default=None, gt=0)

    def validated_method(self) -> str:
        if self.method not in SUPPORTED_METHODS:
            raise ValueError(
                f"unsupported method {self.method!r}; expected one of {SUPPORTED_METHODS}"
            )
        return self.method


class SimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str = Field(description="Registered model identifier.")
    model_version: str | None = None
    initial_conditions: dict[str, float] = Field(
        description="One entry per state variable of the chosen model."
    )
    parameters: dict[str, float] = Field(
        default_factory=dict,
        description="Overrides for the model's declared parameters; defaults apply otherwise.",
    )
    settings: SolverSettingsIn = Field(default_factory=SolverSettingsIn)
    include_series: bool = Field(
        default=True, description="Return the full time series, not just summaries."
    )
    persist: bool = Field(default=True, description="Record the run in the database.")


class SensitivityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str
    model_version: str | None = None
    initial_conditions: dict[str, float]
    parameters: dict[str, float] = Field(default_factory=dict)
    metric: str = Field(default="final_V")
    relative_step: float = Field(default=0.05, gt=0, lt=1)
    parameters_to_vary: list[str] | None = None
    settings: SolverSettingsIn = Field(default_factory=SolverSettingsIn)


class ScenarioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    parameters: dict[str, float] = Field(default_factory=dict)
    initial_conditions: dict[str, float] | None = None


class ScenarioComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str
    model_version: str | None = None
    initial_conditions: dict[str, float]
    parameters: dict[str, float] = Field(default_factory=dict)
    scenarios: list[ScenarioIn] = Field(min_length=1)
    metrics: list[str] | None = None
    settings: SolverSettingsIn = Field(default_factory=SolverSettingsIn)
    include_series: bool = Field(default=False)


class ModelSummary(BaseModel):
    model_id: str
    version: str
    title: str
    summary: str
    tags: list[str] = Field(default_factory=list)
    versions: list[str] = Field(default_factory=list)
    is_latest: bool = True


class SimulationResponse(BaseModel):
    """Simulation output. ``interpretation_notice`` is part of the payload."""

    model_config = ConfigDict(extra="allow")

    model_id: str
    model_version: str
    run_hash: str
    solver_success: bool
    solver_message: str
    settings: dict[str, Any]
    initial_conditions: dict[str, float]
    parameters: dict[str, Any]
    stability: dict[str, Any]
    summary: dict[str, Any]
    environment: dict[str, str]
    evidence_level: str
    quantitative_biological_claim_supported: bool
    interpretation_notice: str
    time: list[float] | None = None
    states: dict[str, list[float]] | None = None
    algebraic: dict[str, list[float]] | None = None
    persisted_run_id: str | None = None


__all__ = [
    "SolverSettingsIn",
    "SimulationRequest",
    "SensitivityRequest",
    "ScenarioIn",
    "ScenarioComparisonRequest",
    "ModelSummary",
    "SimulationResponse",
]
