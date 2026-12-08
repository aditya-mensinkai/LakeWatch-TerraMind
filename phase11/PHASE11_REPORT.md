# PHASE 11 REPORT — governance, operations and the bounded amendment round

**Verdict: READY AFTER NAMED HUMAN DECISIONS.** The silence defect that blocked
Phase 11 was a **conformance failure, not a rule amendment**, and it is fixed and
verified. Four named humans are still missing, and nothing was enabled, scheduled
or sent.

Written 2026-12-08. Claims are **VERIFIED / ASSUMED / UNKNOWN**.

---

## 1. The precondition, and how it was resolved

Phase 11 was **stopped** at its first gate, because Phase 10's verdict was
**NOT READY**:

```
[PASS] PHASE10_REPORT.md exists   verdict reads: NOT READY.
[FAIL] verdict permits Phase 11 to start
[PASS] frozen manifest passes     12 artifacts; changed [], missing []
```

Two Phase 10 criteria had failed, both about silence: three gaps > 45 days (257,
105, 95) with **zero `R-30` alerts**, and no `NO_DATA` status anywhere in the
held-out window.

**The reclassification.** The owner directed a check of the **frozen rules text**
rather than an assumption. `PHASE8_ALERT_RULES.md` §11 says *"`STALE` | **> 45 d
since the last usable observation**"*, with `last_usable_date` as R-30's only
input. That is a condition on **elapsed time**, not on a scene arriving. The
engine evaluated it once, after the loop, against the final gap only.

**VERIFIED — the engine did not implement the frozen spec.** This is a
**conformance defect**, fixed in code with **no rules version bump**. Rules remain
**1.0.0 / `c7d4d41d…`, unchanged.**

**Deviation `D-11-1`, dated 2026-12-08**, recorded in the decision log. No
threshold, rule text or rule version changed.

## 2. The conformance fix and its verification

`alert_rules.py` gained `silence_alerts()` and `Engine.run(run_dates=...)`:
silence is evaluated **at every scheduled run date**, against observations
**strictly before** that date (a scene acquired on the run date has not been
ingested, so the clock must not reset on the day the threshold is crossed), emits
once per crossing, and re-arms when data returns.

**13/13 conformance tests pass**, including every boundary:

```
gap 45  -> no STALE        (the rule is "> 45")
gap 46  -> STALE
gap 90  -> STALE only
gap 91  -> STALE then NO_DATA
mid-series gap -> fires    (this was the Phase 10 defect)
scheduled run with no new scene -> evaluates
no usable observation at all -> NO_DATA
```

**Conformance replay on the BASELINE-FITTING period** (the held-out window was
**not** re-run): 10 real gaps > 45 d, **17 `R-30` alerts raised** where previously
there were none — including 2017-05-14 → 2017-11-10 (180 d) and 2021-06-07 →
2021-12-19 (195 d).

**Full suite: 93 tests pass** — Phase 8 (20), Phase 9 (26), Phase 9 hardening
(34), Phase 11 conformance (13). Nothing skipped.

## 3. The two measurements Phase 10 skipped

### 3.1 Reprocessing difference — no measurable step

| pair type (≤ 10 d apart) | n | mean \|Δ open-water fraction\| | 95 % CI |
|---|---|---|---|
| straddles a processing-baseline change | 15 | 0.0728 | [0.037, 0.111] |
| same processing baseline | 127 | 0.0911 | [0.074, 0.110] |

**Ratio 0.80×, intervals overlap.** **VERIFIED — no measurable discontinuity
attributable to reprocessing** in the core water fraction. *Caveat, stated because
it weakens the result: the two groups are not seasonally matched — baseline
changes cluster in December/January — so this is evidence of absence at the
resolution available, not proof.*

### 3.2 QC tiers and cadence — the answer is negative

| tier set | held-out scenes | median gap | p90 gap | days with an observation |
|---|---|---|---|---|
| **both ACCEPT tiers (current)** | **34** | **5 d** | **30 d** | **4.5 %** |
| ACCEPT_BASELINE only | 28 | 10 d | 56 d | 3.7 % |

**VERIFIED — `ACCEPT_ALERT` scenes are already in the alert path** (held-out 28
baseline + 6 alert; fitting 154 + 32). Excluding them would make the cadence
**worse**, not better, so the hoped-for lever does not exist.

The only remaining lever is the SCL ceiling: baseline-season scenes rise 112 →
119 → 122 across ceilings 0.10 → 0.20 → 0.30, i.e. **+6 % to +9 %**. That trades
suppression for volume — the wrong direction for a system whose failure mode is
false alarms. **Not proposed.**

**Cadence is not recoverable from this archive.** 4.5 % of days carry an
observation.

## 4. Amendment round — bounded, proposed, not applied

`AMENDMENTS_ROUND_1.md`. Approver: **UNFILLED**.

| # | item | kind | applied? |
|---|---|---|---|
| 0 | attention-silence conformance fix | **code fix, no version bump** | **yes** (D-11-1) |
| 1 | PA-2 **gated** bank growth (365-day lag + no-alert condition + named approval) | amendment | **no** |
| 2 | PA-3 `direction` field on the payload | schema amendment | **no** |
| 3 | PA-4 burden counts only actionable rows | reporting change | **no** |
| 4 | PA-5 cap drift-only alerts at `WATCH` | **rule change — approver decides** | **no** |
| 5 | QC ceiling relaxation | **proposed and rejected** on the measurement | **no** |

**How gated growth avoids an automatic baseline refresh:** the **365-day lag**
means the bank describes an already-superseded regime if a persistent change has
occurred, and the **no-alert condition** permanently bars any scene the system
flagged from becoming the definition of normal. Both gates *prevent* absorption.
The bank population is a versioned file only the approver can change.

**The drift cap is a genuine trade, recorded both ways:** 8 of 10 held-out alerts
came from drift — the only signal with **no human validation**. But Phase 5 found
drift led the 2019-20 water-fraction crossing by **60 days**, the earliest signal
in the record. Capping it may suppress the only early warning available. **The
approver decides; this report does not.**

## 5. Roles — every one UNFILLED

| role | who | status |
|---|---|---|
| system owner | — | **UNFILLED** |
| rules approver | `[NAME]` placeholder | **UNFILLED** |
| baseline approver | — | **UNFILLED** |
| feedback reviewer / shadow reviewer | `[NAME]` placeholder | **UNFILLED** |
| system-health responder | — | **UNFILLED** |
| lake-authority contact | — | **UNFILLED** |
| annotators | — | **UNFILLED** |

**The authorisation supplied `[NAME]` placeholders for the rules approver and the
internal shadow reviewer.** Placeholders are not names, so both remain UNFILLED
and nothing depending on them can proceed.

## 6. Blocked

| task | blocked by |
|---|---|
| **4. Shadow period** | no named recipient, no named reviewer, no approved channel, no agreed response window |
| **5. Limited pilot** | shadow exit criteria not met; no approval |
| **Tasks 1-3, 6-8** | not started earlier by the verdict gate; now unblocked in principle, but nothing was enabled, scheduled or sent |

**Nothing was enabled, scheduled, delivered or sent.** `delivery_config.json`
still ships every outbound channel disabled. No credentials are in the repository
(a canonical detector with 9 leak fixtures and 10 clean fixtures passes, and a
whole-history scan is clean).

## 7. What a recipient must be told, before any pilot

1. **93-96 % of days carry no observation.** One clear look per ~23 days. A change
   that completes in two weeks can be missed entirely (PA-5, Phase 10).
2. **Cause is never observed.** The system reports that the amount of open water
   changed, never why.
3. **Accuracy is UNKNOWN.** No human labels exist, so precision, recall and lead
   time cannot be stated. The Phase 6 labelling kit is the way to fix that.
4. **"Vegetation-like cover"** is not a species identification.
5. **Silence now says so** — after the conformance fix, a gap > 45 days raises
   `STALE` and > 90 days raises `NO_DATA`. Before the fix it did not, and that was
   the defect that blocked this phase.

## 8. Register

| # | item | label |
|---|---|---|
| G1 | The frozen spec is time-driven; the engine was not | **VERIFIED** |
| G2 | The fix is a conformance fix; rules stay 1.0.0 / `c7d4d41d…` | **VERIFIED** |
| G3 | 13/13 conformance tests; 93 tests overall, none skipped | **VERIFIED** |
| G4 | Baseline replay: 10 real gaps, 17 R-30 alerts (was 0) | **VERIFIED** |
| G5 | No step attributable to reprocessing (ratio 0.80×, CIs overlap) | **VERIFIED**, seasonally unmatched |
| G6 | ACCEPT_ALERT is already in the alert path; cadence cannot improve | **VERIFIED** |
| G7 | Cadence: 4.5 % of days carry an observation | **VERIFIED** |
| G8 | Every governance role | **UNFILLED** |
| G9 | Whether gated bank growth works | **UNKNOWN** — forward test only |
| G10 | Whether capping drift loses the 60-day lead | **UNKNOWN** — approver's trade |
| G11 | Detection accuracy | **UNKNOWN** — no human labels |

## 9. Verdict

> **READY AFTER NAMED HUMAN DECISIONS.** The blocker was engineering and it is
> fixed, verified, and recorded as a dated deviation with no rule change. What
> remains is people.

**Ready now:** the conformance fix; the amendment round, drafted and bounded; the
measurements; the decision log.

**Not ready until:**

1. **The rules approver is named** (a placeholder is not a name) to sign the
   conformance fix and decide PA-5.
2. **The shadow reviewer and a recipient are named**, with an approved channel and
   an agreed response window.
3. **Someone answers whether a 23-day cadence is useful.** If it is not, the
   product is periodic state tracking and the governance should say so — the
   answer decides between the bounded amendment round and re-scoping.
4. **PA-1's fix is tested forward in time.** It is verified against synthetic gaps
   and the baseline period; it has **not** been judged on the held-out window,
   which is spent.

**One sentence for the record:** after eleven phases the engineering is ahead of
the evidence that anyone needs it. Four roles are unfilled and no one has been
asked whether a 23-day cadence is useful. That question costs an hour and decides
everything downstream.