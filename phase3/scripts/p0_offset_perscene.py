"""Per-scene offset determination (Phase 3 Task 0c, final form).

Chip-level min-DN is not a clean discriminator: some chips are genuinely
bright (Varthur over turbid water) and reach red_min ~895 with no dark
pixels, while true offset chips start at ~905.  A 10 DN gap is not a rule.

A real BOA offset is a *scene-level* property: it shifts every pixel of the
scene by +1000.  So we pool ALL chips of a scene (~300 000 pixels covering
urban + lake + margins) and take the low percentile of B04:

    clean scene   -> pooled p1(B04) is tens to a few hundred DN
    offset scene  -> pooled p1(B04) ~ 1000+, because nothing is dark

Pooling kills the single-bright-chip false positives, and the physics is
unambiguous: over 300 000 px of mixed land cover there are always shadows
and water, so p1 cannot legitimately exceed several hundred DN.

Writes phase3/data/offset_perscene.json and prints the decision table.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parent.parent.parent
P3 = ROOT / "phase3"
CHIPS = P3 / "chips"
DATA = P3 / "data"

# Decision threshold on pooled p1(B04).
#
# Physical argument: an un-removed BOA offset shifts EVERY pixel by +1000, so
# an affected scene has essentially nothing below ~1000 DN and p1 ~ 1000+.
# A clean scene, however bright, still contains shadow and water, so its pooled
# p1 over ~300 000 px stays well under 1000.  Observed separation with this
# threshold: clean max 902 DN (2021-04-08), offset min 1199 DN (2022-02-27),
# i.e. a ~300 DN margin.  A lower threshold (650) picks up merely-bright
# scenes, all of which are pre-2022 and therefore cannot carry the offset.
THRESHOLD = 1000.0

# Confirmatory statistic: share of pooled pixels with B04 < 500 DN.
# Clean mixed land cover always has some; an offset scene has ~0.
DARK_DN = 500.0
DARK_FRAC_MAX = 0.001


def pooled_p1(scene_date: str) -> dict:
    vals = []
    files = sorted(CHIPS.rglob(f"*_{scene_date}.tif"))
    n_bad = 0
    for f in files:
        try:
            with rasterio.open(f) as src:
                a = src.read(4).astype("float64")
        except Exception:                       # noqa: BLE001
            n_bad += 1
            continue
        a = a[np.isfinite(a)]
        if a.size:
            vals.append(a)
    if not vals:
        return {"scene_date": scene_date, "n_chips": 0, "n_corrupt": n_bad,
                "p1": np.nan, "p5": np.nan, "median": np.nan, "verdict": "NO_DATA"}
    v = np.concatenate(vals)
    p1 = float(np.percentile(v, 1))
    dark = float((v < DARK_DN).mean())
    # Two independent signals must agree before we call an offset present.
    present = (p1 >= THRESHOLD) and (dark <= DARK_FRAC_MAX)
    return {
        "scene_date": scene_date,
        "n_chips": len(vals),
        "n_corrupt": n_bad,
        "n_px": int(v.size),
        "p1": p1,
        "p5": float(np.percentile(v, 5)),
        "median": float(np.median(v)),
        "dark_frac_lt500": dark,
        "verdict": "OFFSET_PRESENT" if present else "OFFSET_ABSENT",
    }


def main() -> int:
    obs = pd.read_csv(DATA / "observation_table.csv")
    inv = pd.read_csv(DATA / "scene_inventory.csv")
    inv["scene_date"] = inv["date"].astype(str).str.replace("-", "", regex=False)

    dates = sorted(inv["scene_date"].astype(str).unique())
    print(f"# per-scene pooled p1(B04) over all chips | threshold p1 >= {THRESHOLD:.0f} DN")
    print(f"# scenes in inventory: {len(dates)}\n")

    rows = []
    for i, d in enumerate(dates, 1):
        r = pooled_p1(d)
        rows.append(r)
        if i % 50 == 0:
            print(f"  ... {i}/{len(dates)}", flush=True)

    df = pd.DataFrame(rows).merge(
        inv[["scene_date", "scene_id", "date", "processing_baseline",
             "boa_offset_applied", "raster_offset", "tile_cloud_pct"]],
        on="scene_date", how="left")
    df.to_csv(DATA / "offset_perscene.csv", index=False)

    ok = df[df.verdict.isin(["OFFSET_PRESENT", "OFFSET_ABSENT"])].copy()
    ok["p1"] = ok["p1"].astype(float)

    # ---- combine empirical verdict with the two metadata signals ----
    # Definitional guard: the BOA_ADD_OFFSET did not exist before PB 04.00
    # (introduced 2022-01-25), so any pre-04.00 scene is offset-free by
    # construction; a contradiction there is a heuristic false positive.
    def classify(r):
        pb4 = float(r.processing_baseline) >= 4.0
        if not pb4:
            return "PRE_0400_NO_OFFSET"
        emp = r.verdict == "OFFSET_PRESENT"
        meta = (r.boa_offset_applied is False) or (r.boa_offset_applied == False)
        if emp and meta:
            return "AGREE_OFFSET_PRESENT"
        if (not emp) and (not meta):
            return "AGREE_OFFSET_ABSENT"
        return "DISAGREE_UNKNOWN"

    ok["offset_status"] = ok.apply(classify, axis=1)
    print("\n=== offset_status (PB>=04.00 scenes only are decidable) ===")
    print(ok["offset_status"].value_counts().to_string())
    print(f"\n=== verdict counts (scenes) ===")
    print(ok["verdict"].value_counts().to_string())

    print(f"\n=== p1 separation ===")
    for v in ("OFFSET_ABSENT", "OFFSET_PRESENT"):
        s = ok[ok.verdict == v]["p1"]
        if len(s):
            print(f"  {v:16} n={len(s):4} min={s.min():7.0f} p50={s.median():7.0f} "
                  f"p99={np.percentile(s,99):7.0f} max={s.max():7.0f}")

    print("\n=== OFFSET_PRESENT scenes (these must be corrected by -1000) ===")
    pres = ok[ok.verdict == "OFFSET_PRESENT"].sort_values("date")
    print(pres[["date", "scene_id", "processing_baseline",
                "boa_offset_applied", "raster_offset", "p1", "median"]].to_string(index=False))

    print("\n=== metadata vs empirical cross-tab (scenes) ===")
    print(pd.crosstab([ok.processing_baseline, ok.boa_offset_applied], ok.verdict).to_string())

    dis = ok[((ok.boa_offset_applied == False) & (ok.processing_baseline.astype(str) >= "4") &
              (ok.verdict == "OFFSET_ABSENT")) |
             ((ok.boa_offset_applied == True) & (ok.verdict == "OFFSET_PRESENT"))]
    print(f"\n=== scenes where the earthsearch flag would have misled us: {len(dis)} ===")
    print(dis[["date", "processing_baseline", "boa_offset_applied", "verdict", "p1"]]
          .head(40).to_string(index=False))

    # safety margin
    ab = ok[ok.verdict == "OFFSET_ABSENT"]["p1"].max()
    pr = ok[ok.verdict == "OFFSET_PRESENT"]["p1"].min()
    print(f"\n# decision margin: highest clean p1 = {ab:.0f} DN, "
          f"lowest offset p1 = {pr:.0f} DN, gap = {pr-ab:.0f} DN, "
          f"threshold {THRESHOLD:.0f} sits {THRESHOLD-ab:.0f} DN above the clean max")

    (DATA / "offset_perscene_summary.json").write_text(json.dumps({
        "threshold_p1_DN": THRESHOLD,
        "n_scenes": int(len(ok)),
        "offset_present_scenes": pres["date"].tolist(),
        "clean_max_p1": float(ab), "offset_min_p1": float(pr),
        "margin_DN": float(pr - ab),
    }, indent=1))
    print(f"\nsaved -> {DATA/'offset_perscene.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
