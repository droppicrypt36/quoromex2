# Architecture

## Dependency direction

```
            ┌──────────────────────────────┐
            │            core              │
            │  units · provenance ·        │   depends on nothing
            │  registry · audit            │
            └──────────────┬───────────────┘
                           │
          ┌────────────────┴────────────────┐
          │                                 │
   ┌──────▼──────┐                   ┌──────▼──────┐
   │   biosim    │                   │  molecular  │   never import each other
   │  (ODEs)     │                   │ (chemistry) │
   └──────┬──────┘                   └──────┬──────┘
          └────────────────┬────────────────┘
                           │
                    ┌──────▼──────┐
                    │   bridge    │   the only module that sees both
                    └──────┬──────┘
                           │
                 ┌─────────▼─────────┐
                 │   api/v1 · db     │
                 └─────────┬─────────┘
                           │
                    ┌──────▼──────┐
                    │  frontend   │
                    └─────────────┘
```

`biosim` and `molecular` do not import each other. That is not stylistic: it
is how the platform's central rule is made structural. A molecular value can
only reach a simulation parameter by passing through `bridge.parameter_gate`,
and there is no import path that bypasses it.

---

## Modules

### `core`

| File | Responsibility |
| --- | --- |
| `units.py` | The unit registry, validation and conversion. `validate_unit(None)` raises: a parameter declares its unit or declares itself dimensionless. |
| `provenance.py` | `EvidenceLevel` (assumed → predicted → literature-reported → calibrated → experimental), `ValidationStatus`, and the `Provenance` record. One vocabulary for the whole platform. |
| `registry.py` | Model registry keyed by `(model_id, version)`. Refuses to overwrite a published version. |
| `audit.py` | Audit events. Failures are logged, never raised: losing an audit row must not discard the work that produced it. |

### `biosim`

| File | Responsibility |
| --- | --- |
| `models/base.py` | `DerivativeComponent` (advances one state variable) and `AlgebraicComponent` (computes an instantaneous quantity). |
| `models/population.py`, `signal.py`, `detection.py`, `response.py` | The mathematics, one small testable piece each. |
| `parameters.py` | `ParameterSpec` (declaration), `Parameter` (value + provenance), `ParameterSet` (validated mapping). |
| `engine.py` | Composition, validation, integration, reproducibility hashing. |
| `stability.py` | Numerical health checks applied to every result. |
| `sensitivity.py` | One-at-a-time local finite-difference sensitivity. |
| `scenarios.py` | Baseline + scenario runs under identical numerics. |
| `export.py` | CSV, JSON and run manifests. |
| `catalog.py` | The shipped models, registered at import. |

### `molecular`

| File | Responsibility |
| --- | --- |
| `records.py` | `Compound`, `Protein`, `MolecularProperties`, references, provenance. Pydantic models with `extra="forbid"`. |
| `descriptors.py` | Backend abstraction + RDKit implementation + an explicit `UnavailableBackend` that raises instead of approximating. |
| `similarity.py` | Tanimoto similarity over Morgan fingerprints. |
| `interactions.py` | The docking/MD engine interface and result schema. `AutoDockVinaEngine` is declared unimplemented and raises. |
| `candidates.py` | Evidence records, data-quality assessment, and the published priority rubric. |

### `bridge`

| File | Responsibility |
| --- | --- |
| `hypotheses.py` | `BiologicalHypothesis`: a falsifiable statement with its evidence and the test that would settle it. |
| `parameter_gate.py` | `derive_parameter` and `CalibrationRecord`. The enforcement point. |
| `reporting.py` | Report assembly from recorded material, with evidential standing and limitations. |

---

## Key design decisions

### Components compose; the engine knows no biology

The engine orders components, merges and validates their parameters,
integrates, checks numerical health and records provenance. It contains no
quorum-sensing equation. Adding a growth law means adding a component, not
editing the engine, and the component is unit-testable against its own closed
form.

Dependencies between components are declared (`requires_algebraic = ("R",)`)
and checked at construction. A response model built without a detector fails
immediately rather than silently reading `R = 0`.

### Parameter overrides reset provenance

`ParameterSet.replace_value` records the new value as `assumed` unless an
explicit provenance is supplied. Inheriting a calibrated pedigree for a value
nobody calibrated would quietly defeat the whole evidence system, so the
default is the safe one.

### Missing capability is reported, never simulated

`backend_status()` and `/api/v1/health` state what is and is not available.
Descriptor endpoints return **503** with an install hint when no chemistry
toolkit is present. `AutoDockVinaEngine.available` is `False` even when a
binary path is configured, because a configured path does not prove a working
installation.

### Interpretation travels with the data

Every simulation response carries `evidence_level`,
`quantitative_biological_claim_supported` and an `interpretation_notice`.
Exported CSV carries the same in its header. A number that leaves the system
without its evidential standing is a number someone will over-read.

### Research priority, not predicted efficacy

The rubric is a fixed weighted sum over four interpretable factors — evidence
strength 0.40, data quality 0.25, evidence agreement 0.20, safety 0.15 — with
every term exposed in the response and a written rationale. Missing data is
penalised rather than imputed, and an experimentally refuted candidate is
forced to zero while its record is retained.

A learned ranker was deliberately not used. There is no labelled outcome data
to train one on, and an opaque score would be exactly the kind of artefact this
platform exists to avoid.

### UUID keys and dual-dialect types

`GUID` renders as native `uuid` on PostgreSQL and `CHAR(36)` elsewhere;
scientific metadata uses `JSONB` on PostgreSQL and `JSON` elsewhere. The same
migrations run on both, with Alembic batch mode for SQLite. SQLite is the
default so a fresh checkout runs with no infrastructure; PostgreSQL is the
deployment target.

---

## Request lifecycle: `POST /api/v1/biosim/simulations`

1. FastAPI validates the body against `SimulationRequest` (`extra="forbid"`).
2. `require_api_key` identifies the actor, or allows `anonymous` when no key is
   configured.
3. The registry resolves `model_id[@version]` to an engine instance.
4. Configured ceilings on duration and output points are enforced.
5. The engine validates initial conditions (present, finite, non-negative) and
   builds a validated `ParameterSet`, rejecting unknown names outright.
6. `solve_ivp` integrates the composed system.
7. `R` is recomputed from the integrated states.
8. The stability checker inspects the trajectory.
9. The run, its parameters with units and provenance, and per-variable
   summaries are persisted; an audit event is appended.
10. The response carries the series, the diagnostics, the environment
    fingerprint and the interpretation notice.

A failure at any validation step returns 422 with the specific reason. Domain
record validation that fails inside a handler is mapped to 422 as well, because
it is still the caller's input being wrong.
