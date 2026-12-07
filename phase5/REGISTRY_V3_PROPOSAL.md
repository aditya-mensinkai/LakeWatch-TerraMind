# PROPOSAL — lakewatch registry v2.0.0 → v3.0.0

**Status: PROPOSED, not implemented.** Phase 2 is a legacy module; per the standing
rule this document proposes the change and does not edit it.

Raised by Phase 5 Task 1. Evidence: `phase5/data/diag_token_regions.json`,
`phase5/data/ess.json`, `phase5/figures/diag_interior_tokens.png`.

---

## 1. The defect

`phase2/lakewatch_registry.py:376` assigns token class from the OSM reference
polygon only:

```python
if ref_ov >= INTERIOR_FRAC:      # 0.95
    cls = "INTERIOR"
elif ref_ov >= SHORELINE_MIN:    # 0.05
    cls = "SHORELINE"
```

The registry already computes and stores `core_overlap` (overlap with the JRC
permanent-water core, `OCC_THRESHOLD = 50`) at line 390, but **no classification
rule uses it**.

For Bellandur the reference polygon and the permanent-water core differ by a
factor of **4.07**:

| geometry | area | source |
|---|---|---|
| reference | **3.154 km²** | OSM |
| core | **0.775 km²** | JRC occurrence ≥ 50 % |
| IoU | 0.676 | `phase2/registry/build_summary.json` |

Consequence, measured (**VERIFIED**, 76 baseline scenes, 2017-10-01…2024-02-29):
of the 80 owned `INTERIOR` tokens, **32 — every token of `BEL_001_000` — have
`core_overlap == 0.0` exactly** and are water-like in **0/76** scenes (median
water-like fraction 0.000, maximum 0.219). They are land classified as lake.

## 2. Proposed change

### 2.1 Add a `water_class` column — do not redefine `class`

```python
core_ov = token.core_overlap          # already stored
water_class = np.select(
    [core_ov >= 0.95, core_ov >= 0.05],
    ["CORE", "CORE_EDGE"],
    default="NONCORE",                # includes INTERIOR with core_ov < 0.05
)
```

Resulting Bellandur/token counts (**VERIFIED**):

| water_class | `BEL_001_000` | `BEL_001_001` | total |
|---|---|---|---|
| CORE (≥0.95) | 0 | 22 | **22** |
| CORE_EDGE (0.05–0.95) | 0 | 10 | 10 |
| NONCORE (<0.05) | 32 | 16 | 48 |
| | 32 | 48 | **80** |

**Why additive rather than redefining `INTERIOR`:** `class` is quoted in
`PHASE2_REPORT.md`, used by Phase 4's sub-zone query, and recorded in Phase 5's
Task 1 outputs. Redefining it would silently change the meaning of already-written
results. A new column keeps v2 analyses reproducible and makes the scoring set an
explicit choice.

### 2.2 Threshold choice — state it, because it is a judgement

`core_overlap ≥ 0.95` mirrors the existing `INTERIOR_FRAC = 0.95` convention and
keeps the two rules structurally identical. Alternatives, for the record:

| rule | tokens kept |
|---|---|
| centroid inside core (used in Phase 5 Task 1) | 30 |
| `core_overlap ≥ 0.50` | 31 |
| `core_overlap ≥ 0.90` | 23 |
| **`core_overlap ≥ 0.95`** | **22** |
| `core_overlap ≥ 0.99` | 18 |

The area-fraction rule is preferred over the centroid rule for consistency with
how `INTERIOR`/`SHORELINE` are already defined. **This is ASSUMED, not verified** —
no ground-truth water mask exists to score these against.

### 2.3 Minor zones need a different instrument

`NE_INFLOW` (4 INTERIOR tokens) and `S_OUTLET` (3) cannot carry token-level
alerts — a 160 m token spans the whole channel. Proposal: add a `zones` layer
holding those two as polygons, and have Phase 6/8 report them from **10 m index
pixels** inside the zone instead of token fractions. The token grid stays as-is
for the main basin.

### 2.4 Lineage — add the registry version where it is currently missing

`phase4/store/manifest.json` `lineage` records model, recipe, torch and
terratorch versions but **not the registry version** (checked: no
`registry_version` key anywhere in the manifest). Embeddings are per-token and
independent of token class, so a registry bump requires **no re-embedding** — but
it does silently change every class- and sub-zone-based query, because
`EmbeddingStore.token_map()` reads the gpkg live.

Proposal: write `registry_version` into the store manifest, and record it in
Phase 5's frozen baseline artifact alongside the recipe version.

### 2.5 Validation check to add

> No token with `core_overlap == 0` may appear in the default scoring set.

This is a one-line assertion that would have caught the defect at build time.

---

## 3. Cost and blast radius

| item | impact |
|---|---|
| Re-embedding | **none** — classes are metadata, tokens are unaffected |
| Phase 2 report | unchanged; add a v3 section |
| Phase 3 chips | unaffected (`tok_index` unchanged) |
| Phase 4 store | unaffected; manifest gains `registry_version` |
| Phase 5 | **must re-run** any class-based selection and record which version it used |
| Phase 6 labelling | must stratify by `water_class` — open-water examples live mostly in 2017-2019 |

## 4. Register

| # | item | label |
|---|---|---|
| V1 | 32 `BEL_001_000` INTERIOR tokens are never water-like in 76/76 baseline scenes | **VERIFIED** |
| V2 | Reference polygon is 4.07× the JRC core; IoU 0.676 | **VERIFIED** |
| V3 | `core_overlap ≥ 0.95` is the right cut for "is this token lake" | **ASSUMED** |
| V4 | 10 m pixels, not 160 m tokens, suit the inflow/outlet zones | **ASSUMED** |
| V5 | A registry bump needs no re-embedding | **VERIFIED** (token indexing is class-independent) |
