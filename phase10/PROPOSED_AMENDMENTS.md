# PROPOSED AMENDMENTS — from the Phase 10 backtest

**Status: PROPOSED, NOT APPLIED.** Nothing in Phase 10 fixed anything. Each item
below names its evidence, its expected effect, and how it would be tested on
**forward-in-time** data. The held-out window is burned for evaluating any of
them: once a fix is made, it must be tested on data that does not yet exist
(the Phase 11 shadow period).

---

## PA-1. Silence audit must run per gap, not once at the end — **FAILING CRITERION**

**Evidence (VERIFIED).** In the held-out window the system was silent for three
gaps longer than its own 45-day stale limit — **257 days** (2025-02-26 →
2025-11-10), 105 days and 95 days — and raised **zero** `R-30` alerts:

```
=== silence audit ===
  gaps > 45 d: 3
    2025-02-26 -> 2025-11-10  257 d
    2026-02-16 -> 2026-06-01  105 d
    2026-06-01 -> 2026-09-04   95 d
  R-30 alerts raised on the whole run: 0
```

**Root cause (VERIFIED by reading the engine).** `Engine.run()` evaluates `R-30`
**once, after the loop, against the last gap only**:

```python
end = obs[-1].date if obs else None
if end is not None:
    gap = (end - last_usable_date).days
```

A gap in the **middle** of a series therefore produces nothing. In this window the
final gap was zero, so the rule never fired at all. This defeats the rule's entire
purpose — "silence is not safety".

**Proposed change.** Evaluate the silence rule between every consecutive pair of
usable observations, and emit `STALE` at 45 days and `NO_DATA` at 90 days **at the
date the threshold is crossed**, not at the end of the series. Carry the gap
length in the evidence block.

**Expected effect on the held-out window (measured, not guessed):** 3 `R-30`
events instead of 0 — 257 d → `NO_DATA`, 105 d → `NO_DATA`, 95 d → `NO_DATA`.
Alert count rises from 10 to 13, and the pre-registered silence criterion (c)
becomes satisfiable.

**How it would be tested.** Forward-in-time on Phase 11 shadow data: every gap
> 45 days between consecutive usable acquisitions must raise `R-30` on the
crossing date, in a replay and in live shadow throughput. **Not tested here.**

---

## PA-2. The frozen bank goes blind ~22 months after the baseline ends

**Evidence (VERIFIED).** **16 of 34** held-out scenes have no drift score at all,
because the frozen bank (`bank(t)` restricted to the baseline population) is
thinner than `min_bank = 8`. Every unscored date is 2026 onward:

```
scored 18/34; unscored: 2026-01-07 … 2026-11-23 (16 dates)
```

**Consequence.** `DEVIATION` is structurally unavailable for the last ~11 months
of the window. The 8 deviation alerts all sit before 2025-03. An alert layer that
silently stops watching one of its two signals is the same failure class as PA-1.

**Proposed change.** Use an **expanding history bank** — all accepted scenes in
the trailing window, not only baseline-population scenes — and report it beside
the frozen bank until it is validated. Phase 5 already measured the alternative
(`drift_V2_expanding_history`) for all 34 scenes, so the evidence exists.

**Caution.** Widening the bank changes the drift scale: Phase 8 measured that an
all-season bank lowered the drift maximum from 0.597 to 0.339, so the 0.40
threshold must be re-derived with the new bank. **This is a method change and must
not be adopted on the strength of the held-out window.**

**How it would be tested.** Re-derive the threshold on the fitting period only,
then compare frozen-bank vs expanding-bank drift on forward shadow data.

---

## PA-3. `direction` on the payload (carried from Phase 9)

Unchanged from `phase9/AMENDMENT_PROPOSAL_direction_field.md`. The held-out run
makes it slightly more urgent: the two transition alerts in the window are **one
RECOVERY (2024-10-29, `WARNING`)** and **one RELAPSE (2025-02-11, `CRITICAL`)** — a
dashboard sorting by severity puts the good news above routine and gives no
indication that the two point opposite ways.

---

## PA-4. `R-12` fires on a state that is unchanged, and is downgraded to NO_ALERT

**Evidence (VERIFIED).** Of 8 `R-12` alerts, **3 were emitted at `NO_ALERT`**
after the confidence cap (`2025-01-22`, `2025-02-11`, `2025-02-16`). They appear in
the payload stream but carry no actionable severity.

That is the design working as specified (Phase 8 §12, S-08: low confidence
downgrades, never drops), so this is **not a defect** — but it means the alert
count overstates the actionable burden, and any burden metric must separate
`NO_ALERT`-downgraded rows from actionable ones.

**Proposed change:** none to the rules. A reporting change: burden metrics should
count only `WATCH` and above.

---

## PA-5. Observation cadence is the binding constraint, not the rules

**Evidence (VERIFIED).** **722 of 780 days (93 %) in the held-out window had no
usable observation.** 34 scenes over 26 months is one clear look every ~23 days.
No rule change fixes this: an early-warning system that sees the lake on 7 % of
days cannot warn early about a change that completes in two weeks.

**Proposed change:** none available from this data. This is a design fact to carry
into Phase 11 and to put in front of the recipient: **the response window must be
compatible with a ~23-day observation gap**, or a second data source is needed.

**How it would be tested.** Nothing to test. It is a constraint on what the
service can promise, and the recipient must be told it explicitly.