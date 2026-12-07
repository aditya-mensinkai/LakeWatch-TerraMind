"""Fetch Bellandur Lake (rel 19751547) and Varthur Lake (rel 19306126)
geometries from OSM via Overpass, assemble multipolygons (outer/inner)."""
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

OUT = Path(__file__).resolve().parent.parent / "data" / "osm"
OUT.mkdir(parents=True, exist_ok=True)

Q = """[out:json][timeout:120];
(rel(19751547); rel(19306126););
out geom tags;"""

r = requests.post(
    "https://overpass-api.de/api/interpreter",
    data={"data": Q},
    headers={"User-Agent": "LakeWatch-registry/0.1"},
    timeout=180,
)
r.raise_for_status()
osm = r.json()

def assemble_ring(parts):
    """Stitch a list of open polylines into one closed ring, or None."""
    segments = [ [[p["lon"], p["lat"]] for p in m["geometry"]] for m in parts ]
    remaining = list(segments)
    ring = remaining.pop(0)
    while remaining:
        progressed = False
        for i, seg in enumerate(remaining):
            if ring[-1] == seg[0]:
                ring = ring + seg[1:]; remaining.pop(i); progressed = True; break
            if ring[-1] == seg[-1]:
                ring = ring + seg[::-1][1:]; remaining.pop(i); progressed = True; break
            if ring[0] == seg[-1]:
                ring = seg[:-1] + ring; remaining.pop(i); progressed = True; break
            if ring[0] == seg[0]:
                ring = seg[::-1][:-1] + ring; remaining.pop(i); progressed = True; break
        if not progressed:
            return None  # cannot stitch
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    return ring if len(ring) > 3 else None

features = []
for el in osm["elements"]:
    if el["type"] != "relation":
        continue
    outers, inners = [], []
    for m in el.get("members", []):
        if m.get("type") != "way" or "geometry" not in m:
            continue
        if m.get("role") in ("", "outer"):
            outers.append(m)
        elif m.get("role") == "inner":
            inners.append(m)
    # group consecutive outer ways that share endpoints into rings
    outer_rings = []
    for m in outers:
        seg = [[p["lon"], p["lat"]] for p in m["geometry"]]
        placed = False
        for ring in outer_rings:
            if ring[-1] == seg[0]:
                ring.extend(seg[1:]); placed = True; break
            if ring[0] == seg[-1]:
                ring[:0] = seg[:-1]; placed = True; break
        if not placed:
            outer_rings.append(list(seg))
    # close rings
    for ring in outer_rings:
        if ring[0] != ring[-1]:
            ring.append(ring[0])
    inner_rings = []
    for m in inners:
        seg = [[p["lon"], p["lat"]] for p in m["geometry"]]
        if seg[0] != seg[-1]:
            seg.append(seg[0])
        inner_rings.append(seg)

    names = el.get("tags", {}).get("name")
    polygon = outer_rings[0] if outer_rings else None
    if not polygon:
        print("no outer ring for", el["id"]); continue
    coordinates = [polygon] + inner_rings
    features.append({
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": coordinates},
        "properties": {
            "osm_type": "relation", "osm_id": el["id"],
            "name": names,
            "wikidata": el.get("tags", {}).get("wikidata"),
            "n_outer": len(outer_rings), "n_inner": len(inner_rings),
            "outer_way_ids": [m["ref"] for m in outers],
            "inner_way_ids": [m["ref"] for m in inners],
        },
    })
    print(f"rel {el['id']} {names}: {len(outer_rings)} outer ring(s) "
          f"({len(outer_rings[0])} pts), {len(inner_rings)} inner")

meta = {
    "source": "OpenStreetMap via Overpass API (overpass-api.de/api/interpreter)",
    "retrieved_utc": datetime.now(timezone.utc).isoformat(),
    "licence": "ODbL 1.0, (c) OpenStreetMap contributors",
    "note": "relations 19751547 (Bellandur Lake), 19306126 (Varthur Lake), "
            "snapshot timestamp " + str(osm.get("osm3s", {}).get("timestamp_osm_base")),
}
fc = {"type": "FeatureCollection", "features": features, "metadata": meta}
(OUT / "lakes_osm.geojson").write_text(json.dumps(fc, indent=1))
print("saved", OUT / "lakes_osm.geojson")
