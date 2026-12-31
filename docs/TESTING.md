# Testing

## Running the tests

```bash
cd backend  && python -m pytest       # 205 backend tests
cd frontend && npm test               #  49 dashboard tests
```

Or from the project root: `make test`, `make test-frontend`, `make test-all`,
`make test-cov`. The dashboard tests need `make install-frontend` once.

Neither suite needs a database server, a network or credentials. Backend tests
run against a temporary SQLite database created per fixture; the development
`quoromex.db` is never touched.

## Current state

| Measure | Value |
| --- | --- |
| Backend tests | 205, all passing |
| Dashboard tests | 49, all passing |
| Backend statement coverage | 95% (2470 statements, 127 uncovered) |
| Runtime | a few seconds each |
| External services required | none |

Coverage is reported by `pytest-cov`. It measures which lines ran, not whether
the science is right — that is what the analytic comparisons below are for.

## Layout

### Backend — `backend/tests/`

| File | Tests | Subject |
| --- | --- | --- |
| `test_biosim_mathematics.py` | 44 | The equations themselves |
| `test_api.py` | 43 | HTTP surface, persistence, auth, audit |
| `test_molecular.py` | 40 | Records, descriptors, similarity, candidates |
| `test_units_and_parameters.py` | 27 | Units, ranges, provenance of values |
| `test_stability_sensitivity_scenarios.py` | 26 | Stability, sensitivity, scenarios, export |
| `test_bridge.py` | 25 | The Discovery Bridge provenance gate |

`conftest.py` holds the shared fixtures: a temporary database, a `TestClient`
bound to it, and a seeded compound for the molecular tests.

### Dashboard — `frontend/tests/`

| File | Tests | Subject |
| --- | --- | --- |
| `helpers.test.mjs` | 16 | Number formatting, DOM building, escaping |
| `views.test.mjs` | 12 | All seven views, routing, failures, API key |
| `integrity.test.mjs` | 11 | Integrity signals reaching the screen |
| `biosim-lab.test.mjs` | 10 | BIO-SIM LAB controls and simulation run |

`harness.mjs` loads the real `index.html` and the real `static/app.js` into
jsdom — neither is modified or reimplemented for tests — stubs Plotly, which is
a CDN script jsdom will not fetch, and serves recorded fixtures in place of the
network.

## How the dashboard tests avoid lying

The dashboard is a dependency-free HTML + Plotly application, so there is no
build step and no component framework to mount. The tests therefore run it as a
browser would, and the only test-time dependency is `jsdom`. Node's built-in
test runner does the rest, so the dashboard ships with no runtime dependencies
at all.

The part that matters is where the test data comes from. Hand-written JSON would
let the dashboard tests pass forever while the real API returned something else.
So `capture_fixtures.py` boots the real FastAPI application against a throwaway
database, seeds a compound, a protein and a simulation run, calls exactly the
endpoints `app.js` calls, and records the responses verbatim into
`tests/fixtures/`. Regenerate with `make fixtures`.

Captures are reproducible: per-run UUIDs and timestamps are replaced with stable
stand-ins, cross-references preserved, so running the capture twice produces
byte-identical files. Nothing else is normalised — the run hash stays real,
which makes the capture double as a reproducibility check on the numerics. CI
re-records the fixtures and fails on any diff, so an API shape change cannot
land while stale fixtures keep the dashboard tests green.

## What the dashboard tests verify

- **Every view renders** from recorded API data with no error notice, the nav
  marks exactly one button current, the location hash selects the opening view,
  an unknown hash falls back to the overview, and switching views replaces the
  previous one instead of appending to it.
- **BIO-SIM LAB works end to end**: the model select is populated from the
  registry rather than hardcoded, every solver and initial-condition input is
  built, clicking *Run simulation* posts exactly once to
  `/biosim/simulations` with the form's values rather than the defaults, and the
  returned series is plotted with one trace per state variable.
- **Failures are shown, not swallowed**: a 503 from `/health` and a 422 from a
  simulation each render an error notice carrying the status and the detail, and
  no spinner outlives a failed request.
- **The integrity rules survive the trip to the screen.** This is the set the
  backend cannot test. An uncalibrated run must read *Exploratory run* and
  *model behaviour only*; the same payload with
  `quantitative_biological_claim_supported` flipped must read *Calibrated
  parameters* and *quantitative claims permitted*; an unstable run must surface
  its numerical warnings; the run hash must be displayed; each evidence level
  must get a distinct CSS class **and** an actual badge style, so the interface
  cannot blur a prediction into a measurement; and the discovery view must keep
  saying that priority is not efficacy.
- **`fmt` never turns a missing value into zero**, keeps `0` distinguishable
  from missing, and switches to exponential notation rather than rounding a
  small concentration to `0`.
- **`el` escapes text** instead of interpreting it as markup.

### A bug these tests found

They were written to close a gap, and they closed it immediately. In
`VIEWS.biosim`, the `field()` helper that builds the solver and
initial-condition inputs was declared with `const` *after* the code calling it,
inside the same function scope. Opening BIO-SIM LAB therefore threw
`ReferenceError: Cannot access 'field' before initialization` from the temporal
dead zone, and the platform's main working view did not render at all. No
backend test could have caught it. The declaration now sits above its first use,
and the first test in `biosim-lab.test.mjs` fails if it moves back.

## What the mathematics tests actually verify

This is the part worth reading. A simulation engine that runs without crashing
is not the same as a simulation engine that integrates correctly, so wherever
the model has a closed-form solution, the numerical result is compared against
it rather than against a previously recorded output:

- **Logistic growth** is checked against the analytic solution
  `N(t) = K / (1 + ((K - N₀)/N₀)·e^(−rt))`, with the carrying capacity verified
  as a fixed point and `N₀ = 0` verified to stay at zero.
- **Signal dynamics** is checked against its analytic steady state `S* = αN/δ`,
  and with `α = 0` against exponential decay.
- **Hill detection** is checked against the formula directly: half-maximal
  response at `S = Ks`, bounded in `[0,1]`, monotonic, and numerically safe at
  large exponents where a naive implementation overflows.
- **The full system** is integrated to its predicted analytic equilibrium, and
  increasing quenching is verified to reduce the response monotonically.
- **Integration itself** is cross-checked between solver methods, and tolerance
  refinement is verified to converge rather than merely to change.
- **The β elasticity at steady state is verified to equal 1**, which the
  algebra requires and which a sign error in the sensitivity code would break.

Known signs of each sensitivity coefficient are asserted, so a parameter that
starts pushing the response the wrong way fails the suite.

## What the integrity rules tests verify

The scientific-integrity rules in the README are claims about behaviour, so
each one has tests that try to violate it:

- A predicted value **cannot** be admitted as `calibrated` or `experimental`;
  a calibration for a different parameter, in mismatched units, with a value
  that disagrees, or derived circularly from the simulation it would feed, is
  rejected in each case separately.
- Overriding a parameter is verified **not** to inherit calibrated provenance.
- A missing unit is verified to be an error, not a default.
- An unknown parameter name is verified to be an error, not a silent default.
- A docking score is verified **not** to be labelled a binding affinity, and
  `vina` is verified to raise rather than return a plausible-looking number.
- Contradicting and refuted evidence is verified to lower a candidate's
  priority **and to be retained**, not dropped.
- Reports are verified to have no conclusion field and to name their
  uncalibrated parameters in their limitations.
- Missing descriptor data is verified to stay missing rather than be imputed,
  and a failed batch entry is verified to be reported rather than silently
  skipped.

Reproducibility is tested by asserting that identical inputs produce an
identical output hash, that any input change alters it, and that the export
manifest contains enough to reproduce the run.

## What is not tested

Stated plainly, because the gaps matter as much as the coverage:

- **No real browser.** The dashboard tests run in jsdom, which is a DOM
  implementation, not a renderer. They prove the markup, data flow, requests and
  wiring are right; they cannot prove the dashboard *looks* right. Layout
  breakage, CSS regressions, contrast and anything Plotly actually draws are
  invisible to them — `Plotly.newPlot` is stubbed, so the tests assert the data
  handed to it, never the chart. A real-browser pass would need Playwright.
- **No PostgreSQL test run.** Tests use SQLite. The Alembic migration is
  verified to apply and roll back, and CI repeats that, but on SQLite —
  PostgreSQL-specific behaviour (JSONB operators, concurrent writes) is
  exercised only when you point `QUOROMEX_DATABASE_URL` at a real server.
- **No AutoDock Vina or OpenMM tests beyond unavailability.** The tests assert
  that calling them raises and that the configuration contract is published.
  There is nothing else to test until they are integrated.
- **No load, concurrency or long-horizon stiffness testing.** Stability
  reporting is tested on constructed cases, not on a sweep of hard systems.
- **No authentication flow tests beyond the shared API key**, because there is
  no user authentication flow to test yet. The dashboard tests do check that the
  `X-API-Key` header is sent when a key is stored and omitted when it is not.
- **No test of the CSV export download.** The dashboard's *Export CSV* button
  calls `fetch` directly and builds an object URL, which jsdom does not
  implement; the backend tests cover the endpoint and its traceability header.
- **The 127 uncovered statements** are mostly error branches in
  `molecular.py` (79%), `descriptors.py` (84%) and `sensitivity.py` (87%) —
  guard clauses for conditions the tests do not construct.

## Conventions

- Tests are grouped in classes by subject, named for the behaviour they pin
  down (`test_override_does_not_inherit_calibrated_provenance`), not for the
  function they call.
- A test that asserts a refusal asserts the **reason** too, so a rule failing
  for a new and wrong reason does not pass silently.
- No test asserts a numerical value copied from a previous run unless that
  value is analytically derivable or is a hash whose stability is the point.

## CI

`.github/workflows/ci.yml` runs two jobs on pushes to `main`, which is this
repository's branch, and on every pull request:

- **`test`** — ruff, then `alembic upgrade head` / `downgrade base` /
  `upgrade head`, then the backend suite with coverage, on Python 3.12.
- **`frontend`** — `npm ci`, then re-records the API fixtures and fails on any
  diff, then the dashboard suite on Node 22.

A failing fixture diff is not a flake: it means the API changed shape and the
recorded fixtures no longer match it. Run `make fixtures` and commit the result.
