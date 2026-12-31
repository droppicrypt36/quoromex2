"""MOLECULAR endpoints: compounds, proteins, analytics, candidates."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, status

from ...core.audit import record_event
from ...core.provenance import EvidenceLevel
from ...db.models import (
    CandidateRecord,
    MolecularPropertyRecord,
    Molecule,
    ScientificEvidence,
)
from ...db.models import Protein as ProteinRow
from ...molecular.candidates import (
    PRIORITY_WEIGHTS,
    Candidate,
    EvidenceRecord,
    prioritize,
)
from ...molecular.descriptors import (
    BackendUnavailable,
    DescriptorService,
    InvalidStructure,
    backend_status,
)
from ...molecular.interactions import interaction_registry
from ...molecular.records import Compound, DataProvenance, Protein
from ...molecular.similarity import SimilarityService
from ...schemas.molecular import (
    CandidateIn,
    CompoundIn,
    DescriptorRequest,
    ProteinIn,
    SimilarityRequest,
)
from ..deps import ActorDep, SessionDep

router = APIRouter(tags=["MOLECULAR"])


def _unavailable(exc: BackendUnavailable) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "error": str(exc),
            "backend": backend_status().to_dict(),
            "note": "No descriptor values are produced without a chemistry toolkit.",
        },
    )


def _row_to_compound(row: Molecule) -> Compound:
    return Compound(
        id=row.id,
        name=row.name,
        smiles=row.smiles,
        inchikey=row.inchikey,
        molecular_weight=row.molecular_weight,
        chemical_class=row.chemical_class,
        origin=row.origin,
        source_organism=row.source_organism,
        provenance=DataProvenance(
            evidence_level=EvidenceLevel(row.evidence_level),
            source=row.data_source,
            method=row.method,
        ),
    )


# -- Compounds ------------------------------------------------------------
@router.post("/molecules", status_code=status.HTTP_201_CREATED)
def create_compound(payload: CompoundIn, session: SessionDep, actor: ActorDep) -> dict:
    """Register a compound, optionally computing descriptors on creation."""
    compound = Compound(
        name=payload.name,
        smiles=payload.smiles,
        inchikey=payload.inchikey,
        molecular_weight=payload.molecular_weight,
        chemical_class=payload.chemical_class,
        origin=payload.origin,
        source_organism=payload.source_organism,
        references=payload.references,
        provenance=DataProvenance(
            evidence_level=payload.provenance.evidence_level,
            source=payload.provenance.source,
            method=payload.provenance.method,
            notes=payload.provenance.notes,
        ),
    )

    service = DescriptorService()
    properties = None
    descriptor_note = None
    if payload.compute_descriptors:
        if not service.available:
            descriptor_note = (
                "Descriptors not computed: no chemistry backend available "
                f"({backend_status().install_hint})."
            )
        else:
            try:
                properties = service.compute(compound)
            except InvalidStructure as exc:
                raise HTTPException(
                    status_code=422, detail=str(exc)
                ) from exc
            # Canonicalise only what the toolkit actually confirmed.
            compound.smiles = service.backend.canonical_smiles(compound.smiles)
            if compound.inchikey is None:
                compound.inchikey = service.backend.inchikey(compound.smiles)
            if compound.molecular_weight is None:
                compound.molecular_weight = properties.molecular_weight

    row = Molecule(
        id=compound.id,
        name=compound.name,
        smiles=compound.smiles,
        inchikey=compound.inchikey,
        molecular_weight=compound.molecular_weight,
        chemical_class=compound.chemical_class.value,
        origin=compound.origin.value,
        source_organism=compound.source_organism,
        evidence_level=compound.provenance.evidence_level.value,
        data_source=compound.provenance.source,
        method=compound.provenance.method,
        provenance_metadata={
            "notes": compound.provenance.notes,
            "references": [r.model_dump(mode="json") for r in compound.references],
        },
    )
    session.add(row)
    session.flush()

    if properties is not None:
        session.add(
            MolecularPropertyRecord(
                molecule_id=row.id,
                backend=properties.backend,
                backend_version=properties.backend_version,
                evidence_level=properties.evidence_level.value,
                values=properties.model_dump(
                    mode="json",
                    include={
                        "molecular_weight",
                        "logp",
                        "hbd",
                        "hba",
                        "tpsa",
                        "rotatable_bonds",
                        "heavy_atoms",
                        "aromatic_rings",
                    },
                ),
                units=properties.units,
            )
        )
    record_event(
        session,
        action="molecular.compound.create",
        actor=actor,
        entity_type="molecule",
        entity_id=str(row.id),
        detail={"name": row.name},
    )
    return {
        "compound": compound.model_dump(mode="json"),
        "properties": properties.to_dict() if properties else None,
        "descriptor_note": descriptor_note,
    }


@router.get("/molecules")
def list_compounds(
    session: SessionDep,
    _: ActorDep,
    search: str | None = Query(default=None, description="Case-insensitive name match."),
    limit: int = Query(default=100, ge=1, le=1000),
) -> dict:
    query = session.query(Molecule).order_by(Molecule.created_at.desc())
    if search:
        query = query.filter(Molecule.name.ilike(f"%{search}%"))
    rows = query.limit(limit).all()
    return {
        "count": len(rows),
        "molecules": [
            {
                "id": str(row.id),
                "name": row.name,
                "smiles": row.smiles,
                "inchikey": row.inchikey,
                "molecular_weight": row.molecular_weight,
                "chemical_class": row.chemical_class,
                "origin": row.origin,
                "source_organism": row.source_organism,
                "evidence_level": row.evidence_level,
                "data_source": row.data_source,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ],
    }


@router.get("/molecules/{molecule_id}")
def get_compound(molecule_id: uuid.UUID, session: SessionDep, _: ActorDep) -> dict:
    row = session.get(Molecule, molecule_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"no molecule {molecule_id}")
    evidence = (
        session.query(ScientificEvidence)
        .filter(ScientificEvidence.molecule_id == molecule_id)
        .all()
    )
    return {
        "id": str(row.id),
        "name": row.name,
        "smiles": row.smiles,
        "inchikey": row.inchikey,
        "molecular_weight": row.molecular_weight,
        "chemical_class": row.chemical_class,
        "origin": row.origin,
        "source_organism": row.source_organism,
        "provenance": {
            "evidence_level": row.evidence_level,
            "source": row.data_source,
            "method": row.method,
            "metadata": row.provenance_metadata,
        },
        "properties": [
            {
                "backend": p.backend,
                "backend_version": p.backend_version,
                "evidence_level": p.evidence_level,
                "values": p.values,
                "units": p.units,
                "computed_at": p.created_at.isoformat(),
            }
            for p in row.properties
        ],
        "evidence": [
            {
                "statement": e.statement,
                "evidence_level": e.evidence_level,
                "source": e.data_source,
                "supports": e.supports,
                "quantitative_value": e.quantitative_value,
                "quantitative_unit": e.quantitative_unit,
            }
            for e in evidence
        ],
    }


# -- Proteins -------------------------------------------------------------
@router.post("/proteins", status_code=status.HTTP_201_CREATED)
def create_protein(payload: ProteinIn, session: SessionDep, actor: ActorDep) -> dict:
    protein = Protein(
        name=payload.name,
        organism=payload.organism,
        sequence=payload.sequence,
        accession=payload.accession,
        structure_reference=payload.structure_reference,
        biological_function=payload.biological_function,
        references=payload.references,
        provenance=DataProvenance(
            evidence_level=payload.provenance.evidence_level,
            source=payload.provenance.source,
            method=payload.provenance.method,
            notes=payload.provenance.notes,
        ),
    )
    row = ProteinRow(
        id=protein.id,
        name=protein.name,
        organism=protein.organism,
        sequence=protein.sequence,
        accession=protein.accession,
        structure_reference=protein.structure_reference,
        biological_function=protein.biological_function,
        evidence_level=protein.provenance.evidence_level.value,
        data_source=protein.provenance.source,
        method=protein.provenance.method,
        provenance_metadata={
            "references": [r.model_dump(mode="json") for r in protein.references]
        },
    )
    session.add(row)
    session.flush()
    record_event(
        session,
        action="molecular.protein.create",
        actor=actor,
        entity_type="protein",
        entity_id=str(row.id),
        detail={"name": row.name, "organism": row.organism},
    )
    payload_out = protein.model_dump(mode="json")
    payload_out["sequence_length"] = protein.length
    return payload_out


@router.get("/proteins")
def list_proteins(
    session: SessionDep, _: ActorDep, limit: int = Query(default=100, ge=1, le=1000)
) -> dict:
    rows = (
        session.query(ProteinRow).order_by(ProteinRow.created_at.desc()).limit(limit).all()
    )
    return {
        "count": len(rows),
        "proteins": [
            {
                "id": str(row.id),
                "name": row.name,
                "organism": row.organism,
                "accession": row.accession,
                "structure_reference": row.structure_reference,
                "biological_function": row.biological_function,
                "sequence_length": len(row.sequence) if row.sequence else None,
                "evidence_level": row.evidence_level,
                "data_source": row.data_source,
            }
            for row in rows
        ],
    }


# -- Analytics ------------------------------------------------------------
@router.get("/molecular/analytics/backend")
def analytics_backend(_: ActorDep) -> dict:
    """What the molecular analytics layer can actually do right now."""
    return {
        "descriptors": backend_status().to_dict(),
        "interaction_engines": interaction_registry.status(),
    }


@router.post("/molecular/analytics/descriptors")
def compute_descriptors(payload: DescriptorRequest, _: ActorDep) -> dict:
    """Compute descriptors for a SMILES string without storing anything."""
    service = DescriptorService()
    compound = Compound(
        name=payload.name,
        smiles=payload.smiles,
        provenance=DataProvenance(
            evidence_level=EvidenceLevel.PREDICTED, source="ad-hoc API query"
        ),
    )
    try:
        properties = service.compute(compound)
    except BackendUnavailable as exc:
        raise _unavailable(exc) from exc
    except InvalidStructure as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "input_smiles": payload.smiles,
        "canonical_smiles": service.backend.canonical_smiles(payload.smiles),
        "inchikey": service.backend.inchikey(payload.smiles),
        "properties": properties.to_dict(),
        "lipinski": service.lipinski_profile(properties),
    }


@router.post("/molecular/analytics/similarity")
def similarity_search(
    payload: SimilarityRequest, session: SessionDep, _: ActorDep
) -> dict:
    """Rank stored compounds by Tanimoto similarity to a query structure."""
    service = SimilarityService()
    compounds = [_row_to_compound(row) for row in session.query(Molecule).all()]
    try:
        hits, failures = service.search(
            payload.query_smiles, compounds, payload.threshold, payload.limit
        )
    except BackendUnavailable as exc:
        raise _unavailable(exc) from exc
    except InvalidStructure as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "query_smiles": payload.query_smiles,
        "searched": len(compounds),
        "hits": [hit.to_dict() for hit in hits],
        "unparseable": failures,
        "metric": "Tanimoto similarity over Morgan fingerprints (radius 2, 2048 bits)",
        "interpretation": (
            "Structural similarity only. It is a reason to investigate, not "
            "evidence of shared activity."
        ),
    }


# -- Candidates -----------------------------------------------------------
@router.post("/molecular/candidates", status_code=status.HTTP_201_CREATED)
def create_candidate(payload: CandidateIn, session: SessionDep, actor: ActorDep) -> dict:
    """Register a candidate and score its research priority."""
    molecule = session.get(Molecule, payload.compound_id)
    if molecule is None:
        raise HTTPException(
            status_code=404, detail=f"no molecule {payload.compound_id}"
        )
    if payload.target_protein_id and session.get(ProteinRow, payload.target_protein_id) is None:
        raise HTTPException(
            status_code=404, detail=f"no protein {payload.target_protein_id}"
        )

    has_descriptors = bool(molecule.properties)
    references = (molecule.provenance_metadata or {}).get("references") or []
    evidence_records = [
        EvidenceRecord(**item.model_dump()) for item in payload.evidence
    ]
    candidate = Candidate(
        compound_id=molecule.id,
        compound_name=molecule.name,
        target_protein_id=payload.target_protein_id,
        target_description=payload.target_description,
        evidence=evidence_records,
        model_uncertainty=payload.model_uncertainty,
        safety=payload.safety,
        safety_notes=payload.safety_notes,
        validation_status=payload.validation_status,
        notes=payload.notes,
    )
    candidate.data_quality.has_structure = bool(molecule.smiles)
    candidate.data_quality.has_descriptors = has_descriptors
    candidate.data_quality.has_references = bool(references)
    candidate.data_quality.reference_count = len(references)
    candidate.data_quality.has_target_protein = payload.target_protein_id is not None
    candidate.data_quality.evidence_count = len(evidence_records)
    candidate.data_quality.has_any_experimental_evidence = any(
        record.evidence_level is EvidenceLevel.EXPERIMENTAL for record in evidence_records
    )

    assessment = candidate.assess_priority()
    row = CandidateRecord(
        id=candidate.id,
        molecule_id=molecule.id,
        target_protein_id=payload.target_protein_id,
        validation_status=candidate.validation_status.value,
        safety=candidate.safety.value,
        safety_notes=candidate.safety_notes,
        model_uncertainty=candidate.model_uncertainty,
        priority_score=assessment.score,
        priority_breakdown=assessment.model_dump(mode="json"),
        notes=candidate.notes,
    )
    session.add(row)
    for record in evidence_records:
        session.add(
            ScientificEvidence(
                id=record.id,
                statement=record.statement,
                molecule_id=molecule.id,
                protein_id=payload.target_protein_id,
                quantitative_value=record.quantitative_value,
                quantitative_unit=record.quantitative_unit,
                uncertainty=record.uncertainty,
                supports=record.supports,
                evidence_level=record.evidence_level.value,
                data_source=record.source,
                method=record.method,
                provenance_metadata={"references": record.references},
            )
        )
    session.flush()
    record_event(
        session,
        action="molecular.candidate.create",
        actor=actor,
        entity_type="candidate",
        entity_id=str(row.id),
        detail={"priority_score": assessment.score},
    )
    return candidate.to_dict()


@router.get("/molecular/candidates")
def list_candidates(
    session: SessionDep, _: ActorDep, limit: int = Query(default=100, ge=1, le=1000)
) -> dict:
    rows = (
        session.query(CandidateRecord)
        .order_by(CandidateRecord.priority_score.desc().nullslast())
        .limit(limit)
        .all()
    )
    out = []
    for row in rows:
        molecule = session.get(Molecule, row.molecule_id)
        out.append(
            {
                "id": str(row.id),
                "compound_id": str(row.molecule_id),
                "compound_name": molecule.name if molecule else None,
                "priority_score": row.priority_score,
                "priority_breakdown": row.priority_breakdown,
                "validation_status": row.validation_status,
                "safety": row.safety,
                "model_uncertainty": row.model_uncertainty,
                "created_at": row.created_at.isoformat(),
            }
        )
    return {
        "count": len(out),
        "candidates": out,
        "interpretation": (
            "Ranked by research priority — how worthwhile further study is given "
            "the record. Not a ranking of predicted efficacy."
        ),
    }


@router.post("/molecular/candidates/prioritize")
def prioritize_candidates(
    payload: list[CandidateIn], session: SessionDep, _: ActorDep
) -> dict:
    """Score and rank a set of candidates without storing them."""
    candidates: list[Candidate] = []
    for item in payload:
        molecule = session.get(Molecule, item.compound_id)
        if molecule is None:
            raise HTTPException(status_code=404, detail=f"no molecule {item.compound_id}")
        records = [EvidenceRecord(**e.model_dump()) for e in item.evidence]
        candidate = Candidate(
            compound_id=molecule.id,
            compound_name=molecule.name,
            target_protein_id=item.target_protein_id,
            evidence=records,
            model_uncertainty=item.model_uncertainty,
            safety=item.safety,
            validation_status=item.validation_status,
        )
        candidate.data_quality.has_structure = bool(molecule.smiles)
        candidate.data_quality.has_descriptors = bool(molecule.properties)
        candidate.data_quality.has_target_protein = item.target_protein_id is not None
        candidate.data_quality.evidence_count = len(records)
        candidate.data_quality.has_any_experimental_evidence = any(
            r.evidence_level is EvidenceLevel.EXPERIMENTAL for r in records
        )
        candidates.append(candidate)
    return {
        "ranking": prioritize(candidates),
        "weights": PRIORITY_WEIGHTS,
        "interpretation": (
            "Research priority only. The rubric is fixed and published; it "
            "ranks what to study next, not what works."
        ),
    }


__all__ = ["router"]
