# PHASE 2 REPORT — LakeWatch Lake Registry & Fixed Spatial Grid

**Registry version:** `2.0.0`
**Built:** 2026-12-03
**Author:** LakeWatch pipeline (automated)
**Status:** PROVISIONAL — boundary geometries require human hydrological review before Phase 3

---

## 1. Sources and Licences

| Dataset | Source | Retrieval | Licence |
|---|---|---|---|
| OSM lake polygons | OpenStreetMap via Overpass API (`overpass-api.de`) | 2026-12-03 | **ODbL 1.0** © OpenStreetMap contributors |
| OSM waterway features | OpenStreetMap via Overpass API | 2026-12-03 | **ODbL 1.0** |
| JRC Global Surface Water v1.3 | Microsoft Planetary Computer STAC (`jrc-gsw`, tile `70E_20Nv1_3_2020`) | 2026-12-03 | **CC BY 4.0** (JRC); Planetary Computer STAC item lists "proprietary" for the wrapper but the underlying data is CC BY per the JRC data user guide |
| Sentinel-2 L2A COGs | Earth Search AWS Element84 STAC (`sentinel-2-l2a`) | 2026-12-03 | **Copernicus Open Access** (ESA) |
| S2 scene used | `S2C_43PGQ_20260127_1_L2A` — 2026-01-27, cloud 0.9%, `boa_offset_applied=True`, PB 05.11 | | |

---

## 2. CRS Confirmation

**EPSG:32643 (UTM Zone 43N)** — VERIFIED from STAC asset `proj:transform: [10, 0, 699960, 0, -10, 1500000]`.

Bellandur centroid ≈ (77.67°E, 12.94°N) → UTM 43N. Varthur centroid ≈ (77.75°E, 12.95°N) → UTM 43N. Both lakes are entirely inside zone 43N; no zone straddle.

---

## 3. Task 1 — Lake Boundaries

### 3a. Sources compared (two independent sources per lake)

**Source 1 — OpenStreetMap** (relations `19751547` Bellandur, `19306126` Varthur).
Both lakes are mapped as multipolygon relations with 5 outer rings each. The OSM note on Bellandur reads "Rejuvenation and desilting ongoing as of 2026 April" (VERIFIED from relation tags).

**Source 2 — JRC Global Surface Water v1.3** occurrence (1984–2020) and extent layers.
Window-read as COG partial reads via Planetary Computer (no full tile download). Occurrence pixel = 0.00025° ≈ 27.8 m at Bengaluru's latitude.

### 3b. Boundary comparison numbers (VERIFIED, produced by `build_geometries2.py`)

| Lake | OSM area (km²) | JRC extent area, near (km²) | IoU (OSM ∩ JRC / OSM ∪ JRC) |
|---|---|---|---|
| Bellandur | **3.154** | 2.202 | **0.676** |
| Varthur | **1.543** | 1.104 | **0.704** |

**Disagreement analysis:**
- IoU 0.68–0.70 means roughly 30% of area is covered by one source but not the other.
- OSM systematically larger: OSM mappers include vegetated shallows and macrophyte-mat zones (consistent with reported 60% hyacinth cover in 2018 NGT report). JRC extent = any observation of open water 1984–2020, so it misses areas that have been persistently covered by vegetation.
- Varthur: JRC occurrence ≥ 50 produces only 0.069 km² permanent core (4.5% of OSM area). ASSUMED explanation: Varthur's water surface has been covered by water hyacinth and algal mat for most of the Landsat era, causing spectral misclassification as vegetation not water. This is plausible given news reporting, but UNVERIFIED by direct sensor analysis.
- Bellandur: permanent core 0.775 km² (24.6% of OSM area). The western main basin retains open water more reliably.

**Figures:** `figures/bellandur_phase2_overview.png`, `figures/varthur_phase2_overview.png` — left panel shows OSM reference (red), envelope (orange dashed), JRC permanent core (cyan dotted), chip grid (blue) overlaid on S2 L2A true colour.

### 3c. Three geometries per lake

| Kind | Rule | Status |
|---|---|---|
| **reference_boundary** | Union of all 5 outer rings of the OSM multipolygon relation | PROVISIONAL |
| **permanent_water_core** | JRC GSW v1.3 occurrence ≥ 50 polygonised, patches ≥ 5000 m², intersected with envelope | PROVISIONAL |
| **maximum_extent_envelope** | reference ∪ JRC extent==1 patches whose centroid ≤ 300 m from reference, 50 m open-close smoothing | PROVISIONAL |

Stored in `registry/lakewatch.gpkg` layer `geometries`, and in `data/geometries/lake_geometries.geojson`.

### 3d. Hand corrections and provenance

**No hand corrections were made.** The reference boundary is taken directly from OSM as-is. Segments that visually disagree with the S2 imagery (notably the fragmented west arm of Bellandur and the narrow east spurs of Varthur) are carried forward as-is and flagged for human review. The result is marked **PROVISIONAL**.

---

## 4. Task 2 — Fixed Chip Grid

### 4a. MGRS tiles (VERIFIED)

Both lakes fall in **MGRS 43PGQ** (tile covers 76.84°–77.86°E, 12.56°–13.56°N). Varthur's bounding box also overlaps 43PHQ by 27.7%, but that is the tilted grid's side-overlap — no data gap exists because both tiles acquire on the same overpass. **No lake straddles a tile seam.** Using 43PGQ as the primary tile for all chips.

### 4b. S2-native-grid anchoring

**Why it matters:** if chip origins are not on the S2 pixel grid, every scene requires a fractional-pixel shift when reading a chip, introducing bilinear interpolation artefacts. Identical chip origins across dates → zero resampling needed → chip reads are always integer-aligned.

**S2 10 m grid origin** (VERIFIED from STAC `proj:transform`): `(699960, 1500000)` EPSG:32643.

**Anchoring rule:** `_snap_to_s2_grid(x, y)` rounds `(x − 699960) / 10` and `(1500000 − y) / 10` to the nearest integer, then reconstructs the coordinate. All chip origins verified numerically: `dx = (origin_x − 699960) % 10 < 1e-6` for every chip. ✓

### 4c. Overlap strategy comparison

| Strategy | Chips (B) | Chips (V) | Tokens-in-ref (B) | Edge tokens (B) | Recommendation |
|---|---|---|---|---|---|
| **No overlap** (step = 2240 m) | **3** | **3** | 125 | **0 (0%)** | ✓ **adopted** |
| 50% overlap (step = 1120 m) | 12 | 7 | 464 | 464 (100%) | ✗ rejected |

**Rationale for no-overlap:** 50% overlap produces zero benefit for token coverage (same ground, same classification) but makes every token appear in ≥2 chips — 100% edge tokens — requiring the ownership rule to deduplicate all of them. No-overlap eliminates double-counting by construction. The only downside (fewer training contexts near chip edges) does not apply at inference time.

### 4d. Chip IDs

Format: `{LAKE3}_{ROW:03d}_{COL:03d}` e.g. `BEL_000_001`. Encodes lake prefix and grid position. Stable: boundary edits do not change the grid origin or step, so chip IDs do not change.

**Chip count: 3 per lake (6 total).** All 6 chips verified S2-pixel-aligned. ✓

---

## 5. Task 3 — Token Map

### Token classification rules (explicit, reproducible)

```
ref_overlap = area(token_footprint ∩ reference_boundary) / area(token_footprint)

INTERIOR  : ref_overlap >= 0.95
SHORELINE : 0.05 <= ref_overlap < 0.95
OUTSIDE   : ref_overlap < 0.05
```

Token footprint = 160 m × 160 m axis-aligned box in EPSG:32643.

### Ownership rule

No-overlap grid: each token centroid falls in exactly one chip → that chip owns it. Verified: `is_owned == True` for exactly one chip per token across all tokens. For the 50% overlap variant (not adopted): ownership = chip with the lexicographically smallest `chip_id` among all chips whose geometry contains the centroid.

### Token counts (VERIFIED, `build_summary.json`)

| Lake | Total slots | INTERIOR | SHORELINE | OUTSIDE | Scoring (INT+SH) |
|---|---|---|---|---|---|
| **Bellandur** | 588 | **80** | **78** | 430 | **158** |
| **Varthur** | 588 | **37** | **41** | 510 | **78** |

**Phase 0 estimated ~140 tokens for Bellandur.** Actual INTERIOR count: 80. After SHORELINE inclusion: 158 scoring tokens. The earlier estimate assumed full chip coverage — the real OSM polygon covers only ~24% of the 3-chip bounding area, so OUTSIDE tokens dominate. 80 INTERIOR tokens is sufficient for image-level and sub-zone alerts; 158 total scoring tokens is healthy.

**Varthur: 37 INTERIOR tokens.** This is thin but workable for image-level alerts. The fragmented western arm (narrow spur < 160 m wide) contributes almost no INTERIOR tokens — sub-zone statistics there will be unstable.

### Area check (VERIFIED)

| Lake | Reference area (km²) | Weighted token area (km²) | Gap (km²) | Gap (%) |
|---|---|---|---|---|
| Bellandur | 3.154 | 3.148 | 0.005 | **0.17%** |
| Varthur | 1.543 | 1.540 | 0.003 | **0.21%** |

Gap < 0.25% in both cases. Residual = shoreline tokens with partial overlap (ref_overlap < 1.0) and boundary rounding to the 160 m grid. This is expected and negligible.

### Round-trip test (VERIFIED)

10 random INTERIOR tokens per lake spot-checked: centroid recomputed from `(origin_x + tok_col × 160 + 80, origin_y − tok_row × 160 − 80)` matches stored `centroid_x/y` to < 0.1 m. **10/10 passed.**

---

## 6. Task 4 — Provisional Sub-zones

Sub-zones are defined **purely by geometry** (Y-position relative to reference bounding box). No invented names. Labels are directional until a hydrologist confirms actual inflow/outlet locations.

### Zone rules

```
rel_y = (centroid_y − bbox_south) / bbox_height   [0 = south, 1 = north]

rel_y >= 0.75 AND centroid_x > bbox_mid_x  → NE_INFLOW
rel_y >= 0.75 AND centroid_x <= bbox_mid_x → NW_INFLOW
rel_y <= 0.15                              → S_OUTLET
class == SHORELINE (and not above)         → MARGIN
else                                       → MAIN_BASIN
```

Applied only to owned scoring tokens (INTERIOR + SHORELINE).

### Sub-zone token counts (VERIFIED)

| Lake | NE_INFLOW | NW_INFLOW | S_OUTLET | MAIN_BASIN | MARGIN |
|---|---|---|---|---|---|
| **Bellandur** | 20 | **2** ⚠️ | 22 | 73 | 41 |
| **Varthur** | 9 | — | **2** ⚠️ | 35 | 32 |

⚠️ **Bellandur NW_INFLOW (2 tokens)** and **Varthur S_OUTLET (2 tokens)** are below the 8-token minimum for stable statistics. These zones must be merged with MAIN_BASIN or MARGIN in Phase 3 until boundary corrections add more tokens, or until a hydrologist confirms they represent a distinct inflow/outlet worth isolating.

### Provisional status and review questions

All sub-zones are **PROVISIONAL**. Questions for a hydrologist who knows these lakes:

1. **Bellandur**: The main inflow is from the north-west (Agara→Bellandur canal). Is the NW_INFLOW zone (2 tokens, north-west corner) even capturing the right area, or has the inlet been redirected post-2020 rejuvenation works?
2. **Varthur**: Varthur receives overflow from Bellandur via the east outlet channel. The identified S_OUTLET (2 tokens, south) — is this the actual outlet, or is it the eastern narrow arm?
3. **Both lakes**: The sub-zone boundaries are horizontal strips. Would radial sectors (inlet channel, main open water, outlet channel, margins) be more hydrologically meaningful?
4. **Varthur west spur**: The western fragmented parcels (OSM outer rings with area < 0.1 km²) — are they seasonally connected to the main basin or independent tanks? If independent, they should be a separate lake entry.

---

## 7. Task 5 — Registry

**Format: GeoPackage** (`phase2/registry/lakewatch.gpkg`).

**Justification:** A single binary file holding all spatial layers with proper CRS metadata, versioned in git via a checksum, readable by QGIS/Python/R without extra dependencies. Alternative (GeoJSON + YAML) would require joining across files for every query. GPKG is the cleaner choice for a multi-layer spatial registry.

### Layers

| Layer | Rows | Description |
|---|---|---|
| `lakes` | 3 | One row per lake (+ Hussain Sagar placeholder). Holds season JSON, registry version, geometry checksum. |
| `geometries` | 10 | reference / core / envelope per lake, with source attribution. |
| `chips` | 6 | chip_id, origin, MGRS tile, s2_aligned flag, geometry. |
| `tokens` | 1176 | Full token table: classification, ownership, overlap fractions, sub-zone. |

**Season definition** (stored as JSON in `lakes.season_json`):
```json
{ "summer_months": [3,4,5],
  "baseline_months": [10,11,12,1,2],
  "monsoon_months": [6,7,8,9],
  "monsoon_flag": "cloud-limited — flag but keep scenes",
  "note": "Bengaluru bimodal: summer=Mar-May (evaporation drawdown, avoid open-water-loss confound); baseline=Oct-Feb (post-monsoon, driest sky); monsoon=Jun-Sep (heavy cloud, 0-1 clear scenes expected Jul-Aug)" }
```

**Hussain Sagar placeholder:** row present in `lakes` layer with `lake_id=hussain_sagar`, `osm_rel=PLACEHOLDER_NOT_POPULATED`, `crs_epsg=32644` (UTM 44N, Hyderabad). No chips or tokens populated. CRS difference from Bengaluru lakes is recorded so a future worker knows which UTM zone to use.

**Versioning:** `registry_version=2.0.0` stored in every lakes row. `geom_checksum` = first 16 chars of SHA-256 of reference geometry WKB. Any boundary edit must increment the version and re-run the full pipeline. Old `.gpkg` files are preserved by renaming (`lakewatch_v1.0.0.gpkg`) before overwriting.

### Lookup API (`LakeRegistry` class)

```python
from lakewatch_registry import LakeRegistry
reg = LakeRegistry("phase2/registry/lakewatch.gpkg")

# Which lake / chip / sub-zone / footprint does a token belong to?
t = reg.query_token("BEL_000_001", tok_row=5, tok_col=8)
# → {"lake": "bellandur", "sub_zone": "MAIN_BASIN",
#    "footprint": <shapely Polygon>, "ref_overlap": 0.983, ...}

# Which tokens fall in sub-zone Z?
tokens = reg.query_subzone("bellandur", "MAIN_BASIN")  # → list[dict], 73 tokens

# Summary for a lake
reg.token_summary("varthur")
```

---

## 8. Task 6 — Validation

### 8a. Figures
Overlay figures on S2 true colour (scene `43PGQ 2026-01-27`, cloud 0.9%):
- `figures/bellandur_phase2_overview.png` — 3-panel: boundary+chips / token classes / sub-zones
- `figures/varthur_phase2_overview.png` — same

Visual inspection: OSM reference boundary tracks the dark-water / vegetation pixels in the S2 imagery correctly for the main basins. The Varthur west-arm parcels produce the comb-like pattern visible in the token class panel — those narrow spurs (< 160 m wide) generate only SHORELINE tokens and no INTERIOR tokens, consistent with the low INTERIOR count.

### 8b. Spot-check (10 random INTERIOR tokens per lake)

**20/20 passed.** Footprint centroid recomputed from `(origin_x + tok_col × TOKEN_M + TOKEN_M/2, origin_y − tok_row × TOKEN_M − TOKEN_M/2)` matches stored centroid to < 0.1 m in all cases.

### 8c. Area check

Bellandur: gap 0.005 km² = **0.17%** of reference area.
Varthur: gap 0.003 km² = **0.21%** of reference area.
Both within tolerance. Explanation: SHORELINE tokens have ref_overlap < 1.0 (by definition), and the 160 m grid cannot tile an irregular polygon without some boundary sliver.

### 8d. Round-trip test
`query_token(chip_id, r, c)` for all 20 spot-check tokens returns `token_id` matching the stored value. ✓

### 8e. Unit tests

**Phase 2 tests:** 16/16 pass (`phase2/tests/test_registry.py`).
Tests cover: S2-pixel alignment, snap function, chip-ID format, chip-ID determinism, INTERIOR/SHORELINE/OUTSIDE classification exhaustiveness, correct INTERIOR detection, OUTSIDE detection, no-overlap unique ownership, 50%-overlap deduplication, centroid round-trip, registry API (`query_token`, `query_subzone`, missing-key exception, Hussain Sagar placeholder, all returned tokens owned).

**Legacy Phase 1 tests:** 32/32 pass. No regression. ✓

---

## 9. ASSUMED and UNKNOWN items

| Label | Item |
|---|---|
| ASSUMED | Varthur low JRC occurrence is due to persistent macrophyte/algal mat cover masking open water from Landsat. Not validated against in-situ records. |
| ASSUMED | OSM reference boundary represents the lake body as of the mapping date (unclear; OSM notes say rejuvenation ongoing 2026). The boundary may not reflect the 2025 "partly dry" state reported in news. |
| ASSUMED | Bellandur inflow is from north/NW (matches Agara→Bellandur canal geography), Varthur outlet is to south. Neither verified against hydrological survey. |
| ASSUMED | BOA offset: Earth Search COGs have `boa_offset_applied=True` for PB 05.11 (VERIFIED from STAC property). No additional offset needed for these COGs. |
| UNKNOWN | Whether the 5 outer rings of each OSM multipolygon represent physically distinct sub-basins or mapping artefacts. |
| UNKNOWN | Whether the Varthur western spurs (3 small outer rings) are seasonally connected to the main basin or are independent tanks that should be separate registry entries. |
| UNKNOWN | Actual inflow/outlet channel locations verified on ground. All sub-zone assignments are PROVISIONAL. |
| UNKNOWN | JRC GSW v1.3 ends at 2020. Varthur partial drying reported 2025 is not reflected in JRC data. The permanent core (0.069 km²) may be optimistic for 2025–2026 conditions. |

---

## 10. What needs human review before Phase 3

1. **Boundary review against current imagery**: confirm OSM outer rings include/exclude the right areas, especially Varthur western spurs and Bellandur south outlet channel.
2. **Varthur western spurs**: are they part of the lake or separate? If separate, add as independent lake entries.
3. **Sub-zone inflow/outlet locations**: a person who knows these lakes' plumbing must confirm or correct the N-inflow / S-outlet assignment.
4. **Thin sub-zones**: Bellandur NW_INFLOW (2 tokens) and Varthur S_OUTLET (2 tokens) must either be merged or confirmed as meaningful before Phase 3 uses them for alerts.
5. **JRC occurrence interpretation for Varthur**: confirm that 0.069 km² permanent core is a macrophyte-masking artefact and not a data error (e.g., wrong tile, wrong date range).

---

## 11. Files produced

```
phase2/
├── lakewatch_registry.py          ← full pipeline + lookup API
├── registry/
│   ├── lakewatch.gpkg             ← GeoPackage registry (lakes/geometries/chips/tokens)
│   └── build_summary.json         ← machine-readable summary of all numbers
├── data/
│   ├── boundary_comparison.json   ← IoU, areas, ring counts
│   ├── geometries/
│   │   └── lake_geometries.geojson
│   ├── osm/
│   │   ├── lakes_osm.geojson
│   │   └── relation_dump.json
│   ├── jrc/
│   │   ├── bellandur_occurrence.tif / extent.tif
│   │   └── varthur_occurrence.tif / extent.tif
│   └── s2/
│       ├── scene_meta.json
│       └── preview_43PGQ.jpg
├── figures/
│   ├── bellandur_phase2_overview.png
│   └── varthur_phase2_overview.png
└── tests/
    └── test_registry.py           ← 16 unit tests (all pass)
```

---

## 12. Verdict: Ready for Phase 3?

**Conditionally YES**, with the following gates:

| Gate | Status |
|---|---|
| Registry built, versioned, geometry-checksummed | ✓ DONE |
| Chip grid S2-pixel-aligned, deterministic | ✓ VERIFIED numerically |
| Token classification and ownership unambiguous | ✓ VERIFIED, 16/16 tests pass |
| Area check < 1% gap | ✓ 0.17–0.21% |
| Round-trip spot-check 100% | ✓ 20/20 |
| Existing test suite no regression | ✓ 32/32 pass |
| Sub-zone thin zones flagged | ✓ FLAGGED (NW_INFLOW, S_OUTLET < 8 tokens) |
| Boundary review by human | ⚠️ **PENDING** |
| Sub-zone hydrological review | ⚠️ **PENDING** |
| Varthur west-spur classification | ⚠️ **PENDING** |

Phase 3 (baseline embedding extraction and temporal change detection) can begin on the **Bellandur MAIN_BASIN and NE_INFLOW/S_OUTLET zones** (all ≥ 20 tokens) while the boundary review is in progress, as long as Phase 3 does not emit sub-zone alerts for the thin zones or for Varthur until the reviews are resolved.
