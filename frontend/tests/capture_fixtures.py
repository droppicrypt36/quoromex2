"""Capture real API responses for the frontend tests.

The dashboard tests must not run against hand-written JSON. If a fixture is
invented, it can drift from what the backend actually returns and the tests go
on passing while the dashboard is broken in production. So every fixture here
is recorded from the real FastAPI application: this script boots it against a
throwaway database, seeds the minimum data each view needs, calls exactly the
endpoints ``static/app.js`` calls, and writes the responses verbatim.

Regenerate after any API change:

    python frontend/tests/capture_fixtures.py

A fixture whose shape changes will change this directory, the diff will show
it, and the frontend tests will fail if the dashboard cannot read the new
shape. That is the point.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
BACKEND = HERE.parent.parent / "backend"

# A throwaway database, so capturing never touches a real one.
_TMPDIR = tempfile.mkdtemp(prefix="quoromex-fixtures-")
os.environ["QUOROMEX_DATABASE_URL"] = f"sqlite:///{Path(_TMPDIR) / 'fixtures.db'}"
os.environ["QUOROMEX_LOG_LEVEL"] = "WARNING"
os.environ.pop("QUOROMEX_API_KEY", None)

sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402

from quoromex.main import create_app  # noqa: E402

V1 = "/api/v1"

COMPOUND = {
    "name": "4-hydroxy-2,5-dimethyl-3(2H)-furanone",
    "smiles": "CC1OC(=O)C(O)=C1C",
    "chemical_class": "furanone",
    "origin": "natural_product",
    "provenance": {
        "evidence_level": "literature_reported",
        "source": "frontend fixture capture",
    },
}

PROTEIN = {
    "name": "LasR transcriptional regulator",
    "organism": "Pseudomonas aeruginosa",
    "sequence": "MKTLRVQDEALFWQSAHGL",
    "accession": "FIXTURE001",
    "provenance": {
        "evidence_level": "literature_reported",
        "source": "frontend fixture capture",
    },
}

SIMULATION = {
    "model_id": "quorum.canonical",
    "initial_conditions": {"N": 0.01, "S": 0.0, "V": 0.0},
    "parameters": {},
    "settings": {"duration": 48.0, "n_points": 120},
    "persist": True,
}


_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")

# Every capture mints new UUIDs and stamps a new time, so an un-normalised
# fixture set differs on every run and the CI staleness check becomes noise.
# These two kinds of value are replaced with stable stand-ins. Nothing else is
# touched: the run hash is a sha256 of the model and inputs and stays real,
# which is also how this script doubles as a reproducibility check — if the
# numerics drift, the hash moves and the diff shows it.
_FROZEN_TIME = "2026-01-01T00:00:00Z"
_uuid_aliases: dict[str, str] = {}


def _alias(value: str) -> str:
    """Give each distinct UUID a stable stand-in, preserving cross-references."""
    if value not in _uuid_aliases:
        n = len(_uuid_aliases) + 1
        _uuid_aliases[value] = f"00000000-0000-4000-8000-{n:012d}"
    return _uuid_aliases[value]


def canonicalize(value):
    """Replace per-run UUIDs and timestamps so captures are reproducible."""
    if isinstance(value, dict):
        return {k: canonicalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [canonicalize(v) for v in value]
    if isinstance(value, str):
        if _UUID.match(value):
            return _alias(value)
        if _TIMESTAMP.match(value):
            return _FROZEN_TIME
    return value


def write(name: str, response) -> None:
    """Record one response, failing loudly rather than storing an error page."""
    if response.status_code >= 400:
        raise SystemExit(
            f"{name}: backend returned {response.status_code}\n"
            f"{json.dumps(response.json(), indent=2)[:800]}"
        )
    path = FIXTURES / f"{name}.json"
    body = canonicalize(response.json())
    path.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    print(f"  {name + '.json':44s} {response.status_code}  {path.stat().st_size:>7,d} B")


def main() -> int:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for stale in FIXTURES.glob("*.json"):
        stale.unlink()

    with TestClient(create_app()) as c:
        print("seeding:")
        compound = c.post(f"{V1}/molecules", json=COMPOUND)
        if compound.status_code != 201:
            raise SystemExit(f"seeding a compound failed: {compound.status_code} {compound.text[:400]}")
        compound_id = compound.json()["compound"]["id"]
        print(f"  compound {compound_id}")

        protein = c.post(f"{V1}/proteins", json=PROTEIN)
        if protein.status_code != 201:
            raise SystemExit(f"seeding a protein failed: {protein.status_code} {protein.text[:400]}")
        print(f"  protein  {protein.json()['id']}")

        simulation = c.post(f"{V1}/biosim/simulations", json=SIMULATION)
        if simulation.status_code != 201:
            raise SystemExit(f"seeding a run failed: {simulation.status_code} {simulation.text[:400]}")
        print(f"  run      {simulation.json()['run_hash'][:16]}…")

        print("\ncapturing:")
        # --- Overview
        write("health", c.get(f"{V1}/health"))
        write("biosim_models", c.get(f"{V1}/biosim/models"))
        write("biosim_results", c.get(f"{V1}/biosim/results?limit=8"))

        # --- BIO-SIM LAB
        write("biosim_model_canonical", c.get(f"{V1}/biosim/models/quorum.canonical"))
        write("biosim_simulation", simulation)
        write(
            "biosim_sensitivity",
            c.post(
                f"{V1}/biosim/sensitivity",
                json={
                    "model_id": "quorum.canonical",
                    "initial_conditions": SIMULATION["initial_conditions"],
                    "parameters": {},
                    "settings": SIMULATION["settings"],
                    "metric": "final_V",
                    "relative_step": 0.05,
                },
            ),
        )

        # --- Molecular Explorer
        write("molecular_backend", c.get(f"{V1}/molecular/analytics/backend"))
        write("molecules", c.get(f"{V1}/molecules?limit=200"))
        write("molecule_detail", c.get(f"{V1}/molecules/{compound_id}"))
        write("candidates", c.get(f"{V1}/molecular/candidates?limit=100"))
        write(
            "descriptors",
            c.post(
                f"{V1}/molecular/analytics/descriptors",
                json={"smiles": COMPOUND["smiles"]},
            ),
        )

        # --- Protein Explorer
        write("proteins", c.get(f"{V1}/proteins?limit=200"))

        # --- Discovery Engine
        write("hypotheses", c.get(f"{V1}/discovery/hypotheses?limit=50"))

    print(f"\n{len(list(FIXTURES.glob('*.json')))} fixtures written to {FIXTURES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
