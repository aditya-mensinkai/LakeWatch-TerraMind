import requests

q = """[out:json][timeout:120];
(nwr["name"~"Bellandur|Varthur",i](12.85,77.55,13.10,77.90););
out ids tags;"""

r = requests.post(
    "https://overpass-api.de/api/interpreter",
    data={"data": q},
    headers={"User-Agent": "LakeWatch-registry/0.1"},
    timeout=180,
)
print("status:", r.status_code, "len:", len(r.text))
print(r.text[:300])
els = r.json().get("elements", [])
print("total", len(els))
for el in els:
    t = el.get("tags", {})
    n = t.get("name", "")
    kinds = (t.get("natural", "") + " " + t.get("water", "") + " "
             + t.get("landuse", "") + " " + t.get("type", "")).lower()
    if "lake" in kinds or "kere" in n.lower() or "lake" in n.lower() or n.lower().strip() in ("bellandur", "varthur"):
        print(el["type"], el["id"], repr(n), {k: t[k] for k in ("natural", "water", "landuse", "type", "wikidata") if k in t})
