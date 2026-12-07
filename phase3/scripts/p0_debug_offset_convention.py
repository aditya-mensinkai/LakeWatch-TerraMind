"""Determine what convention the COG actually stores.

ESA specification for PB >= 04.00:
  stored_DN = reflectance * 10000 + 1000
  → reflectance = (stored_DN - 1000) * 0.0001  [i.e. raw*0.0001 - 0.1]

If Earth Search has ALREADY subtracted the 1000 before writing the COG
(i.e., the COG stores reflectance*10000 with no offset), then:
  reflectance = stored_DN * 0.0001
  and the raster:bands metadata is WRONG / misleading.

We test this by checking:
  1. Dark water: should have reflectance ~0.03–0.07 for bands 3–4 at Bellandur.
  2. Bright surface: should have reflectance ~0.15–0.4 for NIR at a rooftop.
  3. Snow/cloud: should have reflectance ~0.8+ in visible.
"""
import numpy as np
import rasterio
import requests

ES = "https://earth-search.aws.element84.com/v1"

for item_id, label, expected_convention in [
    ("S2B_43PGQ_20220103_0_L2A", "PRE  pb03.01 boa=F", "raw*0.0001"),
    ("S2B_43PGQ_20230128_0_L2A", "POST pb05.09 boa=T", "raw*0.0001-0.1 OR raw*0.0001?"),
]:
    r = requests.get(f"{ES}/collections/sentinel-2-l2a/items/{item_id}", timeout=30)
    it = r.json()
    print(f"\n{'='*70}")
    print(f"{label}  {item_id}")
    for band_key, surface_name, cx, cy, exp_refl_lo, exp_refl_hi in [
        ("green", "dark_water",   789000, 1432500, 0.02, 0.08),
        ("nir",   "dark_water",   789000, 1432500, 0.03, 0.12),
        ("green", "bright_road",  787400, 1430200, 0.08, 0.20),
        ("nir",   "bright_road",  787400, 1430200, 0.15, 0.50),
        ("swir16","bright_road",  787400, 1430200, 0.10, 0.45),
    ]:
        href = it["assets"][band_key]["href"]
        rb   = it["assets"][band_key]["raster:bands"][0]
        with rasterio.open(href) as src:
            row, col = src.index(cx, cy)
            win = rasterio.windows.Window(col-15, row-15, 30, 30)
            patch = src.read(1, window=win).astype(np.float64)
        valid = patch[patch > 0]
        raw_med = np.median(valid)
        refl_meta = raw_med * rb["scale"] + rb.get("offset", 0)   # using metadata formula
        refl_raw  = raw_med * 0.0001                               # ignoring offset
        # which is physically plausible?
        ok_meta = exp_refl_lo <= refl_meta <= exp_refl_hi
        ok_raw  = exp_refl_lo <= refl_raw  <= exp_refl_hi
        print(f"  {band_key:7s} {surface_name:15s}: raw_DN={raw_med:6.0f}  "
              f"refl_meta={refl_meta:+.4f} ({'ok' if ok_meta else 'WRONG'})  "
              f"refl_raw={refl_raw:.4f} ({'ok' if ok_raw else 'wrong'})  "
              f"expected [{exp_refl_lo},{exp_refl_hi}]")
