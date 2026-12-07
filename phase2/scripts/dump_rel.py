import requests, json

Q = """[out:json][timeout:120];(rel(19751547););out geom tags;"""
r = requests.post("https://overpass-api.de/api/interpreter", data={"data": Q},
                  headers={"User-Agent": "LakeWatch-registry/0.1"}, timeout=180)
r.raise_for_status()
el = r.json()["elements"][0]
print("relation", el["id"], el.get("tags"))
print("n members:", len(el.get("members", [])))
for m in el.get("members", [])[:12]:
    print(m.get("type"), m.get("ref"), m.get("role"), "geom pts:", len(m.get("geometry", [])))
