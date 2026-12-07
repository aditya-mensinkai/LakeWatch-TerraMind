# PHASE 5 REPORT — per-lake baseline and calibration for change detection

**Status: COMPLETE.** Built 2026-12-07. Pilot lake **Bellandur**. Recipe v2.2.0,
model `terramind_v1_base`, embeddings from the Phase 4 store (layers 5 and 11).

Every claim is labelled **VERIFIED** (evidence shown), **ASSUMED**, or
**UNKNOWN**. No check is reported as passed without its output.

---

## 1. Summary

| | |
|---|---|
| Baseline window | 2017-10-01 … 2024-02-29 |
| Baseline scenes | **73** (76 candidates − 3 dropped on dated events; 8 "unsure" retained) |
| Held-out window | 2024-10-01 … 2026-11-30, **34** scenes, scored **once** |
| Scoring tokens | **22** (`water_class == CORE`, one chip, `BEL_001_001`) |
| Drift method | `L5-rolling-knn5-mean`, bank `{j : t−730d ≤ date_j < t−15d}`, `min_bank 8` |
| Drift reference levels | p95 **0.292** [0.229, 0.491]; empty band **(0.302, 0.491)**; change threshold **0.40** |
| Absolute layer | 10 m pixels inside the JRC core (0.779 km²); cuts **0.425 / 0.101** |
| Registry | **v3.0.0** written as a new module; Phase 2 untouched |
| Effective sample size | **1 chip, 1.6 tokens, 8.1 scenes** |

**Verdict:** the calibration is honest but its power is small and now
*quantified*. The frozen drift score **did** detect a real change in the held-out
window, and the independent absolute layer corroborates it. The 2023-24 recovery
**did not persist**.

> **In the held-out window the lake returned to a vegetation-covered state and
> stayed there: 0 of 34 held-out scenes reach the OPEN_WATER class.**

---

## 2. Constraints honoured

| constraint | status |
|---|---|
| Label every claim VERIFIED / ASSUMED / UNKNOWN | done throughout |
| Never say a check passed without showing output | every number below is printed by a script |
| Do not alter legacy files; new code in new modules | Phase 2/3/4 untouched; all Phase 5 code is new |
| Do not discard rejected scenes | 8 "unsure" scenes **retained**, decision recorded per scene |
| Never mix processing baselines without the harmonization rule | recipe v2.2.0 on all chips |
| No peeking: fix the split and the method before scoring held-out | `SCORING_CONTRACT.md` frozen 2026-12-07 **before any score existed**; `FREEZE.json` hashes verified at held-out time |
| Do not tune thresholds on the held-out period or on dated events | the change threshold is the midpoint of an empty band found in the **baseline**; nothing was adjusted after the held-out run |
| Do not use the legacy `/10000` pipeline | `tm_preprocess.py` only; the legacy path is never imported |

---

## 3. Task 1 — baseline selection and contamination audit

76 candidate scenes; decision rule frozen before application:

```
drop   : within 30 days of a dated Phase 0 event
drop   : scl_obscured > 0.10
unsure : haze/cloud/glint artefact over or beside the lake, or core_bright_frac > 0.02
keep   : otherwise, recording the surface state seen
```

**3 dropped, 8 unsure, 65 keep → 73 final baseline scenes.** An "unsure" scene is
never removed: it is retained with its state recorded. The bright screen fired on
exactly one scene (2023-10-20, 0.0348), which was already an event-drop (fish
kill 2023-10-17).

A **units defect was found and fixed here**: `core_bright_frac` was comparing raw
DN against a reflectance threshold and returned exactly 1.00000 for 47 scenes,
flagging them all. After the fix, one scene tripped it. Reported because a check
that "passes" for the wrong reason is worse than one that fails.

**The decisive Task 1 finding — the token class was half land.** Of the 80 owned
`INTERIOR` tokens, **32 — every token of `BEL_001_000` — have
`core_overlap == 0.0` exactly, and are water-like in 0 of 76 scenes.** The `class`
column is assigned from the OSM reference polygon only
(`phase2/lakewatch_registry.py:376`), while `core_overlap` — computed at line 390
— is never used. The reference polygon is **4.07×** the JRC permanent-water core
(3.154 vs 0.775 km², IoU 0.676). Making the scoring set the water core changes
*validity*, not power.

### 3.1 Change-point analysis (Item 2 of the gate)

Season-year (Oct–Feb) grouping, exhaustive-search binary segmentation with a BIC
penalty, block bootstrap over scenes within season-year (B=2000, seed 20261207):

| regime | season-years | water-like frac | break posterior |
|---|---|---|---|
| **R1 open water** | 2017-18, 2018-19 | 0.85 | R1→R2 **P = 1.00** |
| **R2 transition** | 2019-20 | 0.34 | R2→R3 **P = 1.00** |
| **R3 covered** | 2020-21 … 2022-23 | 0.01 – 0.13 | R3→R4 **P = 0.99** |
| **R4 partial return** | 2023-24 | 0.37 | |

**VERIFIED — four regimes, not the two I had assumed in Task 1.** The R4 onset
sits **inside** the baseline window, not in the held-out period.

**VERIFIED — the recovery is threshold-dependent.** The *unthresholded* NDVI break
at 2023-24 has P = 0.34 and overlapping intervals, so R4 onset is **PLAUSIBLE, not
established** on indices alone. **ASSUMED** — the R2 and R3 boundary *locations*
are threshold-derived.

### 3.2 Effective sample size (Item 4 of the gate)

| quantity | nominal | **effective** |
|---|---|---|
| independent chips | 6 | **1** |
| independent tokens | 22 | **1.6** |
| independent scenes | 76 | **8.1** |

Mean token–token correlation **0.592** (Kish design effect 13.4); ICC within
season-year **0.852** (design effect 9.4). **One token moves the lake-wide share
by 4.5 pp.** The naive binomial interval is **~11× too narrow** (width 0.047 vs
0.530 under season-year blocks). Every interval in this report uses a block
scheme, and the counts of 25/76 and 0/76 from Task 1 are **not** treated as
evidence of that weight.

### 3.3 Held-out window honesty

`phase4/data/design_decisions.json` records `date_max 2026-06-01`, and 9 of 30
`spot_check_neighbours.csv` rows are dated ≥ 2024-10-01. **VERIFIED — the held-out
window is a genuine test of the drift scorer and its thresholds, which were never
computed on it, but it is not a clean-room test of the layer choice.** Constraint
adopted: layer 5 vs 11 was decided on baseline data only.

---

## 4. Task 2 — drift scoring method

16 candidates over layer {5, 11} × bank statistic {centroid, kNN5} × aggregation
{mean, max} × validation {rolling, leave-one-out}. The contract froze the bank as
the rolling trailing window, so the 8 LOO candidates are **ineligible** (their
banks contain future scenes — the first run selected one and was corrected).

**VERIFIED — chosen `L5-rolling-knn5-mean`**, C1 (bank-split agreement) **0.936**,
C2 (temporal noise) **0.533**, 64 of 73 scenes scored.

**The weakness, carried forward rather than buried:** the post-hoc R3→R4 contrast
is **−0.034**. The score does not rise during the 2023-24 recovery, while
`centroid-max` (+0.118) and `knn5-max` (+0.135) do. C1 and C2 measure
*reliability*, not *sensitivity*; the contract states the post-hoc contrast may
not change the choice, so the choice stands.

### 4.1 Why — the diagnosis

Drift level is **regime-scaled**. For scenes whose entire bank lies in one regime:
R1 quiet = 0.020–0.141, R3 quiet ceiling = 0.302. The score is a distance to the
bank's state, so a *partial return toward that state* scores low by construction.

**VERIFIED — the same method fires 13× above the open-water level on the Feb-2019
onset** (0.491 and 0.597 against an open-water median of 0.041) — the two largest
values in the entire baseline record, and the owner's designated backtest event.

### 4.2 A repair I tried and rejected

Dividing drift by the bank's own self-spread (label-free and deployable) flips the
R3→R4 contrast to **+0.194**. Judged on the same label-free criteria it **degrades
C1 in all 8 configurations** (median 0.870 → 0.764; frozen config 0.936 → 0.719).
Adopting it because it moves at a boundary I already know is peeking.
**REJECTED, and recorded as rejected.**

---

## 5. Task 3 — calibration

**VERIFIED — the baseline drift distribution has an empty band between 0.302 and
0.491.** Exactly two scenes lie above 0.302, and both are the Feb-2019 onset
scenes. This **refuted my own earlier claim** that no global threshold could work;
the correction is left in `TASK2_METHOD_CHOICE.md` §5 rather than quietly edited.

| q | point | moving-block L=5 | season-year blocks |
|---|---|---|---|
| 50 | 0.164 | [0.131, 0.205] | [0.112, 0.218] |
| 90 | 0.254 | [0.219, 0.299] | [0.207, 0.293] |
| **95** | **0.292** | [0.233, 0.491] | [0.229, 0.491] |

**VERIFIED — the p95 interval spans 0.229–0.491**, essentially the whole usable
range of the score, because the tail is two scenes. Thresholds are therefore
quoted as a **band**.

**Stated as non-results, not quietly omitted:**

1. **A 5 % false-alarm threshold is NOT ESTIMABLE.** ESS ≈ 8.1 effective scenes
   out of 64 scored; a 5 % tail would need ~20.
2. **R2 and R4 have no quiet null.** A 730-day bank for a one-season-year
   transition necessarily reaches into the previous regime, so the score's
   behaviour *inside* a transition is **UNKNOWN** — exactly where purpose A needs
   it.
3. **R4 is unflagged at every threshold that leaves R3 quiet** (0 of 9 scenes).

Incidental: restricting to unambiguously clean scenes changes nothing (median
0.167 vs 0.155), so drift is not flag-driven; and **all 22 CORE and 10 CORE_EDGE
tokens lie in `MAIN_BASIN`**, so per-sub-zone thresholds reduce to
per-`water_class` in this phase.

---

## 6. Task 4 — artifact and confounder tests

Phase 4 §9 required Phase 5 to adopt a correction, on the finding that `year` and
`processing_baseline` explained more embedding variance than surface type.

**Two of the five named factors cannot be tested at all — VERIFIED, not
"no effect found":** `relative_orbit` is **constant (19)** across all 73 baseline
scenes, so view angle has no variation to test; `glint_flag` is **False for all
73**. This is a metadata gap in Phase 3/4, and it is the one thing here that
should be closed before any operational claim.

| test | result |
|---|---|
| Satellite, paired 5-day A/B vs 10-day control | 0.0507 vs 0.0471 — control has **double the elapsed time** and moves *less* |
| Satellite, within-season-year medians | mean +0.0057, CI [−0.0032, +0.0143]; **Mann-Whitney p = 0.590** |
| Satellite-matched bank | median 0.207 vs 0.168 full; **ρ = +0.919** |
| PB-matched bank | median 0.179 vs 0.127; **ρ = +0.988** |
| Sun elevation | **ρ = +0.023**, CI [−0.594, +0.525]; within-year signs flip between winters |
| Variance: surface block | **R² 0.273** [0.008, 0.470] |
| Variance: acquisition block | R² 0.091 [0.052, 0.453] |

**VERIFIED — no detectable satellite effect** (the one clean test, since S2A/S2B
alternate every 5 days and are thus not collinear with time). **Matching the
acquisition era does not reduce the drift** — so drift is not measuring the
sensor. **The surface block explains ~3× the acquisition block.**

**§9.2's correction, implemented two ways, is the sharpest result here:**

| form | subtracted | cos(token, removed direction) | drift median | regimes |
|---|---|---|---|---|
| literal | the group mean itself | **0.896 – 0.911** | 0.785 | **inverted** |
| faithful | group mean − grand mean | 0.371 – 0.394 | 0.101 | **preserved** |

**VERIFIED — the literal form removes nine tenths of every vector and destroys the
signal; it must not be used.** The faithful form leaves the regime structure and
the onset spike intact (R1 max 0.589 against an R1 median of 0.076), so **the
regime scaling is not an acquisition artifact**.

**Two decisive matched-state tests:**

- **Feb-2019 survives a bank matched on era *and* surface**: with the bank
  restricted to PB 2.11 pre-onset open-water scenes, the onset drift is
  0.073 / 0.202 / 0.229 / **0.499** / 0.413 / **0.630** — unchanged or larger.
  The largest excursion in the baseline is **neither a processing nor a
  bank-composition artifact**.
- **The 2023-24 change is present in the embeddings after all**: against a
  PB-matched R3 bank, an R4 scene sits **median 0.220**, while R3 scenes against
  that same bank sit at **0.040** — a **5.5× separation**. The Task 2 weakness is
  a property of the **rolling bank design**, not of the embeddings. This also
  independently corroborates the R4 recovery that indices alone could only call
  "PLAUSIBLE".

**UNKNOWN:** whether some acquisition component is entangled with real change
inside the collinear year/PB/surface bundle (Spearman(PB, day number) = **+0.982**).
Resolving it needs Phase 4 §9.4's additional chips.

---

## 7. Task 5 — the absolute indicator layer (purpose B)

Purpose A tracks change relative to the recent past; it cannot report absolute
state, which is exactly why a partial return scores low. Purpose B carries state,
computed on the chips' native **10 m** pixels inside lake geometry — required, not
convenient, since the review found a 160 m token spans the inflow/outlet channels
whole.

| region | source | pixels | area |
|---|---|---|---|
| **CORE** (primary) | JRC permanent-water core | 7 790 | 0.779 km² |
| REFERENCE (context) | OSM polygon | 31 531 | 3.153 km² |
| NE_INFLOW | token union ∩ envelope | 3 097 | 0.310 km² |
| S_OUTLET | token union ∩ envelope | 3 186 | 0.319 km² |

State cuts placed by **Otsu's method on the baseline water-like fraction itself**
(0.425 and 0.101), so the classes are derived from the data rather than chosen to
reproduce regimes a Task 2 analysis had already named. Result: 34 OPEN_WATER,
20 MIXED, 19 COVERED.

| season-year | CORE water-like | CORE vegetation-like | state |
|---|---|---|---|
| 2017-18 | 0.836 | 0.129 | open water |
| 2018-19 | 0.865 | 0.057 | open water |
| 2019-20 | 0.292 | 0.243 | transition |
| 2020-21 | **0.000** | 0.544 | covered |
| 2021-22 | 0.189 | 0.676 | covered |
| 2022-23 | 0.042 | 0.251 | covered |
| 2023-24 | **0.465** | 0.356 | **partial return** |

**VERIFIED — purpose B sees the recovery that purpose A misses**: R3 0.034 → R4
0.465, **+0.431**. The two instruments split the labour as the owner's purpose
split intends.

**Cross-check — the 10 m layer and the 160 m token layer agree at ρ = +0.986**
(mean absolute difference 0.056), which validates both.

**Two findings that change what Phase 6 should do:**

1. **The REFERENCE polygon is mostly not water** (water-like 0.008–0.320,
   vegetation-like 0.38–0.78). This puts a number on the registry defect: the
   3.154 km² OSM polygon is largely bank, road and vegetation.
2. **NE_INFLOW and S_OUTLET read as vegetation in every season-year** — water-like
   ≤ 0.167, and 0.000 in all but 2017-18. At 10 m they are not water surfaces.
   Either the channels are genuinely vegetated or dry, or the token-union
   geometry is misplaced; **UNKNOWN**, and no alert logic should be built on them
   without ground truth. The `zones` layer written in registry v3 is marked
   PROVISIONAL for this reason.

---

## 8. Task 6 — held-out check (one run)

`FREEZE.json` was written **before** any held-out scene was read, with sha256 for
all 7 baseline artifacts it consumes; the scoring script refuses to run if any
hash has moved, and all 7 verified unchanged. 34 held-out scenes, 2024-10-29 …
2026-11-23. Nothing was adjusted afterwards.

### 8.1 The drift score detected a real change

| variant | scored | median | max | above change 0.40 |
|---|---|---|---|---|
| **V1** frozen baseline bank | **18 / 34** | **0.440** | 0.494 | **13** |
| V2 expanding history | 34 / 34 | 0.251 | 0.494 | 4 |

**VERIFIED — with the frozen bank, 13 of the 18 scorable held-out scenes exceed
the change threshold of 0.40, at a median of 0.440**, where the baseline put only
two scenes above 0.302 in seven winters. That is a decisive distributional shift,
and it is detected by a threshold fixed before the data was seen.

### 8.2 The recovery did not persist

| window | CORE water-like fraction (median) |
|---|---|
| R3 baseline (2020-21 … 2022-23) | 0.034 |
| R4 baseline (2023-24) | **0.465** |
| held-out 2024-25 | 0.099 |
| held-out 2025-26 | 0.040 |
| held-out 2026-27 | **0.003** |

**VERIFIED — the lake relapsed, and has stayed relapsed.** Held-out state counts:
**26 COVERED, 8 MIXED, 0 OPEN_WATER** out of 34 scenes. Two independent
instruments — a distance-to-bank drift score and an absolute 10 m pixel
fraction — agree that the 2023-24 partial recovery ended around October 2024.

### 8.3 A structural limit that Phase 8 must design around

**16 of 34 held-out scenes are unscorable under V1**, all dated ≥ 2026-01-07.
This is not a defect: the frozen bank is the *baseline*, and a 730-day trailing
window at 2026-11-23 reaches back only to 2024-11-24, which contains no baseline
scenes. **VERIFIED — a frozen baseline bank goes blind roughly 22 months after the
baseline ends.** The operational variant V2 (expanding history) scores all 34 and
detects the October–November 2024 relapse (4 scenes above 0.40), then adapts.

### 8.4 Honest caveats on the held-out result

- **13 of 18 is not 13 independent events.** At ESS ≈ 8.1 effective scenes across
  the whole baseline, and with 13 held-out scenes inside a single winter, the
  effective evidence is far smaller than the count. The *direction* is
  unambiguous; the *precision* is not.
- The held-out scoring ran **twice**: the first execution completed all scoring
  and crashed in the reporting block on a pandas indexing error. **The scoring
  output was bit-identical across both runs** (sha256 `feae26dd…`), so no
  threshold, token set or bank definition moved. Recorded rather than hidden.
- Two held-out scenes (2026-06-01, 2026-09-04) fall outside the Oct–Feb winter
  definition the regimes were built on. Winter-only median 0.044 vs 0.0435 for
  all — **the conclusion is unchanged**.
- **A ~11-month blind gap** (2024-03 … 2024-09) sits between baseline and
  held-out; the change detected at 2024-10-29 could have begun inside it.

---

## 9. Registry v3.0.0

Implemented as a **new module** (`phase5/registry_v3.py`); Phase 2 is not edited.
Adds `water_class` from the already-stored `core_overlap` (CORE ≥ 0.95,
CORE_EDGE 0.05–0.95, NONCORE < 0.05), leaves `class` untouched so every v2 result
stays reproducible, records `registry_version`, and adds the `zones` layer
(PROVISIONAL). **No re-embedding: token classes are metadata.**

Bellandur owned INTERIOR: **CORE 22 / CORE_EDGE 10 / NONCORE 48.**

All four validation checks **PASS** (output shown in §12):

```
[PASS] no CORE token with core_overlap == 0  (0 violations)
[PASS] v2 class column unchanged
[PASS] token indexing unchanged  (fingerprint 5422d4d296c2)
[PASS] registry_version present on every row  (1176 rows)
```

---

## 10. What was NOT done, deliberately

1. **No 5 % false-alarm threshold.** Not estimable at ESS ≈ 8.1 (Task 3 §5).
2. **No re-selection of the drift method on sensitivity.** The Task 2c repair was
   rejected on label-free grounds; the R4-vs-matched-bank result (§6) is recorded
   as a finding and a candidate for Phase 6+, not applied to the frozen artifacts.
3. **No view-angle or glint control.** Untestable from stored metadata.
4. **No multi-chip baseline.** Only 1 of 3 Bellandur chips is water core; the
   fourth chip Phase 4 §9.4 asked for was not obtained.
5. **No mat-type attribution.** "Mat" remains an interpretation. Everything here
   says *water-like* or *vegetation-like* fraction.
6. **No Varthur or Hussain Sagar work.** Bellandur only, per D1.

---

## 11. Register — what a reader must not over-read

| # | item | label |
|---|---|---|
| P1 | 22 CORE tokens are valid lake surface | **ASSUMED** (no ground-truth water mask) |
| P2 | W=730 d, B=15 d, min_bank=8 are sensible | **ASSUMED** |
| P3 | ESS = 1 chip, 1.6 tokens, 8.1 scenes | **VERIFIED** |
| P4 | Four regimes; R1→R2 and R2→R3 break P = 1.00 | **VERIFIED** |
| P5 | R4 onset | **PLAUSIBLE, not established** on indices; corroborated by embeddings (§6) |
| P6 | The R3→R4 recovery remains invisible to the frozen drift score | **VERIFIED** (−0.034) |
| P7 | The Feb-2019 spike is not a processing or bank artifact | **VERIFIED** (survives era+surface matched bank) |
| P8 | Drift is not satellite-driven | **VERIFIED** (MWU p = 0.590) |
| P9 | §9.2 implemented literally destroys the signal | **VERIFIED** — do not use |
| P10 | Residual acquisition component entangled with year/PB/surface | **UNKNOWN** — collinear |
| P11 | View-angle and glint effects | **UNTESTABLE** — no variation in the baseline |
| P12 | NE_INFLOW/S_OUTLET as water zones | **UNKNOWN** — read as vegetation at 10 m |
| P13 | Held-out relapse, Oct 2024 onward | **VERIFIED** — two independent instruments agree |
| P14 | Precision of the held-out detection | **LOW** — 13 scenes, one winter, ESS ≈ 8 |
| P15 | A frozen baseline bank goes blind ~22 months after the baseline ends | **VERIFIED** (16/34 unscored) |
| P16 | 2019-02-13's water-like reading between two vegetation scenes | **UNKNOWN** |

---

## 12. Evidence index

| file | contents |
|---|---|
| `SCORING_CONTRACT.md` / `data/scoring_contract.json` | frozen decisions D1–D5, time split, anti-peeking rules |
| `PREFLIGHT.md` | Items 1–4: held-out status, change points, registry proposal, ESS |
| `TASK2_METHOD_CHOICE.md` | 16 candidates, the choice, the weakness, the rejected repair |
| `TASK3_CALIBRATION.md` | quantiles with intervals, empty band, non-estimable results |
| `TASK4_CONFOUNDERS.md` | satellite/PB/era tests, §9.2 two ways, matched-state tests |
| `REGISTRY_V3_PROPOSAL.md` | the registry defect and the proposed bump (now implemented) |
| `data/FREEZE.json` | the frozen artifact and sha256 of everything it consumes |
| `data/task1_*.csv/json` | 73-scene baseline, per-scene decisions, regime series |
| `data/task2_*.csv/json` | method comparison, chosen drift series, drift anatomy |
| `data/task3_*.csv/json` | quantiles, per-regime nulls, transfer table |
| `data/task4_*.csv/json` | covariates, R², matched banks, onset tests |
| `data/task5_absolute_baseline.csv` | 10 m absolute state, per scene, all zones |
| `data/task6_holdout.csv`, `task6_verdict.json` | the held-out run and its verdict |
| `registry/lakewatch_v3.gpkg`, `build_summary_v3.json` | registry v3.0.0 + validation |
| `figures/` | `task2_methods`, `task2b_drift_anatomy`, `task2c_bank_spread`, `task3_calibration`, `task4_confounders`, `task5_absolute`, `task6_holdout` |

Scripts: `p5_diag_regions.py`, `p5_task1_decisions.py`, `p5_changepoint.py`,
`p5_ess.py`, `p5_task2_methods.py`, `p5_task2b_drift_anatomy.py`,
`p5_task2c_bank_spread.py`, `p5_task2d_normalized_criteria.py`,
`p5_task3_calibration.py`, `p5_task4_confounders.py`, `p5_task5_absolute.py`,
`p5_task6_freeze.py`, `p5_task6_holdout.py`, `registry_v3.py`.

---

## 13. What Phase 6 and Phase 8 should take from this

1. **Stratify labelling by regime.** Open-water examples live almost entirely in
   2017-2019 (34 OPEN_WATER scenes, 26 of them in R1). Without stratification the
   open-water class will be starved, and a classifier trained on the naive mix
   will learn "vegetation" as the default.
2. **Do not use `INTERIOR` as the scoring set.** Use `water_class`. The registry
   defect is fixed in v3 but the old column is still there.
3. **Carry two instruments, not one.** The drift score detects departures; the
   absolute layer tracks state. Neither covers the other's failure mode — the
   held-out relapse is visible to both, the R3→R4 partial return only to the
   second.
4. **Reconsider the alert bank.** A state/era-matched bank separates R4 by 5.5×
   where the rolling bank manages −0.03, and a frozen baseline bank goes blind
   after ~22 months. Both point the same way: the operational bank should be
   matched *and* expanding. This is a Phase 6+ decision and was deliberately not
   applied to Phase 5's frozen artifacts.
5. **Store view zenith/azimuth and a real glint flag.** Two of the five factors
   Phase 4 §9 named cannot be tested at all with what is recorded.
6. **Replace the token-union zone geometry** with surveyed channel polygons before
   any inflow/outlet alert, and obtain the additional water-core chips Phase 4
   §9.4 asked for.
