"""Fetch JRC Global Surface Water v1.3 (occurrence + extent) windows around
Bellandur & Varthur from the Planetary Computer COG, without downloading the
full 10x10 degree tile."""
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import requests
import rasterio
from rasterio.windows import from_bounds
from pyproj import Transformer

DATA = Path(__file__).resolve().parent.parent / "data" / "jrc"
DATA.mkdir(parents=True, exist_ok=True)

PC = "https://planetarycomputer.microsoft.com/api/stac/v1"

item = requests.get(f"{PC}/collections/jrc-gsw/items/70E_20Nv1_3_2020", timeout=60).json()
assets = item["assets"]
print("assets:", list(assets))

sas = requests.get(
    "https://planetarycomputer.microsoft.com/api/sas/v1/token/jrc-gsw", timeout=60
).json()["token"]

LAKES = {
    "bellandur": (12.90, 77.62, 13.00, 77.72),  # generous bbox (lon_min, lat_min, lon_max, lat_max)
    "varthur": (12.92, 77.70, 13.01, 77.79),
}

for layer in ("occurrence", "extent"):
    href = assets[layer]["href"]
    url = f"{href}?{sas}"
    with rasterio.open(url) as src:
        print(layer, "shape:", src.shape, "crs:", src.crs, "res:", src.res,
              "nodata:", src.nodata, "dtype:", src.dtypes[0])
        for name, (lon0, lat0, lon1, lat1) in LAKES.items():
            win = from_bounds(lon0, lat0, lon1, lat1, src.transform)
            arr = src.read(1, window=win, boundless=True, fill_value=0)
            profile = {
                "driver": "GTiff", "height": arr.shape[0], "width": arr.shape[1],
                "count": 1, "dtype": "uint8",
                "crs": src.crs, "transform": src.window_transform(win),
                "nodata": 255,
            }
            out = DATA / f"{name}_{layer}.tif"
            with rasterio.open(out, "w", **profile) as dst:
                dst.write(arr.astype("uint8"), 1)
            vals, counts = np.unique(arr, return_counts=True)
            print(f"  {name} {layer}: {arr.shape}, values {dict(zip(vals.tolist(), counts.tolist()))}")
            # geotiff tags for provenance
            with rasterio.open(out, "a") as dst:
                dst.update_tags(
                    source="JRC GSW v1.3 via Microsoft Planetary Computer STAC (jrc-gsw)",
                    retrieved_utc=datetime.now(timezone.utc).isoformat(),
                    licence="CC BY 4.0 (JRC Global Surface Water); PC collection marked 'proprietary' - see PHASE2_REPORT",
                    item="70E_20Nv1_3_2020", layer=layer,
                )
print("done")
