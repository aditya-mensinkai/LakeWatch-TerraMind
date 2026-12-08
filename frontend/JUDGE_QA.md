# JUDGE_QA.md

The fifteen hardest questions a technical judge can ask this project, with the
honest answer and the file that backs it.

Every answer is one of **VERIFIED** (a file in the repository shows it),
**ASSUMED** (declared, not confirmed), or **UNKNOWN** (nobody knows, and the app
says so). Where the answer is *UNKNOWN*, the answer is *UNKNOWN* — not a guess
with a confident tone.

Quick index:

| # | Question | Verdict |
|---|---|---|
| 1 | Is any of this real, or is it a mock-up? | VERIFIED |
| 2 | You have no ground truth. How can you claim anything? | VERIFIED (that it cannot) |
| 3 | What exactly is the 257-day silence defect? | VERIFIED |
| 4 | If you found it, why is the verdict still NOT READY? | VERIFIED |
| 5 | Only 22 tokens? Is that not far too small? | VERIFIED (and it is small) |
| 6 | Why is the drift threshold 0.4 and not a fitted value? | VERIFIED |
| 7 | Doesn't a 23-day cadence make "early warning" meaningless? | VERIFIED |
| 8 | What is the lake actually covered in? | UNKNOWN (deliberately) |
| 9 | Why won't you say sewage or pollution? | VERIFIED |
| 10 | Is the TerraMind licence a problem? | UNKNOWN |
| 11 | Is it truly offline? Prove it. | VERIFIED |
| 12 | Is this an AI model you trained? | VERIFIED |
| 13 | Why is there no basemap? That looks unfinished. | VERIFIED |
| 14 | What breaks if I open the USB build? | VERIFIED |
| 15 | What would you need to turn this into a real service? | UNKNOWN (the ask) |

---

### 1. "Is any of this real, or is it a mock-up?"

**VERIFIED — real.** Every number, image and map in the app comes from a file
exported from the pipeline repository, and the app refuses to render a figure it
cannot source.

- `public/data/manifest.json` lists **1037 files, 38.06 MB** with a SHA-256 for
  each.
- `public/data/provenance.json` maps every UI metric to a `file#field` path. The
  chip you see next to a number is that mapping.
- `tests/lineage.spec.ts` walks the rendered DOM and asserts every number
  resolves to a provenance entry. If a number appeared without a source, that
  test would fail.
- The data files carry a `source` field naming the repository artifact, e.g.
  `tokens.json` → `phase4/store/tokens_L5.npy`, recomputed with the frozen
  scorer and verified against `phase8/data/observations.csv:drift_mean`.

The app has no random generator, no lorem ipsum and no placeholder content. If a
file is missing it renders a **DATA NOT EXPORTED** panel instead.

*Schematic exceptions, each tagged on screen:* the orbit diagram, the TerraMind
block diagram, and four "why this matters" cards in S0. Those are labelled
`SCHEMATIC` where they appear.

---

### 2. "You have no ground truth. How can you claim anything?"

**VERIFIED — and the answer is that we claim very little.**

- `labels.json` → `n_human_labels_produced: 0`. Zero of the 419 sampled tokens
  have a human label. The labelling kit is built and frozen; nobody has labelled.
- Therefore `limits.json` → `L3` records accuracy, precision, recall and lead
  time as **UNKNOWN**.
- `tests_summary.json` carries its own warning, quoted on screen:

  > These are unit and conformance tests. They are **NOT** accuracy
  > measurements: no ground truth exists, so no test here can measure precision
  > or recall.

What *can* be claimed, and is: reproducibility, determinism, hash-pinned
artifacts, and that the drift recomputation matches the stored values to float32
precision (`tokens.json` → `provenance_check`: max abs diff `8.94e-08` over 168
fitting rows, `0.0` over 18 held-out rows).

---

### 3. "What exactly is the 257-day silence defect?"

**VERIFIED.** The alert engine was supposed to raise an alert when no usable
observation existed for longer than a threshold — silence itself is a signal.
In the held-out backtest it did not fire across a **257-day** mid-series gap,
because the rule only evaluated the gap at the *start of a scheduled run* rather
than on a gap opening mid-series. So the pipeline went quiet about going quiet.

Sources: `phase10/data/heldout_gaps.json`, `phase11/data/conformance.json`
(surfaced in `limits.json` → `L2`).

The fix is in the engine's silence rule and is covered by the Phase 11
conformance suite — 13 tests, including one named *"a MID-SERIES gap now fires
(this is the Phase 10 defect)"*.

---

### 4. "If you found it, why is the verdict still NOT READY?"

**VERIFIED — because fixing a defect is not the same as validating a fix.**

`limits.json` → `L2` says it plainly:

> the fix is tested but has **NOT** been validated forward in time

Phase 10's verdict stands at **NOT READY** (`limits.json` →
`verdict_phase10`, `phase_status.json`) because two pre-registered criteria
failed, both about silence. Phase 11's verdict is *READY AFTER NAMED HUMAN
DECISIONS* — and every governance role (approver, reviewer, recipient,
annotators) is still `UNFILLED`.

The app prints **NOT READY** in the header strip on every screen. It is not
buried in a report.

---

### 5. "Only 22 tokens? Is that not far too small?"

**VERIFIED — yes, it is small, and the pipeline says so itself.**

- The scoring set is the **22 tokens** whose water class is `CORE`
  (core overlap ≥ 0.95), all owned INTERIOR, all in chip `BEL_001_001`
  (`rules.json` → `config.scoring_set`, `tokens.json` → `token_indices`).
- The effective sample size is recorded, not hidden:
  **ESS ≈ 1.6 tokens, 8.1 scenes** (`rules.json` → `scoring_set.effective_sample_size`,
  from `phase5 ess.json`).
- One token moving from water to covered moves the lake-level share by about
  **4.5 percentage points** (`token_leverage_pp: 4.5`).

That leverage figure is *why* the hysteresis margin is 0.05 — a change smaller
than one token's leverage is not distinguishable from the sampling of the
scenes. The pipeline derived a conservative rule from a small sample rather than
deriving a confident rule from it.

---

### 6. "Why is the drift threshold 0.4 and not a fitted value?"

**VERIFIED — because the data does not choose one.**

The baseline drift distribution's 95th percentile is **0.292**, but its bootstrap
confidence interval runs **0.302 to 0.491**. That leaves an *empty band*: no
value inside it is more consistent with the data than any other
(`timeseries.json` → `reference_levels`, `drift_threshold_uncertainty`).

Rather than fit a number the data cannot support, the pipeline declares the
**midpoint, 0.40**, and records that this is a declaration
(`rules.json` → `drift.deviation_threshold_basis`). The app draws the band on
the threshold axis so you can see the width for yourself.

Separately, the scorer has a known limitation the config states outright: it is
**insensitive to a partial return** toward the bank state, so it cannot
corroborate RECOVERY and is used only for DEVIATION.

---

### 7. "Doesn't a 23-day cadence make 'early warning' meaningless?"

**VERIFIED — it constrains it, and the app says so everywhere.**

`timeseries.json` → `visibility`: over the 791-day declared held-out window,
**34 distinct dates** carried a usable observation. The scene span is 756 days,
of which **722 (95.5%)** had no usable observation — approximately **one clear
look every 23 days**.

The consequence is stated in `limits.json` → `mode.detail`:

> It is not connected to any live feed, sends nothing, and **does not operate an
> early-warning service.**

`tests/wording.spec.ts` fails the build if the words "early warning" appear
without a caveat in the same sentence. If a presenter says "early warning", they
must attach the cadence.

*Note:* the brief quoted "93% unavailable". The exported files do not support
that figure; the derived value is 95.5%. `limits.json` → `L5` records the
discrepancy and its cause (the 780-day figure in the Phase 10 report is
`months × 30`, an approximation).

---

### 8. "What is the lake actually covered in?"

**UNKNOWN — and the pipeline is explicit about why.**

The index layer measures **vegetation-like cover** at 160 m per token. It cannot
distinguish species, and the frozen rules config **explicitly excludes the word
"hyacinth"**. So the app says "vegetation-like cover" and nothing more.

What *is* verified is the shape of the change (`timeseries.json` →
`changepoints`, `regimes`):

| Regime | Season years | Core water fraction |
|---|---|---|
| R1 open water | 2017-18, 2018-19 | 0.85 |
| R2 transition | 2019-20 | 0.34 |
| R3 mat-covered, low | 2020-21 … 2022-23 | 0.01 – 0.13 |
| R4 partial return | 2023-24 | 0.37 |

Three changepoints selected: `2018-19|2019-20`, `2019-20|2020-21`,
`2022-23|2023-24`.

`tests/wording.spec.ts` fails the build on any unnegated use of "hyacinth".

---

### 9. "Why won't you say sewage or pollution?"

**VERIFIED — because the data is a surface measurement and nothing more.**

Sentinel-2 sees reflectance. It does not measure nutrient load, discharge,
chemical oxygen demand, or land use. Any causal sentence would be inference
presented as observation. The brief forbids it, the frozen rules forbid it, and
`tests/wording.spec.ts` enforces it — it scans rendered sentences for causal
constructions and fails on a hit.

The honest formulation, which is what the app says: *open water gave way to
vegetation-like cover between 2019 and 2020; the pipeline does not state and
cannot support a reason.*

---

### 10. "Is the TerraMind licence a problem?"

**UNKNOWN — and this is the correct answer, not a dodge.**

Rule 4 of the brief asked to check the licence in the repository and state it.
Checking found that the repository's licence table (`README.md` §*Sources and
licences*) covers Earth Search, Copernicus, OpenStreetMap and JRC — and
**TerraMind is not in it. No TerraMind licence string exists anywhere in the
repository.**

The Trust panel therefore prints:

> IBM-ESA TerraMind 1.0 Base (`terramind_v1_base`). Licence: **NOT STATED IN THIS
> REPOSITORY — UNKNOWN.** Model card: `ibm-esa-geospatial/TerraMind-1.0-base` (Hugging Face).

Anyone deploying this for real must resolve that. It is surfaced, not skipped.
*Source: `limits.json` → `licensing.terramind`.*

A second, related disclosure in the same panel: proprietary reference imagery
(Esri Master License, Google, Microsoft) was used internally to design the
labelling task. It appears nowhere in this application. Status: **unresolved**.

---

### 11. "Is it truly offline? Prove it."

**VERIFIED, and there is a test that fails if it is not.**

`tests/nonetwork.spec.ts` intercepts every network request across all four
views, judge mode, the help overlay and a full story scroll, and asserts the
hostname is always `localhost`. It also asserts the opposite failure mode: that
local requests to `manifest.json` and `imagery/` **were** observed, so a run that
loaded nothing would fail rather than pass.

Supporting facts:
- MapLibre runs an **empty style**. No basemap, no tile URL, no raster tile
  source of any kind.
- Fonts are self-hosted (`@fontsource-variable/ibm-plex-sans`,
  `@fontsource/ibm-plex-mono`, `@fontsource/space-grotesk`). No CDN.
- No analytics, no telemetry, no external calls.
- A serving process that is not a webserver is not required: the single-file
  build runs from `file://` with zero external requests.

---

### 12. "Is this an AI model you trained?"

**VERIFIED — no. Nothing was trained.**

- The embedding model is **IBM-ESA TerraMind 1.0 Base**, used **frozen**. It is
  never fine-tuned on this lake; embeddings are consumed exactly as they arrive
  (`src/story/visuals/ModelBlock.tsx`, tagged `SCHEMATIC` for the diagram only).
- The drift scorer is a **frozen** cosine-distance statistic
  (`tokens.json` → `drift_method`): layer 5, 22 CORE tokens, knn5 bank over the
  frozen baseline population, `W=730d B=15d min_bank=8`.
- The alert rules are a **hand-written frozen config**, `rules.json`, copied
  verbatim from `phase8/rules_config.json` with SHA-256
  `c7d4d41dae4f6544d8d2ce4138096466cf99a26e4efbba9949618a2132457d0c`.

The only learned component is pre-existing and frozen. Everything else is
deterministic code over measurements.

---

### 13. "Why is there no basemap? That looks unfinished."

**VERIFIED — it is deliberate, and it is a licensing and honesty decision.**

Rule 3 of the brief: Sentinel-2 imagery only, no Esri/Google/Bing/Maxar tiles, no
external map tiles at all. So MapLibre is initialised with an empty style and the
only sources are the local Sentinel-2 mosaics and local GeoJSON.

The trade-off is real and stated in `FRONTEND_REPORT.md` §10: a viewer who does
not know Bengaluru cannot see where the lake sits relative to the city from the
map alone. The attribution `Contains modified Copernicus Sentinel data 2017-2026`
is on the imagery itself.

---

### 14. "What breaks if I open the USB build?"

**VERIFIED — the map, by design, and it says so.**

`npm run build:single` produces one HTML file carrying **all the numbers and no
imagery**. Verified by loading it over `file://`:

- it boots; the header reads "220 observations · 5 sample alerts · 687 scenes searched"
- **zero external requests, zero console errors**
- the explorer reports `not reachable: true`

When imagery is unreachable, the map does not spin or show a broken image. It
renders an explicit **DATA NOT EXPORTED** panel:

> The Sentinel-2 mosaics are not reachable from here.

One cosmetic issue remains: the browser logs its own
`Fetch API cannot load file:///… URL scheme "file" is not supported` line from the
reachability probe. The app handles the failure correctly; only the browser's log
line remains. Documented in `FRONTEND_REPORT.md` §10.

For a demo, use the served build (`npm run build && npm run preview`).

---

### 15. "What would you need to turn this into a real service?"

**UNKNOWN — this is the ask, and every role is unfilled.**

`phase11/DECISION_LOG.md` records every governance role as unfilled, surfaced in
the roadmap view:

| Role | Why it matters | Status |
|---|---|---|
| Approver | Signs off the rule freeze | **UNFILLED** |
| Annotators | 419 tokens are sampled, 0 are labelled | **UNFILLED** |
| Internal shadow reviewer | Reviews alerts during the shadow period | **UNFILLED** |
| Alert recipient | A warning with no recipient is a log line | **UNFILLED** |

Also `UNKNOWN` in `rules_config.json`:

- **False-alarm budget** — no stakeholder has set one. Three values are proposed
  in the report with their trade-offs; the engine ships with budget B
  (balanced, ≤ 3 alerts per season) as a default, and every rule records which
  budget it was chosen under.
- **Recipients** and **response window** — both `UNKNOWN`.

And one **ASSUMED** value that needs a human: the MEPI open-water fraction is
**0.05**, marked `ASSUMED and UNCONFIRMED` in the frozen config. It needs one
stakeholder to confirm or revise it. The app surfaces this in the Trust panel
rather than burying it.

The honest close: forward validation needs time and a reviewer, not more code.

---

## Appendix — numbers a judge may ask you to recite

| Figure | Value | Source |
|---|---|---|
| Observations in the series | 220 | `timeseries.json` → `series` |
| Dates in the token grid | 248 | `tokens.json` → `encoding.n_dates` |
| Scenes searched | 687 | `scenes.json` → `counts` |
| Scenes with chips | 248 | `scenes.json` → `counts` |
| Offset-present scenes | 4 of 248 | `harmonisation.json` |
| Harmonisation threshold / margin | 1000 DN / 297 DN | `harmonisation.json` |
| Scoring tokens | 22 | `rules.json` → `config.scoring_set.n_tokens` |
| ESS | 1.6 tokens / 8.1 scenes | `rules.json` |
| Token leverage | 4.5 pp | `rules.json` |
| Drift change threshold | 0.40 (band 0.302–0.491) | `timeseries.json` |
| State cuts | OPEN_WATER ≥ 0.425, MIXED ≥ 0.101 | `timeseries.json` → `state_thresholds` |
| Held-out scenes / alerts | 34 / 10 | `alerts/index.json` → `heldout_replay` |
| Held-out alerts from drift alone | 8 of 10 | derived in `JudgeMode.tsx` from the replay |
| Days with no usable observation | 722 of 756 (95.5%) | `timeseries.json` → `visibility` |
| Labelled tokens | 0 of 419 | `labels.json` |
| Pipeline tests | 164 passed, 0 failed | `tests_summary.json` |
| Front-end tests | 27 passed | `npm test` |
| Frozen artifacts gated | 12 | `p9_precommit.py` |
| Exported files | 1037, 38.06 MB | `manifest.json` |
| FCP / LCP | 96 ms / 216 ms | `_perf/perf-measured.json` |

Frame timings in `_perf/perf-measured.json` were taken under **software WebGL**
(SwiftShader) in headless Chromium — a floor, not a GPU result. Say so if asked.
