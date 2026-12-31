"""Evidence-aware candidate prioritization.

What this module ranks is **research priority**: which candidate is most worth
spending experimental effort on next. It does not rank predicted efficacy, and
it cannot: nothing here measures anything.

The scoring rubric is deliberately transparent and auditable — fixed, published
weights over interpretable factors, with missing data penalised rather than
imputed. A candidate with no evidence scores low because it has no evidence,
not because a model decided it was bad.
"""

from __future__ import annotations

import datetime as _dt
import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..core.provenance import EvidenceLevel, ValidationStatus


class SafetyFlag(str, Enum):
    """Recorded safety signals. ``NOT_ASSESSED`` is the honest default."""

    NOT_ASSESSED = "not_assessed"
    NO_KNOWN_CONCERN = "no_known_concern"
    CONCERN_REPORTED = "concern_reported"
    RESTRICTED = "restricted"


class EvidenceRecord(BaseModel):
    """One piece of evidence about a candidate, with its level and source."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    statement: str = Field(min_length=1, max_length=2000)
    evidence_level: EvidenceLevel
    source: str = Field(min_length=1)
    method: str | None = None
    references: list[str] = Field(default_factory=list)
    quantitative_value: float | None = None
    quantitative_unit: str | None = None
    uncertainty: float | None = None
    supports: bool = Field(
        default=True,
        description="False records evidence AGAINST the candidate; never deleted.",
    )
    recorded_at: _dt.datetime = Field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc)
    )

    @model_validator(mode="after")
    def _unit_required_with_value(self) -> "EvidenceRecord":
        # Checked after the whole model is built, so an *omitted* unit is caught
        # as reliably as an empty one.
        if self.quantitative_value is not None and not self.quantitative_unit:
            raise ValueError(
                "a quantitative value requires an explicit unit (or 'dimensionless')"
            )
        return self


class DataQuality(BaseModel):
    """Completeness and traceability of a candidate's record."""

    model_config = ConfigDict(extra="forbid")

    has_structure: bool = False
    has_descriptors: bool = False
    has_references: bool = False
    has_target_protein: bool = False
    has_any_experimental_evidence: bool = False
    reference_count: int = 0
    evidence_count: int = 0

    @property
    def completeness(self) -> float:
        """Fraction of the five traceability criteria satisfied, in [0, 1]."""
        flags = (
            self.has_structure,
            self.has_descriptors,
            self.has_references,
            self.has_target_protein,
            self.has_any_experimental_evidence,
        )
        return sum(1 for f in flags if f) / len(flags)

    def to_dict(self) -> dict[str, Any]:
        payload = self.model_dump(mode="json")
        payload["completeness"] = round(self.completeness, 4)
        return payload


#: Published weights of the research-priority rubric. They sum to 1.0.
PRIORITY_WEIGHTS: dict[str, float] = {
    "evidence_strength": 0.40,
    "data_quality": 0.25,
    "evidence_agreement": 0.20,
    "safety": 0.15,
}

_EVIDENCE_STRENGTH: dict[EvidenceLevel, float] = {
    EvidenceLevel.ASSUMED: 0.0,
    EvidenceLevel.PREDICTED: 0.25,
    EvidenceLevel.LITERATURE_REPORTED: 0.55,
    EvidenceLevel.CALIBRATED: 0.80,
    EvidenceLevel.EXPERIMENTAL: 1.0,
}

_SAFETY_FACTOR: dict[SafetyFlag, float] = {
    SafetyFlag.NOT_ASSESSED: 0.5,
    SafetyFlag.NO_KNOWN_CONCERN: 1.0,
    SafetyFlag.CONCERN_REPORTED: 0.25,
    SafetyFlag.RESTRICTED: 0.0,
}


class PriorityAssessment(BaseModel):
    """The rubric's output, with every contributing term exposed."""

    model_config = ConfigDict(extra="forbid")

    score: float = Field(ge=0.0, le=1.0)
    factors: dict[str, float]
    weights: dict[str, float]
    rationale: list[str]
    uncertainty_note: str
    interpretation: str = (
        "Research priority: how worthwhile further study of this candidate is, "
        "given what is on record. Not a prediction of efficacy or potency."
    )


class Candidate(BaseModel):
    """A molecular candidate under consideration, with everything known about it."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    compound_id: uuid.UUID
    compound_name: str
    target_protein_id: uuid.UUID | None = None
    target_description: str | None = None

    evidence: list[EvidenceRecord] = Field(default_factory=list)
    computational_predictions: list[dict[str, Any]] = Field(default_factory=list)
    model_uncertainty: float | None = Field(
        default=None,
        ge=0.0,
        description="Spread reported by the predictive model, when it reports one.",
    )
    data_quality: DataQuality = Field(default_factory=DataQuality)
    safety: SafetyFlag = SafetyFlag.NOT_ASSESSED
    safety_notes: str | None = None
    validation_status: ValidationStatus = ValidationStatus.UNVALIDATED
    created_at: _dt.datetime = Field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc)
    )
    notes: str | None = None

    # -- Derived, never stored as a claim ---------------------------------
    @property
    def strongest_evidence(self) -> EvidenceLevel:
        supporting = [e.evidence_level for e in self.evidence if e.supports]
        if not supporting:
            return EvidenceLevel.ASSUMED
        return max(supporting, key=lambda level: level.rank)

    @property
    def contradicting_evidence(self) -> list[EvidenceRecord]:
        return [e for e in self.evidence if not e.supports]

    def assess_priority(self) -> PriorityAssessment:
        """Apply the published rubric. Pure function of the record."""
        rationale: list[str] = []

        strength = _EVIDENCE_STRENGTH[self.strongest_evidence]
        rationale.append(
            f"Strongest supporting evidence is {self.strongest_evidence.value} "
            f"(strength {strength:.2f})."
        )

        quality = self.data_quality.completeness
        rationale.append(f"Record completeness {quality:.0%} of five criteria.")

        supporting = sum(1 for e in self.evidence if e.supports)
        against = len(self.contradicting_evidence)
        total = supporting + against
        if total == 0:
            agreement = 0.0
            rationale.append("No evidence on record; agreement term is zero.")
        else:
            agreement = supporting / total
            rationale.append(
                f"{supporting} supporting and {against} contradicting record(s); "
                f"agreement {agreement:.0%}."
            )
            if against:
                rationale.append(
                    "Contradicting evidence is retained and lowers the priority; "
                    "it is never removed from the record."
                )

        safety_factor = _SAFETY_FACTOR[self.safety]
        rationale.append(f"Safety status {self.safety.value} (factor {safety_factor:.2f}).")

        if self.validation_status is ValidationStatus.EXPERIMENTALLY_REFUTED:
            rationale.append(
                "Candidate has been experimentally refuted: priority forced to zero, "
                "record preserved."
            )
            return PriorityAssessment(
                score=0.0,
                factors={
                    "evidence_strength": strength,
                    "data_quality": quality,
                    "evidence_agreement": agreement,
                    "safety": safety_factor,
                },
                weights=dict(PRIORITY_WEIGHTS),
                rationale=rationale,
                uncertainty_note=self._uncertainty_note(),
            )

        factors = {
            "evidence_strength": strength,
            "data_quality": quality,
            "evidence_agreement": agreement,
            "safety": safety_factor,
        }
        score = sum(PRIORITY_WEIGHTS[name] * value for name, value in factors.items())
        return PriorityAssessment(
            score=round(min(max(score, 0.0), 1.0), 6),
            factors=factors,
            weights=dict(PRIORITY_WEIGHTS),
            rationale=rationale,
            uncertainty_note=self._uncertainty_note(),
        )

    def _uncertainty_note(self) -> str:
        if self.model_uncertainty is None:
            return (
                "No model uncertainty reported. Treat any computational value "
                "attached to this candidate as having unquantified error."
            )
        return (
            f"Reported model uncertainty: {self.model_uncertainty:g}. This is the "
            "model's own spread, not experimental error."
        )

    def to_dict(self) -> dict[str, Any]:
        payload = self.model_dump(mode="json")
        payload["strongest_evidence"] = self.strongest_evidence.value
        payload["priority"] = self.assess_priority().model_dump(mode="json")
        payload["data_quality"] = self.data_quality.to_dict()
        return payload


def prioritize(candidates: list[Candidate]) -> list[dict[str, Any]]:
    """Rank candidates by research priority, highest first.

    Ties are broken by evidence strength, then alphabetically, so the ordering
    is deterministic and a re-run produces the same list.
    """
    scored = [(candidate, candidate.assess_priority()) for candidate in candidates]
    scored.sort(
        key=lambda pair: (
            -pair[1].score,
            -_EVIDENCE_STRENGTH[pair[0].strongest_evidence],
            pair[0].compound_name.lower(),
        )
    )
    return [
        {
            "rank": index + 1,
            "candidate_id": str(candidate.id),
            "compound_name": candidate.compound_name,
            "priority_score": assessment.score,
            "strongest_evidence": candidate.strongest_evidence.value,
            "validation_status": candidate.validation_status.value,
            "safety": candidate.safety.value,
            "factors": assessment.factors,
            "rationale": assessment.rationale,
            "uncertainty_note": assessment.uncertainty_note,
        }
        for index, (candidate, assessment) in enumerate(scored)
    ]


__all__ = [
    "Candidate",
    "EvidenceRecord",
    "DataQuality",
    "PriorityAssessment",
    "SafetyFlag",
    "prioritize",
    "PRIORITY_WEIGHTS",
]
