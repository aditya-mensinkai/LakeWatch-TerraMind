# LABELLING GUIDE v1.0.0 — Bellandur / Varthur water-state tokens

**For human annotators.** Read once fully, then keep it open while labelling.
Schema: `LABEL_SCHEMA.md` v1.0.0. Sheet: `LABELLING_SHEET_TEMPLATE.csv`.

You are looking at a **160 m × 160 m square of a lake** on one date, and saying
**what fraction of it** is each of five things.

> **Your judgment is the ground truth here. Nothing you see has been produced by
> a model or by an index. You are not checking anyone's answer.** If the imagery
> does not let you decide, say so — `cannot_determine` is a useful answer, and a
> wrong confident label is much worse than an honest abstention.

---

## 1. What you get for each token

| item | what it is |
|---|---|
| `TOKEN_<id>.png` | two panels side by side: **true colour** (left) and **false colour NIR-Red-Green** (right) |
| the context crop | a **480 m × 480 m** view (3 × 3 tokens) with **your 160 m token outlined in yellow** |
| the footprint | your token is the outlined square. Everything inside it is what you score |
| reference imagery | a link to high-resolution imagery at the same place. **Record its date.** |
| the date | the Sentinel-2 acquisition date is printed on the image |

**Why a context crop, not just the token:** a hyacinth mat and a reed bed look
almost identical in colour. What separates them is *where they are* — floating on
water vs rooted at the edge. You cannot see that inside 160 m. Zoom out.

**You are NOT shown any pseudo-label or model output.** That is deliberate, so
your judgment is not anchored.

---

## 2. Filling in the sheet

Fractions must **sum to 1.00**. Work in steps of 0.05. Examples:

- a token that is all open water → `open_water = 1.00`, rest `0.00`
- half water, half hyacinth mat → `open_water = 0.50`, `floating_mat = 0.50`
- everything else `0.00`

If you genuinely cannot tell, set `cannot_determine = true` and leave the
fractions blank. Do **not** guess a fraction to avoid the blank.

---

## 3. The five classes

### 3.1 `open_water` — water surface, clear or turbid

**In the true-colour image:** smooth and uniform, dark blue to dark green, or
brown-grey if turbid. No texture, no clumps, no vegetation speckle.
**In false colour:** clearly dark, and *darker than everything around it*.
**In high-resolution imagery:** a continuous water surface. Any floating
material is scored as something else.

| # | worked example |
|---|---|
| 1 | A uniformly dark blue-grey token with no visible texture, sitting inside a large water body. Turbid water is the same: brown-grey but still smooth and unbroken. → `open_water = 1.00` |
| 2 | Water with faint, wispy streaks that are clearly *below* the surface (suspended sediment plumes, mild wake lines). The surface itself is unbroken. → `open_water = 0.95`, `bare_built_other = 0.05` |
| 3 | Water with a few small bright flecks too small to assign, covering well under 5 % of the token. → `open_water = 0.95`, `bare_built_other = 0.05`. If the flecks are clearly green and plant-like, move the share to `floating_mat` instead |

> **Turbidity is not a class.** Set `turbidity = turbid` as an *attribute* and
> still score the area as `open_water`. Turbid water is water.

### 3.2 `floating_mat` — dense floating vegetation

**In true colour:** solid, bright-to-mid green, with visible clumpy or mottled
texture and a clear edge against the water. Frequently forms rafts, swirls or
fingers that move between dates.
**In false colour:** **very bright** (strong NIR), brighter than shore
vegetation is *relative to its surroundings*.
**In high-resolution imagery:** a carpet of plants sitting **on** the water,
surrounded by water on most sides, with water visible at its edge.

| # | worked example |
|---|---|
| 1 | A solid green raft filling most of the token, floating in the middle of open water, with a sharp scalloped edge and darker water visible on one side. → `floating_mat = 0.85`, `open_water = 0.15` |
| 2 | Scattered green clumps and streaks over water, roughly half the area, obviously free-floating and not attached to any bank. → `floating_mat = 0.50`, `open_water = 0.50` |
| 3 | A dense green area that touches one edge of the token but is visibly continuous with a raft extending over open water in the context crop. → `floating_mat = 0.80`, `emergent_shore_veg = 0.20`. If the context crop shows it is rooted at the bank and not extending over water, **swap these two** |

### 3.3 `algal_bloom` — floating algal scum

**In true colour:** bright, often yellow-green or milky-turquoise, and usually
**smoother and more streaky** than a mat — it follows currents and wind into
long filaments rather than forming discrete clumps.
**In false colour:** bright, but generally **less** bright than a hyacinth mat.
**In high-resolution imagery:** a paint-like surface film or scum, no discrete
plants.

| # | worked example |
|---|---|
| 1 | Long, smooth, pale-green streaks running across an otherwise dark water token, with soft edges and no visible individual plants. → `algal_bloom = 0.60`, `open_water = 0.40` |
| 2 | A milky turquoise patch with a swirly, marbled texture, distinctly smoother than the clumpy mats elsewhere in the same scene. → `algal_bloom = 0.75`, `open_water = 0.25` |
| 3 | A bright yellow-green area where you genuinely cannot tell scum from very sparse plants even in the reference imagery. → `algal_bloom = 0.50`, `floating_mat = 0.50`, `mat_type = unknown`, `confidence = low` |

> **WARNING — scores 3.3 are the least reliable in this schema.** Our own
> threshold test found that **53.9 %** of index-labelled bloom tokens change
> class under a ±10 % threshold change, the worst of any class. If you are not
> confident between 3.2 and 3.3, **split the difference and mark
> `confidence = low`**. Do not force a choice.

### 3.4 `emergent_shore_veg` — rooted vegetation at the margin

**In true colour:** green but usually **darker and more textured** than a mat,
with tree crowns, shadows and stems visible. Continuous with the bank.
**In false colour:** bright, but at the *edge* of the water, not over it.
**In high-resolution imagery:** plants rooted in the bank or in shallow water —
reeds, grass, shrubs, trees, garden vegetation, or the land surface itself.

| # | worked example |
|---|---|
| 1 | A token with green trees and their shadows, clearly on land beside the water, no water visible. → `emergent_shore_veg = 0.90`, `bare_built_other = 0.10` |
| 2 | A green band along the water's edge, without a clear water/plant boundary, where the plants are rooted to the bank. No rafts extending over open water. → `emergent_shore_veg = 0.70`, `open_water = 0.30` |
| 3 | A token that is half water and half a green mass, where the context crop shows the green mass is continuous with the bank and rooted. → `emergent_shore_veg = 0.55`, `open_water = 0.45` |

### 3.5 `bare_built_other` — everything else

**In true colour:** grey, white, brown, tan, red-brown. This is the catch-all.
**In false colour:** anything that is neither clearly water-dark nor
vegetation-bright.

| # | worked example |
|---|---|
| 1 | A pale grey-white token with linear edges: road, wall, bare concrete, or a built surface. → `bare_built_other = 1.00` |
| 2 | Cracked brown-tan ground, no green at all, sitting inside the lake outline: an exposed dry bed or dried silt. → `bare_built_other = 0.90`, `emergent_shore_veg = 0.10`. Set `water_present = no` |
| 3 | Water with several small boats and their wakes, or scattered floating rubbish, covering ~20 % of the token. → `bare_built_other = 0.20`, `open_water = 0.80` |

---

## 4. Attributes (not fractions)

| attribute | what to put |
|---|---|
| `mat_type` | if you scored `floating_mat` or `algal_bloom` > 0.10: `hyacinth` (large, rosette-forming, discrete plants) / `algae` (smooth film or scum) / `duckweed` (very fine, uniform, speckled carpet with no visible individuals) / `mixed` / `unknown`. Otherwise `NA` |
| `turbidity` | if you scored `open_water` > 0.10: `clear` (dark, blue) / `turbid` (brown, grey, milky) / `unknown`. Otherwise `NA` |
| `artifact` | `none` / `haze` / `cloud_edge` / `shadow` / `glint` / `other` / `unknown` |
| `water_present` | `yes` if any water is visible, `no` if none, `uncertain` |
| `confidence` | `high` / `medium` / `low` — **your** confidence in the fractions, not in the imagery |

---

## 5. Edge cases — deliberate, so you do not have to invent a rule

**Hyacinth vs algae vs duckweed.** All three sit in the same spectral space and
*the indices cannot tell them apart at all* — we verified this. You should try,
using texture and high-resolution imagery, and record `mat_type`. If you cannot:
`mat_type = unknown`, and score the area under `floating_mat` (or split with
`algal_bloom` if the texture is smooth and streaky). **Do not put the area under
`emergent_shore_veg` just because you are unsure which plant it is.**

**Glint.** Expected to be `none`. We computed the sun/view geometry for every
scene in the archive: the closest any acquisition comes to specular reflection is
**26.7°**, so no scene is in glint geometry. If you nevertheless see bright
mirror-like patches on the water, record `artifact = glint` and reduce your
`confidence` — do not score glint as `bare_built_other`.

**Turbid inflow.** A brown-grey plume entering the lake from a channel is
`open_water` with `turbidity = turbid`. If the plume is so thick it is opaque and
grey-brown over the whole token — none of the token is water-*like* — use your
judgment: score it `open_water` and set `turbidity = turbid`, and say so in
`notes`.

**Shadow.** Shadows from trees or buildings on the bank are not water and not
vegetation. Put them in `bare_built_other` and set `artifact = shadow`.

**Dry bed.** Exposed mud or cracked silt where water used to be is
`bare_built_other` with `water_present = no`. It is **not** a mat, even when it is
greenish from algae drying on the surface.

**Floating debris and boats.** Both go to `bare_built_other`. If a boat is moored
over water, the water beneath it is still water — score the boat's footprint only.

**Froth / foam.** **Not a class in this schema.** Foam is transient, and Phase 0
established it is not detectable at this scale. Put it in `bare_built_other`,
record it in `notes`, and lower `confidence`.

**A token that is all land.** Legal. `emergent_shore_veg = 1.00` or
`bare_built_other = 1.00`. Many tokens in the frame are like this — the lake
outline is generous. Do not try to find water that is not there.

---

## 6. Classes we recommend MERGING, and why

| classes | recommendation | evidence |
|---|---|---|
| `floating_mat` + `algal_bloom` | **keep separate in the sheet, but expect them to be merged in modelling.** Score both if you can; the split will be tested against your labels | the indices cannot separate them (identical NDVI/MNDWI distributions for mat and shore veg), and 53.9 % of bloom pseudo-labels are threshold-unstable |
| `emergent_shore_veg` + `floating_mat` | **do not merge.** This is the split that matters most, and it is the one that **cannot be made from colour alone** | both are `NDVI > 0.4`, `MNDWI < 0`: the only difference is position. Use the context crop and the reference imagery |
| `bare_built_other` + `algal_bloom` | **do not merge**, but expect confusion | turbid water and thin films both push FAI above zero without algae |

**Mat vs shore vegetation is the single hardest call in this guide and the one
your labels are most needed for.** If you get only one thing right, get the
water/land boundary right.

---

## 7. Reference imagery and the date gap

> **LICENSING — read this before relying on the reference imagery.**
> Every reference source linked in the kit is **proprietary**: Esri World
> Imagery and its Wayback archive are under the **Esri Master License
> Agreement**, Google Earth/Maps imagery under **Google's Terms of Service**, and
> Bing under Microsoft's. None is an open licence like the OSM (ODbL) and JRC GSW
> (CC BY 4.0) data this project otherwise uses.
> **Whether deriving training labels from them is permitted has NOT been
> established, and this guide does not assume it is.** Record the source and its
> acquisition date for every token so the question can be applied retroactively,
> and get a licence read before any label derived from these sources is
> published. Escalate rather than guess.

The chip is a specific date. Floating cover changes in **days**. So:

1. Open the reference imagery at the token's coordinates.
2. **Record the reference image date** in the sheet.
3. Compute the gap: `gap_days = |reference date − acquisition date|`.
4. The kit pre-computes this column. Gap limits are **tiered**, because a mat can
   reorganise within two weeks:

   | gap | status |
   |---|---|
   | **≤ 14 days** | strongest — supports a headline claim |
   | ≤ 30 days | reported separately, never pooled with the ≤14 d set |
   | ≤ 60 days | weak, reported but not used for a headline number |
   | > 60 days | marked `LOW_CONFIDENCE`; rely on the Sentinel-2 panels alone and set `confidence` no higher than `medium` |

**Why 14 days is the strong tier:** hyacinth rafts on Bellandur visibly
reorganise within a single week, so a reference image a month away may show a
different surface. The 60-day figure used earlier was too permissive.

---

## 8. What this guide cannot cover

1. **Submerged vegetation** — invisible at 10 m; it reads as water.
2. **Sub-pixel floating material** — a raft smaller than 10 m cannot be seen,
   counted or scored.
3. **Thin surface films** — below the noise floor of the imagery.
4. **Water depth, dissolved load, nutrient state** — not observable.
5. **Whether you are right in an absolute sense.** Two annotators agreeing means
   they are consistent, not correct. If the guide teaches a shared misconception,
   both of you will agree and both will be wrong. This is why 20 % of tokens are
   double-labelled *and* why some are kept in the sheet purely to check for that.

---

## 9. Quick decision order

1. Is any of it water? → `water_present`
2. For the water part: is the surface unbroken? → `open_water`. Broken by
   material sitting **on** the water and surrounded by it → `floating_mat` /
   `algal_bloom` (smooth and streaky → bloom; clumpy and discrete → mat).
3. For the non-water part: is it rooted vegetation at the margin? →
   `emergent_shore_veg`. Otherwise → `bare_built_other`.
4. Check the fractions sum to 1.00.
5. Set `confidence`, and `cannot_determine` if the imagery genuinely does not
   support a call.
