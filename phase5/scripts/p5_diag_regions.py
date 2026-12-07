"""Where do the lake tokens actually sit, and what is under them?

p5_diag_tokens.py coloured INTERIOR tokens with `is_owned` ignored, so its
per-panel counts disagree with the statistics.  This script makes the token
geography explicit before any baseline decision is written down:

  * token counts per (chip, class, is_owned)
  * how many tokens fall inside the JRC permanent-water core
  * water-like share of INTERIOR tokens, split owned / all, and core / non-core

The question it answers: if drift scoring uses INTERIOR tokens, is it mostly
scoring open water, or mostly scoring the vegetated flat inside the reference
polygon?
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
import p5lib as P                                          # noqa: E402

CHIPS = ["BEL_000_000", "BEL_001_000", "BEL_001_001"]


def token_centres(chip_id):
    """(196,2) UTM centres + (196,) tok_index for one chip, from the registry."""
    t = gpd.read_file(str(P.REGISTRY), layer="tokens")
    t = t[t.chip_id == chip_id]
    return t


def main() -> int:
    t = gpd.read_file(str(P.REGISTRY), layer="tokens")
    t = t[t.lake == P.LAKE].copy()
    t["tok_index"] = t.tok_row.astype(int) * P.SIDES + t.tok_col.astype(int)

    core = t.geometry.iloc[0]  # placeholder, replaced below
    geo = gpd.read_file(str(P.REGISTRY), layer="geometries")
    core = geo[(geo.lake == P.LAKE) & (geo.kind == "core")].geometry.iloc[0]
    ref = geo[(geo.lake == P.LAKE) & (geo.kind == "reference")].geometry.iloc[0]
    print(f"reference area {ref.area/1e6:.3f} km2   JRC core area {core.area/1e6:.3f} km2")

    t["in_core"] = gpd.GeoSeries(t.geometry, crs=t.crs).centroid.within(core)

    print("\ntoken counts by chip / class / ownership:")
    g = t.groupby(["chip_id", "class", "is_owned"]).size().rename("n")
    print(g.to_string())

    print("\nINTERIOR tokens inside the JRC core, by chip:")
    ii = t[t["class"] == "INTERIOR"]
    print(ii.groupby(["chip_id", "is_owned"])["in_core"].agg(["sum", "count"]).to_string())

    # ---- water-like share, restricted in three ways ----
    rows = P.load_rows()
    cand_all = P.baseline_candidates(rows)
    pairs = cand_all.drop_duplicates(["scene_id", "date"])[["scene_id", "date"]]

    defs = {
        "owned_interior": ii[ii.is_owned],
        "owned_core": ii[ii.is_owned & ii.in_core],
    }
    out = {}
    for name, sel in defs.items():
        shares = []
        for _, r in pairs.iterrows():
            tot = wat = 0
            for cid, grp in sel.groupby("chip_id"):
                p = P.chip_path(cid, r["date"])
                if not p.exists():
                    continue
                with rasterio.open(p) as src:
                    dn = src.read()
                d = P.indices_from_chip(dn)
                ix = grp.tok_index.to_numpy()
                tot += len(ix)
                wat += int(((d["mndwi"][ix] > 0) & (d["ndvi"][ix] < 0.2)).sum())
            if tot:
                shares.append(wat / tot)
        a = np.array(shares)
        out[name] = {
            "n_scenes": int(len(a)), "median": float(np.median(a)),
            "p10": float(np.percentile(a, 10)), "p90": float(np.percentile(a, 90)),
            "max": float(a.max()), "scenes_gt_50pct": int((a > 0.5).sum()),
            "n_tokens_total": int(len(sel)),
        }
        print(f"\nwater-like share, {name}:")
        print(f"  tokens={len(sel)}  scenes={len(a)}  median={np.median(a):.3f} "
              f"p10={np.percentile(a,10):.3f} p90={np.percentile(a,90):.3f} "
              f"max={a.max():.3f}  scenes>50%={int((a>0.5).sum())}")

    (P.DATA / "diag_token_regions.json").write_text(json.dumps(out, indent=1))
    print(f"\nsaved -> {P.DATA/'diag_token_regions.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
