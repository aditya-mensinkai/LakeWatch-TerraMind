# PHASE 11 — STOPPED AT THE PRECONDITION GATE

**Status: NOT STARTED.** Tasks 1-3 and 6-8 were **not** begun, even though they
need no recipient. Written 2026-12-08.

## Why

The brief's first precondition is a hard gate:

> "PHASE10_REPORT.md exists. Its verdict is READY or READY WITH CHANGES. If NOT
> READY or INCONCLUSIVE, stop and report what is missing."

Phase 10's verdict is **NOT READY.** Evidence (`scripts/p11_preconditions.py`):

```
  [PASS] PHASE10_REPORT.md exists
         verdict reads: NOT READY.
  [FAIL] verdict permits Phase 11 to start
         'NOT READY.' -> STOP: the gate requires READY or READY WITH CHANGES
  [PASS] frozen manifest passes   12 artifacts; changed [], missing []
```

The frozen manifest passes, so that half of the gate is clean. The verdict half is
not.

**The "parts that can start now" list does not override this.** That list is
scoped by the *recipient* gate (Tasks 4-5 need a named recipient, reviewer,
channel and response window). The *verdict* gate is upstream of every task: there
is no point preparing operational runbooks for a system that has an admitted,
unfixed silence defect.

## What is missing

### 1. Two Phase 10 criteria failed, both about silence

| criterion | result |
|---|---|
| (c) silence audit clean | **FAIL** — 3 gaps > 45 d (257 d, 105 d, 95 d), **zero `R-30` alerts** |
| (d) monsoon yields NO_DATA, not silent normality | **FAIL** — no `NO_DATA` status emitted anywhere in the window |

Root cause (Phase 10, PA-1): `Engine.run()` evaluates the silence rule **once,
after the loop, against the last gap only**, so a gap in the middle of a series
raises nothing. The system was silent for 257 days and never said so.

### 2. Four human decisions (the recipient gate)

| decision | status |
|---|---|
| named recipient | **UNFILLED** |
| named feedback reviewer | **UNFILLED** |
| approved delivery channel | **none enabled** |
| agreed response window | **UNSET** |

### 3. A governance decision only the owner can make

There is a **circular dependency** that no amount of engineering resolves:

```
PA-1 (fix the silence rule)  ->  changes frozen Phase 8 rules
                             ->  requires the amendment process
                             ->  which is Phase 11 Task 3b
                             ->  which is blocked by this gate
PA-1 also says               ->  "test in the Phase 11 shadow period"
                             ->  shadow requires a READY verdict
                             ->  which requires PA-1 to be fixed
```

**The loop can only be opened by the owner**, in one of two ways:

* **Option A — authorise an amendment round (recommended).** Approve PA-1 and PA-2,
  implement them as a rules version bump `1.0.0 → 1.1.0` with a new SHA-256 and a
  changelog, run the amendment through a short review, and record the Phase 10
  verdict as **NOT READY → READY WITH CHANGES**, with the changes tested forward
  in the shadow period (which is what PA-1 asks for). This is the only path that
  turns the defect into a plan.
* **Option B — re-scope the product.** If the silence defect is judged acceptable
  because the observation cadence is 23 days anyway (PA-5), then the product is
  *not* an early-warning system and the governance in Phase 11 should say so. That
  is a decision for the owner, not for this phase.

### 4. Not missing, but limiting

**No human labels exist**, so even after a shadow period the system cannot report
precision, recall, lead time or state accuracy. Phase 11 would produce a
governed system whose *detection accuracy remains UNKNOWN* until annotators work
through the Phase 6 kit. That should be said to any recipient before they receive
an alert.

## What I did not do, deliberately

* Did not start Tasks 1-3 or 6-8.
* Did not implement PA-1 or PA-2 — changing frozen rules without the amendment
  process is prohibited, and the amendment process is itself a blocked task.
* Did not enable, schedule or send anything.
* Did not re-run anything on the held-out window. It is spent.

## What I need from you

1. **Authorise or refuse the amendment round (Option A)** that implements PA-1 and
   PA-2, bumping the rules to 1.1.0.
2. **If authorised**, confirm who approves rule amendments (the "rules approver"
   role) so the amendment has a decision-maker.
3. **Name the recipient, feedback reviewer, channel and response window** — not
   needed for Tasks 1-3 and 6-8, but needed before Tasks 4-5, and worth deciding
   in the same sitting as the above.

With those, Phase 11 can run in full. Without them, this system should not go near
a recipient.