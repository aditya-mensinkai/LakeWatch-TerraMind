# PHASE 5 TASK 2 — drift scoring method: choice, weakness, and a rejected repair

Written 2026-12-07. Baseline window only (2017-10-01 … 2024-02-29). No held-out
date was read by any script here; each asserts this at runtime.

Scripts: `scripts/p5_task2_methods.py` (choice), `scripts/p5_task2b_drift_anatomy.py`
(why), `scripts/p5_task2c_bank_spread.py` + `scripts/p5_task2d_normalized_criteria.py`
(attempted repair, rejected).

---

## 1. The choice, made under the frozen contract

16 candidates = layer {5, 11} × bank statistic {centroid, kNN5} × token
aggregation {mean, max} × validation {rolling, LOO}. The contract (D4) froze the
bank as the rolling trailing window, so the 8 LOO candidates are **ineligible** —
LOO banks contain future scenes. Selection therefore ran over the 8 rolling
candidates using only C1 (bank-split agreement, higher better) and C2 (temporal
noise, lower better).

**VERIFIED — chosen: `L5-rolling-knn5-mean`, C1 = 0.936, C2 = 0.533.**

| eligible candidate | C1 | C2 | post-hoc R3→R4 |
|---|---|---|---|
| **L5-rolling-knn5-mean** ← chosen | **0.936** | 0.533 | **−0.034** |
| L5-rolling-centroid-max | 0.908 | 0.588 | +0.118 |
| L11-rolling-centroid-mean | 0.898 | 0.448 | −0.019 |
| L5-rolling-centroid-mean | 0.875 | 0.399 | −0.082 |
| L5-rolling-knn5-max | 0.865 | 0.384 | +0.135 |
| L11-rolling-knn5-mean | 0.791 | 0.774 | −0.025 |
| L11-rolling-centroid-max | 0.628 | 0.287 | +0.134 |
| L11-rolling-knn5-max | 0.611 | 0.449 | −0.123 |

Coverage: 73 baseline scenes, **64 scored** with a full bank ≥ 8, 9 unscored for
lack of trailing history (all of season-year 2017-18), 68 pairs usable for C1.
The highest C1 of any ineligible LOO candidate was 0.982
(`L5-loo-centroid-mean`) — the method the first, contract-violating run had
picked. It is recorded as a diagnostic and not used.

## 2. The weakness, stated plainly

**VERIFIED — the chosen score does not rise during the 2023-24 partial recovery.**
Post-hoc R3→R4 contrast −0.034 (means) / −0.041 (medians), while
`L5-rolling-centroid-max` (+0.118) and `L5-rolling-knn5-max` (+0.135) do move.
C1 and C2 measure *reliability*, not *sensitivity*; the contract never tested
sensitivity, and says the post-hoc contrast may not change the choice. So the
choice stands and the failure is carried forward, not buried.

## 3. Why (`p5_task2b_drift_anatomy.py`)

**Q1 — the drift LEVEL is regime-scaled, not a pure change indicator.**
For scenes whose *entire* bank lies inside one regime:

| regime | n | drift range | median |
|---|---|---|---|
| R1 open water | 18 | 0.020 – 0.597 | 0.056 |
| R3 mat-covered | 11 | 0.103 – 0.302 | 0.138 |
| R2, R4 | 0 | no scene has a wholly within-regime bank | — |

R1's floor is ~0.041 on the pre-onset scenes; R3's own floor is 0.138 and reaches
0.302. **R4's drift (0.166 median) sits inside R3's internal spread.** So the
score is saying "2023-24 looks like 2022-23" — which, for a distance to a
trailing bank, is a defensible answer, and is exactly why the contrast is ≈ 0.

**Q2 — the same method fires hard on the owner's designated backtest event.**
The R1 → R2 collapse, scene by scene:

| date | drift | core water-like frac | core median NDVI |
|---|---|---|---|
| 2018-11-05 … 2019-01-19 (11 scenes) | 0.020 – 0.060 | 0.67 – 1.00 | −0.22 … +0.17 |
| 2019-01-24 | 0.141 | 0.667 | +0.152 |
| 2019-02-08 | 0.197 | 0.433 | +0.294 |
| 2019-02-13 | 0.112 | 0.767 | −0.249 |
| **2019-02-18** | **0.491** | 0.300 | **+0.796** |
| 2019-02-23 | 0.288 | 0.633 | −0.093 |
| **2019-02-28** | **0.597** | 0.467 | **+0.521** |
| 2019-11-05 | 0.072 | 0.467 | +0.210 |

- Open-water scenes (NDVI < 0.2, n = 15): drift median **0.041**.
- Vegetation scenes (NDVI > 0.4, n = 2): drift **0.491 and 0.597 — 13× the open-water level**.
- These are the **two largest drift values in the entire 64-scene baseline record**.

**VERIFIED — the frozen method detects the R1→R2 onset, in Feb 2019, one
season-year before the water-fraction break at 2018-19 | 2019-20 (P = 1.00).**

**UNKNOWN — what the 2019-02-13 dip means.** The surface reads water-like
(NDVI −0.249) between two strongly vegetation-like scenes 5 and 10 days away.
That is either rapid mat movement or a retrieval problem. It is not resolvable
from the embeddings and is not assumed either way.

**Therefore the weakness is narrower than "the method is insensitive":** it is
sensitive to a *departure* from the bank's state and not to a *partial return*
toward it. For purpose A that is a real gap, but not a blanket failure.

## 4. The repair I tried, and why it is rejected

The regime-scaling above suggests rescaling the score by a label-free, deployable
reference — the bank's own internal dispersion:

```
spread(i) = median pairwise cosine distance between the bank's own members
z(i)      = drift_raw(i) / spread(i)
```

`spread` is computable from the bank alone: no labels, no future data.

**Result (`p5_task2c_bank_spread.py`) — it does what it was designed to do:**

| regime | drift_raw median | spread median | z median |
|---|---|---|---|
| R1 | 0.056 | 0.104 | 0.448 |
| R2 | 0.152 | 0.156 | 0.983 |
| R3 | 0.207 | 0.305 | 0.679 |
| R4 | 0.166 | 0.194 | 0.873 |

- regime-median ratio (max/min): **3.71× → 2.19×**
- R3→R4 contrast: **−0.041 → +0.194** (sign flips)
- the two transitional season-years R2 (0.98) and R4 (0.87) become the highest-scoring

**Why it is rejected anyway (`p5_task2d_normalized_criteria.py`).** Adopting a
score *because* it moves at a regime boundary we already know about is peeking.
So z was put through the same label-free criteria, over all 8 eligible
configurations:

| | median over 8 configs | frozen config |
|---|---|---|
| C1 bank-split (raw) | **0.870** | **0.936** |
| C1 bank-split (z) | 0.764 | 0.719 |
| C2 temporal noise (raw) | 0.448 | 0.533 |
| C2 temporal noise (z) | 0.470 | 0.882 |
| median \|R3→R4\| (raw) | 0.100 | — |
| median \|R3→R4\| (z) | 0.281 | — |

**z degrades bank-split agreement in all 8 configurations** (median 0.870 →
0.764; the frozen configuration 0.936 → 0.719) and does not improve C2. It buys
regime contrast with reliability, and only the already-known regime boundary
justifies the trade. **VERDICT: rejected as selection on the answer.** Recorded
so the report can say "considered and rejected on label-free grounds".

## 5. What this forces in Task 3

**Corrected after Task 3 ran** — my first reading of §3 was too pessimistic and
the calibration (`TASK3_CALIBRATION.md`) refuted part of it. Recorded here rather
than quietly edited.

1. **A single global threshold IS viable for large excursions**, contrary to my
   first claim. R1's *quiet* level is 0.020–0.141 and R3's *quiet* ceiling is
   0.302, while the Feb-2019 onset reaches 0.491 and 0.597. There is an empty
   band in the drift distribution between **0.302 and 0.491** occupied by exactly
   two scenes. A global cut in that band is quiet in every regime and fires on
   both onset scenes.
2. **But the threshold cannot be given a regime-independent false-alarm rate.**
   0.297 is 5× R1's quiet level but sits at R3's quiet p95, so the same number
   means "loud" in R1 and "borderline" in R3. Reference levels must be reported
   per regime; the number itself need not be.
3. **Regime-conditional thresholds are still circular as a *deployment* rule.**
   The regimes in the contract are themselves threshold-derived (C6: PARTLY), so
   "which regime am I in?" cannot be answered from the same statistic the
   threshold gates.
4. **Consequence for D5.** The labour splits along the purpose split the owner
   confirmed: the drift score carries **A** — onsets and relapses, i.e. large
   departures from the trailing bank, which it demonstrably detects (13× at
   Feb 2019). The **absolute indicator layer (purpose B, Task 5)** carries state
   tracking, and it is the instrument that does see 2023-24 (core water-like
   fraction 0.07 → 0.37). A partial recovery is out of scope for the drift score
   and must be declared as such, not silently missed.
5. **The upper tail is not estimable to useful precision.** The bootstrap CI on
   p95 spans 0.229–0.491 — the entire usable range of the score — because the
   tail is two scenes. So a threshold gets quoted as a *band*, not a number.

## 6. Register added by Task 2

| # | item | label |
|---|---|---|
| T1 | `L5-rolling-knn5-mean` is the label-free choice (C1 0.936, C2 0.533) | **VERIFIED** |
| T2 | The chosen score does not rise in 2023-24 (R3→R4 = −0.034) | **VERIFIED** |
| T3 | Drift level is regime-scaled: R1 floor ≈ 0.041, R3 floor ≈ 0.138 (median) | **VERIFIED** |
| T4 | The method fires 13× above the open-water level on the Feb 2019 onset | **VERIFIED** |
| T5 | The top 2 drift values in the baseline are the two Feb-2019 vegetation scenes | **VERIFIED** |
| T6 | Bank-spread rescaling (z) improves R3→R4 but degrades C1 in 8/8 configs | **VERIFIED** — rejected as peeking |
| T7 | 2019-02-13's water-like reading between two vegetation scenes | **UNKNOWN** |
| T8 | Regime-conditional thresholds are deployable | **ASSUMED FALSE** — regimes are threshold-derived |
| T9 | §5.1's "no single global threshold is viable" | **REFUTED by Task 3** — see `TASK3_CALIBRATION.md` |
