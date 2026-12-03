# Scope Document — Urban Lake Early-Warning (Sentinel-2 L2A + TerraMind 1.0 Base)

**Status: DRAFT v0.1 — pre-engineering scope lock. All lake-history claims are cited; anything unverifiable is labeled.**

---

## 0. Assumptions (you did not fill these in)

Your brief left the INPUTS placeholders empty. I assumed: candidate lakes = **Bellandur, Varthur, Hussain Sagar** (the three you named); a small team (~2 ML + 1 GIS); one consumer-GPU laptop; no ground truth in hand yet; alert recipient unknown; no fixed deadline. Every downstream recommendation is robust to these assumptions changing, except where noted.

---

## 1. Pilot lake

**Recommendation: Bellandur Lake, Bengaluru (pilot). Secondary: Varthur Lake (transfer test).**

| Criterion | Bellandur | Varthur | Hussain Sagar |
|---|---|---|---|
| Documented hyacinth/bloom/froth history | Extensive, 2015–present [1][3][4][7][8] | Extensive, 2015–present [9][10][11] | Yes — algal blooms, frothing, "limnological death" warnings [12][13] |
| Dated evidence availability | High: NGT orders, expert-committee reports, repeated news [1][3][6][7] | High: NGT, KSPCB inspections, news [11][14] | Medium: HMDA project pages, news [12][15] |
| Size vs. 160 m × 160 m token | ~370 ha (~3.7 km²) [16] → roughly **140+ tokens** | ~180 ha (~1.8 km²) [16] → ~70 tokens | ~5.7 km² (unverified, commonly cited) → ~220 tokens |
| Monsoon cloud burden | Shared: Bengaluru gets ~960 mm/yr, peak Jun–Sep [17][18] | Same | Similar monsoon regime |
| Authority/NGO access | Active: NGT-mandated committees, BDA rejuvenation, citizen litigation [1][9] | Same actors; downstream of Bellandur, hydrologically linked | HMDA, Telangana PCB — different state, different contacts |

**Why Bellandur:** richest dated event record of the three (froth, fire, hyacinth coverage quantified at ~60% by an NGT-appointed committee in 2018 [7]), largest Bengaluru lake, and NGT proceedings create legally dated documents — the best available substitute for ground truth. Varthur is the ideal transfer test: same city, same sensor overpass, same monsoon, but different size and drying regime (reportedly half dry in 2025 [19]) — a good stress test for open-water-loss logic.

**Main risks:** Bellandur — chronically polluted; the "normal" state is itself bloom-like, which flattens the contrast between baseline and anomaly. Hussain Sagar — separate institutional actors in Telangana, weaker personal access, and the lake has an island (Buddha statue, Tank Bund causeway) that fragments token grids.

---

## 2. Decision statement

> **Draft:** "The alert tells BBMP/BDA lake managers and the NGT-appointed monitoring committee, within 10 days of a usable Sentinel-2 acquisition, that a named sub-zone of Bellandur Lake has shifted from its non-summer baseline toward vegetation-mat or bloom-dominated surface state, so that mechanical weed removal or STP/diversion intervention can be scheduled before full coverage."

**Cadence reality check.** Sentinel-2's stated ~5-day revisit at the equator is often quoted as the single-satellite figure; the two-satellite constellation (2A+2B, now 2A+2C) can give 2–5 day effective revisit at Bengaluru's latitude. **Unverified — confirm per-tile actual clear-scene counts from a catalog query (e.g., Copernicus Browser) before Phase 1.** During the June–September monsoon, clear acquisitions over Bengaluru will be far fewer than nominal; plan for **0–1 clear scenes per month in July–August** as an assumption, not a measurement. Verdict: the ~5-day-plus-cloud cadence **cannot support same-day or next-day response**, but it is adequate for "schedule desilting/weed removal before the next growth cycle" decisions, which is the only decision your system can honestly support. Pull **Sentinel-1 SAR into scope from the start of Phase 1, not later** — S1 sees through cloud, and TerraMind natively ingests S1 [20][21], so hyacinth-mat vs. open-water distinction under cloud is cheap to add. This is the single strongest descope-avoidance move available.

---

## 3. Season definition (Bengaluru)

Bengaluru rainfall is strongly bimodal/monsoonal: dry December–February, building from April, peak June–September (~240 mm in September alone), tapering to ~18 mm by December [17][18]. Hottest months are March–May (April average highs near 34 °C) [22].

- **Summer (excluded from baseline): March, April, May.** Justification: peak heat, low rainfall, maximum evaporation drawdown and natural level shrinkage — the months where "open-water loss" is most likely to be hydrology, not vegetation.
- **Monsoon (used, but flagged and cloud-filtered): June, July, August, September.** Expect severe scene scarcity; treat monsoon scenes as event-observation opportunities, not baseline contributors. October is post-monsoon transition (still wet early month) — include with flags.
- **Non-summer baseline window: October–February** (post-monsoon + dry winter, when water levels are seasonally stable and skies are clearest — February averages near-zero rain days [17]).
- **Standing caveat (your requirement #3):** summer evaporation and level change are exactly what the non-summer baseline exists to avoid conflating with blooms. Any March–May scene compared against the Oct–Feb baseline will show open-water loss by hydrology alone; the system must either suppress open-water-loss alerts in Mar–May or condition them on a within-summer reference.

---

## 4. Ground-truth inventory (dated, located events)

| Date | Event type | Sub-area | Source | URL | Reliability | Date basis |
|---|---|---|---|---|---|---|
| May 2015 | Froth + aerosol spill; lake fire same year | Whole lake / outlet | Economic Times | [3] | Medium (news) | Article recollection of 2015 pre-monsoon |
| ~Apr 2015 | Varthur froth, several feet high, spilled onto road | North discharge point, Varthur | TOI blog (Mar 2016) | [10] | Low (blog, "last April") | **Approximate** — back-dated from publication |
| Feb 2017 | Fire on Bellandur lake surface | Bellandur | NDTV (Apr 2017) | [4] | Medium | Article states "in February"; year = publication year 2017 |
| May 2017 | NGT interim directions: shut industries near Bellandur | Bellandur catchment | TOI | [1] | High (tribunal order reported) | Publication date 2017-04-19 |
| Aug 2017 | 10-ft froth at Varthur; Bellandur froth day before | Varthur outlet; Bellandur | NDTV | [8] | Medium | Publication date 2017-08-17 ("Wednesday") |
| Sep 2018 | 10-ft toxic foam after all-night rain; Yemalur/Byramangala also frothing | Bellandur + Varthur outlets | NDTV Swachh India / ET | [23][24] | Medium | Publication dates 2018-09-26 / 2018-09-27 |
| Jun 2018 | NGT 3-member commission: ~60% of Bellandur covered by hydrophytes incl. hyacinth | Whole Bellandur | TOI | [7] | High (committee finding) | Publication date 2018-06-20 |
| Jan 2018 | Large algal bloom around Hussain Sagar bund, frothing | Bund, all sides, Hussain Sagar | TOI Hyderabad | [13] | Medium | Article says "noticed on Sunday" (pub Jan 2018) |
| Oct 2023 | Fish kill at Varthur ~1 week after sewage-channel breach | Varthur | Bangalore Mirror | [11] | Medium | Publication date 2023-10-17 |
| 2025 (ongoing) | ~Half of Varthur lake dry; separate storm-drain built | Varthur | The South First | [19] | Low–medium | Report from thefield, May 2025 |

**Gaps I could not fill with verified sources:** (a) no continuous dated hyacinth-extent series for any lake; (b) no KSPCB water-quality station data with exact sampling dates retrieved yet (exists — see below); (c) 2019–2022 Bellandur event record thinner in my search results than 2015–2018 — this is a search-coverage gap, **not** evidence of no events. Do not treat the table as complete.

**Sources to contact directly:**
- **KSPCB (Karnataka State Pollution Control Board)** — quarterly lake water-quality monitoring reports with sampling dates.
- **T.V. Ramachandra / Energy & Wetlands Research Group, IISc** — long-term Bellandur/Varthur monitoring, and the Rejuvenation Blueprint [25]; the single most valuable academic partner.
- **NGT's expert committee records** (via the Central Pollution Control Board, which ran Bellandur monitoring under NGT orders).
- **Citizen groups:** Varthur/Bellandur lake activist networks quoted in coverage (e.g., Jagadeesh Reddy, [11]); "Friends of Lakes" Bengaluru.
- **HMDA + Telangana PCB** for Hussain Sagar if it stays in scope.

---

## 5. Success metrics

Given the ground truth above (≈8–10 dated events per lake cluster, mostly 2015–2018, no per-event extent maps), targets must be modest:

| Metric | Target | Justification |
|---|---|---|
| Detection rate on known dated events | ≥ 60% of table events within 2 acquisitions of event date | News-dated events are coarse anchors; some fall in clouded monsoon; a missed 2017 monsoon event may be unobservable by S2 regardless of model quality |
| Median lead time vs. event report | ≥ 0 days (i.e., detection no later than news report) | With ~5-day + clouds cadence, true "lead" over news is only claimable for slow hyacinth spread, not flash froth. Target lead of 1–2 weeks applies **only** to hyacinth/mat growth trajectories |
| False alarms per season (non-summer) | ≤ 1 per lake per 3-month non-summer window | With no confirmed-negative labels, this is measurable only via manual review of flagged scenes; set it as a review protocol, not an automatic metric |
| Token-level agreement with hand labels | ≥ 80% (Cohen's κ ≥ 0.6) on ≥ 200 hand-labeled tokens | You must create these labels yourself; 200 tokens ≈ 2–3 days of analyst time |
| Improvement over MNDWI/NDVI-only baseline | ≥ 15 percentage points on the token task, or ROC-AUC +0.1 | Hyacinth mats vs. algae vs. glint vs. turbid water is exactly where spectral indices struggle and embeddings should help; if the gain is < 5 points, TerraMind's cost is not justified — that is itself a valid finding |

**Explicit downgrades:** no per-event spatial-extent validation is possible (no ground truth maps exist); "affected sub-zones" accuracy is unverifiable beyond hand-label agreement.

---

## 6. Risk register (top 8)

| # | Risk | Likelihood | Impact | Early warning sign | Mitigation |
|---|---|---|---|---|---|
| 1 | Chronically polluted baseline (Bellandur's "normal" ≈ bloom state) | High | High | Baseline cluster itself separates from clean-water reference | Use within-lake temporal baselines, not absolute thresholds; consider Varthur pre-2015 imagery if available |
| 2 | Monsoon cloud gaps (0–1 clear scenes Jul–Aug) | High | Medium | Scene-count audit at Phase 1 week 1 | Sentinel-1 from day one; monsoon flagged, not alarmed |
| 3 | Label scarcity (no dated extent maps) | High | High | Labeling stalls in week 2 | 200+ hand tokens + event-window pseudo-labels; partner with IISc |
| 4 | Sun glint / specular water reflectance mimics bloom tokens | Medium | Medium | Glint-flagged L2A scenes (S2 sun-glint flags / view geometry) | Filter high-glint geometries; use S1 as cross-check |
| 5 | Shoreline mixed tokens (160 m cells straddling land/water) | High | Medium | Boundary tokens unstable between dates | Lake-boundary mask erosion (drop 1-token ring); fixed lake polygon per lake |
| 6 | Lake boundary/extent errors (seasonal drying, encroachment) | Medium | High | Open-water area drifting > 15% baseline | Varthur 2025 partial drying [19] proves this is real; use per-sub-zone stable geometry, re-detect water mask each scene |
| 7 | Froth (the headline event) largely undetectable at 10 m + event lasts < revisit | High | Medium | No froth event in table detectable in imagery | Accept froth as out of detection scope; target hyacinth/algal-state shifts instead |
| 8 | Institutional non-response (alerts go nowhere) | Medium | High (for impact) | No named recipient after Phase 1 | Lock an alert consumer (BBMP/BDA/NGT committee/NGO) before building alert payloads |

---

## 7. Go / No-go

**Feasible as scoped — conditionally GO**, for a hyacinth/surface-state-shift and open-water-loss early-warning system. **Not feasible:** froth early-warning, and any claim of pixel-level event attribution. Conditions to proceed:

1. A scene-availability audit (Phase 1, week 1) confirms ≥ ~20 clear L2A acquisitions over Bellandur across Oct–Feb of at least one recent year, and a workable monsoon S1 cadence.
2. You can hand-label ≥ 200 tokens from non-summer scenes.
3. At least one named alert recipient commits (even informal NGO receipt counts).
4. TerraMind embeddings beat the MNDWI/NDVI baseline by the §5 margin on your token task — otherwise descope to the index baseline and save the compute.

**Descope ladder if conditions fail:** no. 4 fails → classical indices + threshold change detection; no. 2 fails → reduce to lake-level (not sub-zone) alerts; no. 1 fails → Bengaluru → drier-climate lake or monsoon-excluded design only.

---

## Open questions (I ask only these three — they block progress)

1. **Who receives the alerts?** This determines payload format, cadence, and whether the project has any real-world effect.
2. **Can you secure IISc (Ramachandra group) or KSPCB cooperation for dated water-quality/hyacinth data?** Without it, your validation set stays at ~8–10 coarse events and success metrics stay soft.
3. **Is Hussain Sagar in or out of Phase 1?** It doubles institutional overhead for little extra evidence; I recommend out until the Bengaluru pilot works.

## The three decisions you must make before Phase 1

1. **Confirm Bellandur pilot + Varthur transfer, drop Hussain Sagar to Phase 2.**
2. **Commit Sentinel-1 as a first-class input from day one** (cloud-proof, TerraMind-native), not a fallback.
3. **Define the alert consumer and the response window** (who acts, on what, within how many days) — the §2 decision sentence must be signed off as the project's contract.

---

## References

- [1] TOI — NGT orders industries shut near Bellandur: https://timesofindia.indiatimes.com/city/bengaluru/bellandur-lake-froth-fire-shut-down-industries-in-vicinity-says-ngt/articleshow/58261427.cms
- [2] India Legal (via IISc archive) — Bengaluru lakes, NGT red alert: https://wgbis.ces.iisc.ac.in/energy/wetlandnews/News-December2018/new/Bengaluru%20Lakes%20%20Red%20Alert%20%20India%20Legal%2023%20dec%202018.pdf
- [3] Economic Times — Bellandur clean-up, 2015 froth & fire history: https://economictimes.indiatimes.com/news/politics-and-nation/why-bellandur-lake-clean-up-exercise-could-snap-many-human-linkages/articleshow/58411010.cms
- [4] NDTV — Bellandur fire (Feb 2017) and clean-up: https://www.ndtv.com/bangalore-news/bengalurus-bellandur-lake-which-burst-into-flames-finally-being-cleaned-1685929
- [5] Bangalore Mirror — NGT questions on Bellandur (Aug 22, 2017 hearing): https://bangaloremirror.indiatimes.com/bangalore/civic/national-green-tribunal-fumes-over-bellandur-froth-demands-answers/articleshow/60109424.cms
- [6] Bangalore Mirror — NGT fines govt for Bellandur/Varthur: https://bangaloremirror.indiatimes.com/bangalore/civic/ngt-fines-govt-palike-for-failing-citys-two-big-lakes/articleshow/66977879.cms
- [7] TOI — NGT commission: 60% hyacinth coverage (Jun 2018): https://timesofindia.indiatimes.com/city/bengaluru/crores-spent-yet-weeds-choke-bellandur-lake/articleshow/64654869.cms
- [8] NDTV — 10-ft froth at Varthur, Bellandur froth (Aug 2017): https://www.ndtv.com/bangalore-news/residents-trapped-as-bengaluru-lakes-froth-like-never-before-10-points-1738638
- [9] Economic Times — Bellandur/Varthur frothing again (Sep 2018): https://economictimes.indiatimes.com/news/politics-and-nation/its-not-switzerland-bengalurus-bellandur-lake-spews-10-ft-high-toxic-foam/annual-affair/slideshow/65977965.cms
- [10] TOI blog — Varthur April froth (pub. Mar 2016): https://timesofindia.indiatimes.com/blogs/twinkle-twinkle/sewage-kills-scary-snapshots-of-bangalore-lakes/
- [11] Bangalore Mirror — Varthur fish kill after sewage breach (Oct 2023): https://bangaloremirror.indiatimes.com/bangalore/others/somethings-fishy-here/articleshow/104507118.cms
- [12] HMDA — Hussain Sagar pollution & eutrophication overview: https://www.hmda.gov.in/hlpic1/
- [13] TOI Hyderabad — Algal bloom / frothing at Hussainsagar (Jan 2018): https://timesofindia.indiatimes.com/city/hyderabad/red-alert-over-green-cover-at-frothing-hussainsagar/articleshow/62408449.cms
- [14] TOI — KSPCB chief inspects Varthur fish kill (Oct 2016): https://timesofindia.indiatimes.com/city/bengaluru/fish-kill-kspcb-chief-inspects-varthur-lake/articleshow/54473847.cms
- [15] Wikipedia — Hussainsagar Lake and Catchment Area Improvement Project: https://en.wikipedia.org/wiki/Hussainsagar_Lake_and_Catchment_Area_Improvement_Project
- [16] Bangalore Mirror — Bellandur 370 ha, Varthur 180 ha (also Deccan Herald 370.30/180.30 ha): https://bangaloremirror.indiatimes.com/bangalore/others/bellandur-a-warning-bell-for-bengaluru/articleshow/57238208.cms ; https://www.deccanherald.com/india/karnataka/bengaluru/bellandur-varthur-lakes-to-become-water-sports-hubs-642579.html
- [17] Weather-atlas — Bengaluru monthly rainfall: https://www.weather-atlas.com/en/india/bengaluru-climate
- [18] climate-data.org — Bengaluru ~960 mm/yr, Aw: https://en.climate-data.org/asia/india/karnataka/bengaluru-4562/
- [19] The South First — Varthur half-dry, 2025: https://thesouthfirst.com/karnataka/once-a-lifeline-now-a-threat-farmers-grapple-with-toxic-waters-of-varthur-and-bellandur-lakes/
- [20] Copernicus Data Space — TerraMind patch embeddings on openEO (224×224 @ 10 m, 768-dim): https://documentation.dataspace.copernicus.eu/APIs/openEO/openeo-community-examples/python/60_geospatial-embeddings/terramind/terramind-embedding.html
- [21] Copernicus news — TerraMind embeddings from S1 and S2: https://dataspace.copernicus.eu/news/2026-9-25-new-openeo-community-example-generate-terramind-embeddings-sentinel-1-and-sentinel-2
- [22] climate-zone — Bengaluru April hottest: https://www.climate-zone.com/climate/in/bengaluru
- [23] NDTV Swachh India — 10-ft froth after rain (Sep 2018): https://swachhindia.ndtv.com/rain-leaves-bengalurus-bellandur-lake-with-10-feet-high-snowy-froth-25321/
- [24] TOI — Varthur pollution, 30→2 fish species (2016): https://timesofindia.indiatimes.com/city/bengaluru/pollution-threat-once-home-to-30-fish-species-varthur-lake-has-only-two-left/articleshow/54204823.cms
- [25] ResearchGate — Bellandur & Varthur Lakes Rejuvenation Blueprint (IISc): https://www.researchgate.net/publication/318318465_Bellandur_and_Varthur_Lakes_Rejuvenation_Blueprint
