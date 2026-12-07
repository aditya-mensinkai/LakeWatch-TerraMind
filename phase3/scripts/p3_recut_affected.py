"""Targeted re-cut of the chips damaged by the v2.1.0 offset rule.

Scope is deliberately narrow — only the chips the Task 0 audit proved wrong:

  A. 24 chips from the 4 Feb-2022 scenes whose stored DN still carry the
     un-removed +1000 BOA offset (recipe v2.2.0 §3.1).  Re-cut with -1000.
  B. 2 chips that GDAL cannot read back (2025-04-12, ZIPDecode error).
     Re-cut and verified.

Everything else on disk is left untouched.  Each scene's offset verdict is
recomputed from scratch by `cut_scene` (two-pass, pooled over the scene's
chips) — nothing is inherited from the earlier, wrong assumption.

Run:  python phase3/scripts/p3_recut_affected.py [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
PH3 = ROOT / "phase3"
sys.path.insert(0, str(PH3))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

from scene_pipeline import (          # noqa: E402
    CHIPS, DATA, MGRS_TILE, cut_scene, verify_chip_readback, RECIPE_VERSION,
)

# A. scenes carrying the un-removed offset (from offset_perscene.csv)
OFFSET_DATES = ["2022-02-02", "2022-02-12", "2022-02-17", "2022-02-27"]
# B. corrupt chips: (chip_id, date)
CORRUPT = [("BEL_000_000", "2025-04-12"), ("BEL_001_000", "2025-04-12")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would be re-cut, download nothing")
    args = ap.parse_args()

    inv = pd.read_csv(DATA / "scene_inventory_qc.csv")
    chips_gdf = gpd.read_file(str(ROOT / "phase2" / "registry" / "lakewatch.gpkg"),
                              layer="chips")
    cache = {it["id"]: it for it in json.loads(
        (DATA / "inventory_raw.json").read_text())}

    # ---- enumerate the exact files in scope ----
    targets = []
    for d in OFFSET_DATES:
        rows = inv[inv["date"] == d]
        if rows.empty:
            print(f"!! no inventory row for {d}")
            continue
        scene = rows.iloc[0]
        for _, chip in chips_gdf.iterrows():
            p = CHIPS / chip["lake"] / chip["chip_id"] / \
                f"{chip['chip_id']}_{d.replace('-', '')}.tif"
            targets.append((scene, chip, p, "offset_present"))
    for cid, d in CORRUPT:
        rows = inv[inv["date"] == d]
        if rows.empty:
            print(f"!! no inventory row for {d}")
            continue
        scene = rows.iloc[0]
        chip = chips_gdf[chips_gdf["chip_id"] == cid].iloc[0]
        p = CHIPS / chip["lake"] / cid / f"{cid}_{d.replace('-', '')}.tif"
        targets.append((scene, chip, p, "corrupt"))

    print(f"chips in scope: {len(targets)}")
    print("\n--- READ-BACK STATUS BEFORE ---")
    for _, chip, p, why in targets:
        if not p.exists():
            print(f"  {p.name:34} MISSING ({why})")
            continue
        ok, detail = verify_chip_readback(p)
        print(f"  {p.name:34} readable={ok}  {'' if ok else detail}  ({why})")

    if args.dry_run:
        print("\n--dry-run: nothing written.")
        return 0

    # ---- re-cut, one scene at a time, with a fresh offset verdict ----
    results = []
    for sid in sorted({s["scene_id"] for s, _, _, _ in targets}):
        scene = inv[inv["scene_id"] == sid].iloc[0]
        item = cache.get(sid)
        if item is None:
            print(f"!! {sid} not in STAC cache — cannot re-cut")
            continue
        only = [c for s, c, _, _ in targets if s["scene_id"] == sid]
        sub = chips_gdf[chips_gdf["chip_id"].isin([c["chip_id"] for c in only])]
        print(f"\n=== re-cutting {sid} ({len(sub)} chips) ===")
        rows = cut_scene(item, scene, sub, force=True)
        for r in rows:
            m = r["row"]
            v = r["offset_verdict"]
            print(f"  {r['chip_id']:12} {m['status']:16} offset={m['offset_applied']:+5d} "
                  f"coverage={m['coverage']:.3f} verified={m['verified']} "
                  f"p1={v.get('p1_red')} status={v.get('offset_status')}")
            results.append({
                "chip_id": r["chip_id"], "lake_id": r["lake_id"],
                "scene_id": r["scene_id"], "date": scene["date"],
                "chip_status": m["status"], "offset_applied": m["offset_applied"],
                "coverage": m["coverage"], "verified": m["verified"],
                "checksum": r["checksum"],
                "offset_status": v.get("offset_status"),
                "p1_red": v.get("p1_red"), "dark_frac": v.get("dark_frac"),
                "recipe_version": RECIPE_VERSION,
            })

    res = pd.DataFrame(results)
    res.to_csv(DATA / "recut_affected.csv", index=False)
    print(f"\n=== summary ===")
    print(res.groupby(["scene_id", "offset_applied", "chip_status"]).size().to_string())
    print(f"\nverified True: {int(res['verified'].sum())}/{len(res)}")
    print(f"saved -> {DATA/'recut_affected.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
