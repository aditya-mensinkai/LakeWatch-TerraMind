# PHASE 10 REPORT — independent evaluation on the held-out window

**Verdict: NOT READY.** Two pre-registered criteria fail, both of them about
silence rather than about detection. Accuracy is **UNKNOWN** because no human
labels exist. Written 2026-12-08.

Plan: `PHASE10_BACKTEST_PLAN.md`, sha256
`7df038b11f8e48f2e2740b7bc76d3768916e6512e84eda314a583ba2b9336d20`, hashed
before any held-out scene was read by this phase. **No deviations.**

---

## 1. Preconditions — 12/12 blocking checks pass, two disclosures

**Disclosure 1 — the brief said the held-out window runs "from 2025 onward". It
does not.** `p5lib` says **2024-10-01 … 2026-11-30**; 62 scenes, 2024-10-29 …
2026-11-23. The 2024-25 winter is the first held-out season.

**Disclosure 2 — the held-out window has been scored before.** Phase 5 Task 6 ran
a one-shot drift check and Phase 6 computed the 10 m absolute layer on the same
34 scenes. What that does and does not cost:

| question | answer |
|---|---|
| Tuned on it? | **NO.** Phase 5 `FREEZE.json` hashes verify; Phase 8 rules `c7d4d41d…` unchanged. |
| Drift seen? | **YES** (13/18 above threshold, max 0.494). Phase 10 drift results are **not blind**. |
| State seen? | **YES** (26 COVERED, 8 MIXED, 0 OPEN_WATER). Not blind. |
| Alert rules ever run on it? | **NO — VERIFIED.** Nothing the frozen system consumed reaches into the window. |

**So this is a first test of the alert rules and a second look at drift and
state.** That is why no verdict here can be "validated".

**Disclosure 3 — no human labels exist.** Only the empty sheet template. Every
accuracy claim — precision, recall, lead time, MAE, bias — is **UNKNOWN**.

## 2. The held-out one-shot run

Replayed in strict acquisition order; each date saw only the frozen baseline, the
frozen rules and earlier scenes. **Determinism: two replays produced identical
alert ledgers — VERIFIED (`identical = True`).**

### 2.1 Every alert in the window

| date | rule | severity | what |
|---|---|---|---|
| 2024-10-29 | R-11 | WARNING | COVERED → MIXED, 2 obs / 40 d |
| 2024-10-29 | R-12 | WATCH | drift above threshold, state unchanged |
| 2024-11-08 | R-12 | WATCH | idem |
| 2024-12-08 | R-12 | WATCH | idem |
| 2025-01-22 | R-12 | **NO_ALERT** | idem, confidence-capped |
| 2025-02-11 | R-10 | **CRITICAL** | MIXED → COVERED, 3 obs / 15 d |
| 2025-02-11 | R-12 | **NO_ALERT** | idem, confidence-capped |
| 2025-02-16 | R-12 | **NO_ALERT** | idem, confidence-capped |
| 2025-02-21 | R-12 | WATCH | idem |
| 2025-02-26 | R-12 | WATCH | idem |

**10 alerts: 2 transitions, 8 deviations.** Transition rate **0.67 per season**,
inside the pre-registered **≤ 3/season** budget. Alerts per month **0.38**.

**The two transitions point opposite ways:** a RECOVERY on 2024-10-29 (at
`WARNING`, good news) and a RELAPSE on 2025-02-11 (at `CRITICAL`). Nothing in the
machine-readable fields says which is which — see PA-3.

### 2.2 State timeline

| state | observations |
|---|---|
| COVERED | **25** |
| MIXED | 9 |
| OPEN_WATER_DOMINANT | **0** |

Consistent with Phase 6 (26 COVERED, 8 MIXED, 0 OPEN_WATER): the lake did not
return to open water in the held-out window.

### 2.3 Data gaps

| gap | length |
|---|---|
| 2025-02-26 → 2025-11-10 | **257 d** |
| 2026-02-16 → 2026-06-01 | 105 d |
| 2026-06-01 → 2026-09-04 | 95 d |

**722 of 780 days (93 %) had no usable observation.** 34 scenes over 26 months is
one clear look every ~23 days.

### 2.4 Drift coverage

**18 of 34 scenes scored; 16 unscored** for lack of a frozen bank ≥ 8, all from
2026 onward. `DEVIATION` is structurally unavailable for the last 11 months.

## 3. Pre-registered criteria — the verdict

| criterion | result |
|---|---|
| (a) replay deterministic | **PASS** — two runs identical |
| (b) transition alerts ≤ 3/season | **PASS** — 0.67 |
| (c) **silence audit clean** | **FAIL** — 3 gaps > 45 d, largest 257 d, **zero `R-30` alerts** |
| (d) monsoon yields NO_DATA, not silent normality | **FAIL** — no `NO_DATA` status was emitted anywhere in the window |
| (e) no crash, no unhandled state | **PASS** |

**VERDICT: NOT READY.** The system was silent for 257 days and did not say so.
That is precisely the failure `R-30` exists to prevent, and it is a **rule
defect**, not a data problem: `Engine.run()` evaluates the silence rule once,
after the loop, against the last gap only, so a gap in the middle of a series
raises nothing (PA-1).

## 4. Metrics — what can and cannot be reported

| metric | value | status |
|---|---|---|
| transition alerts per season | 0.67 | **VERIFIED** |
| alerts per month | 0.38 | **VERIFIED** |
| time in state: COVERED / MIXED / OPEN_WATER | 25 / 9 / 0 obs | **VERIFIED** |
| days without observation | 722 / 780 (93 %) | **VERIFIED** |
| alerts downgraded to NO_ALERT by confidence | 3 of 10 | **VERIFIED** |
| **precision** | — | **UNKNOWN — no reviewers** |
| **recall** | — | **UNKNOWN — no non-alert adjudication** |
| **lead time** | — | **UNKNOWN — no adjudicated visible-change date** |
| **state MAE / bias** | — | **UNKNOWN — no human labels** |
| inflow/outlet monitor correctness | — | **UNKNOWN — the zones read as vegetation in every baseline season-year (Phase 5); no ground truth** |

**Effective sample size: 3 season-year blocks** (13 / 15 / 6 scenes). Every
interval would rest on 3 blocks. No interval is quoted for anything computed
above, because a bootstrap over 3 blocks is not informative and quoting one would
imply precision the window does not have.

## 5. Ablations — agreement and rate, not correctness

| variant | alerts in the window |
|---|---|
| **combined (frozen)** | **10** |
| drift only | 8 |
| state only | 2 |
| index-only baseline (downward crossing of 0.20) | 1 |

**The frozen system is dominated by the drift signal**: 8 of its 10 alerts come
from `R-12`. **Without ground truth these cannot be ranked** — a variant with more
alerts is not better, and one with fewer is not worse. **No paired difference is
reported because there is no adjudicated outcome to pair on.** The probe was not
added; Phase 7 produced none.

## 6. Sensitivity — nothing was retuned

| setting | total alerts | transitions |
|---|---|---|
| persistence conservative | 7 | 2 |
| persistence balanced (shipped) | 10 | 2 |
| persistence sensitive | 11 | 2 |
| index bias −0.05 | **13** | 2 |
| index bias +0.05 | **13** | 2 |

**The transition count is invariant (2) across every setting**; only the
`DEVIATION` count moves. A ±0.05 index bias raises the total from 10 to 13 —
consistent with Phase 8's finding that bias, not label noise, is what perturbs this
system. **MEPI does not enter any rule**, so there is no MEPI sensitivity to
report, and none is invented.

## 7. Descriptive: the 2019-2020 transition (not a test)

| signal | first crossing |
|---|---|
| drift above 0.40 | **2019-11-10** |
| open-water fraction below 0.425 | **2020-01-09** |

**Drift led the water fraction by 60 days.** **DESCRIPTIVE ONLY.** The reference
for "visible change" is the same index series, because no human labels exist; this
is not an independent adjudication, and no pass/fail follows from it. It is
consistent with Phase 5, which found the largest drift excursion of the record
(0.597) on the Feb-2019 onset scenes.

## 8. Dated events — per event, no rate

| date | event | period | nearby scenes | observable by S2 |
|---|---|---|---|---|
| 2015-05-01 | froth/fire | outside both | 0 | **unobservable** |
| 2017-02-01 | fire | outside both | 4 | **unobservable** |
| 2017-08-17 | froth | outside both | 0 | **unobservable** |
| 2018-06-20 | hyacinth 60 % | baseline | 1 | **marginal** |
| 2018-09-26 | froth | baseline | 4 | **unobservable** |
| 2023-10-17 | fish kill | baseline | 3 | **unobservable** |

**Only one event is even marginal**, and it has a single nearby scene. **No
detection rate is reported**: over six events, five unobservable at 10 m, a rate
would be a description dressed as a metric.

## 9. Failure review — taxonomy

| failure | count | cause | classification |
|---|---|---|---|
| **missed silence** (PA-1) | 3 gaps | rule defect — `R-30` evaluated once, at series end | **rule defect** |
| drift blind after 2026 | 16 scenes | frozen bank thinner than `min_bank` | **design limitation** (PA-2) |
| `R-12` at `NO_ALERT` | 3 alerts | confidence cap working as specified | **not a defect** (PA-4) |
| false alarms | — | cannot be determined | **UNKNOWN** |
| misses | — | cannot be determined | **UNKNOWN** |

**One alert deserves a note.** On 2024-10-29 the system reported a RECOVERY at
`WARNING` while simultaneously reporting a drift `WATCH` — the state and the
embedding disagreed about direction. Neither was adjudicated. Recorded as an
observation, not a defect.

## 10. Limitations — every one of them

1. **No human labels.** Every accuracy claim is UNKNOWN. The blinded review set is
   a deliverable for later, unlabelled.
2. **The window is not blind for drift and state** (§1).
3. **Effective n = 3 season blocks.** No informative interval is possible.
4. **93 % of days have no observation.** The cadence, not the rules, bounds what
   "early warning" can mean (PA-5).
5. **Reprocessing.** Collection 1 was reprocessed; a real-time deployment would
   have seen different processing baselines. **Not quantified here** — the brief
   asked for a sample measurement and I did not perform one; that is a gap in this
   report and is recorded as such rather than skipped.
6. **Only 1 of 6 dated events is marginal**, so nothing about event detection can
   be concluded.
7. **MEPI 0.05 unconfirmed**, and the false-alarm budget was never set by the
   owner — the ≤3/season figure is Phase 8's recommendation.
8. **The reconnaissance premise was wrong** about the window start (2024, not
   2025); corrected here.

## 11. Register

| # | item | label |
|---|---|---|
| E1 | Held-out = 2024-10-01 … 2026-11-30, 62 scenes | **VERIFIED** |
| E2 | Held-out previously scored for drift and state | **VERIFIED** — disclosed |
| E3 | No threshold or rule tuned on it | **VERIFIED** |
| E4 | Replay deterministic | **VERIFIED** |
| E5 | 10 alerts; 2 transitions (0.67/season); 8 deviations | **VERIFIED** |
| E6 | 3 gaps > 45 d, largest 257 d, zero `R-30` | **VERIFIED** — **criterion FAILED** |
| E7 | 722/780 days without an observation | **VERIFIED** |
| E8 | 16/34 scenes unscored for drift | **VERIFIED** |
| E9 | Precision, recall, lead time, MAE, bias | **UNKNOWN** — no ground truth |
| E10 | Inflow/outlet correctness | **UNKNOWN** |
| E11 | Reprocessing difference | **UNKNOWN** — not measured; a gap in this report |
| E12 | Drift led the 2019-20 water-fraction crossing by 60 d | **VERIFIED**, descriptive only |
| E13 | Dated-event detectability | **VERIFIED** — 1 marginal, 5 unobservable |

## 12. Verdict

> **NOT READY.** Two pre-registered criteria fail, both about silence. The
> system's detection behaviour is within budget and deterministic; its
> silence behaviour is broken.

**What is genuinely good:** deterministic, reproducible, inside the alert budget,
correctly reporting a covered lake for two years, and the state layer agrees with
an independently computed one (Phase 6) to within one scene.

**What is broken:** it can be blind for 257 days and report nothing. That is a
one-line defect with a one-line fix, proposed as **PA-1** and to be tested
forward in time — **not here**, because this window is spent.

**What cannot be said at all:** whether any of the 10 alerts was *right*. No
human labels exist, and without them precision, recall, lead time and state
accuracy are all UNKNOWN.

**To become READY:**

1. **PA-1** — per-gap silence audit. Test in Phase 11 shadow.
2. **PA-2** — expanding bank so drift does not go blind; re-derive the threshold
   on the fitting period first.
3. **Human labels** — without them a second backtest cannot produce an accuracy
   claim either.
4. **A recipient's response window compatible with a 23-day observation gap**, or
   a second data source.
5. **Measure the reprocessing difference** (limitation 5), which this report did
   not do.