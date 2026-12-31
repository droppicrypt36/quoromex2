"""Biological hypotheses: the only sanctioned link between the two engines."""

from __future__ import annotations

import datetime as _dt
import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..core.provenance import EvidenceLevel, ValidationStatus


class HypothesisStatus(str, Enum):
    PROPOSED = "proposed"
    SIMULATED_EXPLORATORY = "simulated_exploratory"
    """A simulation has been run, but on assumed or predicted parameters."""

    SIMULATED_CALIBRATED = "simulated_calibrated"
    """A simulation has been run on calibrated or experimental parameters."""

    EXPERIMENTALLY_SUPPORTED = "experimentally_supported"
    EXPERIMENTALLY_REFUTED = "experimentally_refuted"
    WITHDRAWN = "withdrawn"


class BiologicalHypothesis(BaseModel):
    """A falsifiable statement connecting molecular evidence to model behaviour.

    A hypothesis is where a molecular finding is allowed to meet the simulator —
    and it meets it as a *question*, carrying the evidence behind it and the
    test that would settle it.
    """

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    title: str = Field(min_length=1, max_length=300)
    statement: str = Field(
        min_length=1,
        max_length=4000,
        description="The hypothesis, stated so that it could be shown false.",
    )
    rationale: str | None = None

    candidate_ids: list[uuid.UUID] = Field(default_factory=list)
    protein_ids: list[uuid.UUID] = Field(default_factory=list)
    supporting_evidence_ids: list[uuid.UUID] = Field(default_factory=list)
    contradicting_evidence_ids: list[uuid.UUID] = Field(default_factory=list)

    model_id: str | None = Field(
        default=None, description="BIO-SIM model used to explore the hypothesis."
    )
    simulation_run_hashes: list[str] = Field(default_factory=list)

    status: HypothesisStatus = HypothesisStatus.PROPOSED
    validation_status: ValidationStatus = ValidationStatus.UNVALIDATED

    proposed_experimental_test: str | None = Field(
        default=None,
        description=(
            "What measurement would support or refute this. Describes the kind "
            "of measurement; it is not a laboratory protocol."
        ),
    )

    created_at: _dt.datetime = Field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc)
    )
    updated_at: _dt.datetime | None = None
    notes: str | None = None

    @property
    def is_falsifiable(self) -> bool:
        """A hypothesis with no proposed test is not yet usable research."""
        return bool(self.proposed_experimental_test)

    def quantitative_claim_permitted(self, parameter_evidence: EvidenceLevel) -> bool:
        """Whether this hypothesis may be stated quantitatively.

        Only when the simulation behind it ran on parameters that are at least
        calibrated. Everything weaker supports a qualitative, exploratory
        statement and nothing more.
        """
        return parameter_evidence.supports_quantitative_biological_claim()

    def to_dict(self) -> dict[str, Any]:
        payload = self.model_dump(mode="json")
        payload["is_falsifiable"] = self.is_falsifiable
        payload["has_contradicting_evidence"] = bool(self.contradicting_evidence_ids)
        return payload


__all__ = ["BiologicalHypothesis", "HypothesisStatus"]
