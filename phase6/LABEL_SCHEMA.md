# PHASE 6 — LABEL SCHEMA v1.0.0

Written 2026-12-07. Companion documents: `LABELLING_GUIDE.md` (the annotator-facing
guide, v1.0.0) and `ANNOTATOR_INSTRUCTIONS.md` (what an annotator actually does).

Every claim is labelled **VERIFIED** (evidence shown), **ASSUMED**, or **UNKNOWN**.

---

## 1. The target: class FRACTIONS per token, not one hard class

A token is a 160 m × 160 m footprint = 16 × 16 pixels at 10 m. Most lake tokens
are mixtures, so a hard label destroys information that the mixture *is* the
measurement. Each token is labelled with five fractions that **sum to 1**:

| # | component | definition |
|---|---|---|
| 1 | `open_water` | water surface, clear or turbid, no visible floating material |
| 2 | `floating_mat` | dense floating vegetation, rooted or free-floating (hyacinth, water lettuce, dense duckweed) |
| 3 | `algal_bloom` | floating algal scum / surface bloom, not a rooted mat |
| 4 | `emergent_shore_veg` | emergent or terrestrial vegetation rooted at the margin (reeds, grass, shrubs, trees) |
| 5 | `bare_built_other` | bare soil, dry bed, built surfaces, floating debris, boats, and anything else |

**Change from the brief's proposed list: none.** The five components stand. But
two things the brief asked about are deliberately **moved out of the fractions
and into per-token attributes** (§3), because evidence below shows they are not
fraction-like: they cut *across* classes rather than partitioning the token.

**Fractions, not areas.** The annotator estimates the *share* of the footprint,
not an area in m². The footprint is fixed at 160 m, so a fraction maps to area
trivially, and asking for a fraction avoids an arithmetic error mode.

## 2. The derived hard label, and how "mixed" is handled

For convenience:

```
dominant = argmax(fractions)          if max(fractions) >= 0.5
         = "mixed"                    otherwise
```

**How `mixed` is handled in evaluation — stated now, before any model exists:**

1. `mixed` is a **result**, not a failure. Tokens below 0.5 are genuinely
   ambiguous ground, so they are never re-forced into a class by relabelling
   or by re-cutting the threshold.
2. Hard-label accuracy is reported **on non-mixed tokens only**, and the
   **mixed share is always reported next to it**. A model that improves accuracy
   by pushing tokens into `mixed` is visible immediately; a model evaluated on
   non-mixed tokens while the mixed share silently grows is not.
3. The primary metric is on the **fractions** — mean absolute error per
   component, plus the Jensen–Shannon divergence between predicted and human
   fraction vectors. Fraction metrics use every token, mixed or not.
4. The 0.5 cut is **ASSUMED**. It is a reporting convention, and it is the single
   largest source of label instability in the pseudo-label experiment (§4), which
   is why the fraction metrics are primary.

## 3. Per-token attributes — NOT fractions

These describe the token without partitioning it. All are optional at the
annotator's discretion, and `unknown` is always a legal value.

| attribute | values | why it is not a fraction |
|---|---|---|
| `mat_type` | `hyacinth` / `algae` / `duckweed` / `mixed` / `unknown` / `NA` | qualifies the `floating_mat` + `algal_bloom` fractions; the two cannot be told apart from spectra (§4), so asking the human is the only route, and the answer applies to the floating-vegetation share only |
| `turbidity` | `clear` / `turbid` / `unknown` / `NA` | a property of the `open_water` fraction, not a separate cover type |
| `artifact` | `none` / `haze` / `cloud_edge` / `shadow` / `glint` / `other` / `unknown` | a quality flag on the observation. Glint is expected to be almost always `none` here (§5) |
| `water_present` | `yes` / `no` / `uncertain` | a binary that survives even when the fractions are too uncertain to give |
| `confidence` | `high` / `medium` / `low` | the annotator's own confidence, recorded rather than inferred |
| `cannot_determine` | `true` / `false` | the escape hatch. A sheet with this set needs no fractions |

## 4. What the evidence says about separability — and what it forces

All numbers below are computed on the **58,528 owned lake tokens**
(INTERIOR + SHORELINE, both lakes), from
`phase6/data/pseudolabels_all.parquet`. Script:
`scripts/p6_pseudolabels.py`.

### 4.1 Per-class stability under ±10 % threshold perturbation — **VERIFIED**

| pseudo-label class | n (lake tokens) | **share whose dominant class flips** |
|---|---|---|
| `algal_bloom` | 3 915 | **53.9 %** |
| `mixed` | 7 657 | **53.8 %** |
| `bare_built_other` | 4 990 | 22.1 % |
| `open_water` | 5 906 | 8.8 % |
| `emergent_shore_veg` | 30 958 | 7.1 % |
| **`floating_mat`** | **5 102** | **5.9 %** |

**This is the central finding of Phase 6 so far.** Two consequences:

1. **`floating_mat` is the *most* stable pseudo-label class, not the least.**
   I expected the opposite — that the rare, spectrally confusable mat would be
   the fragile one. It is not: it is more stable than open water.
2. **`algal_bloom` is not a usable pseudo-label class.** More than half of its
   tokens change class under a ±10 % threshold move. Bloom is defined by
   `FAI > 0` with `NDVI ∈ [0.2, 0.4]` — a *band between two thresholds*, which is
   inherently less stable than the tails. Turbid water, submerged vegetation and
   thin surface films all push FAI above zero without any algae being present.

**Decision:** `algal_bloom` is **retained in the human schema** (an annotator
looking at high-resolution imagery may genuinely see a bloom) but **excluded from
the derived pseudo-label training volume** — its pseudo-labelled tokens are moved
to the uncertain file. `mixed` is likewise a reporting convention, not a class.

### 4.2 `floating_mat` vs `emergent_shore_veg` are NOT spectrally separable — **VERIFIED**

The pseudo-label separates them by **position only**, using the JRC permanent-water
core (`core_overlap ≥ 0.05`):

| | `floating_mat` tokens | `emergent_shore_veg` tokens |
|---|---|---|
| mean `f_veg_dense` (the spectral input) | **0.8781** | **0.8537** |
| median `core_overlap` | **0.902** | **0.000** |

The spectral inputs are the same to within 3 %; the separation is entirely
positional. Both are `NDVI > 0.4` with `MNDWI < 0`, and no combination of the
three indices available distinguishes a hyacinth mat floating on water from a
reed bed rooted beside it.

**This is why the guide must lean on position, context and high-resolution
imagery — not on colour alone — and why the annotator sees a *context crop*
wider than the token** (Task 3c).

**14.0 % of lake tokens straddle the boundary** (`0 < core_overlap < 0.95`,
n = 8 184, including 2 648 tokens pseudo-labelled `floating_mat`). For those the
positional rule is arbitrary, and they are a named stratum in the sample frame.

### 4.3 The dominance threshold is the largest single instability — **VERIFIED**

Ranked dominant-class flip shares across all 16 perturbations:

| perturbation | flip share |
|---|---|
| `dominant_min` ±10 % (0.45 / 0.55) | **9.79 % / 8.46 %** |
| `ndvi_mat` ±10 % (0.36 / 0.44) | 7.53 % / 7.14 % |
| `ndvi_low` ±10 % (0.18 / 0.22) | 6.98 % / 5.94 % |
| `ndvi_mat` ±0.02 absolute | 3.90 % / 3.73 % |
| `mndwi_water` ±0.02 absolute | 0.63 % / 0.52 % |
| `mndwi_veg` ±0.02 absolute | 0.04 % / 0.03 % |
| `fai_bloom` ±0.002 absolute | 0.01 % / 0.01 % |

**An arbitrary reporting convention moves more labels than any physical
threshold.** A ±10 % relative move on the three thresholds sitting at exactly 0.0
is a mathematical no-op, which is why those rows barely move — the absolute
perturbations carry that test instead.

**Overall: 25.2 % of all tokens (73 365 of 291 648) are UNCERTAIN** and are kept
in a separate file, never in training volume.

### 4.4 Class balance, and which classes are rare — **VERIFIED**

| class | all lake tokens | confident lake tokens |
|---|---|---|
| `emergent_shore_veg` | 30 958 (52.9 %) | 28 770 (59.7 %) |
| `mixed` | 7 657 (13.1 %) | 3 540 (7.3 %) |
| `open_water` | 5 906 (10.1 %) | 5 389 (11.2 %) |
| **`floating_mat`** | **5 102 (8.7 %)** | **4 803 (10.0 %)** |
| `bare_built_other` | 4 990 (8.5 %) | 3 886 (8.1 %) |
| **`algal_bloom`** | **3 915 (6.7 %)** | **1 804 (3.7 %)** |

The brief predicted "mat and bloom will probably be rare". **VERIFIED for bloom
(6.7 %, and it halves to 3.7 % once the confidence filter is applied — the filter
hurts bloom three times harder than any other class). NOT true for mat (8.7 %),
which is mid-pack and stable.** The dominant class by a wide margin is
`emergent_shore_veg`, and §4.2 explains why: a large part of the "lake" token
set is margin, and the registry's INTERIOR class is known to include land.

## 5. Glint is geometrically excluded here — **VERIFIED**

Computed for every lake token as the angle between the view direction and the
specular reflection of the sun beam off a horizontal surface:

| statistic | value |
|---|---|
| minimum | **26.66°** |
| median | 36.53° |
| maximum | 47.39° |
| share below 20° | **0.00 %** |
| share below 30° | 27.0 % |

Specular sun glint requires the view to be within a few degrees of the reflected
beam. The minimum separation over the entire archive is **26.7°**, so **no
baseline lake token is in glint geometry**, which is why `glint_flag` is `False`
for every scene. Glint is therefore **not** a confuser class for this tile,
orbit and overpass time, and the guide tells annotators to expect `none`.

**ASSUMED:** this holds for water with realistic surface roughness. Weak
off-specular glint within a 26° separation is possible in principle and is not
excluded by this calculation; it is simply far less likely than at 0–10°.

## 6. What the guide cannot cover — stated up front

1. **Submerged vegetation.** Macrophytes below the surface are not visible at
   10 m; they read as water. Nothing in this schema labels them.
2. **Sub-pixel floating material.** A mat under 10 m across is a fraction of one
   pixel. It cannot be counted, only inferred, and the annotator cannot see it in
   the Sentinel-2 chips.
3. **Thin surface films.** Oil, surfactant or very thin algal films change
   reflectance slightly and are below the noise floor of these indices.
4. **Water depth, dissolved load, and eutrophication state.** Not observable from
   the surface-at-reflectance signal.
5. **Anything on a day with no Sentinel-2 acquisition.** The label is tied to one
   date; a 5-day gap between the chip and the reference imagery is allowed (§7 of
   the guide) and hyacinth cover can change inside it.
6. **Whether an "annotator" is right in an absolute sense.** Agreement between
   annotators measures reproducibility, not truth. If both use the same
   misconception, they agree and are both wrong. This schema has no external
   validation.

## 7. Version and status of this schema

| field | value |
|---|---|
| version | **1.0.0** |
| status | **draft, pre-annotation.** No human label exists yet |
| validity | **UNKNOWN** until Task 5 measures inter-annotator agreement |
| revision trigger | kappa < 0.60 on any class, or > 20 % of sheets using `cannot_determine` |
| guide version this schema ships with | `LABELLING_GUIDE.md` v1.0.0 |

The two decision rules above (bloom out of pseudo-label training; `mixed` never
re-forced) are **frozen now**, before any human label is collected, so they
cannot be adjusted to flatter a later result.
