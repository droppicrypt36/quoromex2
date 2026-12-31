# Development guide

## Setup

Python 3.12 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd backend
python -m alembic upgrade head
python -m pytest                   # expect 205 passing
uvicorn quoromex.main:app --reload --port 8000
```

RDKit arrives with `requirements.txt`. Without it the platform still runs: the
descriptor endpoints return 503 with an install hint and `/api/v1/health`
reports the backend as unavailable. Nothing is approximated in its place.

## Configuration

All settings are environment variables prefixed `QUOROMEX_`, or lines in a
`.env` file in the backend working directory. See `.env.example`.

| Variable | Default | Notes |
| --- | --- | --- |
| `QUOROMEX_DATABASE_URL` | `sqlite:///<project>/quoromex.db` | `postgresql+psycopg://user:pass@host:5432/db` for deployment |
| `QUOROMEX_API_KEY` | unset | Unset means the API is **open**; the app warns at startup and at `/health` |
| `QUOROMEX_LOG_LEVEL` | `INFO` | |
| `QUOROMEX_MAX_SIMULATION_DURATION_HOURS` | `10000` | Ceiling on one request |
| `QUOROMEX_MAX_SIMULATION_POINTS` | `50000` | Ceiling on one request |
| `QUOROMEX_MAX_SCENARIOS_PER_REQUEST` | `10` | |

### Costs

Nothing in this stack calls a paid service. SQLite needs no infrastructure;
PostgreSQL via Docker Compose runs locally. The only costs that would arise are
ones you add: a managed database, a cloud host, or a third-party molecular
service behind an API key. None is wired in, and none is required to run
everything described here.

---

## Adding a mathematical component

A component owns one piece of mathematics and declares its own parameters.

```python
from quoromex.biosim.models.base import DerivativeComponent
from quoromex.biosim.parameters import ParameterSpec


class SaturatingProductionModel(DerivativeComponent):
    component_id = "signal.saturating"
    name = "Saturating signal production"
    description = "Production saturates at high population. Phenomenological."
    state_variable = "S"

    @property
    def parameter_specs(self):
        return (
            ParameterSpec(
                name="alpha_max", unit="a.u./h",
                description="Maximum population-wide production rate.",
                minimum=0.0, maximum=1e6, default=1.0,
            ),
            ParameterSpec(
                name="Kn", unit="a.u.",
                description="Population at half-maximal production.",
                minimum=0.0, maximum=1e9, default=0.5, strictly_positive=True,
            ),
            ParameterSpec(
                name="delta", unit="1/h",
                description="First-order signal turnover.",
                minimum=0.0, maximum=1e3, default=0.3,
            ),
        )

    def derivative(self, state, p):
        n = state["N"]
        return p.value("alpha_max") * n / (p.value("Kn") + n) - p.value("delta") * state["S"]
```

Rules the engine enforces for you:

- Every `ParameterSpec` needs a unit from `quoromex.core.units.KNOWN_UNITS`, or
  `units.DIMENSIONLESS`. Adding a unit is a deliberate edit to that set.
- A parameter shared with another component must declare the **same** unit;
  conflicting units raise at construction.
- Exactly one derivative component per state variable.
- Declare dependencies on algebraic quantities with
  `requires_algebraic = ("R",)`; a missing provider raises at construction.

## Registering a model

```python
from quoromex.biosim.engine import QuorumSimulationEngine
from quoromex.core.registry import registry


def build_saturating():
    return QuorumSimulationEngine(
        model_id="quorum.saturating",
        model_version="1.0.0",
        description="Saturating production variant.",
        derivative_components=(
            LogisticPopulationModel(),
            SaturatingProductionModel(),
            FirstOrderResponseModel(),
        ),
        algebraic_components=(HillDetectionModel(),),
    )


registry.register(
    model_id="quorum.saturating", version="1.0.0",
    title="Saturating signal production",
    summary="Production saturates at high population density.",
    factory=build_saturating, tags=("abstract", "variant"),
)
```

Register it in `quoromex/biosim/catalog.py` so it loads with the application.
**Never redefine a published version** — the registry refuses, because old runs
must keep describing what actually ran. Bump the version instead.

Every new model needs: a test against a closed form or a known equilibrium, a
boundary-condition test, and an entry in `docs/SCIENTIFIC_MODEL.md` with each
parameter's unit and what it is not.

## Adding a chemistry backend

Implement `DescriptorBackend` (see `molecular/descriptors.py`): `available`,
`version`, `descriptors`, `canonical_smiles`, `inchikey`, `fingerprint`,
`similarity`. Return real values or raise `BackendUnavailable` /
`InvalidStructure`. Do not return an approximation labelled as a descriptor —
that is the one thing the abstraction exists to prevent.

## Implementing the docking integration

`AutoDockVinaEngine` defines the interface, the result schema and the
configuration contract; the execution path is absent and `analyse()` raises.
To implement it:

1. Keep `available` honest — probe the binary, do not trust a configured path.
2. Record `engine_version`, `exhaustiveness` and `seed` in
   `InteractionAnalysis.parameters`. A score without them is not reproducible.
3. Leave `evidence_level` at `PREDICTED` and `score_units` naming the scoring
   function. The record must not present a score as an affinity.
4. Report replicate spread in `uncertainty` when you run more than one pose.

## Database changes

```bash
cd backend
python -m alembic revision --autogenerate -m "add x"
python -m alembic upgrade head
python -m alembic downgrade -1        # always verify the downgrade
```

`migrations/env.py` installs a `render_item` hook so the project's `GUID` and
`JSONVariant` types render as importable symbols; without it autogenerated
scripts fail at import. SQLite runs in batch mode so the same migrations apply
to both dialects.

Any new scientific table must carry provenance columns (`ProvenanceMixin`):
`evidence_level`, `data_source` and `method`. A scientific record without a
source is not one.

## Code style

`make lint` runs ruff (line length 100). Keep comments for decisions and
non-obvious constraints — why a value enters as `assumed`, why the Hill
function is computed in log space — not for restating the code.
