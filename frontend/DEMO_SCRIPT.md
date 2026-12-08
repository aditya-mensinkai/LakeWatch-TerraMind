# DEMO_SCRIPT.md

Two runs: a **3-minute** full demo and a **60-second** version for when the
judges are already moving. Both are word-for-word scripts. Times are cumulative.

Presenter keys, all live at any moment:

| Key | Does |
|---|---|
| `1` `2` `3` `4` | Story · Explorer · Trust · Roadmap |
| `→` `←` | step the observation date forward / back |
| `R` | reset to the first date |
| `J` | judge mode — five timed beats, captions on |
| `C` | captions on / off |
| `F` | full screen |
| `?` | help overlay (this same list) |
| `Esc` | close help, or leave judge mode |

Everything below is a normal scroll. No click is required until the Explorer.

---

## Before you start

- Serve a **production build**: `npm run build && npm run preview`. Do not demo
  `vite dev`.
- 1920×1080, browser zoom 100 %, full screen (`F`), bookmarks bar hidden.
- OS **reduce-motion off**, or the animations will not play on camera.
- The header strip must be visible at the top of the story. It reads
  **NOT READY · NO GROUND TRUTH · WORDING · THIS APP**. Leave it there — it is
  the first thing a judge sees and it is the whole thesis.

---

## The 3-minute run

### 0:00 — 0:25 · S0 · Open on the lake

**Do:** be on **Story** (`1`). Let the time-lapse play without speaking for two
seconds.

> "This is Bellandur, a lake in south-east Bengaluru. Nine years of it, from the
> Sentinel-2 satellites. Every frame you are about to see is a real pass — the
> pipeline found it, checked it, and kept it. Nothing here is simulated."

**Do:** point at the header strip.

> "Before we show you anything else: that strip is the project's own verdict on
> itself — NOT READY, no ground truth, and a note about the wording. We put it
> at the top on purpose. This demo is not going to oversell itself."

### 0:25 — 0:50 · S1 + S2 · Search, and the thing that kills it

**Do:** scroll to **S1**, then keep going to **S2**.

> "Sentinel-2 revisits every few days, so every pass is a candidate. But the sky
> decides. Quality control measures cloud and haze over the lake polygon, and
> throws the scene away before a single pixel is cut."

**Do:** let the availability heatmap land.

> "In the held-out window, **722 of 756 days** carried no usable observation.
> That is about **one clear look every 23 days**. Hold on to that number —
> it comes back at the end, and it is the honest reason this is not an
> early-warning service."

### 0:50 — 1:15 · S3 + S4 · Harmonisation and the grid

**Do:** scroll to **S3** and open the compare, then to **S4**.

> "In early 2022 the processing baseline changed and added a +1000 offset to a
> few scenes. The metadata contradicts itself, so the pipeline decides from the
> pixels: if even the darkest water reads bright, the offset is present. Four
> scenes out of 248. No guessing from a config file."

> "Then a fixed window is cut on a **fixed grid** — 224 pixels, 14 by 14 tokens of
> 160 metres. Fixed, not fitted to the lake, so 2017 and 2026 are comparable
> pixel for pixel."

### 1:15 — 1:40 · S5 + S6 · The frozen model, and drift

**Do:** scroll to **S5**, then **S6**.

> "Each token goes through IBM-ESA TerraMind, frozen. Never trained on this lake —
> the embeddings are used exactly as they arrive."

> "Every token is then compared against a rolling bank of earlier scenes. The
> cosine distance is the drift. High drift means the surface is doing something
> the bank has not seen before."

**Do:** point at the band on the threshold axis.

> "And note the threshold. The baseline's 95th percentile is 0.292, but its
> confidence interval runs 0.302 to 0.491. Every value in that band is equally
> consistent with the data, so the pipeline declares the midpoint — 0.40 — and
> says so, instead of pretending it fitted it."

### 1:40 — 2:00 · S7 + S8 · Decisions and the alert

**Do:** scroll to **S7**, then **S8**.

> "A simple index layer measures open water against vegetation-like cover
> directly, and frozen rules combine it with the embeddings into a state and a
> severity."

**Do:** point at the alert card's badge.

> "An alert is assembled with its evidence — headline, numbers with intervals,
> affected area. And that badge is not decoration: **illustrative replay, not
> validation**. These payloads are dry runs. Nothing was sent."

### 2:00 — 2:35 · Explorer · The interrogable part

**Do:** press `2`.

> "This is where a sceptic gets to work. The map has **no basemap**. That is
> deliberate — Sentinel-2 and nothing else, so nothing on screen is somebody
> else's imagery."

**Do:** turn on **Drift heatmap**, then step the date with `→` a few times.

> "Scrub the date. Watch the drift reorganise. Now — "

**Do:** click a token inside the water core (the cyan outline).

> "Click a cell. Every number here traces to a file and a field, and the chip
> says which. This is not a summary of the pipeline. It is the pipeline's own
> output, re-read."

**Do:** click a cell outside the water core.

> "And if I click outside the scoring set, it does not invent a number. It tells
> me this cell was not scored, and why: drift runs on the 22 core tokens only."

### 2:35 — 3:00 · Trust · The close

**Do:** press `3`. Scroll to **§a**, then **§b**.

> "Every phase, and its verdict — including the two that stopped for lack of
> labels. And the frozen artifacts are hash-pinned."

**Do:** click the SHA-256 verify button and let it finish.

> "That just re-hashed the artifacts in your browser and compared. It passed.
> Don't take my word for it — that's the point."

**Do:** scroll to **§d**, then **§f**.

> "What we know: the pipeline is deterministic and reproducible. What we don't:
> accuracy, precision, recall, lead time. **Zero** of the 419 sampled tokens have
> a human label. We could not measure accuracy if we wanted to.
>
> And the model's licence is listed as **unknown**, because it is not stated
> anywhere in the repository. We were asked to check and state it. That is what
> checking found."

**Do:** press `4` to show the roadmap, then stop.

> "Three things would make this real, and none of them are code: someone to
> label, someone to review, someone to receive. Every role in that table is
> unfilled. That is the ask."

**Do:** press `J` if the judges want the condensed version — five timed beats,
auto-advancing, captions on.

---

## The 60-second run

Use when you have one minute. Press `J` first — judge mode drives everything.

**0:00 · `J`** — judge mode opens on the time-lapse, captions on.

> "Nine years of Bellandur from Sentinel-2. Real passes — found, checked, kept.
> Nothing here is simulated."

**0:15 · auto-advances to S2** — the pipeline and the cadence.

> "Search, quality control, harmonisation, a fixed grid, a frozen model, drift.
> Most passes are thrown away for cloud. What survives is cut into 160-metre
> cells — and the lake is only clearly seen about **once every 23 days**."

**0:30 · auto-advances to S6** — drift.

> "Each cell is compared against a bank of earlier scenes. This is where change
> shows up first, and it is where the project found a real defect in its own
> alert logic — 257 days of silence while no usable scene existed. They found it,
> root-caused it, fixed it, and reported that the fix has not been validated
> forward in time."

**0:45 · auto-advances to Trust** — the close.

> "And the part most demos hide. No ground truth exists, so accuracy is unknown.
> Phase 10 says **NOT READY**. We agree with it, and we put that verdict at the
> top of every screen."

**Stop at 0:60.** If there is time left: `2` for the Explorer, click one token
in the water core, and stop talking.

---

## Things to say if asked, and things never to say

**Say**
- "About one clear look every 23 days." — the cadence is the honest limit.
- "Vegetation-like cover." — that is what the index layer measures.
- "The Phase 10 verdict is NOT READY and we did not overturn it." 
- "Those alerts are a dry run. Illustrative replay, not validation."
- "TerraMind's licence is unknown — it is not stated in the repository."
- "Accuracy is unknown. Nobody has labelled anything."

**Never say**
- "Hyacinth." — the frozen rules explicitly exclude the word, and the pipeline
  cannot distinguish species from 160 m tokens. The app will not print it.
- Any cause: sewage, pollution, encroachment, dumping. The data shows a surface
  change and nothing about why.
- "Early warning" without the caveat. If you say it, say it with the cadence:
  "it would be early warning at a 23-day cadence, if anyone were receiving it."
- Any accuracy, precision, recall or lead-time figure. None exists.
- "The fix works." Correct form: "the fix passes 13 of 13 conformance tests and
  has not been validated forward in time."

**If a judge finds something broken on screen:** it is probably the `file://`
build's map showing **DATA NOT EXPORTED**. That is correct behaviour, not a bug —
the USB build ships the numbers and not the imagery, and the app says so rather
than showing a broken tile. Say that, then switch to the served build.
