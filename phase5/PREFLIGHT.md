# PHASE 5 PRE-FLIGHT — items 1–4

Written 2026-12-07, before Task 2. Nothing in Phase 5 has scored, thresholded or
fitted anything on the held-out period. Claims labelled **VERIFIED / ASSUMED /
UNKNOWN** throughout.

---

## Item 1 — the held-out period, and whether it is untouched

**The frozen split** (`phase5/p5lib.py:41-45`, fixed before any drift score existed):

| window | dates | purpose |
|---|---|---|
| baseline fitting | 2017-10-01 … 2024-02-29 | bank construction, method choice, thresholds |
| gap | 2024-03-01 … 2024-09-30 | summer + monsoon; scored by neither |
| **held-out** | **2024-10-01 … 2026-11-30** | Task 6 check only |

**There is enough held-out data.** 34 candidate scenes (ACCEPT_BASELINE or
ACCEPT_ALERT, non-summer), **VERIFIED**, by season-year:

| season-year | scenes |
|---|---|
| 2024-25 | 13 |
| 2025-26 | 15 |
| 2026-27 | 6 |

This is disjoint from the baseline window, so a bank drawn from the baseline —
*including* a "2020-2024" bank, which ends 2024-02-29 — consumes none of it.

**Untouched by Phase 5: VERIFIED.** `holdout_candidates()` is defined in
`p5lib.py` and called by **no** script; grep over `phase5/scripts/` returns only
the split-boundary lines written into summaries.

**But the held-out window is not pristine, and this must be on the record:**

- `phase4/data/design_decisions.json` records `date_max: "2026-06-01"` — a
  held-out date. Phase 4's layer probe stratified by year × QC and computed
  index-derived surface labels on a sample spanning into 2026.
- `phase4/data/spot_check_neighbours.csv`: **9 of 30 rows are dated ≥ 2024-10-01**,
  and those chip images were rendered and inspected.

Both happened in Phase 4, *before the split existed*. **Consequence:** the
held-out window is a genuine held-out test of the *drift scorer and its
thresholds*, which have never been computed on it — but it is **not** a clean-room
test of the layer choice, because layer 5 vs 11 was partly selected using 2026
data. **Constraint adopted:** the layer choice for Phase 5 will be made on
baseline data only.

---

## Item 2 — change-point analysis on the index series

Method: observations grouped by **season-year (Oct–Feb)**, so no season is split
across calendar years; break count and locations chosen by exhaustive-search
binary segmentation with a **BIC** penalty; uncertainty from a **block bootstrap
over scenes within season-year** (B=2000, seed 20261207). Run on three token sets
and two statistics, so the answer is only believed where it does not depend on
the choice. Script: `phase5/scripts/p5_changepoint.py`.

### The series (core tokens = `core_overlap ≥ 0.95`, n=22)

| season-year | n scenes | water-like frac [95% CI] | median NDVI [95% CI] |
|---|---|---|---|
| 2017-18 | 9 | 0.848 [0.813, 0.889] | −0.250 [−0.383, −0.118] |
| 2018-19 | 19 | 0.840 [0.727, 0.931] | +0.035 [−0.081, +0.159] |
| 2019-20 | 8 | **0.341** [0.278, 0.421] | +0.291 [+0.186, +0.423] |
| 2020-21 | 11 | **0.012** [0.000, 0.037] | +0.466 [+0.440, +0.489] |
| 2021-22 | 8 | 0.131 [0.085, 0.176] | +0.641 [+0.625, +0.658] |
| 2022-23 | 10 | 0.068 [0.000, 0.168] | +0.450 [+0.383, +0.505] |
| 2023-24 | 11 | **0.372** [0.293, 0.442] | +0.350 [+0.254, +0.447] |

### Break posteriors — P(break between season i and i+1)

| break | water-like frac | median NDVI |
|---|---|---|
| 2017-18 \| 2018-19 | 0.00 | 0.74 |
| 2018-19 \| 2019-20 | **1.00** | 0.67 |
| 2019-20 \| 2020-21 | **1.00** | 0.74 |
| 2020-21 \| 2021-22 | 0.00 | 0.12 |
| 2021-22 \| 2022-23 | 0.01 | 0.36 |
| 2022-23 \| 2023-24 | **0.99** | 0.34 |

### What this says, and what it does not

**VERIFIED — four regimes, not two.** The "2020-2024 modern regime" in my Task 1
default was wrong, as suspected. Grouping season-years whose 95 % CIs overlap:

| regime | season-years | water-like frac |
|---|---|---|
| **R1 open water** | 2017-18, 2018-19 | 0.85 |
| **R2 transition** | 2019-20 | 0.34 |
| **R3 mat-covered low** | 2020-21, 2021-22, 2022-23 | 0.01–0.13 |
| **R4 partial return** | 2023-24 | 0.37 |

The R3→R4 boundary has P=0.99 under the thresholded statistic and holds in all
three token sets (0.99, 0.99, 1.00). **The recovery begins in 2023-24, inside the
baseline window — not in the held-out period.**

**VERIFIED — the recovery is threshold-dependent, and I will not oversell it.** The
*unthresholded* NDVI break at 2023-24 has P=0.34 and its CI overlaps 2022-23
(+0.350 [0.254, 0.447] vs +0.450 [0.383, 0.505]). So the surface became *less
vegetation-like* by an amount that is not significant on its own, while enough
tokens crossed the MNDWI/NDVI threshold to count as open water. **Recovery onset:
PLAUSIBLE, not established.**

**ASSUMED — the R2 and R3 boundaries are partly definitional.** `water-like` is a
threshold on indices; a series built from a threshold must change abruptly when
the surface crosses it. The NDVI decline is smoother and its break location is
genuinely uncertain (spread 0.67–0.74 across the collapse). The *locations* of R2
and R3 rest on the threshold, not on a measured discontinuity.

**UNKNOWN — whether 2023-24 continues.** The next three seasons are in the
held-out window and have not been looked at. That is exactly what Task 6 tests.

**Caveat carried from Item 4:** these CIs resample scenes *within* a season-year.
They therefore do not include season-to-season or chip-to-chip variability, and
they are optimistic. See below.

---

## Item 4 — effective sample size of the core token set

The review is right that "30 core tokens" and the 25/76 and 0/76 counts overstate
the evidence. Measured three ways (`phase5/scripts/p5_ess.py`, B=5000):

| quantity | nominal | **effective** |
|---|---|---|
| independent chips | — | **1** (`BEL_001_001` only) |
| independent tokens | 22 | **1.6** |
| independent scenes | 76 | **8.1** |

- Mean token–token correlation **r̄ = 0.592** (22 tokens) → Kish design effect
  13.4. The tokens are one contiguous patch; they are not 22 observations.
- ICC within season-year **0.852** → design effect 9.4. Scenes in one winter are
  near-replicates of one another.
- **One token moves the lake-level share by 4.5 pp** (22-token set) or 3.3 pp
  (30-token set) — the review's rule of thumb, confirmed.

**Interval for the lake mean, by resampling scheme** (22-token set):

| scheme | 95 % interval | width |
|---|---|---|
| naive binomial (treats 22×76 obs as independent) | [+0.401, +0.448] | 0.047 |
| iid scene bootstrap | [+0.342, +0.508] | 0.166 |
| moving block, L=3 | [+0.284, +0.562] | 0.278 |
| moving block, L=5 | [+0.242, +0.594] | 0.352 |
| moving block, L=10 | [+0.174, +0.660] | 0.486 |
| season-year blocks | [+0.144, +0.674] | 0.530 |

**The naive interval is ~11× too narrow.** Any interval in Items 2 or 4 that
resampled only within season-year inherits part of that optimism.

**What survives anyway.** The R3→R4 contrast, +0.308 [+0.231, +0.371], P(>0)=1.000
under a block-5 bootstrap. It is large relative to within-season variability —
**but it rests on a single season-year**, so it cannot account for "would another
2023-24-like winter have done the same?". Its true uncertainty is wider than
quoted. The 1.00 is not a 1.00.

**Consequence for the scoring-set choice:** because effective tokens ≈ 1.6–1.9,
choosing 22 vs 30 tokens barely changes statistical power. The choice matters for
**validity** — 32 of the 80 INTERIOR tokens are land — not for power.

---

## Item 3 — registry bump

See `phase5/REGISTRY_V3_PROPOSAL.md`. Summary: add a `water_class` column derived
from the already-stored `core_overlap` (`CORE ≥0.95` → 22 tokens, `CORE_EDGE`
→ 10, `NONCORE` → 48), leave `class` untouched so v2 results stay reproducible,
add a validation check that no token with `core_overlap == 0` is in the scoring
set, record `registry_version` in the store manifest (currently absent), and
monitor the 3–4-token inflow/outlet zones with 10 m pixels rather than 160 m
tokens. **No re-embedding required.**

---

## Decisions this raises

1. **Scoring set** — `CORE` (22 tokens, area ≥0.95) as primary, `CORE_EDGE` (10)
   as sensitivity, 80-token `INTERIOR` retained only as a legacy cross-check?
2. **Bank** — R3 alone, R4 alone, a rolling trailing window, or per-regime banks?
   A single fixed bank now has a further problem: whichever regime it is drawn
   from *becomes* the definition of normal.
3. **Purpose** — A (recovery/relapse) + B (absolute state) on Bellandur, with the
   pilot-lake question deferred?

Items 1, 2 and 4 are complete and reproducible. Not proceeding to Task 2 until
the scoring set and bank are confirmed.
