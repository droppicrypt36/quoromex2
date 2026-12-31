# Roadmap

Status of the eight development phases, and what each remaining item actually
involves. Nothing here is marked complete on the strength of a plan: a phase is
complete when its code runs and its tests pass.

## Completed

### Phase 001 — Project inspection ✅

Repository, dependencies and existing configuration inspected before any code
was written. Python 3.13 available, RDKit 2026.09.3 present, PostgreSQL client
present, Docker available.

### Phase 002 — Core foundation ✅

Project structure, FastAPI application, configuration through environment
variables, structured logging, SQLAlchemy models with UUID primary keys,
Alembic migrations, pytest infrastructure. 15 tables; `upgrade head` and
`downgrade base` both verified on a clean database.

### Phase 003 — BIO-SIM engine ✅

The mathematical framework: `PopulationModel`, `SignalProductionModel`,
`SignalDetectionModel`, `BiologicalResponseModel` and
`QuorumSimulationEngine`, composed through a model registry with six
registered models. Numerical integration via SciPy, mandatory unit
declarations, parameter range validation, numerical stability reporting,
reproducible run hashes, local sensitivity analysis, scenario comparison and
CSV/JSON export with traceability headers. Verified against closed-form
solutions where they exist — see `TESTING.md`.

### Phase 004 — Molecular engine ✅

Compound and protein records with mandatory provenance, RDKit-backed
descriptors, Morgan fingerprints, Tanimoto similarity search, and
evidence-aware candidate prioritization under a fixed, published rubric. The
interaction-analysis interface exists and declares `vina` unimplemented rather
than returning a fabricated score.

### Phase 005 — Discovery Bridge ✅

The provenance gate between the engines. A computational prediction cannot
become a calibrated simulation parameter without documented, non-circular
calibration in matching units. Hypothesis records track falsifiability;
reports state their own evidential standing and have no conclusion field.

### Phase 007 — Integration ✅

The whole system runs: API serves, dashboard serves, database persists,
migrations apply and roll back, 205 tests pass, 95% statement coverage.

### Phase 008 — Documentation ✅

`README.md`, `ARCHITECTURE.md`, `SCIENTIFIC_MODEL.md`, `API_REFERENCE.md`,
`DEVELOPMENT_GUIDE.md`, `TESTING.md`, `ROADMAP.md`.

## In progress

### Phase 006 — Frontend ◐

**Done:** a complete, dependency-free dashboard (HTML + Plotly, served by
FastAPI) covering Overview, Molecular Explorer, Protein Explorer, BIO-SIM LAB,
Discovery Engine and Scientific Reports. Every view reads live data from the
API. No button on it is decorative. 49 jsdom tests run the real `app.js` against
fixtures recorded from the real API, and CI re-records them and fails on a diff
— see `TESTING.md`.

**Not done:** the React + TypeScript + Vite + Tailwind build described in the
project specification, and any test in a real browser.

The migration is a real decision, not a formality. The current dashboard works,
installs nothing, and is served by the same process as the API. Moving to React
buys component tests, a type-checked API client and a maintainable path to
complex interactive views; it costs a build step, a `node_modules` tree and a
second thing to deploy. Worth doing when the interface grows past what one
`app.js` can hold cleanly — not before.

If and when it happens, do it in this order: generate a typed client from
`/openapi.json` (the schemas are already typed, so this is close to free),
port BIO-SIM LAB first since it is the most interactive view, keep the HTML
dashboard served until the React build reaches parity, and add component tests
as each view lands rather than afterwards.

## Remaining work, in the order it is worth doing

### 1. A real-browser pass

The dashboard tests run in jsdom, which is a DOM implementation rather than a
renderer: they prove the data flow and the wiring, not that anything looks
right. Layout, CSS regressions and whatever Plotly actually draws are untested —
`Plotly.newPlot` is stubbed and the tests assert the data handed to it. A small
Playwright run over the seven views would close that, and is worth more than
porting the dashboard to React.

### 2. PostgreSQL in CI

Tests run on SQLite. The migration is verified on SQLite too. JSONB behaviour,
concurrent writes and PostgreSQL-specific constraints are therefore unverified.
Adding a `postgres` service to the CI job and running the suite twice closes
this.

### 3. User accounts

The `users` table and a password-hash column exist; there is no registration,
login or session flow. Authentication today is a single shared `X-API-Key`
secret, and `/api/v1/health` reports when even that is unset. Anything
multi-user — per-user candidate lists, attribution in the audit trail beyond a
key, shared hypotheses — depends on this.

### 4. AutoDock Vina integration

The engine interface, result schema and configuration contract exist; calling
it raises `EngineUnavailable`. Integrating it means shipping or requiring the
Vina binary, managing receptor preparation, and — most importantly — keeping
the existing rule that a docking score is reported as a docking score and never
as a binding affinity.

### 5. OpenMM molecular dynamics

Not integrated and not interfaced. The heaviest remaining item by far: it needs
force fields, solvation, equilibration protocols and, realistically, a GPU. It
is also the one whose results are easiest to over-interpret, so it should not
be started before the provenance gate has been exercised on simpler evidence.

### 6. Machine learning in AI Discovery

Candidate prioritization today is a transparent, published, hand-written
rubric — deliberately, because with no training data a model would be a
confident guess with no audit trail. `torch`, `scikit-learn` and
`transformers` are not dependencies; `scikit-learn` is available in the
environment but unused by the code. Introduce a model only when there is real
labelled data to train it on, and keep the rubric alongside it as the
interpretable baseline.

### 7. Declared-but-unused dependency

`biopython>=1.83` is in `requirements.txt` but nothing imports it; protein
sequence validation is hand-rolled. Either use it for the structure-parsing
work it was listed for, or drop it — the specification asks for no unnecessary
dependencies.

## What any of this costs to run

Nothing in the repository today reaches a paid service. The stack runs locally
on SQLite; PostgreSQL via `docker compose` is also free on your own machine.

Costs begin only at three points, none of which has been triggered:

| Item | Where cost starts |
| --- | --- |
| Hosting the API | Any cloud host, once it leaves localhost |
| Managed PostgreSQL | If you use a hosted database instead of the container |
| OpenMM at scale | GPU compute, whether rented or owned |

AutoDock Vina, RDKit, SciPy and the rest of the current stack are free and
open-source. Check the price of a host before deploying, not after.

## Out of scope, permanently

The platform is confined to computational research and non-operational
mathematical modelling. It implements no laboratory protocols, no biological
agent engineering, and nothing aimed at increasing pathogenicity or virulence.
This is not a sequencing decision: it is not on the roadmap at all.
