import requests
import numpy as np
import rasterio

PC = "https://planetarycomputer.microsoft.com/api/stac/v1"
item = requests.get(f"{PC}/collections/jrc-gsw/items/70E_20Nv1_3_2020", timeout=60).json()
sas = requests.get("https://planetarycomputer.microsoft.com/api/sas/v1/token/jrc-gsw",
                   timeout=60).json()["token"]

url = f"{item['assets']['occurrence']['href']}?{sas}"
with rasterio.open(url) as src:
    print("transform:", src.transform)
    print("bounds:", src.bounds)
    for lon, lat, name in [(77.667, 12.935, "Bellandur"),
                           (77.748, 12.947, "Varthur"),
                           (76.04, 15.34, "Tungabhadra"),
                           (78.0, 17.0, "Nagarjuna Sagar-ish")]:
        r, c = src.index(lon, lat)
        v = src.read(1, window=rasterio.windows.Window(c - 2, r - 2, 5, 5))
        print(name, (r, c), v)
