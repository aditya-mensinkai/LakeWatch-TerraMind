# _shots

Screenshots captured from the real build, and the scripts that capture them.
Not part of the shipped app — nothing here is imported by `src/`.

## Scripts

| File | What it does |
|---|---|
| `shot.mjs` | Captures the story sections and the four views at 1920×1080 |
| `tour.mjs` | Captures all four views at 1920×1080, 1366×768 and 390×844 |
| `fileprobe.mjs` | Loads `dist-single/index.html` over `file://` and reports boot state, header counts, external requests, console errors, and whether imagery is reachable |
| `statelegend.mjs` | Drives the explorer to the state overlay at the last held-out date and captures the legend |
| `bugcheck.mjs` | Checks the six defects of `../FRONTEND_REPORT.md` §6.4 against the running app and prints pass/fail. Asserts geometry the Playwright suite cannot see: that the satellite sits *on* the drawn ellipse, that the SCHEMATIC badge and the mission parameters do not touch, that the alert quicklook decoded, that the date is frozen with the reader away from the hero |
| `sectionprobe.mjs` | Walks S0→S8 in order, waits past the staged reveals, and prints each section's visual counts and text. `sec-S*.png` alongside |
| `elementshot.mjs` | Screenshots single elements (`el-*.png`) by walking the story in order — a jump outruns `LazyMount` and photographs an empty column |
| `s4probe.mjs` | Reports the raw `<img>` state (`complete`, `naturalWidth`, computed `opacity`) for the S4 chip. This is what showed a *decoded* image sitting at `opacity: 0` behind a "loading…" label |

Run them against a served build (`npm run build && npm run preview`); pass the
base URL as the first argument.

## Screenshots

- `01-hero.png` — story S0 opening frame
- `story-S{2,4,5,6,7,8,9,10}.png` — the story sections worth a static look
- `explorer.png`, `explorer-top.png`, `trust.png`, `roadmap.png` — the four views
- `layout-{1920x1080,1366x768,390x844}-{story,explorer,trust,roadmap}.png` — the
  layout matrix the brief asked for
- `file-story.png`, `file-explorer.png` — the single-file build over `file://`,
  including the map's **DATA NOT EXPORTED** panel
- `state-legend.png`, `state-overlay-heldout.png` — the state overlay inside the
  held-out window, where a state was recorded and is painted

## Diagnostics that were deleted

Twelve one-off probe scripts were used to find bugs and have been removed,
because they were scaffolding rather than deliverables. What each found is
recorded here so the knowledge survives:

| Probe | Finding |
|---|---|
| `mapdiag.mjs` | `registry.geojson` shipped EPSG:32643 metres while declaring EPSG:4326, so every vector layer drew off-map. Confirmed by forcing `tokens-fill` to opaque magenta, seeing nothing paint, and getting `querySourceFeatures` = 0 |
| `tokens-force.png` | The magenta-overlay screenshot from the same investigation |
| `clickprobe.mjs`, `clickprobe2.mjs` | `tok_index` (`row*14 + col`) is unique only within a chip, so one token's drift painted onto all three chips |
| `overflow.mjs`, `overflow2.mjs` | Mobile horizontal overflow at 390 px: the roadmap roles table and long phase-verdict chips |
| `workerprobe.mjs` | MapLibre's worker under `vite preview` — confirmed it loads from localhost, which the offline test depends on |
| `selectorprobe.mjs` | Playwright strict-mode and `text-transform: uppercase` mismatches in the smoke test |
| `probe.mjs` | General DOM inspection during story-visual assertions |
| `mbprobe.mjs` | Polled temporary `data-mb-*` attributes on the S5 model block and caught the app-wide date advancing every ~810 ms while the reader sat on S5 — the root cause in §6.4. That the panel said "awaiting" was *not* itself evidence: it renders whenever `stage < 2` **or** the sample is missing, so the state had to be read rather than inferred |
| `stageprobe.mjs` | Earlier, unsound version of the same idea: it inferred `stage` from whether the word "awaiting" was on screen. Replaced once `mbprobe` showed the inference was invalid |
| `s8probe.mjs` | Showed the S8 alert card is present on a second visit but not on a first programmatic jump, which is the `LazyMount` limitation now listed as known issue 8 |

The fixes these led to are described in `../FRONTEND_REPORT.md` §3.1, §6.4 and §9.
