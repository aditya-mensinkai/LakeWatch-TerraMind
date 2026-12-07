# PHASE 5 SCORING CONTRACT — v1.0.0

**Frozen 2026-12-07, before any drift score, baseline or threshold was computed.**
Confirmed by the project owner on 2026-12-07. Machine-readable copy:
`phase5/data/scoring_contract.json`. Any change to this file invalidates every
downstream artifact and requires re-running from Task 2.

---

## 1. Decisions (confirmed)

| # | decision | value |
|---|---|---|
| D1 | Pilot lake | `bellandur` |
| D2 | **Scoring token set** | `water_class == CORE`, i.e. `core_overlap ≥ 0.95` on owned `INTERIOR` tokens → **22 tokens, all in `BEL_001_001`** |
| D3 | Sensitivity token set (reported, never primary) | `water_class == CORE_EDGE` (10 tokens) |
| D4 | **Bank scheme** | **rolling trailing window** |
| D5 | Purpose | **A (recovery/relapse) + B (absolute state)**, Bellandur only |

## 2. Frozen parameters

### 2.1 Time split (unchanged from `p5lib.py`, fixed before Task 1)

| window | dates |
|---|---|
| baseline fitting | 2017-10-01 … 2024-02-29 |
| gap (scored by neither) | 2024-03-01 … 2024-09-30 |
| **held-out** | **2024-10-01 … 2026-11-30** |

### 2.2 Rolling bank definition

For a scene at date `t` in the baseline window, its bank is

```
bank(t) = { j : t − W ≤ date_j < t − B }
```

- `W = 730 days` (two season-years of trailing history)
- `B = 15 days` (blocked exclusion, so a near-duplicate of the scored scene
  cannot sit in its own bank — the Phase 4 §9 leakage problem)
- minimum bank size `min_bank = 8`; below that the scene is **unscored**, not
  scored with a thin bank
- the bank may span a regime boundary **by design**: that is how a change
  registers as drift

### 2.3 Regimes (from the Item 2 change-point analysis; used for reporting only)

| regime | season-years | median water-like frac (core) |
|---|---|---|
| R1 open water | 2017-18, 2018-19 | 0.85 |
| R2 transition | 2019-20 | 0.34 |
| R3 mat-covered low | 2020-21, 2021-22, 2022-23 | 0.01–0.13 |
| R4 partial return | 2023-24 | 0.37 |

R2/R3 boundaries are **threshold-derived (ASSUMED)**; R4 onset is **PLAUSIBLE, not
established** — it appears in the thresholded water-fraction statistic and not in
unthresholded NDVI.

### 2.4 Anti-peeking rules carried into Task 2

1. **No held-out date may be read** (features, indices, embeddings, drift) until
   Task 6, and then exactly once.
2. **Layer 5 vs 11 is decided on baseline data only.** Phase 4's probe touched
   2026 dates, so its conclusion does not count as evidence here.
3. **Method selection uses label-free criteria only** (§3). The R3/R4 contrast is
   reported after selection, never used to choose.
4. **"Mat" is not a measurement.** Reports say *water-like* / *vegetation-like*
   fraction. Mat-type attribution belongs to Phase 6 labelling.

## 3. Method selection criteria (label-free)

The drift method — layer, bank statistic, token aggregation — is chosen by two
criteria that reference **no anomaly, event or regime label**:

| criterion | definition | direction |
|---|---|---|
| **C1 bank-split agreement** | split the bank in two by date parity; score every scene twice; Spearman ρ between the two drift vectors | higher is better |
| **C2 temporal noise** | mean \|Δdrift\| over scene pairs ≤ 7 days apart, divided by the drift IQR | lower is better |

Candidate axes: layer ∈ {5, 11}; bank statistic ∈ {centroid, kNN k=5}; token
aggregation ∈ {mean, max}; validation ∈ {blocked ±15 d, leave-one-out}.

C1 and C2 are label-free, so selecting on them cannot leak the answer. The
regime contrast is printed **after** selection as a sanity check and is not
allowed to change the choice.

## 4. Register

| # | item | label |
|---|---|---|
| C1 | CORE = 22 tokens is a valid lake-surface set | **ASSUMED** (no ground-truth mask; chosen for consistency with `INTERIOR_FRAC`) |
| C2 | W=730 d, B=15 d, min_bank=8 are sensible | **ASSUMED** |
| C3 | Effective tokens ≈ 1.6, effective scenes ≈ 8.1 (`ess.json`) | **VERIFIED** |
| C4 | Held-out window has never been scored by Phase 5 | **VERIFIED** |
| C5 | Held-out window was seen in Phase 4 for layer choice and 9 spot-check rows | **VERIFIED** — hence rule 2.4.2 |
| C6 | The four regimes are real and not thresholding artefacts | **PARTLY** — locations of R2/R3 are threshold-derived |
