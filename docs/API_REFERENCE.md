# API reference

Base path `/api/v1`. Interactive documentation at `/docs`; the machine-readable
schema is at `/openapi.json` and is generated from the code, so it is always
current.

**Authentication.** When `QUOROMEX_API_KEY` is set, every endpoint except
`/health` requires an `X-API-Key` header and answers 401 without it. When it is
unset the API is open, and `/health` says so.

**Errors.** 401 authentication, 404 unknown identifier, 409 provenance
violation, 422 invalid input (including scientific record validation), 503
required backend unavailable.

---

## System

### `GET /health`

Liveness plus an honest capability report: database reachability and dialect,
whether authentication is enabled, the number of registered models, the
descriptor backend status with an install hint when absent, interaction engines
with an `implemented` flag, and the numerical environment fingerprint. Never
requires authentication.

### `GET /audit?limit=100`

Recent audit events, most recent first.

---

## BIO-SIM

### `GET /biosim/models`

Registered models: `model_id`, `version`, `title`, `summary`, `tags`,
`versions`.

### `GET /biosim/models/{model_id}?version=`

Full schema: state variables, algebraic quantities, components with their
descriptions, every parameter with unit, range, default and dimensionless flag,
and the metrics available for sensitivity analysis.

### `POST /biosim/simulations` → 201

```jsonc
{
  "model_id": "quorum.canonical",
  "model_version": null,              // omit for latest
  "initial_conditions": {"N": 0.01, "S": 0.0, "V": 0.0},
  "parameters": {"delta": 0.3},       // omitted parameters use declared defaults
  "settings": {
    "duration": 48.0,                 // hours
    "n_points": 481,
    "method": "LSODA",                // LSODA | RK45 | Radau | BDF | DOP853
    "rtol": 1e-8,
    "atol": 1e-10,
    "max_step": null
  },
  "include_series": true,
  "persist": true
}
```

Response: `run_hash`, `solver_success`, `solver_message`, `settings`,
`initial_conditions`, `parameters` (each with value, unit and full provenance),
`stability`, `summary` (final/max/min/time-of-max per variable), `environment`,
`evidence_level`, `quantitative_biological_claim_supported`,
`interpretation_notice`, `persisted_run_id`, and — when `include_series` —
`time`, `states` and `algebraic`.

Unknown parameter names are a 422, not a silent default. Negative or missing
initial conditions are a 422.

### `POST /biosim/sensitivity`

Same inputs plus `metric` (e.g. `final_V`, `peak_V`, `time_to_half_max_V`),
`relative_step` (0 < step < 1) and optional `parameters_to_vary`.

Returns per-parameter finite differences and elasticities, ranked by absolute
elasticity, the parameters skipped because perturbing them would leave their
declared range, and a notice that this is local and not a global analysis.

### `POST /biosim/scenarios/compare`

Baseline plus `scenarios[]`, each with a `name` and parameter or initial-
condition overrides. All runs use identical solver settings, so differences
cannot be tolerance artefacts. Returns a metric table, fractional change
against baseline, per-run stability and evidence, and optionally the series.

### `POST /biosim/simulations/export.csv`

Same body as `/simulations`. Returns `text/csv` as an attachment, with the
model id, run hash, evidence level, solver settings, every parameter with unit
and evidence level, the initial conditions, the software versions and the
interpretation notice in comment lines above the data.

### `GET /biosim/results?limit=50&model_id=`

Recorded runs, most recent first.

### `GET /biosim/results/{run_id}`

One run with its parameters (value, unit, evidence level, source), per-variable
summaries, stability report and environment.

---

## MOLECULAR

### `POST /molecules` → 201

```jsonc
{
  "name": "4-hydroxy-2,5-dimethyl-3(2H)-furanone",
  "smiles": "CC1OC(=O)C(O)=C1C",
  "chemical_class": "furanone",
  "origin": "natural_product",
  "source_organism": null,
  "references": [{"doi": "10.1000/example", "year": 2024}],
  "provenance": {"evidence_level": "literature_reported", "source": "required"},
  "compute_descriptors": true
}
```

With a chemistry backend available, the SMILES is parsed and canonicalised, the
InChIKey and molecular weight are filled in if absent, and descriptors are
stored labelled `predicted`. Without one, the compound is still created and the
response carries a `descriptor_note` saying why no descriptors exist. An
unparseable SMILES is a 422. A malformed DOI or InChIKey is a 422. An empty
`provenance.source` is a 422.

### `GET /molecules?search=&limit=100` · `GET /molecules/{id}`

List or fetch one, with provenance, stored descriptors (values **and** units)
and attached evidence.

### `POST /proteins` → 201 · `GET /proteins`

Name, organism and a provenance source are required. A sequence is validated
against the amino-acid alphabet and normalised to uppercase without whitespace;
anything else is a 422.

### `GET /molecular/analytics/backend`

What the molecular layer can do right now: descriptor backend name, version,
capabilities or install hint, and every interaction engine with its
`implemented` flag and configuration requirements.

### `POST /molecular/analytics/descriptors`

`{"smiles": "CCO"}` → canonical SMILES, InChIKey, descriptors with units, and a
Lipinski profile that states in the payload that it is a descriptive filter and
not a prediction of activity. Returns 503 with an install hint when no backend
is available.

### `POST /molecular/analytics/similarity`

`{"query_smiles": "...", "threshold": 0.0, "limit": 25}` → stored compounds
ranked by Tanimoto similarity over Morgan fingerprints (radius 2, 2048 bits),
the structures the toolkit could not parse, and a note that structural
similarity is a reason to investigate, not evidence of shared activity.

### `POST /molecular/candidates` → 201 · `GET /molecular/candidates`

Register a candidate with its evidence records; data-quality flags are derived
from what is actually on record. The response contains the priority score, each
contributing factor, the published weights, a written rationale and an
uncertainty note. Evidence with `supports: false` is retained and lowers the
score.

### `POST /molecular/candidates/prioritize`

Score and rank a set without storing it. Deterministic ordering.

---

## DISCOVERY BRIDGE

### `POST /discovery/parameters/derive`

The provenance gate.

```jsonc
{
  "model_id": "quorum.canonical",
  "parameter_name": "Ks",
  "value": 0.9,
  "source_evidence": "predicted",
  "source_description": "AutoDock Vina score for LasR",
  "method": "docking",
  "calibration": null
}
```

- `source_evidence` of `assumed`, `predicted` or `literature_reported` →
  **200**, `exploratory: true`, and a verdict explaining that simulations using
  it describe the model and not the organism.
- `calibrated` or `experimental` **without** a `calibration` → **409**.
- With a `calibration` whose parameter name, unit or value does not match, or
  which is marked `independent_of_prediction: false` → **409**.
- With a complete, independent calibration → **200**, `exploratory: false`, and
  the calibration id recorded on the parameter.

A `CalibrationRecord` requires `dataset_identifier`, `measurement_description`
and `procedure`; a missing one is a 422.

### `GET /discovery/claim-check?evidence_level=predicted`

Whether a given weakest evidence level permits a quantitative biological claim,
with the reason.

### `POST /discovery/hypotheses` → 201 · `GET /discovery/hypotheses`

Records a falsifiable statement with its evidence links and the measurement
that would settle it. A hypothesis submitted without
`proposed_experimental_test` is accepted but returns a `warning` that it is not
yet usable research.

### `POST /discovery/reports` → 201

```jsonc
{
  "title": "Exploratory quorum dynamics report",
  "hypothesis_id": null,
  "simulation_run_ids": ["..."],
  "author": null,
  "notes": null
}
```

Assembles a report from recorded material only: evidential standing, the
hypothesis, each run's manifest, parameters with units and evidence, summaries
and stability, contradicting evidence surfaced in its own section, numerical
warnings, and a limitations list. There is no conclusion field.
