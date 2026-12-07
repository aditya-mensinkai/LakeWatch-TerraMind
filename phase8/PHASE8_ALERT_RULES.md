# PHASE 8 — ALERT RULES v1.0.0 (Bellandur)

**Written 2026-12-08. Frozen and SHA-256'd before any backtest.** The
machine-readable twin is `rules_config.json` (same version). Read this document
if you are a person; read the JSON if you are a machine. They must agree, and the
freeze hash covers both.

Claims are **VERIFIED** (evidence shown), **ASSUMED**, or **UNKNOWN**.

---

## 1. What this system does, in one paragraph

Every clear Sentinel-2 acquisition, it looks at the **permanent-water core** of
Bellandur (0.775 km², the part of the lake that is water in most years) and asks
**how much of it is open water**. It reports a state — open water, mixed, or
covered by vegetation-like material — and raises an alert when that state
**changes and stays changed**. It also watches a second, independent signal
(embedding drift) for changes the water fraction cannot explain. If it cannot see
the lake, it says so rather than staying quiet.

**The system never names hyacinth.** The state is called `COVERED` and means
*vegetation-like cover*. Telling hyacinth apart from dry bed, emergent vegetation
or an algal scum is not validated, and a rule must not imply it has been.

## 2. Decisions recorded

| # | decision | value | status |
|---|---|---|---|
| D1 | Primary mode | **B — absolute state tracking** | given by owner |
| D2 | Recovery/relapse | derived as **state transitions** of the absolute state | given by owner |
| D3 | Embedding drift | **secondary** "unexplained change" signal, never a primary trigger | given by owner |
| D4 | Pilot | **Bellandur only**; Varthur and Hussain Sagar out of scope | given by owner |
| D5 | False-alarm budget | **UNKNOWN** — no stakeholder value supplied. Three options proposed in `PHASE8_REPORT.md` §5, with their trade-offs. The engine ships on **budget B (≤3 alerts/season)** and every rule records which budget it was chosen under | **proposed, not set** |
| D6 | MEPI (open-water fraction) | **0.05** | **ASSUMED, unconfirmed** — it does not enter the alert logic (see §7), but it is the precision target for the predictor comparison |
| D7 | Recipients and response window | **UNKNOWN** | not set |

**D6 is worth being blunt about:** the MEPI does **not** appear in any rule below.
It is a precision target for comparing predictors, not a threshold the alert logic
uses. A "MEPI sensitivity analysis" on these rules would be theatre, so none is
reported. What *does* depend on the MEPI is whether the alert system is accurate
enough to be useful — that is Phase 7's question, and it is unanswered.

## 3. Observation model

Per scene, per zone. All fields with an interval carry one from a **block
bootstrap over 160 m blocks inside the core** (B=500), not a binomial on pixels,
because the 7 790 core pixels are spatially autocorrelated: Phase 5 measured a
token design effect of 13.43, so a naive interval would be ~13× too narrow.

| field | unit | interval? | source |
|---|---|---|---|
| `core_open_water_frac` | fraction of core 10 m pixels with `MNDWI>0 & NDVI<0.2` | **yes**, 95% block bootstrap | 10 m pixel layer |
| `core_veg_like_frac` | fraction with `NDVI>0.4 & MNDWI<0` | yes | same |
| `n_clear_px` | clear pixels inside the core | no | same |
| `drift_mean` / `drift_p90` / `drift_above_share` | frozen Phase 5 scorer, layer 5, 22 CORE tokens | no | embedding store |
| `scl_obscured`, `blue_med`, `red_med` | quality | no | Phase 3 table + 10 m layer |
| `season`, `data_age` | flag | — | observation table |

**Effective sample size for the interval: the number of 160 m blocks in the core
— a median of 30 — not the number of pixels.** Median interval width on the
development window: **0.072** in fraction units.

> **Absolute fractions are UNCALIBRATED.** They are index-derived. `MNDWI > 0`
> over turbid water biases the open-water fraction **upward**, and the bias is
> unmeasured until human labels exist. Every rule that uses an absolute fraction
> prints this caveat in its evidence block.

### 3.1 Main basin vs lake

`MAIN_BASIN` and the lake use the same CORE scoring set, because all 22 CORE
tokens lie in `MAIN_BASIN` (Phase 6 verification). There is no separate lake-wide
scoring set that is not the main basin, and the rules say so rather than inventing
one.

### 3.2 Probe plug-in — null until Phase 7 delivers

```json
"probe": {"open_water": null, "floating_veg": null, "abstain": null}
```

The interface: a validated probe would write `probe_open_water` per scene and
`probe_abstain` when it declines. **Replacement rule:** a probe may take over a
primary output only after Phase 7 returns a **"TerraMind adds value"** decision
with a paired confidence interval that excludes zero on the primary endpoint, and
only via a **version bump** (§9). Otherwise it **complements**: it is reported
beside the index value, and any disagreement between the two raises `DEVIATION`
rather than silently overriding. *Phase 7 is blocked, so every probe field is
null and every rule below is index-only.*

### 3.3 Inflow and outlet monitors

`NE_INFLOW` (4 tokens) and `S_OUTLET` (3 tokens) are too small for token-based
alerts — one 160 m token spans the whole channel — so they are measured on **10 m
pixels** inside the zone polygons.

| property | value |
|---|---|
| geometry | union of registry tokens per zone ∩ envelope (**PROVISIONAL**) |
| index | MNDWI and NDVI at 10 m |
| minimum clear pixels | **200** (of ~3 100) |
| if too few clear pixels | report `NO_DATA` for that zone; **never** a token fraction |
| floor for R-20 | open-water fraction < 0.20 |

> **The zones read as vegetation in every baseline season-year** — water-like
> fraction ≤ 0.167, and 0.000 in all but 2017-18 (Phase 5 Task 5). Either the
> channels are genuinely vegetated or dry, or the token-union geometry is
> misplaced. **UNKNOWN.** The 0.20 floor is therefore **ASSUMED**, and R-20 is
> `WATCH` rather than `WARNING` for that reason.

## 4. States

| state | meaning | wetness |
|---|---|---|
| `OPEN_WATER_DOMINANT` | core is mostly open water | 3 |
| `MIXED` | water and vegetation-like cover both substantial | 2 |
| `COVERED` | core is mostly vegetation-like cover | 1 |
| `UNCERTAIN` | observation exists but cannot support a call | 0 |
| `NO_DATA` | no usable observation | 0 |

### 4.1 Thresholds, with intervals

Derived by Otsu on the **baseline-fitting period only** (90 baseline-season
scenes), block-bootstrapped over 8 season-year blocks, B=2000:

| threshold | value | 95% CI |
|---|---|---|
| open-water cut | **0.487** | [0.312, 0.527] |
| covered cut | **0.164** | [0.025, 0.310] |

The frozen config uses **0.425 / 0.101** (Phase 5's Otsu on the same layer). Both
lie **inside** the intervals, so the two derivations agree within their
uncertainty. They are kept at 0.425/0.101 for consistency with the frozen Phase 5
artifacts.

**Hysteresis margin 0.05**, justified by measurement, not taste: one token moves
the lake-level share by **4.5 percentage points** (Phase 5), so a change smaller
than one token's leverage cannot be distinguished from the sampling of the
scoring set.

| state | enter | exit |
|---|---|---|
| `OPEN_WATER_DOMINANT` | ≥ 0.425 | stays while ≥ 0.375 |
| `COVERED` | ≤ 0.101 | stays while ≤ 0.151 |
| else `MIXED` | | |

> **The cuts being the RIGHT cuts is ASSUMED.** No ground-truth water mask exists.
> They are derived, reproducible, and unstable to the calibration window (§7).

## 5. Persistence, and the delay/false-alarm trade-off

A single observation never changes the state. A candidate must be seen **N times
in a row**, and those observations must span at least **`min_dwell_days`**, so a
burst of same-week acquisitions cannot promote a state.

| profile | N | min dwell | alerts over the replay | transient | sustained | final state at 2024-02 |
|---|---|---|---|---|---|---|
| conservative | 3 | 30 d | 4 (0.50/season) | 1 | 3 | **COVERED** |
| **balanced** (default) | 2 | 15 d | 6 (0.75/season) | 1 | 5 | OPEN_WATER_DOMINANT |
| sensitive | 1 | 7 d | 6 (0.75/season) | 1 | 5 | OPEN_WATER_DOMINANT |

**VERIFIED, and it is the reason the default is `balanced`:** the conservative
profile **fails to register the 2023-24 partial recovery** by the end of the
fitting window — it is still reporting `COVERED` when the data has moved to
`OPEN_WATER_DOMINANT`. The sensitive profile buys nothing over balanced on this
data (identical counts), so there is no reason to accept its shorter dwell.

**Detection delay vs gaps.** Acquisition gaps are median **5 days** in the
baseline season (p90 **40 d**). With N=2 and a 15-day dwell, a real change is
typically reported after **one to three usable acquisitions**, i.e. roughly
**2–6 weeks**. The conservative profile's 30-day dwell pushes that to **4–8 weeks**
and, per the replay, can miss a change that reverses inside a single season.

## 6. Rule table

Severity: `NO_ALERT` < `WATCH` < `WARNING` < `CRITICAL`, plus the statuses
`NO_DATA`, `STALE`, `PENDING`.

| ID | name | inputs | threshold | persistence | severity | what it prints | expected rate | suppressed by |
|---|---|---|---|---|---|---|---|---|
| **R-01** | STATE_UPDATE | open-water frac | §4.1 | — | NO_ALERT | frac + interval, n_clear_px, confidence, state | n/a (informational) | — |
| **R-10** | **RELAPSE** | frac, state | wetness decreases | profile N + dwell | **CRITICAL** | from→to state, frac before/after + interval, n obs, days spanned, drift at transition | 0.75/season over the replay (see §7) | S-01…S-07 |
| **R-11** | **RECOVERY** | frac, state | wetness increases | profile N + dwell | **WARNING** | as R-10 | as R-10 | S-01…S-07 |
| **R-12** | **DEVIATION** | drift_mean, state | drift > **0.40** (band 0.302–0.491) | single obs, state unchanged | **WATCH** | drift, threshold + band, state, satellite, processing baseline | 2 of 64 baseline scenes exceeded 0.40 | S-01…S-07 + season gate |
| **R-20** | ZONE_WATER_LOSS | zone frac, n clear px | < 0.20 | 2 consecutive | **WATCH** | zone, frac, n clear px, floor | **UNKNOWN** (floor is ASSUMED) | S-01…S-07 |
| **R-30** | NO_DATA / STALE | last usable date | > 45 d = STALE; > 90 d = NO_DATA | — | status | days since usable, thresholds, reason last rejected | monsoon by construction | — |
| **R-31** | REGIME_REVIEW | state, baseline regime | state outside the baseline envelope for a full season-year | 1 season-year | **WATCH** | state, season-year, baseline states, days in new state | n/a — a review request | — |

Every alert carries: rule ID, severity, date, evidence block, confidence label,
and the suppression rules that fired. **An alert is never emitted without its
evidence.**

## 7. What the replay says — and why it is OPTIMISTIC

Replayed on the **baseline-fitting period only** (90 scenes, 2017-10 … 2024-02),
thresholds calibrated on the same data. **This is not a validation.**

**VERIFIED — 6 transition alerts over 8 season-years, 0.75 per season, of which
1 was transient** (the state reverted within 90 days) and 5 were sustained. Plus
**2 DEVIATION** alerts.

**The 0.75/season is an upper bound on the false-alarm rate, not an estimate of
it:** the baseline contains at least two genuine regime changes (the 2019-20
collapse and the 2023-24 partial return), which *should* alert. The honest
false-alarm proxy is the **transient** count: **1 in 8 season-years ≈ 0.13 per
season.**

The held-out period and the dated Phase 0 events were **not** replayed. Genuine
validation is Phase 10.

### 7.1 The fragile part — stated plainly

| calibration window | open-water cut | covered cut | alerts |
|---|---|---|---|
| first 3 season-years | **0.766** | 0.100 | 5 |
| first 4 season-years | 0.613 | 0.311 | 2 |
| all 8 season-years | 0.487 | 0.164 | 3 |

**VERIFIED — the open-water threshold swings from 0.766 to 0.487 depending on
which season-years the calibration window contains.** That is a factor of 1.6, and
it happens because Otsu on a bimodal mixture moves with the mixture's proportions,
which on this lake are the regimes themselves. Consequences, adopted:

1. The thresholds are **provisional** and are re-derived on every registry or
   calibration change — a version bump (§9).
2. **No single threshold should be read as a property of the lake.** It is a
   property of the calibration window plus the lake.
3. This is the strongest argument for `R-31` and for the baseline-review rule in
   §8: a changed regime must be *reviewed*, never silently absorbed.

### 7.2 Bias stress

Shifting the entire index layer by ±0.05:

| shift | alerts | transitions differing from unbiased |
|---|---|---|
| −0.05 | 3 | 1 |
| 0.00 | 6 | — |
| +0.05 | **4** | 0 |

**VERIFIED — a POSITIVE bias suppressed two transitions and created none.** A
positive bias makes the lake look wetter, so it **delays or hides drying** — the
direction that matters, because drying is what the system exists to catch. This
contradicts my prior expectation that it would create spurious RECOVERYs, so the
expectation is recorded as wrong. A negative bias both removed one transition and
introduced one.

**With 6 unbiased alerts this test has very little power.** The direction is
informative; the magnitude is not.

## 8. Regime changes and the baseline

Phase 5 found four regimes: R1 open water (2017-18, 2018-19), R2 transition
(2019-20), R3 covered (2020-21…2022-23), R4 partial return (2023-24). The R3→R4
boundary had P=0.99; the recovery was **PLAUSIBLE, not established** on indices
and was corroborated by the embedding layer.

**A persistent regime change must trigger a baseline REVIEW, never an automatic
baseline refresh.** Refreshing the baseline would absorb exactly the change the
system exists to flag: the lake would be declared "normally covered" and the next
collapse would be invisible.

| step | who | what |
|---|---|---|
| 1. `R-31` fires | system | a state outside the baseline envelope has persisted for a full season-year |
| 2. Review | **the project owner** (named human; currently unfilled — **UNKNOWN**) | inspect the series, decide whether this is a regime change, a sensor problem, or a real change to be alerted on |
| 3. Approve | the reviewer | a **version bump** of this document + config, recording the new baseline window and the reason |
| 4. Record | the reviewer | the new baseline must state which season-years it contains, because §7.1 shows the thresholds depend on it |

**An automated refresh is prohibited.** No code path in this engine writes a
baseline.

## 9. Freeze and versioning

Version **1.0.0**. `PHASE8_ALERT_RULES.md` and `rules_config.json` are SHA-256'd
together in `data/freeze.sha256`.

**A version bump is REQUIRED if any of these change:** any threshold in §4.1 or
the drift threshold; the default persistence profile; any suppression rule; the
scoring set (a registry version bump); a probe taking over a primary output; a
stakeholder setting or revising the false-alarm budget or the MEPI.

**After Phase 10 starts, no rule may be tuned without a recorded amendment** that
states what changed, why, and that Phase 10 results obtained before the amendment
are void.

## 10. Seasons

| season | months | behaviour | reason |
|---|---|---|---|
| **baseline** | Oct–Feb | **full rules** | the only calibrated window |
| **summer** | Mar–May | state reported; alerts capped at **WATCH** and flagged `SEASON_UNADJUSTED` | outside the baseline window |
| **monsoon** | Jun–Sep | **state reported, no alerts**; `NO_DATA`/`STALE` remain active | Phase 0 descoped it, and the measurement is unambiguous: gaps are median **40 d**, p90 **364 d**, max **995 d**, and against a winter-only bank drift reaches **0.882** vs a seasonal max of 0.597. DEVIATION would fire almost continuously |

**Suppressing alerts in the monsoon is a calibration decision, not a claim that
nothing happens in the monsoon.**

## 11. Silence is not safety

| status | trigger | what it means |
|---|---|---|
| `STALE` | > 45 d since the last usable observation | the last number you saw is old |
| `NO_DATA` | > 90 d | no usable observation at all |
| `PENDING` | confidence below medium | held, not dropped |

Measured gap distribution (development window):

| season | n scenes | median gap | p90 gap | max gap |
|---|---|---|---|---|
| baseline | 90 | **5 d** | 40 d | 295 d |
| summer | 83 | 5 d | 25 d | 295 d |
| monsoon | 13 | **40 d** | **364 d** | **995 d** |

**VERIFIED — the monsoon is effectively unobservable** and `NO_DATA` is the
correct state for whole months. A system that stayed silent there without saying
so would look like "nothing happened".

## 12. Suppression

| ID | name | condition | basis |
|---|---|---|---|
| S-01 | GLINT | glint-risk flag | Phase 5: the view is never closer than 26.66° to the specular beam, so true glint is not expected; kept for completeness |
| S-02 | TURBIDITY | red median above the turbid floor | MNDWI > 0 over turbid water biases open water **upward**; sign matters |
| S-03 | RECENT_HEAVY_RAIN | — | **NOT IMPLEMENTED: no rainfall record exists in this project.** Declared, not silently omitted |
| S-04 | THIN_CIRRUS | blue median > 0.20 | Phase 5 bright/cirrus proxy |
| S-05 | PARTIAL_CLOUD | `scl_obscured` > 0.10, or too few clear pixels | Phase 5 Task 1 rule |
| S-06 | NON_LAKE_CLOUD_CONTEXT | cloud in the chip outside the lake polygon | Phase 4 §2.3: a cloud within 200 m moves a token ~1.6% |
| S-07 | ACQUISITION_BREAK | satellite or processing baseline differs from the previous accepted observation | **cautious, not evidence-led**: Phase 5 found no detectable satellite effect (p=0.590) |
| S-08 | LOW_CONFIDENCE_HOLD | confidence below medium | downgrades one severity level, or holds as `PENDING`; **never silently drops** |

## 13. Register

| # | item | label |
|---|---|---|
| A1 | 22 CORE tokens are the scoring set, one chip, ESS ≈ 1.6 tokens / 8.1 scenes | **VERIFIED** |
| A2 | Block-bootstrap intervals, ESS = number of core blocks (median 30) | **VERIFIED** |
| A3 | Thresholds 0.425 / 0.101 lie inside the re-derived intervals | **VERIFIED** |
| A4 | The thresholds are the *right* cuts | **ASSUMED** — no ground-truth water mask |
| A5 | Thresholds are unstable to the calibration window (0.487 → 0.766) | **VERIFIED** |
| A6 | Hysteresis margin 0.05 = one token's leverage | **VERIFIED** |
| A7 | Balanced profile detects the 2023-24 recovery; conservative does not | **VERIFIED** on the fitting window |
| A8 | Replay alert rate 0.75/season; transient 0.13/season | **VERIFIED**, **OPTIMISTIC** |
| A9 | Positive index bias suppresses drying alerts | **VERIFIED** (low power, 6 alerts) |
| A10 | Monsoon unobservable; alerts suppressed there | **VERIFIED** |
| A11 | Zone floors and the 0.20 R-20 floor | **ASSUMED** |
| A12 | Rainfall suppression | **UNKNOWN / not implemented** |
| A13 | False-alarm budget, MEPI, recipients, response window | **UNKNOWN** — owner has not set them |
| A14 | Baseline-review approver | **UNKNOWN** — no person named |
| A15 | Behaviour on the held-out period | **UNKNOWN** — Phase 10 |