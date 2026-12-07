# LakeWatch — urban lake early warning from Sentinel-2 + TerraMind

An early-warning system for urban lake surface state (floating-vegetation mats,
blooms, froth) built on Sentinel-2 L2A imagery and IBM/ESA **TerraMind 1.0 Base**
embeddings. Pilot lake **Bellandur** (Bengaluru); transfer lake **Varthur**;
Hussain Sagar is a documented placeholder only.

The system answers one question, at sub-zone resolution:

> "Has a named sub-zone of Bellandur shifted from its Oct–Feb baseline toward a
> vegetation-mat / bloom-dominated surface state, within 10 days of a usable
> Sentinel-2 acquisition?"

It cannot support same-day response — the S2 revisit plus monsoon cloud means the
honest cadence is *"schedule intervention before the next growth cycle"*. See
[`scope-lake-early-warning.md`](scope-lake-early-warning.md) for the full scope,
assumptions and the dated ground-truth event table.

---

## Repository layout

| Path | What it is | Status |
|---|---|---|
| `scope-lake-early-warning.md` | Phase 0 scope lock, lake selection, season definition, dated event inventory | DRAFT v0.1 |
| `TerraMind-Sentinel2/` | Inference package: Sentinel-2 GeoTIFF → TerraMind embeddings (CLI + API) | Working |
| `TerraMind-Sentinel2/PREPROCESSING_RECIPE.md` | **The preprocessing contract.** Band order, resampling, the BOA-offset rule, chipping | **v2.2.0** |
| `phase2/` | Lake registry: boundaries, fixed chip grid, token map, sub-zones | v2.0.0 |
| `phase3/` | Scene inventory, lake-level QC, chip cutting, observation table, availability audit | Complete except the report |

Phases build strictly in order: **Phase 0** scope → **Phase 1** recipe/pipeline →
**Phase 2** spatial registry → **Phase 3** time series → *(Phase 4+)* embeddings,
baseline, alerts.

---

## The one thing to read before touching the data

**The Earth Search `sentinel-2-l2a` BOA offset is NOT uniform, and neither STAC
metadata field tells you which convention a scene uses.**

Since processing baseline 04.00 (25 Jan 2022) Sentinel-2 L2A digital numbers carry
a `-1000` offset. A multi-year baseline that crosses that date contains a **false
step change** unless every scene is harmonised. Open water is dark, so this is
critical for lakes.

On the 2017–2026 Bellandur archive (687 scenes):

| `processing_baseline` | `earthsearch:boa_offset_applied` | declared `raster:bands.offset` | scenes | empirical verdict |
|---|---|---|---|---|
| < 4.00 | `False` | `0` | 250 | no offset |
| ≥ 4.00 | **`False`** | `-0.1` | **22** | **4 offset / 18 clean** |
| ≥ 4.00 | `True` | `-0.1` | 414 | no offset |

The 22 scenes split *both ways*, so the flag has no predictive power there.

**The rule (PREPROCESSING_RECIPE.md §3.1), decided per scene, empirically:**

```
OFFSET PRESENT  iff  pooled p1(B04) >= 1000 DN  AND  frac(B04 < 500 DN) <= 0.001
                    (pooled over all of the scene's chips, ~300 000 px)

harmonised_DN = raw_uint16 - 1000   when present
harmonised_DN = raw_uint16          otherwise
```

Measured separation over the archive: clean scenes reach p1 = **902 DN**, offset
scenes start at **1199 DN** — a 297 DN margin. Pre-04.00 scenes can never carry the
offset (it was introduced *with* baseline 04.00), which is a useful guard against
false positives on merely bright dry-season imagery.

**Why this matters, in one number.** Token-level cosine between 2022-01-23 and
2022-02-02 over 1176 real tokens:

| | cos mean |
|---|---|
| uncorrected (the v2.1.0 behaviour) | **−0.182** |
| corrected (v2.2.0) | **0.963** |

Uncorrected, that scene's embeddings pointed *anti*-correlated to their own
neighbours. Details and the full evidence chain:
[`phase3/TASK0_OFFSET_FINDING.md`](phase3/TASK0_OFFSET_FINDING.md).

---

## Running the pipeline

Python **3.14.7**, one venv at `.venv/` in the repo root.

```bash
# 1. dependencies (torch/terratorch are heavy; see the package README for CUDA)
python -m pip install -r TerraMind-Sentinel2/requirements.txt

# 2. unit tests — 63 tests across the three suites, all offline
python -m unittest discover -s TerraMind-Sentinel2/tests -t .   # 32
python phase2/tests/test_registry.py                            # 16
python phase3/tests/test_offset_rule.py                         # 15

# 3. rebuild the spatial registry (Phase 2)
python phase2/lakewatch_registry.py

# 4. re-derive the offset verdict from the chips on disk (Phase 3, offline)
python phase3/scripts/p0_offset_perscene.py
python phase3/scripts/p0_chip_offset_audit.py

# 5. re-cut any chip the audit flags, then refresh the observation table
python phase3/scripts/p3_recut_affected.py --dry-run
python phase3/scripts/p3_recut_affected.py
python phase3/scripts/p3_update_observation_table.py
```

The scene pipeline (`phase3/scene_pipeline.py`) is resumable and idempotent: an
existing chip is skipped unless `force=True`, every write is verified by read-back,
and a failed re-cut never destroys a readable chip.

---

## Data policy

Committed: all code, the registry `.gpkg`, derived tables (`phase3/data/*.csv`,
`*.json`, `*.parquet`), figures, and the evidence logs in `phase3/logs/`.

**Not** committed (see `.gitignore`):

| Excluded | Size | Why |
|---|---|---|
| `/data/` | ~5 GB | raw/interim scene archive |
| `phase3/chips/` | ~1.5 GB | 1488 derived chips; re-cut from source by the pipeline |
| `phase3/data/inventory_raw.json` | ~22 MB | cached STAC dump; regenerate via `scene_pipeline.search_scenes()` |

The pre-correction tables are kept alongside the current ones as explicit
`*_v210_pre_offset_fix.csv` so the pre-v2.2.0 state stays reproducible.

---

## Sources and licences

| Source | Used for | Licence |
|---|---|---|
| **Earth Search v1** (Element84) — `sentinel-2-l2a` | primary imagery, scene search, QC | data: Copernicus Sentinel, free and open |
| Copernicus Sentinel-2 L2A | imagery | ESA/Copernicus, free and open |
| OpenStreetMap | lake outlines, waterways | ODbL |
| JRC Global Surface Water v1.3 | permanent-water core | CC BY 4.0 |

Only **one** STAC collection is used for the baseline (`sentinel-2-l2a`, legacy).
It is **never** mixed with `sentinel-2-c1-l2a`, which has a different
harmonisation contract — c1 items carry no `earthsearch:boa_offset_applied`.

---

## Current state / open items

- **`PHASE3_REPORT.md` (Task 6) does not exist yet.** Tasks 1–5 ran and their
  outputs are in `phase3/data/`; the report was never written.
- **The Phase 0 go/no-go is not currently met.** The best Oct–Feb baseline year is
  2018–19 with **19** clear baseline-quality scenes, against a threshold of
  "about 20"; no year reaches 20. This needs the Task 5 availability audit
  finalised before it becomes a verdict. See `phase3/data/revalidation_v220.json`.
- **Varthur was reported partly dry in 2025.** Reported areas (~370 ha Bellandur,
  ~180 ha Varthur) are legal/reported figures, not current water extent.
- Boundaries and sub-zones are **PROVISIONAL** pending review by someone who knows
  the lake's hydrology.
- `hussain_sagar` exists as a documented placeholder row and is deliberately not
  populated.

Claims in the phase reports are labelled **VERIFIED** (with evidence), **ASSUMED**,
or **UNKNOWN**.
