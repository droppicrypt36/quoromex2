"""The quorum simulation engine: composition, integration, reproducibility."""

from __future__ import annotations

import hashlib
import json
import platform
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.integrate import solve_ivp

from .. import __version__
from ..core.provenance import EvidenceLevel, Provenance
from .models.base import AlgebraicComponent, DerivativeComponent
from .parameters import ParameterError, ParameterSet, ParameterSpec, build_parameters
from .stability import StabilityReport, check_stability

SUPPORTED_METHODS = ("LSODA", "RK45", "Radau", "BDF", "DOP853")


class SimulationError(RuntimeError):
    """Raised when a simulation cannot be set up or integrated."""


@dataclass(frozen=True, slots=True)
class SimulationSettings:
    """Numerical settings. Defaults are deterministic and reproducible."""

    duration: float = 48.0
    """Simulation horizon, in hours."""

    n_points: int = 481
    """Number of output time points, inclusive of both endpoints."""

    method: str = "LSODA"
    rtol: float = 1e-8
    atol: float = 1e-10
    max_step: float | None = None

    def __post_init__(self) -> None:
        if self.duration <= 0:
            raise SimulationError(f"duration must be positive, got {self.duration}")
        if self.n_points < 2:
            raise SimulationError(f"n_points must be at least 2, got {self.n_points}")
        if self.n_points > 200_000:
            raise SimulationError("n_points exceeds the 200000 point limit")
        if self.method not in SUPPORTED_METHODS:
            raise SimulationError(
                f"unsupported method {self.method!r}; expected one of {SUPPORTED_METHODS}"
            )
        if not (0 < self.rtol < 1):
            raise SimulationError(f"rtol must lie in (0, 1), got {self.rtol}")
        if self.atol <= 0:
            raise SimulationError(f"atol must be positive, got {self.atol}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "duration": self.duration,
            "n_points": self.n_points,
            "method": self.method,
            "rtol": self.rtol,
            "atol": self.atol,
            "max_step": self.max_step,
        }


@dataclass(frozen=True, slots=True)
class SimulationResult:
    """Time series, diagnostics and the full input record that produced them."""

    model_id: str
    model_version: str
    time: np.ndarray
    states: dict[str, np.ndarray]
    algebraic: dict[str, np.ndarray]
    parameters: ParameterSet
    initial_conditions: dict[str, float]
    settings: SimulationSettings
    stability: StabilityReport
    solver_message: str
    solver_success: bool
    run_hash: str
    environment: dict[str, str]
    evidence_level: EvidenceLevel
    quantitative_biological_claim_supported: bool

    @property
    def state_names(self) -> tuple[str, ...]:
        return tuple(self.states)

    def final_state(self) -> dict[str, float]:
        return {name: float(series[-1]) for name, series in self.states.items()}

    def summary(self) -> dict[str, Any]:
        """Scalar summaries that are well defined for any run."""
        out: dict[str, Any] = {}
        for name, series in {**self.states, **self.algebraic}.items():
            out[name] = {
                "final": float(series[-1]),
                "max": float(np.max(series)),
                "min": float(np.min(series)),
                "time_of_max": float(self.time[int(np.argmax(series))]),
            }
        return out

    def to_dict(self, include_series: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model_id": self.model_id,
            "model_version": self.model_version,
            "run_hash": self.run_hash,
            "solver_success": self.solver_success,
            "solver_message": self.solver_message,
            "settings": self.settings.to_dict(),
            "initial_conditions": self.initial_conditions,
            "parameters": self.parameters.to_dict(),
            "stability": self.stability.to_dict(),
            "summary": self.summary(),
            "environment": self.environment,
            "evidence_level": self.evidence_level.value,
            "quantitative_biological_claim_supported": (
                self.quantitative_biological_claim_supported
            ),
            "interpretation_notice": INTERPRETATION_NOTICE,
        }
        if include_series:
            payload["time"] = self.time.tolist()
            payload["states"] = {k: v.tolist() for k, v in self.states.items()}
            payload["algebraic"] = {k: v.tolist() for k, v in self.algebraic.items()}
        return payload


INTERPRETATION_NOTICE = (
    "Output of an abstract mathematical model. Unless every parameter is "
    "CALIBRATED or EXPERIMENTAL, these trajectories describe the model's "
    "behaviour and not a measured biological system."
)


class QuorumSimulationEngine:
    """Composes mathematical components into an ODE system and integrates it.

    The engine is deliberately ignorant of quorum-sensing biology. It knows how
    to order components, validate parameters, integrate, check numerical health
    and record provenance. The biology lives in the components and in the
    evidence attached to the parameters.
    """

    def __init__(
        self,
        model_id: str,
        derivative_components: Sequence[DerivativeComponent],
        algebraic_components: Sequence[AlgebraicComponent] = (),
        model_version: str = "1.0.0",
        description: str = "",
    ) -> None:
        if not derivative_components:
            raise SimulationError("a model needs at least one derivative component")
        seen_states: list[str] = []
        for component in derivative_components:
            if not component.state_variable:
                raise SimulationError(
                    f"{component.component_id}: no state_variable declared"
                )
            if component.state_variable in seen_states:
                raise SimulationError(
                    f"two components advance state {component.state_variable!r}; "
                    "each state variable needs exactly one derivative component"
                )
            seen_states.append(component.state_variable)

        algebraic_outputs = [c.output_name for c in algebraic_components]
        if len(set(algebraic_outputs)) != len(algebraic_outputs):
            raise SimulationError("duplicate algebraic output names")
        overlap = set(algebraic_outputs) & set(seen_states)
        if overlap:
            raise SimulationError(
                f"algebraic output(s) {sorted(overlap)} collide with state variables"
            )

        # Any component declaring requires_algebraic must have its dependency met.
        for component in (*derivative_components, *algebraic_components):
            for required in getattr(component, "requires_algebraic", ()):
                if required not in algebraic_outputs:
                    raise SimulationError(
                        f"{component.component_id} requires algebraic quantity "
                        f"{required!r}, which no component in this model provides"
                    )

        self.model_id = model_id
        self.model_version = model_version
        self.description = description
        self.derivative_components = tuple(derivative_components)
        self.algebraic_components = tuple(algebraic_components)
        self.state_names = tuple(seen_states)
        self.algebraic_names = tuple(algebraic_outputs)
        self._specs = self._merge_specs()

    # -- Introspection ----------------------------------------------------
    def _merge_specs(self) -> tuple[ParameterSpec, ...]:
        merged: dict[str, ParameterSpec] = {}
        for component in (*self.derivative_components, *self.algebraic_components):
            for spec in component.parameter_specs:
                existing = merged.get(spec.name)
                if existing is None:
                    merged[spec.name] = spec
                    continue
                if existing.unit != spec.unit:
                    raise SimulationError(
                        f"parameter {spec.name!r} declared with conflicting units "
                        f"{existing.unit!r} and {spec.unit!r}"
                    )
                # Shared parameter: keep the tighter admissible range.
                merged[spec.name] = ParameterSpec(
                    name=spec.name,
                    unit=spec.unit,
                    description=existing.description,
                    minimum=_tighter(existing.minimum, spec.minimum, max),
                    maximum=_tighter(existing.maximum, spec.maximum, min),
                    default=existing.default,
                    strictly_positive=existing.strictly_positive or spec.strictly_positive,
                )
        return tuple(merged.values())

    @property
    def parameter_specs(self) -> tuple[ParameterSpec, ...]:
        return self._specs

    def describe(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "model_version": self.model_version,
            "description": self.description,
            "state_variables": list(self.state_names),
            "algebraic_quantities": list(self.algebraic_names),
            "components": [c.describe() for c in self.derivative_components]
            + [c.describe() for c in self.algebraic_components],
            "parameters": [spec.to_dict() for spec in self._specs],
        }

    # -- Integration ------------------------------------------------------
    def build_parameter_set(
        self,
        values: Mapping[str, float] | None = None,
        provenance: Mapping[str, Provenance] | None = None,
    ) -> ParameterSet:
        return build_parameters(self._specs, values, provenance)

    def _algebraic_values(
        self, state: dict[str, float], parameters: ParameterSet
    ) -> dict[str, float]:
        values: dict[str, float] = {}
        for component in self.algebraic_components:
            values[component.output_name] = component.evaluate(
                {**state, **values}, parameters
            )
        return values

    def rhs(self, t: float, y: np.ndarray, parameters: ParameterSet) -> list[float]:
        """Right-hand side of the ODE system. Pure: no hidden state."""
        state = {name: float(y[i]) for i, name in enumerate(self.state_names)}
        state.update(self._algebraic_values(state, parameters))
        return [
            component.derivative(state, parameters)
            for component in self.derivative_components
        ]

    def simulate(
        self,
        initial_conditions: Mapping[str, float],
        parameter_values: Mapping[str, float] | None = None,
        settings: SimulationSettings | None = None,
        provenance: Mapping[str, Provenance] | None = None,
    ) -> SimulationResult:
        settings = settings or SimulationSettings()
        parameters = self.build_parameter_set(parameter_values, provenance)
        y0 = self._validate_initial_conditions(initial_conditions)

        t_eval = np.linspace(0.0, settings.duration, settings.n_points)
        solve_kwargs: dict[str, Any] = {
            "fun": lambda t, y: self.rhs(t, y, parameters),
            "t_span": (0.0, settings.duration),
            "y0": y0,
            "t_eval": t_eval,
            "method": settings.method,
            "rtol": settings.rtol,
            "atol": settings.atol,
        }
        if settings.max_step is not None:
            solve_kwargs["max_step"] = settings.max_step

        try:
            solution = solve_ivp(**solve_kwargs)
        except Exception as exc:  # pragma: no cover - solver-internal failures
            raise SimulationError(f"integration failed: {exc}") from exc

        # Kept as an explicit block rather than a ternary: the reason the early
        # exit is handled this way is the point, and it belongs next to the branch.
        if solution.y.shape[1] != len(t_eval):  # noqa: SIM108
            # The solver stopped early (typically a blow-up). Keep what exists
            # and let the stability report say so, rather than silently padding.
            t_out = solution.t
        else:
            t_out = t_eval

        states = {
            name: np.asarray(solution.y[i], dtype=float)
            for i, name in enumerate(self.state_names)
        }
        algebraic = self._algebraic_series(states, parameters)
        stability = check_stability(
            time=t_out,
            states=states,
            requested_points=settings.n_points,
            solver_success=bool(solution.success),
        )

        return SimulationResult(
            model_id=self.model_id,
            model_version=self.model_version,
            time=t_out,
            states=states,
            algebraic=algebraic,
            parameters=parameters,
            initial_conditions=dict(
                # strict=True: y0 is built from state_names, so a length
                # mismatch here is a bug and should not pass silently.
                zip(self.state_names, (float(v) for v in y0), strict=True)
            ),
            settings=settings,
            stability=stability,
            solver_message=str(solution.message),
            solver_success=bool(solution.success),
            run_hash=self.run_hash(initial_conditions, parameters, settings),
            environment=environment_fingerprint(),
            evidence_level=parameters.weakest_evidence,
            quantitative_biological_claim_supported=(
                parameters.supports_quantitative_biological_claim()
            ),
        )

    def _algebraic_series(
        self, states: dict[str, np.ndarray], parameters: ParameterSet
    ) -> dict[str, np.ndarray]:
        if not self.algebraic_components:
            return {}
        length = len(next(iter(states.values())))
        series: dict[str, list[float]] = {name: [] for name in self.algebraic_names}
        # Recomputed from the integrated states so the reported R(S) is exactly
        # the function of the reported S, with no interpolation artefacts.
        for i in range(length):
            point = {name: float(values[i]) for name, values in states.items()}
            computed = self._algebraic_values(point, parameters)
            for name, value in computed.items():
                series[name].append(value)
        return {name: np.asarray(values, dtype=float) for name, values in series.items()}

    def _validate_initial_conditions(
        self, initial_conditions: Mapping[str, float]
    ) -> np.ndarray:
        unknown = set(initial_conditions) - set(self.state_names)
        if unknown:
            raise SimulationError(
                "unknown initial condition(s): "
                + ", ".join(sorted(unknown))
                + f"; expected {list(self.state_names)}"
            )
        missing = set(self.state_names) - set(initial_conditions)
        if missing:
            raise SimulationError(
                "missing initial condition(s): " + ", ".join(sorted(missing))
            )
        values = []
        for name in self.state_names:
            raw = initial_conditions[name]
            try:
                numeric = float(raw)
            except (TypeError, ValueError) as exc:
                raise SimulationError(f"initial condition {name}: not a number") from exc
            if not np.isfinite(numeric):
                raise SimulationError(f"initial condition {name}: must be finite")
            if numeric < 0:
                raise SimulationError(
                    f"initial condition {name}: negative values are not meaningful "
                    "for populations, concentrations or response levels"
                )
            values.append(numeric)
        return np.asarray(values, dtype=float)

    def run_hash(
        self,
        initial_conditions: Mapping[str, float],
        parameters: ParameterSet,
        settings: SimulationSettings,
    ) -> str:
        """A stable digest of everything that determines the trajectory."""
        payload = {
            "model_id": self.model_id,
            "model_version": self.model_version,
            "components": [c.component_id for c in self.derivative_components]
            + [c.component_id for c in self.algebraic_components],
            "initial_conditions": {
                name: float(initial_conditions[name]) for name in self.state_names
            },
            "parameters": parameters.values_dict(),
            "settings": settings.to_dict(),
            "engine_version": __version__,
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _tighter(a: float | None, b: float | None, chooser) -> float | None:
    if a is None:
        return b
    if b is None:
        return a
    return chooser(a, b)


def environment_fingerprint() -> dict[str, str]:
    """Versions that can change a numerical result, recorded with every run."""
    import scipy

    return {
        "quoromex": __version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "platform": platform.platform(),
    }


__all__ = [
    "QuorumSimulationEngine",
    "SimulationSettings",
    "SimulationResult",
    "SimulationError",
    "ParameterError",
    "SUPPORTED_METHODS",
    "INTERPRETATION_NOTICE",
]
