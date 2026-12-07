"""Phase 3 Task 0c/0d (strengthened): multi-scene empirical offset test.

The original Task 0 run compared ONE pre-04.00 and ONE post-04.00 scene.
Job A of the role brief forbids guessing, and a single pair is thin evidence
for a 2017-2026 baseline.  This script repeats the test across MANY scenes
that straddle the processing-baseline 04.00 boundary (2022-01-25) so that a
-1000 DN step, if present, cannot hide inside season-to-season variation.

Method
------
* Primary source: Earth Search STAC v1, collection `sentinel-2-l2a` (legacy).
* Fixed windows in native UTM 43N (EPSG:32643) -- the tile CRS of 43PGQ:
    - W_URBAN : 240x240 px (2.4 km) over built-up ground, same coords every date
    - W_LAKE  : 60x60 px inside the Bellandur permanent-water core
* For every scene we record, as the brief requires, THREE independent things:
    1. earthsearch:boa_offset_applied      (the flag)
    2. raster:bands scale/offset           (declared encoding, per band)
    3. empirical band median               (this script)
  Disagreement between (1)/(2) and (3) is reported, never smoothed over.
* SCL is read for the same windows so contaminated pixels can be excluded
  explicitly rather than silently.

Outputs: phase3/logs/p0_offset_multiscene.log (stdout)
         phase3/data/offset_multiscene.json
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window
import pystac_client

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "phase3" / "data"
DATA.mkdir(parents=True, exist_ok=True)

ES = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"
TILE = "43PGQ"

# Fixed, season-matched windows in EPSG:32643 (verified against registry).
W_URBAN_C = (787500.0, 1433500.0)   # north of lake, built-up
W_URBAN_N = 240
W_LAKE_C = (789700.0, 1431500.0)    # inside Bellandur permanent-water core
W_LAKE_N = 60

BANDS = ("blue", "green", "red", "nir")

# SCL classes to treat as usable for a stable-surface statistic
SCL_CLEAR = {4, 5, 6, 7, 11}          # veg, bare, water, unclassified, snow
SCL_OBSCURED = {0, 1, 3, 8, 9, 10}    # nodata, sat, shadow, cloud med/high, cirrus
SCL_WATER = 6


def window_median(item, key, cx, cy, n):
    """Median DN of band `key` over an n x n window centred on (cx, cy)."""
    with rasterio.open(item.assets[key].href) as src:
        r, c = src.index(cx, cy)
        win = Window(c - n // 2, r - n // 2, n, n)
        arr = src.read(1, window=win).astype("float64")
    return arr


def scl_fractions(item, cx, cy, n):
    with rasterio.open(item.assets["scl"].href) as src:
        r, c = src.index(cx, cy)
        win = Window(c - n // 2, r - n // 2, n, n)
        scl = src.read(1, window=win)
    tot = scl.size
    frac = {int(k): float((scl == k).sum()) / tot for k in np.unique(scl)}
    return frac


def main() -> int:
    cat = pystac_client.Client.open(ES)
    search = cat.search(
        collections=[COLLECTION],
        bbox=[77.60, 12.90, 77.80, 13.00],
        datetime="2021-09-01T00:00:00Z/2022-05-31T23:59:59Z",
        query={"eo:cloud_cover": {"lt": 25}},
        max_items=400,
    )
    items = [i for i in search.items() if i.properties.get("grid:code") == f"MGRS-{TILE}"]
    items.sort(key=lambda i: i.datetime)
    print(f"# Earth Search {COLLECTION} | tile {TILE} | 2021-09-01..2022-05-31 | cloud<25%")
    print(f"# candidate scenes after tile filter: {len(items)}")
    print(f"# offset boundary (PB 04.00) = 2022-01-25\n")

    hdr = (f"{'date':11} {'pb':6} {'boa':5} {'decl_off':9} "
           f"{'urban_red':9} {'urban_nir':9} {'urb_scl_clear%':14} "
           f"{'lake_red':9} {'lake_nir':9} {'lake_water%':10}")
    print(hdr)
    print("-" * len(hdr))

    rows = []
    for it in items:
        p = it.properties
        pb = p.get("s2:processing_baseline", "?")
        boa = p.get("earthsearch:boa_offset_applied")
        decl = it.assets["red"].extra_fields.get("raster:bands", [{}])[0]
        decl_off = decl.get("offset", "?")
        decl_scale = decl.get("scale", "?")

        u_red = window_median(it, "red", *W_URBAN_C, W_URBAN_N)
        u_nir = window_median(it, "nir", *W_URBAN_C, W_URBAN_N)
        u_scl = scl_fractions(it, *W_URBAN_C, W_URBAN_N)
        l_red = window_median(it, "red", *W_LAKE_C, W_LAKE_N)
        l_nir = window_median(it, "nir", *W_LAKE_C, W_LAKE_N)
        l_scl = scl_fractions(it, *W_LAKE_C, W_LAKE_N)

        clear_frac = sum(v for k, v in u_scl.items() if k in SCL_CLEAR)
        water_frac = l_scl.get(SCL_WATER, 0.0)

        row = {
            "scene_id": it.id,
            "date": it.datetime.strftime("%Y-%m-%d"),
            "pb": pb,
            "boa_offset_applied": boa,
            "declared_offset": decl_off,
            "declared_scale": decl_scale,
            "urban_red_med": float(np.median(u_red)),
            "urban_nir_med": float(np.median(u_nir)),
            "urban_clear_frac": round(clear_frac, 3),
            "lake_red_med": float(np.median(l_red)),
            "lake_nir_med": float(np.median(l_nir)),
            "lake_water_frac": round(water_frac, 3),
        }
        rows.append(row)
        print(f"{row['date']:11} {pb:6} {str(boa):5} {str(decl_off):9} "
              f"{row['urban_red_med']:9.0f} {row['urban_nir_med']:9.0f} {clear_frac*100:13.1f}% "
              f"{row['lake_red_med']:9.0f} {row['lake_nir_med']:9.0f} {water_frac*100:9.1f}%")

    # ---- summary: median of medians either side of the boundary ----
    pre = [r for r in rows if r["date"] < "2022-01-25"]
    post = [r for r in rows if r["date"] >= "2022-01-25"]
    print(f"\n# scenes pre-boundary: {len(pre)}   post-boundary: {len(post)}")

    def stat(side, key):
        v = [r[key] for r in side if r["urban_clear_frac"] > 0.9 and r["lake_water_frac"] > 0.5]
        return (float(np.median(v)), len(v)) if v else (float("nan"), 0)

    print(f"\n{'statistic':16} {'pre_med(N)':16} {'post_med(N)':16} {'delta':8}")
    for key in ("urban_red_med", "urban_nir_med", "lake_red_med", "lake_nir_med"):
        a, na = stat(pre, key)
        b, nb = stat(post, key)
        print(f"{key:16} {a:8.0f} (n={na:<3}) {b:8.0f} (n={nb:<3}) {b-a:+8.0f}")

    print("\n# INTERPRETATION")
    print("#   a -1000 DN step at the boundary => the stored COGs carry the")
    print("#   post-04.00 BOA offset and MUST be harmonised (add 1000 to post).")
    print("#   a delta within +-200 DN    => both sides already share one")
    print("#   convention and no offset correction is needed.")

    (DATA / "offset_multiscene.json").write_text(json.dumps(
        {"collection": COLLECTION, "tile": TILE, "boundary": "2022-01-25",
         "windows": {"urban": {"centre": W_URBAN_C, "size": W_URBAN_N},
                     "lake": {"centre": W_LAKE_C, "size": W_LAKE_N}},
         "rows": rows}, indent=1))
    print(f"\nsaved -> {DATA / 'offset_multiscene.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
