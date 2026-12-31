# Scientific model

This document states exactly what BIO-SIM computes, what every symbol means,
what units it carries, and — the part that matters most — what the model cannot
be used to claim.

---

## 1. State variables

| Symbol | Meaning | Unit | Status |
| --- | --- | --- | --- |
| `N` | Bacterial population | `a.u.` (abstract units, shared with `K`) | Not calibrated to any organism or cell count |
| `S` | Signal molecule concentration | `a.u.` | Not calibrated to any molar concentration |
| `V` | Downstream biological response | `a.u.` | Abstract; the platform assigns it no biological meaning |
| `R` | Detection response fraction (algebraic, not a state) | dimensionless, in [0, 1] | Derived from `S` at each time point |

`a.u.` means *arbitrary units*: the variables are internally consistent with
each other and with their parameters, and they are not measurements. Assigning
`N` a meaning in cells/mL, or `V` a meaning as a virulence factor titre,
requires a calibration recorded through the Discovery Bridge.

Time is in **hours** throughout. Every rate is per hour.

---

## 2. The canonical model

```
dN/dt = r·N·(1 − N/K)                        population (logistic)
dS/dt = α·N − δ·S                            signal production and turnover
R(S)  = Sⁿ / (Ksⁿ + Sⁿ)                      detection (Hill function)
dV/dt = β·R(S) − γ·V                         downstream response
```

Registered as `quorum.canonical`, version `1.0.0`.

### Parameters

| Symbol | Name | Unit | Default | Range | What it is — and is not |
| --- | --- | --- | --- | --- | --- |
| `r` | Intrinsic growth rate | `1/h` | 0.8 | 0 – 10 | A model growth constant, not a measured doubling rate |
| `K` | Carrying capacity | `a.u.` | 1.0 | > 0 – 1e9 | Sets the population scale; `N` is expressed relative to it |
| `α` | Per-capita signal production | `a.u./(a.u.·h)` | 1.0 | 0 – 1e6 | Lumps biosynthesis and export into one coefficient |
| `δ` | Signal turnover | `1/h` | 0.3 | 0 – 1e3 | Lumps abiotic degradation, dilution **and** enzymatic quenching |
| `Ks` | Half-maximal signal level | `a.u.` | 0.5 | > 0 – 1e9 | The model's half-response point, **not** a dissociation constant |
| `n` | Hill coefficient | dimensionless | 2.0 | 0.1 – 20 | Switch steepness; not a measured cooperativity |
| `β` | Maximum response production | `a.u./h` | 1.0 | 0 – 1e6 | Response output at full induction |
| `γ` | Response turnover | `1/h` | 0.5 | 0 – 1e3 | First-order removal of the response |

Every default is recorded with evidence level **`assumed`** and the note
"declared default value; not an experimentally validated constant". A
simulation run on defaults reports
`quantitative_biological_claim_supported: false`.

### Analytic equilibrium

For `r, K, δ, γ > 0` the system has a single stable equilibrium:

```
N* = K
S* = α·K / δ
R* = S*ⁿ / (Ksⁿ + S*ⁿ)
V* = β·R* / γ
```

With the defaults: `N* = 1`, `S* = 3.333`, `R* = 0.978`, `V* = 1.956`. The test
suite checks the integrator against these values to a relative tolerance of
1e-6, which is what would catch a sign error or a mislabelled term.

Two useful elasticities follow directly and are also asserted in the tests:
`∂ln V*/∂ln β = 1` exactly, and `∂ln V*/∂ln γ = −1`.

---

## 3. Model variants

| Model id | Change from canonical | Purpose |
| --- | --- | --- |
| `quorum.quenched` | `dV/dt = β·R(S)·(1 − q) − γ·V` | Exploratory quenching efficacy `q` ∈ [0, 1], dimensionless |
| `quorum.autoinduced` | `dS/dt = N·(α_basal + α_induced·R) − δ·S` | Positive feedback; sharper switching |
| `quorum.signal_only` | `dN/dt = 0` | Isolates signal and response dynamics from growth |
| `quorum.linear_detection_control` | `R(S) = min(S/Ks, 1)` | Tests how far a conclusion depends on the sigmoidal shape |
| `quorum.exponential_growth` | `dN/dt = r·N` | Short-horizon unbounded growth; exercises the stability checker |

### On `q`

`q` is a dimensionless *in-silico* knob for asking "what would a quencher of
efficacy `q` do to this abstract model". At the equilibrium it acts linearly:
`V*(q) = (1 − q)·V*(0)`. That linearity is a property of the equation, not a
discovery about biology.

A docking score, a predicted affinity or a similarity hit **cannot** be
converted into `q`. The Discovery Bridge enforces this: the value enters as
`assumed`/`predicted` and the run is marked exploratory, unless an independent,
documented calibration is supplied.

---

## 4. Numerics

- **Integrator**: `scipy.integrate.solve_ivp`. Default `LSODA` (switches between
  non-stiff and stiff methods automatically); `RK45`, `Radau`, `BDF` and
  `DOP853` are selectable. The test suite checks that all five agree on the
  canonical equilibrium to 1e-4 relative.
- **Default tolerances**: `rtol = 1e-8`, `atol = 1e-10`. Tightening them to
  1e-12/1e-14 changes the canonical answer by less than 1e-5 relative.
- **Output grid**: `n_points` values on `[0, duration]`, endpoints included.
- **The Hill function is evaluated in log space.** A direct `Sⁿ/(Ksⁿ + Sⁿ)`
  overflows for large `n` and large `S`; the implementation computes
  `1/(1 + exp(n·(ln Ks − ln S)))` and saturates cleanly, which is tested at
  `S = 1e300` and `n = 20`.
- **`R` is recomputed from the integrated `S`**, not interpolated, so the
  reported `R` is exactly the function of the reported `S`.

### Stability reporting

Every result carries a stability report flagging non-finite values, magnitudes
above 1e12, negative excursions beyond 1e-8, solver failure, and early
termination. A run that fails any of these is returned with `ok: false` and
explicit warnings — never silently padded or truncated.

---

## 5. Reproducibility

Each run records a SHA-256 `run_hash` over the model id and version, the
component list, the initial conditions, every parameter value, the solver
settings and the engine version. Identical inputs produce an identical hash and
a bit-identical trajectory; changing any input changes the hash.

Each run also records `numpy`, `scipy`, Python and platform versions, because
these can change a numerical result. The exported CSV carries all of it in
comment lines, so a file that has been emailed around can still be traced back
to what produced it.

---

## 6. What this model cannot tell you

Stated plainly, because an abstract model in a polished interface invites
over-reading:

1. **It is not parameterised for any organism.** Not *P. aeruginosa*, not
   *V. fischeri*, not any strain. The defaults were chosen to produce
   well-behaved dynamics on a 48-hour horizon.
2. **It cannot predict whether a compound works.** No term in it represents a
   compound. `q` represents an assumed effect, which is the thing you would
   want to measure, not a thing the model can establish.
3. **`Ks` is not a binding constant** and `δ` is not a measured degradation
   rate. Both are lumped phenomenological coefficients.
4. **It has no spatial structure, no biofilm, no diffusion, no heterogeneity,
   no multi-species interaction and no stochasticity.** It is a four-equation
   mean-field ODE system.
5. **Agreement with published data would not validate it.** With eight free
   parameters, qualitative agreement with a sigmoidal time course is nearly
   unavoidable. Validation means an independent, documented calibration and a
   prediction tested against data that was not used to fit it.

What it *is* good for: reasoning about which mechanisms could produce an
observed qualitative behaviour, finding which parameters a conclusion is most
sensitive to, and generating falsifiable hypotheses worth the cost of an
experiment.

---

## 7. Adding a model

A model is a composition of components, each owning one piece of the
mathematics and declaring its own parameters with units. See
`docs/DEVELOPMENT_GUIDE.md` for the procedure. Two rules:

- A new parameter needs a unit in `quoromex.core.units.KNOWN_UNITS`, added as a
  reviewed decision rather than silently.
- A published model version is never redefined. The registry refuses to
  overwrite `model_id@version`; bump the version instead, so old runs still
  describe what actually ran.
