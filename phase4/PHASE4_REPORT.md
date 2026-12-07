# PHASE 4 REPORT — TerraMind embedding store

**Status: COMPLETE. Verdict: READY FOR PHASE 5, WITH ONE REQUIRED CHANGE — see §9.**
Built 2026-12-07. Recipe v2.2.0. Model `terramind_v1_base` (S2L2A, 12 bands,
224×224, frozen, 87.3 M params).

Claims are labelled **VERIFIED** (evidence shown), **ASSUMED**, or **UNKNOWN**.

---

## 1. Summary

| | |
|---|---|
| Chips embedded | **1488** (204 ACCEPT_BASELINE scenes + 44 ACCEPT_ALERT, × 6 chips) |
| Layers stored | **5** (primary) and **11** (legacy default / most stable) |
| Tokens per chip | 196 (14×14, 160 m each) |
| Dimensions | 768 |
| dtype | float32 |
| Store size | **1.80 GB** |
| Wall time | **47.6 s** for all 1488 chips, **0 failures** |
| Batch size | 32 (peak VRAM 0.77 GB of 6 GB) |
| Tests | **83 pass** (32 + 16 + 15 + 20) |

Preconditions were checked first and are met: `PHASE3_REPORT.md` exists with
verdict *feasible with changes*; one offset rule (v2.2.0) is recorded on all 1488
chips; the observation table has QC per chip; the registry token map and
ownership rule are present. Preprocessing uses `tm_preprocess.py` only — the
legacy `/10000` path in `inference_sentinel2.py` is not imported anywhere.

---

## 2. Design decisions (Task 1)

### 2.1 Layer choice

Model output is a list of **12** tensors, each `(batch, 196, 768)`. The legacy
code kept `output[-1]`. Compared layer 11 (final) against layers 5 and 8.

Probe sample: 57 chips, 49 unique dates, 2017–2026, split by **date** (25 train
dates / 24 test dates) so no date leaks into the test side. Token labels from
spectral indices on the chip itself: water 4124, vegetation 4108.

| layer | probe acc | probe AUC | temporal stability | n pairs |
|---|---|---|---|---|
| **5** | **0.8792** | **0.9500** | 0.9186 | 30 |
| 8 | 0.8627 | 0.9304 | 0.9053 | 30 |
| 11 (final) | 0.8599 | 0.9310 | **0.9501** | 30 |

Stability = mean cosine between the same ground at two dates ≤ 30 days apart.

**Decision: store TWO layers, 5 and 11.**

- Layer 5 has the best surface-type separation (AUC 0.9500 vs 0.9310) and good
  stability.
- Layer 11 (the legacy choice) is the most temporally stable (0.9501 vs 0.9186)
  but separates surface types worse.
- The brief says not to assume the final layer is best for *change* detection.
  Which of separation or stability matters more for drift detection is **UNKNOWN**,
  and storage allows both (0.90 GB each layer in float32), so both are stored and
  Phase 5 can decide empirically rather than by assertion.

**Caveat (ASSUMED):** the probe labels are index-derived (NDWI > 0.10 & NDVI < 0.20
→ water; NDVI > 0.30 & NDWI < 0.05 → vegetation), not hand-labelled. They are a
proxy for surface type, and one spot-check row shows the proxy mislabelling a
uniform blue patch as vegetation (§6.5).

### 2.2 Precision

| | |
|---|---|
| token cosine, float32 vs float16 | mean **0.99999998**, min **0.99999995** |
| max absolute component difference | 0.015625 |
| max relative norm drift | 2.2 × 10⁻⁴ |

**Decision: store float32.** The float16 loss is negligible, so float16 would
have been acceptable — but at 0.90 GB per layer the saving is not worth removing
a source of doubt from baseline-grade data that will later be differenced.

### 2.3 Context dependence

The observational test **failed for a reason worth recording**. Same-chip
clear/cloudy pairs do not exist in useful form: cloudy scenes were REJECTed in
Phase 3 and never chipped, and the only usable pairs are six months apart
(2019-03-25 vs 2018-09-06), so the cosine change is dominated by real seasonal
change. The correlation from that test (r = −0.35) is **not interpretable** and
is not used.

Replaced with a **controlled perturbation** on the real model: paste a 640 m
synthetic cloud (DN 5500 ≈ 0.55 reflectance) into a clear chip at increasing
offset from the lake, re-embed, and compare lake INTERIOR tokens.

| patch distance from lake token | mean cosine | n |
|---|---|---|
| overlapping | **0.1789** | 612 |
| < 200 m | **0.9843** | 624 |
| 200–500 m | 0.9966 | 756 |
| 500–1000 m | 0.9978 | 648 |
| 1–2 km | 0.9979 | 48 |

r(distance, cosine) = **+0.53**.

**Interpretation (VERIFIED):** context dependence is real but **local**.
A cloud within 200 m of a lake token moves it by ~1.6 %; beyond 500 m the effect
is ≤ 0.3 %. A cloud actually covering a token destroys it (cos 0.18), which is
expected and is what the Phase 3 QC already rejects scenes for.

**No mitigation applied.** Per the brief, the numbers come first. Recommended
mitigation, for Phase 5 to adopt explicitly: flag or exclude scoring tokens with
an obscured pixel within 200 m, or equivalently require clear conditions in the
lake's immediate neighbourhood, not just the envelope-average `scl_obscured`.
The existing ACCEPT_BASELINE rule (obscured ≤ 0.10 over the envelope) already
bounds this, but it is an average and does not guarantee it locally.

### 2.4 Edge effects

The Phase 2 grid is **non-overlapping** (`overlap = False` for all 6 chips,
verified in the registry), so no ground is embedded twice and the ownership rule
is moot — the "same ground from two chips" test cannot be run by construction.

Measured instead: are border tokens less stable than centre tokens?

| | mean token cosine |
|---|---|
| border (outer ring) | 0.9253 |
| centre (rows/cols 3–10) | 0.9131 |

Over 30 date-pairs, delta **+0.0122**, and border is *lower* in only 11/30 pairs.
**Conclusion: no meaningful edge effect.** There is no case for re-weighting the
ownership rule toward central tokens.

### 2.5 Storage estimate

1488 chips × (196×768 + 768 + 196) floats ≈ **0.90 GB per layer** in float32,
0.45 GB in float16. Two layers in float32 = **1.80 GB actual**, well under the
5 GB gate, so no approval was required.

---

## 3. Embedding job (Task 2)

- Model loaded **once**; 1488 chips in batches of 32.
- Batch size chosen **empirically** (`--bench`), by actually running candidates:

  | batch | peak VRAM |
  |---|---|
  | 1 | 0.38 GB |
  | 8 | 0.54 GB |
  | 16 | 0.71 GB |
  | **32** | **0.77 GB** |

  All candidates fit; 32 is the largest tried and is used. OOM handling halves
  the batch and continues rather than crashing (not exercised — peak was 0.77 GB).
- `torch.inference_mode()`, no gradients.
- **ACCEPT_BASELINE and ACCEPT_ALERT only.** 439 REJECT scenes were never
  chipped in Phase 3 and are not embedded; they remain in the scene inventory
  with their reason codes.
- Resumable and idempotent: rows already recorded in `progress.json` are skipped;
  progress is written atomically (temp + rename) after each segment; failures are
  logged with a reason. Run in segments of 400 rows (4 segments).
- Run time 47.6 s total — far under the 30-minute gate, so no approval needed.

---

## 4. Store and lineage (Task 3)

**Format: memory-mapped `.npy` arrays + Parquet metadata. Not Zarr.**

Justification, for a 6 GB RAM machine:
- 0.90 GB per layer — small enough that the issue is random access, not chunking.
- `numpy.memmap` is standard library. Zarr is **not installed**, and the phase
  rules require asking before installing; a format needing no new dependency is
  the better call. Parquet/pyarrow is already a Phase 3 dependency.
- The store is readable without this code: `np.load(..., mmap_mode="r")` and any
  Parquet reader. Nothing is locked behind a library.

```
phase4/store/
  manifest.json        format version, layers, model + recipe lineage
  metadata.parquet     one row per (lake_id, chip_id, datetime)
  progress.json        per-row completion (resumability)
  tokens_L5.npy        (1488, 196, 768) float32, memory-mappable
  pooled_L5.npy        (1488, 768) float32
  norms_L5.npy         (1488, 196) float32  -- L2 norm BEFORE normalization
  ... same for L11
```

`norms` is stored so L2 normalization can be undone exactly; normalized tokens
are computed on read rather than stored, since they are a pure function of the
two arrays above (`store.denormalize()` round-trips to < 1e-4).

**Metadata per row (Task 3b):** scene_id, qc_status, season, processing_baseline,
satellite (2A/2B/2C), relative_orbit (19, constant), sun_elevation,
offset_applied, offset_status, boa_offset_rule, recipe_version, model_id,
checkpoint key hash, terratorch/torch/numpy versions, device, dtype,
layer_index, git commit, created_utc, plus the chip checksum and source path.

**Read API (Task 3c):**

| call | answer |
|---|---|
| `for_chip(lake_id, chip_id)` | all embeddings for one chip, ordered by date |
| `tokens_for_subzone(sub_zone, lake_id, start, end, layer, classes)` | tokens in a sub-zone and date range, with their metadata |
| `filter(**columns)` | metadata filtering on any column |
| `tokens(rows, layer, normalize=True)` / `denormalize(...)` | token arrays |
| `stale_check()` | flags rows whose recipe version, model id, checkpoint hash or layer no longer match the current code |

---

## 5. Validation (Task 4)

### 5.1 Reproducibility — re-embedding 20 random chips

| layer | max abs diff | cos mean | cos min | bit-identical |
|---|---|---|---|---|
| 5 | 9.3 × 10⁻⁵ | 1.00000000 | 0.99999970 | no |
| 11 | 3.6 × 10⁻² | 1.00000000 | 0.99999976 | no |

**This is not non-determinism.** Embedding one full batch of 32 twice gives
**bit-identical** output on both layers. The difference comes from **batch
composition**: the store was built in batches of 32, the re-run used one batch of
20, and the kernels reduce in a different order. Cosine ≥ 0.9999997 and the
largest single component moves by 0.036 on layer 11, whose components are large.

Consequence, stated plainly: **embeddings are reproducible for a fixed batch
composition, and reproducible to ~1e-7 cosine across compositions.** Any future
re-embedding should use the same batch size (32) if bit-exact comparability
matters.

### 5.2 Device consistency — CPU vs GPU, 5 chips

| layer | cos mean | cos min | max abs diff |
|---|---|---|---|
| 5 | 1.00000000 | 0.99999976 | 4.2 × 10⁻⁵ |
| 11 | 1.00000000 | 0.99999976 | 1.2 × 10⁻³ |

CPU and GPU are interchangeable at this precision.

### 5.3 Integrity

| check | layer 5 | layer 11 |
|---|---|---|
| shape | (1488, 196, 768) | (1488, 196, 768) |
| NaN / Inf | none / none | none / none |
| zero-norm tokens | 0 | 0 |
| stored norms vs recomputed | max err **0.00e+00** | max err **0.00e+00** |
| token norm p1 / p50 / p99 | 63.2 / 71.3 / 89.3 | 23.5 / 24.2 / 24.6 |
| outlier rows (> 8 MAD) | 11 | 0 |

The 11 layer-5 outlier rows are listed in `data/validation.json` for inspection;
they are concentrated in chips whose median token norm departs from the
population, consistent with heavily vegetated or partly obscured scenes.

### 5.4 Batch-effect audit — **this is the important one**

23 868 lake INTERIOR tokens from baseline-quality chips (4 chips), PCA to 50
components (81.5 % of variance).

Raw R² across factors is **not** a fair comparison — a factor with 14 levels
scores higher than one with 3 by construction. Each factor is therefore compared
against a label-shuffled null with the *same* level count, and ranked by excess:

| factor | levels | R² | null | **excess** |
|---|---|---|---|---|
| **year** | 10 | 0.0677 | 0.0004 | **+0.0673** |
| **processing_baseline** | 14 | 0.0666 | 0.0005 | **+0.0660** |
| chip_id | 4 | 0.0502 | 0.0001 | +0.0500 |
| **surface (MNDWI/NDVI)** | 3 | 0.0408 | 0.0001 | **+0.0407** |
| season | 3 | 0.0145 | 0.0001 | +0.0145 |
| sun_elevation | — | 0.0112 | 0.0000 | +0.0111 |
| satellite | 3 | 0.0072 | 0.0001 | +0.0072 |

Predictability from the same 50 PCs (3-fold CV):

| target | CV accuracy | majority-class chance |
|---|---|---|
| surface | **0.780** | 0.416 |
| satellite | **0.671** | 0.480 |
| processing_baseline | 0.283 | 0.152 |

**Stated without softening: non-surface factors explain at least as much variance
as surface type.** `year` (+0.067) and `processing_baseline` (+0.066) both exceed
`surface` (+0.041), and `satellite` is recoverable from the embeddings well above
chance (0.671 vs 0.480).

**But the picture is confounded, and I will not over-read it.** The four chips
with INTERIOR tokens are fixed ground locations observed for nine years, so:

- `year` and `processing_baseline` are nearly collinear (baseline increases with
  time), and Bellandur/Varthur genuinely changed over 2017–2026 (desilting,
  hyacinth). The "year" variance is at least partly **real surface change**, not
  sensor drift.
- The PCA figure (`figures/batch_effect_pca.png`) shows this: the *surface*
  colouring gives the cleanest structure — water on one wing, vegetation on the
  other — and the *year* colouring reproduces the same structure, because the
  mix of surface types changed over time.
- `chip_id` (0.050) is location, and is confounded with lake.

**What cannot be separated with this data (UNKNOWN):** how much of the year and
baseline variance is sensor/processing drift versus genuine multi-year change.
Four chips is not enough to distinguish them.

### 5.5 Spot visual check

10 random lake tokens, each shown as its 16×16 px RGB footprint with the three
nearest neighbours across dates of the same chip:
`figures/spot_check_neighbours.png`.

- Nearest-neighbour surface agreement **80 % (24/30)**.
- Neighbour cosines **0.84–0.98**, and the neighbours are visually the same ground
  at nearby dates.
- One query is mislabelled by the index-based surface proxy (a uniform blue patch
  called vegetation) while its neighbours are the same patch at cos 0.96 — the
  embedding is right and the label proxy is wrong.

---

## 6. Tests

| suite | tests |
|---|---|
| TerraMind preprocessing | 32 |
| Phase 2 registry | 16 |
| Phase 3 offset rule | 15 |
| **Phase 4 store + stale check** | **20** |
| **total** | **83 — all pass** |

Phase 4 tests (20) cover multi-layer rows, partial-layer staleness and: metadata round-trip, exact token read-back, date-sorted
`for_chip`, column filtering, unit-norm after read, denormalize round-trip,
stored-norm equality, progress/resume, create-refuses-to-clobber, stale detection
for old recipe / missing layer / current rows, sub-zone token selection, and the
memory-mappable layout.

---

## 7. What was NOT done (deliberately)

- **No baselines, drift scores or thresholds.** Those are Phase 5.
- **No context mitigation applied**, per the brief — the numbers are in §2.3 for
  you to decide on.
- **No legacy code changed.** Everything here is new modules under `phase4/`.
- float16 storage was measured but not used.

---

## 8. ASSUMED / UNKNOWN register

| # | item | label |
|---|---|---|
| A1 | Surface-class probe labels are index-derived, not hand-labelled; one spot-check row is mislabelled | **ASSUMED** |
| A2 | "Near-identical dates" operationalised as same chip ≤ 30 days apart | **ASSUMED** |
| A3 | The synthetic cloud (DN 5500, flat across bands) is a plausible stand-in for real cloud | **ASSUMED** |
| A4 | Relative orbit is constant at 19 for tile 43PGQ (Phase 3 finding, carried through) | **VERIFIED** |
| U1 | **Which layer (5 or 11) is better for change detection** — both stored, unresolved | **UNKNOWN** |
| U2 | **How much of the year/baseline variance is sensor drift vs real lake change** — 4 chips cannot separate them | **UNKNOWN** |
| U3 | Batch-effect audit covers only the 4 chips that contain INTERIOR tokens (BEL_001_000, BEL_001_001, VAR_000_001, VAR_000_002) | **LIMITATION** |
| U4 | Embeddings are bit-exact only for a fixed batch composition; across compositions they agree to ~1e-7 cosine | **VERIFIED** |
| U5 | No rainfall/turbidity covariate was joined (carried from Phase 3) | **UNKNOWN** |

---

## 9. Verdict

> **READY FOR PHASE 5, WITH ONE REQUIRED CHANGE.**

**Why ready:** the store is complete, verified and reproducible. 1488/1488 chips
embedded with zero failures in 47.6 s; no NaN/Inf; stored norms exactly match the
pre-normalization tokens; CPU and GPU agree to 1e-7; same-batch output is
bit-identical; the read API and stale check are unit-tested; and the spot check
confirms that nearest neighbours in embedding space are the same ground across
dates.

**The required change:** the batch-effect audit found that **year and processing
baseline explain more variance than surface type**, and that satellite is
recoverable from the embeddings at 0.671 vs 0.480 chance. Whether this is drift
or real change is UNKNOWN, but for a system whose whole purpose is detecting
*change*, an acquisition-era component of this size cannot be left uncontrolled.

**Proposed correction, for Phase 5 to adopt explicitly (not implemented here):**

1. **Primary:** restrict baseline comparisons to within-year (and within-satellite
   where possible) so the year/baseline component cancels. This is the least
   assumption-laden fix.
2. **Secondary:** regress out the per-year and per-processing-baseline token mean
   before any drift score, and record the removed component so it stays auditable.
3. **Diagnostic:** include year, processing baseline and satellite as covariates
   in Phase 5's drift model and report their coefficients. If they dominate, the
   alert logic is measuring the sensor, not the lake.
4. **Data:** obtain more chips with INTERIOR tokens (only 4 of 6 qualify) so U2
   can actually be resolved rather than left as a caveat.

The context-dependence result (§2.3) also implies a Phase 5 constraint: tokens
within ~200 m of an obscured pixel move by ~1.6 %, so either flag them or require
local (not envelope-average) clear conditions.

---

## 10. Evidence index

| file | content |
|---|---|
| `data/design_decisions.json` | all Task 1 numbers |
| `data/batch_bench.json` | batch-size probe |
| `data/context_dependence_controlled.csv` | per-token perturbation results |
| `data/context_dependence.csv` | the confounded observational attempt (kept, not used) |
| `data/validation.json` | Task 4 numbers |
| `data/spot_check_neighbours.csv` | the 30 neighbour pairs |
| `figures/batch_effect_pca.png` | PCA coloured by each factor |
| `figures/spot_check_neighbours.png` | query vs nearest neighbours |
| `store/manifest.json` | format + lineage |
| `store/metadata.parquet` | per-row lineage |