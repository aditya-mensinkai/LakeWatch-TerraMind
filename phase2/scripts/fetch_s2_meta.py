"""Earth Search STAC: find recent low-cloud S2 L2A scene(s) over the lakes,
download the small 'thumbnail' preview, record MGRS tile + proj:transform."""
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

DATA = Path(__file__).resolve().parent.parent / "data" / "s2"
DATA.mkdir(parents=True, exist_ok=True)

URL = "https://earth-search.aws.element84.com/v1/search"
bbox = [77.60, 12.90, 77.80, 13.00]  # covers both lakes
body = {
    "collections": ["sentinel-2-l2a"],
    "bbox": bbox,
    "datetime": "2025-10-01T00:00:00Z/2026-01-31T23:59:59Z",
    "query": {"eo:cloud_cover": {"lt": 15}},
    "limit": 20,
}
r = requests.post(URL, json=body, timeout=60)
r.raise_for_status()
items = r.json()["features"]
print("candidates:", len(items))
best = None
for it in items:
    p = it["properties"]
    print(it["id"], p.get("s2:mgrs_tile"), "cloud", p.get("eo:cloud_cover"),
          "date", p.get("datetime")[:10], "epsg", p.get("proj:epsg"))
    if best is None:
        best = it

p = best["properties"]
tile = p["s2:mgrs_tile"]
print("\nSELECTED:", best["id"])
print("MGRS tile:", tile)
print("proj:epsg:", p.get("proj:epsg"))
print("proj:transform:", p.get("proj:transform"))
print("proj:shape:", p.get("proj:shape"))

# thumbnail asset
th = best["assets"].get("thumbnail") or best["assets"].get("overview")
print("thumbnail href:", th["href"][:90], "...")
img = requests.get(th["href"], timeout=120)
out = DATA / f"preview_{tile}_{best['id'].split('_')[-1][:15]}.jpg"
out.write_bytes(img.content)
print("saved preview:", out, len(img.content), "bytes")

meta = {
    "stac_api": URL,
    "item_id": best["id"],
    "datetime": p["datetime"],
    "mgrs_tile": tile,
    "proj_epsg": p.get("proj:epsg"),
    "proj_transform": p.get("proj:transform"),
    "proj_shape": p.get("proj:shape"),
    "cloud_cover": p.get("eo:cloud_cover"),
    "retrieved_utc": datetime.now(timezone.utc).isoformat(),
    "preview_file": out.name,
}
(DATA / "scene_meta.json").write_text(json.dumps(meta, indent=1))
print("saved scene_meta.json")
