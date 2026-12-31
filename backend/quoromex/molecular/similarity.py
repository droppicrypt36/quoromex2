"""Structural similarity search over a compound collection."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .descriptors import DescriptorBackend, InvalidStructure, get_backend
from .records import Compound


@dataclass(frozen=True, slots=True)
class SimilarityHit:
    compound_id: str
    name: str
    smiles: str
    similarity: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "compound_id": self.compound_id,
            "name": self.name,
            "smiles": self.smiles,
            "similarity": round(self.similarity, 6),
        }


class SimilarityService:
    """Tanimoto similarity over Morgan fingerprints.

    Tanimoto similarity on circular fingerprints measures *structural* overlap.
    Similar structures often behave similarly, and often do not; a high score is
    a reason to look, never evidence of shared activity.
    """

    def __init__(self, backend: DescriptorBackend | None = None, n_bits: int = 2048) -> None:
        self.backend = backend or get_backend()
        self.n_bits = n_bits

    @property
    def available(self) -> bool:
        return self.backend.available

    def pairwise(self, smiles_a: str, smiles_b: str) -> float:
        self.backend.require()
        return self.backend.similarity(smiles_a, smiles_b, self.n_bits)

    def search(
        self,
        query_smiles: str,
        compounds: Sequence[Compound],
        threshold: float = 0.0,
        limit: int = 25,
    ) -> tuple[list[SimilarityHit], list[dict[str, str]]]:
        """Rank ``compounds`` by similarity to the query.

        Returns the hits above ``threshold`` and the structures the toolkit
        could not parse, which are reported rather than silently skipped.
        """
        self.backend.require()
        if not 0.0 <= threshold <= 1.0:
            raise ValueError(f"threshold must lie in [0, 1], got {threshold}")
        # Parsing the query first turns a bad query into one clear error.
        self.backend.fingerprint(query_smiles, self.n_bits)

        hits: list[SimilarityHit] = []
        failures: list[dict[str, str]] = []
        for compound in compounds:
            try:
                score = self.backend.similarity(
                    query_smiles, compound.smiles, self.n_bits
                )
            except InvalidStructure as exc:
                failures.append({"compound_id": str(compound.id), "error": str(exc)})
                continue
            if score >= threshold:
                hits.append(
                    SimilarityHit(
                        compound_id=str(compound.id),
                        name=compound.name,
                        smiles=compound.smiles,
                        similarity=score,
                    )
                )
        hits.sort(key=lambda hit: (-hit.similarity, hit.name.lower()))
        return hits[:limit], failures


__all__ = ["SimilarityService", "SimilarityHit"]
