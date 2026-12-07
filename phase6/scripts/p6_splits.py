"""Phase 6 Task 6 — freeze the VALIDATION/TEST split, before any label exists.

The split is assigned **now**, to the sampled tokens, so that when the sheets
come back the partition is already determined and cannot be chosen to flatter a
result.  Scripts and rules are frozen; only the labels are pending.

Blocking rule
-------------
* The unit is one (token, date) observation, `kit_id`.
* **Primary block: DATE.**  A block is a *season-year* (Oct-Feb) for baseline
  season dates and a *calendar month* otherwise.  Every token in a block goes to
  the same split, so no chip-date is ever on both sides.  Neighbouring tokens and
  same-day tokens are strongly correlated (Phase 6 measured ICC = 0.279 within
  chip-date), which is exactly why splitting by token is forbidden.
* Blocks are ordered chronologically and assigned alternately VALIDATION, TEST,
  VALIDATION, ... so no split is a single contiguous era.
* **Forced rule (Task 6b): any block touching the Phase 5 held-out window
  (2024-10-01 .. 2026-11-30) goes to TEST**, overriding the alternation.
* **Varthur is a separate TRANSFER split** and is never mixed with Bellandur.

Chip-level blocking is NOT achievable here and this is stated rather than
fudged: all 22 CORE tokens and the entire water core (0.775 km2) lie in
BEL_001_001, so a chip-level split would put the whole water core on one side.
The chip mix per split is reported instead.

Outputs
    data/split_assignment.csv     kit_id -> split
    data/split_manifest.json      rule, block map, counts, sha256
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "phase6" / "data"

HOLDOUT_START = pd.Timestamp("2024-10-01")
HOLDOUT_END = pd.Timestamp("2026-11-30")
CLASSES = ["open_water_frac", "floating_mat_frac", "algal_bloom_frac",
           "emergent_shore_veg_frac", "bare_built_other_frac"]


def date_block(d: pd.Timestamp) -> str:
    """Season-year for Oct-Feb dates, calendar month otherwise."""
    if d.month >= 10:
        return f"SY{d.year}-{str(d.year+1)[2:]}"
    if d.month <= 2:
        return f"SY{d.year-1}-{str(d.year)[2:]}"
    return f"M{d.year}-{d.month:02d}"


def main() -> int:
    sf = pd.read_parquet(DATA / "sample_frame.parquet")
    sf["date"] = pd.to_datetime(sf["date"])
    sf["block"] = [date_block(d) for d in sf.date]
    print(f"sampled tokens: {len(sf)}   date blocks: {sf.block.nunique()}")

    # ---- chronological block order, alternating assignment ---------------
    order = (sf.groupby("block").date.min().sort_values().index.tolist())
    assign = {b: ("VALIDATION" if i % 2 == 0 else "TEST")
              for i, b in enumerate(order)}
    # forced: any block touching the Phase 5 held-out window -> TEST
    forced = []
    for b in order:
        d0, d1 = sf.loc[sf.block == b, "date"].min(), sf.loc[sf.block == b, "date"].max()
        if (d0 <= HOLDOUT_END) and (d1 >= HOLDOUT_START):
            if assign[b] != "TEST":
                forced.append(b)
            assign[b] = "TEST"
    print(f"blocks touching the Phase 5 held-out window forced to TEST: {forced}")

    sf["split"] = sf.block.map(assign)
    sf.loc[sf.lake == "varthur", "split"] = "TRANSFER"

    print("\n=== block -> split ===")
    bl = (sf.groupby(["block", "split"]).size().rename("n").reset_index()
          .sort_values("block"))
    print(bl.to_string(index=False))

    print("\n=== split sizes ===")
    print(sf.split.value_counts().to_string())

    print("\n=== counts per pseudo-label class per split (proxy for the real mix) ===")
    ct = pd.crosstab(sf.split, sf.pseudo_dominant)
    print(ct.to_string())
    print("\n  as row share %:")
    print((ct.div(ct.sum(axis=1), axis=0) * 100).round(1).to_string())

    print("\n=== chip / sub_zone / season mix per split ===")
    for col in ("chip_id", "sub_zone", "season", "phase5_window"):
        print(f"  {col}:")
        print(pd.crosstab(sf.split, sf[col]).to_string())

    # ---- warnings --------------------------------------------------------
    # The invariant is PER LAKE. A date block legitimately holds Bellandur
    # tokens (VALIDATION or TEST) and Varthur tokens (TRANSFER) at once, because
    # the lake is a separate axis from the date block. What must never happen is
    # a block straddling VALIDATION and TEST.
    print("\n=== checks ===")
    vt = sf[sf.split.isin(["VALIDATION", "TEST"])]
    spans = vt.groupby(["lake", "block"]).split.nunique()
    n_bad = int((spans > 1).sum())
    print(f"  (lake, block) pairs straddling VALIDATION and TEST: {n_bad} "
          f"(must be 0)")
    if n_bad:
        print(spans[spans > 1].to_string())
    assert n_bad == 0, "a date block straddles VALIDATION and TEST"
    cd = vt.groupby(["lake", "chip_id", "date"]).split.nunique()
    print(f"  chip-dates straddling VALIDATION and TEST: {int((cd > 1).sum())} "
          f"(must be 0)")
    assert int((cd > 1).sum()) == 0
    v_lakes = set(sf.loc[sf.lake == "varthur", "split"])
    print(f"  Varthur splits: {v_lakes} (must be {{'TRANSFER'}})")
    assert v_lakes == {"TRANSFER"}
    b_lakes = set(sf.loc[sf.lake == "bellandur", "split"])
    print(f"  Bellandur splits: {b_lakes} (must be VALIDATION/TEST only)")
    assert "TRANSFER" not in b_lakes
    bel = sf[sf.lake == "bellandur"]
    print(f"  Bellandur tokens in VALIDATION {int((bel.split=='VALIDATION').sum())}, "
          f"TEST {int((bel.split=='TEST').sum())}")
    for c in CLASSES:
        v = int((bel[bel.split == "VALIDATION"].pseudo_dominant == c).sum())
        t = int((bel[bel.split == "TEST"].pseudo_dominant == c).sum())
        flag = "  <-- RARE, expect wide intervals" if min(v, t) < 10 else ""
        print(f"    {c:24s} VALIDATION {v:4d}   TEST {t:4d}{flag}")

    out = DATA / "split_assignment.csv"
    sf[["kit_id", "lake", "chip_id", "token_id", "date", "block", "split",
        "stratum", "double_label", "inclusion_weight"]].to_csv(out, index=False)

    man = {
        "version": "1.0.0",
        "frozen_utc": pd.Timestamp.utcnow().isoformat(),
        "status": "FROZEN BEFORE ANY HUMAN LABEL EXISTS",
        "rule": {
            "unit": "kit_id = one (token, date) observation",
            "primary_block": "date block: season-year (Oct-Feb) or calendar month",
            "assignment": "blocks ordered chronologically, alternate "
                          "VALIDATION, TEST, VALIDATION, ...",
            "forced_test": "any block touching 2024-10-01..2026-11-30 goes to TEST",
            "varthur": "separate TRANSFER split, never mixed with Bellandur",
            "chip_blocking": "NOT possible: the whole water core is in "
                             "BEL_001_001, so a chip split would put the water "
                             "core on one side only",
        },
        "blocks_forced_to_test": forced,
        "block_to_split": assign,
        "split_sizes": sf.split.value_counts().to_dict(),
        "class_counts_by_split": ct.to_dict(),
        "warnings": [],
        "sha256": {},
    }
    man["sha256"]["split_assignment.csv"] = hashlib.sha256(out.read_bytes()).hexdigest()
    for rel in ("sample_frame.parquet", "pseudolabels_all.parquet"):
        man["sha256"][rel] = hashlib.sha256((DATA / rel).read_bytes()).hexdigest()
    mp = DATA / "split_manifest.json"
    # a manifest cannot contain its own hash; hash the payload without that field
    body = json.dumps(man, indent=1, default=str)
    mp.write_text(body)
    print(f"\nwrote {out.name} and {mp.name}")
    print(f"  manifest sha256 {hashlib.sha256(body.encode()).hexdigest()[:16]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
