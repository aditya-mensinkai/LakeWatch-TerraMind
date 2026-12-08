# frontend/DATA_INVENTORY.md

**Task 0 — repository reconnaissance.** No application code was written to produce
this document. Every path, size and count below was read from the repository on
**2026-12-08** with the commands shown. Nothing here is estimated from memory.

Evidence labels used throughout: **VERIFIED** (shown from a file, command output
quoted), **ASSUMED**, **UNKNOWN**.

**Frozen-file gate, run before any work in this phase:**
```
$ .venv/Scripts/python.exe phase9/scripts/p9_precommit.py
[pre-commit] frozen manifest OK (12 artifacts)
```
**VERIFIED** — the 12 frozen artifacts were intact before this phase began.

---

## 0. Headline findings (read these first)

Four things below change what the UI can honestly say. All four are
discrepancies between the brief's wording and the actual artifacts; in every case
**the artifact wins**, and the divergence is recorded rather than smoothed over.

| # | The brief says | The artifacts say | Consequence for the UI |
|---|---|---|---|
| F1 | states are `OPEN_WATER / MIXED / COVERED / UNCERTAIN` | `phase8/rules_config.json` defines **`OPEN_WATER_DOMINANT`** (wetness 3), `MIXED`, `COVERED`, `UNCERTAIN`, **and `NO_DATA`** | Render the five frozen names verbatim. A legend calling it "OPEN_WATER" would misquote the frozen config. |
| F2 | "93% of days in the held-out window had no usable observation" | **722 of 756 days (95.5%)** in the span of held-out usable scenes. Both 722 and 756 come from one computation; the "780" in `PHASE10_REPORT.md` is `months × 30`, an approximation | Print 722/756 = 95.5% **and** the full-window figure, each with its source. Do not ship 93%. |
| F3 | "check its licence in the repo and state it" (TerraMind) | The repo's licence table (`README.md` §Sources and licences) covers Earth Search, Copernicus, OSM and JRC. **TerraMind is not in it, and no TerraMind licence string exists anywhere in the repo** | Credit IBM-ESA TerraMind and print **"Licence: not stated in this repository — UNKNOWN"**. Never invent Apache-2.0. |
| F4 | "cloud/shadow/vegetation mask overlay from the Scene Classification Layer" | **No Bellandur SCL raster exists on disk.** Only per-scene SCL class *fractions* (`scene_inventory_qc.csv`) and two validation CSVs | A spatial SCL overlay is **impossible**. Fallback in §3.2: an index-derived mask computed from the real chip bands, labelled as index-derived, not SCL. |

Two further items the brief states are confirmed, and one is a wording trap:

- **"one clear look per 23 days"** — **VERIFIED** as arithmetic: 791-day declared
  held-out window ÷ 34 held-out scenes = 23.3 d.
- **"224×224 chips at 10 m (2.24 km)"** — **VERIFIED**: `224 × 10 m = 2240 m`.
- **"14×14 tokens of 160 m"** — **VERIFIED**: `224 px / 14 = 16 px = 160 m`.
- **"196 tokens × 768 dims"** — **VERIFIED** from `phase4/store/manifest.json`:
  `"tokens": [1488, 196, 768]`.
- **`forest`/"vegetation-like"** — the frozen config already forbids the word
  "hyacinth" in its own text: `COVERED: "core is mostly vegetation-like cover.
  NOT 'hyacinth' -- the mat/dry-bed/shore-vegetation split is not validated"`.
  The UI's wording constraint is therefore already the pipeline's own rule.

---

## 1. What the pipeline produced, by stage

### 1.1 Lake registry and geometry — `phase5/registry/lakewatch_v3.gpkg`

| | |
|---|---|
| Size | 647,168 B |
| CRS | EPSG:32643 (UTM 43N) |
| Layers | `lakes` (3), `chips` (6), `tokens` (1176), `zones` (4), `geometries`, `meta` |

**VERIFIED** layer contents:

- `lakes` — 3 rows (bellandur, varthur, hussain_sagar placeholder).
  Bellandur: `ref_area_km2 3.1536`, `core_area_km2 0.7753`, `env_area_km2 3.2023`.
- `chips` — 6 rows, `s2_aligned=True`, fixed grid, `origin_x/origin_y` stored.
  Bellandur uses `BEL_000_000`, `BEL_001_000`, `BEL_001_001`.
- `tokens` — 1176 rows = 6 chips × 196. Bellandur = 588.
  Columns include `class` (`INTERIOR` 80 / `SHORELINE` 78 / `OUTSIDE` 430),
  `water_class` (`NONCORE` 551 / `CORE` 22 / `CORE_EDGE` 15), `is_owned`,
  `core_overlap`, `centroid_x/y`, `sub_zone`.
  The **scoring set is exactly the 22 `water_class == CORE` owned INTERIOR
  tokens**, all in chip `BEL_001_001` — this reproduces the frozen contract.
- `zones` — 4 `PROVISIONAL` monitor polygons (bellandur + varthur, NE_INFLOW and
  S_OUTLET). Bellandur NE_INFLOW 0.3093 km², S_OUTLET 0.3185 km².

**Gap:** the file is GeoPackage, which no browser reads. The UTM→EPSG:4326
transform must be baked into the export (the brief anticipates this: "the UTM
transform stored for exact grid drawing").

### 1.2 Scene inventory and QC — `phase3/data/scene_inventory_qc.csv`

| | |
|---|---|
| Size | 354,236 B, **687 data rows** |
| Key columns | `scene_id, date, platform, processing_baseline, boa_offset_applied, tile_cloud_pct, sun_azimuth, sun_elevation, season, qc_status, qc_reason, glint_flag, scl_obscured, scl_water, scl_vegetation, scl_dark_area, scl_cloud_low/med/hi, scl_shadow, scl_cirrus, scl_nodata, scl_snow` |

**VERIFIED** QC composition (`phase3/data/phase3_summary.json`): inventory 687,
`REJECT 439`, `ACCEPT_BASELINE 215`, `ACCEPT_ALERT 33`. Date range
2017-01-14 → 2026-11-28. Longest gap per year ranges 60 d (2022) to 195 d (2021).

This single file powers **three** of the requested exports: `scenes.json` (2a),
the monthly availability heatmap (S2), and the accepted/flagged/rejected triads.

**Gap:** the `scl_*` columns are **aggregate fractions over the lake polygon**,
not a raster. They can drive a composition bar chart; they cannot drive a
per-pixel mask. See §3.2.

### 1.3 Chips (imagery) — `phase3/chips/`

| | |
|---|---|
| Size | ~1.5 GB, **1488 GeoTIFFs** = 248 dates × 6 chip positions |
| Format | 224×224, **12 bands uint16**, EPSG:32643 |

**VERIFIED** band order from the file's own tag:
`coastal, blue, green, red, rededge1, rededge2, rededge3, nir, nir08, nir09, swir16, swir22`
→ indices: green=2, red=3, nir=7 (B08), swir16=10 (B11). Tags also carry
`recipe_version v2.2.0`, `scene_id`, `processing_baseline`, `boa_offset_applied`.

**This is the only real imagery in the repository, and it is Sentinel-2** — so
Rule 3 (Sentinel-2 only, Copernicus attribution) is satisfiable entirely from
local files, with no tiles and no proprietary source.

**Gap:** 224 px is smaller than the 1024 px the brief asks for. Chips are native
10 m; upsampling invents no information, so the export will mosaic the Bellandur
chips into the lake envelope and **state the native resolution and any resample
factor on the image itself** rather than passing off interpolation as detail.

### 1.4 Embedding store — `phase4/store/`

| File | Size | Holds |
|---|---|---|
| `tokens_L5.npy` | 895,942,784 B | 1488×196×768 float32 |
| `tokens_L11.npy` | 895,942,784 B | 1488×196×768 float32 |
| `pooled_L5.npy` / `pooled_L11.npy` | 4,571,264 B each | 1488×768 |
| `norms_L5.npy` / `norms_L11.npy` | 1,166,720 B each | 1488×196 |
| `metadata.parquet` | 84,755 B | the row index (lake, chip, datetime) |
| `manifest.json` | 899 B | lineage |

**VERIFIED** lineage from `manifest.json`: `model_id terramind_v1_base`,
`n_params 87,313,920`, `terratorch 1.2.14`, `torch 2.14.1+cu126`,
`recipe v2.2.0`, `parameter_key_hash 7d414a3c05dba3c4`, 1488 rows, layers [5, 11].

**Both .npy files are present on disk** (they are gitignored, so this is not
guaranteed by the repository alone — it is true of *this* working copy).
**Consequence: `embedding_viz.json` (1e) can be computed from the REAL
embeddings**, as the brief demands, rather than faked. This was the single
largest risk in Task 0 and it resolves favourably.

**Gap:** 1.79 GB of tensors cannot ship. The export must fit PCA in Python and
ship only the projections (§3.3).

### 1.5 Baseline, drift and absolute state — `phase5/`

| File | Size | Holds |
|---|---|---|
| `data/scoring_contract.json` | 2,938 B | D1–D5, time split, bank, regimes, the register |
| `data/FREEZE.json` | 2,927 B | frozen scorer: layer 5, 22 token indices, knn5, mean |
| `data/changepoint_model.json` | 10,596 B | BIC change-point analysis, four regimes |
| `data/changepoint_seasonyear.csv` | 809 B | per-season-year statistic |
| `data/ess.json` | 2,769 B | ESS: 1.6 tokens, 8.1 scenes |
| `data/task1_candidates.csv` | 17,821 B | baseline candidate audit |
| `data/task3_calibration.json` | 8,758 B | thresholds + bootstrap CIs |
| `data/task3_quantiles.csv` | 2,601 B | drift quantiles |
| `data/task5_absolute_baseline.csv` | 38,221 B | index layer baseline |
| `data/task5_state_thresholds.json` | 494 B | Otsu cuts |
| `data/task6_holdout.csv` | 12,957 B | the one-shot held-out read |
| `data/task6_verdict.json` | 1,362 B | held-out verdict |

**VERIFIED** reference levels (`FREEZE.json`): `drift_p95 0.29193`,
CI `[0.22906, 0.49101]`, **empty band (0.302, 0.491)**, `drift_change 0.4`
declared as the band **midpoint, not a fitted value**. State cuts
`open_water 0.42474`, `mixed 0.10067`.

**VERIFIED** regimes (`scoring_contract.json`): R1 open water 0.85, R2 transition
0.34, R3 mat-covered low 0.01–0.13, R4 partial return 0.37.

**VERIFIED** the register's own honesty labels are already in the file, e.g.
`"C6_four_regimes_real_not_thresholding_artefact": "PARTLY - R2/R3 locations
threshold-derived"` and `"C1_core_22_is_valid_lake_surface": "ASSUMED"`. The UI
should render this register verbatim in the trust panel rather than paraphrase it.

### 1.6 The core time series — `phase8/data/observations.csv`

| | |
|---|---|
| Size | 36,408 B, **186 data rows** |
| Coverage | 2017-01-14 → 2024-09-19 (baseline-fitting + the gap window) |
| Seasons | baseline 90, summer 83, monsoon 13 |
| Columns | `date, season, satellite, processing_baseline, scl_obscured, core_open_water_frac, core_veg_like_frac, n_clear_px, n_blocks, ci_lo, ci_hi, red_med, blue_med, art_bright_risk, art_turbid_risk, drift_mean, drift_p90, drift_above_share` |

**This is the single most valuable file for the UI.** It carries, per
observation, the state fraction **with a real 95% bootstrap interval** (`ci_lo`,
`ci_hi`), the drift summary, and the artifact risk flags — everything the
metrics panel (4c) and the time-series chart (4d) need, with provenance.

These 186 rows **do not include the held-out window** — that lives separately in
`phase10/data/heldout_scenes.csv` (34 rows). The UI must join the two and
**shade the seam**, because the gap 2024-03-01→2024-09-30 was scored by neither.

### 1.7 Alert rules — `phase8/rules_config.json` (+ `PHASE8_ALERT_RULES.md`)

12,179 B, sha256 `c7d4d41d…`, frozen. **VERIFIED** contents: 7 rules and 8
suppressions.

| Rule | Name | Severity |
|---|---|---|
| R-01 | STATE_UPDATE | NO_ALERT (informational) |
| R-10 | RELAPSE | CRITICAL |
| R-11 | RECOVERY | WARNING |
| R-12 | DEVIATION | WATCH |
| R-20 | ZONE_WATER_LOSS | WATCH |
| R-30 | NO_DATA | NO_DATA |
| R-31 | REGIME_REVIEW | WATCH |

Suppressions S-01…S-08 (GLINT, TURBIDITY, RECENT_HEAVY_RAIN, THIN_CIRRUS,
PARTIAL_CLOUD, NON_LAKE_CLOUD_CONTEXT, ACQUISITION_BREAK, LOW_CONFIDENCE_HOLD).

Three entries are already self-declared as **not evidence-led**, and the UI must
not upgrade them: `S-03 "not implemented -- no rainfall record is available"`,
`S-07 "cautious rather than evidence-led"`, `R-20 "the zone floors are ASSUMED"`.
Also frozen here: `false_alarm_budget` and `recipients` are **UNKNOWN**, and the
`mepi` is **"ASSUMED and UNCONFIRMED -- needs one stakeholder"**.

### 1.8 Alerts, payloads and quick looks — `phase9/`

| File | Size | Holds |
|---|---|---|
| `payload_schema.json` | 8,415 B | JSON Schema 2020-12, v1.0.0 |
| `delivery_config.json` | 1,534 B | all outbound channels disabled |
| `data/samples.json` | 4,274 B | 5 samples, flagged illustrative |
| `data/alert_history.jsonl` | 2,809 B | 5 hash-chained records |
| `frozen_manifest.json` | 3,342 B | 12 artifacts + sha256 |
| `cited_outputs.json` | 1,796 B | 11 pinned derived files |
| `out/lake/<id>/payload.json` | — | the real payload |
| `out/lake/<id>/geometry/*.geojson` | — | areas, tokens 4326, tokens UTM, zones |
| `out/lake/<id>/quicklook/*.png` | 317,881 B each | true + false colour |
| `out/index.html` | 7,160 B | static index |

**VERIFIED** the five sample kinds — and note the spread is deliberate:
`NO_ALERT 2021-02-02`, `WATCH 2019-02-18`, `RECOVERY 2022-10-25`,
`NO_DATA 2021-08-15`, `PENDING 2020-01-29`. **S8 can show a real alert card, a
real suppression, and a real silence case**, not just a happy path.

`delivery_config.json` states `email/webhook/dashboard enabled: false`,
`dry_run_default: true`, `recipients.status: "UNKNOWN"`. **Nothing here sends
anything**, which is consistent with the standing constraint.

**Gap:** only 5 dates have quick looks, because `phase9/out` holds one run's
samples. The map's imagery layer therefore cannot show every usable scene as a
rendered PNG — it must render from the chips (§3.1).

### 1.9 Backtest (Phase 10) and the Phase 11 round

| File | Size | Holds |
|---|---|---|
| `phase10/data/heldout_scenes.csv` | 20,531 B | 34 rows, **34 distinct dates** |
| `phase10/data/heldout_replay.json` | 5,752 B | 10 alerts |
| `phase10/data/heldout_gaps.json` | 478 B | 3 gaps, **zero R-30** |
| `phase10/data/analysis.json` | 1,784 B | counts, ablations, sensitivity |
| `phase10/data/replay_determinism.json` | 42 B | `identical: true`, 21 alerts |
| `phase11/data/cadence.json` | 782 B | QC tiers, gaps, SCL probe |
| `phase11/data/reprocessing.json` | 584 B | straddle test |
| `phase11/data/conformance.json` | 813 B | 13 passed, 0 failed |

**VERIFIED** the held-out states (`heldout_scenes.csv`): `COVERED 26`, `MIXED 8`
— **no `OPEN_WATER_DOMINANT` observation occurs in the held-out window at all.**
The UI must not draw a "return to open water" in that period; the data has none.

**VERIFIED** the three real gaps: `2025-02-26→2025-11-10 (257 d)`,
`2026-02-16→2026-06-01 (105 d)`, `2026-06-01→2026-09-04 (95 d)`, with
`r30_alerts: []` — the Phase 10 defect. `phase11/data/conformance.json` now
records 13/13 passing after the fix. **The UI must show both**: the defect as
found, and the fix as *tested but not yet forward-validated*.

**VERIFIED** the ablations, which are the most quotable honesty numbers in the
repo: `combined (frozen) 10`, `drift only 8`, `state only 2`,
`index_only_downward_crossings 1`. **8 of 10 held-out alerts came from drift
alone**, the signal whose threshold is a declared midpoint of an empty band.
And `transition_2019_2020: first_below_threshold 2020-01-09` vs
`first_drift_above_0.40 2019-11-10` → drift led the state crossing by **60 days**.

**Gap found in `cadence.json` (recorded, not silently fixed):** its field
`share_days_with_observation` is computed as `len(scenes) / (last_date −
first_date + 1)`, i.e. a **scene density over the span of scenes**, not a share
of days in the declared window. For held-out that yields `34/756 = 0.0450`. The
field name overstates what it measures. The UI will compute day shares itself
from the raw date list and label the axis accordingly; `FRONTEND_REPORT.md` will
carry this note. **No Phase 11 file is modified.**

### 1.10 Labels, kit and reference imagery

| File | Size | Holds |
|---|---|---|
| `phase6/LABEL_SCHEMA.md` | 11,461 B | class fractions schema |
| `phase6/LABELLING_GUIDE.md` | 14,655 B | annotator guide |
| `phase6/data/pseudolabel_summary.json` | 2,923 B | index pseudo-labels |
| `phase6/data/split_manifest.json` | 2,975 B | 127 VAL / 232 TEST / 60 TRANSFER |
| `phase6/kit/kit_manifest.csv` | 148,184 B | 419 tokens |
| `phase6/kit/images/` | 419 files, ~8.2 MB total | JPEG/PNG chips |
| `phase7/data/wayback_summary.json` | 8,031 B | 29 capture dates |
| `phase7/data/reference_imagery.json` | 3,402 B | clusters 4/16/4 |

**VERIFIED — the central fact for the whole demo: there is no human-labelled
ground truth.** `PHASE6_REPORT.md`: *"Verdict: NOT ENOUGH LABELS TO PROCEED TO
PHASE 7. Nothing has been labelled."* The kit exists (419 tokens, real images);
the labels do not. Accuracy, precision, recall and lead time are therefore
**UNKNOWN**, and the UI must say so in those words.

**VERIFIED licensing trap to surface, not hide** — `LABELLING_GUIDE.md` §201 and
`ANNOTATOR_INSTRUCTIONS.md` §53 already record that the reference imagery is
**Esri Master License / Google ToS / Microsoft ToS — proprietary**, that the
licensing question is *"unresolved"*, and that no label derived from it may be
used until a licence read happens. This is exactly the trust-panel item 5f. It is
also a **Rule 3 obligation**: these images must never appear in any UI output.

### 1.11 Test suites — 7 suites, 144 tests

Run on 2026-12-08, quoted verbatim:

| Suite | Command | Result |
|---|---|---|
| Phase 2 registry | `phase2/tests/test_registry.py` | `Ran 16 tests … OK` |
| Phase 3 offset | `phase3/tests/test_offset_rule.py` | `Ran 15 tests … OK` |
| Phase 4 store | `phase4/tests/test_store.py` | `Ran 20 tests … OK` |
| Phase 8 rules | `phase8/scripts/p8_tests.py` | `20 passed, 0 failed` |
| Phase 9 output | `phase9/scripts/p9_tests.py` | `26 passed, 0 failed` |
| Phase 9 hardening | `phase9/scripts/p9_hardening_tests.py` | `34 passed, 0 failed` |
| Phase 11 conformance | `phase11/scripts/p11_conformance_tests.py` | `13 passed, 0 failed` |

**144 total, 0 failed. VERIFIED.** These are standalone scripts (`sys.exit`),
not pytest — pytest is **not installed**. `tests_summary.json` (1h) will carry
these counts and names, and will state that they are unit/conformance tests, not
accuracy measurements.

### 1.12 Performance timings

**UNKNOWN / not measured.** `phase4/data/batch_bench.json` (449 B) exists and
holds a batch benchmark, not stage timings for the full pipeline. There is no
end-to-end timing record. Per Task 1h the export will emit `perf.json` with
`"status": "not measured"` for the stages with no record, and only the values
that genuinely exist for the rest. **No number will be invented to fill a chart.**

---

## 2. Phase verdicts (for `phase_status.json` and the trust panel)

**VERIFIED** from each report's verdict section, quoted:

| Phase | Verdict |
|---|---|
| 2 | registry v2.0.0 — complete |
| 3 | **FEASIBLE WITH CHANGES** — best Oct–Feb baseline year 2018-19 has 19 clear scenes vs a threshold of "about 20" |
| 4 | **READY FOR PHASE 5, WITH ONE REQUIRED CHANGE** — batch effect: `year` and `processing_baseline` explain *more* embedding variance than surface type |
| 5 | calibration honest, **power small**; frozen before any held-out scene was scored |
| 6 | **NOT ENOUGH LABELS TO PROCEED TO PHASE 7. Nothing has been labelled.** |
| 7 | **BLOCKED** at preconditions (no labels); amendment 1 refuted the imagery ceiling via Wayback |
| 8 | **COMPLETE and FROZEN. READY FOR PHASE 9, NOT VALIDATED.** |
| 9 | **READY FOR THE PHASE 10 BACKTEST; NOT READY FOR A** [recipient] |
| 10 | **NOT READY.** Two pre-registered criteria fail |
| 11 | **READY AFTER NAMED HUMAN DECISIONS** |

---

## 3. What the UI wants but cannot get — and the fallback for each

### 3.1 A rendered image per usable scene
**Wanted:** a true/false-colour image for every usable date, to drive the
time-lapse and the map's imagery layer.
**Cannot get:** only 5 dates have rendered quick looks; the other usable dates
have chips but no rendered output.
**Fallback (adopted):** render from the chips in the export. Mosaic the three
Bellandur chips into the lake envelope, produce true colour (B04,B03,B02) and
false colour (B08,B04,B03) as WebP, plus a thumbnail. Native grid is 10 m and the
envelope is ~2–4 k px, so this is a real render, not an upscale of a small PNG.
Every exported image embeds "Contains modified Copernicus Sentinel data 2017–2026"
and its scene id and date.

### 3.2 A spatial cloud/shadow/vegetation mask (SCL overlay)
**Wanted:** the SCL mask sweeping over the scene (S2), and a cloud-mask map layer (4a).
**Cannot get:** no Belladur SCL raster is on disk. Only polygon-aggregate
fractions.
**Fallback (adopted), in two honest parts:**
1. **SCL as numbers, not pixels.** Render the real `scl_*` fractions from
   `scene_inventory_qc.csv` as a stacked composition bar per scene, labelled
   "SCL class fractions over the lake polygon". This is real data.
2. **A spatial mask that genuinely exists**: compute MNDWI and NDVI **per pixel
   from the chip bands** using the pipeline's own rule
   (`phase5/data/FREEZE.json`: `"water_like": "MNDWI > 0 and NDVI < 0.2"`), and
   ship it as a mask layer labelled **"index-derived mask — not SCL"**.
   This gives S2 and 4a a real, per-pixel, sweep-in mask of the correct
   *semantic* content without pretending it is the SCL.
3. Where a reviewer explicitly expects the SCL, show the **"data not exported"**
   panel (F4) naming the missing raster type and why.

### 3.3 Real embeddings in the browser
**Wanted:** PCA-coloured token mosaic, 2D/3D scatter, up to ~20,000 points.
**Cannot get:** 1.79 GB of float32.
**Fallback (adopted):** fit PCA in Python on the real tensor, ship only
projections. Budget: 2D + 3D coordinates and RGB for the mosaic. Fit set,
explained variance and any subsampling will be **stated in the file and on
screen**, as the brief requires. Bellandur-only scoring tokens are 22 × ~220
dates ≈ 4,840 points — comfortably under the 20,000 cap, so the scatter can be
**complete rather than subsampled**.

### 3.4 Exact grid drawing on the map
**Wanted:** tokens and chips drawn exactly on the image.
**Cannot get:** the browser cannot read EPSG:32643 from the gpkg.
**Fallback (adopted):** export `registry.geojson` in EPSG:4326 **and** store the
UTM→WGS84 transform (origin, pixel size, EPSG codes) so the grid can be
reconstructed exactly. Verified transform is available: `pyproj 3.8.0`.

### 3.5 Per-stage timings for a performance panel
**Wanted:** `perf.json` from a real run.
**Cannot get:** no end-to-end timing record exists (§1.12).
**Fallback (adopted):** `perf.json` reports `"not measured"` per stage, with the
one real batch benchmark attached and its scope stated. The UI shows
"not measured" rather than a plausible-looking bar.

---

## 4. Provenance and licensing register

| Source | Used for | Licence | Where verified |
|---|---|---|---|
| Copernicus Sentinel-2 L2A | all imagery | ESA/Copernicus, free and open | `README.md` §Sources |
| Earth Search v1 (Element84) | scene search, QC | Copernicus data, free and open | `README.md` §Sources |
| OpenStreetMap | lake outlines | ODbL | `README.md` §Sources |
| JRC Global Surface Water v1.3 | permanent-water core | CC BY 4.0 | `README.md` §Sources |
| **IBM-ESA TerraMind 1.0 Base** | embeddings | **NOT STATED IN THE REPOSITORY — UNKNOWN** | searched: no match (F3) |
| Esri / Google / Bing reference imagery | **internal labelling only** | **proprietary, unresolved** | `LABELLING_GUIDE.md` §201 |

**Attribution strings the UI must print**, exactly:
- Imagery: `Contains modified Copernicus Sentinel data 2017–2026`
- Reference imagery: an explicit statement that it is proprietary, used only
  internally for labelling, **and is not shown anywhere in this app**.

---

## 5. Inventory of gaps, closed

| Gap | Status after Task 0 |
|---|---|
| Are the embedding tensors actually on disk? | **Yes** — 1.79 GB present; real PCA possible |
| Are the chips on disk? | **Yes** — 1488 GeoTIFFs; real imagery possible |
| Is there any ground truth? | **No** — accuracy is UNKNOWN, permanently, for this demo |
| Is the SCL raster available? | **No** — §3.2 fallback |
| TerraMind licence | **Unknown** — will be printed as unknown (F3) |
| State vocabulary vs brief | **Resolved to the frozen config** (F1) |
| The "93%" day figure | **Resolved to 722/756 = 95.5%** (F2) |
| `cadence.json` field name | **Noted, not modified** (§1.9) |
| Stage timings | **Not measured** — will be reported as such (§3.5) |
| Frozen artifacts | **Gate passes**, and will be re-verified before delivery |

---

## 6. Proposed export plan (Task 1) and size budget

Target **< 60 MB**. All from local files; **no new Python packages are
required** — every import needed (`numpy, pandas, geopandas, shapely, rasterio,
pyproj, scikit-learn, Pillow, pyarrow, jsonschema`) is already installed in
`.venv` at the versions in §7.

| Export | Source | Est. size | Notes |
|---|---|---|---|
| `scenes.json` | `scene_inventory_qc.csv` + `observation_table.csv` | ~0.4 MB | 687 rows, all requested fields |
| `imagery/` | `phase3/chips/` | **the dominant cost, ~35–45 MB** | envelope mosaics, true+false colour WebP + thumbs + index mask |
| `registry.geojson` | `lakewatch_v3.gpkg` | ~1.5 MB | 4326 + stored UTM transform |
| `tokens.json` | `phase5` + `phase8` + `phase10` | ~1 MB | compact encoding, documented in-file |
| `embedding_viz.json` | `tokens_L5.npy` | ~1.5 MB | real PCA; fit set + variance stated |
| `timeseries.json` | `observations.csv` + `heldout_scenes.csv` + `changepoint_model.json` | ~0.3 MB | seam between fitting and held-out preserved |
| `alerts/` | `phase9/out/` + `phase10` | ~3 MB | payloads + quick looks + the replay |
| `rules.json`, `limits.json`, `phase_status.json`, `tests_summary.json`, `perf.json`, manifest | reports + json | <0.2 MB | honesty facts written from files |

If the imagery budget is exceeded, the fallback is to reduce envelope WebP
quality and thumb size rather than drop scenes — the time-lapse is the single
most persuasive asset and thinning it would misrepresent the cadence.

---

## 7. Environment (verified)

```
python 3.14.7            numpy 2.5.4        pandas 3.1.2
geopandas 1.2.0          shapely 2.2.0      rasterio 1.5.2
pyproj 3.8.0             pyogrio 0.13.0     scikit-learn 1.9.1
Pillow 13.0.0            pyarrow 26.0.1     jsonschema 4.26.0
matplotlib 3.11.2        torch 2.14.1+cu126 terratorch 1.2.14
node 24.20.0             npm 11.19.0
pytest: NOT INSTALLED
```

**Rule 7 note:** Task 1 needs **no installation**. The Node/React dependency set
for Tasks 2–9 will be listed with exact pinned versions and submitted for
approval **before** any `npm install` runs.
