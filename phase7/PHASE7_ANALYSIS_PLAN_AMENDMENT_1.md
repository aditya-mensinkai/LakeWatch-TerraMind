# AMENDMENT 1 to PHASE7_ANALYSIS_PLAN.md — operative version v1.1.0

**Written 2026-12-08, before any human label exists.** Supersedes §7 of v1.0.0
(sha256 `07799c6253935b87…`). The v1.0.0 file is **left unedited** as the record
of what was pre-registered; this amendment is what is now operative, and it is
hashed separately in `data/amendment_1.sha256`. Both hashes must be quoted
together. As before: any edit after the first label returns invalidates it.

Everything in v1.0.0 that this document does not explicitly change **stands**,
including the primary endpoint (§2), the comparators (§4), the training protocol
(§5), the evaluation design (§8), and the four-outcome decision rule (§11).

---

## A1. §7 is WRONG and is replaced

**What v1.0.0 said:** the reference-imagery ceiling is one date, therefore **zero**
label-able Sentinel-2 dates in 2017-2019 and 2020-2024, therefore the block count
may be too small to answer the question.

**Why it was wrong:** `p7_reference_ceiling.py` queried the **live** Esri World
Imagery service. That service returns only the *current* mosaic by construction,
so returning one date was the only possible outcome. Esri also runs **Wayback**,
which keeps every past release of the basemap, and each release publishes a
metadata layer carrying the **capture** date, provider and resolution at a
location. **The conclusion was an artefact of the endpoint, not a property of the
data.** Corrected by `p7_wayback_dates.py` → `data/wayback_summary.json`.

### A1.1 What the Wayback sweep found

Method: the 199-release Wayback config; **22 releases sampled** (the latest one in
each half-year, 2016+), each queried over the lake bbox on **5 resolution bands**
(30 cm, 60 cm, 1.2 m, 2.4 m, 4.8 m — all finer than a 10 m Sentinel-2 pixel);
**capture dates only**, never release dates.

**VERIFIED — 27 distinct capture dates at ≤ 5 m, 24 of them 2017 or later.**
Sensors: WorldView-2, WorldView-3, GeoEye-1, Pléiades (Maxar / Vantor), at
**0.31–0.50 m**, e.g. 2017-12-10 WV03 at 0.31 m (accuracy 4.23 m).

**VERIFIED — this is a LOWER BOUND.** The sample is one release per half-year and
25 of 110 requests failed, so the true count is ≥ 27.

**VERIFIED — different resolution bands hold different dates.** From the probe,
2020_r05 layers 4–7 returned 2017-12-10 while layers 8–11 returned 2018-12-14 and
2019-02-06. Querying a single zoom level would have missed dates, which is why
several bands are queried.

### A1.2 The number that matters — and it clears the bar

Sentinel-2 dates with reference imagery, by gap, **counting distinct capture dates
as clusters**:

| regime | S2 dates available | ≤ 14 d: S2 dates | **≤ 14 d: clusters** | ≤ 30 d clusters | ≤ 60 d clusters |
|---|---|---|---|---|---|
| **2017-2019** | 70 | 12 | **4** | 4 | 5 |
| **2020-2024** | 119 | 36 | **16** | 16 | 16 |
| 2025-2026 | 59 | 19 | **4** | 4 | 4 |

**VERIFIED — 2020-2024 alone supplies 16 independent reference clusters at a
14-day gap, and 2017-2024 supplies 20.** The power simulation (§6 of v1.0.0)
needs **≥ 12 blocks**. **The reference-imagery constraint does not block Phase 7.**

**VERIFIED — 2017-2019 is thin: 4 clusters.** Any claim that needs to separate
2017-2019 from 2020-2024 rests on 4 independent reference images and must be
reported as such, not folded into a pooled number without saying so.

**ASSUMED — the clusters are genuinely independent.** Distinct capture dates at
different dates are treated as independent ground truth. Two clusters five days
apart are less independent than two a year apart, and with 16 clusters inside five
years several are within weeks of each other (2020-02-28 / 2020-02-29 are the same
day's imagery under two providers and are **one** cluster).

**UNKNOWN — whether the annotator's tool actually shows the date the catalogue
reports.** The catalogue is a machine record; the imagery a person sees may be a
different vintage. §10 of v1.0.0's proforma already requires recording the date
actually seen, and that recorded date — not this table — governs.

**Corollary, stated because it removes a false reassurance:** the earlier "15
dates" in `PHASE7_BLOCKED.md` were 15 Sentinel-2 dates sharing **one** reference
image, i.e. **one** cluster. Counting dates instead of clusters inflated the
evidence 15×.

## A2. Gap limits are tiered and tightened

60 days is too long: Bellandur's floating mats reorganise within weeks.

| tier | gap | status |
|---|---|---|
| **primary** | **≤ 14 days** | supports a headline claim |
| secondary | ≤ 30 days | reported separately, **never pooled** with the ≤14 d set |
| weak | ≤ 60 days | reported, not used for a headline number |
| reject | > 60 days | `LOW_CONFIDENCE`; Sentinel-2 panels only |

Blocks are counted **per tier**. A block qualifying only at 60 days does not count
toward the ≤14-day analysis.

## A3. Blocks are reference clusters, not Sentinel-2 dates

Adopted from review. Sentinel-2 dates that share one reference image are **one
cluster**. Two S2 dates five days apart matching the same WorldView scene carry
one piece of independent ground truth between them, however many tokens they
contribute.

**This replaces "blocks = date blocks" where the two differ.** A date block is
still the unit for splitting; the **cluster** is the unit of independence. Where a
date block contains S2 dates matched to different reference images, the block
still counts once for splitting and the clusters count for independence. Both
numbers are reported; the cluster count is the one used for power.

## A4. Label noise — added, and the result is not the expected one

`p7_power_labelnoise.py` → `data/power_labelnoise.json`,
`figures/p7_power_labelnoise.png`. 48 blocks, 359 tokens, 1000 sims × 400
bootstrap reps. `y_true` from the sample frame, resampled by block; both
predictors scored against the same noisy label.

**VERIFIED — with two unbiased predictors, label noise costs almost nothing.**
Power at the MEPI: **0.994 (η=0) → 0.979 (η=0.10)**, a loss of 0.015, where η is
the annotator-to-annotator SD of the open-water fraction and η = 0.10 is *twice*
the MEPI. **The reason is cancellation:** both predictors are scored against the
same label, so the label's error enters both errors and largely cancels in the
paired difference. This is a real and reassuring result, and it is
**conditional** — see the next paragraph.

**VERIFIED — predictor BIAS is the thing that breaks it.** Adding a +0.05 bias to
the baseline (an index rule over-calling open water, which `MNDWI > 0` plausibly
does on turbid water):

| | η=0 | η=0.02 | η=0.05 | η=0.10 |
|---|---|---|---|---|
| power, nominal dMAE 0.00 | 0.644 | 0.620 | 0.590 | **0.435** |
| power, nominal dMAE 0.02 | 0.980 | 0.980 | 0.964 | 0.881 |

**Realised MAE gains** (baseline − probe) at η=0:

| nominal dMAE | bias 0.00 | bias +0.05 |
|---|---|---|
| 0.00 | +0.0003 | **+0.0187** |
| 0.02 | +0.0098 | +0.0304 |
| 0.05 | +0.0279 | +0.0470 |

**VERIFIED — a 0.05 bias on the baseline manufactures an apparent MAE gain of
0.019 with no difference in skill at all.** Consequences, adopted now:

1. **A mean signed error (bias) is reported beside every MAE**, for every
   comparator. MAE alone conflates bias with skill, and the primary endpoint is a
   *difference* of MAEs, which a bias can create from nothing.
2. **The primary contrast is bias-corrected**: Δ is computed on MAE, and the same
   contrast is recomputed on bias-corrected error (error after removing each
   predictor's mean signed error). **If the two disagree about the sign, the
   result is reported as bias-driven and does not support a value claim.**
3. Note the bias run's `nominal dMAE 0.00` row is **not** a false-positive rate —
   the baseline genuinely has a higher MAE there. The honest null is bias 0.00.

**VERIFIED — the test is slightly liberal at the true null:** false-positive rate
**0.054–0.076** against a nominal 0.05 (Monte Carlo error ±0.007). Reported rather
than smoothed away; it does not change any decision rule, but it means a marginal
result should not be over-read.

## A5. The MEPI is an assumption and is now flagged as load-bearing

MEPI = 0.05 (a 5-point reduction in MAE on the open-water fraction) remains
**ASSUMED**, and this amendment records it as **the single assumption the whole
power calculation rests on**. **Action required, and it is not the agent's to
take: one stakeholder must confirm or revise it.** If the real requirement is
0.10, Phase 7 is comfortably powered; if it is 0.02, §6 of v1.0.0 shows the
pooled design is at roughly 0.38 power and the plan needs more blocks *before
labelling starts*. The question to put to them is framed in §A6.

## A6. Licensing — a defect introduced in Phase 6, now flagged

**VERIFIED — every reference-imagery source offered in the kit is proprietary.**
Esri World Imagery and Wayback: *"This work is licensed under the Esri Master
License Agreement"* (read from the item metadata). Google Earth/Maps: Google ToS.
Bing: Microsoft ToS. None is open, unlike the OSM (ODbL) and JRC GSW (CC BY 4.0)
data the rest of the project uses.

**`LABELLING_GUIDE.md` §7 told annotators to use Google Earth Pro "best" without
checking this.** That was a defect and it is corrected: the guide and
`ANNOTATOR_INSTRUCTIONS.md` now require recording `ref_image_source` and
`ref_image_date` for every token so the question can be applied retroactively, and
state that **whether labels derived from these sources may be published is NOT
established**. The agent is not qualified to resolve this and does not attempt to.
**Escalate before publishing any reference-derived label.**

## A7. Tiered labels — drafted, NOT applied

`PHASE7_AMENDMENT_TIERED_LABELS_DRAFT.md` remains a draft and is inert. On
these numbers it is **not needed for feasibility**: 20 clusters at a 14-day gap
exceed the 12 the design requires. It stays available if the annotator proforma
(§10 of v1.0.0) shows the catalogue dates are not what the tools actually display.

## A8. Revised verdict

| question | v1.0.0 | now |
|---|---|---|
| Are there enough reference clusters? | UNKNOWN, feared < 12 | **VERIFIED ≥ 20 for 2017-2024 at a 14-day gap** |
| Is the MEPI detectable? | likely | **yes at the pooled design**, if the MEPI is right |
| Biggest remaining risk | reference imagery | **the MEPI is unconfirmed, and the licensing question is unresolved** |
| Ready to label? | yes | **yes**, with the tighter gap tiers and the per-token source/date recording |

**Immediate action list, in order:**

1. **Get one stakeholder to confirm or revise the MEPI** (§A5). Everything else
   is downstream of this number.
2. **Escalate the reference-imagery licensing question** (§A6) before any label
   derived from those sources is published.
3. **Re-cut the kit** so each token carries its nearest catalogue capture date and
   its gap tier, and so annotators confirm the date actually displayed.
4. Then label, on the tighter tiers, recording source and date per token.

## A9. Register added by this amendment

| # | item | label |
|---|---|---|
| A1 | Wayback yields 27 distinct capture dates at ≤5 m, 24 from 2017 | **VERIFIED**, lower bound |
| A2 | 2020-2024 supplies 16 reference clusters at a 14-day gap; 2017-2024 gives 20 | **VERIFIED** |
| A3 | 2017-2019 supplies only 4 clusters | **VERIFIED** — do not pool silently |
| A4 | Different resolution bands hold different capture dates | **VERIFIED** |
| A5 | The v1.0.0 "zero label-able dates" conclusion | **REFUTED** — live-vs-archive endpoint error |
| A6 | The "15 dates" were one reference cluster | **REFUTED** — 15× overstatement |
| A7 | Label noise is nearly harmless with unbiased predictors | **VERIFIED**, conditional on symmetry |
| A8 | A 0.05 baseline bias manufactures a 0.019 apparent MAE gain | **VERIFIED** |
| A9 | Test is slightly liberal at the null (FPR 0.054–0.076) | **VERIFIED** |
| A10 | The MEPI of 0.05 | **ASSUMED** — needs a stakeholder |
| A11 | The catalogue date equals the date the annotator will see | **UNKNOWN** — proforma governs |
| A12 | Whether reference-derived labels may be published | **UNRESOLVED** — escalate |

---

## A10. ERRATA — the cited sweep was superseded by a larger one (2026-12-08)

The numbers in §A1.1 came from a **22-release sample** (110 requests, 25 failed)
that was deliberately bounded because the metadata service is slow. A larger run —
**88 releases sampled**, 440 requests, 103 failed — completed afterwards and
overwrote `data/wayback_summary.json`. The fuller result:

| | cited in §A1.1 | fuller run |
|---|---|---|
| releases sampled | 22 | **88** |
| distinct capture dates at ≤5 m | 27 | **29** |
| of which 2017+ | 24 | **24** |

**The reference-cluster table is IDENTICAL**: 4 clusters for 2017-2019, 16 for
2020-2024, 4 for 2025-2026, at both the 14-day and 30-day gaps. The two extra
capture dates fall outside the 14-day window of any Sentinel-2 date, so they add
no independent ground truth.

**The conclusion in §A1.2 stands and is better supported:** 2020-2024 alone
supplies 16 independent reference clusters at a 14-day gap, 2017-2024 supplies 20,
and the design needs at least 12. **The reference-imagery constraint does not
block Phase 7**, on a sample four times larger than the one originally cited.

Nothing else in this amendment changes. Phase 8's alert rules and Phase 9's
output layer do not depend on these figures.
