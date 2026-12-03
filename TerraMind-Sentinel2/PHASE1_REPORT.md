# PHASE 1 REPORT — Sentinel-2 / TerraMind pipeline repair & verification

Date: 2026-12-03 · Environment: Windows 11, Python 3.14.7, torch 2.14.1+cu126,
terratorch 1.2.14, rasterio 1.5.2, numpy 2.5.4, RTX 3050 6 GB (CUDA), CPU also
verified. All numbers below were produced by runs in this session; scripts are
in `scripts/`.

## 1. Baseline reproduction (Task 1) — VERIFIED

- `sample_data/River_2.tif`: 13 bands, uint16, 64 × 64 px at ~10 m (EPSG:32633),
  DN range 6–4537, mean 931, **no band descriptions and no per-band tags**.
  Scene footprint: 640 × 640 m.
- Fresh run (legacy pipeline, CUDA): patch embeddings (1, 196, 768) float32,
  pooled (1, 768).
- Comparison with `sample_outputs/River_2_embeddings.npy`:
  **max abs difference 0.0, per-token cosine 1.0, pooled cosine 1.0.**
  The legacy pipeline is fully reproducible on this machine. Device: CUDA.

## 2. The three known problems — evidence

### A. Whole-image resizing breaks token comparability — VERIFIED
- River_2 is 64 × 64 px (640 m). Resized to 224 × 224, each token covers
  640/14 ≈ **45.7 m** of ground. A 100 × 100 km Sentinel-2 tile resized to
  224 would make each token ≈ 7.1 km. Token footprints are therefore a
  function of scene size, not geography — embeddings across dates are not
  physically comparable.
- Quantitative (Task 7e, 2.56 km synthetic scene): pooled cosine between
  whole-image-resize and fixed-chip embeddings of the SAME ground: **0.983**;
  token size 183 m (resize) vs 160 m (chip). Tokens are not aligned between
  methods.

### B. Index-based band dropping is unsafe — VERIFIED
- The raster carries no band metadata (descriptions/tags all empty), so
  index 10 = B10 is an assumption for River_2 specifically (plausibly a
  EuroSAT-style 13-band MS tile; UNVERIFIED identification).
- Authoritative order (terratorch `PRETRAINED_BANDS["untok_sen2l2a@224"]`,
  confirmed by openEO example): the model's 12 bands are
  B1,B2,B3,B4,B5,B6,B7,B8,B8A,B9,B11,B12 — note **B9 at model index 9,
  SWIR at 10/11**. A 13-band stack reordered differently, or a 12-band STAC
  stack in another order, would be silently mangled by index logic.
- Fix (new): `select_bands_by_name()` — by-name selection, alias-tolerant,
  raises on missing/ambiguous. Tested (synthetic 12 single-band files with
  shuffled producer keys map to the correct model channels).

### C. /10000 scaling does not match pre-training — VERIFIED
- Evidence chain (all quoted in `tm_preprocess.py` docstring):
  1. terratorch `terramind_register.py` `v1_pretraining_mean/std` for
     `untok_sen2l2a@224` are in DN units.
  2. Official IBM/terramind notebook: "Define standardization values. We
     use the pre-training values here", S2L2A means/stds identical to (1).
  3. Copernicus openEO TerraMind example: "Standardization is baked into
     the ONNX graph, so raw S2 L2A DN ... go straight in."
  4. `TerraMindViT.forward` applies no internal scaling — the caller must
     standardize.
- Quantified (Task 4): same chip, legacy `/10000` vs documented
  standardization → **per-token cosine min −0.001, mean 0.591, max 0.763;
  100% of tokens below 0.9; 73% below 0.7; pooled cosine 0.704.** The legacy
  embeddings are materially different from correctly-scaled ones.
- Semantic check (Task 7d): with documented scaling, the water-vs-vegetation
  centroid separation in token space is **1.076** vs **0.532** legacy —
  the documented recipe produces better-structured embeddings.

## 3. What was changed

Nothing existing was altered. Legacy `inference_sentinel2.py`,
`tests/test_preprocessing.py` (12 tests) pass unchanged. Added:

- `tm_preprocess.py` — recipe v2.0.0: by-name band selection, 10 m grid
  resampling (bilinear, nodata→NaN), explicit unit declaration
  (`dn`/`reflectance`) + optional BOA offset, TerraMind pre-training
  standardization, fixed geographic 224-px chipping with
  CRS/transform/coverage, token-footprint geometry, versioned
  `save_chip_embeddings()` with full provenance.
- `tests/test_new_preprocessing.py` — 20 new tests (band selection,
  missing/ambiguous errors, resampling, scaling, chip determinism, token
  geometry, legacy invariants). **Full suite: 32/32 pass** (run:
  `python -m unittest discover -s tests -v`, "Ran 32 tests ... OK").
- `PREPROCESSING_RECIPE.md` — versioned recipe with exact parameters.
- `scripts/task1_baseline.py`, `scripts/task4_scaling_compare.py`,
  `scripts/task235_verify.py`, `scripts/task7_sanity.py` — all evidence
  generators, kept for re-runs.

## 4. Sanity checks (Task 7)

| Check | Result |
|---|---|
| a. Determinism (same chip, two GPU runs) | max abs diff **0.0** |
| b. Device consistency CPU↔GPU | per-token cosine **1.000000** (max abs diff 4e-4) |
| c. Temporal stability | **SKIPPED — only one scene in the repo.** Need ≥ 2 clear scenes of the same location days apart |
| d. Semantic separation | water 98 / vegetation 98 / other 0 tokens on River_2; PCA figure saved (`outputs/task7d_semantic_pca.png`); linear probe (region split) accuracy **0.959**; centroid separation doc 1.076 vs legacy 0.532 |
| e. Resize-vs-chip | pooled cosine **0.983**; token ground size 183 m (resize) vs 160 m (chip) — tokens not directly comparable |

Caveats on (d): River_2 has no built-up area under the MNDWI/NDVI thresholds
used (water: MNDWI > 0.2; vegetation: NDVI > 0.35), so the three-class probe
is effectively two-class; and River_2's band order is assumed (no metadata).

## 5. Unresolved doubts

1. **River_2.tif band order is UNKNOWN** (no metadata). The index-10 drop is
   consistent with a standard 13-band stack, and the semantic check behaves
   sanely (river tokens separable), but a dated, metadata-complete scene is
   needed to close this.
2. **PB 04.00 BOA offset (−1000)**: whether TerraMind's pre-training DN
   statistics already assume offset-corrected DN is not documented anywhere
   I could find. The recipe exposes `boa_offset` explicitly; per data source
   you must decide (ESA products after PB 04.00 store raw DN requiring
   `boa_offset=-1000` unless the provider already applied it). openEO
   confirmation is ambiguous. **Decision needed per data source.**
3. **Temporal stability** unverified (no second scene).

## 6. What you must supply for Phase 2

1. Two+ clear S2 L2A scenes of the same area, days apart (temporal check +
  real chipping at 2.24 km).
2. Metadata-complete scenes (band descriptions or per-band STAC assets) so
  by-name selection can be exercised end-to-end on real data.
3. A decision on the BOA offset per your data source (CDSE/openEO
   typically delivers reflectance already offset-corrected — confirm).
4. Optionally: UMAP is not installed; say the word if you want it added for
   the semantic figure (PCA was used instead). No other packages were
   installed or changed in this phase.

## 7. Verdict

**READY for Phase 2, with conditions.** The pipeline is now correct with
respect to the documented band order and pre-training scaling, verified
reproducible and deterministic, and both scaling problems are quantified.
Conditions: (1) supply real multi-date, metadata-complete scenes and
re-run the temporal and semantic checks on them; (2) resolve the BOA-offset
question for your data source; (3) treat all `sample_outputs/` and any
existing `outputs/*.npy` embeddings as **legacy recipe** artifacts — they
are reproducible but mis-scaled and must be regenerated with recipe v2
before any cross-date analysis.
