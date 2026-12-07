# PHASE 3 REPORT — Sentinel-2 L2A time series for Bellandur and Varthur

**Status: COMPLETE. Verdict: FEASIBLE WITH CHANGES — see §12.**
Built 2026-12-03; offset decision corrected and everything downstream re-derived
2026-12-07. Recipe: **v2.2.0**. Registry: **v2.0.0**.

Claims are labelled **VERIFIED** (with evidence shown), **ASSUMED**, or **UNKNOWN**.

---

## 1. Sources and licences

| Source | Role | Licence |
|---|---|---|
| **Earth Search v1** (Element84), collection `sentinel-2-l2a` | primary, for everything | Copernicus Sentinel data, free and open |
| Copernicus Sentinel-2 L2A (ESA) | underlying imagery | free and open |
| Copernicus Sentinel-1 GRD (via Earth Search) | availability audit only — **not processed** | free and open |
| OpenStreetMap | lake outlines, waterways (Phase 2) | ODbL |
| JRC Global Surface Water v1.3 | permanent-water core (Phase 2) | CC BY 4.0 |

**One collection only.** `sentinel-2-l2a` (legacy) is used throughout and is
never mixed with `sentinel-2-c1-l2a`. The c1 collection was checked
(**VERIFIED**): its items carry **no** `earthsearch:boa_offset_applied` property
at all, so mixing would mix two different harmonisation contracts. Coverage of
tile 43PGQ 2017-01 → present by `sentinel-2-l2a`: **VERIFIED** (687 scenes,
2017-01-14 → 2026-11-28).

---

## 2. The offset decision (Task 0)

This is the most consequential result in the phase and it **reversed** the
conclusion of the original run. Full evidence chain:
[`TASK0_OFFSET_FINDING.md`](TASK0_OFFSET_FINDING.md).

The original Task 0 concluded that Earth Search COGs are no-offset for *all*
scenes, from a single pre/post-2022 scene pair — both of which happened to be in
the majority convention. It was wrong.

**VERIFIED: the stored convention is not uniform.** 4 scenes (all Feb 2022) still
carry the un-removed ESA `BOA_ADD_OFFSET` of +1000. Evidence, strongest first:

| check | result |
|---|---|
| Chip histograms for those dates | **0.0 %** of pixels in every chip below 1000 DN; per-chip minima 1092–1282 DN. Every other date: minima 0–283 DN, 8–77 % of pixels below 1000. |
| Shape of the shift | p1, p5, p50 and p95 all move together by ≈ +1000 and back — additive, not a brightness change. |
| Metadata | The 22 `pb≥04.00, flag=False` scenes split **4 offset / 18 clean**; the declared `raster:bands.offset` is `-0.1` for all 436 `pb≥04.00` scenes including the 4 that carry it. Neither field predicts it. |
| Token cosine, 2022-01-23 vs 2022-02-02, 1176 tokens | **−0.182** uncorrected vs **0.963** corrected. |

That last row is the reason this mattered: uncorrected, the scene's embeddings
pointed *anti*-correlated to their own neighbours. This was not a subtle drift.

**Adopted rule** (`PREPROCESSING_RECIPE.md` §3.1):

```
OFFSET PRESENT  iff  pooled p1(B04) >= 1000 DN  AND  frac(B04 < 500) <= 0.001
harmonised_DN = raw_uint16 - 1000 when present, else raw_uint16
```

Pooled over all of a scene's chips (~300 000 px). Measured separation: clean
scenes reach p1 = **902 DN**, offset scenes start at **1199 DN** — a 297 DN
margin. Pre-04.00 scenes can never carry the offset (it arrived *with* baseline
04.00 on 2022-01-25), which guards against false positives on bright dry-season
imagery.

**Metadata that contradicts the measurement is not trusted.** 18 scenes have
`flag=False` (naively "offset present") but empirically clean radiometry
(p1 = 1–362 DN). These are recorded as `DISAGREE_EMPIRICAL_WINS` and their 84
chips downgraded ACCEPT_BASELINE → ACCEPT_ALERT, rather than silently accepted or
silently discarded.

**Remediation applied 2026-12-07:** 24 chips re-cut with −1000; 2 corrupt chip
files repaired (they had been listed as ACCEPT_BASELINE while being unreadable by
GDAL — `ZIPDecode` error); 1462 chips re-tagged from v2.1.0 to v2.2.0 with
`offset_applied=0` (metadata-only, verified pixel-identical: max |Δ red_min| = 0
over 1458 chips after excluding the legitimately re-cut ones). All **1488 chips
read back clean**.

---

## 3. Scene inventory (Task 1)

| | |
|---|---|
| Raw items returned for tile 43PGQ | 929 |
| **Scenes after de-duplication** | **687** unique |
| Duplicate-date re-processings removed | **242** (same acquisition date, different `s2:sequence`; first kept) |
| Range | 2017-01-14 → 2026-11-28 |
| Tile | 43PGQ (covers both lakes) |
| Platform mix | S2B 326, S2A 295, S2C 66 |

Verified: 0 duplicate dates remain in `scene_inventory_qc.csv`.

Recorded per scene: scene_id, tile, datetime (UTC), platform, processing
baseline, sun azimuth/elevation, tile cloud %, the `earthsearch:boa_offset_applied`
flag, the declared `raster:bands` scale and offset, and asset URLs.

**Two fields did not populate as Task 1b intended — both checked 2026-12-07:**

- **Relative orbit is empty for all 687 scenes.** Earth Search exposes **no**
  `sat:relative_orbit` property at all (confirmed against the raw item: the only
  geometry properties are `view:azimuth`, `view:incidence_angle`,
  `view:sun_azimuth`, `view:sun_elevation`). The pipeline asked for a key that
  does not exist. It is, however, trivially recoverable from `s2:product_uri`,
  which encodes `R###`. Parsed for all 929 raw items: **every one is relative
  orbit 19**. A single relative orbit serves tile 43PGQ — expected, since S2A/B/C
  share an orbital plane — so relative orbit is **constant in this dataset and
  cannot be a batch-effect confound** in Phase 4. Evidence:
  `data/relative_orbit_summary.json`, `data/relative_orbit_and_view_angles.json`.
- **View angles are present for only 189 / 687 scenes (27 %)** and are clustered
  by era: absent for 2017–2020, sparse 2021–2024, complete only for 2025–2026.
  Sun elevation and sun azimuth are complete (687/687), so the glint heuristic is
  unaffected, but view geometry is **not available for most of the archive** and
  cannot be used to normalise historical scenes.


---

## 4. Lake-level QC (Task 2)

### 4.1 SCL error rate — **this was never actually done before; it is done now**

Phase 3 Task 2b requires the SCL error rate to be estimated by visually reviewing
a stratified sample of ≥30 scenes, and the acceptance thresholds to be set only
after that. The earlier session **printed** a list of 30 scenes but never reviewed
them, while a comment in `scene_pipeline.py` asserted the review was "VERIFIED".
That claim was unsupported. It is now discharged:

- `scripts/p3_scl_validation.py` renders a true-colour contact sheet of the
  deterministic stratified sample (10 ACCEPT_BASELINE + 10 monsoon + 10 REJECT,
  random_state=42) read straight from the COGs over the Bellandur envelope.
- Figure: [`figures/scl_validation_contact_sheet.png`](figures/scl_validation_contact_sheet.png)
- Per-scene SCL fractions: `data/scl_validation_sample.csv`
- My visual scoring of all 30 panels: `data/scl_validation_scores.csv`

**Result (VERIFIED by eye, 2026-12-07):**

| measure | outcome |
|---|---|
| false-clear (SCL/pipeline calls it clear, imagery is obscured over the lake) | **0 / 10** accepted scenes |
| false-obscured (pipeline rejects, imagery is actually clear) | **0 / 20** rejected scenes |
| obscuration *fraction* accuracy | under-estimated in 2 scenes (2018-06-18 SCL 0.43 vs visually >50 % cloud; 2021-06-27 SCL 0.47 vs ~60 %) — both already REJECT, so no decision changed |

0 errors in 30 scenes gives a 95 % upper bound on the per-scene error rate of
about **10 %** (rule of three). This is a small sample scored by eye on 200 px
panels, so it bounds the error rate rather than measuring it precisely — see
caveat C1.

**C1 (UNKNOWN).** One accepted scene, 2019-03-05, is cloud-free but unusually
bright and washed-out. It is also one of the bright scenes my offset audit had to
rule out as a false positive. It may be thin haze that SCL did not flag. If the
true false-clear rate is concentrated in hazy dry-season scenes, 0/10 does not
capture it.

### 4.2 SCL caveats applied

- **Vegetation is NOT counted as obscured.** Floating hyacinth mats are labelled
  vegetation by SCL, and at these lakes vegetation is frequently the *signal*, not
  an obstruction. Accepted scenes show vegetation fractions of 0.28–0.76 — treating
  that as cloud would have rejected almost the entire baseline.
- **Dark area (2) and low-probability cloud (7) are NOT counted as obscured.**
  Dark, eutrophic water is routinely mislabelled as shadow/dark area, and class 7
  has a high false-positive rate over dark water.

### 4.3 Thresholds chosen, and why

| status | rule |
|---|---|
| `ACCEPT_BASELINE` | obscured fraction over the lake ≤ **0.10** |
| `ACCEPT_ALERT` | obscured fraction ≤ **0.25** |
| `REJECT` | > 0.25, or a reason code |

Justification: the threshold was set *after* the §4.1 review showed SCL does not
false-obscure these lakes once vegetation/dark-area/cloud-low are excluded, so a
tight 0.10 buys real confidence at low cost. The 0.10/0.25 pair is **ASSUMED**
to be well-placed — it is supported by the visual review but not yet by an
outcome-based test.

Glint is a **heuristic** flag from sun/view geometry (`GLINT_RISK_SUN_EL_MAX=55°`),
not a measurement: **ASSUMED**.

Final inventory after all corrections: **REJECT 439, ACCEPT_BASELINE 204,
ACCEPT_ALERT 44**.

---

## 5. Chip cutting (Task 3)

| | |
|---|---|
| Accepted scenes chipped | 248 (204 baseline + 44 alert) |
| Chips per scene | 6 (3 Bellandur + 3 Varthur) |
| Chip files | **1488** |
| Read-back verified | **1488 / 1488** |
| REJECT scenes | never chipped; logged with reason |

Each chip is a 224×224×12 GeoTIFF at 10 m (2.24 km), pixel-aligned to the native
Sentinel-2 grid (alignment asserted on every chip, never assumed), with embedded
tags: chip_id, scene_id, datetime, processing baseline, `offset_applied`,
`offset_status`, the empirical p1/dark-fraction evidence, recipe version,
collection, origin, CRS and coverage.

The job is resumable and idempotent — finished chips are skipped, writes go to a
temp file and are read back before publication, and a failed re-cut never
destroys a readable chip.

---

## 6. Observation table (Task 4)

1488 rows, one per (scene, chip), in `data/observation_table.parquet` and `.csv`
with `data_dictionary.json`. Columns include lake_id, chip_id, scene_id, datetime,
season flag, processing baseline, `boa_offset_applied`, **`offset_applied`**,
**`offset_status`**, **`offset_p1_red`**, **`offset_dark_frac`**, qc_status,
qc_reason, lake-level SCL fractions, glint flag, chip coverage,
**`chip_verified`**, file path, checksum, recipe version and source.

REJECT scenes are kept in the scene inventory with their reason codes so the
thresholds can be revisited; they are absent from the chip table because no chip
exists for them.

---

## 7. Availability audit (Task 5)

### 7.1 Usable Oct–Feb scenes per winter year

Both lakes sit in tile 43PGQ, so they share the same scene pool.

| winter year | ACCEPT_BASELINE | incl. ACCEPT_ALERT |
|---|---|---|
| 2016–17 | 4 | 4 |
| 2017–18 | 9 | 9 |
| **2018–19** | **19** | **23** |
| 2019–20 | 8 | 9 |
| 2020–21 | 11 | 12 |
| 2021–22 | 8 | 10 |
| 2022–23 | 10 | 11 |
| 2023–24 | 11 | 12 |
| 2024–25 | 7 | 13 |
| 2025–26 | 13 | 13 |
| 2026–27 | 6 | 6 |

Heatmaps: `figures/bellandur_availability_heatmap.png`,
`figures/varthur_availability_heatmap.png`.

### 7.2 Go/no-go test

Phase 0 condition 1: *"≥ ~20 clear L2A acquisitions over Bellandur across Oct–Feb
of at least one **recent** year, and a workable monsoon S1 cadence."*

- **S2 half: NOT MET.** No year reaches 20 on ACCEPT_BASELINE. The best is
  2018–19 with **19**. Restricting to recent years (2019–20 onward) the maximum is
  **13** (2025–26). Including ACCEPT_ALERT, only 2018–19 reaches 20+ (23).
- **S1 half: MET.** Monsoon S1 acquisitions average 2.3–2.7 per month across
  Jun–Sep — a workable cadence.
- Longest gap between usable scenes per year is **60–195 days**; the shortest is
  2022 (60 d), the worst 2021 (195 d).

**Monsoon is effectively unobservable by S2.** Honest counts: the Jul–Aug months
produce near-zero usable scenes in most years, matching the Phase 0 expectation of
0–1 clear scenes per month.

### 7.3 Event reachability

| event date | type | nearest before | d | nearest after | d | observability |
|---|---|---|---|---|---|---|
| 2015-05-01 | froth/fire | — | — | 2017-01-14 | 624 | **unobservable** (pre-dates dependable L2A) |
| 2017-02-01 | fire | 2017-01-24 | 8 | 2017-02-03 | 2 | **observable** |
| 2017-08-17 | froth | 2017-05-14 | 95 | 2017-11-10 | 85 | **unobservable** (monsoon) |
| 2018-06-20 | hyacinth 60 % | 2018-05-29 | 22 | 2018-09-06 | 78 | **unobservable** (monsoon) |
| 2018-09-26 | froth | 2018-09-11 | 15 | 2018-10-11 | 15 | marginal → classed unobservable |
| 2023-10-17 | fish kill | 2023-10-10 | 7 | 2023-10-20 | 3 | **observable** |

**Only 2 of 6 dated events are cleanly observable by Sentinel-2**, and both are
outside the monsoon. The 2015 event pre-dates dependable L2A coverage entirely.
This is a hard limit on any claim of event attribution: the ground-truth table
cannot be validated against imagery for 4 of its 6 entries.

### 7.4 Sentinel-1 audit (availability only — no S1 processing)

120 months audited, 2–3 acquisitions per month throughout. Mean per monsoon month:
Jun 2.5, Jul 2.6, Aug 2.3, Sep 2.7. Orbit and direction consistency recorded in
`data/s1_audit.csv`.

**S1 would materially fill the monsoon gap** — 2–3 looks per month versus ~0 for
S2 in Jul–Aug. This confirms the Phase 0 recommendation to pull S1 into scope
early. It has **not** been done here.

### 7.5 Usable baseline window

- Strict (ACCEPT_BASELINE): **204 scenes**, 2017-01-14 → 2026-11-23.
- Including ACCEPT_ALERT: **248 scenes**, same range.
- Best single baseline window: **winter 2018–19** (19 strict / 23 wide).
- Most recent comparable: **winter 2025–26**, 13 strict.

---

## 8. Storage used

| item | size |
|---|---|
| `phase3/chips/` (1488 GeoTIFFs) | **1.5 GB** |
| `phase3/data/` (tables, JSON, raw STAC cache) | 25 MB |
| `phase3/figures/` | 144 KB |

**The Phase 3 disk estimate was wrong.** `p3_chips_and_audit.py` assumed deflate
≈ 3:1 and predicted ~0.48 GB for the baseline chips. Actual is ~1.03 MB per chip
against 1.2 MB raw — a compression ratio of only **~1.16:1**, because L2A
reflectance data is high-entropy. The estimate was optimistic by roughly **2.6×**.
For any future scaling, budget ~1 MB per chip.

---

## 9. ASSUMED and UNKNOWN register

| # | item | label |
|---|---|---|
| A1 | View geometry (azimuth/incidence) exists for only 27 % of scenes, clustered 2021+; the glint flag uses sun geometry only | **ASSUMED** |
| A6 | Relative orbit is not stored (empty for all 687 scenes) but is derivable from `s2:product_uri` and is constant (R019) across the dataset | **VERIFIED** — but any consumer expecting the column will find it empty |
| A2 | Glint threshold of 55° sun elevation | **ASSUMED** |
| A3 | QC thresholds 0.10 / 0.25 — supported by §4.1 review, not by an outcome test | **ASSUMED** |
| A4 | Lake polygons and sub-zones are PROVISIONAL (Phase 2), inherited here | **ASSUMED** |
| A5 | Rainfall/turbidity flag (CHIRPS/IMD/GPM join) was **not** implemented | **UNKNOWN** |
| C1 | Possible thin haze in dry-season scenes not flagged by SCL (§4.1) | **UNKNOWN** |
| U1 | Whether terrain correction / BRDF effects add a residual step across 2017–2026 | **UNKNOWN** |
| U2 | Whether `sentinel-2-l2a` will continue to be updated, or be frozen in favour of `c1-l2a` | **UNKNOWN** |
| U3 | Per-pixel SCL accuracy over the lake specifically (the review scored whole-panel, not per-pixel) | **UNKNOWN** |

---

## 10. Token and sub-zone counts (from the Phase 2 registry)

| lake | INTERIOR | SHORELINE | OUTSIDE | owned total |
|---|---|---|---|---|
| Bellandur | **80** | 78 | 430 | 588 |
| Varthur | **37** | 41 | 510 | 588 |

**Phase 0 estimated ~140 tokens for Bellandur.** After the INTERIOR (≥95 % inside
the reference boundary) rule and shoreline exclusion, **80 remain** — 57 % of the
estimate. Varthur has only **37**.

That is thin for sub-zone statistics. Bellandur's sub-zones are
MAIN_BASIN 73, MARGIN 41, S_OUTLET 22, NE_INFLOW 20, **NW_INFLOW 2**; Varthur's
are MAIN_BASIN 35, MARGIN 32, NE_INFLOW 9, **S_OUTLET 2**. Two zones
(NW_INFLOW, Varthur S_OUTLET) are below the ~8-token floor for stable statistics
and should not be reported as separate alert zones.

---

## 11. What needs human review

1. **The four lake boundaries and all sub-zones** — PROVISIONAL since Phase 2;
   needs someone who knows Bellandur/Varthur hydrology.
2. **The 18 metadata-disagreement scenes** (84 chips) — radiometry is fine, the
   STAC flag contradicts it. Confirm we are right to keep them as ACCEPT_ALERT.
3. **C1** — the bright/hazy dry-season scenes. Worth a targeted look before they
   anchor a baseline.
4. **The Phase 0 condition 1 shortfall** — a scope decision, not a technical one.

---

## 12. Verdict

> **FEASIBLE WITH CHANGES.**

**Why not "not feasible":** the imagery pipeline works end to end and is now
reproducible and audited (1488/1488 chips verified, 687 scenes inventoried, one
harmonisation rule applied everywhere and recorded on every chip), SCL QC is
empirically sound over these lakes, and S1 offers a real monsoon workaround.

**Why not plain "feasible":** Phase 0 condition 1 is **not met**. No recent
Oct–Feb winter year reaches ~20 clear scenes; the recent maximum is 13, and the
best year overall is 2018–19 with 19. Only 2 of 6 dated ground-truth events are
cleanly observable by Sentinel-2.

**Descope rung (Phase 0 ladder, §7):**
Condition 1 failed → *"Bengaluru → drier-climate lake **or monsoon-excluded design
only**."* Since the pilot must stay at Bellandur/Varthur, the applicable branch is
**monsoon-excluded design only**, which the Oct–Feb baseline window already
implements — but it must be adopted explicitly, with two consequences accepted:

1. Alerts are only issued from Oct–Feb baseline-quality scenes; Jun–Sep is
   observation-only, not baseline. Monsoon conditions cannot be alerted on from
   S2 at all.
2. With a recent-year maximum of 13 baseline scenes, a *single-year* baseline is
   statistically thin. Either pool the baseline across several winter years, or
   state plainly that the baseline is multi-year.

**Two changes that would move this to a clean GO:**
- Bring Sentinel-1 into the baseline (2.3–2.7 acquisitions/month in monsoon,
  already audited) — the strongest descope-avoidance move available.
- Re-examine condition 1 itself: "~20 in one recent year" may be the wrong test
  for a multi-year climatological baseline. That is a Phase 0 scope decision, not
  a Phase 3 finding, so it is flagged rather than assumed.

---

## Evidence index

| file | content |
|---|---|
| `TASK0_OFFSET_FINDING.md` | offset evidence chain |
| `data/offset_perscene.csv` | per-scene offset verdicts, all 687 scenes |
| `data/chip_offset_audit.csv` | per-chip min-DN audit, all 1488 chips |
| `data/revalidation_v220.json` | baseline counts before/after, token cosine |
| `data/recut_affected.csv` | the 26 chips re-cut, with verification |
| `data/retag_report.json` | provenance re-tag: 1462 retagged, 0 failed |
| `data/scl_validation_sample.csv` | SCL fractions per sampled scene |
| `data/scl_validation_scores.csv` | my per-scene visual scoring |
| `figures/scl_validation_contact_sheet.png` | the 30-scene contact sheet |
| `data/relative_orbit_summary.json` | relative orbit derived (R019, constant) + view-angle availability |
| `data/relative_orbit_and_view_angles.json` | per-scene geometry for all 929 raw items |
| `logs/*.log` | raw output of every offset check |
| `logs/pip_install_pystac_client.md` | package install record |
