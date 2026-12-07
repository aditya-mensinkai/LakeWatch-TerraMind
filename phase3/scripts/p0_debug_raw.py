"""Debug: read raw uint16 values directly from both scenes to understand the offset."""
import sys
from pathlib import Path
import numpy as np
import rasterio
import requests

ROOT = Path(__file__).resolve().parent.parent.parent
ES = "https://earth-search.aws.element84.com/v1"

# fetch the two items
pre_id  = "S2B_43PGQ_20220103_0_L2A"
post_id = "S2B_43PGQ_20230128_0_L2A"

for item_id in (pre_id, post_id):
    r = requests.get(f"{ES}/collections/sentinel-2-l2a/items/{item_id}", timeout=30)
    it = r.json()
    p = it["properties"]
    boa_flag = p.get("earthsearch:boa_offset_applied")
    pb = p["s2:processing_baseline"]
    print(f"\n{'='*60}")
    print(f"{item_id}  pb={pb}  boa_flag={boa_flag}")

    # read green band at two locations
    href = it["assets"]["green"]["href"]
    rb   = it["assets"]["green"]["raster:bands"][0]
    print(f"  raster:bands: scale={rb.get('scale')}  offset={rb.get('offset')}  dtype={rb.get('data_type')}")

    with rasterio.open(href) as src:
        cx, cy = 788500, 1431200   # near Bellandur central basin UTM 43N
        row, col = src.index(cx, cy)
        # 20×20 patch
        win = rasterio.windows.Window(col - 10, row - 10, 20, 20)
        patch = src.read(1, window=win)
        print(f"  green raw uint16 patch stats: min={patch[patch>0].min():.0f}  "
              f"median={np.median(patch[patch>0]):.0f}  max={patch.max():.0f}")

        # reflectance = raw * scale + offset
        refl = patch * rb["scale"] + rb.get("offset", 0)
        print(f"  green reflectance (raw*scale+offset): min={refl[patch>0].min():.4f}  "
              f"median={np.median(refl[patch>0]):.4f}  max={refl.max():.4f}")

        # what does harmonised DN look like?
        # target = reflectance * 10000 (no-offset convention)
        harm_dn = refl * 10000
        print(f"  harmonised DN (refl*10000): min={harm_dn[patch>0].min():.0f}  "
              f"median={np.median(harm_dn[patch>0]):.0f}  max={harm_dn.max():.0f}")
