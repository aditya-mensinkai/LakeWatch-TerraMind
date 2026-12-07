"""Broader Overpass query: any named feature matching Bellandur/Varthur lake."""
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

OUT = Path(__file__).resolve().parent.parent / "data" / "osm"
OUT.mkdir(parents=True, exist_ok=True)

QUERY = """
[out:json][timeout:180];
(
  nwr["name"~"Bellandur",i]["name"~"[Ll]ake|Kere|lake",i](12.85,77.55,13.10,77.90);
  nwr["name"~"Varthur",i]["name"~"[Ll]ake|Kere|lake",i](12.85,77.55,13.10,77.90);
  nwr["water"~"lake|reservoir"](12.90,77.60,13.02,77.82);
);
out geom tags bb;
"""

r = requests.post(
    "https://overpass-api.de/api/interpreter",
    data={"data": QUERY},
    headers={"User-Agent": "LakeWatch-registry/0.1"},
    timeout=240,
)
r.raise_for_status()
osm = r.json()
els = osm.get("elements", [])
print("elements:", len(els))
for el in els[:40]:
    tags = el.get("tags", {})
    name = tags.get("name", "")
    size = ""
    if "geometry" in el:
        size = f"geom {len(el['geometry'])} pts"
    elif "members" in el:
        size = f"members {len(el['members'])}"
    print(el["type"], el["id"], repr(name), size, tags.get("natural"), tags.get("water"), tags.get("landuse"))
