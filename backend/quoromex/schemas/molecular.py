"""Request and response schemas for the MOLECULAR API."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field

from ..core.provenance import EvidenceLevel, ValidationStatus
from ..molecular.candidates import SafetyFlag
from ..molecular.records import ChemicalClass, CompoundOrigin, ScientificReference


class ProvenanceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_level: EvidenceLevel = EvidenceLevel.LITERATURE_REPORTED
    source: str = Field(min_length=1, description="Required: where this record came from.")
    method: str | None = None
    notes: str | None = None


class CompoundIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=300)
    smiles: str = Field(min_length=1, max_length=5000)
    inchikey: str | None = None
    molecular_weight: float | None = Field(default=None, ge=0)
    chemical_class: ChemicalClass = ChemicalClass.UNCLASSIFIED
    origin: CompoundOrigin = CompoundOrigin.UNKNOWN
    source_organism: str | None = None
    references: list[ScientificReference] = Field(default_factory=list)
    provenance: ProvenanceIn
    compute_descriptors: bool = Field(
        default=True,
        description="Compute RDKit descriptors on creation, when the backend is available.",
    )


class ProteinIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=300)
    organism: str = Field(min_length=1, max_length=300)
    sequence: str | None = None
    accession: str | None = None
    structure_reference: str | None = None
    biological_function: str | None = None
    references: list[ScientificReference] = Field(default_factory=list)
    provenance: ProvenanceIn


class DescriptorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    smiles: str = Field(min_length=1, max_length=5000)
    name: str = Field(default="query compound", max_length=300)


class SimilarityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query_smiles: str = Field(min_length=1, max_length=5000)
    threshold: float = Field(default=0.0, ge=0.0, le=1.0)
    limit: int = Field(default=25, ge=1, le=500)


class EvidenceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=2000)
    evidence_level: EvidenceLevel
    source: str = Field(min_length=1)
    method: str | None = None
    references: list[str] = Field(default_factory=list)
    quantitative_value: float | None = None
    quantitative_unit: str | None = None
    uncertainty: float | None = None
    supports: bool = True


class CandidateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    compound_id: uuid.UUID
    target_protein_id: uuid.UUID | None = None
    target_description: str | None = None
    evidence: list[EvidenceIn] = Field(default_factory=list)
    model_uncertainty: float | None = Field(default=None, ge=0)
    safety: SafetyFlag = SafetyFlag.NOT_ASSESSED
    safety_notes: str | None = None
    validation_status: ValidationStatus = ValidationStatus.UNVALIDATED
    notes: str | None = None


__all__ = [
    "ProvenanceIn",
    "CompoundIn",
    "ProteinIn",
    "DescriptorRequest",
    "SimilarityRequest",
    "EvidenceIn",
    "CandidateIn",
]
