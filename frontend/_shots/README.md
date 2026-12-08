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

Nine one-off probe scripts were used to find bugs and have been removed, because
they were scaffolding rather than deliverables. What each found is recorded here
so the knowledge survives:

| Probe | Finding |
|---|---|
| `mapdiag.mjs` | `registry.geojson` shipped EPSG:32643 metres while declaring EPSG:4326, so every vector layer drew off-map. Confirmed by forcing `tokens-fill` to opaque magenta, seeing nothing paint, and getting `querySourceFeatures` = 0 |
| `tokens-force.png` | The magenta-overlay screenshot from the same investigation |
| `clickprobe.mjs`, `clickprobe2.mjs` | `tok_index` (`row*14 + col`) is unique only within a chip, so one token's drift painted onto all three chips |
| `overflow.mjs`, `overflow2.mjs` | Mobile horizontal overflow at 390 px: the roadmap roles table and long phase-verdict chips |
| `workerprobe.mjs` | MapLibre's worker under `vite preview` — confirmed it loads from localhost, which the offline test depends on |
| `selectorprobe.mjs` | Playwright strict-mode and `text-transform: uppercase` mismatches in the smoke test |
| `probe.mjs` | General DOM inspection during story-visual assertions |

The fixes these led to are described in `../FRONTEND_REPORT.md` §3.1 and §9.
