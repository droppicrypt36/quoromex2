"""Stability checking, sensitivity analysis and scenario comparison."""

from __future__ import annotations

import numpy as np
import pytest

from quoromex.biosim.catalog import build_canonical, build_exponential_growth, build_quenched
from quoromex.biosim.engine import SimulationSettings
from quoromex.biosim.export import result_manifest, result_to_csv, result_to_json
from quoromex.biosim.scenarios import Scenario, compare_scenarios
from quoromex.biosim.sensitivity import available_metrics, local_sensitivity
from quoromex.biosim.stability import check_stability


class TestStabilityChecker:
    def test_clean_run_is_ok(self, baseline_conditions):
        result = build_canonical().simulate(baseline_conditions, {})
        assert result.stability.ok
        assert result.stability.warnings == ()

    def test_non_finite_values_are_reported(self):
        report = check_stability(
            time=np.linspace(0, 1, 5),
            states={"N": np.array([0.0, 1.0, np.nan, 3.0, 4.0])},
            requested_points=5,
            solver_success=True,
        )
        assert not report.ok
        assert "N" in report.non_finite_states
        assert any("non-finite" in w for w in report.warnings)

    def test_divergence_is_reported(self):
        report = check_stability(
            time=np.linspace(0, 1, 3),
            states={"N": np.array([1.0, 1e10, 1e20])},
            requested_points=3,
            solver_success=True,
        )
        assert not report.ok
        assert "N" in report.diverging_states

    def test_negative_excursion_is_reported(self):
        report = check_stability(
            time=np.linspace(0, 1, 3),
            states={"S": np.array([0.0, -1e-3, 0.5])},
            requested_points=3,
            solver_success=True,
        )
        assert not report.ok
        assert "S" in report.negative_states

    def test_tiny_negative_excursion_tolerated(self):
        report = check_stability(
            time=np.linspace(0, 1, 3),
            states={"S": np.array([0.0, -1e-14, 0.5])},
            requested_points=3,
            solver_success=True,
        )
        assert report.ok

    def test_truncated_integration_reported(self):
        report = check_stability(
            time=np.linspace(0, 1, 3),
            states={"N": np.array([1.0, 2.0, 3.0])},
            requested_points=10,
            solver_success=True,
        )
        assert not report.ok
        assert not report.completed_horizon

    def test_long_exponential_horizon_flagged(self):
        """The exponential model must be reported as divergent, not silently returned."""
        engine = build_exponential_growth()
        result = engine.simulate(
            {"N": 1.0, "S": 0.0, "V": 0.0},
            {"r": 5.0},
            SimulationSettings(duration=40.0, n_points=41),
        )
        assert not result.stability.ok
        assert result.stability.max_abs_value > 1e12


class TestSensitivity:
    def test_metrics_derive_from_the_model(self):
        metrics = available_metrics(build_canonical())
        for expected in ("final_N", "final_S", "final_V", "final_R", "peak_V", "time_to_half_max_V"):
            assert expected in metrics

    def test_unknown_metric_rejected(self, baseline_conditions):
        with pytest.raises(ValueError, match="unknown metric"):
            local_sensitivity(build_canonical(), baseline_conditions, metric="final_Z")

    def test_unknown_parameter_rejected(self, baseline_conditions):
        with pytest.raises(ValueError, match="unknown parameter"):
            local_sensitivity(
                build_canonical(), baseline_conditions, parameters_to_vary=["zzz"]
            )

    def test_invalid_step_rejected(self, baseline_conditions):
        with pytest.raises(ValueError, match="relative_step"):
            local_sensitivity(build_canonical(), baseline_conditions, relative_step=1.5)

    def test_known_signs(self, baseline_conditions):
        """beta raises the response; gamma and delta lower it. Signs are checkable."""
        report = local_sensitivity(
            engine=build_canonical(),
            initial_conditions=baseline_conditions,
            metric="final_V",
            relative_step=0.05,
            settings=SimulationSettings(duration=120.0, n_points=241),
            parameters_to_vary=["beta", "gamma", "delta", "Ks"],
        )
        by_name = {e.parameter: e for e in report.entries}
        assert by_name["beta"].normalised_sensitivity > 0
        assert by_name["gamma"].normalised_sensitivity < 0
        assert by_name["delta"].normalised_sensitivity < 0
        assert by_name["Ks"].normalised_sensitivity < 0

    def test_beta_elasticity_is_one_at_steady_state(self, baseline_conditions):
        """V* = beta*R/gamma is linear in beta, so its elasticity must be 1."""
        report = local_sensitivity(
            engine=build_canonical(),
            initial_conditions=baseline_conditions,
            metric="final_V",
            settings=SimulationSettings(duration=200.0, n_points=401, rtol=1e-11, atol=1e-13),
            parameters_to_vary=["beta"],
        )
        assert report.entries[0].normalised_sensitivity == pytest.approx(1.0, rel=1e-4)

    def test_zero_valued_parameter_skipped_not_clamped(self, baseline_conditions):
        report = local_sensitivity(
            engine=build_quenched(),
            initial_conditions=baseline_conditions,
            parameter_values={"q": 0.0},
            metric="final_V",
            parameters_to_vary=["q"],
        )
        assert "q" in report.skipped
        assert report.entries == ()

    def test_out_of_range_perturbation_skipped(self, baseline_conditions):
        """q=1 cannot move up without leaving [0, 1], so it is skipped and reported."""
        report = local_sensitivity(
            engine=build_quenched(),
            initial_conditions=baseline_conditions,
            parameter_values={"q": 1.0},
            metric="final_V",
            parameters_to_vary=["q"],
        )
        assert "q" in report.skipped

    def test_ranked_output_is_ordered(self, baseline_conditions):
        report = local_sensitivity(
            engine=build_canonical(),
            initial_conditions=baseline_conditions,
            settings=SimulationSettings(duration=72.0, n_points=145),
        )
        ranked = report.ranked()
        magnitudes = [abs(e.normalised_sensitivity) for e in ranked]
        assert magnitudes == sorted(magnitudes, reverse=True)

    def test_report_declares_its_own_locality(self, baseline_conditions):
        report = local_sensitivity(build_canonical(), baseline_conditions)
        assert "not a global sensitivity analysis" in report.to_dict()["notice"]


class TestScenarios:
    def test_baseline_is_included_and_named(self, baseline_conditions):
        comparison = compare_scenarios(
            engine=build_quenched(),
            baseline_initial_conditions=baseline_conditions,
            scenarios=[Scenario(name="q50", parameter_values={"q": 0.5})],
        )
        assert set(comparison.results) == {"baseline", "q50"}
        table = comparison.metric_table()
        assert table["q50"]["final_V"] < table["baseline"]["final_V"]

    def test_relative_change_against_baseline(self, baseline_conditions):
        comparison = compare_scenarios(
            engine=build_quenched(),
            baseline_initial_conditions=baseline_conditions,
            scenarios=[Scenario(name="q50", parameter_values={"q": 0.5})],
        )
        relative = comparison.relative_to_baseline()
        assert relative["baseline"]["final_V"] == pytest.approx(0.0, abs=1e-12)
        assert relative["q50"]["final_V"] == pytest.approx(-0.5, rel=1e-3)

    def test_duplicate_and_colliding_names_rejected(self, baseline_conditions):
        engine = build_quenched()
        with pytest.raises(ValueError, match="collides with the baseline"):
            compare_scenarios(
                engine, baseline_conditions, [Scenario(name="baseline", parameter_values={})]
            )
        with pytest.raises(ValueError, match="duplicate scenario"):
            compare_scenarios(
                engine,
                baseline_conditions,
                [Scenario(name="a", parameter_values={}), Scenario(name="a", parameter_values={})],
            )

    def test_unknown_metric_rejected(self, baseline_conditions):
        with pytest.raises(ValueError, match="unknown metric"):
            compare_scenarios(
                build_canonical(),
                baseline_conditions,
                [Scenario(name="x", parameter_values={})],
                metrics=["final_Q"],
            )

    def test_all_scenarios_share_solver_settings(self, baseline_conditions):
        settings = SimulationSettings(duration=30.0, n_points=61, method="Radau")
        comparison = compare_scenarios(
            engine=build_quenched(),
            baseline_initial_conditions=baseline_conditions,
            scenarios=[Scenario(name="q25", parameter_values={"q": 0.25})],
            settings=settings,
        )
        for result in comparison.results.values():
            assert result.settings.method == "Radau"
            assert result.settings.n_points == 61


class TestExport:
    def test_csv_carries_traceability_header(self, baseline_conditions):
        result = build_canonical().simulate(
            baseline_conditions, {}, SimulationSettings(duration=6.0, n_points=13)
        )
        csv_text = result_to_csv(result)
        assert f"# run_hash: {result.run_hash}" in csv_text
        assert "# evidence_level: assumed" in csv_text
        assert "[1/h]" in csv_text  # units travel with the data
        assert "time_h,N,S,V,R" in csv_text
        data_rows = [line for line in csv_text.splitlines() if not line.startswith("#")]
        assert len(data_rows) == 14  # header + 13 points

    def test_json_round_trips(self, baseline_conditions):
        import json

        result = build_canonical().simulate(
            baseline_conditions, {}, SimulationSettings(duration=6.0, n_points=13)
        )
        payload = json.loads(result_to_json(result))
        assert payload["run_hash"] == result.run_hash
        assert len(payload["time"]) == 13
        assert payload["quantitative_biological_claim_supported"] is False
        assert "interpretation_notice" in payload

    def test_manifest_is_sufficient_to_reproduce(self, baseline_conditions):
        engine = build_canonical()
        result = engine.simulate(baseline_conditions, {"delta": 0.37})
        manifest = result_manifest(result)
        repeat = engine.simulate(
            manifest["initial_conditions"],
            manifest["parameters"],
            SimulationSettings(**{k: v for k, v in manifest["settings"].items()}),
        )
        assert repeat.run_hash == result.run_hash

    def test_every_exported_parameter_has_a_unit(self, baseline_conditions):
        result = build_canonical().simulate(baseline_conditions, {})
        for unit in result_manifest(result)["parameter_units"].values():
            assert unit
