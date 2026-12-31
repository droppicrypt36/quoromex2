"""Database models.

Every scientific table carries provenance columns: nothing is stored without a
record of where it came from and what evidential weight it has.
"""

from __future__ import annotations

import datetime as _dt
import uuid
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, GUID, JSONVariant


def _utcnow() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


class TimestampMixin:
    created_at: Mapped[_dt.datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_at: Mapped[_dt.datetime | None] = mapped_column(
        DateTime(timezone=True), onupdate=_utcnow, nullable=True
    )


class ProvenanceMixin:
    """Columns every scientific record must fill in."""

    evidence_level: Mapped[str] = mapped_column(String(32), nullable=False)
    data_source: Mapped[str] = mapped_column(String(500), nullable=False)
    method: Mapped[str | None] = mapped_column(String(500), nullable=True)
    provenance_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        JSONVariant, nullable=True
    )


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(String(32), default="researcher", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ScientificPublication(Base, TimestampMixin):
    __tablename__ = "scientific_publications"
    __table_args__ = (UniqueConstraint("doi", name="uq_publication_doi"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    doi: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pmid: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)


class Molecule(Base, TimestampMixin, ProvenanceMixin):
    __tablename__ = "molecules"
    __table_args__ = (
        UniqueConstraint("inchikey", name="uq_molecule_inchikey"),
        Index("ix_molecule_name", "name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    smiles: Mapped[str] = mapped_column(Text, nullable=False)
    inchikey: Mapped[str | None] = mapped_column(String(27), nullable=True)
    molecular_weight: Mapped[float | None] = mapped_column(Float, nullable=True)
    chemical_class: Mapped[str] = mapped_column(
        String(64), default="unclassified", nullable=False
    )
    origin: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    source_organism: Mapped[str | None] = mapped_column(String(300), nullable=True)

    properties: Mapped[list["MolecularPropertyRecord"]] = relationship(
        back_populates="molecule", cascade="all, delete-orphan"
    )


class Protein(Base, TimestampMixin, ProvenanceMixin):
    __tablename__ = "proteins"
    __table_args__ = (Index("ix_protein_organism", "organism"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    organism: Mapped[str] = mapped_column(String(300), nullable=False)
    sequence: Mapped[str | None] = mapped_column(Text, nullable=True)
    accession: Mapped[str | None] = mapped_column(String(64), nullable=True)
    structure_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    biological_function: Mapped[str | None] = mapped_column(Text, nullable=True)


class MolecularPropertyRecord(Base, TimestampMixin):
    __tablename__ = "molecular_properties"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    molecule_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("molecules.id", ondelete="CASCADE"), nullable=False
    )
    backend: Mapped[str] = mapped_column(String(64), nullable=False)
    backend_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_level: Mapped[str] = mapped_column(
        String(32), default="predicted", nullable=False
    )
    values: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    units: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)

    molecule: Mapped[Molecule] = relationship(back_populates="properties")


class ScientificEvidence(Base, TimestampMixin, ProvenanceMixin):
    __tablename__ = "scientific_evidence"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    molecule_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("molecules.id", ondelete="SET NULL"), nullable=True
    )
    protein_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("proteins.id", ondelete="SET NULL"), nullable=True
    )
    publication_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("scientific_publications.id", ondelete="SET NULL"), nullable=True
    )
    quantitative_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    quantitative_unit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    uncertainty: Mapped[float | None] = mapped_column(Float, nullable=True)
    supports: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    """False marks evidence against. Negative results are preserved."""


class InteractionAnalysisRecord(Base, TimestampMixin, ProvenanceMixin):
    __tablename__ = "interaction_analyses"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    molecule_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("molecules.id", ondelete="CASCADE"), nullable=False
    )
    protein_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("proteins.id", ondelete="CASCADE"), nullable=False
    )
    analysis_method: Mapped[str] = mapped_column(String(32), nullable=False)
    engine: Mapped[str] = mapped_column(String(64), nullable=False)
    engine_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_units: Mapped[str | None] = mapped_column(String(64), nullable=True)
    uncertainty: Mapped[float | None] = mapped_column(Float, nullable=True)
    settings: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant, nullable=True)


class CandidateRecord(Base, TimestampMixin):
    __tablename__ = "candidates"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    molecule_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("molecules.id", ondelete="CASCADE"), nullable=False
    )
    target_protein_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("proteins.id", ondelete="SET NULL"), nullable=True
    )
    validation_status: Mapped[str] = mapped_column(
        String(40), default="unvalidated", nullable=False
    )
    safety: Mapped[str] = mapped_column(String(32), default="not_assessed", nullable=False)
    safety_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_uncertainty: Mapped[float | None] = mapped_column(Float, nullable=True)
    priority_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    priority_breakdown: Mapped[dict[str, Any] | None] = mapped_column(
        JSONVariant, nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class SimulationModel(Base, TimestampMixin):
    __tablename__ = "simulation_models"
    __table_args__ = (
        UniqueConstraint("model_id", "version", name="uq_simulation_model_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    schema_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    """The component and parameter schema as of this version."""


class SimulationRun(Base, TimestampMixin):
    __tablename__ = "simulation_runs"
    __table_args__ = (Index("ix_simulation_run_hash", "run_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    model_version: Mapped[str] = mapped_column(String(32), nullable=False)
    run_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    initial_conditions: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    environment: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    solver_success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    stability_ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    stability_report: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    weakest_evidence_level: Mapped[str] = mapped_column(String(32), nullable=False)
    quantitative_claim_supported: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        GUID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    parameters: Mapped[list["SimulationParameter"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    results: Mapped[list["SimulationResultRecord"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class SimulationParameter(Base, TimestampMixin, ProvenanceMixin):
    __tablename__ = "simulation_parameters"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("simulation_runs.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(64), nullable=False)
    """Never null: a parameter declares its unit or declares itself dimensionless."""

    calibration_id: Mapped[uuid.UUID | None] = mapped_column(GUID, nullable=True)

    run: Mapped[SimulationRun] = relationship(back_populates="parameters")


class SimulationResultRecord(Base, TimestampMixin):
    __tablename__ = "simulation_results"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        GUID, ForeignKey("simulation_runs.id", ondelete="CASCADE"), nullable=False
    )
    variable: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), default="state", nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    series: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant, nullable=True)

    run: Mapped[SimulationRun] = relationship(back_populates="results")


class BiologicalHypothesisRecord(Base, TimestampMixin):
    __tablename__ = "biological_hypotheses"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="proposed", nullable=False)
    validation_status: Mapped[str] = mapped_column(
        String(40), default="unvalidated", nullable=False
    )
    model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    proposed_experimental_test: Mapped[str | None] = mapped_column(Text, nullable=True)
    linked_ids: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant, nullable=True)


class ModelVersion(Base, TimestampMixin):
    __tablename__ = "model_versions"

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    subject: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    change_summary: Mapped[str] = mapped_column(Text, nullable=False)
    superseded_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_created_at", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(GUID, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[_dt.datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    actor: Mapped[str | None] = mapped_column(String(200), nullable=True)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant, nullable=True)


__all__ = [
    "Base",
    "User",
    "Molecule",
    "Protein",
    "MolecularPropertyRecord",
    "ScientificPublication",
    "ScientificEvidence",
    "InteractionAnalysisRecord",
    "CandidateRecord",
    "SimulationModel",
    "SimulationRun",
    "SimulationParameter",
    "SimulationResultRecord",
    "BiologicalHypothesisRecord",
    "ModelVersion",
    "AuditEvent",
]
