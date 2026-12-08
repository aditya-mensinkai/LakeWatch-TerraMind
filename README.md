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
| `phase3/` | Scene inventory, lake-level QC, chip cutting, observation table, availability audit | v2.2.0 recipe |
| `phase4/` | TerraMind embedding store: 1488 chips × 196 tokens × 768 dims, two layers, lineage + read API | 1.80 GB store |
| `phase5/` | Baseline, drift calibration, confounder tests, absolute indicator layer, held-out check | `PHASE5_REPORT.md` |
| `phase5/registry/lakewatch_v3.gpkg` | Registry **v3.0.0** — adds `water_class`, leaves `class` untouched | supersedes 2.0.0 |
| `phase6/` | Label schema, labelling guide, index pseudo-labels, 419-token labelling kit, frozen splits | **awaiting human labels** |
| `phase6/LABELLING_GUIDE.md` | Annotator-facing guide v1.0.0 | needs two annotators |
| `phase6/ANNOTATOR_INSTRUCTIONS.md` | Handover: exactly what an annotator does | start here |
| `frontend/` | Offline demo app (React 19 + Vite): scroll story, explorer, trust panel, roadmap | working; see `frontend/FRONTEND_REPORT.md` |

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

# 6. Phase 4: design decisions, embed, validate (~1 min on an RTX 3050 6 GB)
python phase4/scripts/run_design.py        # layer / precision / context / edge
python phase4/scripts/run_embeddings.py --bench     # batch-size probe
python phase4/scripts/run_embeddings.py --segment 400
python phase4/scripts/validate.py          # reproducibility, integrity, batch effects
```

The scene pipeline (`phase3/scene_pipeline.py`) is resumable and idempotent: an
existing chip is skipped unless `force=True`, every write is verified by read-back,
and a failed re-cut never destroys a readable chip.

---

## Running the frontend

Node **24.20.0**, npm **11.19.0**. Everything runs offline: no CDN, no tile
server, no analytics. The app is an *explanation and demonstration only* — it is
not connected to any live feed and operates no early-warning service.

```bash
cd frontend
npm install

# 1. the demo data. Reads the frozen artifacts above, writes public/data/ only.
#    Needs the repo-root .venv. Re-run after any pipeline change.
#    The npm script hard-codes .venv/Scripts/python.exe (Windows); on another OS
#    call it directly:  ../.venv/bin/python scripts/export_demo_data.py
npm run data:export        # -> 1037 files, 38.06 MB, SHA-256 per file

# 2. production build, then serve it. This is the build to demo from.
npm run build              # tsc -b && vite build  -> dist/
npm run preview            # http://localhost:4173

# 3. or, for editing, with hot reload
npm run dev                # http://localhost:5173
```

The front-end gates:

```bash
npm run typecheck          # tsc -b
npm test                   # 35 Playwright tests: smoke, lineage, wording, offline, perf
npm run test:offline       # just the "zero non-localhost requests" check
npm run build:single       # one self-contained dist-single/index.html, numbers only
```

**Two port gotchas.** `preview` uses `--strictPort` on **4173** and the Playwright
suite serves itself on **4174**. If either port is taken the command fails rather
than picking another — and a stale server on 4173 will quietly serve an old build.
Check `netstat -ano | grep 4173` before assuming the code is wrong.

**On a fresh clone the map will be empty.** `public/data/imagery/` (992 raster
quick looks, 33 MB) is not in git — the same policy that keeps `phase3/chips/`
and the `.npy` stores out. The tables *are* committed, so the app boots and
validates everything, and the map shows an explicit `DATA NOT EXPORTED` panel
until `npm run data:export` re-cuts the imagery. Run step 1 before demoing.

Written for judges: `frontend/DEMO_SCRIPT.md` (timed 3-minute and 60-second runs),
`frontend/JUDGE_QA.md` (the 15 hardest questions), `frontend/FRONTEND_REPORT.md`
(what is real vs schematic, what is measured, what is still unknown).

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
| `phase4/store/*.npy` | ~1.7 GB | embedding tensors; rebuilt by `phase4/scripts/run_embeddings.py`. The small `manifest.json` / `metadata.parquet` / `progress.json` lineage files *are* committed |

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

- **Phase 3 verdict: feasible with changes.** Phase 0 condition 1 is not met — the
  best Oct–Feb baseline year is 2018–19 with **19** clear baseline-quality scenes
  and the most recent year has 13, against a threshold of "about 20" — so the
  Phase 0 descope ladder applies: *monsoon-excluded design only*. See
  [`phase3/PHASE3_REPORT.md`](phase3/PHASE3_REPORT.md).
- **Phase 4 verdict: ready for Phase 5, with one required change.** The
  batch-effect audit found that `year` and `processing_baseline` explain *more*
  embedding variance than surface type, and satellite is recoverable at 0.671 vs
  0.480 chance. Whether that is sensor drift or real multi-year lake change is
  UNKNOWN with only 4 chips containing INTERIOR tokens. Phase 5 must control for
  it (within-year comparisons, or regressing out the per-year mean) rather than
  score drift straight off these embeddings. See
  [`phase4/PHASE4_REPORT.md`](phase4/PHASE4_REPORT.md) §5.4 and §9.
  *Answered in Phase 5:* the drift score is **not** satellite-driven
  (Mann-Whitney p = 0.590) and area/era-matched banks do not reduce it; the
  surface block explains ~3× the acquisition block's variance. But regressing out
  the per-era token mean **as literally worded destroys the signal** — a token
  sits at cosine 0.90 with its own era mean. See
  [`phase5/TASK4_CONFOUNDERS.md`](phase5/TASK4_CONFOUNDERS.md).
- **Phase 5 verdict: complete, with low power.** Bellandur only. 73 baseline
  scenes, 22 CORE scoring tokens (one chip, ESS ≈ 8.1 scenes), drift method
  `L5-rolling-knn5-mean`, change threshold 0.40 = the midpoint of an **empty band**
  in the baseline drift distribution (0.302–0.491). Held-out (2024-10…2026-11):
  the drift score fires on 13 of 18 scorable scenes and the independent 10 m
  absolute layer shows the **2023-24 recovery did not persist** — 0 of 34
  held-out scenes reach OPEN_WATER. See
  [`phase5/PHASE5_REPORT.md`](phase5/PHASE5_REPORT.md).
- **The registry defect is fixed in v3.0.0.** 32 of 80 owned `INTERIOR` tokens
  were land — every token of `BEL_001_000` has `core_overlap == 0` and is
  water-like in 0 of 76 scenes, because `class` was assigned from the OSM polygon
  (4.07× the JRC permanent-water core). Use `water_class`, not `class`, as the
  scoring set. Phase 2 is unedited; v3 is written by `phase5/registry_v3.py`.
- **Two factors Phase 4 §9 named cannot be tested at all:** `relative_orbit` is
  constant across every baseline scene and `glint_flag` is never true, so view
  angle and glint have no variation in the archive. Store view zenith/azimuth and
  a real glint flag before making operational claims.
- **A frozen baseline bank goes blind ~22 months after the baseline ends** —
  16 of 34 held-out scenes are unscorable under the frozen bank. The operational
  bank must expand.
- **Phase 6 verdict: not enough labels to proceed to Phase 7** — and that is the
  only thing missing. Schema v1.0.0, guide v1.0.0, 291 648 pseudo-labelled tokens
  (25.2 % held out as uncertain and never used for training), a 419-token kit
  with inclusion weights and a measured design effect, a frozen date-blocked
  split, and QC machinery proven on synthetic sheets. **The labels are the
  blocker; the annotators are the next step.** See
  [`phase6/ANNOTATOR_INSTRUCTIONS.md`](phase6/ANNOTATOR_INSTRUCTIONS.md) and
  [`phase6/PHASE6_REPORT.md`](phase6/PHASE6_REPORT.md).
- **Index pseudo-labels are circular by construction** and are never a test set:
  a model trained on them can only learn to reproduce MNDWI/NDVI/FAI. They are
  training volume and a stratification guide only, and live in files separate
  from any human label file.
- **`algal_bloom` is not a usable pseudo-label class.** 53.9 % of its index
  labels flip under a ±10 % threshold move — three times the rate of any other
  class, and it halves under the confidence filter. `floating_mat`, which the
  brief predicted would be the rare fragile class, is in fact the **most**
  stable (5.9 %). Bloom stays in the human schema, out of pseudo-label training.
- **Mat and shore vegetation are spectrally indistinguishable** — the same
  `NDVI > 0.4`, `MNDWI < 0` — so the kit shows a 480 m context crop, and the
  water/land boundary is the call the labels are most needed for.
- **Glint is geometrically excluded at this tile.** The view is never closer than
  **26.66°** to the specular sun beam, which is why `glint_flag` is never true.
  *Corrected:* Phase 5 called view angle untestable because `relative_orbit` is
  constant; the incidence angle does exist in the Phase 3 archive, it just spans
  only **0.318°**. Same verdict, better reason.
- **Textbook sample-size maths is wrong here by 15×** unless you cluster it.
  Tokens within one (chip, date) have ICC 0.279; sampling whole chip-dates gives
  a design effect of 17.19, the capped frame gives 1.11.
- **Context dependence is local.** A cloud within 200 m of a lake token moves it
  by ~1.6 %; beyond 500 m the effect is ≤ 0.3 %. No mitigation is applied yet.
- **NE_INFLOW / S_OUTLET do not read as water at 10 m** in any baseline
  season-year. Their geometry is PROVISIONAL (a union of 160 m tokens) and needs
  surveyed channel polygons before any alert is built on them.
- **Varthur was reported partly dry in 2025.** Reported areas (~370 ha Bellandur,
  ~180 ha Varthur) are legal/reported figures, not current water extent.
- Boundaries and sub-zones are **PROVISIONAL** pending review by someone who knows
  the lake's hydrology.
- `hussain_sagar` exists as a documented placeholder row and is deliberately not
  populated.

Claims in the phase reports are labelled **VERIFIED** (with evidence), **ASSUMED**,
or **UNKNOWN**.
