# PHASE 8 REPORT — alert rules for Bellandur

**Status: COMPLETE and FROZEN. Verdict: READY FOR PHASE 9, NOT VALIDATED.**
Built 2026-12-08. Every claim is **VERIFIED / ASSUMED / UNKNOWN**.

Operational document: `PHASE8_ALERT_RULES.md` v1.0.0. Machine-readable twin:
`rules_config.json` v1.0.0. Both SHA-256'd in `data/freeze.sha256`.

---

## 1. Preconditions — 15/15 blocking checks pass

`scripts/p8_preconditions.py` → `data/preconditions.json`.

| artifact | result |
|---|---|
| registry v3.0.0 with `water_class` | 22 CORE tokens, chip `BEL_001_001`, all `MAIN_BASIN` |
| Phase 5 baseline `FREEZE.json` | 7 artifacts, **0 changed** |
| Phase 5 contract D5 | `['A recovery/relapse monitoring', 'B absolute state tracking']` |
| Phase 5 regime results | `changepoint_model.json` present |
| Phase 4 batch effect + context dependence | both present |
| Phase 7 plan v1.0.0 + Amendment 1 | hashes match (`07799c62…`, `8a905db4…`) |
| **no probe** | Phase 7 is blocked at preconditions, so every rule is index-only — which the brief requires |
| Phase 5 10 m absolute layer | present |

*Two of these failed on my first pass because my own check was wrong: a sidecar
parser took the last field instead of the filename, and the 10 m layer was looked
for under `phase6/` when it is a Phase 5 artifact. Fixed, not worked around.*

## 2. What was built

| component | file | state |
|---|---|---|
| decision engine (pure, no I/O, no model) | `alert_rules.py` | 20 unit tests pass |
| observation builder (10 m layer + frozen drift) | `scripts/p8_build_observations.py` | 186 scenes |
| calibration, replay, sensitivity, bias stress | `scripts/p8_calibrate.py` | run |
| unit tests | `scripts/p8_tests.py` | **20/20 pass** |
| rules document + config | `PHASE8_ALERT_RULES.md`, `rules_config.json` | frozen |

## 3. Observation model — and a correction that mattered

186 development-window scenes (2017-01-14 … 2024-09-19). **The held-out period is
excluded by assertion** — everything from 2024-10-01 is not read; genuine
validation is Phase 10.

Intervals are **block bootstraps over 160 m blocks inside the core** (B=500), not
binomials on pixels, because the 7 790 core pixels are spatially autocorrelated
(Phase 5 measured a token design effect of 13.43). Effective sample size is the
**median 30 core blocks**, and the median interval width is **0.072**.

### 3.1 The drift bank had to be corrected

First attempt used *every* accepted scene in the trailing window as the bank. That
made the bank denser, the kNN-5 neighbours closer, and the drift **systematically
lower** — max **0.339** against Phase 5's 0.597, correlation 0.849. The frozen
0.40 threshold would then never fire, because it was calibrated on the
baseline-only bank.

**Fix: the bank is the frozen Phase 5 baseline population (73 scenes), whatever
season the scored scene is in.** Result:

```
n overlap 73   corr 1.0   max |diff| 0.0   p8 max 0.597   p5 max 0.597
```

**VERIFIED — the Phase 8 drift now reproduces the frozen Phase 5 series exactly**,
and extends to 168 more scenes. This is the kind of error that silently destroys a
calibration, and it was caught by checking against the artifact rather than
trusting the re-implementation.

## 4. Calibration — and the fragile part

Otsu on the baseline-fitting period only, block-bootstrapped over 8 season-year
blocks (B=2000):

| threshold | value | 95% CI | frozen config |
|---|---|---|---|
| open-water cut | **0.487** | [0.312, 0.527] | 0.425 — **inside** |
| covered cut | **0.164** | [0.025, 0.310] | 0.101 — **inside** |

The frozen values sit inside both intervals, so the two derivations agree within
their uncertainty. Kept at 0.425/0.101 for consistency with the frozen artifacts.

**Hysteresis margin 0.05 is measured, not chosen:** one token moves the lake-level
share by 4.5 pp (Phase 5), so a change below one token's leverage is
indistinguishable from sampling.

### 4.1 The thresholds are unstable — VERIFIED and important

| calibration window | open-water cut | covered cut | alerts |
|---|---|---|---|
| first 3 season-years | **0.766** | 0.100 | 5 |
| first 4 season-years | 0.613 | 0.311 | 2 |
| all 8 season-years | 0.487 | 0.164 | 3 |

**The open-water threshold moves by a factor of 1.6 depending on the calibration
window**, because Otsu on a bimodal mixture follows the mixture's proportions and
those proportions *are* the regimes. A threshold here is a property of the
calibration window plus the lake, not of the lake. This is the strongest argument
for the regime-review rule and against any automatic baseline refresh.

## 5. False-alarm budget — the owner has not set one, so three are proposed

**D5 is UNKNOWN.** Measured on the replay: **0.75 transition alerts per season**,
of which **0.13 per season were transient** (reverted within 90 days). The
0.75 is an *upper bound* on the false-alarm rate, because the baseline contains at
least two genuine regime changes that *should* alert.

| budget | value | what it requires | measured | cost |
|---|---|---|---|---|
| **1 — tight** | ≤ 1 per season | conservative profile (N=3, 30 d dwell) | 0.50/season, 0.13 transient | **misses the 2023-24 recovery** within a season — the replay ends still reporting `COVERED`. Detection delay 4–8 weeks |
| **2 — balanced** ← **recommended** | **≤ 3 per season** | balanced profile (N=2, 15 d dwell) | 0.75/season, 0.13 transient | detection delay 2–6 weeks; detects the recovery |
| **3 — loose** | ≤ 6 per season | no stricter profile needed | sensitive = **identical** to balanced (6 alerts, 1 transient) | **buys nothing**: relaxing the dwell below 15 d changes no alert on this data, so the budget only removes the only constraint |

**Recommendation: budget 2 (≤3 per season).** All three budgets are met
comfortably on the replay — even the tightest — so the budget is not what binds;
what binds is that the tight profile *fails to report a real change*. Budget 3 is
not recommended because the evidence shows a looser setting improves nothing.

**ASSUMED:** "false alarm" is operationalised as *a transition that reverts within
90 days*. That is a defensible choice for a state machine, not the only one.

## 6. Tests — 20/20 pass

`scripts/p8_tests.py`: hysteresis (enter vs exit, band behaviour, no-previous
state), persistence (single outlier, N consecutive, dwell shortfall, alternating
states), transitions (drying=CRITICAL, wetting=WARNING), missing data recorded not
dropped, long gap → `NO_DATA`, stale gap → `STALE`, monsoon silent, summer capped
at `WATCH`, `DEVIATION` season-gated, suppression blocks a sustained transition,
low confidence downgrades, determinism.

**One test found a real engine defect.** The confidence score could never demote a
value sitting *exactly* on a decision threshold: the other terms are all 1.0 and
the margin carries only a small weight, so the score stayed above the "high" cut.
The engine now **caps** confidence when the fraction is within one hysteresis
margin of a threshold (below half a margin → `low`). The test was right and the
engine was wrong.

## 7. Sensitivity

* **Persistence:** 4 / 6 / 6 alerts across conservative / balanced / sensitive.
  Sensitive adds nothing over balanced — no reason to accept its 7-day dwell.
* **Baseline size:** cuts 0.766 → 0.613 → 0.487 (§4.1). **Fragile.**
* **MEPI:** **not applicable.** The MEPI is a precision target for the predictor
  comparison; it appears in no rule. A sweep would be theatre, so none is
  reported. This is stated rather than substituted with a fake number.

## 8. Bias stress

| shift | alerts | transitions differing |
|---|---|---|
| −0.05 | 3 | 1 |
| 0.00 | 6 | — |
| +0.05 | **4** | 0 |

**VERIFIED — a positive bias suppressed two transitions and created none.** A
positive bias makes the lake look wetter, so it **delays or hides drying** — the
direction that matters. **My prior expectation was wrong**: I expected spurious
RECOVERYs and there were none, so the expectation is recorded as corrected.

**Low power:** with 6 unbiased alerts the direction is informative and the
magnitude is not.

## 9. Seasonal behaviour — measured, not assumed

| season | n | median gap | p90 gap | max gap | rules |
|---|---|---|---|---|---|
| baseline | 90 | 5 d | 40 d | 295 d | full |
| summer | 83 | 5 d | 25 d | 295 d | capped at WATCH, flagged |
| monsoon | 13 | **40 d** | **364 d** | **995 d** | state only, no alerts |

**VERIFIED — the monsoon is effectively unobservable.** Against a winter-only
bank, monsoon drift reaches **0.882** versus a baseline-season maximum of 0.597,
so `DEVIATION` would fire almost continuously. Suppressing it is a calibration
decision, not a claim that nothing happens then.

## 10. What is missing, and what would change the answer

1. **False-alarm budget (D5) — UNKNOWN.** Budget 2 is recommended above; the owner
   must set it. Every rule records which budget it was chosen under.
2. **MEPI (D6) — ASSUMED 0.05, unconfirmed.** It does not enter the rules, but it
   decides whether the system is useful. One stakeholder.
3. **Recipients and response window (D7) — UNKNOWN.** No escalation path exists,
   so an alert currently has nowhere to go.
4. **Baseline-review approver — UNKNOWN.** `R-31` names a human step with no human
   named.
5. **Rainfall suppression (S-03) — not implemented.** No rainfall record in this
   project. Declared in the rules rather than omitted.
6. **Ground truth.** Every threshold rests on index-derived fractions with no
   validation against a water mask. Absolute fractions remain **UNCALIBRATED**.
7. **The held-out period is untested.** Phase 10.
8. **Reference-imagery licensing** (carried from Phase 7) — unresolved, and it
   owns any future human label.

## 11. Register

| # | item | label |
|---|---|---|
| B1 | Engine implements B primary, A as transitions, drift secondary | **VERIFIED** (tests) |
| B2 | Runs with no probe; all probe fields null | **VERIFIED** |
| B3 | Drift reproduces the Phase 5 frozen series exactly | **VERIFIED** (corr 1.0, max diff 0.0) |
| B4 | Thresholds 0.425/0.101 inside the re-derived intervals | **VERIFIED** |
| B5 | Thresholds unstable to the calibration window (×1.6) | **VERIFIED** |
| B6 | Replay: 0.75 alerts/season, 0.13 transient/season | **VERIFIED**, **OPTIMISTIC** |
| B7 | Conservative profile misses the 2023-24 recovery | **VERIFIED** on the fitting window |
| B8 | Positive index bias suppresses drying alerts | **VERIFIED**, low power |
| B9 | Monsoon unobservable, alerts suppressed | **VERIFIED** |
| B10 | Confidence could not demote on-threshold values | **VERIFIED defect**, fixed |
| B11 | Thresholds are the right cuts | **ASSUMED** |
| B12 | Zone floors, R-20 floor, "false alarm = reverts within 90 d" | **ASSUMED** |
| B13 | False-alarm budget / MEPI / recipients / approver | **UNKNOWN** |
| B14 | Performance on the held-out period | **UNKNOWN** — Phase 10 |

## 12. Verdict

> **READY FOR PHASE 9, NOT VALIDATED.**

The rules are explicit, explainable, tunable, versioned and honest about their
uncertainty. They run **without the probe**, as required, because the primary mode
is absolute state tracking. They are exercised by 20 unit tests including every
edge case the brief names, they reproduce the frozen Phase 5 drift exactly, and
they are calibrated on the baseline-fitting period alone with block-aware
intervals.

They are **not validated**: no threshold has been checked against a water mask,
the replay is optimistic by construction, the held-out period is untouched, and
the three decisions that would let the rules bind — false-alarm budget, MEPI,
recipients — are unset.

**Do before Phase 9 signs off:**

1. **Set the false-alarm budget.** Recommendation: **≤3 per season** (§5).
2. **Confirm or revise the MEPI**, and with it whether the accuracy target is
   achievable at all.
3. **Name the recipients and the baseline-review approver.** An alert with no
   recipient and no reviewer is a log line, not a warning system.
4. **Treat every threshold as provisional** until Phase 10 runs, and re-derive
   them on every baseline change rather than carrying them forward.

**Do NOT add rainfall suppression, ground-truth calibration or probe integration
without a documented version bump.** After Phase 10 starts, any rule change
requires a recorded amendment that voids the prior results.