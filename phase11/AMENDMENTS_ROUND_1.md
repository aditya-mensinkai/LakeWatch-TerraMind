# AMENDMENT ROUND 1 — bounded, proposed, NOT applied

**Status: PROPOSED. Nothing here is applied.** Each item names its evidence, its
expected effect and how it would be tested **forward in time**. The held-out
window is spent and is never used to judge a fix.

Approver: **UNFILLED** (`[NAME]` was a placeholder in the authorisation).

---

## Item 0 — D-11-1: the silence rule is a CONFORMANCE DEFECT, not an amendment

**VERIFIED from the frozen text, not from memory.** `PHASE8_ALERT_RULES.md` §11:

> | `STALE` | **> 45 d since the last usable observation** | the last number you saw is old |
> | `NO_DATA` | **> 90 d** | no usable observation at all |

`rules_config.json` R-30: `"inputs": ["last_usable_date"]`, *"No usable observation
for more than the stale window. Silence is not safety."*

**The trigger is elapsed TIME since the last usable observation.** Nothing in the
spec conditions it on a scene arriving, and nothing says "evaluate at the end of a
run". The engine evaluated it **once, after the loop, against the final gap only**,
so a gap in the middle of a series raised nothing and a scheduled run with no new
scene never ran the check.

**Therefore:** the engine did not implement the frozen spec. This is a
**conformance fix, with no rules version bump.** Rules stay at **1.0.0**,
`c7d4d41d…`, unchanged.

### What changed in the code

`phase8/alert_rules.py` gained `silence_alerts()` and `Engine.run(run_dates=...)`.
Silence is now evaluated **at each scheduled run date**, against observations
**strictly before** that date — a scene acquired on the run date has not been
ingested yet, so the clock must not reset on the very day the threshold is
crossed. Each crossing into `STALE` and into `NO_DATA` is emitted once, and the
rule re-arms when a usable observation returns.

### Verification — 13/13 conformance tests, plus a baseline replay

```
PASS  a gap of exactly 45 days does NOT raise STALE (the rule is '> 45')
PASS  a gap of 46 days raises STALE on the crossing date
PASS  a gap of exactly 90 days raises STALE but not NO_DATA
PASS  a gap of 91 days raises STALE then NO_DATA, in that order
PASS  a MID-SERIES gap now fires (this is the Phase 10 defect)
PASS  multiple gaps each fire
PASS  a returning observation re-arms the rule for a later gap
PASS  a scheduled run with NO new scene still evaluates silence
PASS  no usable observation at all raises NO_DATA, not silence
PASS  baseline-fitting replay now flags its real gaps
PASS  the held-out window was NOT re-run to judge this fix
```

On the **baseline-fitting** period: 10 real gaps > 45 d, **17 R-30 alerts now
raised** where previously there were none — including the 180-day
2017-05-14 → 2017-11-10 gap and the 195-day 2021-06-07 → 2021-12-19 gap.

**Recorded as a dated deviation, `D-11-1`, 2026-12-08**, in the decision log. No
threshold, no rule text and no rule version changed.

---

## Item 1 — PA-2 REVISED: gated bank growth (not automatic refresh)

**The objection is correct.** The original PA-2 said "use an expanding history
bank". As written that lets **new scenes join the bank automatically**, which
breaks Phase 5/8's rule that a persistent regime change triggers a **human
baseline review, never an automatic refresh** — and it would absorb exactly the
change the system exists to flag.

**Revised design — three gates, all required:**

| gate | rule | why |
|---|---|---|
| **lag** | a scene may enter the bank only after it is **≥ 365 days old** | a bank one year behind cannot describe the current regime as normal |
| **no-alert condition** | a scene may enter only if **no alert was open on its date** | a scene from a flagged episode must never become the definition of normal |
| **named approval** | the bank population is written to a versioned file that only the **baseline approver** can change | automatic growth is prohibited |

**How it avoids automatic baseline refresh:** the 365-day lag means the bank
describes a regime that has already been superseded if a persistent change has
occurred; and the no-alert condition means any scene the system flagged is
permanently barred from the bank. Both conditions **prevent** absorption rather
than enable it. The bank still needs re-derivation of the drift threshold, which
is a **separate** approval.

**Expected effect:** drift becomes available for scenes whose frozen bank is
thinner than `min_bank` — in the held-out window that was **16 of 34 scenes**
(Phase 10). Drift threshold must be re-derived on the fitting period, because
widening the bank lowers the drift scale (Phase 8: max 0.597 → 0.339).

**Forward test:** shadow-period replay comparing frozen-bank and gated-bank drift
on data that arrives after approval. **Not tested here.**

---

## Item 2 — PA-3: `direction` on the payload

Unchanged from `phase9/AMENDMENT_PROPOSAL_direction_field.md`. Evidence
strengthened by Phase 10: the two held-out transition alerts are a **RECOVERY at
`WARNING`** (2024-10-29) and a **RELAPSE at `CRITICAL`** (2025-02-11), and nothing
in the machine-readable fields distinguishes good news from bad.

Schema 1.0.0 → 1.1.0; exact diff is in that file. **Not applied.**

---

## Item 3 — PA-4: burden metrics count only actionable rows

**Evidence (VERIFIED).** 3 of the 10 held-out alerts were confidence-capped to
`NO_ALERT` (2025-01-22, 2025-02-11, 2025-02-16) by the Phase 8 S-08 rule. The rule
behaves as specified; the **reporting** overstates the actionable burden.

**Proposed change:** none to the rules. Burden metrics count only `WATCH` and
above, and report the `NO_ALERT`-downgraded count separately.

---

## Item 4 — PA-5: cap drift-only alerts at `WATCH` until adjudicated

**Evidence (VERIFIED).** **8 of the 10** held-out alerts came from `R-12` — the
drift signal, which is the one component with **no human validation at all**. The
ablation shows the frozen system's alert stream is dominated by it (drift only 8,
state only 2, combined 10).

**Proposed change (a RULE change — the approver decides):** emit `R-12` at `WATCH`
and never above until adjudication exists. Nothing in the current evidence shows a
drift alert should outrank a state transition.

**Expected effect:** the alert stream becomes state-led, and a drift alert can no
longer be read as a lake finding. Alert count is unchanged; severity is capped.

**Counter-argument, recorded:** Phase 5 found drift led the 2019-20 water-fraction
crossing by 60 days — the earliest signal in the record. Capping it may suppress
the only early warning the system has. **This is a genuine trade the approver must
make, not a technical fix.**

---

## Item 5 — QC ceiling: a measured, small lever on cadence

**Evidence (VERIFIED, from `data/cadence.json`).**

| tier set | held-out scenes | median gap | p90 gap | days with an observation |
|---|---|---|---|---|
| **both ACCEPT tiers (current)** | **34** | **5 d** | **30 d** | **4.5 %** |
| ACCEPT_BASELINE only | 28 | 10 d | 56 d | 3.7 % |

**`ACCEPT_ALERT` scenes are ALREADY in the alert path** — the question "would the
cadence improve if they were included?" answers itself: they are, and dropping
them would make the cadence **worse**.

Relaxing the SCL ceiling is the only lever found: baseline-season scenes rise from
112 (≤0.10) to 119 (≤0.20) to 122 (≤0.30) — **+6 % to +9 %**. Small, and it trades
suppression for volume, which is the wrong direction for a system whose failure
mode is false alarms.

**Proposed change: none.** Recorded so the question is answered rather than
assumed. **Cadence is not recoverable from the current archive.**