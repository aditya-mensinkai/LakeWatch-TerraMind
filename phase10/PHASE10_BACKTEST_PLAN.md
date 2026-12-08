# PHASE 10 — PRE-REGISTERED BACKTEST PLAN v1.0.0

**Written and hashed BEFORE any held-out scene was read by this phase.** Hash in
`data/backtest_plan.sha256`. Any deviation is recorded in a dated errata in
`PHASE10_REPORT.md`, never silently.

Claims are **VERIFIED / ASSUMED / UNKNOWN**.

---

## 0. Two things settled before anything else

### 0.1 The held-out window starts in OCTOBER 2024, not 2025

The brief said the held-out window "appears to run from 2025 onward". The frozen
artifact says otherwise:

```
p5lib: BASELINE 2017-10-01 .. 2024-02-29
       HOLDOUT  2024-10-01 .. 2026-11-30
       gap      Mar-Sep 2024, scored by neither
```

**VERIFIED — held-out = 2024-10-01 … 2026-11-30**, 62 scenes, 2024-10-29 …
2026-11-23. The 2024-25 winter is therefore the FIRST held-out season, and it
immediately follows the 2023-24 partial recovery.

### 0.2 The held-out window has been scored before — disclosed, not hidden

**VERIFIED.** Three Phase 5 artifacts exist:

* `phase5/data/task6_holdout.csv` — the Phase 5 one-shot held-out drift check
* `phase5/data/task6_holdout_absolute.csv` — the Phase 6 10 m absolute layer
* `phase5/data/task6_verdict.json` — its verdict

**So Phase 10 is not the first look at this window.** What that costs and does
not cost:

| question | answer |
|---|---|
| Were any rules or thresholds **tuned** on it? | **NO — VERIFIED.** Phase 5's `FREEZE.json` hashes verify and every Phase 8/9 threshold is byte-identical to its freeze. Nothing was changed after the window was scored. |
| Was the **drift signal** in it seen? | **YES.** Phase 5 reported 13 of 18 scorable held-out scenes above the change threshold, max 0.494. Those numbers are known, so a Phase 10 drift result on the same window is **not blind**. |
| Was the **absolute state** in it seen? | **YES**, by Phase 6 (26 COVERED, 8 MIXED, 0 OPEN_WATER). |
| Were the **alert rules** ever run on it? | **NO — VERIFIED.** Nothing the frozen system consumed reaches into the window: the Phase 8 observation layer stops at 2024-09-19 and no Phase 9 payload has a held-out acquisition. The alert rules' behaviour on this window is genuinely untested. |

**Consequence, stated up front:** the Phase 10 run is a legitimate **first test of
the alert rules**, and a **second look at the drift scorer and the absolute
layer**. Where a result depends on drift or state values that Phase 5/6 already
reported, it is labelled **NOT BLIND**. This is the most important limitation in
this plan and it is why the verdict cannot be "validated".

### 0.3 No human labels exist — so Task 4 cannot run as written

**VERIFIED.** The only file with an annotator column is the empty sheet template
(0 usable rows). Phase 7 is blocked at preconditions.

**Therefore, by the brief's own instruction (Task 4c):** no blinded human review
is possible, no reviewer agreement can be computed, and **every accuracy claim —
precision, recall, MAE, bias, lead time against an adjudicated visible change —
is UNKNOWN.** What remains reportable is alert counts, timing, stability, burden,
and the silence audit; and those are what this backtest will produce.

**The blinded review set is still BUILT and delivered**, so that when annotators
exist it can be used. It is not scored here.

## 1. Held-out protocol — ONE SHOT

Run the frozen system once. Report whatever happens. **No tuning, no
re-running after seeing failures, no threshold movement.** Once this runs, the
window is burned for evaluating any fix; fixes are tested forward in time, in the
Phase 11 shadow period.

**Replay at information time.** Scenes are processed in strict acquisition order.
At each date the system sees only the frozen baseline (2017-10-01 … 2024-02-29),
the frozen rules, and scenes acquired at or before that date. No later scene
enters the bank, the persistence window, or the state history.

**Ingestion latency.** Each alert records `available_utc` = acquisition +
measured latency, so "would a human have had this in time" is answerable
separately from "did the rule fire". Latency is measured from catalog metadata
where available and otherwise **ASSUMED at 24 h**, flagged.

**Reprocessing caveat.** The archive is Collection 1 and was reprocessed; a
real-time deployment would have seen different processing baselines. The
difference is quantified on a sample (Task 2c) and recorded as a limitation, not
corrected — correcting it would be tuning.

**Determinism.** Two replays must produce identical alert ledgers. Proven by
test, not asserted.

## 2. Metrics, and their denominators

| metric | definition | denominator | available? |
|---|---|---|---|
| **alert count per month / season** | alerts emitted, by status | months in window | **yes** |
| **precision** | adjudicated true changes ÷ adjudicated alerts | adjudicated alerts | **NO — no reviewers** |
| **recall** | detected ÷ (detected + found-in-non-alert-sample) | adjudicated sample | **NO — no reviewers** |
| **lead time** | first alert date − first adjudicated visible-change date | adjudicated changes | **NO — no reviewers** |
| **state error / bias** | signed and absolute error of open-water fraction vs human labels | labelled tokens | **NO — no labels** |
| **time in each severity** | days at NO_ALERT / WATCH / WARNING / CRITICAL / NO_DATA | window days | **yes** |
| **alert burden** | alerts per month, duplicates suppressed by the lifecycle | months | **yes** |
| **NO_DATA share** | share of days with no usable observation | days, by season | **yes** |
| **silence audit** | for every gap > 45 d, did STALE or NO_DATA fire? | gaps | **yes** |
| **replay determinism** | two runs, identical ledgers | runs | **yes** |

**Effective sample size.** Held-out scenes are strongly clustered: Phase 5
measured ICC 0.279 within (chip, date) and an effective scene count of 8.1 for
the baseline. Every interval in this report is a **block bootstrap over season-year
date blocks**, and the number of blocks — not the number of scenes — is the
effective sample size. It will be stated with every interval.

## 3. Adjudication — what makes "false alarm" and "miss" defined

The design, recorded so it is not invented later:

* **Review set**: every alert; plus a **stratified random sample of non-alert
  scenes** (by season × state × data quality) so misses are estimable; plus a
  sample of suppressed scenes. Reviewers see Sentinel-2 imagery only, **never the
  system's output**, and never the alert list. Verdicts: true change / no change /
  artifact / cannot tell, with confidence and notes. **Two reviewers on ≥ 20 %**,
  agreement reported.
* **A false alarm** is an alert adjudicated "no change" or "artifact" at
  confidence ≥ medium.
* **A miss** is a non-alert scene (from the random sample) adjudicated
  "true change" at confidence ≥ medium.
* **`cannot_tell` is not a negative.** It is reported separately and never
  counted as a false alarm — counting it would flatter the system.
* **Status: CANNOT RUN.** No reviewers exist. Reported as UNKNOWN, and the review
  set is delivered unlabelled.

## 4. Ablations (evaluation variants, never tuning)

Same data, same protocol, same (absent) adjudication:

| variant | what it is |
|---|---|
| **drift only** | `R-12` alone |
| **state only** | `R-10`/`R-11` alone |
| **combined** | the frozen system |
| **index-only baseline** | a fixed MNDWI/NDVI threshold rule on the core, no embedding, no state machine |

Payload parts that differ only by the embedding are compared as **paired
differences with intervals**, and where the data cannot separate them, that is
stated. **Without ground truth these compare agreement and stability, not
accuracy** — and the report will say so rather than implying a winner.

**The probe is NOT added.** Phase 7 produced none.

## 5. False-alarm budget and MEPI

* **Budget**: Phase 8's recommended **≤ 3 transition alerts per season** (the
  owner never set one; three options were proposed and budget 2 recommended).
  The replay on the baseline-fitting period gave **0.75/season**, with **0.13/season**
  transient. Held-out will be compared against **≤ 3/season**.
* **MEPI = 0.05**, and it is **UNCONFIRMED — ASSUMED**. It does not enter the
  alert logic, so it does not gate the held-out run; it gates whether the
  system's *accuracy* would be useful, which is UNKNOWN anyway without labels.

## 6. Statistics

* **Block bootstrap by season-year date block**, 2000 resamples, 95 % percentile
  intervals. Resampling is by date block because same-day and adjacent-day scenes
  are strongly correlated (ICC 0.279).
* **Paired comparisons** use the same blocks for both arms.
* **Effective sample size** is reported with every interval. For a single
  season-year the effective n is 1, and any interval resting on one season is
  labelled as such.

## 7. Pass / hold / fail — stated in advance

These criteria are **operational**, because accuracy is out of reach.

| outcome | criterion |
|---|---|
| **PASS (operational)** | (a) replay deterministic; (b) transition alerts ≤ 3/season; (c) silence audit clean — every gap > 45 d raised STALE or NO_DATA; (d) monsoon yields NO_DATA rather than silent normality; (e) no crash, no unhandled state |
| **HOLD** | (a)–(e) hold **but** any of: alert rate within 50–100 % of budget with no adjudication to justify it; DEVIATION firing out of season; state timeline implausible against the regime history; the drift signal dominating alerts |
| **FAIL** | any of: non-deterministic replay; > 3 transition alerts/season; a gap > 45 d with no STALE/NO_DATA; a monsoon month reported as NO_ALERT with data |
| **INCONCLUSIVE (accuracy)** | by construction. No human labels → precision, recall, lead time, MAE and bias are all UNKNOWN. **A verdict of "READY FOR SHADOW PERIOD" on accuracy grounds is not available from this backtest.** |

## 8. What would make this backtest INCONCLUSIVE overall

1. **No human labels** — already true. Accuracy cannot be assessed.
2. **Few adjudicable events** — even with reviewers, the held-out window holds at
   most a handful of genuine transitions; a detection rate over n < 5 is a
   description, not a rate.
3. **The window is not blind for drift and state** (§0.2).
4. **Effective n of 1–2 season blocks** for most intervals.
5. **Reprocessing** making the archive unrepresentative of real-time data.

## 9. Register

| # | item | label |
|---|---|---|
| V1 | Held-out = 2024-10-01 … 2026-11-30, 62 scenes | **VERIFIED** |
| V2 | Held-out has been scored before (Phase 5 Task 6, Phase 6) | **VERIFIED** — disclosed |
| V3 | No threshold or rule was ever tuned on it | **VERIFIED** (freeze hashes) |
| V4 | The alert rules have never run on it | **VERIFIED** |
| V5 | No human labels exist | **VERIFIED** |
| V6 | Accuracy, precision, recall, lead time | **UNKNOWN** — no ground truth |
| V7 | MEPI 0.05 | **ASSUMED**, unconfirmed |
| V8 | False-alarm budget ≤ 3/season | **ASSUMED** — never set by the owner |
| V9 | Ingestion latency (if not measurable) | **ASSUMED 24 h** |
| V10 | The 2019-2020 transition timing check is descriptive | **ASSUMED** — not a test |