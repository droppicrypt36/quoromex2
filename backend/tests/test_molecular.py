"""Molecular records, descriptors, similarity and candidate prioritization."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from quoromex.core.provenance import EvidenceLevel, ValidationStatus
from quoromex.molecular.candidates import (
    PRIORITY_WEIGHTS,
    Candidate,
    EvidenceRecord,
    SafetyFlag,
    prioritize,
)
from quoromex.molecular.descriptors import (
    BackendUnavailable,
    DescriptorService,
    InvalidStructure,
    UnavailableBackend,
    backend_status,
)
from quoromex.molecular.interactions import (
    AutoDockVinaEngine,
    EngineUnavailable,
    InteractionAnalysis,
    InteractionMethod,
    interaction_registry,
)
from quoromex.molecular.records import Compound, DataProvenance, Protein, ScientificReference
from quoromex.molecular.similarity import SimilarityService

RDKIT = backend_status().available
needs_rdkit = pytest.mark.skipif(not RDKIT, reason="chemistry backend not installed")


def make_compound(name="test", smiles="CC1=CC(=O)OC1") -> Compound:
    return Compound(
        name=name,
        smiles=smiles,
        provenance=DataProvenance(evidence_level=EvidenceLevel.PREDICTED, source="unit test"),
    )


class TestCompoundRecords:
    def test_requires_provenance(self):
        with pytest.raises(ValidationError):
            Compound(name="x", smiles="CCO")

    def test_rejects_empty_and_whitespace_smiles(self):
        with pytest.raises(ValidationError):
            make_compound(smiles="   ")
        with pytest.raises(ValidationError):
            make_compound(smiles="CC O")

    def test_inchikey_shape_validated(self):
        with pytest.raises(ValidationError, match="InChIKey"):
            Compound(
                name="x",
                smiles="CCO",
                inchikey="NOT-A-KEY",
                provenance=DataProvenance(source="test"),
            )
        good = Compound(
            name="ethanol",
            smiles="CCO",
            inchikey="lfqscwfljhtthz-uhfffaoysa-n",
            provenance=DataProvenance(source="test"),
        )
        assert good.inchikey == "LFQSCWFLJHTTHZ-UHFFFAOYSA-N"

    def test_doi_and_pmid_shapes(self):
        assert ScientificReference(doi="10.1038/nature12373").doi
        with pytest.raises(ValidationError, match="DOI"):
            ScientificReference(doi="nature12373")
        with pytest.raises(ValidationError, match="PMID"):
            ScientificReference(pmid="PMID-123")

    def test_unknown_fields_rejected(self):
        with pytest.raises(ValidationError):
            Compound(
                name="x",
                smiles="CCO",
                ic50="2 uM",
                provenance=DataProvenance(source="test"),
            )

    def test_missing_data_stays_missing(self):
        """No value is invented for a field the submitter left empty."""
        compound = make_compound()
        assert compound.molecular_weight is None
        assert compound.inchikey is None
        assert compound.references == []


class TestProteinRecords:
    def test_sequence_alphabet_validated(self):
        with pytest.raises(ValidationError, match="non-amino-acid"):
            Protein(
                name="LasR",
                organism="Pseudomonas aeruginosa",
                sequence="MKT123XYZ!",
                provenance=DataProvenance(source="test"),
            )

    def test_sequence_normalised_and_measured(self):
        protein = Protein(
            name="LasR",
            organism="Pseudomonas aeruginosa",
            sequence="mkt lrv\nqde",
            provenance=DataProvenance(source="test"),
        )
        assert protein.sequence == "MKTLRVQDE"
        assert protein.length == 9

    def test_organism_required(self):
        with pytest.raises(ValidationError):
            Protein(name="LasR", organism="", provenance=DataProvenance(source="t"))


class TestDescriptorBackend:
    def test_status_is_honest(self):
        status = backend_status().to_dict()
        assert status["available"] is RDKIT
        if not status["available"]:
            assert status["install_hint"]
            assert status["capabilities"] == []

    def test_unavailable_backend_raises_rather_than_approximating(self):
        service = DescriptorService(backend=UnavailableBackend())
        assert not service.available
        with pytest.raises(BackendUnavailable, match="pip install rdkit"):
            service.compute(make_compound())

    @needs_rdkit
    def test_known_molecular_weights(self):
        service = DescriptorService()
        water = service.compute(make_compound("water", "O"))
        assert water.molecular_weight == pytest.approx(18.015, abs=0.01)
        benzene = service.compute(make_compound("benzene", "c1ccccc1"))
        assert benzene.molecular_weight == pytest.approx(78.11, abs=0.01)
        assert benzene.aromatic_rings == 1

    @needs_rdkit
    def test_hydrogen_bond_counts(self):
        service = DescriptorService()
        props = service.compute(make_compound("ethanol", "CCO"))
        assert props.hbd == 1
        assert props.hba == 1
        assert props.tpsa == pytest.approx(20.23, abs=0.1)

    @needs_rdkit
    def test_descriptors_are_labelled_predictions(self):
        props = DescriptorService().compute(make_compound())
        assert props.evidence_level is EvidenceLevel.PREDICTED
        assert props.backend == "rdkit"
        assert props.units["molecular_weight"] == "g/mol"
        assert props.units["logp"] == "dimensionless"

    @needs_rdkit
    def test_invalid_smiles_rejected(self):
        with pytest.raises(InvalidStructure, match="could not parse"):
            DescriptorService().compute(make_compound("bad", "C1CC"))

    @needs_rdkit
    def test_batch_reports_failures_instead_of_dropping_them(self):
        service = DescriptorService()
        good = make_compound("good", "CCO")
        bad = make_compound("bad", "C1CC")
        computed, failures = service.compute_many([good, bad])
        assert len(computed) == 1
        assert len(failures) == 1
        assert failures[0]["name"] == "bad"

    @needs_rdkit
    def test_lipinski_is_descriptive_only(self):
        service = DescriptorService()
        props = service.compute(make_compound("ethanol", "CCO"))
        profile = service.lipinski_profile(props)
        assert profile["violations"] == 0
        assert profile["evaluable"] == 4
        assert "not a prediction of activity" in profile["interpretation"]

    @needs_rdkit
    def test_lipinski_handles_missing_values(self):
        from quoromex.molecular.records import MolecularProperties

        partial = MolecularProperties(compound_id=uuid.uuid4(), backend="test", logp=2.0)
        profile = DescriptorService().lipinski_profile(partial)
        assert profile["evaluable"] == 1
        assert profile["checks"]["mw_under_500"] is None


class TestSimilarity:
    @needs_rdkit
    def test_identical_structures_score_one(self):
        service = SimilarityService()
        assert service.pairwise("CCO", "CCO") == pytest.approx(1.0)

    @needs_rdkit
    def test_dissimilar_structures_score_low(self):
        service = SimilarityService()
        assert service.pairwise("CCO", "c1ccc2c(c1)cccc2") < 0.2

    @needs_rdkit
    def test_search_ranks_and_reports_bad_structures(self):
        service = SimilarityService()
        compounds = [
            make_compound("ethanol", "CCO"),
            make_compound("propanol", "CCCO"),
            make_compound("broken", "C1CC"),
        ]
        hits, failures = service.search("CCO", compounds, threshold=0.0, limit=10)
        assert hits[0].name == "ethanol"
        assert hits[0].similarity == pytest.approx(1.0)
        assert len(failures) == 1

    @needs_rdkit
    def test_bad_query_raises(self):
        with pytest.raises(InvalidStructure):
            SimilarityService().search("C1CC", [make_compound()])

    @needs_rdkit
    def test_threshold_validated(self):
        with pytest.raises(ValueError, match="threshold"):
            SimilarityService().search("CCO", [], threshold=1.5)


class TestInteractionEngines:
    def test_vina_is_declared_unimplemented_not_faked(self):
        engine = AutoDockVinaEngine()
        assert engine.available is False
        with pytest.raises(EngineUnavailable, match="not implemented"):
            engine.analyse(uuid.uuid4(), uuid.uuid4(), "CCO", "1ABC")

    def test_configuration_contract_is_published(self):
        requirements = AutoDockVinaEngine().configuration_requirements()
        assert "seed" in requirements  # reproducibility is part of the contract
        assert "exhaustiveness" in requirements

    def test_registry_status_marks_unimplemented(self):
        status = interaction_registry.status()
        assert any(entry["name"] == "autodock_vina" for entry in status)
        assert all(entry["implemented"] is False for entry in status)

    def test_unknown_engine_raises(self):
        with pytest.raises(EngineUnavailable, match="no interaction engine"):
            interaction_registry.get("glide")

    def test_docking_score_is_not_called_an_affinity(self):
        analysis = InteractionAnalysis(
            compound_id=uuid.uuid4(),
            protein_id=uuid.uuid4(),
            method=InteractionMethod.DOCKING,
            engine="autodock_vina",
            score=-8.4,
            score_units="kcal/mol (scoring function)",
        )
        assert analysis.evidence_level is EvidenceLevel.PREDICTED
        assert not analysis.is_experimental
        assert "not evidence of binding" in analysis.interpretation()

    def test_experimental_assay_is_marked_differently(self):
        analysis = InteractionAnalysis(
            compound_id=uuid.uuid4(),
            protein_id=uuid.uuid4(),
            method=InteractionMethod.EXPERIMENTAL_ASSAY,
            engine="plate reader",
            evidence_level=EvidenceLevel.EXPERIMENTAL,
        )
        assert analysis.is_experimental
        assert "Experimentally measured" in analysis.interpretation()


class TestCandidatePrioritization:
    @staticmethod
    def candidate(**kwargs) -> Candidate:
        defaults = dict(
            compound_id=uuid.uuid4(), compound_name="candidate", evidence=[]
        )
        return Candidate(**{**defaults, **kwargs})

    def test_weights_are_published_and_sum_to_one(self):
        assert sum(PRIORITY_WEIGHTS.values()) == pytest.approx(1.0)

    def test_empty_record_scores_low_with_a_stated_reason(self):
        assessment = self.candidate().assess_priority()
        assert assessment.score < 0.1
        assert any("No evidence on record" in line for line in assessment.rationale)
        assert "unquantified error" in assessment.uncertainty_note

    def test_experimental_evidence_outranks_prediction(self):
        predicted = self.candidate(
            compound_name="predicted only",
            evidence=[
                EvidenceRecord(
                    statement="docking score favourable",
                    evidence_level=EvidenceLevel.PREDICTED,
                    source="vina",
                )
            ],
        )
        measured = self.candidate(
            compound_name="measured",
            evidence=[
                EvidenceRecord(
                    statement="reduces reporter signal in vitro",
                    evidence_level=EvidenceLevel.EXPERIMENTAL,
                    source="assay dataset 7",
                )
            ],
        )
        assert measured.assess_priority().score > predicted.assess_priority().score

    def test_contradicting_evidence_lowers_priority_and_is_kept(self):
        with_conflict = self.candidate(
            evidence=[
                EvidenceRecord(
                    statement="active", evidence_level=EvidenceLevel.EXPERIMENTAL, source="a"
                ),
                EvidenceRecord(
                    statement="no effect in replication",
                    evidence_level=EvidenceLevel.EXPERIMENTAL,
                    source="b",
                    supports=False,
                ),
            ]
        )
        clean = self.candidate(
            evidence=[
                EvidenceRecord(
                    statement="active", evidence_level=EvidenceLevel.EXPERIMENTAL, source="a"
                )
            ]
        )
        assert with_conflict.assess_priority().score < clean.assess_priority().score
        assert len(with_conflict.contradicting_evidence) == 1
        assert len(with_conflict.evidence) == 2  # nothing deleted

    def test_refuted_candidate_scores_zero_but_is_retained(self):
        refuted = self.candidate(
            validation_status=ValidationStatus.EXPERIMENTALLY_REFUTED,
            evidence=[
                EvidenceRecord(
                    statement="no activity", evidence_level=EvidenceLevel.EXPERIMENTAL, source="a"
                )
            ],
        )
        assessment = refuted.assess_priority()
        assert assessment.score == 0.0
        assert any("record preserved" in line for line in assessment.rationale)

    def test_safety_restriction_zeroes_its_factor(self):
        restricted = self.candidate(safety=SafetyFlag.RESTRICTED)
        permitted = self.candidate(safety=SafetyFlag.NO_KNOWN_CONCERN)
        assert restricted.assess_priority().factors["safety"] == 0.0
        assert permitted.assess_priority().score > restricted.assess_priority().score

    def test_data_completeness_raises_priority(self):
        sparse = self.candidate()
        complete = self.candidate()
        complete.data_quality.has_structure = True
        complete.data_quality.has_descriptors = True
        complete.data_quality.has_references = True
        complete.data_quality.has_target_protein = True
        assert complete.data_quality.completeness == pytest.approx(0.8)
        assert complete.assess_priority().score > sparse.assess_priority().score

    def test_priority_is_not_called_efficacy(self):
        assessment = self.candidate().assess_priority()
        assert "Not a prediction of efficacy" in assessment.interpretation

    def test_ranking_is_deterministic(self):
        candidates = [
            self.candidate(compound_name=name, safety=SafetyFlag.NO_KNOWN_CONCERN)
            for name in ("beta", "alpha", "gamma")
        ]
        first = [row["compound_name"] for row in prioritize(candidates)]
        second = [row["compound_name"] for row in prioritize(list(reversed(candidates)))]
        assert first == second == ["alpha", "beta", "gamma"]

    def test_quantitative_evidence_requires_a_unit(self):
        with pytest.raises(ValidationError, match="explicit unit"):
            EvidenceRecord(
                statement="IC50 measured",
                evidence_level=EvidenceLevel.EXPERIMENTAL,
                source="assay",
                quantitative_value=12.4,
            )

    def test_reported_uncertainty_is_described_as_the_models(self):
        candidate = self.candidate(model_uncertainty=0.3)
        assert "model's own spread" in candidate.assess_priority().uncertainty_note
