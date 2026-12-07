# PHASE 5 TASK 4 — artifact and confounder tests

Written 2026-12-07. Baseline only; the script asserts it. Script:
`scripts/p5_task4_confounders.py`. Outputs: `data/task4_covariates.csv`,
`task4_r2.csv`, `task4_tests.csv`, `task4_onset_pbmatched.csv`,
`task4_summary.json`, `figures/task4_confounders.png`.

Phase 4 §9 required Phase 5 to adopt a correction explicitly, because its
batch-effect audit found `year` (+0.0673 excess R²) and `processing_baseline`
(+0.0660) explaining **more** variance than surface type (+0.0407), and satellite
recoverable at 0.671 vs 0.480 chance. Its rule: *"if they dominate, the alert
logic is measuring the sensor, not the lake."* That is the question here.

---

## 0. Two of the five named factors cannot be tested

Measured on the 73 baseline scenes before any test was designed:

| factor | status in the baseline |
|---|---|
| `relative_orbit` | **constant, 19, for all 73 scenes** → view angle **UNTESTABLE** |
| `glint_flag` | **False for all 73 scenes** → glint **UNTESTABLE in the baseline** |
| `satellite` | 2A 33 / 2B 40, **alternates freely** — not collinear with time or surface |
| `processing_baseline` | 9 levels, nearly monotone in time → confounded with year |
| `sun_elevation` | 47.9 – 58.1° |

**VERIFIED — view angle and glint cannot be tested from what the store holds.**
Not "no effect found": no variation to test. This is a gap in Phase 3/4 metadata,
not a result, and it should be closed by storing view zenith/azimuth in Phase 6.

## 1. Satellite — the one clean experiment

S2A and S2B alternate every 5 days, so satellite is **not** collinear with time,
year or surface state. It is the only factor that can be tested without
confounding.

**Paired test.** Pairs ≤ 5 days apart that differ in satellite, against pairs
10 days apart that do not:

| pair type | n | mean \|Δdrift\| |
|---|---|---|
| 5-day, different satellite (A/B) | 35 | **0.0507** |
| 10-day, same satellite (control) | 32 | **0.0471** |

The control has **twice the elapsed time** and still moves *less*. If satellite
were inflating the score, A/B pairs would move more. They do not.

**Level test, within each season-year:**

| season-year | median A | median B | A − B |
|---|---|---|---|
| 2018 | 0.056 (n=10) | 0.048 (n=8) | +0.008 |
| 2019 | 0.140 (n=3) | 0.153 (n=5) | −0.013 |
| 2020 | 0.230 (n=5) | 0.229 (n=6) | +0.001 |
| 2021 | 0.189 (n=3) | 0.168 (n=5) | +0.022 |
| 2022 | 0.138 (n=3) | 0.138 (n=7) | −0.000 |
| 2023 | 0.170 (n=5) | 0.152 (n=4) | +0.018 |

mean difference **+0.0057, 95% CI [−0.0032, +0.0143]**; pooled Mann-Whitney
**p = 0.590**.

**VERIFIED — no detectable satellite effect on the drift score.** This directly
answers the Phase 4 §5.4 concern that satellite was recoverable from the *raw*
embeddings at 0.671: the recoverability does not propagate into the drift score.

## 2. Matched banks do not shrink the drift

| bank | scenes usable | drift median | Spearman vs frozen |
|---|---|---|---|
| full rolling (frozen) | 64 | 0.168 | — |
| satellite-matched only | 46 | **0.207** | +0.919 |
| processing-baseline-matched only | 10 | **0.179** | +0.988 |

**VERIFIED — matching the acquisition era does not remove drift; it slightly
raises it** (smaller banks are noisier) while preserving the whole series shape
(ρ = 0.919 and 0.988). If the acquisition era were driving the score, matching it
would collapse the drift. It does not.

PB-matched banks exist for only 10 scenes because a PB group must contain at
least `min_bank = 8` scenes; the 9 PB levels have 2–14 scenes each.

## 3. §9.2's correction, implemented two ways — one destroys the signal

§9.2 proposed *"regress out the per-year and per-processing-baseline token mean
before any drift score"*. Implemented two ways, because the wording admits both:

| form | what is subtracted | mean cos(token, removed direction) | drift median | regime order |
|---|---|---|---|---|
| **literal** | the group mean itself | **0.896 – 0.911** | **0.785** | **inverted** (R1 0.723 < R4 0.796) |
| **faithful** | the group mean minus the grand mean | 0.371 – 0.394 | 0.101 / 0.095 | **preserved** |

**VERIFIED — the literal form destroys the signal and must not be used.** A
normalised token sits at cos **0.90** with its own processing-baseline mean, so
subtracting that direction removes nine tenths of every vector and leaves a
residual that no longer separates regimes — it *inverts* them.

**The faithful form (subtract only the era offset) preserves the structure:**

| regime | PB-centred median | year-centred median | uncorrected median |
|---|---|---|---|
| R1 | 0.076 | 0.064 | 0.056 |
| R2 | 0.114 | 0.093 | 0.152 |
| R3 | 0.122 | 0.101 | 0.207 |
| R4 | 0.094 | 0.099 | 0.166 |
| R1 **max** | **0.589** | **0.591** | 0.597 |

**VERIFIED — after removing the era offset, the R1→R2 onset spike survives at
~0.59 against an R1 median of 0.06–0.08**, a 7–9× excursion, and R2/R3 still sit
above R1. **The regime scaling reported in Task 2b is therefore not an
acquisition artifact** — it persists after the era component is removed.

## 4. Sun elevation — no consistent association

| scope | Spearman ρ |
|---|---|
| all scored scenes | **+0.023** (95% CI [−0.594, +0.525]) |
| within 2018 | +0.862 |
| within 2019 | −0.405 |
| within 2020 | −0.127 |
| within 2021 | −0.524 |
| within 2022 | −0.770 |
| within 2023 | +0.400 |

**VERIFIED — no consistent sun-elevation response.** The within-year values flip
sign between winters, so they are tracking each winter's internal date ordering,
not a radiometric response. The confidence interval is very wide — this is *no
evidence of an association*, not *evidence of no association*. The bottom panel
of `figures/task4_confounders.png` shows why: sun elevation sawtooths annually
while the drift series does not follow it.

## 5. Variance decomposition — and why it cannot convict or exonerate

OLS R² of drift on the covariate blocks, with season-year block-bootstrap
intervals:

| model | R² | 95% CI |
|---|---|---|
| **surface (water-like frac, NDVI)** | **0.273** | [0.008, 0.470] |
| acquisition (PB, satellite, sun) | 0.091 | [0.052, 0.453] |
| surface + acquisition | 0.301 | [0.191, 0.614] |
| time only (day number) | 0.029 | [0.000, 0.343] |
| PB only | 0.034 | [0.001, 0.190] |

**VERIFIED — the surface-state block explains about three times the variance of
the acquisition block** (0.273 vs 0.091), the opposite of the Phase 4 result on
raw embeddings. Adding acquisition covariates to surface adds only 0.028.

**But this cannot be read as exoneration**, and the collinearity is the reason:
Spearman(PB, day number) = **+0.982**, Spearman(water-like frac, day number) =
**−0.703**. Processing baseline, calendar time and lake state are all nearly the
same variable here. The intervals overlap. This test can only fail to convict.

## 6. The two decisive matched-state tests

### 6.1 The Feb-2019 spike is not a processing-baseline artifact

Bank restricted to **the same processing baseline (2.11)** *and* **pre-onset
open-water scenes** — same era, same surface state, different time only:

| date | drift, full bank | drift, PB-matched pre-onset bank |
|---|---|---|
| 2019-02-03 | 0.056 | 0.073 |
| 2019-02-08 | 0.197 | 0.202 |
| 2019-02-13 | 0.112 | 0.229 |
| **2019-02-18** | **0.491** | **0.499** |
| 2019-02-23 | 0.288 | 0.413 |
| **2019-02-28** | **0.597** | **0.630** |

**VERIFIED — the spike survives, and is slightly larger, under a bank matched on
both processing era and surface state.** 6 of 7 onset scenes had a bank of ≥ 6
members (2019-01-24's bank fell to 4 and is unscored; `min_bank` was relaxed from
8 to 6 for this diagnostic and that deviation is recorded). **The largest
excursion in the baseline is neither a processing artifact nor a bank-composition
artifact.**

### 6.2 The 2023-24 change *is* present in the embeddings — against a matched bank

R4 scenes scored against a bank of **PB-5.09 R3 scenes only** (R3 scenes carry
the same processing baseline, so era is matched):

| R4 scene | drift, full bank | drift, vs PB-matched R3 bank |
|---|---|---|
| 2023-11-19 | 0.142 | 0.147 |
| 2023-12-24 | 0.134 | 0.156 |
| 2024-01-18 | 0.170 | 0.220 |
| 2024-01-23 | 0.166 | 0.212 |
| 2024-02-07 | 0.167 | 0.244 |
| 2024-02-12 | 0.162 | 0.265 |
| 2024-02-17 | 0.190 | 0.288 |
| 2024-02-22 | 0.142 | 0.210 |
| 2024-02-27 | 0.198 | 0.244 |

R3 scenes of the same processing baseline, scored against that **same** bank
(self excluded): **median 0.040**.

**VERIFIED — with the reference state matched, an R4 scene sits 5.5× further from
the R3 state (median 0.220) than R3 scenes sit from each other (0.040).**
This does **not** contradict the Task 2 weakness; it explains it. The frozen
rolling bank mixes states, and R3's own bank is the most heterogeneous of any
regime (it spans the collapse), so the rolling-bank drift compresses the R4
contrast to nothing (0.166 vs 0.138).

**VERIFIED — therefore the R4 miss is a property of the bank design, not of the
embeddings, and it confirms independently that the 2023-24 change is real.**
Task 1 rated that recovery *"PLAUSIBLE, not established"* from thresholds on
index values; the embedding drift now separates it, at matched era, by 5.5×.

**Consistency note.** This is a diagnostic and the frozen method is unchanged —
the same discipline that made me reject the Task 2c rescaling applies here. R4 is
detected by a *different* bank design, and adopting that design because it fixes
R4 would be selection on the answer. It is recorded as a finding and as the
leading candidate for the Phase 6+ alert bank, not applied to Phase 5's frozen
artifacts.

## 7. Verdict against Phase 4 §9

> §9 asked: *if acquisition factors dominate, the alert logic is measuring the
> sensor, not the lake.*

**They do not dominate the drift score.** Satellite has no detectable effect on a
clean, unconfounded test (§1). Matching processing baseline does not reduce the
drift (§2). The surface block explains three times the acquisition block's
variance (§5). The era offset, removed faithfully, leaves the regime structure
and the onset spike intact (§3), and the onset spike survives a bank matched on
era *and* surface (§6.1).

**What remains UNKNOWN, and would need Phase 4 §9.4's extra chips:** whether some
acquisition component is entangled with real change inside the collinear
year/PB/surface bundle (§5), and the view-angle and glint effects that cannot be
tested at all (§0).

## 8. Register added by Task 4

| # | item | label |
|---|---|---|
| F1 | No detectable satellite effect on drift (MWU p=0.590) | **VERIFIED** |
| F2 | Satellite- and PB-matched banks do not reduce drift (ρ 0.919 / 0.988) | **VERIFIED** |
| F3 | §9.2 implemented literally removes 90% of each vector and inverts the regimes | **VERIFIED** — must not be used |
| F4 | §9.2 implemented faithfully (era offset only) preserves regimes and the onset spike | **VERIFIED** |
| F5 | Drift is surface-driven (R² 0.273) more than acquisition-driven (0.091) | **VERIFIED**, with collinearity caveat |
| F6 | The Feb-2019 spike survives a bank matched on era **and** surface de | **VERIFIED** |
| F7 | With the reference state matched, R4 separates from R3 by 5.5× | **VERIFIED** — the R4 miss is the bank design |
| F8 | No consistent sun-elevation association (ρ +0.023, CI [−0.59, +0.53]) | **VERIFIED** as "no evidence" |
| F9 | View-angle effect | **UNTESTABLE** — `relative_orbit` constant |
| F10 | Glint effect in the baseline | **UNTESTABLE** — `glint_flag` never True |
| F11 | Residual acquisition component entangled with year/PB/surface | **UNKNOWN** — collinear, needs more chips |
