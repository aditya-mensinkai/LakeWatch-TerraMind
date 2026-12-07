import requests
import numpy as np
import rasterio

PC = "https://planetarycomputer.microsoft.com/api/stac/v1"
item = requests.get(f"{PC}/collections/jrc-gsw/items/70E_20Nv1_3_2020", timeout=60).json()
sas = requests.get("https://planetarycomputer.microsoft.com/api/sas/v1/token/jrc-gsw",
                   timeout=60).json()["token"]

for layer in ("occurrence", "extent"):
    url = f"{item['assets'][layer]['href']}?{sas}"
    with rasterio.open(url) as src:
        # Bellandur center 77.667E, 12.935N -> pixel
        for lon, lat, name in [(77.667, 12.935, "Bellandur"),
                               (77.748, 12.947, "Varthur"),
                               (76.04, 15.34, "Tungabhadra reservoir"),
                               (80.2, 13.5, "outside-tile-lon")]:
            if not (70 <= lon < 80 and 10 <= lat < 20):
                continue
            row = int((20 - lat) / 0.00025)
            col = int((lon - 70) / 0.00025)
            v = src.read(1, window=rasterio.windows.Window(col - 2, row - 2, 5, 5))
            print(layer, name, "px(row,col)", (row, col), "values:\n", v)
