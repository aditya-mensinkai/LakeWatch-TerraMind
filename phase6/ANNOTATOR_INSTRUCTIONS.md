# WHAT THE ANNOTATORS NEED TO DO

Everything below is ready and frozen. **No human label exists yet**, so Phase 6
stops here and this is the handover.

---

## 1. The job in one paragraph

Look at **419 images**, each showing a 160 m × 160 m square of Bellandur or
Varthur on a known date, and say **what fraction of that square** is open water,
floating vegetation, algal bloom, shore vegetation, and other. It is a
judgement call about what you see, not a technical task. Expect roughly
**2–4 minutes per token**, so **15–25 hours** of work in total, and about
**30–40 hours** if you are also the second annotator on the 20 % overlap.
*(These are **ASSUMED**, not measured — nobody has labelled a token yet. With
Varthur deprioritised, the Bellandur-only load is 359 tokens, i.e. roughly
**12–20 hours** per annotator.)*

**Two things make a token slow, and both are expected:** finding reference
imagery whose date is within 60 days of the satellite date, and deciding the
water/land boundary. If the reference imagery turns out to be hard to find, say
so early rather than at the end — it changes what Phase 7 can conclude, and it is
better to know before spending the hours. See
`phase7/PHASE7_ANALYSIS_PLAN.md` §10.

## 2. What to open

| item | path |
|---|---|
| the guide — **read this first, fully** | `phase6/LABELLING_GUIDE.md` |
| the schema it implements | `phase6/LABEL_SCHEMA.md` |
| your images | `phase6/kit/images/TOK0001.png` … `TOK0419.png` |
| your worklist — start here | `phase6/kit/kit_manifest.csv` |
| your answer sheet | `phase6/kit/LABELLING_SHEET_TEMPLATE.csv` |
| token outlines (if you want them in GIS) | `phase6/kit/labelling_kit.gpkg`, layer `kit_tokens` |

**Rename your sheet before you start**, e.g. `sheet_<yourname>.csv`. One file per
annotator. Do not edit anyone else's sheet.

## 3. The workflow, per token

1. Open `images/<kit_id>.png`. **Left panel = true colour, right panel = false
   colour (NIR-Red-Green).** The **yellow rectangle is the token you are
   scoring** — everything inside it, nothing outside. The rest of the image is
   context, and you need it: a floating mat and a reed bed look alike in colour,
   and only position tells them apart.
2. Open the reference imagery using the `google_maps_satellite`,
   `bing_aerial` or `esri_world_imagery` link for that row. **Google Earth Pro
   is best** — it exposes historical imagery with dates. Record **the date of the
   image you looked at** in `ref_image_date`.

   > **Licensing caveat:** all three sources are **proprietary** (Esri Master
   > License Agreement, Google ToS, Microsoft ToS) — not open data like the rest
   > of this project. Whether labels derived from them may be published is **not
   > established**. Record `ref_image_source` and `ref_image_date` for every
   > token so the question can be settled retroactively, and raise it rather than
   > assuming. See `LABELLING_GUIDE.md` §7.
3. Fill the five fractions in your sheet row. **They must sum to 1.00.** Work in
   steps of 0.05.
4. Fill `mat_type`, `turbidity`, `artifact`, `water_present`, `confidence`.
5. If the imagery genuinely does not support a call: set
   `cannot_determine = true` and leave the fractions blank. **Do not guess to
   avoid the blank.** An honest abstention is a useful label; a confident wrong
   one is not.

## 4. Rules that matter

- **If `gap_days` ends up above 60**, the token is flagged `LOW_CONFIDENCE`
  automatically when your sheet is validated. That is not an error — it means
  the reference image is too far in time from the satellite date to trust for
  the water/land boundary. Fall back to the Sentinel-2 panels and set
  `confidence` no higher than `medium`. **Do not leave `ref_image_date` blank**;
  the gap cannot be checked without it.
- **Do not look for the pseudo-label or any model output.** None is in the kit,
  on purpose, so that your judgement is not anchored. If you find one, tell us —
  it would invalidate the token.
- **`algal_bloom` is the class we trust least** (our own test found 53.9 % of
  index-labelled bloom tokens flip under a small threshold change). If you cannot
  separate bloom from mat, **split the difference and mark
  `confidence = low`.** Do not force a choice.
- **Mat vs shore vegetation is the call we need most.** If you get one thing
  right, get the water/land boundary right.
- **Do not fill in the `sum_check`, `gap_days` or `low_confidence` columns.**
  Those are computed when your sheet is validated.
- **Never change a label after seeing anyone else's labels.**

## 5. The 20 % overlap

`kit_manifest.csv` has `double_label = True` for **95 of the 419 tokens**.
Those must be labelled independently by **two** annotators, each in their own
file, **without discussing them first**. Agreement is then measured with
`scripts/p6_validate_and_agree.py`. If agreement on any class comes out below
**kappa 0.60**, the guide gets revised and a subset is relabelled — so do not be
surprised by a second pass.

The two annotators should be **different people** if at all possible. The same
person labelling twice measures self-consistency, not agreement.

## 6. How the work is split (already frozen, do not reorganise)

The split was fixed **before** any label existed, so it cannot be chosen to
flatter a result. Each token belongs to exactly one split:

| split | tokens | what it is for |
|---|---|---|
| **VALIDATION** | 127 | model development choices |
| **TEST** | 232 | the final number, touched once |
| **TRANSFER** | 60 | Varthur only — tests transfer, never mixed with Bellandur. **DEPRIORITISED — label these LAST, or not at all** (see below) |

> **Decision 2026-12-08: the 60-token Varthur arm is DEPRIORITISED.** It is too
> small for a transfer test at any defensible precision — 27 date blocks with a
> median of **one** token each — so it can support only a descriptive look. Do
> **Bellandur first and completely**; Varthur only if hours remain afterwards.
> Concentrating scarce annotator hours on Bellandur's date blocks raises the
> number of independent blocks, which is what Phase 7's power actually depends
> on (see `phase7/PHASE7_ANALYSIS_PLAN.md` §6–7). Varthur transfer is recorded
> as **UNKNOWN**, not as a failed test.

The split is by **date block**, not by random token: tokens from the same day and
adjacent tokens are strongly correlated, so a random split would leak. Blocks
touching the Phase 5 held-out window (2024-10-01 … 2026-11-30) were forced into
TEST.

**This means you should not work through the kit split-group by split-group, and
you should not deliberately leave TEST untouched** — you have to label all of it.
The split governs analysis, not your workflow. Just label in whatever order
suits you.

## 7. When you are done

1. Check every row: five fractions summing to 1.00, or `cannot_determine`.
2. Send the sheet(s) back. We run:

   ```
   python phase6/scripts/p6_validate_and_agree.py --sheets <your-dir> --guide v1.0.0
   ```

   which validates the sheets, computes the date gaps, measures agreement on the
   overlap, compares your labels against the pseudo-labels, and writes a ledger
   with a SHA-256 of every file.

## 8. How much to label — the honest number

The precision you get depends on how many tokens of the class you care about:

| target on `floating_mat` (prevalence ~0.10) | tokens needed (design-adjusted) |
|---|---|
| ±0.10 absolute at 95 % | **39** |
| ±0.05 absolute at 95 % | **154** |
| ±0.03 absolute at 95 % | **427** |

**Recommended: the 419 already in the kit.** That gives roughly ±0.05 on the mat
class *before* losses, with headroom for tokens that come back
`cannot_determine`, go `LOW_CONFIDENCE`, or fall in classes rarer than mat.

**Minimum useful: 250 tokens with at least 75 double-labelled.** Below about 250
the rare classes (bloom especially) cannot support any per-class claim.

**If you need ±0.03 on mat, say so before starting** — that needs roughly a
600-token kit and the sample frame should be extended first. Extending it after
labelling starts breaks the frozen split.
