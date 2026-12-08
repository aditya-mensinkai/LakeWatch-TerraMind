# FRONTEND_REPORT.md

**LakeWatch — offline demonstration front end.**
Built 2026-12-08. React 19 + Vite + TypeScript, no network at runtime.

This report states what was built, what each claim rests on, and what is still
unknown. Where a number appears it is a measured number, and the measurement
command is given. Where a number does not exist, the line says *not measured*
rather than guessing.

---

## 1. What this is

An offline web application that explains the LakeWatch pipeline end to end to a
non-specialist in about three minutes, and lets a sceptical viewer interrogate
every number on screen.

Its scope statement is taken from the repository and rendered in the Trust panel:

> **EXPLANATION AND DEMONSTRATION ONLY.** This application explains the pipeline.
> It is not connected to any live feed, sends nothing, and does not operate an
> early-warning service.
> — `public/data/limits.json` → `mode.detail`

It is **not** an early-warning service, and the phrase "early warning" appears in
the UI only with that caveat attached (enforced by `tests/wording.spec.ts`).

---

## 2. Real vs schematic

Rule 2 of the brief: anything schematic carries a **SCHEMATIC** tag. The split is:

| Element | Status | Evidence it is real |
|---|---|---|
| Time-lapse stills (S0) | **REAL** | 992 `.webp` quick looks over 248 dates (true colour, false colour, mask, and one thumbnail each); each frame drawn from an actual scene date |
| Scene list (S1) | **REAL** | `scenes.json`, from `phase3/data/scene_inventory_qc.csv` — accepted and rejected alike |
| Availability heatmap (S2) | **REAL** | `timeseries.json` → `visibility` |
| Harmonisation compare (S3) | **REAL** | `harmonisation.json`, from `phase3/data/offset_perscene.csv`; threshold 1000 DN, margin 297 DN |
| Chip grid (S4) | **REAL** | Chip footprints from `registry.geojson`; 224 px at 10 m |
| Drift panel, token inspector (S6) | **REAL** | `tokens.json` → `drift_u16`, recomputed from `phase4/store/tokens_L5.npy` with the frozen scorer |
| State + rules flow (S7) | **REAL** | `rules.json` (verbatim from `phase8/rules_config.json`) and `timeseries.json` |
| Alert cards (S8) | **REAL payloads, ILLUSTRATIVE replay** | `alerts/index.json`; every card carries the badge *Illustrative replay, not validation* |
| Trust panel, roadmap (S9, S10) | **REAL** | `limits.json`, `phase_status.json`, `tests_summary.json`, `labels.json` |
| Orbit diagram (S1) | **SCHEMATIC** | Tagged. Shows the revisit concept, not a real ground track |
| TerraMind block diagram (S5) | **SCHEMATIC** | Tagged. Shows the frozen model's role; the 768-d vectors it draws are real |
| "Why lake surface matters" cards (S0) | **SCHEMATIC** | Tagged explicitly in S0 with a callout |

Nothing in the application is generated randomly. There is no placeholder
content and no lorem ipsum. `tests/lineage.spec.ts` walks every number rendered
in the DOM back to a `file#field` path in `provenance.json`.

---

## 3. Data exported

`frontend/scripts/export_demo_data.py` is **read-only on the repository**. It
reads frozen artifacts and writes `frontend/public/data/`.

**Verified** by `public/data/manifest.json`:

```
n_files     1037
total_bytes 38062656   (38.06 MB, under the 60 MB ceiling)
generated_utc  2026-12-08
```

| Group | What it is | Count |
|---|---|---|
| `imagery/` | true-colour, false-colour, mask and thumbnail `.webp` quick looks over 248 dates, plus `index.json` | 993 |
| `alerts/<id>/` | payload + `geometry/{areas,tokens_4326,tokens_utm,zones}.geojson` + 2 quick looks | 30 files, 6 alerts |
| `alerts/index.json` | history, held-out replay, 5 sample payloads | 1 |
| `registry.geojson` | lake polygon, chip footprints, token grid, CORE outline, zones | 1 |
| `embedding_viz.json` | 2D projection of the frozen embeddings (1.58 MB) | 1 |
| `timeseries.json` | 248 observations, reference levels, changepoints, visibility | 1 |
| `tokens.json` | 248 dates × 22 CORE tokens: `drift_u16`, `mndwi_i16`, `ndvi_i16` | 1 |
| `harmonisation.json` | per-scene offset decision + series | 1 |
| `scenes.json` | every scene the search returned | 1 |
| `rules.json`, `labels.json`, `limits.json`, `perf.json`, `phase_status.json`, `tests_summary.json`, `provenance.json`, `frozen_manifest.json` | small summary files | 8 |

Every file ships a `source` field naming the repository artifact it came from,
and every file carries the attribution `Contains modified Copernicus Sentinel
data 2017-2026`.

### 3.1 Four data-correctness bugs found and fixed at the source

These were found by looking at what was actually drawn, not by reading the code.

**a. `registry.geojson` declared EPSG:4326 and shipped EPSG:32643 metres.**
The file's own `crs` field said WGS84; the coordinates were UTM 43N. Consequence:
every MapLibre vector layer (token grid, chip boundaries, core outline, zones)
drew off-map and was invisible. Found by forcing `tokens-fill` to opaque magenta
and seeing nothing paint, then `querySourceFeatures` returning 0. Fixed in
`export_registry()`'s `add()` by reprojecting with
`gpd.GeoSeries([geom], crs="EPSG:32643").to_crs("EPSG:4326")`. A full re-export
restored `manifest.json` to 1037 files / 38.06 MB.

**b. Token drift smeared across three chips.** `tok_index` (`row*14 + col`) is
unique only *within* a chip, but the map decorator treated it as globally
unique, so the 22 scoring tokens' drift values painted onto the same cell
position in all three chips. Fixed in `MapView.tsx` by gating the `scored`
property on `chip_id === SCORING_CHIP` and reading drift only for those cells.

**c. "No state computed" rendered as "state uncertain".** The export records a
lake state for the **34 held-out dates only**; the other **186 of 220** series
dates carry none. In MapLibre a `match` expression on a null falls through to its
default colour, and the state overlay's default was `#5d7484` — the same grey as
a *recorded* `UNCERTAIN` state. So on 186 dates the overlay said "the lake state
was uncertain" when the truth was "no state was computed for this date".

Fixed by adding a `hasState` property in `MapView.tsx` and requiring
`['all', scored, hasState]` before painting. Dates without a state now paint
nothing, and a **lake state legend** appears whenever the state overlay is on,
stating the coverage in words:

> A state is recorded for **34 of 248** dates — the held-out window. On the other
> dates nothing is painted, because no state was computed for them and an
> unrecorded state is not the same as an uncertain one. The metrics panel derives
> a state for those dates from the frozen thresholds, at lake level.

That last sentence matters: the metrics panel already labelled its derived value
*"derived from the frozen thresholds"*, so the map and the panel now agree
instead of contradicting each other. Asserted in `tests/smoke.spec.ts`, and
checked by eye at both ends:

| Date | Recorded state? | What the overlay paints |
|---|---|---|
| 2019-02-18 (baseline-fitting) | no | nothing — verified on screen |
| 2026-11-23 (held-out) | yes, `COVERED` | the 22 CORE tokens in the cover green — verified on screen |

Screenshots: `_shots/state-overlay-heldout.png`, `_shots/state-legend.png`.

**d. Clicking a token outside the scoring set produced a blank inspector.** It
now renders `cell rN cN` and the explanation that drift and the index layer are
computed for the 22 CORE tokens only.

### 3.2 What is tracked, and what is regenerated

The repository root `.gitignore` already draws this line and documents it: large
regenerable rasters stay out of git (`/data/` at 5 GB, `phase3/chips/` at 1.5 GB,
`*.npy` at 1.7 GB), while small derived tables and evidence are committed on
purpose (`phase2/data/`, `phase3/data/`, the phase 9 payloads and quick looks).
`frontend/.gitignore` follows the same rule.

| | In git | Size |
|---|---|---|
| `public/data/*.json`, `registry.geojson`, `alerts/*/payload.json`, `alerts/*/geometry/` | **yes** | 6.3 MB |
| `public/data/imagery/` — 992 raster quick looks | no | 33 MB |
| `public/data/alerts/*/quicklook/` — 12 PNGs | yes, currently | 3.8 MB |
| `_shots/*.png` — 30 screenshots | no | 13 MB |
| `_perf/` — measured by `tests/perf.spec.ts` | no | 4 kB |
| `_shots/README.md`, `_shots/*.mjs` | **yes** | — |

So a clone boots, validates every table against its Zod schema, and runs the
whole story — with the map showing its explicit `DATA NOT EXPORTED` panel until
`npm run data:export` re-cuts the imagery. That path is not an accident: it is
the same path the single-file build takes, and it is tested.

**A bug this exposed, now fixed.** The trust panel's verifier hashed twelve
`.webp` files and treated an unreadable one as a hash `MISMATCH`. In a build
without imagery that reported twelve integrity failures that did not exist —
exactly the kind of false alarm this project is built to avoid. `VerifyButton`
now has three outcomes: `match`, `mismatch` (readable, hash disagrees — the only
failure), and `absent` (could not be read). Asserted by `smoke.spec.ts` →
*"verification reports absent imagery as absent, not as a mismatch"*, which
aborts the `.webp` requests and checks that the summary still reports
`all-match` and says *"not present in this build"*.

---

## 4. Honesty surface

Every honesty fact from the brief is present in the UI **and** traced to a file.

| Fact | Where it appears | Source |
|---|---|---|
| Phase 10 verdict **NOT READY** | Header strip, Trust panel | `limits.json` → `verdict_phase10` |
| Silence defect, 257 days, no alert when no usable scene | Header strip, Trust panel, roadmap | `limits.json` → `L2` |
| No ground truth; accuracy/precision/recall/lead time **UNKNOWN** | Header strip, S9, Trust panel, roadmap | `limits.json` → `L3` |
| 722 of 756 days without observation; ~1 look per 23 days | S2 caption, Trust panel, roadmap | `timeseries.json` → `visibility` |
| Regime changed 2019–2020 → "vegetation-like cover" | S0, S7 | `timeseries.json` → `changepoints` |
| "hyacinth" never used; no cause stated | Everywhere | enforced by `tests/wording.spec.ts` |
| Sample alerts are **ILLUSTRATIVE REPLAY, NOT VALIDATION** | Every alert card | `alerts/index.json` → `label` |
| TerraMind licence **UNKNOWN** | Trust panel §f | `limits.json` → `licensing.terramind` |
| Proprietary reference imagery used internally, never shown | Trust panel §f | `phase6/LABELLING_GUIDE.md` via `limits.json` |

The brief quoted "93%" for unavailable days. The exported files do not support
that figure; the derived value is 95.5% (722 / 756). The UI prints the value it
can source and `limits.json` → `L5` records the discrepancy with its cause.

### 4.1 TerraMind licence — stated as unknown

Rule 4 asks to check the licence in the repo and state it. The repository's
licence table (`README.md` §*Sources and licences*) covers Earth Search,
Copernicus, OpenStreetMap and JRC. **TerraMind is not in it, and no TerraMind
licence string exists anywhere in the repository.** The UI therefore prints:

> IBM-ESA TerraMind 1.0 Base (`terramind_v1_base`). Licence: **NOT STATED IN THIS
> REPOSITORY — UNKNOWN.** Model card: `ibm-esa-geospatial/TerraMind-1.0-base`.

No licence was invented.

---

## 5. No external imagery, no external anything

Rule 3 and Rule 5.

- MapLibre is initialised with an **empty style**. There is no basemap, no tile
  URL, and no raster tile source of any kind. The only sources are the local
  `.webp` mosaics and local GeoJSON.
- Esri, Google, Bing and Maxar strings appear in the build **only** in the Trust
  panel's disclosure that those products were used internally for labelling
  design and are not shown. `tests/wording.spec.ts` asserts that the sentence
  naming them is negated.
- Fonts are self-hosted via `@fontsource-variable/ibm-plex-sans`,
  `@fontsource/ibm-plex-mono` and `@fontsource/space-grotesk`. No CDN, no
  `fonts.googleapis.com`.
- No analytics of any kind.

**The test that fails if any request leaves localhost** is
`tests/nonetwork.spec.ts`. It intercepts every request across all four views,
judge mode, the help overlay and a full story scroll, and asserts the hostname is
always `localhost`. It additionally asserts the tour was **not vacuous**: it
requires that local requests to `manifest.json` and to `imagery/` were actually
observed. So a run that loaded nothing would fail rather than pass.

---

## 6. Tests

### 6.1 Front-end suite — 35 tests

```
npm test          # playwright test
```

**Result: 35 passed (1.8 m).** Verified on 2026-12-08 against a production build
served by `vite preview`. The web server is started by `playwright.config.ts`,
which builds `dist-test/` from scratch and runs `--strictPort`, so the suite can
never silently test a stale bundle.

| File | What it proves |
|---|---|
| `smoke.spec.ts` | All 11 story sections render with a drawn visual; explorer interactions work, including projecting a real scoring token through the live map and clicking it; trust SHA-256 verification passes; roadmap, judge mode, help, keys 1–4; 1920×1080, 1366×768, 390×844; reduced motion |
| `lineage.spec.ts` | Every rendered number resolves to a `file#field` in `provenance.json` |
| `wording.spec.ts` | No unnegated "hyacinth", no causal claim, no bare accuracy claim, no naked "early warning" |
| `nonetwork.spec.ts` | Zero non-localhost requests, and the app really did load local data |
| `perf.spec.ts` | Paint timings and frame timings; writes `_perf/perf-measured.json` |

Eight further tests under `@smoke reported defects` are regressions for the six
defects below; §6.4 says what each one pins down.

Two notes on how these tests were made honest rather than merely green:

- The number regex in `lineage.spec.ts` originally used `\b\d`, which never
  matches after a letter — and `innerText` concatenates spans, so the DOM reads
  `water39.9%`. The first version passed vacuously. It now uses
  `/\d+\.\d{2,}|\d{4,}/g` with a year exclusion.
- S7, S8 and S10 contain no `<svg>`, `<canvas>` or `<img>`. Asserting on those
  would have been meaningless; they assert a `[data-story-visual]` bounding-box
  height > 180 px instead, and the drawn-visual assertions are limited to S0–S6.

### 6.2 Pipeline suites — 164 tests

From `tests_summary.json`, a real run on 2026-12-08:

| Suite | Passed | Failed |
|---|---|---|
| Phase 2 registry | 16 | 0 |
| Phase 3 offset rule | 15 | 0 |
| Phase 4 embedding store | 20 | 0 |
| Phase 8 alert rules | 20 | 0 |
| Phase 9 output layer | 26 | 0 |
| Phase 9 hardening | 34 | 0 |
| Phase 11 conformance | 13 | 0 |
| **Total** | **164** | **0** |

`tests_summary.json` carries its own caveat, and it is quoted in the UI:

> These are unit and conformance tests. They are **NOT** accuracy measurements:
> no ground truth exists, so no test here can measure precision or recall.

### 6.3 Frozen-file gate (Rule 6)

```
python phase9/scripts/p9_precommit.py
[pre-commit] frozen manifest OK (12 artifacts)
```

Verified **before** the export work and **after** all front-end work. The
exporter opens every pipeline artifact read-only and writes only inside
`frontend/public/data/`.

---

### 6.4 Six front-end defects reported from a judge walkthrough

Found by walking the app in judge mode, all six fixed, all six now pinned by a
test. They are listed because the pattern matters: **five of the six had a single
root cause**, and it was not in the section that appeared broken.

The root cause: the S0 hero started its time-lapse when it first scrolled into
view and **never stopped it**. `advance` drives the app-wide observation date, and
every later visual is keyed to that date, so the date ticked on for the whole
visit at ~900 ms per step. Nothing below the hero was wrong; it was being reset
underneath the reader.

| # | What a viewer saw | What was actually wrong |
|---|---|---|
| 1 | "the orbit diagram is not working" | The satellite was animated with a bare `rotate()` about the diagram's centre. A rotation about the centre does not follow an ellipse — it traces a **circle of radius 24** (the satellite's own distance from that centre), so the body jittered in a small ring in the middle of the panel, nowhere near the drawn orbit, while its swath cone stayed behind at a fixed place. It now translates along points sampled from the same ellipse that is drawn, and the cone and nadir line ride with it. |
| 2 | "in this box SUN-SYNCHRONOUS all the text are clustered and touching" | The mission parameters were a 54-character monospace line **inside the viewBox**, running the full width of the drawing and straight under the SCHEMATIC badge and the geometry chip. They are now a wrapping row in normal flow below the drawing, so they cannot collide at any width. |
| 3 | "why no image is showing in rejected 2017-06-03" | Nothing was broken: that pass failed quality control *before* chipping, so no image exists. The empty tile was truthful but carried no evidence. The space now holds the measurement that rejected it — the obscured fraction, drawn against the boundary the inventory itself shows (worst accepted 23.6%, best rejected 25.0%). |
| 4 | "bands are not getting showed" | The `BANDS` chip was a provenance chip misread as a view toggle, and it was **mislabelled**: it pointed at `imagery/index.json#dates`, not at the bands. A `bands` entry was added to the provenance registry, and the band is now stated on screen — the chart is the red band, true colour is `B04,B03,B02`, false colour `B08,B04,B03`, read from the export rather than written into the component. |
| 5 | "it is showing awaiting" for *Each token becomes 768 numbers* | The reveal restarts whenever the date changes. With the date advancing every 900 ms it was reset before its 2.6 s sequence could reach step 2, so the panel advertised "awaiting" forever. Fixed by the root cause. |
| 6 | "no information is showing and no images are getting showed" in the alert | Two separate faults. The payload — which holds all three headline numbers — was fetched only **after** "show JSON payload" was pressed, so the card showed three em-dashes. And the quicklook path in the export is relative to `data/`, so used raw as an `src` it resolved against the site root and every quicklook 404'd. |

Two further defects surfaced while fixing these, neither reported:

- **A cached image could be stuck on "loading" forever.** `SceneImage` revealed
  the picture only when `onLoad` fired. When the browser already had the file, the
  image was `complete` with a real `naturalWidth` *before* React attached the
  handler, and no event ever arrived — the image sat decoded, at `opacity: 0`,
  behind a "loading…" label. It now reconciles against the element after commit.
  This was measurable: `complete: true, naturalWidth: 448, opacity: 0`.
- **A missing file was reported as "Imagery not reachable"**, a claim about the
  whole build, when only one file was absent. The two states are now distinct.

The root cause is pinned by a test written as the symptom rather than the fix —
*"the date stops advancing once the hero is off screen"* — so a future refactor
that reintroduces a global clock fails a test instead of quietly breaking S2
through S8.

---

## 7. Measured performance

All figures below are from `_perf/perf-measured.json`, written by
`tests/perf.spec.ts` — not from a synthetic benchmark.

**Environment:** headless Chromium (Playwright) with SwiftShader **software**
WebGL, on this machine. This is not a phone and not a GPU. **Frame timings are a
floor**, not a representative phone result.

### 7.1 Paint, at 1920×1080

Measured `2026-12-08T19:30:47Z` by the final `npm test` run. Paint timings vary
run to run with machine load, so these are one real run, not a best case:

| Metric | Value |
|---|---|
| First Contentful Paint | **320 ms** |
| Largest Contentful Paint | **628 ms** |
| DOMContentLoaded | 95 ms |
| Load | 97 ms |
| Time to usable app | **578 ms** |
| Resources | 36 |
| Transferred | **2.04 MB** |

**On the run-to-run spread, because it is large and it would be dishonest to
quote a single figure silently.** Across seven runs on this machine the same
build measured FCP 252–320 ms and LCP 500–672 ms. To check that the defects fixed
in §6.4 had not cost anything, the pre-change build was rebuilt from the same
working tree and measured three times on the same machine: FCP 232–296 ms, LCP
488–564 ms. The two ranges overlap, so the difference between the 96 ms reported
earlier and the 320 ms here is **machine load and measurement noise, not a
regression** — the entry chunk did grow 5 kB (264 → 269 kB) for the added code,
which is the only real change. Every figure in this section was produced while an
export, three builds and a browser run were competing for the same machine.

### 7.2 Frames

| Scenario | p50 | p95 | Worst | fps |
|---|---|---|---|---|
| Story scroll (S0 time-lapse) | 16.7 ms | 16.8 ms | 16.8 ms | **60.1** |
| Explorer scrub (20 steps) | 16.7 ms | 16.8 ms | 33.4 ms | **58.2** |
| Explorer idle (map static) | 16.7 ms | 16.8 ms | 16.8 ms | **60.8** |

60 fps is the vsync ceiling under SwiftShader here, so these say "no frame was
dropped on this machine", not "this is the fastest possible".

### 7.3 Bundle

| | Raw | Gzip |
|---|---|---|
| 18 assets, total | 3082 kB | **932 kB** |
| entry (`index-*.js`) | 269 kB | **75 kB** |
| `maplibre-gl` | 1076 kB | 293 kB |
| `three` (lazy) | 725 kB | 182 kB |
| `react` | 178 kB | 56 kB |

MapLibre and three.js dominate. Both are code-split and mounted lazily
(`LazyMount`), so the story's first section does not pay for either.

---

## 8. Reliability and the two delivery paths

**Path A — served** (`npm run build` → `dist/`). Everything works, including the
map and imagery.

**Path B — single file / USB** (`npm run build:single` → one HTML file with a
`virtual:inline-data` module). This carries **all the numbers and no imagery**.
Verified by loading `dist-single/index.html` over `file://`:

- booted, story title "Nine years of a lake, seen from orbit"
- header read "220 observations · 5 sample alerts · 687 scenes searched"
- **zero external requests, zero console errors**
- the explorer reported `not reachable: true`

When imagery is unreachable the app does not spin forever or show a broken image.
It renders an explicit **DATA NOT EXPORTED** panel naming what is missing and
why. Three things had to be fixed to get here:

1. `vite-plugin-singlefile` sets `codeSplitting: false`, and Rollup rejects
   `manualChunks` in that mode — the block is now conditional on `mode !== 'single'`.
2. An `<img>` probe **succeeds** on `file://` while MapLibre reads bytes via
   `fetch`, which does not. The reachability probe is now
   `fetch(url, { method: 'HEAD', cache: 'no-store' })`.
3. `fetch` on `file://` logs a browser-generated error. `readRaw` now skips the
   doomed fetch when `location.protocol === 'file:'`.

One console message from the probe itself remains, generated by the browser
before the promise rejects. It is cosmetic and does not affect any assertion.

Other reliability work: a Zod schema validates **every** data file at load, with
a per-file `DataGate` that renders "data not exported" rather than a blank panel;
an `ErrorBoundary` wraps each mode; rate-limited `requestAnimationFrame` drives
the scrubber; `useReducedMotion` is honoured and mirrored to
`data-motion="reduced"` on the root for testing.

---

## 9. Layout

Verified at all three required sizes by `smoke.spec.ts`, which asserts
`document.scrollWidth` equals the viewport width.

| Viewport | Result |
|---|---|
| 1920×1080 | ok |
| 1366×768 | ok |
| 390×844 | ok (390 px, no horizontal overflow) |

Two mobile overflow bugs were found and fixed by measuring, not by looking:

- the roadmap roles table → wrapped in `overflow-x-auto` with `min-w-[340px]`
- long phase-verdict chips → `max-w-full whitespace-normal text-left leading-snug`

The map card is square because the Sentinel-2 envelope is square (4.48 km ×
4.48 km at 10 m). It is capped by **width** at `min(100%, 68vh)`; capping height
with `width:100%` would have stretched it back to 4:3 and letterboxed the
imagery. Confirmed with a live `__lwMap` probe: envelope corners project to
x 2…610 inside a 612 px-wide container.

---

## 10. Known issues

Honest list. None of these are hidden by the UI.

1. **One console message on `file://`.** The browser logs
   `Fetch API cannot load file:///… URL scheme "file" is not supported` when the
   reachability probe fires. The app handles the failure correctly and renders
   the DATA NOT EXPORTED panel; only the browser's own log line remains.
2. **Stage timings are not measured.** `perf.json` reports every pipeline stage
   as `not measured`, because no end-to-end stage timing record exists in the
   repository. The UI shows them as *not measured* rather than estimating. The
   only real timing figure is the Phase 4 batch benchmark (batch 32, 0.77 GB peak VRAM).
3. **The map is Sentinel-2 only, with no basemap.** This is deliberate (Rule 3),
   but it means a viewer who does not know Bengaluru cannot see where the lake
   is relative to the city from the map alone.
4. **Frame timings are a software-rasteriser floor.** Real-GPU numbers will
   differ; nobody has measured on a phone.
5. **`window.__lwMap` is a debug handle** left on `window` because
   `tests/smoke.spec.ts` uses it to project token coordinates through the live
   map. It exposes no data and no mutation, but it should be removed if the test
   is ever rewritten to avoid it.
6. **The single-file build has no imagery by design.** A judge who opens the
   USB build will see numbers everywhere and a "not reachable" panel on the map.
   This is the honest outcome and is labelled as such, but it should be said out
   loud rather than discovered.
7. **`--only X` partial exports rewrite `manifest.json` from that run alone.** A
   partial export must be followed by a full one. It is silent and it breaks
   verification — every file the partial run did not write drops out of
   `files[]` and is then never checked. This bit us during the §6.4 work:
   `--only meta` cut the manifest from 1037 entries to 8, and the trust panel
   would have gone on reporting a clean result over a fragment. The exporter now
   prints a loud warning before a partial run.
8. **A section reached by a programmatic jump can show an empty visual column.**
   `LazyMount` mounts on intersection; a jump that outruns it (a scroll-restored
   reload, for instance) can leave a section's visual unmounted until the reader
   scrolls again, at which point it appears. Not reachable by scrolling normally,
   and not reachable at all from the in-app UI, which has no jump navigation —
   the header spine is a status indicator, not a control.

---

## 11. Assumptions and unknowns

### ASSUMED
- **MEPI open-water fraction = 0.05.** Taken from `phase8/rules_config.json`,
  which itself marks it `ASSUMED and UNCONFIRMED`. Needs one stakeholder to
  confirm or revise. Surfaced in the Trust panel, not buried.
- **React 19 instead of the brief's React 18.** A deliberate deviation,
  approved by the user before the build started.
- **Zone boundaries** are drawn from the exported `zones.geojson`. Their
  delineation method is recorded in the pipeline, not re-derived here.

### UNKNOWN
- **Accuracy, precision, recall, lead time.** No ground truth exists. 0 of 419
  sampled tokens have a human label (`labels.json` → `n_human_labels_produced`).
- **Whether the fixed silence rule behaves correctly on unseen data.** It passes
  13/13 conformance tests but has not been validated forward in time.
- **Whether any of this transfers to another lake.** Varthur appears as a
  transfer stratum in the labelling design only; it is out of scope for the pilot.
- **Whether a 23-day cadence is useful to anyone.** Nobody has been asked.
- **False-alarm budget, recipients, response window.** All `UNKNOWN` in
  `rules_config.json`.
- **Every governance role.** Approver, reviewer, recipient, annotators — all
  `UNFILLED` per `phase11/DECISION_LOG.md`.
- **TerraMind's licence.** Not stated in this repository.

### VERIFIED
Everything in §2's "REAL" column, §3's file counts, §6's test results, §6.3's
frozen-manifest gate, §7's measurements, and §8's `file://` boot result. Each is
reproducible with the command given next to it.

---

## 12. Screen-recording checklist

For the person recording the demo. `DEMO_SCRIPT.md` has the words;
this is the pre-flight.

**Before recording**
- [ ] `npm run build && npm run preview` — never record against `vite dev`
- [ ] Open at **1920×1080**, browser zoom 100 %, full-screen (`F`)
- [ ] Hide bookmarks bar and any other tabs
- [ ] Confirm the header strip is visible: NOT READY · NO GROUND TRUTH · WORDING · THIS APP
- [ ] `?` opens the help overlay; `Esc` closes it
- [ ] Do a silent rehearsal of the scroll — the page is a normal scroll, so a
      jittery wheel shows
- [ ] Confirm `data-motion="full"` — check that OS "reduce motion" is **off**,
      or the animations will be suppressed on camera

**Screenshot set.** Twelve of these already exist in `_shots/` — see
`_shots/README.md` for the file names and the scripts that regenerate them.
Captured so far: the story opening (S0) and sections S2, S4–S10; all four views
at 1920×1080, 1366×768 and 390×844; and the single-file build's
`DATA NOT EXPORTED` panel. Still to capture for a recording: S3's harmonisation
compare, the token inspector with a cell selected, and the trust panel **after**
the SHA-256 verification completes.

| # | Shot | View | Why |
|---|---|---|---|
| 1 | Story S0 with the time-lapse mid-flip | Story | the hook: nine years in one frame |
| 2 | S2 with the availability heatmap | Story | the 722/756 figure on screen |
| 3 | S4 chip grid with the 160 m overlay | Story | the fixed grid, self-evidently fixed |
| 4 | S6 drift panel showing the empty band | Story | the honest threshold |
| 5 | S8 alert card with "Illustrative replay, not validation" | Story | the caveat is visible in the shot |
| 6 | Explorer: map + drift heatmap + a token selected | Explorer | the interactive centrepiece |
| 7 | Explorer: token inspector for the selected CORE token | Explorer | evidence, with a provenance chip |
| 8 | Trust panel §a with the SHA-256 verify button **after** verification | Trust | the reproducibility claim, demonstrated |
| 9 | Trust panel §f licensing, showing TerraMind **UNKNOWN** | Trust | Rule 4 handled honestly |
| 10 | Roadmap roles table with every status **UNFILLED** | Roadmap | the ask |
| 11 | Judge mode | any | the condensed view |
| 12 | The `file://` build's map, showing DATA NOT EXPORTED | single-file | honest failure mode |

**Do not** record: a fabricated accuracy figure, a "hyacinth" claim, a causal
claim about sewage or encroachment, or an alert described as validated. None of
those exist in the app, and none should appear in narration either.

---

## 13. Reproducing everything in this report

```bash
# from C:/Users/datha/Desktop/wop

# 1. frozen-file gate (Rule 6) -- expect "[pre-commit] frozen manifest OK (12 artifacts)"
python phase9/scripts/p9_precommit.py

# 2. export the demo data (read-only on the repo)
.venv/Scripts/python.exe frontend/scripts/export_demo_data.py
#    -> frontend/public/data/manifest.json: 1037 files, 38.06 MB

# 3. front-end gates
cd frontend
npm run typecheck
npm test                       # 35 passed
npm run build                  # dist/
npm run build:single           # dist-single/  (one HTML file, numbers only)

# 4. measurements land in
#    frontend/_perf/perf-measured.json
```

Expected: 35/35 Playwright tests pass, frozen manifest OK before and after,
`manifest.json` reports 1037 files.

Two probes reproduce the §6.4 defects directly against a served build. They are
read-only and they assert geometry the suite cannot see — that the satellite sits
*on* the drawn ellipse, that the SCHEMATIC badge and the mission parameters do not
touch, and that the quicklook image actually decoded:

```bash
cd frontend
npm run build && npm run preview &     # serve dist/ on 4173
node _shots/bugcheck.mjs               # all six, printed pass/fail
node _shots/s4probe.mjs                # the stuck-image case, with the raw <img> state
```
