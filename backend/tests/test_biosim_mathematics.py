"""Mathematical correctness of the BIO-SIM engine.

Where a closed-form solution exists, the integrated trajectory is checked
against it. These are the tests that would catch a wrong sign or a mislabelled
term, which no amount of "the dashboard renders" testing would.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from quoromex.biosim.catalog import (
    build_canonical,
    build_exponential_growth,
    build_signal_only,
)
from quoromex.biosim.engine import (
    QuorumSimulationEngine,
    SimulationError,
    SimulationSettings,
)
from quoromex.biosim.models.detection import HillDetectionModel
from quoromex.biosim.models.population import (
    LogisticPopulationModel,
    StaticPopulationModel,
)
from quoromex.biosim.models.response import FirstOrderResponseModel
from quoromex.biosim.models.signal import LinearSignalProductionModel


class TestLogisticGrowth:
    """dN/dt = rN(1-N/K) has the closed form N(t) = K/(1 + ((K-N0)/N0)e^{-rt})."""

    def test_matches_analytic_solution(self):
        engine = build_exponential_growth()  # replaced below; see next test
        del engine
        logistic = QuorumSimulationEngine(
            model_id="test.logistic",
            derivative_components=(LogisticPopulationModel(),),
        )
        r, k, n0 = 0.8, 1.0, 0.01
        settings = SimulationSettings(duration=20.0, n_points=201, rtol=1e-11, atol=1e-13)
        result = logistic.simulate({"N": n0}, {"r": r, "K": k}, settings)

        analytic = k / (1 + ((k - n0) / n0) * np.exp(-r * result.time))
        assert np.allclose(result.states["N"], analytic, rtol=1e-7, atol=1e-9)

    def test_carrying_capacity_is_a_fixed_point(self):
        logistic = QuorumSimulationEngine(
            model_id="test.logistic", derivative_components=(LogisticPopulationModel(),)
        )
        result = logistic.simulate({"N": 1.0}, {"r": 0.8, "K": 1.0})
        assert np.allclose(result.states["N"], 1.0, atol=1e-8)

    def test_zero_population_stays_zero(self):
        logistic = QuorumSimulationEngine(
            model_id="test.logistic", derivative_components=(LogisticPopulationModel(),)
        )
        result = logistic.simulate({"N": 0.0}, {"r": 0.8, "K": 1.0})
        assert np.allclose(result.states["N"], 0.0, atol=1e-12)

    def test_exponential_growth_matches_closed_form(self):
        engine = build_exponential_growth()
        settings = SimulationSettings(duration=5.0, n_points=51, rtol=1e-11, atol=1e-13)
        result = engine.simulate(
            {"N": 0.01, "S": 0.0, "V": 0.0}, {"r": 0.5}, settings
        )
        expected = 0.01 * np.exp(0.5 * result.time)
        assert np.allclose(result.states["N"], expected, rtol=1e-7)


class TestSignalDynamics:
    """With N held constant, dS/dt = aN - dS solves to an exponential approach."""

    def test_approaches_analytic_steady_state(self):
        engine = build_signal_only()
        alpha, delta, n = 1.0, 0.3, 0.5
        settings = SimulationSettings(duration=40.0, n_points=401, rtol=1e-11, atol=1e-13)
        result = engine.simulate(
            {"N": n, "S": 0.0, "V": 0.0},
            {"alpha": alpha, "delta": delta},
            settings,
        )
        steady = alpha * n / delta
        analytic = steady * (1 - np.exp(-delta * result.time))
        assert np.allclose(result.states["S"], analytic, rtol=1e-6, atol=1e-9)
        assert result.states["S"][-1] == pytest.approx(steady, rel=1e-5)

    def test_zero_production_decays_exponentially(self):
        engine = build_signal_only()
        settings = SimulationSettings(duration=10.0, n_points=101, rtol=1e-11, atol=1e-13)
        result = engine.simulate(
            {"N": 0.0, "S": 1.0, "V": 0.0}, {"alpha": 1.0, "delta": 0.5}, settings
        )
        assert np.allclose(result.states["S"], np.exp(-0.5 * result.time), rtol=1e-7)


class TestHillDetection:
    def test_half_maximal_at_ks(self):
        model = HillDetectionModel()
        engine = QuorumSimulationEngine(
            model_id="t",
            derivative_components=(StaticPopulationModel(), LinearSignalProductionModel()),
            algebraic_components=(model,),
        )
        params = engine.build_parameter_set({"Ks": 0.5, "n": 2.0})
        assert model.evaluate({"S": 0.5}, params) == pytest.approx(0.5)

    @pytest.mark.parametrize("n", [1.0, 2.0, 4.0, 10.0])
    def test_matches_formula(self, n):
        model = HillDetectionModel()
        engine = QuorumSimulationEngine(
            model_id="t",
            derivative_components=(StaticPopulationModel(), LinearSignalProductionModel()),
            algebraic_components=(model,),
        )
        params = engine.build_parameter_set({"Ks": 0.5, "n": n})
        for s in (0.0, 0.1, 0.5, 1.0, 5.0):
            expected = 0.0 if s == 0 else s**n / (0.5**n + s**n)
            assert model.evaluate({"S": s}, params) == pytest.approx(expected, rel=1e-12)

    def test_bounded_in_unit_interval_and_monotonic(self):
        model = HillDetectionModel()
        engine = QuorumSimulationEngine(
            model_id="t",
            derivative_components=(StaticPopulationModel(), LinearSignalProductionModel()),
            algebraic_components=(model,),
        )
        params = engine.build_parameter_set({"Ks": 0.5, "n": 3.0})
        values = [model.evaluate({"S": s}, params) for s in np.linspace(0, 100, 400)]
        assert all(0.0 <= v <= 1.0 for v in values)
        # strict=False: pairing a list with its own tail is one shorter by design.
        assert all(b >= a - 1e-15 for a, b in zip(values, values[1:], strict=False))

    def test_large_exponent_does_not_overflow(self):
        """A steep switch must saturate, not raise or return NaN."""
        model = HillDetectionModel()
        engine = QuorumSimulationEngine(
            model_id="t",
            derivative_components=(StaticPopulationModel(), LinearSignalProductionModel()),
            algebraic_components=(model,),
        )
        params = engine.build_parameter_set({"Ks": 0.5, "n": 20.0})
        assert model.evaluate({"S": 1e6}, params) == pytest.approx(1.0)
        assert model.evaluate({"S": 1e-12}, params) == pytest.approx(0.0)
        assert math.isfinite(model.evaluate({"S": 1e300}, params))


class TestCanonicalSteadyState:
    """The full model has an analytically known equilibrium."""

    def test_full_system_reaches_predicted_equilibrium(self):
        engine = build_canonical()
        values = {
            "r": 0.8, "K": 1.0, "alpha": 1.0, "delta": 0.3,
            "Ks": 0.5, "n": 2.0, "beta": 1.0, "gamma": 0.5,
        }
        settings = SimulationSettings(duration=200.0, n_points=2001, rtol=1e-11, atol=1e-13)
        result = engine.simulate({"N": 0.01, "S": 0.0, "V": 0.0}, values, settings)

        n_star = values["K"]
        s_star = values["alpha"] * n_star / values["delta"]
        r_star = s_star ** values["n"] / (values["Ks"] ** values["n"] + s_star ** values["n"])
        v_star = values["beta"] * r_star / values["gamma"]

        final = result.final_state()
        assert final["N"] == pytest.approx(n_star, rel=1e-6)
        assert final["S"] == pytest.approx(s_star, rel=1e-6)
        assert final["V"] == pytest.approx(v_star, rel=1e-6)
        assert float(result.algebraic["R"][-1]) == pytest.approx(r_star, rel=1e-6)

    def test_quenching_reduces_response_monotonically(self):
        from quoromex.biosim.catalog import build_quenched

        engine = build_quenched()
        conditions = {"N": 0.01, "S": 0.0, "V": 0.0}
        finals = []
        for q in (0.0, 0.25, 0.5, 0.75, 1.0):
            result = engine.simulate(conditions, {"q": q})
            finals.append(result.final_state()["V"])
        # strict=False: pairing a list with its own tail is one shorter by design.
        assert all(b < a for a, b in zip(finals, finals[1:], strict=False))
        assert finals[-1] == pytest.approx(0.0, abs=1e-9)


class TestNumericalIntegration:
    @pytest.mark.parametrize("method", ["LSODA", "RK45", "Radau", "BDF", "DOP853"])
    def test_methods_agree(self, method, baseline_conditions):
        engine = build_canonical()
        settings = SimulationSettings(
            duration=48.0, n_points=97, method=method, rtol=1e-10, atol=1e-12
        )
        result = engine.simulate(baseline_conditions, {}, settings)
        assert result.solver_success
        assert result.final_state()["V"] == pytest.approx(1.9559890, rel=1e-4)

    def test_output_grid_matches_request(self, baseline_conditions):
        engine = build_canonical()
        settings = SimulationSettings(duration=12.0, n_points=25)
        result = engine.simulate(baseline_conditions, {}, settings)
        assert len(result.time) == 25
        assert result.time[0] == 0.0
        assert result.time[-1] == pytest.approx(12.0)
        for series in result.states.values():
            assert len(series) == 25

    def test_tolerance_refinement_converges(self, baseline_conditions):
        engine = build_canonical()
        loose = engine.simulate(
            baseline_conditions, {}, SimulationSettings(duration=48, n_points=49, rtol=1e-6, atol=1e-8)
        )
        tight = engine.simulate(
            baseline_conditions, {}, SimulationSettings(duration=48, n_points=49, rtol=1e-12, atol=1e-14)
        )
        assert loose.final_state()["V"] == pytest.approx(tight.final_state()["V"], rel=1e-5)


class TestReproducibility:
    def test_identical_inputs_give_identical_output_and_hash(self, baseline_conditions):
        engine = build_canonical()
        settings = SimulationSettings(duration=36.0, n_points=73)
        first = engine.simulate(baseline_conditions, {"delta": 0.42}, settings)
        second = engine.simulate(baseline_conditions, {"delta": 0.42}, settings)
        assert first.run_hash == second.run_hash
        for name in first.states:
            assert np.array_equal(first.states[name], second.states[name])

    def test_hash_changes_with_any_input(self, baseline_conditions):
        engine = build_canonical()
        base = engine.simulate(baseline_conditions, {}, SimulationSettings(duration=36, n_points=73))
        variants = [
            engine.simulate(baseline_conditions, {"delta": 0.31}, SimulationSettings(duration=36, n_points=73)),
            engine.simulate({"N": 0.02, "S": 0.0, "V": 0.0}, {}, SimulationSettings(duration=36, n_points=73)),
            engine.simulate(baseline_conditions, {}, SimulationSettings(duration=37, n_points=73)),
            engine.simulate(baseline_conditions, {}, SimulationSettings(duration=36, n_points=73, method="RK45")),
        ]
        for variant in variants:
            assert variant.run_hash != base.run_hash

    def test_environment_is_recorded(self, baseline_conditions):
        result = build_canonical().simulate(baseline_conditions, {})
        for key in ("quoromex", "python", "numpy", "scipy"):
            assert key in result.environment


class TestInvalidInput:
    def test_missing_initial_condition(self):
        engine = build_canonical()
        with pytest.raises(SimulationError, match="missing initial condition"):
            engine.simulate({"N": 0.1, "S": 0.0}, {})

    def test_unknown_initial_condition(self):
        engine = build_canonical()
        with pytest.raises(SimulationError, match="unknown initial condition"):
            engine.simulate({"N": 0.1, "S": 0.0, "V": 0.0, "X": 1.0}, {})

    def test_negative_initial_condition_rejected(self):
        engine = build_canonical()
        with pytest.raises(SimulationError, match="negative values"):
            engine.simulate({"N": -0.1, "S": 0.0, "V": 0.0}, {})

    def test_non_finite_initial_condition_rejected(self):
        engine = build_canonical()
        with pytest.raises(SimulationError, match="finite"):
            engine.simulate({"N": float("nan"), "S": 0.0, "V": 0.0}, {})

    @pytest.mark.parametrize(
        "kwargs,match",
        [
            ({"duration": 0}, "duration must be positive"),
            ({"duration": -5}, "duration must be positive"),
            ({"n_points": 1}, "n_points must be at least 2"),
            ({"n_points": 10**6}, "point limit"),
            ({"method": "EULER"}, "unsupported method"),
            ({"rtol": 0}, "rtol"),
            ({"rtol": 2.0}, "rtol"),
            ({"atol": 0}, "atol"),
        ],
    )
    def test_settings_validation(self, kwargs, match):
        with pytest.raises(SimulationError, match=match):
            SimulationSettings(**kwargs)

    def test_out_of_range_parameter_rejected(self, baseline_conditions):
        from quoromex.biosim.parameters import ParameterError

        engine = build_canonical()
        with pytest.raises(ParameterError, match="below minimum"):
            engine.simulate(baseline_conditions, {"r": -1.0})

    def test_zero_carrying_capacity_rejected(self, baseline_conditions):
        from quoromex.biosim.parameters import ParameterError

        engine = build_canonical()
        with pytest.raises(ParameterError, match="strictly positive"):
            engine.simulate(baseline_conditions, {"K": 0.0})


class TestComposition:
    def test_two_components_for_one_state_rejected(self):
        with pytest.raises(SimulationError, match="each state variable"):
            QuorumSimulationEngine(
                model_id="bad",
                derivative_components=(LogisticPopulationModel(), LogisticPopulationModel()),
            )

    def test_missing_algebraic_dependency_rejected(self):
        """A response component needs R; building without a detector must fail."""
        with pytest.raises(SimulationError, match="requires algebraic quantity"):
            QuorumSimulationEngine(
                model_id="bad",
                derivative_components=(
                    StaticPopulationModel(),
                    LinearSignalProductionModel(),
                    FirstOrderResponseModel(),
                ),
            )

    def test_empty_model_rejected(self):
        with pytest.raises(SimulationError, match="at least one derivative component"):
            QuorumSimulationEngine(model_id="bad", derivative_components=())

    def test_shared_parameter_units_must_agree(self):
        """delta is declared by one component; a conflicting unit must be caught."""
        from quoromex.biosim.models.base import DerivativeComponent
        from quoromex.biosim.parameters import ParameterSpec

        class Conflicting(DerivativeComponent):
            component_id = "test.conflict"
            state_variable = "V"

            @property
            def parameter_specs(self):
                return (
                    ParameterSpec(name="delta", unit="nM", description="", default=1.0),
                )

            def derivative(self, state, p):
                return 0.0

        with pytest.raises(SimulationError, match="conflicting units"):
            QuorumSimulationEngine(
                model_id="bad",
                derivative_components=(
                    StaticPopulationModel(),
                    LinearSignalProductionModel(),
                    Conflicting(),
                ),
            )

    def test_describe_exposes_units_for_every_parameter(self):
        description = build_canonical().describe()
        assert description["parameters"]
        for spec in description["parameters"]:
            assert spec["unit"]
            assert spec["dimensionless"] == (spec["unit"] == "dimensionless")
