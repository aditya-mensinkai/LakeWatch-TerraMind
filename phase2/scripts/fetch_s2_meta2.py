import json
from datetime import datetime, timezone
from pathlib import Path

import requests

DATA = Path(__file__).resolve().parent.parent / "data" / "s2"
DATA.mkdir(parents=True, exist_ok=True)
URL = "https://earth-search.aws.element84.com/v1/search"

body = {
    "collections": ["sentinel-2-l2a"],
    "bbox": [77.60, 12.90, 77.80, 13.00],
    "datetime": "2025-12-01T00:00:00Z/2026-01-31T23:59:59Z",
    "query": {"eo:cloud_cover": {"lt": 2}},
    "limit": 10,
}
items = requests.post(URL, json=body, timeout=60).json()["features"]
it = items[0]
p = it["properties"]
print("item:", it["id"])
print("property keys:", sorted(p.keys()))
green = it["assets"]["green"]
print("green asset keys:", sorted(green.keys()))
print("green proj:transform:", green.get("proj:transform"))
print("green proj:shape:", green.get("proj:shape"))
print("green href sample:", green["href"][:80])

tile = it["id"].split("_")[1]
print("tile from id:", tile)
print("geometry bbox:", it["bbox"])

th = it["assets"].get("thumbnail")
print("thumbnail:", th["href"][:90])
img = requests.get(th["href"], timeout=120)
out = DATA / f"preview_{tile}.jpg"
out.write_bytes(img.content)
print("saved", out, len(img.content))

meta = {
    "stac_api": URL, "item_id": it["id"], "datetime": p["datetime"],
    "mgrs_tiles_present": sorted({x["id"].split("_")[1] for x in items}),
    "proj_epsg": green.get("proj:epsg") or green.get("proj:code"),
    "green_proj_transform": green.get("proj:transform"),
    "green_proj_shape": green.get("proj:shape"),
    "item_bbox": it["bbox"],
    "cloud_cover": p.get("eo:cloud_cover"),
    "retrieved_utc": datetime.now(timezone.utc).isoformat(),
    "preview_file": out.name,
}
(DATA / "scene_meta.json").write_text(json.dumps(meta, indent=1))
print("saved scene_meta.json")
