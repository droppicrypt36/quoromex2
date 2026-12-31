"""Molecular descriptor computation.

RDKit is the backend. When RDKit is not installed the service reports that
plainly through :class:`BackendUnavailable` and the API answers 503 — it does
not substitute an approximation and label it a descriptor.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from ..core.provenance import EvidenceLevel
from .records import Compound, MolecularProperties


class BackendUnavailable(RuntimeError):
    """Raised when the chemistry toolkit required for an operation is absent."""


class InvalidStructure(ValueError):
    """Raised when a SMILES string cannot be parsed by the backend."""


class DescriptorBackend(ABC):
    """Interface every chemistry toolkit integration implements."""

    name: str = "abstract"

    @property
    @abstractmethod
    def available(self) -> bool: ...

    @property
    def version(self) -> str | None:
        return None

    @abstractmethod
    def descriptors(self, smiles: str) -> dict[str, Any]: ...

    @abstractmethod
    def canonical_smiles(self, smiles: str) -> str: ...

    @abstractmethod
    def inchikey(self, smiles: str) -> str: ...

    @abstractmethod
    def fingerprint(self, smiles: str, n_bits: int = 2048) -> Any: ...

    @abstractmethod
    def similarity(self, smiles_a: str, smiles_b: str, n_bits: int = 2048) -> float: ...

    def require(self) -> None:
        if not self.available:
            raise BackendUnavailable(
                f"chemistry backend {self.name!r} is not available. Install it with "
                "`pip install rdkit` (see docs/DEVELOPMENT_GUIDE.md). No descriptor "
                "values are produced without it."
            )


class RDKitBackend(DescriptorBackend):
    """RDKit-backed descriptors, fingerprints and similarity."""

    name = "rdkit"

    def __init__(self) -> None:
        self._rdkit = None
        try:  # pragma: no cover - exercised only where RDKit is installed
            import rdkit  # noqa: F401
            from rdkit import Chem  # noqa: F401

            self._rdkit = rdkit
        except ImportError:
            self._rdkit = None

    @property
    def available(self) -> bool:
        return self._rdkit is not None

    @property
    def version(self) -> str | None:
        if self._rdkit is None:
            return None
        return getattr(self._rdkit, "__version__", None)  # pragma: no cover

    def _mol(self, smiles: str):  # pragma: no cover - requires RDKit
        self.require()
        from rdkit import Chem

        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            raise InvalidStructure(f"RDKit could not parse SMILES: {smiles!r}")
        return mol

    def descriptors(self, smiles: str) -> dict[str, Any]:  # pragma: no cover
        from rdkit.Chem import Crippen, Descriptors, Lipinski, rdMolDescriptors

        mol = self._mol(smiles)
        return {
            "molecular_weight": float(Descriptors.MolWt(mol)),
            "logp": float(Crippen.MolLogP(mol)),
            "hbd": int(Lipinski.NumHDonors(mol)),
            "hba": int(Lipinski.NumHAcceptors(mol)),
            "tpsa": float(rdMolDescriptors.CalcTPSA(mol)),
            "rotatable_bonds": int(Lipinski.NumRotatableBonds(mol)),
            "heavy_atoms": int(mol.GetNumHeavyAtoms()),
            "aromatic_rings": int(rdMolDescriptors.CalcNumAromaticRings(mol)),
        }

    def canonical_smiles(self, smiles: str) -> str:  # pragma: no cover
        from rdkit import Chem

        return Chem.MolToSmiles(self._mol(smiles))

    def inchikey(self, smiles: str) -> str:  # pragma: no cover
        from rdkit import Chem

        return Chem.MolToInchiKey(self._mol(smiles))

    def fingerprint(self, smiles: str, n_bits: int = 2048):  # pragma: no cover
        from rdkit.Chem import rdFingerprintGenerator

        generator = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=n_bits)
        return generator.GetFingerprint(self._mol(smiles))

    def similarity(
        self, smiles_a: str, smiles_b: str, n_bits: int = 2048
    ) -> float:  # pragma: no cover
        from rdkit import DataStructs

        return float(
            DataStructs.TanimotoSimilarity(
                self.fingerprint(smiles_a, n_bits), self.fingerprint(smiles_b, n_bits)
            )
        )


class UnavailableBackend(DescriptorBackend):
    """Used when no chemistry toolkit is installed. Every call raises."""

    name = "unavailable"

    @property
    def available(self) -> bool:
        return False

    def descriptors(self, smiles: str) -> dict[str, Any]:
        self.require()
        raise AssertionError("unreachable")

    def canonical_smiles(self, smiles: str) -> str:
        self.require()
        raise AssertionError("unreachable")

    def inchikey(self, smiles: str) -> str:
        self.require()
        raise AssertionError("unreachable")

    def fingerprint(self, smiles: str, n_bits: int = 2048) -> Any:
        self.require()
        raise AssertionError("unreachable")

    def similarity(self, smiles_a: str, smiles_b: str, n_bits: int = 2048) -> float:
        self.require()
        raise AssertionError("unreachable")


@lru_cache
def get_backend() -> DescriptorBackend:
    """Return the best available backend, or the explicit unavailable one."""
    rdkit_backend = RDKitBackend()
    if rdkit_backend.available:
        return rdkit_backend
    return UnavailableBackend()


@dataclass(frozen=True, slots=True)
class BackendStatus:
    name: str
    available: bool
    version: str | None
    capabilities: tuple[str, ...]
    install_hint: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "available": self.available,
            "version": self.version,
            "capabilities": list(self.capabilities),
            "install_hint": self.install_hint,
        }


def backend_status() -> BackendStatus:
    """Honest report of what the molecular layer can actually do right now."""
    backend = get_backend()
    if backend.available:
        return BackendStatus(
            name=backend.name,
            available=True,
            version=backend.version,
            capabilities=(
                "descriptors",
                "canonical_smiles",
                "inchikey",
                "fingerprint",
                "similarity",
            ),
            install_hint=None,
        )
    return BackendStatus(
        name=backend.name,
        available=False,
        version=None,
        capabilities=(),
        install_hint="pip install rdkit",
    )


class DescriptorService:
    """Computes descriptors for compounds through the configured backend."""

    def __init__(self, backend: DescriptorBackend | None = None) -> None:
        self.backend = backend or get_backend()

    @property
    def available(self) -> bool:
        return self.backend.available

    def compute(
        self, compound: Compound, fingerprint_bits: int = 2048
    ) -> MolecularProperties:
        self.backend.require()
        values = self.backend.descriptors(compound.smiles)
        return MolecularProperties(
            compound_id=compound.id,
            backend=self.backend.name,
            backend_version=self.backend.version,
            fingerprint_bits=fingerprint_bits,
            evidence_level=EvidenceLevel.PREDICTED,
            **values,
        )

    def compute_many(
        self, compounds: Sequence[Compound]
    ) -> tuple[list[MolecularProperties], list[dict[str, str]]]:
        """Compute descriptors for many compounds.

        Returns the successes and a list of per-compound failures. A structure
        the toolkit rejects is reported, not dropped.
        """
        self.backend.require()
        computed: list[MolecularProperties] = []
        failures: list[dict[str, str]] = []
        for compound in compounds:
            try:
                computed.append(self.compute(compound))
            except InvalidStructure as exc:
                failures.append(
                    {"compound_id": str(compound.id), "name": compound.name, "error": str(exc)}
                )
        return computed, failures

    def lipinski_profile(self, properties: MolecularProperties) -> dict[str, Any]:
        """Lipinski rule-of-five bookkeeping.

        A descriptive filter on physicochemical properties, widely used as a
        rough oral-bioavailability heuristic. It says nothing about activity.
        """
        checks = {
            "mw_under_500": _le(properties.molecular_weight, 500),
            "logp_under_5": _le(properties.logp, 5),
            "hbd_under_5": _le(properties.hbd, 5),
            "hba_under_10": _le(properties.hba, 10),
        }
        evaluated = [v for v in checks.values() if v is not None]
        return {
            "checks": checks,
            "violations": sum(1 for v in evaluated if v is False),
            "evaluable": len(evaluated),
            "interpretation": (
                "Descriptive physicochemical filter only. It is not a prediction "
                "of activity, safety or quorum-quenching effect."
            ),
        }


def _le(value: float | int | None, limit: float) -> bool | None:
    if value is None:
        return None
    return value <= limit


__all__ = [
    "DescriptorService",
    "DescriptorBackend",
    "RDKitBackend",
    "UnavailableBackend",
    "BackendUnavailable",
    "InvalidStructure",
    "get_backend",
    "backend_status",
    "BackendStatus",
]
