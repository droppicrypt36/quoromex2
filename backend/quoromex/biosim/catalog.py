"""The models shipped with QUOROMEX 2.0, registered at import time."""

from __future__ import annotations

from ..core.registry import registry
from .engine import QuorumSimulationEngine
from .models.detection import HillDetectionModel, LinearDetectionModel
from .models.population import (
    ExponentialPopulationModel,
    LogisticPopulationModel,
    StaticPopulationModel,
)
from .models.response import FirstOrderResponseModel, QuenchedResponseModel
from .models.signal import (
    AutoinducedSignalProductionModel,
    LinearSignalProductionModel,
)

CANONICAL_SUMMARY = (
    "Logistic growth, per-capita signal production with first-order turnover, "
    "a Hill detection function and a first-order downstream response. The "
    "reference abstract model: dN/dt = rN(1-N/K); dS/dt = aN - dS; "
    "R(S) = S^n/(Ks^n + S^n); dV/dt = bR(S) - gV."
)


def build_canonical() -> QuorumSimulationEngine:
    return QuorumSimulationEngine(
        model_id="quorum.canonical",
        model_version="1.0.0",
        description=CANONICAL_SUMMARY,
        derivative_components=(
            LogisticPopulationModel(),
            LinearSignalProductionModel(),
            FirstOrderResponseModel(),
        ),
        algebraic_components=(HillDetectionModel(),),
    )


def build_quenched() -> QuorumSimulationEngine:
    return QuorumSimulationEngine(
        model_id="quorum.quenched",
        model_version="1.0.0",
        description=(
            "The canonical model with a dimensionless exploratory quenching "
            "efficacy q acting on the response term. q is an in-silico knob, "
            "not a measured potency."
        ),
        derivative_components=(
            LogisticPopulationModel(),
            LinearSignalProductionModel(),
            QuenchedResponseModel(),
        ),
        algebraic_components=(HillDetectionModel(),),
    )


def build_autoinduced() -> QuorumSimulationEngine:
    return QuorumSimulationEngine(
        model_id="quorum.autoinduced",
        model_version="1.0.0",
        description=(
            "Positive feedback variant: signal production is itself induced by "
            "the detection response, giving a sharper switch."
        ),
        derivative_components=(
            LogisticPopulationModel(),
            AutoinducedSignalProductionModel(),
            FirstOrderResponseModel(),
        ),
        algebraic_components=(HillDetectionModel(),),
    )


def build_signal_only() -> QuorumSimulationEngine:
    return QuorumSimulationEngine(
        model_id="quorum.signal_only",
        model_version="1.0.0",
        description=(
            "Population held constant, isolating signal accumulation and the "
            "downstream response. Used to test the signal submodel on its own."
        ),
        derivative_components=(
            StaticPopulationModel(),
            LinearSignalProductionModel(),
            FirstOrderResponseModel(),
        ),
        algebraic_components=(HillDetectionModel(),),
    )


def build_linear_detection_control() -> QuorumSimulationEngine:
    return QuorumSimulationEngine(
        model_id="quorum.linear_detection_control",
        model_version="1.0.0",
        description=(
            "The canonical model with the Hill switch replaced by a saturating "
            "linear detector, to test how far a conclusion depends on the "
            "sigmoidal shape assumption."
        ),
        derivative_components=(
            LogisticPopulationModel(),
            LinearSignalProductionModel(),
            FirstOrderResponseModel(),
        ),
        algebraic_components=(LinearDetectionModel(),),
    )


def build_exponential_growth() -> QuorumSimulationEngine:
    return QuorumSimulationEngine(
        model_id="quorum.exponential_growth",
        model_version="1.0.0",
        description=(
            "Unbounded growth over a short horizon. Deliberately divergent on "
            "long horizons; used to exercise the stability checker."
        ),
        derivative_components=(
            ExponentialPopulationModel(),
            LinearSignalProductionModel(),
            FirstOrderResponseModel(),
        ),
        algebraic_components=(HillDetectionModel(),),
    )


_SHIPPED = (
    ("quorum.canonical", "1.0.0", "Canonical quorum model", CANONICAL_SUMMARY, build_canonical, ("reference", "abstract")),
    (
        "quorum.quenched",
        "1.0.0",
        "Canonical model with quenching term",
        "Canonical dynamics plus a dimensionless exploratory quenching efficacy.",
        build_quenched,
        ("abstract", "quenching", "exploratory"),
    ),
    (
        "quorum.autoinduced",
        "1.0.0",
        "Auto-induced signal production",
        "Positive feedback on signal production; sharper switching behaviour.",
        build_autoinduced,
        ("abstract", "feedback"),
    ),
    (
        "quorum.signal_only",
        "1.0.0",
        "Signal dynamics with fixed population",
        "Population held constant to isolate signal and response dynamics.",
        build_signal_only,
        ("abstract", "submodel"),
    ),
    (
        "quorum.linear_detection_control",
        "1.0.0",
        "Linear detection control",
        "Shape-assumption control for the Hill detection function.",
        build_linear_detection_control,
        ("abstract", "control"),
    ),
    (
        "quorum.exponential_growth",
        "1.0.0",
        "Exponential growth (short horizon)",
        "Unbounded growth; exercises the numerical stability checker.",
        build_exponential_growth,
        ("abstract", "testing"),
    ),
)


def register_shipped_models(target=registry) -> None:
    """Register the shipped models, skipping any already present."""
    for model_id, version, title, summary, factory, tags in _SHIPPED:
        try:
            target.get(model_id, version)
        except Exception:
            target.register(
                model_id=model_id,
                version=version,
                title=title,
                summary=summary,
                factory=factory,
                tags=tags,
            )


register_shipped_models()


__all__ = [
    "register_shipped_models",
    "build_canonical",
    "build_quenched",
    "build_autoinduced",
    "build_signal_only",
    "build_linear_detection_control",
    "build_exponential_growth",
]
