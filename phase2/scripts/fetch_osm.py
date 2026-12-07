"""Phase 2 Task 1a: fetch OSM water-body polygons for Bellandur & Varthur.

Overpass query for named lakes in the Bengaluru area; geometries saved as
GeoJSON in phase2/data/osm/ with full provenance recorded.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

OUT = Path(__file__).resolve().parent.parent / "data" / "osm"
OUT.mkdir(parents=True, exist_ok=True)

QUERY = """
[out:json][timeout:120];
(
  way["natural"="water"]["name"~"Bellandur",i](12.85,77.55,13.05,77.85);
  relation["natural"="water"]["name"~"Bellandur",i](12.85,77.55,13.05,77.85);
  way["landuse"="reservoir"]["name"~"Bellandur",i](12.85,77.55,13.05,77.85);
  way["natural"="water"]["name"~"Varthur",i](12.85,77.55,13.10,77.90);
  relation["natural"="water"]["name"~"Varthur",i](12.85,77.55,13.10,77.90);
  way["landuse"="reservoir"]["name"~"Varthur",i](12.85,77.55,13.10,77.90);
);
out geom tags;
"""

r = requests.post(
    "https://overpass-api.de/api/interpreter",
    data={"data": QUERY},
    headers={"User-Agent": "LakeWatch-registry/0.1 (sent by requests; contact via repo)"},
    timeout=180,
)
r.raise_for_status()
osm = r.json()

print("elements:", len(osm.get("elements", [])))
features = []
for el in osm["elements"]:
    if el["type"] == "way" and "geometry" in el:
        coords = [[p["lon"], p["lat"]] for p in el["geometry"]]
        if len(coords) > 2:
            # close ring if needed
            if coords[0] != coords[-1]:
                coords.append(coords[0])
            features.append({
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [coords]},
                "properties": {
                    "osm_type": "way", "osm_id": el["id"],
                    "name": el.get("tags", {}).get("name"),
                    "tags": el.get("tags", {}),
                },
            })
    elif el["type"] == "relation" and "members" in el:
        # assemble outer members
        outer = [m["geometry"] for m in el["members"]
                 if m.get("role") == "outer" and "geometry" in m]
        if not outer:
            continue
        coords = []
        for m in outer:
            part = [[p["lon"], p["lat"]] for p in m]
            if not coords:
                coords = part
            elif coords[-1] == part[0]:
                coords += part[1:]
            else:
                print("  (gap in outer ring, keeping first ring only)")
        if len(coords) > 2:
            if coords[0] != coords[-1]:
                coords.append(coords[0])
            features.append({
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [coords]},
                "properties": {
                    "osm_type": "relation", "osm_id": el["id"],
                    "name": el.get("tags", {}).get("name"),
                    "tags": el.get("tags", {}),
                },
            })

meta = {
    "source": "OpenStreetMap via Overpass API (https://overpass-api.de/api/interpreter)",
    "retrieved_utc": datetime.now(timezone.utc).isoformat(),
    "licence": "ODbL 1.0 (Open Database License), (c) OpenStreetMap contributors",
    "query": QUERY.strip(),
}
fc = {"type": "FeatureCollection", "features": features, "metadata": meta}
(OUT / "bellandur_varthur_osm.geojson").write_text(json.dumps(fc, indent=1))
for f in features:
    print(f["properties"]["osm_type"], f["properties"]["osm_id"],
          f["properties"]["name"], "pts:", len(f["geometry"]["coordinates"][0]))
print("saved to", OUT / "bellandur_varthur_osm.geojson")
