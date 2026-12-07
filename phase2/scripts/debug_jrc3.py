import requests
import numpy as np
import rasterio

PC = "https://planetarycomputer.microsoft.com/api/stac/v1"
item = requests.get(f"{PC}/collections/jrc-gsw/items/70E_20Nv1_3_2020", timeout=60).json()
sas = requests.get("https://planetarycomputer.microsoft.com/api/sas/v1/token/jrc-gsw",
                   timeout=60).json()["token"]

url = f"{item['assets']['occurrence']['href']}?{sas}"
with rasterio.open(url) as src:
    print("blocksize:", src.block_shapes)
    for size, off in [(5, (28259, 30668)), (32, (28259, 30668)),
                      (256, (28259, 30668)), (400, (28000, 30480)),
                      (1000, (27800, 30000))]:
        r0, c0 = off
        win = rasterio.windows.Window(c0 - size // 2, r0 - size // 2, size, size)
        v = src.read(1, window=win)
        print(f"size {size} off {off}: nonzero={int((v>0).sum())}/{v.size}, max={v.max()}")
