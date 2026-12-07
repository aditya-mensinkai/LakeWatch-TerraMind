# PHASE 7 — PRE-REGISTERED ANALYSIS PLAN v1.0.0

**Written and hashed 2026-12-08, before any human label exists.** Hash recorded in
`data/analysis_plan.sha256`. Any edit to this file after the first label returns
invalidates it: the point of pre-registration is that the endpoint, the
comparators and the decision rule were fixed while the answer was still unknown.

**Scope: a plan, not a result.** No comparator has been built (`p7_pseudolabels`
does not exist, no model has been trained). Phase 7 remains blocked on human
labels. Amended in the same turn: `ReferenceCeiling` (§7) and `PowerSimulation`
(§6) are *measurements* that do not need labels, and they are done.

---

## 1. Corrections to the earlier power framing

The Phase 7 block report said "only large effects (d ≳ 0.65) are detectable".
**That was too pessimistic and it was framed in the wrong units.** Three fixes,
all adopted:

| # | earlier | now |
|---|---|---|
| 1 | computed on VALIDATION's 19 blocks | the decisive design is **TEST (29 blocks)** d ≈ 0.53, and the **pooled comparison over all 48 VALIDATION+TEST blocks** d ≈ 0.41 |
| 2 | block-level SD units, which nobody can act on | **converted to the endpoint's own units** (§6): minimum detectable effect ≈ **0.026–0.062 MAE** depending on design and noise |
| 3 | implied blocks could be subdivided | **blocks are never redefined smaller.** Splitting a date block raises the count and buys fake independence — it inflates every interval and every power figure. The block count is what reference imagery supports, full stop (§7) |

**Why the block-SD framing overstated the problem:** it assumed block means are
the unit of analysis. They are not (§5). With ~5–8 tokens per block, averaging
within blocks discards most of the data *and* makes each block's number very
noisy. Analysing tokens with a block-*clustered* bootstrap keeps every token and
recovers most of the power.

## 2. Primary endpoint, secondary, exploratory

| tier | endpoint | why |
|---|---|---|
| **PRIMARY** | **per-token absolute error in the open-water fraction**, `\|predicted − human\|` | open water is the quantity the alerting system consumes (Phase 5's absolute layer, Phase 8's alerts). It is the class the human labels can actually support, and it is the one the index rules are least able to fake |
| secondary | per-token absolute error in `floating_mat` fraction | retained, but see §3 |
| secondary | hard-label macro-F1 over non-mixed tokens, with the mixed share reported alongside | convenience view of the same data |
| exploratory | `algal_bloom` fraction, `emergent_shore_veg` fraction, per-sub-zone aggregation, calibration, abstain coverage | reported, not used for the decision |
| **not an endpoint** | overall accuracy | meaningless under this class imbalance (59.7 % of confident lake tokens are one class) |

**Comparator for the primary endpoint is the STRONGEST simple method, not the
weakest.** The probe has to beat `raw-spectral`, which sees the same 12 bands and
can learn interactions — not merely the hand-set index thresholds.

## 3. Bloom: proposed to be dropped as a modelling target

**VERIFIED (Phase 6):** a ±10 % move in the dominance threshold flips **53.9 %** of
`algal_bloom` pseudo-labels; the next worst class is `mixed` at 53.8 %, then
`bare_built_other` at 22.1 %, and `floating_mat` at **5.9 %**. Bloom labels also
*halve* under the confidence filter (6.7 % → 3.7 %).

At 10 m, **bloom is not a reliable class.** The proposal:

1. **Drop `algal_bloom` as a predicted target.** Do not train a head for it and
   do not report a per-class metric for it as though it meant something.
2. **Merge its human-labelled mass into `floating_mat`** for a secondary endpoint
   `floating_veg = floating_mat + algal_bloom`, which is the physically
   defensible unit: at these scales a dense bloom and a sparse mat are the same
   optical thing.
3. **Retain the raw `algal_bloom` column in the schema and in the human sheet.**
   Do not delete the annotation; just do not build a model on it. If the human
   labels show bloom *is* separable by eye, this decision is revisited — but
   that requires the agreement number, which does not exist yet.
4. **Exploratory only:** a two-class test of whether the index rules mislabel
   turbid water as bloom. That is a comparator diagnostic, not a target.

**ASSUMED:** this is the right merge. It is a judgement call made before labels
exist, which is exactly when it should be made.

## 4. Comparators — frozen, built only when labels exist

All evaluated on identical splits with an identical pipeline. **None is built
yet.** Thresholds for (a) are the Phase 6 values fitted on pseudo-labels only
(`mndwi_water 0.0`, `ndvi_low 0.2`, `ndvi_mat 0.4`, `mndwi_veg 0.0`,
`fai_bloom 0.0`) — **human labels are never used to set an index threshold.**

| id | comparator | features | notes |
|---|---|---|---|
| **a** | `index-rules` | thresholded MNDWI / NDVI / FAI | thresholds from Phase 6, frozen; its instability (Phase 6 §4.3) reported beside every number |
| **b** | **`raw-spectral`** | per-token mean and std of all 12 bands + the three indices | the strongest non-embedding baseline; **this is the primary comparator** |
| **c** | `probe-linear` | 768-d token embedding, ridge / multinomial-logistic head | layer fixed by the Phase 4/5 decision (layer 5 primary, 11 reported) |
| **c'** | `probe-mlp` | same, small MLP | **only if** VALIDATION shows a clear gain over (c); otherwise not run |
| **d** | `combined` | embeddings + index features | answers "does the embedding add to spectra", a different question from "is it better alone" |
| **e** | `probe-clean-context` | (c) trained only on tokens under the Phase 4 §2.3 context rule | tests whether the Phase 4 context-dependence finding bites |

## 5. Training protocol

**Loss.** The target is a 5-vector on the simplex. Use an **ILR (isometric
log-ratio) transform → linear/ridge head → inverse transform**, with components
clipped to a floor of 0.005 before transforming so zeros are handled. Reason: it
respects the sum-to-1 constraint instead of fighting it, it stays linear (the
sample is small), and it gives a closed-form inverse. Compare against plain
per-component ridge with renormalisation on VALIDATION and take the better one.
Hard labels: multinomial logistic with the same penalty sweep.

**Mixed tokens.** Retained in full for the fraction endpoints — they are valid
fraction observations and dropping them would bias the primary endpoint.
Excluded from hard-label metrics, and their share is printed with every
hard-label number.

**Training data, two separate runs reported side by side:**
* **Run P** — confident pseudo-labels only (Phase 6 `pseudolabels_confident`),
  from the Phase 5 baseline-fitting window. No human data.
* **Run H** — the human-labelled VALIDATION portion only. Small, so it is a
  low-capacity head by construction.
* Never mixed. Never merged into one number.

**Imbalance.** Compare (i) class weights, (ii) resampling, (iii) threshold
shifting — chosen on VALIDATION only, and reported per class. Never overall
accuracy.

**Hyperparameters** on VALIDATION by grouped CV, groups = date block × sub-zone.
**Seeds:** 5 for anything stochastic; report mean and spread, never a single run.

## 6. Power — simulation, at a stated minimum effect of practical interest

`scripts/p7_power_simulation.py` → `data/power_simulation.json`,
`figures/p7_power.png`. 1000 simulations × 400 bootstrap reps per cell, seed
20261208. Model: `d_i = delta + u_block(i) + e_i`, `u ~ N(0, τ²)`,
`e ~ N(0, σ²)`, τ² set from a swept ICC. Token-level, **block-clustered
bootstrap** (resample blocks, keep every token in them), 95 % percentile CI.

**MEPI = 0.05**: a 0.05 reduction in mean absolute error on the open-water
fraction — 5 percentage points — is the smallest gain that would justify carrying
a heavier pipeline than the index rules. **ASSUMED**, and stated as such.

**Noise.** The ICC of the *raw* fraction within block measures **0.244** on the
sample frame. That is a **proxy**, and an optimistic-for-the-null one: the ICC of
a *paired difference* is plausibly **lower**, because both predictors see the
same token and their errors partly cancel. So ICC is swept 0.00–0.50 rather than
fixed.

**Minimum detectable effect at 80 % power (absolute MAE difference):**

| design | blocks | ICC 0.00 | ICC 0.10 | ICC 0.28 | ICC 0.50 |
|---|---|---|---|---|---|
| VALIDATION | 19 | 0.029 | 0.041 | 0.062 | 0.093 |
| TEST | 29 | 0.023 | 0.034 | 0.054 | 0.080 |
| **pooled V+T** | **48** | **0.017** | **0.026** | **0.043** | **0.064** |

*(σ = 0.12 within-block SD; the full grid over σ ∈ {0.08, 0.12, 0.16, 0.20} is in
`data/power_mde.csv`.)*

**Power at the MEPI (σ = 0.12):** VALIDATION 0.913 / TEST 0.977 / pooled 1.000 at
ICC 0.10; VALIDATION 0.604 / TEST 0.768 / **pooled 0.916** at the pessimistic
ICC 0.28.

**VERIFIED — the design can detect the MEPI.** Under plausible noise the pooled
comparison has ≈1.0 power and TEST ≈0.98. Even at the raw-fraction ICC, pooled
clears 0.90. **VALIDATION alone is the weak design** (0.60 at ICC 0.28), which is
why the headline comparison is the pooled one.

**But power is driven by BLOCK COUNT, not token count:**

| blocks | tokens (at 5/block) | power at MEPI | 80 %-power MDE |
|---|---|---|---|
| 3 | 15 | 0.494 | 0.091 |
| 5 | 25 | 0.497 | 0.077 |
| 8 | 40 | 0.617 | 0.062 |
| **12** | 60 | **0.773** | 0.052 |
| 19 | 95 | 0.902 | 0.043 |
| 29 | 145 | 0.991 | 0.034 |
| 48 | 240 | 0.998 | 0.027 |

**VERIFIED — below ~12 independent blocks the test at the MEPI is closer to a
coin flip than a test**, and adding tokens inside existing blocks barely helps.

## 7. The reference-imagery ceiling — measured, and it is severe

`scripts/p7_reference_ceiling.py` → `data/reference_imagery.json`,
`data/labelable_dates_by_regime.csv`.

A date block is usable only if high-resolution reference imagery exists within
the 60-day gap limit. Queried from the openly machine-readable Esri World Imagery
metadata service (every layer, over the lake bbox):

**VERIFIED — the catalogue holds exactly ONE dated image over Bellandur:
2026-01-08, WorldView-2, 0.5 m, listed accuracy 8.47 m.** It is a *mosaic of the
most recent best imagery*, not an archive.

| regime | distinct S2 dates available | **with reference imagery within 60 days** |
|---|---|---|
| **2017-2019** | 70 | **0** |
| **2020-2024** | 119 | **0** |
| 2025-2026 | 59 | 15 |

**VERIFIED — the machine-queryable catalogue supports ZERO label-able dates in
either historical regime.** And the 15 it does support all fall inside Phase 5's
held-out window, i.e. TEST material — which cannot train anything.

**UNKNOWN — the historical depth of Google Earth Pro**, which is the intended
workflow (`LABELLING_GUIDE.md` §7) and whose imagery dates are not
machine-enumerable. **Consequence for the plan: the number of usable blocks is
currently unknown and is the single biggest risk to Phase 7.** The annotator
proforma in §10 measures it during labelling. **If it comes back below 12 blocks,
Phase 7 pre-declares "insufficient evidence" and says so before running anything.**

## 8. Evaluation

* **Token-level, block-clustered bootstrap.** Every token contributes; resampling
  is by date block. 2000 reps. Reported: point estimate and 95 % percentile CI.
* **Grouped cross-validation over all 48 VALIDATION + TEST blocks** for the
  *paired difference between comparators*, groups = date block.
  **Stated plainly: a CV over all blocks is not a held-out result.** It is the
  best available estimate of the *difference*, which is the estimand, and it is
  more powerful than VALIDATION alone. It is reported as CV, never as test.
* **TEST is a one-shot confirmation** of the frozen winner's *absolute* number,
  touched once, after everything is frozen. Both numbers are printed side by side
  and any gap explained.
* Per class: precision, recall, F1; for fractions MAE per component and
  calibration. Per-sub-zone and per-lake open-water fraction with CIs.
* Stratified reporting by season, sub-zone, satellite, glint risk, turbidity
  risk, thin cirrus, shoreline and mixed — **including the strata where the probe
  loses.** A comparison that reports only wins is not a comparison.
* **Paired comparison** of probe vs index-rules vs raw-spectral vs combined with
  effect sizes and CIs. **No improvement is claimed that the interval does not
  support**, and if the interval is too wide to separate "no effect" from the
  MEPI, that is reported as underpowered rather than as a null result.
* **Paired-token selection is by `kit_id`**, the same observation scored twice.

## 9. Calibration, abstention, propagation, sensitivity

* **Calibration**: isotonic or Platt fitted on VALIDATION only; reliability curves
  and ECE before and after.
* **Abstention**: define an uncertain band on predicted-entropy or on the
  fraction being near a decision boundary; report coverage vs accuracy, including
  the abstain rate on the strata the system is meant to help with.
* **Propagation to lake/sub-zone**: per-token predictions combined to zone
  fractions with an interval, **using the Phase 6 `inclusion_weight`** so human
  labels are reweighted to prevalence. The enrichment arms must be down-weighted
  or rare classes are massively over-represented (Phase 6 §4.1).
* **Sensitivity**: (i) flip a stated share (2 %, 5 %, 10 %) of pseudo-labels and
  re-run Run P; (ii) reduce the number of training *blocks*; (iii) re-run with
  layer 11 instead of layer 5 and with float16-precision features.

## 10. What must be measured during labelling — the proforma

Because §7 shows the ceiling cannot be counted offline, the annotator records for
each token they look up: **the imagery source and its acquisition date**, and,
where Google Earth Pro exposes a historical slider, **the number of distinct
dates it offers within ±60 days of the S2 date**. This turns the unknown in §7
into a measured number at the cost of one extra column, and it is the number that
decides whether Phase 7 can answer its question at all.

## 11. Decision rule — fixed now, applied once

Let **Δ = MAE(raw-spectral) − MAE(probe)** on the primary endpoint, pooled-CV,
paired, block-clustered 95 % CI. Positive Δ favours the embedding.

| outcome | rule |
|---|---|
| **TerraMind adds value** | CI lower bound **> 0.02** *and* the TEST one-shot confirms with CI lower bound > 0. **Use the probe for water-state metrics.** |
| **Complementary** | CI excludes 0 but lower bound ≤ 0.02, **or** `combined` beats both `raw-spectral` and `probe` with CI lower bound > 0. **Use the combined model, or run both and compare.** |
| **No clear benefit** | CI contains 0, **or** the probe is significantly worse. **Use index/raw-spectral for water-state; keep TerraMind for drift only** (Phase 5 already uses it there). |
| **Insufficient evidence** | **fewer than 12 usable blocks** (§7), **or** the CI on Δ simultaneously contains 0 and the MEPI — i.e. it cannot separate "no effect" from "an effect worth having". **State what would settle it and how many additional labelled blocks are needed.** |

**Any of the four is a valid finding.** A well-evidenced "no clear benefit" is a
successful Phase 7, and it is the outcome the comparators are built to be able to
return.

## 12. Fixed in advance, not to be revisited

1. The primary endpoint and the primary comparator (§2).
2. Bloom dropped as a target, merged for a secondary endpoint (§3).
3. Blocks are **never** subdivided; the count is what reference imagery supports.
4. TEST is touched once, at the end, after freezing.
5. Human labels never set an index threshold.
6. Anything under 12 blocks is underpowered *by construction* and is declared as
   such before, not after.
7. Run P and Run H are never merged into one number.

## 13. Status and what unblocks what

| item | state |
|---|---|
| This plan | **FROZEN**, hashed |
| Reference-imagery ceiling | **MEASURED** — 1 date; 0 label-able dates in 2017-2024 from the queryable catalogue |
| Power simulation | **DONE** — MEPI detectable; ≥12 blocks needed |
| Comparators (§4) | **NOT BUILT**, deliberately |
| Everything else | **BLOCKED** on human labels |

**Changed deliberately in this turn, on the project owner's decision:** the
60-token Varthur transfer set is **deprioritised** (too small for anything beyond
a descriptive look, and it cannot support Task 5's transfer test at any
defensible precision). Annotator hours go to Bellandur's date blocks instead.
Varthur transfer is therefore **UNKNOWN**, and Phase 7 will not claim otherwise.
