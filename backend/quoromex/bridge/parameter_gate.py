"""The parameter provenance gate.

This is the mechanism behind the platform's central rule: a molecular
prediction must never silently become a biological simulation parameter.

Any attempt to turn molecular evidence into a model parameter passes through
:func:`derive_parameter`, which either

* returns a parameter marked ``ASSUMED`` and flagged exploratory, when the
  evidence is a prediction, or
* returns a parameter marked ``CALIBRATED``/``EXPERIMENTAL``, but only when an
  explicit :class:`CalibrationRecord` documents how the value was obtained.

There is no third path, and nothing in the codebase constructs a calibrated
parameter without a calibration record.
"""

from __future__ import annotations

import datetime as _dt
import uuid
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..biosim.parameters import Parameter, ParameterSpec
from ..core.provenance import EvidenceLevel, Provenance


class ProvenanceViolation(RuntimeError):
    """Raised on an attempt to claim stronger evidence than the record supports."""


class CalibrationRecord(BaseModel):
    """Documentation of how a parameter value was obtained from data.

    Without one of these, a parameter cannot be marked calibrated. The fields
    are the minimum an independent reader needs to judge the calibration.
    """

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    parameter_name: str = Field(min_length=1)
    value: float
    unit: str = Field(min_length=1)

    dataset_identifier: str = Field(
        min_length=1, description="The experimental dataset fitted, named so it can be found."
    )
    measurement_description: str = Field(
        min_length=1, description="What was measured, in what system, by what assay."
    )
    procedure: str = Field(
        min_length=1,
        description="Fitting or estimation procedure, including the objective function.",
    )
    uncertainty: float | None = Field(
        default=None, description="Standard error or confidence interval half-width."
    )
    uncertainty_kind: str | None = None
    references: list[str] = Field(default_factory=list)
    performed_by: str | None = None
    performed_at: _dt.datetime = Field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc)
    )
    independent_of_prediction: bool = Field(
        default=True,
        description=(
            "False when the calibration data came from the same computational "
            "pipeline that produced the prediction; such a calibration is "
            "circular and is rejected."
        ),
    )

    def as_provenance(self, evidence_level: EvidenceLevel) -> Provenance:
        return Provenance(
            evidence_level=evidence_level,
            source=self.dataset_identifier,
            method=self.procedure,
            references=tuple(self.references),
            notes=(
                f"{self.measurement_description}"
                + (
                    f"; uncertainty {self.uncertainty:g}"
                    f" ({self.uncertainty_kind or 'unspecified kind'})"
                    if self.uncertainty is not None
                    else "; uncertainty not reported"
                )
            ),
        )


@dataclass(frozen=True, slots=True)
class DerivedParameter:
    """A parameter produced by the gate, with the gate's verdict attached."""

    parameter: Parameter
    exploratory: bool
    """True when the value may not back a quantitative biological claim."""

    verdict: str
    calibration_id: uuid.UUID | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "parameter": self.parameter.to_dict(),
            "exploratory": self.exploratory,
            "verdict": self.verdict,
            "calibration_id": str(self.calibration_id) if self.calibration_id else None,
        }


def derive_parameter(
    spec: ParameterSpec,
    value: float,
    source_evidence: EvidenceLevel,
    source_description: str,
    calibration: CalibrationRecord | None = None,
    method: str | None = None,
) -> DerivedParameter:
    """Turn a value from the molecular side into a simulation parameter.

    ``source_evidence`` describes where the value came from. Claiming
    ``CALIBRATED`` or ``EXPERIMENTAL`` without a matching, non-circular
    :class:`CalibrationRecord` raises :class:`ProvenanceViolation`.
    """
    if source_evidence.supports_quantitative_biological_claim():
        if calibration is None:
            raise ProvenanceViolation(
                f"{spec.name}: evidence level {source_evidence.value!r} requires a "
                "CalibrationRecord documenting the dataset, measurement and "
                "procedure. A prediction cannot be promoted by assertion."
            )
        if calibration.parameter_name != spec.name:
            raise ProvenanceViolation(
                f"calibration record is for {calibration.parameter_name!r}, "
                f"not {spec.name!r}"
            )
        if calibration.unit != spec.unit:
            raise ProvenanceViolation(
                f"{spec.name}: calibration unit {calibration.unit!r} does not match "
                f"the model's declared unit {spec.unit!r}"
            )
        if not calibration.independent_of_prediction:
            raise ProvenanceViolation(
                f"{spec.name}: calibration is not independent of the prediction it "
                "would validate; this is circular and is rejected"
            )
        if calibration.value != value:
            raise ProvenanceViolation(
                f"{spec.name}: value {value} does not match the calibrated value "
                f"{calibration.value}"
            )
        parameter = Parameter(
            spec=spec,
            value=value,
            provenance=calibration.as_provenance(source_evidence),
        )
        return DerivedParameter(
            parameter=parameter,
            exploratory=False,
            verdict=(
                f"Accepted as {source_evidence.value}: calibration "
                f"{calibration.id} documents dataset {calibration.dataset_identifier!r}."
            ),
            calibration_id=calibration.id,
        )

    # Predictions, literature values and assumptions all enter as exploratory.
    provenance = Provenance(
        evidence_level=EvidenceLevel.ASSUMED
        if source_evidence is EvidenceLevel.ASSUMED
        else source_evidence,
        source=source_description,
        method=method,
        notes=(
            "Entered the simulator as an exploratory value. It cannot support a "
            "quantitative biological claim without an independent calibration."
        ),
    )
    parameter = Parameter(spec=spec, value=value, provenance=provenance)
    return DerivedParameter(
        parameter=parameter,
        exploratory=True,
        verdict=(
            f"Accepted as exploratory: source evidence {source_evidence.value!r} is "
            "below the calibration threshold. Simulations using it describe the "
            "model, not the organism."
        ),
    )


def claim_permitted(parameters_evidence: EvidenceLevel) -> tuple[bool, str]:
    """Whether a quantitative biological claim may be made, and why."""
    if parameters_evidence.supports_quantitative_biological_claim():
        return True, (
            "All parameters are calibrated or experimental; quantitative "
            "statements about the modelled system are permitted, scoped to the "
            "calibration data."
        )
    return False, (
        f"Weakest parameter evidence is {parameters_evidence.value!r}. Results may "
        "be reported as model behaviour and as hypotheses, not as quantitative "
        "statements about biology."
    )


__all__ = [
    "CalibrationRecord",
    "DerivedParameter",
    "derive_parameter",
    "claim_permitted",
    "ProvenanceViolation",
]
