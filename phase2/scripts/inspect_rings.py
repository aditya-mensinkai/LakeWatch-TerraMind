import json
from pathlib import Path

import geopandas as gpd
from shapely.geometry import shape

OUT = Path(__file__).resolve().parent.parent / "data" / "osm"

# Rebuild from saved relation data? We saved only outer[0]. Re-fetch and dump all rings.
import requests, time

UA = {"User-Agent": "LakeWatch-registry/0.1"}

def overpass(q):
    for attempt in range(6):
        r = requests.post("https://overpass-api.de/api/interpreter",
                          data={"data": q}, headers=UA, timeout=180)
        if r.status_code == 200:
            return r.json()
        time.sleep(15)
    r.raise_for_status()

rels = overpass("[out:json][timeout:120];(rel(19751547); rel(19306126););out;")
ways = overpass("[out:json][timeout:120];(rel(19751547); rel(19306126););way(r);out geom;")
way_geo = {w["id"]: [[p["lon"], p["lat"]] for p in w["geometry"]] for w in ways["elements"]}

dump = {}
for rel in rels["elements"]:
    rid = rel["id"]
    dump[rid] = {"name": rel["tags"].get("name"), "members": []}
    for m in rel["members"]:
        if m["type"] == "way" and m["ref"] in way_geo:
            dump[rid]["members"].append(
                {"way": m["ref"], "role": m.get("role"),
                 "ring": way_geo[m["ref"]]})

(OUT / "relation_dump.json").write_text(json.dumps(dump))
for rid, d in dump.items():
    print(d["name"], rid)
    for m in d["members"]:
        ring = m["ring"]
        poly = shape({"type": "Polygon", "coordinates": [ring + [ring[0]] if ring[0] != ring[-1] else ring]})
        print(f"  way {m['way']} role={m['role']!r} pts={len(ring)} area_deg2={poly.area:.7f} "
              f"centroid=({poly.centroid.x:.4f},{poly.centroid.y:.4f})")
