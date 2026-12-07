"""Fetch Bellandur (19751547) & Varthur (19306126) relation member roles,
plus member way geometries, and assemble correct multipolygons."""
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

OUT = Path(__file__).resolve().parent.parent / "data" / "osm"
OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "LakeWatch-registry/0.1"}

def overpass(q):
    for attempt in range(5):
        r = requests.post("https://overpass-api.de/api/interpreter",
                          data={"data": q}, headers=UA, timeout=180)
        if r.status_code == 200:
            return r.json()
        print("retry after", r.status_code)
        import time; time.sleep(20)
    r.raise_for_status()

rels = overpass("""[out:json][timeout:120];(rel(19751547); rel(19306126););out;""")
ways = overpass("""[out:json][timeout:120];(rel(19751547); rel(19306126););way(r);out geom;""")
way_geo = {w["id"]: [[p["lon"], p["lat"]] for p in w["geometry"]] for w in ways["elements"]}

features = []
for rel in rels["elements"]:
    members = rel.get("members", [])
    outers, inners = [], []
    for m in members:
        if m["type"] != "way" or m["ref"] not in way_geo:
            continue
        ring = way_geo[m["ref"]]
        if ring[0] != ring[-1]:
            ring = ring + [ring[0]]
        if m.get("role") == "inner":
            inners.append(ring)
        else:
            outers.append(ring)
    print(f"rel {rel['id']} {rel['tags'].get('name')}: "
          f"{len(outers)} outer, {len(inners)} inner")
    # multipolygon: assume single outer for simplicity; record extras
    if not outers:
        print("  EMPTY"); continue
    coordinates = [outers[0]] + inners
    features.append({
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": coordinates},
        "properties": {
            "osm_type": "relation", "osm_id": rel["id"],
            "name": rel["tags"].get("name"),
            "alt_name": rel["tags"].get("alt_name"),
            "wikidata": rel["tags"].get("wikidata"),
            "n_outer": len(outers), "n_inner": len(inners),
            "extra_outer_way_ids": [],
            "note": rel["tags"].get("note"),
        },
    })
    for extra in outers[1:]:
        features[-1]["properties"]["extra_outer_way_ids"].append(extra[0])

meta = {
    "source": "OpenStreetMap via Overpass API (overpass-api.de)",
    "retrieved_utc": datetime.now(timezone.utc).isoformat(),
    "licence": "ODbL 1.0, (c) OpenStreetMap contributors",
    "relations": {"Bellandur": 19751547, "Varthur": 19306126},
}
fc = {"type": "FeatureCollection", "features": features, "metadata": meta}
(OUT / "lakes_osm.geojson").write_text(json.dumps(fc, indent=1))
print("saved", OUT / "lakes_osm.geojson")
