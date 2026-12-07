# DRAFT AMENDMENT — TIERED LABELS. **NOT APPLIED.**

**Status: DRAFT, not in force.** The operative plan is `PHASE7_ANALYSIS_PLAN.md`
v1.0.0 (sha256 `07799c6253935b87…`). This draft becomes binding only if the
project owner adopts it, and adopting it requires **re-hashing the plan before
any label returns**. It is written now so the decision can be made cheaply if
reference imagery turns out to limit the block count.

---

## 1. Why a tiered design is on the table

Phase 7's power depends on the number of independent **date blocks**, and a block
is usable only if reference imagery exists within the gap limit of the Sentinel-2
date. The live World Imagery service holds a single date over this lake, and
although the Wayback archive adds historical capture dates, the total may still
be well short of the ~12 blocks the power simulation needs for a useful test.

A tiered design trades evidential strength per label for many more labels:

| | **Tier 1** | **Tier 2** |
|---|---|---|
| what the annotator sees | high-resolution reference imagery **plus** the Sentinel-2 panels | **only** the Sentinel-2 panels |
| what it can establish | real-world lake surface state, to within the reference image's own accuracy | what a human sees in the same 10 m pixels a model reads |
| gap constraint | tight (see §4) — the reference must be close in time | none beyond the S2 acquisition itself |
| dates available | few | many — every Sentinel-2 date is usable |
| supports the primary endpoint decision | **yes** | **no** |
| can validate against ground truth | yes, within the reference's accuracy | **no** |

## 2. The claim wording — this is the whole point of the amendment

Tier 2 is **not** a weaker version of Tier 1. It answers a different question, and
every sentence built on it must say which one.

**Tier 1 results may be written as:**

> "…maps open-water fraction with a mean absolute error of X against
> human-labelled tokens, where the human labels were made from independent
> high-resolution imagery acquired within N days of the Sentinel-2 acquisition."

**Tier 2 results may be written only as:**

> "…**agrees with a human reading of the same Sentinel-2 imagery** at a mean
> absolute difference of X in open-water fraction."

**Tier 2 results must NOT be written as:**

* "accuracy", "error against ground truth", "correctly identifies mats"
* "the model detects X" — a Tier 2 label cannot establish that X was there
* anything pooled with Tier 1 without the tier stated per row

### 2.1 The circularity that Tier 2 introduces, stated plainly

A Tier 2 label is a human's reading of the **same 10 m pixels** the model is
scored against. Two consequences:

1. **A model that reproduces the index arithmetic will score well**, because the
   human is also reading reflectance. Tier 2 cannot show that the embedding
   *knows* anything the indices do not — which is precisely the question Phase 7
   exists to answer.
2. **Tier 2 over-states agreement for any method that is smooth**, and
   under-states it for methods that use information invisible at 10 m. It is
   biased in the direction of the simpler comparator.

**Therefore: Tier 2 cannot be used for the Phase 7 decision on whether TerraMind
adds value.** It can be reported as a secondary, clearly-labelled agreement
analysis, and it can be used for training volume. It cannot be the endpoint.

### 2.2 What Tier 2 *is* legitimately good for

* measuring whether the *index rules* and a *trained probe* disagree in the same
  places a human would call ambiguous;
* building a much larger **stratified error analysis** — where methods fail by
  season, sub-zone and artifact, with real human judgments rather than
  pseudo-labels;
* an abstention/coverage curve on a large sample;
* training volume, if anyone wants it (it is closer to the target than
  pseudo-labels, though still not independent of the sensor).

## 3. Decision rule if this amendment is adopted

The four-outcome rule in the operative plan (§11) is unchanged **for Tier 1**.
Added:

| outcome | rule with tiering in force |
|---|---|
| **TerraMind adds value** | unchanged, **Tier 1 only** |
| **Complementary** | unchanged, **Tier 1 only** |
| **No clear benefit** | unchanged, **Tier 1 only** |
| **Insufficient evidence** | may now be *partially* resolved: if Tier 1 yields < 12 blocks, report the Tier 1 result as underpowered **and** the Tier 2 agreement result separately, and state explicitly that the Tier 2 number does not decide the question |

## 4. Gap limits — tightened, on review

The operative plan used 60 days. That is too long for floating vegetation, which
on Bellandur reorganises within weeks. Amended:

| tier | gap limit | rationale |
|---|---|---|
| **Tier 1 primary** | **≤ 14 days** | a mat can move a long way in two weeks; this is the strongest claim tier |
| Tier 1 secondary | ≤ 30 days | reported separately, never pooled with the ≤14 d set |
| Tier 1 weak | ≤ 60 days | reported but **not** used for a headline number |
| **Tier 2** | not applicable | the label is the S2 acquisition itself |

Date blocks are counted **per gap tier**. A block that only qualifies at 60 days
does not count toward the ≤14-day analysis.

## 5. Reference clustering

Sentinel-2 dates that share **one reference image** are **one cluster**, not
independent blocks. Adopted from review. Two S2 dates 5 days apart that both
match the same 2026-01-08 WorldView scene carry one piece of independent ground
truth between them, however many tokens they contribute.

**Blocks are therefore counted as distinct reference capture dates**, and the
gap-tier counts in §4 are cluster counts. The earlier "15 dates" figure in
`PHASE7_BLOCKED.md` is **wrong on this point** and is superseded: those 15 dates
shared a single reference image, i.e. **one cluster**.

## 6. Practical requirements if adopted

1. **Two kit variants** — Tier 1 tokens show reference links; Tier 2 tokens
   explicitly withhold them, and the sheet carries a `label_tier` column.
2. **Annotators must not be told whether a token is Tier 1 or Tier 2** beyond
   what the imagery itself reveals, so the two tiers are comparable in effort.
3. **`label_tier` is a required field** and every subsequent script that reads a
   sheet must refuse to pool tiers silently.
4. **The filler must confirm the reference gap per token**, so the ≤14/≤30/≤60 d
   tiers are computed rather than declared.
5. **Re-hash the plan** (`PHASE7_ANALYSIS_PLAN.md`) with this amendment merged,
   before the first label returns. Until that happens, this file is inert.

## 7. Recommendation

**Do not adopt yet.** Adopt only if the Wayback sweep and the annotator proforma
both come back with fewer than ~12 usable reference clusters — at which point the
choice is between a well-evidenced *insufficient evidence* verdict on the primary
question, or a larger Tier 2 agreement study that **cannot answer that question**
but can still support Phase 8's error analysis. That is a trade the owner should
make explicitly, not one this agent should make silently.
