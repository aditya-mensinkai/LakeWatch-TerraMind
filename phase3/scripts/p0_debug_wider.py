"""Wider debug: sample the green band histograms to understand value range."""
import sys
from pathlib import Path
import numpy as np
import rasterio
import requests

ROOT = Path(__file__).resolve().parent.parent.parent
ES = "https://earth-search.aws.element84.com/v1"

for item_id, label in [("S2B_43PGQ_20220103_0_L2A", "PRE  pb03.01 boa=F"),
                        ("S2B_43PGQ_20230128_0_L2A", "POST pb05.09 boa=T")]:
    r = requests.get(f"{ES}/collections/sentinel-2-l2a/items/{item_id}", timeout=30)
    it = r.json()
    rb = it["assets"]["green"]["raster:bands"][0]
    href = it["assets"]["green"]["href"]
    with rasterio.open(href) as src:
        # read a larger 500×500 patch over Bellandur
        cx, cy = 788500, 1432000
        row, col = src.index(cx, cy)
        win = rasterio.windows.Window(col - 250, row - 250, 500, 500)
        patch = src.read(1, window=win).astype(np.float64)
        valid = patch[patch > 0]
    print(f"\n{label}  raster offset={rb.get('offset')}  scale={rb.get('scale')}")
    print(f"  raw uint16: p5={np.percentile(valid,5):.0f}  "
          f"p25={np.percentile(valid,25):.0f}  "
          f"median={np.median(valid):.0f}  "
          f"p75={np.percentile(valid,75):.0f}  "
          f"p95={np.percentile(valid,95):.0f}  "
          f"max={valid.max():.0f}")
    # apply scale + offset
    refl = valid * rb["scale"] + rb.get("offset", 0)
    print(f"  reflectance (scale+offset): p5={np.percentile(refl,5):.4f}  "
          f"median={np.median(refl):.4f}  p95={np.percentile(refl,95):.4f}")
    # count pixels at exactly 0 (nodata)
    print(f"  nodata (==0): {(patch==0).sum()} / {patch.size}")
    # count negative reflectance after formula
    print(f"  negative reflectance pixels: {(refl < 0).sum()}")
