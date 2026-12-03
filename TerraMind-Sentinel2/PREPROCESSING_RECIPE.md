# PREPROCESSING RECIPE — TerraMind S2L2A embeddings

**Recipe version: `v2.0.0`** (module `tm_preprocess.py`, constant
`PREPROCESSING_RECIPE_VERSION`). Every embedding `.npz` written by
`save_chip_embeddings()` records this version; any embedding without it (or
with `v1`/absent, i.e. the legacy `.npy` outputs) used the old, flawed
recipe and must be regenerated before cross-date comparison.

---

## 1. Band list (by NAME, never by index)

The 12 S2L2A bands, in the exact order TerraMind's pretrained patch
embedding expects:

| Model index | Canonical name | Sentinel-2 band | Native res |
|---|---|---|---|
| 0 | COASTAL_AEROSOL | B01 | 60 m |
| 1 | BLUE | B02 | 10 m |
| 2 | GREEN | B03 | 10 m |
| 3 | RED | B04 | 10 m |
| 4 | RED_EDGE_1 | B05 | 20 m |
| 5 | RED_EDGE_2 | B06 | 20 m |
| 6 | RED_EDGE_3 | B07 | 20 m |
| 7 | NIR_BROAD | B08 | 10 m |
| 8 | NIR_NARROW | B8A | 20 m |
| 9 | WATER_VAPOR | B09 | 60 m |
| 10 | SWIR_1 | B11 | 20 m |
| 11 | SWIR_2 | B12 | 20 m |

Source of truth: terratorch `terratorch/models/backbones/terramind/model/terramind_register.py`,
`PRETRAINED_BANDS["untok_sen2l2a@224"]`; independently confirmed by the
official openEO TerraMind example (`B01..B12` list) and the HF model card's
band-name-based subset selection.

Band selection in this repo: `tm_preprocess.select_bands_by_name()`.
Accepts any producer spelling (`B04`, `b4`, `red`, `RED`); raises on
missing or ambiguous bands. B10/CIRRUS is tolerated (13-band L1C-style
stacks) and ignored.

## 2. Resampling to a common 10 m grid

- 20 m and 60 m bands are resampled to the 10 m chip grid with
  **bilinear** interpolation (GDAL/rasterio `reproject`).
- Rationale: surface reflectance is a continuous field; bilinear avoids
  nearest-neighbour blocking at 2–6× upsampling and avoids cubic
  overshoot into non-physical reflectance values.
- All bands share one destination transform + CRS (the chip's), so they
  are pixel-aligned by construction.
- Nodata: source nodata → NaN in the destination; chip-level coverage is
  the fraction of pixels where all 12 bands are finite.

## 3. Input scaling (VERIFIED against TerraMind 1.0 pre-training)

1. Inputs are **raw L2A DN** (reflectance × 10000), not divided by 10000.
2. If the product is processing baseline ≥ 04.00 and the radiometric
   offset was not yet applied, add `BOA_ADD_OFFSET = -1000`
   (`boa_offset=-1000`), reproducing pre-04.00-equivalent DN. If the
   GeoTIFF already contains offset-applied reflectance ×10000, use
   `boa_offset=0`. **This choice must be recorded per data source.**
   (ESA Sentinel-2 products after PB 04.00 carry the −1000 BOA offset;
   whether TerraMind's TerraMesh pre-training data was offset-corrected is
   not documented — flagged as an open question in PHASE1_REPORT.md.)
3. Standardize per band with the TerraMind 1.0 S2L2A pre-training
   statistics (DN units):
   - mean = [1390.458, 1503.317, 1718.197, 1853.910, 2199.100, 2779.975,
     2987.011, 3083.234, 3132.220, 3162.988, 2424.884, 1857.648]
   - std = [2106.761, 2141.107, 2038.973, 2134.138, 2085.321, 1889.926,
     1820.257, 1871.918, 1753.829, 1797.379, 1434.261, 1334.311]
   Sources: terratorch `v1_pretraining_mean/std`; official IBM/terramind
   notebook ("We use the pre-training values here"); openEO example
   ("Standardization is baked into the ONNX graph, so raw S2 L2A DN go
   straight in").
4. The input units must be declared explicitly (`dn` or `reflectance`);
   there is no auto-detection in the new pipeline. The legacy
   `max > 2.0` heuristic is deprecated (kept only in the untouched legacy
   module).
5. NaN (edge/nodata) pixels are filled with 0 AFTER standardization
   (= the pre-training mean).

## 4. Chipping (fixed geographic grid)

- Chip size: **224 × 224 pixels at 10 m = 2.24 km × 2.24 km**.
- Token grid: 14 × 14; each token = 16 × 16 px = **160 m × 160 m**.
- A chip is defined by CRS + top-left origin + (row, col) id in a grid
  anchored to fixed lake geometry, so the same ground is cut identically
  on every date.
- Edge cases: chip past the scene boundary → NaN padding, coverage
  fraction < 1; fully outside → coverage 0; coverage < 0.99 → flagged
  unusable (caller skips or records).
- Each embedding record stores chip origin, CRS, pixel size, and
  coverage; token k's footprint is recoverable via
  `ChipWindow.token_footprint(row, col)`.

## 5. Model

- `terramind_v1_base` via TerraTorch `BACKBONE_REGISTRY`, modality
  `S2L2A`, pretrained (HF: `ibm-esa-geospatial/TerraMind-1.0-base`).
- Input `(B, 12, 224, 224)`; output layer: last encoder block, final
  LayerNorm applied (`terramind_vit.py`: `out[-1] = encoder_norm(x)`).
- Token embeddings `(1, 196, 768)`; pooled = mean over the 196 tokens.

## 6. Environment (as tested)

| Component | Version |
|---|---|
| OS | Windows 11 |
| Python | 3.14.7 |
| torch | 2.14.1+cu126 |
| terratorch | 1.2.14 |
| rasterio | 1.5.2 |
| numpy | 2.5.4 |
| Device | NVIDIA RTX 3050 6 GB (CUDA) — CPU verified equivalent |
| Determinism | GPU: bit-identical across runs; CPU↔GPU cosine 1.0 (max abs diff 4e-4) |

## 7. Legacy (recipe v1) — kept, not used for new work

`inference_sentinel2.py`: 13-band index-10 drop, `/10000 if max > 2.0`,
whole-image bilinear resize to 224. Reproducible (bit-identical to
`sample_outputs/`) but: wrong scaling for TerraMind pre-training
(mean token cosine 0.59 vs documented recipe), tokens change ground
footprint with scene size, and index-10 band dropping is unsafe for
non-standard band orders.
