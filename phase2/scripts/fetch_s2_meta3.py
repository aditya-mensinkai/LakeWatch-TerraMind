import json
import requests
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "s2"

URL = "https://earth-search.aws.element84.com/v1/search"
body = {
    "collections": ["sentinel-2-l2a"],
    "bbox": [77.60, 12.90, 77.80, 13.00],
    "datetime": "2026-01-01T00:00:00Z/2026-01-31T23:59:59Z",
    "limit": 20,
}
items = requests.post(URL, json=body, timeout=60).json()["features"]
per_tile = {}
for it in items:
    tile = it["id"].split("_")[1]
    if tile not in per_tile:
        per_tile[tile] = it

for tile, it in sorted(per_tile.items()):
    p = it["properties"]
    g = it["assets"]["green"]
    print(tile, it["id"], "epsg", p["proj:epsg"], "boa_offset_applied:",
          p.get("earthsearch:boa_offset_applied"),
          "processing_baseline:", p.get("s2:processing_baseline"))
    print("  proj:transform:", g["proj:transform"], "shape:", g["proj:shape"])
    print("  item bbox:", it["bbox"])
    print("  grid:code:", p.get("grid:code"))

# do the lakes straddle? check coverage of lake bbox by each tile's own geometry
lake_bboxes = {
    "bellandur": (77.62, 12.90, 77.72, 13.00),
    "varthur": (77.70, 12.92, 77.79, 13.01),
}
for name, lb in lake_bboxes.items():
    print(f"\n{name} bbox {lb}:")
    for tile, it in sorted(per_tile.items()):
        geom = it["geometry"]  # shapely-free check: use point-in-polygon on bbox corners
        import shapely.geometry as sg
        tile_poly = sg.shape(geom)
        lb_poly = sg.box(*lb)
        inter = tile_poly.intersection(lb_poly).area
        print(f"  {tile}: intersects {inter/lb_poly.area:.3f} of lake bbox")
