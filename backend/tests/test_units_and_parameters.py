"""Unit declarations and parameter validation."""

from __future__ import annotations

import pytest

from quoromex.core import units as u
from quoromex.core.provenance import EvidenceLevel, assumed, predicted
from quoromex.biosim.parameters import (
    Parameter,
    ParameterError,
    ParameterSet,
    ParameterSpec,
    build_parameters,
)


class TestUnits:
    def test_missing_unit_is_rejected(self):
        with pytest.raises(u.UnitError, match="missing unit declaration"):
            u.validate_unit(None)
        with pytest.raises(u.UnitError):
            u.validate_unit("")

    def test_unknown_unit_is_rejected(self):
        with pytest.raises(u.UnitError, match="unknown unit"):
            u.validate_unit("furlongs/fortnight")

    def test_dimensionless_is_explicit_and_valid(self):
        assert u.validate_unit(u.DIMENSIONLESS) == "dimensionless"
        assert u.classify(u.DIMENSIONLESS) is u.UnitKind.DIMENSIONLESS

    @pytest.mark.parametrize(
        "unit,kind",
        [
            ("1/h", u.UnitKind.RATE),
            ("h", u.UnitKind.TIME),
            ("nM", u.UnitKind.CONCENTRATION),
            ("cells/mL", u.UnitKind.POPULATION),
            ("a.u./(a.u.*h)", u.UnitKind.COMPOSITE),
        ],
    )
    def test_classification(self, unit, kind):
        assert u.classify(unit) is kind

    def test_time_conversion(self):
        assert u.to_hours(90, "min") == pytest.approx(1.5)
        assert u.rate_to_per_hour(0.5, "1/min") == pytest.approx(30.0)
        with pytest.raises(u.UnitError):
            u.to_hours(1, "nM")

    def test_quantity_requires_valid_unit(self):
        assert u.Quantity(2.0, "1/h").kind is u.UnitKind.RATE
        with pytest.raises(u.UnitError):
            u.Quantity(2.0, "bananas")


class TestParameterSpec:
    def test_range_checks(self):
        spec = ParameterSpec(name="r", unit="1/h", description="rate", minimum=0, maximum=10)
        assert spec.validate(5) == 5.0
        with pytest.raises(ParameterError, match="below minimum"):
            spec.validate(-1)
        with pytest.raises(ParameterError, match="above maximum"):
            spec.validate(11)

    def test_non_finite_rejected(self):
        spec = ParameterSpec(name="r", unit="1/h", description="rate", maximum=None)
        with pytest.raises(ParameterError, match="finite"):
            spec.validate(float("inf"))
        with pytest.raises(ParameterError, match="finite"):
            spec.validate(float("nan"))

    def test_strictly_positive(self):
        spec = ParameterSpec(
            name="K", unit="a.u.", description="capacity", strictly_positive=True
        )
        with pytest.raises(ParameterError, match="strictly positive"):
            spec.validate(0)

    def test_inverted_range_rejected(self):
        with pytest.raises(ParameterError, match="exceeds maximum"):
            ParameterSpec(name="x", unit="1/h", description="", minimum=5, maximum=1)

    def test_non_numeric_rejected(self):
        spec = ParameterSpec(name="r", unit="1/h", description="")
        with pytest.raises(ParameterError, match="not a number"):
            spec.validate("fast")


class TestParameterSet:
    @staticmethod
    def specs():
        return [
            ParameterSpec(name="r", unit="1/h", description="", default=0.8, maximum=10),
            ParameterSpec(name="K", unit="a.u.", description="", default=1.0, strictly_positive=True),
        ]

    def test_defaults_are_marked_assumed(self):
        params = build_parameters(self.specs())
        assert params.value("r") == 0.8
        assert params["r"].evidence_level is EvidenceLevel.ASSUMED
        assert not params.supports_quantitative_biological_claim()

    def test_unknown_parameter_is_an_error_not_a_silent_default(self):
        with pytest.raises(ParameterError, match="unknown parameter"):
            build_parameters(self.specs(), {"rr": 1.0})

    def test_missing_value_without_default_is_an_error(self):
        specs = [ParameterSpec(name="q", unit="dimensionless", description="", default=None)]
        with pytest.raises(ParameterError, match="no value supplied"):
            build_parameters(specs)

    def test_duplicate_parameter_rejected(self):
        spec = ParameterSpec(name="r", unit="1/h", description="", default=1.0)
        duplicate = Parameter(spec=spec, value=1.0, provenance=assumed("test"))
        with pytest.raises(ParameterError, match="duplicate"):
            ParameterSet([duplicate, duplicate])

    def test_override_does_not_inherit_calibrated_provenance(self):
        from quoromex.core.provenance import Provenance

        spec = self.specs()[0]
        calibrated = Parameter(
            spec=spec,
            value=0.8,
            provenance=Provenance(
                evidence_level=EvidenceLevel.CALIBRATED, source="dataset X"
            ),
        )
        params = ParameterSet([calibrated])
        assert params.supports_quantitative_biological_claim()

        overridden = params.replace_value("r", 2.0)
        assert overridden.value("r") == 2.0
        assert overridden["r"].evidence_level is EvidenceLevel.ASSUMED
        assert not overridden.supports_quantitative_biological_claim()

    def test_weakest_evidence_bounds_the_set(self):
        from quoromex.core.provenance import Provenance

        specs = self.specs()
        params = ParameterSet(
            [
                Parameter(
                    spec=specs[0],
                    value=0.8,
                    provenance=Provenance(
                        evidence_level=EvidenceLevel.EXPERIMENTAL, source="assay"
                    ),
                ),
                Parameter(
                    spec=specs[1], value=1.0, provenance=predicted("model", "ml")
                ),
            ]
        )
        assert params.weakest_evidence is EvidenceLevel.PREDICTED
        assert not params.supports_quantitative_biological_claim()


class TestEvidenceLevels:
    def test_ordering(self):
        assert EvidenceLevel.ASSUMED.rank < EvidenceLevel.PREDICTED.rank
        assert EvidenceLevel.PREDICTED.rank < EvidenceLevel.LITERATURE_REPORTED.rank
        assert EvidenceLevel.LITERATURE_REPORTED.rank < EvidenceLevel.CALIBRATED.rank
        assert EvidenceLevel.CALIBRATED.rank < EvidenceLevel.EXPERIMENTAL.rank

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
    def test_claim_threshold(self, level, permitted):
        assert level.supports_quantitative_biological_claim() is permitted
