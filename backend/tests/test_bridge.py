"""The Discovery Bridge: the provenance gate and hypothesis records.

These tests pin down the platform's central rule. If any of them stop passing,
a molecular prediction can become a biological parameter by assertion.
"""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from quoromex.biosim.catalog import build_canonical
from quoromex.biosim.parameters import ParameterError, ParameterSpec
from quoromex.bridge.hypotheses import BiologicalHypothesis, HypothesisStatus
from quoromex.bridge.parameter_gate import (
    CalibrationRecord,
    ProvenanceViolation,
    claim_permitted,
    derive_parameter,
)
from quoromex.bridge.reporting import build_report
from quoromex.core.provenance import EvidenceLevel
from quoromex.molecular.candidates import Candidate, EvidenceRecord


@pytest.fixture
def ks_spec() -> ParameterSpec:
    return next(spec for spec in build_canonical().parameter_specs if spec.name == "Ks")


def calibration(**overrides) -> CalibrationRecord:
    defaults = dict(
        parameter_name="Ks",
        value=0.9,
        unit="a.u.",
        dataset_identifier="dose-response dataset 2026-03",
        measurement_description="reporter fluorescence against signal concentration",
        procedure="least-squares fit of the Hill function, objective: sum of squared residuals",
        uncertainty=0.05,
        uncertainty_kind="standard error",
    )
    return CalibrationRecord(**{**defaults, **overrides})


class TestGateRejectsUnbackedClaims:
    def test_prediction_cannot_claim_calibrated(self, ks_spec):
        with pytest.raises(ProvenanceViolation, match="requires a CalibrationRecord"):
            derive_parameter(
                spec=ks_spec,
                value=0.9,
                source_evidence=EvidenceLevel.CALIBRATED,
                source_description="docking score",
            )

    def test_prediction_cannot_claim_experimental(self, ks_spec):
        with pytest.raises(ProvenanceViolation, match="requires a CalibrationRecord"):
            derive_parameter(
                spec=ks_spec,
                value=0.9,
                source_evidence=EvidenceLevel.EXPERIMENTAL,
                source_description="ML affinity prediction",
            )

    def test_calibration_must_be_for_the_same_parameter(self, ks_spec):
        with pytest.raises(ProvenanceViolation, match="calibration record is for"):
            derive_parameter(
                spec=ks_spec,
                value=0.9,
                source_evidence=EvidenceLevel.CALIBRATED,
                source_description="fit",
                calibration=calibration(parameter_name="delta"),
            )

    def test_calibration_units_must_match_the_model(self, ks_spec):
        with pytest.raises(ProvenanceViolation, match="does not match"):
            derive_parameter(
                spec=ks_spec,
                value=0.9,
                source_evidence=EvidenceLevel.CALIBRATED,
                source_description="fit",
                calibration=calibration(unit="nM"),
            )

    def test_circular_calibration_is_rejected(self, ks_spec):
        with pytest.raises(ProvenanceViolation, match="circular"):
            derive_parameter(
                spec=ks_spec,
                value=0.9,
                source_evidence=EvidenceLevel.CALIBRATED,
                source_description="fit",
                calibration=calibration(independent_of_prediction=False),
            )

    def test_value_must_match_the_calibrated_value(self, ks_spec):
        with pytest.raises(ProvenanceViolation, match="does not match the calibrated value"):
            derive_parameter(
                spec=ks_spec,
                value=0.7,
                source_evidence=EvidenceLevel.CALIBRATED,
                source_description="fit",
                calibration=calibration(value=0.9),
            )

    def test_calibration_record_requires_its_documentation(self):
        with pytest.raises(ValidationError):
            CalibrationRecord(
                parameter_name="Ks", value=0.9, unit="a.u.",
                dataset_identifier="", measurement_description="x", procedure="y",
            )
        with pytest.raises(ValidationError):
            CalibrationRecord(parameter_name="Ks", value=0.9, unit="a.u.")


class TestGateAcceptsProperly:
    def test_prediction_enters_as_exploratory(self, ks_spec):
        derived = derive_parameter(
            spec=ks_spec,
            value=0.9,
            source_evidence=EvidenceLevel.PREDICTED,
            source_description="AutoDock Vina score for LasR",
            method="docking",
        )
        assert derived.exploratory
        assert derived.parameter.evidence_level is EvidenceLevel.PREDICTED
        assert not derived.parameter.evidence_level.supports_quantitative_biological_claim()
        assert "exploratory" in derived.verdict
        assert "cannot support a quantitative biological claim" in (
            derived.parameter.provenance.notes or ""
        )

    def test_documented_calibration_is_accepted(self, ks_spec):
        record = calibration()
        derived = derive_parameter(
            spec=ks_spec,
            value=0.9,
            source_evidence=EvidenceLevel.CALIBRATED,
            source_description="independent dose-response fit",
            calibration=record,
        )
        assert not derived.exploratory
        assert derived.parameter.evidence_level is EvidenceLevel.CALIBRATED
        assert derived.calibration_id == record.id
        assert "standard error" in (derived.parameter.provenance.notes or "")

    def test_calibration_without_uncertainty_says_so(self, ks_spec):
        derived = derive_parameter(
            spec=ks_spec,
            value=0.9,
            source_evidence=EvidenceLevel.CALIBRATED,
            source_description="fit",
            calibration=calibration(uncertainty=None, uncertainty_kind=None),
        )
        assert "uncertainty not reported" in (derived.parameter.provenance.notes or "")

    def test_gate_still_enforces_parameter_range(self, ks_spec):
        with pytest.raises(ParameterError):
            derive_parameter(
                spec=ks_spec,
                value=-1.0,
                source_evidence=EvidenceLevel.PREDICTED,
                source_description="bad prediction",
            )


class TestClaimPermission:
    @pytest.mark.parametrize(
        "level,permitted",
        [
            (EvidenceLevel.ASSUMED, False),
            (EvidenceLevel.PREDICTED, False),
            (EvidenceLevel.LITERATURE_REPORTED, False),
            (EvidenceLevel.CALIBRATED, True),
            (EvidenceLevel.EXPERIMENTAL, True),
        ],
    )
    def test_threshold_and_reason(self, level, permitted):
        allowed, reason = claim_permitted(level)
        assert allowed is permitted
        assert reason
        if not permitted:
            assert "not as quantitative statements about biology" in reason


class TestHypotheses:
    def test_hypothesis_without_a_test_is_not_falsifiable(self):
        hypothesis = BiologicalHypothesis(
            title="Compound X quenches signalling",
            statement="Compound X lowers the modelled response at fixed population.",
        )
        assert not hypothesis.is_falsifiable
        assert hypothesis.status is HypothesisStatus.PROPOSED

    def test_hypothesis_with_a_test_is_falsifiable(self):
        hypothesis = BiologicalHypothesis(
            title="Compound X quenches signalling",
            statement="Compound X lowers the modelled response at fixed population.",
            proposed_experimental_test="Reporter assay dose-response versus vehicle control.",
        )
        assert hypothesis.is_falsifiable

    def test_quantitative_claim_follows_parameter_evidence(self):
        hypothesis = BiologicalHypothesis(title="t", statement="s")
        assert not hypothesis.quantitative_claim_permitted(EvidenceLevel.PREDICTED)
        assert hypothesis.quantitative_claim_permitted(EvidenceLevel.CALIBRATED)

    def test_contradicting_evidence_is_tracked(self):
        hypothesis = BiologicalHypothesis(
            title="t", statement="s", contradicting_evidence_ids=[uuid.uuid4()]
        )
        assert hypothesis.to_dict()["has_contradicting_evidence"] is True


class TestReporting:
    def test_report_states_its_evidential_standing(self, baseline_conditions):
        result = build_canonical().simulate(baseline_conditions, {})
        report = build_report(title="Exploratory run", simulations=[result])
        standing = report["evidential_standing"]
        assert standing["weakest_parameter_evidence"] == "assumed"
        assert standing["quantitative_biological_claim_permitted"] is False

    def test_report_has_no_conclusion_field(self, baseline_conditions):
        result = build_canonical().simulate(baseline_conditions, {})
        report = build_report(title="t", simulations=[result])
        assert "conclusion" not in report
        assert report["limitations"]

    def test_limitations_name_the_uncalibrated_parameters(self, baseline_conditions):
        result = build_canonical().simulate(baseline_conditions, {})
        report = build_report(title="t", simulations=[result])
        assert any("assumed or predicted" in line for line in report["limitations"])
        assert any("ranks research effort" in line for line in report["limitations"])

    def test_negative_evidence_is_surfaced_not_buried(self):
        candidate = Candidate(
            compound_id=uuid.uuid4(),
            compound_name="compound X",
            evidence=[
                EvidenceRecord(
                    statement="no effect in replication",
                    evidence_level=EvidenceLevel.EXPERIMENTAL,
                    source="replication study",
                    supports=False,
                )
            ],
        )
        report = build_report(title="t", candidates=[candidate])
        section = report["negative_and_contradicting_evidence"]
        assert section and section[0]["candidate"] == "compound X"

    def test_unstable_runs_are_flagged(self):
        from quoromex.biosim.catalog import build_exponential_growth
        from quoromex.biosim.engine import SimulationSettings

        result = build_exponential_growth().simulate(
            {"N": 1.0, "S": 0.0, "V": 0.0},
            {"r": 5.0},
            SimulationSettings(duration=40.0, n_points=41),
        )
        report = build_report(title="t", simulations=[result])
        assert report["numerical_warnings"]["count"] == 1
        assert result.run_hash in report["numerical_warnings"]["runs_with_stability_problems"]
