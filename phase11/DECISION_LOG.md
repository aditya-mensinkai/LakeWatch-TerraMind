# PHASE 11 — DECISION LOG

Chronological. Every deviation, every override, every open ASSUMED/UNKNOWN item.

---

## D-11-0 · 2026-12-08 · Phase 11 stopped at the precondition gate

The brief's first precondition required Phase 10's verdict to be READY or READY
WITH CHANGES. It was **NOT READY**. Tasks 1-3 and 6-8 were not started; nothing
was enabled, scheduled or sent. Recorded in `PHASE11_STOPPED.md`.

---

## D-11-1 · 2026-12-08 · DEVIATION — silence rule conformance fix, no rule bump

**What happened.** The owner authorised a bounded amendment round and directed a
check of the **frozen rules text** before classifying the Phase 10 silence failure.

**Finding (VERIFIED).** `PHASE8_ALERT_RULES.md` §11: *"`STALE` | > 45 d since the
last usable observation"*, `NO_DATA` *"> 90 d"*; `rules_config.json` R-30 input
`["last_usable_date"]`. The trigger is **elapsed time**, not the arrival of a
scene. The engine evaluated it once, after the loop, against the final gap only.

**Classification.** **Conformance defect**, not a rule amendment. The engine did
not implement the frozen specification.

**Change.** `phase8/alert_rules.py`: added `silence_alerts()`; `Engine.run()`
takes `run_dates`. Silence is evaluated at every scheduled run date against
observations strictly before it; emits once per crossing; re-arms on return.

**What did NOT change.** No threshold. No rule text. No rule version — rules stay
**1.0.0**, `c7d4d41d…`. The frozen manifest still passes (12 artifacts; the fixed
module is not a frozen artifact, only `rules_config.json` and the rules document
are, and neither changed).

**Verification.** 13/13 conformance tests, including every boundary (45 no /
46 yes / 90 STALE / 91 STALE+NO_DATA) and the mid-series case that was the defect.
Baseline-fitting replay: 10 real gaps, **17 R-30 alerts raised where there were
none**. Full suite: 93 tests, none skipped.

**What was NOT done.** The held-out window was **not** re-run. It is spent; a fix
must not be judged on the data that produced the failure. The fix's forward test
is the shadow period.

---

## D-11-2 · 2026-12-08 · Precondition gate overridden by explicit authorisation

The Phase 10 report still says **NOT READY** and is left unamended as the record.
Phase 11 proceeded on the owner's explicit instruction to run a bounded amendment
round, on the basis that the failing criteria were a conformance defect. The
precondition script still reports the gate as FAILED; that is the honest state of
the record, not a bug.

---

## D-11-3 · 2026-12-08 · Roles remain UNFILLED

`[NAME]` placeholders were supplied for the rules approver and the internal shadow
reviewer. **A placeholder is not a name.** All seven governance roles are recorded
as **UNFILLED** in `PHASE11_REPORT.md` §5. Nothing that depends on an approval has
proceeded.

---

## D-11-4 · 2026-12-08 · Amendments drafted, none applied

`AMENDMENTS_ROUND_1.md`: PA-2 revised to gated growth (365-day lag + no-alert
condition + named approval); PA-3 `direction` field; PA-4 burden counting; PA-5
drift-only cap at `WATCH` (**a rule change — approver decides**). The QC-ceiling
lever was proposed and **rejected on its own measurement** (+6-9 % scenes, in the
wrong direction).

---

## D-11-5 · 2026-12-08 · Measurements that closed open questions

* **Reprocessing (Phase 10 limitation 5, previously not measured):** ratio 0.80×,
  confidence intervals overlap — **no measurable step**. Recorded with its caveat
  (the comparison groups are not seasonally matched).
* **QC tiers (owner's question):** `ACCEPT_ALERT` is **already** in the alert path;
  excluding it would worsen the cadence (median gap 5 → 10 d, p90 30 → 56 d). The
  hoped-for lever does not exist.

---

## Open items carried forward

| # | item | label |
|---|---|---|
| O1 | Rules approver, baseline approver, shadow reviewer, recipient, health responder, lake contact, annotators | **UNFILLED** |
| O2 | Is a ~23-day observation cadence useful to anyone? | **UNKNOWN** — decides between the amendment round and re-scoping |
| O3 | Does gated bank growth work in practice? | **UNKNOWN** — forward test only |
| O4 | Does capping drift at `WATCH` lose the 60-day lead Phase 5 measured? | **UNKNOWN** — approver's trade |
| O5 | Detection accuracy, precision, recall, lead time | **UNKNOWN** — no human labels |
| O6 | MEPI 0.05 | **ASSUMED**, unconfirmed |
| O7 | False-alarm budget | **ASSUMED** at ≤3/season; never set by an owner |
| O8 | Whether the reprocessing result holds under seasonal matching | **UNKNOWN** |
| O9 | Sentinel-1 feasibility for monsoon gaps | **NOT STARTED** — a time-boxed spike is recommended, not run |