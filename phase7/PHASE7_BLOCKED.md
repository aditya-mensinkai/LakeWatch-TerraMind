# PHASE 7 — BLOCKED AT PRECONDITIONS

**Status: STOPPED. No model has been trained, no comparator implemented, no
metric computed.** Written 2026-12-08.

The Phase 7 brief says: *"check first; stop and report if any fails"* and
*"If there are no human labels, stop and say so."* Three blocking preconditions
fail. Evidence below is the output of `scripts/p7_preconditions.py` →
`data/preconditions.json`.

---

## 1. The precondition result

```
=== 1. Phase 6 verdict and the frozen split ===
  [FAIL] PHASE6_REPORT.md verdict allows proceeding
         verdict reads: 'NOT ENOUGH LABELS TO PROCEED TO PHASE 7' -- it does NOT allow proceeding
  [PASS] frozen split manifest exists
  [PASS] split_assignment.csv matches the manifest hash
         e322004b8b1c7e66 vs e322004b8b1c7e66
         rule: date block: season-year (Oct-Feb) or calendar month; forced TEST blocks 5

=== 2. Human labels ===
    phase6\data\split_assignment.csv           rows  419  usable    0  does not carry all five fraction columns
    phase6\kit\kit_manifest.csv                rows  419  usable    0  does not carry all five fraction columns
    phase6\kit\LABELLING_SHEET_TEMPLATE.csv    rows  419  usable    0  template or manifest only
  TOTAL usable human-labelled rows in the repository: 0
  [FAIL] human labels exist
  [FAIL] documented annotator agreement exists

=== 3. Embeddings and Phase 4 findings ===
  [PASS] no stale embeddings           1488 stored chips checked, 0 stale
  [PASS] Phase 4 context-dependence available
  [PASS] Phase 4 batch-effect findings available

=== verdict ===
  blocking checks: 9   failing: 3
  PROCEED: False
```

**VERIFIED — zero usable human-labelled rows exist in the repository.** A
repository-wide scan for any CSV carrying a `kit_id` column plus all five
fraction columns returns exactly three files: the split assignment, the kit
manifest, and the empty sheet template. No `sheet_<name>.csv` has been returned.

## 2. What passes, so the wait is not wasted

Everything that does not depend on labels is in place and verified:

| asset | state |
|---|---|
| Frozen split manifest | `split_manifest.json`, hash verified, 3 splits, 5 blocks forced to TEST |
| Index thresholds for comparator (a) | already computed in Phase 6 from pseudo-labels only: `mndwi_water 0.0`, `ndvi_low 0.2`, `ndvi_mat 0.4`, `mndwi_veg 0.0`, `fai_bloom 0.0` |
| Embedding store | 1488 chips, both layers, 0 stale |
| Phase 4 context-dependence (§2.3) and batch effect (§5.4) | available for Task 1e and Task 4d |
| Phase 5 drift series + held-out scenes | available for Tasks 3d and 3e |
| Phase 6 design effect (ICC 0.279) | available for the block bootstrap in Task 3a |

**A caution already measured, before it can be forgotten:** the comparator that
Phase 7 is supposed to beat is **already known to be unstable**. Phase 6's
sensitivity test found that moving the dominance threshold by ±10 % flips the
derived hard label on **9.79 %** of tokens, and `algal_bloom` pseudo-labels flip
on **53.9 %**. Task 1a's "index rules" comparator inherits that fragility, so it
must be evaluated with the same instability reported alongside it — a probe that
beats a wobbly baseline on one draw may not on the next.

## 3. What is needed to unblock, precisely

Two annotators, `phase6/ANNOTATOR_INSTRUCTIONS.md`, and the 419-token kit. Concretely:

| # | needed | unlocks |
|---|---|---|
| 1 | **419 human-labelled tokens** (or the 250 minimum) | every task in Phase 7 |
| 2 | **two independent annotators** on the 95 double-labelled tokens | documented agreement — the second blocking failure |
| 3 | `ref_image_date` on every row | `gap_days`, `LOW_CONFIDENCE` flags (annotation guide §7) |

Minimum useful remains as Phase 6 stated: **250 tokens, ≥ 75 double-labelled.**
For ±0.05 on the mat class, 154 design-adjusted; for ±0.03, 427.

## 4. The number that will bound Phase 7 when labels arrive

Whatever the label count, the **effective sample size for every confidence
interval in Phase 7 is the number of independent DATE BLOCKS**, because the brief
requires resampling by date block, not by token. From the frozen split:

| split | tokens | **date blocks** | chip-date clusters | median tokens/block |
|---|---|---|---|---|
| **VALIDATION** | 127 | **19** | 87 | 5 |
| TEST | 232 | 29 | 161 | 5 |
| TRANSFER | 60 | 27 | 53 | 1 |

Only 17 of the 19 VALIDATION blocks carry ≥ 3 tokens.

**VERIFIED — Task 3c's paired comparison runs on 19 independent units.** For a
paired test at 80 % power and α = 0.05, the detectable effect size is
`d ≈ sqrt(8/19) = 0.65` block-level SD. **Phase 7 as designed can detect only
large differences between the TerraMind probe and the index rules; a moderate
difference (d ≈ 0.3–0.5) would need 32–89 blocks.**

This is stated now, before labelling, because the frozen split cannot be extended
afterwards: **the sample frame must be widened to cover more date blocks *before*
annotators start** if a moderate effect is to be resolvable. Otherwise Phase 7
will very likely return "insufficient evidence", and that will be a property of
the design, not of TerraMind.

## 5. Task 5 (Varthur transfer) — also UNKNOWN

60 Varthur tokens are sampled and frozen into a **TRANSFER** split (27 date
blocks, all single-token). **No Varthur human label exists**, so transfer is
**UNKNOWN**. Minimum to say anything about transfer: **≥ 60 Varthur tokens with
≥ 15 double-labelled**, spanning ≥ 10 date blocks; below that only a
presence/absence statement is defensible.

## 6. What I have NOT done

* **Not trained anything**, on pseudo-labels or otherwise.
* **Not implemented the comparators** (Tasks 1a–1e). Doing so is cheap, but their
  evaluation is the deliverable and cannot be run, and building them now would
  invite reporting numbers nobody can interpret against ground truth.
* **Not touched TEST**, and not read it.

## 7. What I will run the moment labels arrive

1. `p6_validate_and_agree.py --sheets <dir>` → validation, agreement, ledger.
2. If kappa < 0.60 on any class or `cannot_determine` > 20 %: guide revision and a
   relabel subset, **before** Phase 7 starts (Phase 6 §6 rule, frozen in advance).
3. Then Tasks 1→6 in order, with 5 seeds, hyperparameters on VALIDATION by
   grouped CV (groups = date block × sub-zone), and TEST touched once.

**Optionally, and only if you ask:** Tasks 3d (temporal stability of each
predictor on Phase 5's held-out sequences) and 3e (whether the probe explains
Phase 5's drift alerts) can be run **without human labels**, since neither needs
ground truth to compute. They would be labelled as *not evidence of value* — a
predictor can be perfectly stable and completely wrong. I have not run them.

## 8. Register

| # | item | label |
|---|---|---|
| P7-1 | Zero usable human-labelled rows exist | **VERIFIED** |
| P7-2 | Phase 6 verdict does not permit proceeding | **VERIFIED** |
| P7-3 | Frozen split manifest exists and hashes verify | **VERIFIED** |
| P7-4 | Store has no stale embeddings; Phase 4 findings available | **VERIFIED** |
| P7-5 | VALIDATION has 19 independent date blocks | **VERIFIED** |
| P7-6 | Only large effects (d ≳ 0.65) are detectable as designed | **VERIFIED** |
| P7-7 | Varthur transfer | **UNKNOWN** — no labels |
| P7-8 | Whether TerraMind adds value over indices for water state | **UNKNOWN** — and unanswerable until labels exist |
