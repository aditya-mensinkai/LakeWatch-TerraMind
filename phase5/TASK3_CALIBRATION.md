# PHASE 5 TASK 3 — calibration of the drift score

Written 2026-12-07. Baseline window only (2017-10-01 … 2024-02-29); the script
asserts this at runtime. Method frozen by Task 2: `L5-rolling-knn5-mean`.

Script: `scripts/p5_task3_calibration.py` (B = 5000, seed 20261207).
Outputs: `data/task3_quantiles.csv`, `data/task3_regime_null.csv`,
`data/task3_transfer.csv`, `data/task3_calibration.json`,
`figures/task3_calibration.png`.

---

## 1. The result that matters: there is an empty band in the baseline

Top of the baseline drift distribution, CORE 22 tokens, all 64 scored scenes:

| rank | date | drift | core water-like frac | core median NDVI |
|---|---|---|---|---|
| 1 | **2019-02-28** | **0.597** | 0.467 | +0.521 |
| 2 | **2019-02-18** | **0.491** | 0.300 | +0.796 |
| 3 | 2023-01-08 | 0.302 | 0.400 | +0.301 |
| 4 | 2022-12-29 | 0.293 | 0.000 | +0.460 |
| 5 | 2019-02-23 | 0.288 | 0.633 | −0.093 |
| 6 | 2022-12-24 | 0.280 | 0.000 | +0.397 |
| 7 | 2020-12-29 | 0.257 | 0.000 | +0.496 |

**VERIFIED — the drift distribution has an empty band between 0.302 and 0.491.**
Exactly two scenes lie above 0.302, and both are the Feb-2019 R1→R2 onset scenes
from Task 2b. Every other scene in the baseline, in every regime, is at or below
0.302.

**This refutes my own §5.1 in `TASK2_METHOD_CHOICE.md`**, where I wrote that no
single global threshold could work. It can, for large excursions: a cut anywhere
in (0.302, 0.491) is silent across R1-quiet, R2 and R3, and fires on both onset
scenes.

**Why it is not the NDVI level.** Two scenes with NDVI > 0.4 sit far below the
band (0.293, 0.241), because their banks are themselves vegetation-covered. The
spike is *mismatch between the scene and its bank*, not vegetation per se — which
is exactly what a distance-to-trailing-bank score should measure. **ASSUMED**, as
the mechanism; **VERIFIED**, as the observation.

## 2. Reference levels, with honest intervals

Bootstrap intervals are moving-block over the ordered scored series, and
season-year blocks. CORE, all 64 scored scenes:

| q | point | MB L=1 | MB L=5 | season-year blocks |
|---|---|---|---|---|
| 50 | 0.164 | [0.141, 0.189] | [0.131, 0.205] | [0.112, 0.218] |
| 75 | 0.218 | [0.191, 0.235] | [0.170, 0.242] | [0.173, 0.239] |
| 90 | 0.254 | [0.226, 0.296] | [0.219, 0.299] | [0.207, 0.293] |
| **95** | **0.292** | [0.241, 0.491] | [0.233, 0.491] | [0.229, 0.491] |
| 99 | 0.530 | [0.290, 0.597] | [0.257, 0.597] | [0.252, 0.597] |

**VERIFIED — the p95 interval spans 0.229–0.491, i.e. width 0.262, which is
essentially the entire usable range of the score.** The block length barely
matters (width 0.250 → 0.258 from L=1 to L=10) because the tail is two scenes,
not a long-range dependence problem. A threshold therefore has to be quoted as a
**band**, not a number.

## 3. Per-regime quiet nulls, and where they do not exist

A scene's "quiet null" is its drift when its *entire* trailing bank lies inside
one regime.

| token set | regime | n | median | p95 | p95 interval |
|---|---|---|---|---|---|
| CORE | R1 | 18 | 0.056 | 0.507 | [0.149, 0.597] |
| CORE | R2 | **0** | — | — | **no such scene** |
| CORE | R3 | 11 | 0.138 | 0.297 | [0.189, 0.302] |
| CORE | R4 | **0** | — | — | **no such scene** |
| CORE_EDGE | R1 | 18 | 0.118 | 0.697 | [0.252, 0.748] |
| CORE_EDGE | R3 | 11 | 0.154 | 0.286 | [0.172, 0.286] |

Two things to read carefully:

- **R1's p95 (0.507) is not a null level — it is the onset itself.** The two
  Feb-2019 scenes have pure-R1 banks, so they land in R1's "quiet" set. R1's
  genuine quiet range is **0.020–0.141** (16 of its 18 scenes). The p95 column is
  misleading here and is shown to make that visible rather than hide it.
- **R2 and R4 have no quiet null at all** — a 730-day bank for a one-season-year
  transition regime necessarily reaches back into the previous regime. So the
  behaviour of the score inside a *transition* is **UNKNOWN** from this design,
  which is precisely where purpose A wants it to work.

**CORE_EDGE is noisier than CORE** (max 0.748 vs 0.597; R1 p95 0.697 vs 0.507),
consistent with it being the marginal set. It is reported, never primary, per D3.

## 4. Cross-regime transfer

Threshold set on one regime's quiet p95, applied to all:

| threshold from | value | R1 (18) | R2 (8) | R3 (29) | R4 (9) |
|---|---|---|---|---|---|
| R1 quiet p95 | 0.507 | 1 (5.6 %) | 0 | 0 | 0 |
| R3 quiet p95 | 0.297 | **2 (11.1 %)** | 0 | 1 (3.4 %) | **0** |

- At 0.507 the screen fires **once in the whole baseline** (2019-02-28).
- At 0.297 it fires **three times**: both onset scenes, plus 2023-01-08.
- **R4 is not flagged at any threshold that leaves R3 quiet.** That is the
  quantitative form of the Task 2 weakness: the partial recovery is invisible to
  this score, and no choice of cut fixes it.

The R1 exceedances at 0.297 are **true detections, not false alarms** (they are
the two vegetation scenes). So this table is a detection summary, and the
"exceed_rate" column must not be read as an error rate.

## 5. What is not estimable — stated as a non-result

1. **A 5 % false-alarm threshold.** With ESS ≈ 8.1 effective scenes out of 64
   scored (Item 4), a 5 % tail would need ~20 effective independent scenes; we
   have 8.1 in total. The p95 interval width of 0.262 is the quantitative
   consequence. **NOT ESTIMABLE.**
2. **A quiet null for R2 and R4.** Structural, see §3.
3. **Whether the 0.302–0.491 gap survives another 2019-like winter.** It rests on
   2 positive scenes. **UNKNOWN** — and it is not testable on the baseline.

## 6. Confounder check that came free

Restricting to unambiguously clean scenes changes almost nothing:

| subset | n | median | p95 |
|---|---|---|---|
| `scl_obscured == 0` **and** `decision == keep` | 21 | 0.167 | 0.293 |
| everything else | 43 | 0.155 | 0.285 |

**VERIFIED — drift is not being driven by cloud/obscuration flags** in the
baseline. This is not a substitute for Task 4 (year, processing baseline,
satellite, sun elevation, view angle) — it only removes one candidate.

## 7. Sub-zone answer

From the registry, live: **all 22 CORE tokens and all 10 CORE_EDGE tokens are in
`MAIN_BASIN`; none are in `NE_INFLOW` or `S_OUTLET`.** So "per-sub-zone
thresholds" reduces to per-`water_class` thresholds in Phase 5. The two minor
zones stay on the 10 m index-pixel instrument proposed in
`REGISTRY_V3_PROPOSAL.md` §2.3. **VERIFIED.**

## 8. Register added by Task 3

| # | item | label |
|---|---|---|
| K1 | Empty drift band between 0.302 and 0.491 in the baseline | **VERIFIED** |
| K2 | A global threshold in that band detects both Feb-2019 onset scenes and nothing else | **VERIFIED** |
| K3 | p95 interval width 0.262 — thresholds must be quoted as bands | **VERIFIED** |
| K4 | R2 and R4 have no quiet null (bank cannot stay in-regime) | **VERIFIED** |
| K5 | R4 is unflagged at every threshold that leaves R3 quiet | **VERIFIED** |
| K6 | Drift is not driven by SCL cloud/obscuration flags | **VERIFIED** (baseline only) |
| K7 | All CORE/CORE_EDGE tokens lie in MAIN_BASIN | **VERIFIED** |
| K8 | The 0.302–0.491 gap generalises beyond 2019 | **UNKNOWN** — n=2, not testable on baseline |
| K9 | Mechanism of the spike is scene-vs-bank mismatch, not vegetation level | **ASSUMED** |
