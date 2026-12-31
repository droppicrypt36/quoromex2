"""Chemical and protein records.

These are *data records with provenance*, not scientific claims. Every field
that could be mistaken for a measurement carries its source, and nothing is
populated by guessing.
"""

from __future__ import annotations

import datetime as _dt
import re
import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..core.provenance import EvidenceLevel, ValidationStatus


class CompoundOrigin(str, Enum):
    NATURAL_PRODUCT = "natural_product"
    SEMI_SYNTHETIC = "semi_synthetic"
    SYNTHETIC = "synthetic"
    UNKNOWN = "unknown"


class ChemicalClass(str, Enum):
    """Coarse classification. ``UNCLASSIFIED`` is a valid, honest answer."""

    FLAVONOID = "flavonoid"
    TERPENOID = "terpenoid"
    ALKALOID = "alkaloid"
    PHENOLIC_ACID = "phenolic_acid"
    FURANONE = "furanone"
    LACTONE = "lactone"
    PEPTIDE = "peptide"
    OTHER = "other"
    UNCLASSIFIED = "unclassified"


class ScientificReference(BaseModel):
    """A citation. Identifiers are validated in shape and never invented."""

    model_config = ConfigDict(extra="forbid")

    doi: str | None = None
    pmid: str | None = None
    title: str | None = None
    year: int | None = Field(default=None, ge=1600, le=2200)
    url: str | None = None
    note: str | None = None

    @field_validator("doi")
    @classmethod
    def _check_doi(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not re.fullmatch(r"10\.\d{4,9}/\S+", cleaned):
            raise ValueError(f"malformed DOI: {value!r}")
        return cleaned

    @field_validator("pmid")
    @classmethod
    def _check_pmid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned.isdigit():
            raise ValueError(f"malformed PMID: {value!r}")
        return cleaned


class DataProvenance(BaseModel):
    """Where a record's content came from."""

    model_config = ConfigDict(extra="forbid")

    evidence_level: EvidenceLevel = EvidenceLevel.LITERATURE_REPORTED
    source: str = Field(min_length=1, description="Database, dataset or submitter.")
    method: str | None = None
    retrieved_at: _dt.datetime = Field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc)
    )
    notes: str | None = None


class Compound(BaseModel):
    """A chemical compound record."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    name: str = Field(min_length=1, max_length=300)
    smiles: str = Field(min_length=1, max_length=5000, description="Canonical SMILES.")
    inchikey: str | None = Field(default=None, max_length=27)
    molecular_weight: float | None = Field(
        default=None, ge=0, description="g/mol, computed or cited — never guessed."
    )
    chemical_class: ChemicalClass = ChemicalClass.UNCLASSIFIED
    origin: CompoundOrigin = CompoundOrigin.UNKNOWN
    source_organism: str | None = None
    references: list[ScientificReference] = Field(default_factory=list)
    provenance: DataProvenance
    created_at: _dt.datetime = Field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc)
    )

    @field_validator("inchikey")
    @classmethod
    def _check_inchikey(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not re.fullmatch(r"[A-Z]{14}-[A-Z]{10}-[A-Z]", cleaned):
            raise ValueError(
                f"malformed InChIKey {value!r}; expected 14-10-1 block form"
            )
        return cleaned

    @field_validator("smiles")
    @classmethod
    def _check_smiles_shape(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("SMILES must not be empty")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("SMILES must not contain whitespace")
        # Structural validity requires a chemistry toolkit; shape is all that can
        # be checked here, and the descriptor service reports the difference.
        return cleaned


class Protein(BaseModel):
    """A protein record."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    name: str = Field(min_length=1, max_length=300)
    organism: str = Field(min_length=1, max_length=300)
    sequence: str | None = Field(default=None, max_length=100_000)
    accession: str | None = Field(default=None, max_length=64)
    structure_reference: str | None = Field(
        default=None, description="PDB id or AlphaFold DB identifier."
    )
    biological_function: str | None = None
    references: list[ScientificReference] = Field(default_factory=list)
    provenance: DataProvenance
    created_at: _dt.datetime = Field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc)
    )

    @field_validator("sequence")
    @classmethod
    def _check_sequence(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = "".join(value.split()).upper()
        invalid = set(cleaned) - set("ACDEFGHIKLMNPQRSTVWYBXZUO*")
        if invalid:
            raise ValueError(
                "sequence contains non-amino-acid characters: "
                + ", ".join(sorted(invalid))
            )
        return cleaned

    @property
    def length(self) -> int | None:
        return len(self.sequence) if self.sequence else None


class MolecularProperties(BaseModel):
    """Computed descriptors, always labelled with the backend that produced them."""

    model_config = ConfigDict(extra="forbid")

    compound_id: uuid.UUID
    backend: str
    backend_version: str | None = None
    molecular_weight: float | None = None
    logp: float | None = None
    hbd: int | None = Field(default=None, ge=0, description="H-bond donors.")
    hba: int | None = Field(default=None, ge=0, description="H-bond acceptors.")
    tpsa: float | None = Field(default=None, ge=0, description="TPSA in A^2.")
    rotatable_bonds: int | None = Field(default=None, ge=0)
    heavy_atoms: int | None = Field(default=None, ge=0)
    aromatic_rings: int | None = Field(default=None, ge=0)
    fingerprint_bits: int | None = None
    computed_at: _dt.datetime = Field(
        default_factory=lambda: _dt.datetime.now(_dt.timezone.utc)
    )
    evidence_level: EvidenceLevel = EvidenceLevel.PREDICTED
    units: dict[str, str] = Field(
        default_factory=lambda: {
            "molecular_weight": "g/mol",
            "logp": "dimensionless",
            "hbd": "dimensionless",
            "hba": "dimensionless",
            "tpsa": "A^2",
        }
    )

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


__all__ = [
    "Compound",
    "Protein",
    "MolecularProperties",
    "ScientificReference",
    "DataProvenance",
    "ChemicalClass",
    "CompoundOrigin",
    "EvidenceLevel",
    "ValidationStatus",
]
