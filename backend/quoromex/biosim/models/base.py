"""Abstract base for BIO-SIM mathematical components.

Each component owns a small, independently testable piece of mathematics and
declares the parameters it needs. The simulation engine composes components; it
does not hard-code any equation itself.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence

from ..parameters import ParameterSet, ParameterSpec


class MathematicalComponent(ABC):
    """A named, parameterised piece of a dynamical model."""

    #: Stable identifier used in the model registry and in exports.
    component_id: str = ""

    #: Human-readable name.
    name: str = ""

    #: What this component represents, and what it deliberately does not.
    description: str = ""

    @property
    @abstractmethod
    def parameter_specs(self) -> Sequence[ParameterSpec]:
        """The parameters this component requires."""

    def describe(self) -> dict[str, object]:
        return {
            "component_id": self.component_id,
            "name": self.name,
            "description": self.description,
            "parameters": [spec.to_dict() for spec in self.parameter_specs],
        }


class DerivativeComponent(MathematicalComponent):
    """A component contributing a time derivative to one state variable."""

    #: The state variable this component advances, e.g. ``"N"``.
    state_variable: str = ""

    @abstractmethod
    def derivative(self, state: dict[str, float], p: ParameterSet) -> float:
        """Return d(state_variable)/dt for the given state and parameters."""


class AlgebraicComponent(MathematicalComponent):
    """A component computing an instantaneous algebraic quantity (no memory)."""

    #: The quantity produced, e.g. ``"R"`` for the detection response fraction.
    output_name: str = ""

    @abstractmethod
    def evaluate(self, state: dict[str, float], p: ParameterSet) -> float:
        """Return the algebraic quantity for the given state and parameters."""
