# QUOROMEX 2.0

Computational biotechnology platform for research on bacterial communication,
quorum sensing and quorum quenching.

**What it is in one line:** a FastAPI + SciPy research platform that simulates
abstract mathematical models of bacterial communication and manages molecular
candidate data, built so that a computational prediction can never be mistaken
for an experimentally demonstrated effect.

`Python 3.12+` · `FastAPI` · `SciPy` · `RDKit` · `PostgreSQL/SQLite` ·
`254 tests` · `95% coverage` · `MIT`

> **Status:** working first milestone, not a finished product. It contains no
> real biological data and no experimental validation — it models equations.
> [What runs and what does not](#what-runs-and-what-does-not) is the section
> worth reading before anything else.

Two independent engines, one shared scientific-integrity architecture:

- **QUOROMEX BIO-SIM** — abstract mathematical modelling of population, signal
  and response dynamics. Numerical integration, parameter validation with
  mandatory units, stability checks, local sensitivity analysis, scenario
  comparison and reproducible, exportable results.
- **QUOROMEX MOLECULAR** — chemical and protein records with provenance,
  RDKit-backed molecular descriptors, structural similarity search, and
  evidence-aware candidate prioritization.
- **DISCOVERY BRIDGE** — the only sanctioned connection between them, built
  around one rule: *a computational prediction is never the same object as an
  experimentally demonstrated effect.*

---

## Quick start

```bash
# 1. Install (Python 3.12+)
pip install -r backend/requirements.txt

# 2. Create the database schema
cd backend && python -m alembic upgrade head

# 3. Run the API and dashboard
uvicorn quoromex.main:app --reload --port 8000
```

Then open:

| URL | What it is |
| --- | --- |
| <http://localhost:8000/> | Scientific dashboard |
| <http://localhost:8000/docs> | Interactive OpenAPI documentation |
| <http://localhost:8000/api/v1/health> | Component status, honestly reported |

With `make` available, the same three steps are `make install`, `make migrate`,
`make run`. Run the tests with `make test` (backend) and `make test-frontend`
(dashboard, after `make install-frontend` once), or both with `make test-all`.

With Docker, `docker compose up --build` starts PostgreSQL and the API together
and applies the migrations.

No step above reaches a paid service: the stack runs entirely on your machine
with SQLite by default, and PostgreSQL only if you point it there.

---

## What runs, and what does not

This is a first milestone, and the distinction matters more than the feature
list. Nothing below is dressed up as working when it is not.

**Working and tested (205 backend tests + 49 dashboard tests passing):**

- BIO-SIM engine with six registered models, verified against closed-form
  solutions where they exist (logistic growth, exponential decay of signal,
  the full system's analytic equilibrium).
- Mandatory unit declarations, parameter range validation, numerical stability
  reporting, reproducible run hashes, CSV/JSON export with traceable headers.
- Local sensitivity analysis and scenario comparison under identical numerics.
- Molecular records with provenance, RDKit descriptors, Tanimoto similarity
  search, candidate prioritization under a fixed, published rubric.
- The Discovery Bridge provenance gate, which refuses to promote a prediction
  to a calibrated parameter without a documented, non-circular calibration.
- REST API with typed schemas, audit logging, optional API-key authentication,
  SQLite/PostgreSQL persistence and Alembic migrations (upgrade and downgrade
  both verified).
- A functional dashboard: every view reads live data from the API, and no
  button on it is decorative. Its tests run the real `app.js` in jsdom against
  fixtures recorded from the real API, and CI re-records them and fails if the
  API has changed shape.

**Defined but deliberately not implemented:**

- **AutoDock Vina docking.** The engine interface, the result schema and the
  configuration contract exist. Calling it raises `EngineUnavailable`. It does
  not return a score, fabricated or otherwise.
- **OpenMM molecular dynamics.** Not integrated.
- **User accounts.** The `users` table and a password-hash column exist; there
  is no registration, login or session flow. Authentication today is a single
  shared `X-API-Key` secret, and `/api/v1/health` reports when even that is
  unset.
- **React / TypeScript / Vite frontend.** The current dashboard is a
  dependency-free HTML + Plotly application served by FastAPI. It is complete
  and functional, but it is not the React build described in the project
  specification; that migration is Phase 006 in `docs/ROADMAP.md`.
- **Browser-level frontend tests.** The dashboard's 49 tests run in jsdom,
  which is a DOM implementation and not a renderer: they prove the markup,
  requests and wiring, not that the page looks right. `Plotly.newPlot` is
  stubbed, so they assert the data handed to it, never the chart itself.

---

## Documentation

| File | Contents |
| --- | --- |
| `docs/ARCHITECTURE.md` | Module layout, dependency direction, design decisions |
| `docs/SCIENTIFIC_MODEL.md` | The equations, every parameter with its unit, assumptions and what the model cannot say |
| `docs/API_REFERENCE.md` | Every endpoint with request and response shapes |
| `docs/DEVELOPMENT_GUIDE.md` | Setup, configuration, adding a model, adding a backend |
| `docs/TESTING.md` | Test layout, what is covered, what is not |
| `docs/ROADMAP.md` | Phases completed and what each remaining one involves |

---

## Scientific integrity

These are enforced in code, not just documented:

1. **Every parameter declares a unit** or declares itself dimensionless.
   A missing unit is a validation error.
2. **Every value carries an evidence level** — assumed, predicted,
   literature-reported, calibrated or experimental — and only the last two may
   support a quantitative biological claim.
3. **Overriding a parameter resets its provenance to `assumed`.** A new value
   cannot inherit a calibrated pedigree it does not have.
4. **A docking score is not a binding affinity**, and the record type says so
   in its own schema and interpretation.
5. **Priority ranks research effort, not efficacy.** The rubric is a fixed,
   published, interpretable formula; missing data is penalised, never imputed.
6. **Negative and contradicting results are preserved**, lower a candidate's
   priority, and are surfaced in reports rather than buried.
7. **Reports have no conclusion field.** They state their own evidential
   standing and limitations; the conclusion is the researcher's to draw.

The platform is confined to computational research and non-operational
mathematical modelling. It implements no laboratory protocols, no biological
agent engineering, and nothing aimed at increasing pathogenicity or virulence.

---

## Project layout

```
quoromex2/
├── backend/
│   ├── quoromex/
│   │   ├── core/          units, provenance, model registry, audit
│   │   ├── biosim/        mathematical components, engine, sensitivity, export
│   │   ├── molecular/     records, descriptors, similarity, candidates
│   │   ├── bridge/        hypotheses, parameter gate, reporting
│   │   ├── db/            SQLAlchemy models and session management
│   │   ├── api/v1/        REST endpoints
│   │   ├── schemas/       request/response models
│   │   ├── config.py      environment-driven settings
│   │   └── main.py        FastAPI application
│   ├── migrations/        Alembic
│   └── tests/             205 tests
├── frontend/              dashboard (HTML + Plotly, served by FastAPI)
│   └── tests/             49 jsdom tests + fixtures recorded from the API
├── docs/
├── Dockerfile
└── docker-compose.yml
```

---

## License

MIT — see [LICENSE](LICENSE). Use it, fork it, build on it. If you are a
researcher and any of it is useful, or if it is useless and you can say why,
that feedback is worth more to this project than a star.

## Contributing

Issues and pull requests are welcome. Two rules, both enforced by the test
suite rather than by review: every model parameter declares a unit, and no
computational prediction is presented as experimental evidence.
