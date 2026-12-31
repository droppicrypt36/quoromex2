"""Evidence levels and provenance records.

The central scientific rule of QUOROMEX: a computational prediction is never
the same object as an experimentally demonstrated effect. This module gives the
platform a single vocabulary for that distinction, and every quantitative value
that crosses an engine boundary has to carry it.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class EvidenceLevel(str, Enum):
    """How a value came to exist, ordered from weakest to strongest."""

    ASSUMED = "assumed"
    """Chosen by the modeller to make a simulation run. Carries no biological claim."""

    PREDICTED = "predicted"
    """Output of a computational method (descriptor, docking score, ML model)."""

    LITERATURE_REPORTED = "literature_reported"
    """Reported in a cited publication, not independently reproduced here."""

    CALIBRATED = "calibrated"
    """Fitted to experimental data by an explicit, recorded calibration procedure."""

    EXPERIMENTAL = "experimental"
    """Measured experimentally, with the measurement recorded as evidence."""

    @property
    def rank(self) -> int:
        return _EVIDENCE_RANK[self]

    def supports_quantitative_biological_claim(self) -> bool:
        """True only for levels that may back a quantitative biological claim.

        ``ASSUMED`` and ``PREDICTED`` values may be *used* in a simulation, but
        the simulation is then exploratory: it cannot be reported as a
        quantitative statement about biology.
        """
        return self.rank >= EvidenceLevel.CALIBRATED.rank


_EVIDENCE_RANK: dict[EvidenceLevel, int] = {
    EvidenceLevel.ASSUMED: 0,
    EvidenceLevel.PREDICTED: 1,
    EvidenceLevel.LITERATURE_REPORTED: 2,
    EvidenceLevel.CALIBRATED: 3,
    EvidenceLevel.EXPERIMENTAL: 4,
}


class ValidationStatus(str, Enum):
    """Where a candidate or hypothesis stands in the validation pipeline."""

    UNVALIDATED = "unvalidated"
    IN_SILICO_ONLY = "in_silico_only"
    AWAITING_EXPERIMENTAL = "awaiting_experimental"
    EXPERIMENTALLY_SUPPORTED = "experimentally_supported"
    EXPERIMENTALLY_REFUTED = "experimentally_refuted"
    """Negative results are preserved, never deleted."""


@dataclass(frozen=True, slots=True)
class Provenance:
    """Where a value came from, recorded alongside the value itself."""

    evidence_level: EvidenceLevel
    source: str
    """Free text: method name, dataset identifier, or citation key."""

    method: str | None = None
    """The computation or protocol that produced the value, when applicable."""

    references: tuple[str, ...] = ()
    """DOIs, PMIDs or accessions. Never fabricated: an empty tuple is honest."""

    recorded_at: _dt.datetime = field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc)
    )
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_level": self.evidence_level.value,
            "source": self.source,
            "method": self.method,
            "references": list(self.references),
            "recorded_at": self.recorded_at.isoformat(),
            "notes": self.notes,
        }


def assumed(source: str, notes: str | None = None) -> Provenance:
    """Provenance for a value chosen to make a model run."""
    return Provenance(
        evidence_level=EvidenceLevel.ASSUMED, source=source, notes=notes
    )


def predicted(source: str, method: str, notes: str | None = None) -> Provenance:
    """Provenance for a computational prediction."""
    return Provenance(
        evidence_level=EvidenceLevel.PREDICTED,
        source=source,
        method=method,
        notes=notes,
    )
