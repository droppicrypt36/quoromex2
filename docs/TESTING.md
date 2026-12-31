# Testing

## Running the tests

```bash
cd backend && python -m pytest              # 205 tests
cd backend && python -m pytest --cov=quoromex --cov-report=term-missing
```

Or `make test` / `make test-cov` from the project root.

The suite needs no database server, no network and no credentials. Tests run
against an in-memory or temporary SQLite database created per fixture; the
development `quoromex.db` is never touched.

## Current state

| Measure | Value |
| --- | --- |
| Tests | 205, all passing |
| Statement coverage | 95% (2470 statements, 127 uncovered) |
| Runtime | a few seconds |
| External services required | none |

Coverage is reported by `pytest-cov`. It measures which lines ran, not whether
the science is right — that is what the analytic comparisons below are for.

## Layout

| File | Tests | Subject |
| --- | --- | --- |
| `tests/test_biosim_mathematics.py` | 44 | The equations themselves |
| `tests/test_api.py` | 43 | HTTP surface, persistence, auth, audit |
| `tests/test_molecular.py` | 40 | Records, descriptors, similarity, candidates |
| `tests/test_units_and_parameters.py` | 27 | Units, ranges, provenance of values |
| `tests/test_stability_sensitivity_scenarios.py` | 26 | Stability, sensitivity, scenarios, export |
| `tests/test_bridge.py` | 25 | The Discovery Bridge provenance gate |

`tests/conftest.py` holds the shared fixtures: a temporary database, a
`TestClient` bound to it, and a seeded compound for the molecular tests.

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

- **No frontend tests.** The dashboard has none. It was verified by hand
  against the running API. This is the largest gap in the suite.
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
  no user authentication flow to test yet.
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

`.github/workflows/ci.yml` runs ruff, applies and rolls back the migrations,
then runs the suite with coverage on Python 3.12.

> **Note:** the workflow triggers on pushes to `main`. The local repository's
> branch is `master`, so either rename the branch or adjust the trigger before
> relying on CI.
