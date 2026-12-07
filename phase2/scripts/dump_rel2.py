import requests, json

Q = """[out:json][timeout:120];
(rel(19751547); rel(19306126););
way(r); out geom;"""
r = requests.post("https://overpass-api.de/api/interpreter", data={"data": Q},
                  headers={"User-Agent": "LakeWatch-registry/0.1"}, timeout=180)
r.raise_for_status()
osm = r.json()
for el in osm["elements"]:
    if el["type"] == "way":
        g = el.get("geometry", [])
        print("way", el["id"], "pts:", len(g), "first:", g[0] if g else None, "last:", g[-1] if g else None)
    else:
        print(el["type"], el["id"], el.get("tags", {}).get("name"))
print("total", len(osm["elements"]))
