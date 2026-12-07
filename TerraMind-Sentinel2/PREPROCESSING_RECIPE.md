# PREPROCESSING RECIPE — TerraMind S2L2A embeddings

**Recipe version: `v2.2.0`** (module `tm_preprocess.py`, constant
`PREPROCESSING_RECIPE_VERSION`). Every embedding `.npz` written by
`save_chip_embeddings()` records this version.

Change history:

- **v2.2.0 (2026-12-07)** — **CORRECTS v2.1.0's offset rule, which was
  wrong.** v2.1.0 asserted that Earth Search COGs are no-offset in *all*
  cases. A multi-scene audit shows the stored convention is *not* uniform:
  4 scenes in Feb 2022 carry the un-removed ESA `BOA_ADD_OFFSET = +1000`.
  Under v2.1.0 those scenes were ingested ~1000 DN too bright, which is a
  false step change inside the baseline window. The rule is now
  per-scene and empirically verified — see §3.1. **24 already-cut chips
  are affected and must be re-cut.**
- **v2.1.0 (2026-12-03)** — Section 3 updated with the first Earth Search
  Task 0 finding (single-scene pair). Superseded by v2.2.0.
- **v2.0.0** — by-name bands, fixed-grid chipping, TerraMind standardization.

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

1. Inputs are **raw L2A DN** (reflectance × 10000, no-offset convention),
   not divided by 10000.

2. **Source-specific offset rule (MUST be declared per data source):**

   | Data source | BOA offset rule | Evidence |
   |---|---|---|
   | **Earth Search (Element84) `sentinel-2-l2a`** | **NOT uniform — decide per scene empirically (§3.1).** The majority of scenes are no-offset (`harmonised_DN = raw_uint16`). A minority carry the un-removed ESA `BOA_ADD_OFFSET = +1000` and MUST be corrected (`harmonised_DN = raw_uint16 - 1000`). Neither `earthsearch:boa_offset_applied` nor `raster:bands.offset` predicts this reliably. | VERIFIED Phase 3 Task 0 re-run, 2026-12-07 (§3.1). |
   | ESA CDSE / raw ESA products (not via Earth Search) | `boa_offset = -1000` for processing baseline ≥ 04.00 (scenes after 25 Jan 2022); `boa_offset = 0` for pb < 04.00. Apply as: `harmonised_DN = raw_DN + boa_offset`. | ESA S2 MPC documentation. UNVERIFIED for CDSE COGs — verify empirically before use. |
   | Planetary Computer `sentinel-2-l2a` | UNKNOWN — verify empirically before use with the test in §3.1. | — |

3. **Earth Search harmonization rule (ADOPTED for Phase 3), per scene:**
   ```
   if scene carries the un-removed offset:  harmonised_DN = raw_uint16 - 1000
   else:                                    harmonised_DN = raw_uint16
   ```
   `earthsearch:boa_offset_applied` and `raster:bands.offset` are recorded
   per scene for audit but are **not sufficient to decide** — see §3.1.

### 3.1 Per-scene offset determination (REQUIRED; supersedes "no offset ever")

**Why the flag cannot be trusted.** Recorded for every scene:

| signal | pre-04.00 | pb ≥ 04.00, flag False | pb ≥ 04.00, flag True |
|---|---|---|---|
| `earthsearch:boa_offset_applied` | `False` (250) | `False` (22) | `True` (414) |
| declared `raster:bands.offset` | `0` | `-0.1` | `-0.1` |
| **empirical verdict** | no offset (250) | **4 offset / 18 no offset** | no offset (414) |

The 22 `pb ≥ 04.00, flag=False` scenes split *both ways*, so the flag has
no predictive power for them. The declared `raster:bands.offset` is `-0.1`
for every `pb ≥ 04.00` scene including the 4 that genuinely carry it, so it
cannot separate them either.

**The test (physical, per scene).** An un-removed `+1000` offset shifts
*every* pixel, so an affected scene has essentially **no dark pixels**. Over
the ~300 000 pixels covered by a scene's chips (urban + lake + margins),
there are always shadows and water. Therefore, pooling all of a scene's
chip B04 pixels:

```
OFFSET PRESENT   iff   p1(B04) >= 1000 DN   AND   frac(B04 < 500 DN) <= 0.001
OFFSET ABSENT    otherwise
```

Definitional guard: `BOA_ADD_OFFSET` did not exist before baseline 04.00
(introduced 2022-01-25), so any `pb < 04.00` scene is offset-free by
construction. A scene where the empirical verdict contradicts the metadata
is marked `offset_status = UNKNOWN` and REJECTed — never guessed.

**Measured separation** (687 scenes, `phase3/data/offset_perscene.csv`):

| verdict | scenes | min p1 | median p1 | max p1 |
|---|---|---|---|---|
| OFFSET_ABSENT | 244 | 1 | 233 | **902** |
| OFFSET_PRESENT | **4** | **1199** | 1216 | 1332 |

Gap = 297 DN; the threshold sits 98 DN above the highest clean scene. The
"clean" tail above 600 DN consists of genuinely bright dry-season scenes
(2018-03 / 2019-03 / 2021-04), all `pb < 04.00` and therefore incapable of
carrying the offset.

**Affected scenes in the current archive (all `pb 4.00`, `flag=False`):**

| date | scene_id | pooled p1(B04) |
|---|---|---|
| 2022-02-02 | `S2B_43PGQ_20220202_0_L2A` | 1217 |
| 2022-02-12 | `S2B_43PGQ_20220212_0_L2A` | 1216 |
| 2022-02-17 | `S2A_43PGQ_20220217_0_L2A` | 1332 |
| 2022-02-27 | `S2A_43PGQ_20220227_0_L2A` | 1199 |

Independent confirmation at chip level: for these dates **0.0 % of pixels
in every chip fall below 1000 DN** and the per-chip minimum is 1092–1282
DN, whereas every other date has minima of 0–283 DN and 8–77 % of pixels
below 1000 DN. An additive shift of ≈ +1000 DN moves p1, p5, p50 and p95
together, which is what the data shows.

> **Phase 3 consequence.** These 4 scenes are in the **baseline window
> (Oct–Feb)** and all 4 were ACCEPTed, so their 24 chip files (6 chips per
> scene: 3 Bellandur + 3 Varthur) were cut under v2.1.0 and are ~1000 DN
> too bright. They must be re-cut. Until then, any multi-year baseline
> containing Feb 2022 has a false step change of roughly +1000 DN.

4. Standardize per band with the TerraMind 1.0 S2L2A pre-training
   statistics (DN units, no-offset convention):
   - mean = [1390.458, 1503.317, 1718.197, 1853.910, 2199.100, 2779.975,
     2987.011, 3083.234, 3132.220, 3162.988, 2424.884, 1857.648]
   - std = [2106.761, 2141.107, 2038.973, 2134.138, 2085.321, 1889.926,
     1820.257, 1871.918, 1753.829, 1797.379, 1434.261, 1334.311]
   Sources: terratorch `v1_pretraining_mean/std` (VERIFIED Phase 1);
   official IBM/terramind notebook; openEO example.

5. The input units must be declared explicitly (`dn`); there is no
   auto-detection. The legacy `max > 2.0` heuristic is deprecated.

6. NaN/nodata pixels are filled with 0 AFTER standardization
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
