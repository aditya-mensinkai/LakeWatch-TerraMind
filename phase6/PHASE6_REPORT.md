# PHASE 6 REPORT — labelling assets for a lake water-state model

**Status: PARTIAL, BY DESIGN.** Tasks 1, 2, 3 and 6 are complete; Tasks 5 and 7's
measurement halves cannot run because **no human label exists yet**. Per the
brief: *"If human labels do not yet exist, finish Tasks 1-3 and 6 (as a plan),
stop, and tell me exactly what the annotators need to do."* The handover is
`ANNOTATOR_INSTRUCTIONS.md`.

**Verdict: NOT ENOUGH LABELS TO PROCEED TO PHASE 7.** Nothing has been labelled.
The kit, the schema, the split and the QC machinery are ready and frozen; what is
missing is 419 human labels.

Built 2026-12-07. Every claim is **VERIFIED / ASSUMED / UNKNOWN**.

---

## 1. Preconditions

`scripts/p6_preconditions.py` → `data/preconditions.json`. **18 blocking checks,
all pass.** Evidence highlights:

| check | result |
|---|---|
| registry v3.0.0, token map with class + sub_zone + water_class | 1 176 tokens; owned INTERIOR 117 |
| embedding store, both layers | 2 × 895.9 MB, `layer_index` `5,11` |
| **no stale embeddings** | **1488 stored chips checked, 0 stale** |
| observation table | 1488 rows, 248 scenes, 6 chips, recipe v2.2.0 |
| Phase 5 `FREEZE.json` hashes | 7 artefacts, all verify |

**Two documented gaps, neither blocking:**

1. `PHASE5_REPORT.md` records `Status: COMPLETE` with a verdict paragraph and a
   listed change set (§13), but **never uses the literal word "ready"** that the
   precondition asks for. Treated as satisfied in substance; flagged as a literal
   gap.
2. `phase4/store/manifest.json` still has **no `registry_version`** — Phase 5's
   own proposal asked for it and it was not done. Embeddings are per-token and
   class-independent, so labelling is unaffected.

**A correction to Phase 5, found here — VERIFIED.** Phase 5 registered view angle
as *"UNTESTABLE — `relative_orbit` is constant"*. The conclusion survives but the
reason was wrong. `phase3/data/relative_orbit_and_view_angles.json` holds view
incidence angles for **217 of 929 scenes**, spanning **7.112°–7.430°** — a range
of **0.318°**. The factor is not missing from the project, only from the store
metadata, and it has no usable variation. Same verdict, better evidence.

---

## 2. Task 1 — schema and guide

`LABEL_SCHEMA.md` v1.0.0 and `LABELLING_GUIDE.md` v1.0.0.

**The target is class FRACTIONS per token**, summing to 1, over five components:
`open_water`, `floating_mat`, `algal_bloom`, `emergent_shore_veg`,
`bare_built_other`. **The brief's proposed list stands unchanged.** What changed
is that `mat_type`, `turbidity`, `artifact`, `water_present`, `confidence` and
`cannot_determine` were moved **out of the fractions and into per-token
attributes**, because they cut across classes rather than partitioning the token.

**Derived hard label:** `dominant` if max fraction ≥ 0.5, else `mixed`. `mixed` is
a result, never re-forced; hard-label accuracy is reported on non-mixed tokens
**with the mixed share printed beside it**; the primary metrics are on the
fractions. The 0.5 cut is **ASSUMED**, and §3.3 shows it is the single largest
source of label instability.

### 2.1 Everything the guide needed evidence for, and got

Three findings reshaped the guide. All are **VERIFIED**, from
`data/pseudolabels_all.parquet`, 58 528 owned lake tokens:

**(a) `floating_mat` is the *most* stable pseudo-label class — not the least.**

| class | n | share flipping dominant class under ±10 % thresholds |
|---|---|---|
| `algal_bloom` | 3 915 | **53.9 %** |
| `mixed` | 7 657 | 53.8 % |
| `bare_built_other` | 4 990 | 22.1 % |
| `open_water` | 5 906 | 8.8 % |
| `emergent_shore_veg` | 30 958 | 7.1 % |
| **`floating_mat`** | **5 102** | **5.9 %** |

I expected the rare, spectrally confusable mat to be the fragile class. It is the
opposite. **`algal_bloom` is not a usable pseudo-label class** — over half its
tokens move — so it is retained in the *human* schema but excluded from
pseudo-label training volume. Turbid water, submerged vegetation and thin films
all push FAI above zero with no algae present.

**(b) `floating_mat` and `emergent_shore_veg` are NOT spectrally separable.** The
pseudo-label splits them by **position only** (JRC core `core_overlap ≥ 0.05`):
mean `f_veg_dense` 0.8781 vs 0.8537 — the same spectral input to within 3 % —
while median `core_overlap` is 0.902 vs 0.000. **This is why the kit shows a
480 m context crop and not just the token.** 14.0 % of lake tokens straddle the
boundary and are a named stratum.

**(c) Glint is geometrically excluded here.** Angle between the view direction
and the specular reflection of the sun beam: **min 26.66°**, median 36.53°, max
47.39°, **0.00 % below 20°**. Specular glint needs a few degrees. This is why
`glint_flag` is never `True`, and the guide tells annotators to expect `none`.
**ASSUMED:** weak off-specular glint within 26° is not formally excluded.

### 2.2 What the guide cannot cover — stated, not buried

Submerged vegetation; sub-pixel floating material (<10 m); thin surface films;
water depth and dissolved load; anything on a day with no acquisition; and
**whether an annotator is right in any absolute sense.** Agreement measures
reproducibility, not truth: if the guide teaches a shared misconception both
annotators will agree and both will be wrong.

---

## 3. Task 2 — spectral pseudo-labels (training volume only)

`scripts/p6_pseudolabels.py`, 1 488 chips in **61 s**.

**Wavelengths read from STAC metadata, not remembered** — as the brief requires.
From `phase3/data/inventory_raw.json`, `assets[*]["eo:bands"]`:

| band | common name | centre λ | FWHM | GSD | scale | offset |
|---|---|---|---|---|---|---|
| B03 | green | 560.0 nm | 45.0 | 10 m | 0.0001 | −0.1 |
| B04 | red | **665.0 nm** | 38.0 | 10 m | 0.0001 | −0.1 |
| B08 | nir | **842.0 nm** | 145.0 | 10 m | 0.0001 | −0.1 |
| B11 | swir16 | **1610.0 nm** | 143.0 | 20 m | 0.0001 | −0.1 |

`FAI = NIR − [RED + (SWIR1 − RED) × (842−665)/(1610−665)]`, interpolation factor
**0.187302**.

**Phase 3 offset rule applied, and stated as such.** The chips on disk are
already harmonised by recipe v2.2.0 (`offset_applied`: 1 464 absent, 24 present),
so the script divides by 1e4 and verifies the rule rather than re-deriving it.

**Outputs:** 291 648 token rows; fractions sum to 1 with max error **0.00e+00**;
**25.2 % (73 365) UNCERTAIN** and kept in a separate file, never in training
volume. A dominance bookkeeping self-check recomputes the hard label from the
named fractions and disagrees on **0 tokens**.

### 3.1 The circularity risk, stated plainly

> **These labels ARE the indices.** A model trained on them can only learn to
> reproduce MNDWI/NDVI/FAI. They exist for training volume and as a
> stratification guide. They are **never** evidence that TerraMind adds value,
> and **never** the test set. They are stored in files separate from any human
> label file and are never merged with them.

A ±10 % relative threshold move is a mathematical **no-op** for the three
thresholds sitting at exactly 0.0 (`mndwi_water`, `mndwi_veg`, `fai_bloom`), so
absolute perturbations carry that test — stated rather than silently reported as
"no sensitivity".

### 3.2 One check that mattered: the 2021 `bare_built_other` share spike

`bare_built_other` jumps from ~5 % to ~24 % in 2021, and Phase 5 had found
anomalous processing-baseline 5.00 items interleaved in Dec 2020 / Dec 2021. Tested
directly — the shift is **not** a single-PB artifact:

| year | PB | `bare_built_other` share |
|---|---|---|
| 2020 | 2.14 | 5.4 % |
| 2021 | 2.14 | **19.5 %** |
| 2021 | 3.00 | **29.4 %** |
| 2021 | 5.00 | **22.6 %** |

Same processing baseline, different year, three-fold different share: **VERIFIED
that it is not the processing baseline.** *What the 2021 surface actually was is
**UNKNOWN** — which is precisely what the human labels are for.*

### 3.3 Class balance — and a prediction the evidence contradicts

| class | all lake tokens | confident lake tokens |
|---|---|---|
| `emergent_shore_veg` | 30 958 (52.9 %) | 28 770 (59.7 %) |
| `mixed` | 7 657 (13.1 %) | 3 540 (7.3 %) |
| `open_water` | 5 906 (10.1 %) | 5 389 (11.2 %) |
| **`floating_mat`** | **5 102 (8.7 %)** | **4 803 (10.0 %)** |
| `bare_built_other` | 4 990 (8.5 %) | 3 886 (8.1 %) |
| **`algal_bloom`** | **3 915 (6.7 %)** | **1 804 (3.7 %)** |

The brief predicted "mat and bloom will probably be rare". **VERIFIED for bloom**
— 6.7 %, and it *halves* to 3.7 % once the confidence filter is applied, a loss
three times heavier than any other class. **Not true for mat** (8.7 %, mid-pack,
and the most stable class). The dominant class by a wide margin is
`emergent_shore_veg`, for the reason in §2.1(b): much of the "lake" token set is
margin.

**A third platform appears in the archive: Sentinel-2C, 156 chips** (2A 618,
2B 714). Not in Phase 4/5's satellite tests and worth watching in Phase 7.

---

## 4. Task 3 — the labelling kit

`scripts/p6_build_kit.py` → `kit/`.

### 4.1 Sample frame and weights

419 token observations, seed 20261207, from a 58 528-token universe:

| arm | n | purpose |
|---|---|---|
| SRS, whole Bellandur universe | 100 | **unbiased** prevalence and pseudo-label error |
| stratified by class (and MAIN_BASIN for shore veg) | 199 | rare-class enrichment |
| hard-case oversample | 60 | pseudo-label-uncertain, water/land boundary, turbidity |
| **Varthur transfer arm** | 60 | transfer test, never mixed with Bellandur |

**Inclusion weights are stored per row** (`inclusion_weight` = stratum universe ÷
n drawn). **The enrichment arms must be down-weighted when reconstructing
prevalence**, or rare classes are massively over-represented — documented in
`data/kit_summary.json` and repeated in the report so it cannot be missed.

Two of the five planned hard-case risk types were **empty and are reported rather
than silently dropped**: `hard:bright` (blue > 0.20 never occurs) and
`hard:glint` (glint is geometrically excluded, §2.1(c)). Populated: boundary
5 952, uncertain 6 760, turbid 107.

Sampling is capped at **6 per (chip, date)**; achieved 301 distinct clusters,
median 1 token per cluster.

### 4.2 Sample size — and the design effect that decides it

Tokens within one (chip, date) are strongly correlated: **ICC = 0.279**, mean
cluster size 59.

| design effect | value |
|---|---|
| if you sampled **whole chip-dates** | 1 + (59.0−1)(0.279) = **17.19** |
| **this frame** (cap 6, mean 1.39/cluster) | **1.11** |

**The per-cluster cap is doing the real work: without it the frame would need
15× as many tokens.** Reporting the universe's cluster size would have
over-stated the requirement by an order of magnitude; reporting only the naive
binomial would have under-stated it.

| target on `floating_mat` (prevalence ~0.10) | naive n | **design-adjusted n** |
|---|---|---|
| ±0.10 absolute at 95 % | 35 | **39** |
| ±0.05 absolute at 95 % | 139 | **154** |
| ±0.03 absolute at 95 % | 385 | **427** |

A class with ~40 of 300 tokens gives p = 0.133, Wilson 95 % CI [0.099, 0.176],
width 0.077 — inflating by √1.11 gives an effective width of **0.081**.

**Recommended: the 419 built.** **Minimum useful: 250, with ≥75 double-labelled.**
For ±0.03 on mat, ~600 tokens are needed and the frame must be extended **before**
labelling starts, because the split is frozen.

### 4.3 What the annotator receives

* one PNG per token, **true colour + false colour (NIR-Red-Green) side by side**,
  a 480 m context crop with the **160 m token outlined in yellow**;
* `labelling_kit.gpkg` layer `kit_tokens` — the 419 footprints;
* `kit_manifest.csv` with per-token Google Maps / Bing / Esri reference links,
  blank `ref_image_date`, and stratum provenance;
* `LABELLING_SHEET_TEMPLATE.csv`;
* **nothing pseudo-labelled and no model output**, by design (§3d of the brief).

**A defect caught by opening the images, not by reading logs.** The first build
wrote 419 images and reported success, but the token box used the **row** offset
for the x coordinate, putting it off-canvas at negative x for most tokens: a
pixel count found **0 yellow pixels in any image**, and the kit would have been
unusable. Fixed, and a **self-check now counts outline pixels in 40 images and
asserts** — the log line `outline self-check on 40 images: PASS` is the evidence.

`gap_days` and `LOW_CONFIDENCE` (>60 days) are computed **at validation time**,
because the reference-image date is only known once an annotator records it.
Stated in the guide rather than silently assumed.

---

## 5. Task 4 — AI weak labels

**SKIPPED.** The brief marks it optional and says to skip unless requested. No
`ai_weak` label has been produced, and none can be: the brief forbids using them
as a test set, and there is no human label to measure them against.

---

## 6. Task 5 — QC and ledger

`scripts/p6_validate_and_agree.py` implements 5a–5d and the Task 3f agreement
script. **No human sheet has been returned, so no human number exists.** The
machinery is proven instead, on **synthetic** sheets written to a temporary
directory *outside the repository* and deleted afterwards, so no synthetic label
can ever be mistaken for a human one:

```
=== 5a  validation problems ===
  - invalid kit_id: ['TOK9999']
  - fractions not summing to 1 (tol 0.01): 22 rows, worst 0.700
  Cohen's kappa on dominant class: 1.000  (n=95)
  accuracy by pseudo_uncertain: {'False': 0.971, 'True': 0.767}
SELF-TEST OK
```

Both deliberately injected defects were caught, kappa computed on the 95
double-labelled tokens, the confusion matrix produced, and the pseudo-label error
split by `pseudo_uncertain` came out as it should (0.971 confident vs 0.767
uncertain). **VERIFIED that the QC path works; the human numbers remain UNKNOWN.**

Ledger (5d) records annotator, date, guide version and a **SHA-256 per sheet**.
Revision rule frozen in advance: **kappa < 0.60 on any class, or
`cannot_determine` above 20 %, triggers a guide revision and a relabel subset.**

---

## 7. Task 6 — splits, frozen before any label exists

`scripts/p6_splits.py` → `data/split_assignment.csv`,
`data/split_manifest.json` (sha256 `a0907ccae245d2c8`).

**Rule.** Unit = `kit_id`. **Primary block = DATE**: a season-year (Oct–Feb) for
baseline-season dates, a calendar month otherwise. Blocks are ordered
chronologically and assigned alternately VALIDATION / TEST / VALIDATION … so no
split is a single era. **Any block touching the Phase 5 held-out window
(2024-10-01 … 2026-11-30) is forced to TEST** (Task 6b) — 5 blocks:
`SY2024-25`, `M2025-04`, `SY2025-26`, `M2026-04`, `M2026-06`. **Varthur is a
separate TRANSFER split** and is never mixed with Bellandur (Task 6c).

**Why not random tokens:** tokens from the same day and adjacent tokens are
strongly correlated (ICC 0.279 within chip-date), so a random split leaks.

**Chip-level blocking is NOT achievable and is stated rather than fudged:** all 22
CORE tokens and the entire 0.775 km² water core lie in `BEL_001_001`, so a
chip-level split would put the whole water core on one side. The chip mix is
reported instead.

| split | tokens | chip mix |
|---|---|---|
| **VALIDATION** | 127 | BEL_001_000 45, BEL_001_001 82 |
| **TEST** | 232 | BEL_001_000 81, BEL_001_001 151 |
| **TRANSFER** | 60 | VAR_000_001 53, VAR_000_002 7 |

Class counts per split (pseudo-label proxy — the real mix will differ):

| class | VALIDATION | TEST |
|---|---|---|
| `open_water` | 24 | 48 |
| `floating_mat` | **21** | 41 |
| `algal_bloom` | **22** | 28 |
| `emergent_shore_veg` | 32 | 71 |
| `bare_built_other` | 21 | 30 |

**Invariants verified, with output:**

```
(lake, block) pairs straddling VALIDATION and TEST: 0 (must be 0)
chip-dates straddling VALIDATION and TEST: 0 (must be 0)
Varthur splits: {'TRANSFER'} (must be {'TRANSFER'})
Bellandur splits: {'VALIDATION', 'TEST'} (must be VALIDATION/TEST only)
```

An earlier version of this check asserted "no block spans two splits" and
**failed on 27 blocks** — correctly, but for the wrong reason: a date block
legitimately holds Bellandur (VALIDATION/TEST) and Varthur (TRANSFER) tokens at
once, because the lake is a separate axis. The invariant was restated per lake.
Recorded because a check that fails for the wrong reason is as misleading as one
that passes for the wrong reason.

---

## 8. Task 7 — what is still missing

1. **419 human labels. Nothing else blocks Phase 7.**
2. **The first annotator-agreement number** — the schema's validity is
   **UNKNOWN** until it exists. `LABEL_SCHEMA.md` declares itself draft,
   pre-annotation, revision-triggered at kappa < 0.60.
3. **Pseudo-label error rates against human labels** — the answer key exists, the
   comparison code exists, the human side does not.
4. **A second annotator.** 95 tokens need two independent people.
5. **Reference-imagery dates.** The kit supplies links; the annotator supplies
   the dates, and only then can `gap_days` / `LOW_CONFIDENCE` be assigned.
6. **Surveyed channel polygons for NE_INFLOW / S_OUTLET** (inherited from Phase 5
   §7) and **the extra water-core chips Phase 4 §9.4 asked for.**
7. **`registry_version` in the Phase 4 store manifest** — still absent.

### Register

| # | item | label |
|---|---|---|
| G1 | 18/18 blocking preconditions pass | **VERIFIED** |
| G2 | View incidence angle spans 0.318° (Phase 5 F9 reason corrected) | **VERIFIED** |
| G3 | `floating_mat` is the most stable pseudo-label class (5.9 % flips) | **VERIFIED** |
| G4 | `algal_bloom` is not a usable pseudo-label class (53.9 % flips) | **VERIFIED** |
| G5 | Mat vs shore vegetation are spectrally indistinguishable | **VERIFIED** |
| G6 | Glint is geometrically excluded (min 26.66° off specular) | **VERIFIED** |
| G7 | Dominance threshold is the largest label instability (±10 % → 9.79 % flips) | **VERIFIED** |
| G8 | The 2021 `bare_built_other` shift is not a processing-baseline artifact | **VERIFIED** |
| G9 | What the 2021 surface actually was | **UNKNOWN** — needs human labels |
| G10 | Design effect 1.11 for this frame vs 17.19 if clustered | **VERIFIED** |
| G11 | The kit images carry the token outline | **VERIFIED** (self-check, after a shipped defect) |
| G12 | Split invariants hold | **VERIFIED** |
| G13 | Inter-annotator agreement | **UNKNOWN** — no labels |
| G14 | Pseudo-label error rate against humans | **UNKNOWN** — no labels |
| G15 | The 0.5 dominance cut, the 60-day gap limit, the 5 thresholds | **ASSUMED** |
| G16 | Chip-level blocking is impossible for this lake | **VERIFIED** (one water-core chip) |

---

## 9. Evidence index

| path | contents |
|---|---|
| `LABEL_SCHEMA.md` | the five fractions, the derived hard label, the attribute set, separability evidence |
| `LABELLING_GUIDE.md` | annotator-facing guide v1.0.0: per-class visual definitions, 3 worked examples each, edge cases, merge recommendations, coverage limits |
| `ANNOTATOR_INSTRUCTIONS.md` | the handover: exactly what an annotator does |
| `data/preconditions.json` | 18 checks with evidence |
| `data/pseudolabels_all.parquet` | 291 648 token rows, all classes and risk flags |
| `data/pseudolabels_confident.parquet` / `_uncertain.parquet` | the 25.2 % split |
| `data/pseudolabel_sensitivity.csv` | flip share per threshold perturbation |
| `data/pseudolabel_summary.json` | thresholds, balance, circularity statement |
| `data/sample_frame.parquet` | **the answer key** — 419 sampled tokens WITH pseudo-labels |
| `kit/kit_manifest.csv` | annotator-facing worklist, **no pseudo-labels** |
| `kit/labelling_kit.gpkg` | 419 footprints, layer `kit_tokens` |
| `kit/LABELLING_SHEET_TEMPLATE.csv` | the answer sheet |
| `kit/images/TOK*.png` | 419 kit images, 8.1 MB |
| `data/split_assignment.csv`, `data/split_manifest.json` | the frozen split |
| `data/kit_summary.json` | sampling design, weights, design effect, sample size |

Scripts: `p6_preconditions.py`, `p6_pseudolabels.py`, `p6_build_kit.py`,
`p6_splits.py`, `p6_validate_and_agree.py` (Tasks 3f + 5a–5d, with `--selftest`).

---

## 10. Verdict

> **NOT ENOUGH LABELS TO PROCEED TO PHASE 7.**

The labelling assets are complete and frozen: schema v1.0.0, guide v1.0.0,
291 648 pseudo-labelled tokens with a 25.2 % uncertain set held out of training,
a 419-token kit with weights and a measured design effect, a frozen
date-blocked split with verified invariants, and QC machinery proven on synthetic
data. **What is missing is the labels themselves, and only the labels.**

**Do first, in order:**

1. **Recruit two annotators** and have them read `LABELLING_GUIDE.md` fully.
2. **Label the 419 tokens**, with the 95 double-labelled tokens done
   independently and without discussion.
3. **Return the sheets** for validation and the first agreement measurement. If
   kappa < 0.60 on any class, expect a guide revision and a relabel subset.
4. **Then** Phase 7 can start on VALIDATION, leaving TEST untouched until the end.

**If ±0.03 precision on the mat class is required, decide now** — that needs ~600
tokens and the sample frame must be extended before labelling begins.
