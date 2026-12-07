"""Task 1c v2: reference / core / envelope from FULL OSM multipolygons
(all 5 outer rings per relation) + JRC occurrence/extent.

Rules (stated, reproducible):
  reference_boundary = union of all 5 OSM outer rings per relation.
  permanent_core     = JRC GSW v1.3 occurrence >= 50 (water present >= ~half
      of valid observations 1984-2020), polygonized, intersected with the
      envelope, patches < 20 px (30 m) dropped.
  envelope           = reference union JRC extent==1 patches with centroid
      within 300 m of the reference, 50 m open-close smoothing.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
import requests
from rasterio.features import shapes
from shapely.geometry import shape, MultiPolygon
from shapely.ops import unary_union

PH2 = Path(__file__).resolve().parent.parent
DATA = PH2 / "data"
OUT = DATA / "geometries"
OUT.mkdir(parents=True, exist_ok=True)

OCC_THRESHOLD = 50
ENVELOPE_DIST_M = 300.0

dump = json.loads((DATA / "osm" / "relation_dump.json").read_text())
rels = {}
for rid, d in dump.items():
    rings = []
    for m in d["members"]:
        if m["role"] != "outer":
            continue
        ring = m["ring"]
        if ring[0] != ring[-1]:
            ring = ring + [ring[0]]
        if len(ring) > 3:
            rings.append({"type": "Polygon", "coordinates": [ring]})
    name = "bellandur" if "Bellandur" in d["name"] else "varthur"
    polys = gpd.GeoSeries([shape(r) for r in rings], crs=4326)
    rels[name] = dict(geom=polys.to_crs(32643).union_all(),
                      name=d["name"], rid=rid, n_rings=len(rings))
    print(name, rid, "rings:", len(rings),
          "total area km2:", round(rels[name]["geom"].area / 1e6, 3))

_item = requests.get(
    "https://planetarycomputer.microsoft.com/api/stac/v1/collections/jrc-gsw/items/70E_20Nv1_3_2020",
    timeout=60).json()
_sas = requests.get(
    "https://planetarycomputer.microsoft.com/api/sas/v1/token/jrc-gsw",
    timeout=60).json()["token"]
URLS = {layer: f"{_item['assets'][layer]['href']}?{_sas}"
        for layer in ("occurrence", "extent")}

def jrc_read(layer, minx, miny, maxx, maxy):
    with rasterio.open(URLS[layer]) as src:
        c0 = int((minx - 70.0) / 0.00025)
        c1 = int(np.ceil((maxx - 70.0) / 0.00025))
        r0 = int((20.0 - maxy) / 0.00025)
        r1 = int(np.ceil((20.0 - miny) / 0.00025))
        win = rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)
        return src.read(1, window=win), src.window_transform(win)

def polys_from(arr, tr, pred, min_px=20):
    mask = pred(arr).astype(np.uint8)
    out = [shape(g) for g, v in shapes(mask, mask=mask, transform=tr) if v == 1]
    # 20 px minimum at 0.00025 deg ~= 27.5 m
    return [g for g in out if g.area >= 20 * (0.00025 ** 2)]

results = {}
for name, info in rels.items():
    ref = info["geom"]  # 32643
    b = ref.bounds
    margin = 800.0
    w, s = Transformer_utm_to_geo = None, None
    from pyproj import Transformer
    inv = Transformer.from_crs(32643, 4326, always_xy=True)
    w, s = inv.transform(b[0] - margin, b[1] - margin)
    e, n = inv.transform(b[2] + margin, b[3] + margin)

    occ, tr_occ = jrc_read("occurrence", w, s, e, n)
    ext, tr_ext = jrc_read("extent", w, s, e, n)
    print(f"\n{name}: occ window {occ.shape} px>=50: {(occ>=50).sum()}, "
          f"px>=80: {(occ>=80).sum()}, extent==1: {(ext==1).sum()}")

    occ_polys = gpd.GeoSeries(polys_from(occ, tr_occ, lambda a: a >= OCC_THRESHOLD),
                               crs=4326).to_crs(32643)
    ext_polys = gpd.GeoSeries(polys_from(ext, tr_ext, lambda a: a == 1),
                              crs=4326).to_crs(32643)
    occ_u = list(occ_polys) if len(occ_polys) else []
    ext_u = list(ext_polys) if len(ext_polys) else []

    # --- envelope: reference + near extent patches ---
    near = [g for g in ext_u if g.centroid.distance(ref) <= ENVELOPE_DIST_M]
    envelope = unary_union([ref] + near) if near else ref
    envelope = envelope.buffer(50.0).buffer(-50.0)
    if envelope.geom_type == "MultiPolygon":
        envelope = MultiPolygon([p for p in envelope.geoms if p.area > 1000])

    # --- comparison ---
    ext_union = unary_union(near) if near else None
    if ext_union is not None and ext_union.area > 0:
        iou = ref.intersection(ext_union).area / ref.union(ext_union).area
        ext_km2 = ext_union.area / 1e6
    else:
        iou, ext_km2 = float("nan"), 0.0
    ref_km2 = ref.area / 1e6

    # --- core ---
    core_parts = [g for g in occ_u if g.intersects(envelope) and g.area > 5000]
    if core_parts:
        core = unary_union(core_parts).intersection(envelope)
    else:
        core = None
    core_km2 = core.area / 1e6 if core is not None else 0.0
    print(f"  reference {ref_km2:.3f} km2 | JRC-extent near {ext_km2:.3f} km2 | IoU {iou:.3f}")
    print(f"  envelope {envelope.area/1e6:.3f} km2 | core {core_km2:.3f} km2 "
          f"({len(core_parts)} patches) | extent patches near: {len(near)}/{len(ext_u)}")

    results[name] = dict(reference=ref, core=core, envelope=envelope,
                         ref_km2=ref_km2, ext_km2=ext_km2, iou=iou,
                         core_km2=core_km2, osm_rel=info["rid"],
                         n_rings=info["n_rings"])

feats = []
for name, r in results.items():
    for kind in ("reference", "core", "envelope"):
        g = r[kind]
        if g is None or g.is_empty:
            print(f"WARNING empty: {name}.{kind}")
            continue
        feats.append({"type": "Feature", "geometry": g.__geo_interface__,
                      "properties": {"lake": name, "kind": kind,
                                      "area_km2": g.area / 1e6}})
meta = {
    "built_utc": datetime.now(timezone.utc).isoformat(),
    "crs": "EPSG:32643",
    "rules": {
        "reference": "union of all outer rings of OSM relation (multipolygon)",
        "core": f"JRC GSW v1.3 occurrence >= {OCC_THRESHOLD} polygonized, "
                "patches >= 5000 m2, intersected with envelope",
        "envelope": "reference union JRC extent==1 patches (centroid within "
                    f"{ENVELOPE_DIST_M} m of reference), 50 m open-close",
    },
    "sources": {
        "osm": "ODbL 1.0, (c) OpenStreetMap contributors",
        "jrc": "JRC GSW v1.3 via MS Planetary Computer (CC BY 4.0 per JRC; PC lists 'proprietary')",
    },
}
fc = {"type": "FeatureCollection", "features": feats, "metadata": meta}
(OUT / "lake_geometries.geojson").write_text(json.dumps(fc, indent=1))
summary = {nm: {k: v for k, v in r.items() if isinstance(v, (int, float, str))}
           for nm, r in results.items()}
(DATA / "boundary_comparison.json").write_text(json.dumps(summary, indent=1))
print("\nsaved geometries + comparison")
