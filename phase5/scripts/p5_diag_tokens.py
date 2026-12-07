"""Diagnostic: are the INTERIOR tokens actually open water?

Task 1c's index statistics say 76/76 baseline scenes have >50 % of INTERIOR
tokens looking vegetation-like (NDVI > 0.3 or FAI > 0).  That is either a real
property of Bellandur or a property of the reference polygon, and the
difference matters for everything downstream.  This renders, for one clear
scene, the chip with:
  * the OSM reference boundary and the JRC permanent-water core overlaid
  * every INTERIOR token coloured by its own index class
so the answer is visual rather than asserted.
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
import p5lib as P                                          # noqa: E402

DATE = "2020-01-14"
CHIP = "BEL_001_001"
CHIPS_ALL = ["BEL_001_000", "BEL_001_001"]


def main() -> int:
    import geopandas as gpd
    tm = P.token_map()
    geo = gpd.read_file(str(P.REGISTRY), layer="geometries")
    ref = geo[(geo.lake == P.LAKE) & (geo.kind == "reference")].geometry.iloc[0]
    core = geo[(geo.lake == P.LAKE) & (geo.kind == "core")].geometry.iloc[0]

    fig, axes = plt.subplots(1, 2, figsize=(18, 7))
    for ax, cid in zip(axes, CHIPS_ALL):
        p = P.chip_path(cid, DATE)
        with rasterio.open(p) as src:
            dn = src.read()
            tr = src.transform
            bounds = src.bounds
        img = dn[[P.IDX["red"], P.IDX["green"], P.IDX["blue"]]].astype(np.float32)
        lo, hi = np.percentile(img, 2), np.percentile(img, 98)
        ax.imshow(np.clip((img - lo) / (hi - lo + 1e-9), 0, 1).transpose(1, 2, 0))

        idx = P.indices_from_chip(dn)
        sub = tm[tm.chip_id == cid]
        n_water = n_veg = 0
        for _, t in sub.iterrows():
            k = int(t.tok_index)
            if t["class"] != "INTERIOR":
                ax.add_patch(plt.Rectangle((t.tok_col*16, t.tok_row*16), 16, 16,
                                           fill=False, edgecolor="grey", lw=0.3, alpha=0.6))
                continue
            is_water = (idx["mndwi"][k] > 0) and (idx["ndvi"][k] < 0.2)
            col = "deepskyblue" if is_water else "red"
            n_water += is_water
            n_veg += (not is_water)
            ax.add_patch(plt.Rectangle((t.tok_col*16, t.tok_row*16), 16, 16,
                                       fill=False, edgecolor=col, lw=1.4))

        # reference boundary + JRC core in UTM -> pixel coords
        for geom, colour, label in ((ref, "yellow", "reference (OSM)"),
                                    (core, "lime", "JRC core")):
            gs = [geom] if geom.geom_type == "Polygon" else list(geom.geoms)
            for g in gs:
                xs, ys = g.exterior.xy
                cols = [~tr * (x, y) for x, y in zip(xs, ys)]
                ax.plot([c for c, _ in cols], [r for _, r in cols],
                        color=colour, lw=1.4, label=label)
        ax.set_title(f"{cid} {DATE}  |  INTERIOR tokens: "
                     f"{n_water} water-like (blue), {n_veg} veg-like (red)", fontsize=9)
        ax.set_xlim(0, 224); ax.set_ylim(224, 0)
        ax.set_xticks([]); ax.set_yticks([])
        # keep the legend readable
        if cid == CHIPS_ALL[0]:
            ax.legend(loc="lower right", fontsize=7)
    fig.suptitle("Are INTERIOR tokens open water?  blue = MNDWI>0 & NDVI<0.2, "
                 "red = vegetation-like", fontsize=11)
    fig.tight_layout()
    out = P.FIGS / "diag_interior_tokens.png"
    fig.savefig(out, dpi=110)
    plt.close(fig)
    print(f"saved -> {out}")

    # numeric summary over the whole baseline
    rows = P.load_rows()
    cand_all = P.baseline_candidates(rows)
    interior = tm[(tm["class"] == "INTERIOR") & tm.is_owned]
    fr_water = []
    for (sid, date), grp in cand_all.groupby(["scene_id", "date"]):
        tot = wat = 0
        for cid in grp.chip_id.unique():
            p = P.chip_path(cid, date)
            if not p.exists():
                continue
            with rasterio.open(p) as src:
                dn = src.read()
            d = P.indices_from_chip(dn)
            ii = interior[interior.chip_id == cid]["tok_index"].to_numpy()
            if not len(ii):
                continue
            tot += len(ii)
            wat += int(((d["mndwi"][ii] > 0) & (d["ndvi"][ii] < 0.2)).sum())
        if tot:
            fr_water.append(wat / tot)
    fw = np.array(fr_water)
    print(f"\nwater-like share of INTERIOR tokens across {len(fw)} baseline scenes:")
    print(f"  median {np.median(fw):.3f}   p10 {np.percentile(fw,10):.3f}   "
          f"p90 {np.percentile(fw,90):.3f}   max {fw.max():.3f}")
    print(f"  scenes with >50% water-like INTERIOR tokens: {int((fw>0.5).sum())}/{len(fw)}")
    import json
    (P.DATA / "diag_interior_water_share.json").write_text(json.dumps({
        "definition": "water-like = MNDWI>0 AND NDVI<0.2",
        "n_scenes": int(len(fw)), "median": float(np.median(fw)),
        "p10": float(np.percentile(fw, 10)), "p90": float(np.percentile(fw, 90)),
        "max": float(fw.max()),
        "scenes_gt_50pct": int((fw > 0.5).sum()),
    }, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())