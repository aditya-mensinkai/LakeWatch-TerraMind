"""Task 1c: build reference / permanent-core / envelope geometries per lake.

Rules (stated, reproducible):
  reference_boundary = OSM multipolygon (relation 19751547 / 19306126),
      best-judgement lake-body outline. PROVISIONAL.
  permanent_core     = JRC GSW v1.3 occurrence >= OCC_THRESHOLD (default 80),
      polygonized, kept if it intersects the envelope; intersected with the
      envelope to drop stray water elsewhere.
  envelope           = OSM union JRC extent==1 polygons whose centroid lies
      within 300 m of the OSM polygon (drops unrelated rice paddies / tanks
      elsewhere in the window), plus a 50 m buffer merge.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize, shapes
from shapely.geometry import shape, box, MultiPolygon
from shapely.ops import unary_union
from pyproj import Transformer

PH2 = Path(__file__).resolve().parent.parent
DATA = PH2 / "data"
OUT = DATA / "geometries"
OUT.mkdir(parents=True, exist_ok=True)

OCC_THRESHOLD = 80
ENVELOPE_DIST_M = 300.0

t = Transformer.from_crs(4326, 32643, always_xy=True)

lakes = gpd.read_file(DATA / "osm" / "lakes_osm.geojson").to_crs(32643)
print(lakes[["name"]])

# --- JRC window read helper (integer windows; boundless reads are broken
# for this COG, they silently return the fill value) ---

def jrc_url(layer):
    item = requests.get(
        "https://planetarycomputer.microsoft.com/api/stac/v1/collections/jrc-gsw/items/70E_20Nv1_3_2020",
        timeout=60,
    ).json()
    sas = requests.get(
        "https://planetarycomputer.microsoft.com/api/sas/v1/token/jrc-gsw",
        timeout=60,
    ).json()["token"]
    return f"{item['assets'][layer]['href']}?{sas}"

import requests
_url_cache = {}
def jrc_read(layer, minx, miny, maxx, maxy):
    if layer not in _url_cache:
        _url_cache[layer] = jrc_url(layer)
    url = _url_cache[layer]
    with rasterio.open(url) as src:
        # geographic bounds -> integer pixel windows on the 0.00025 grid
        c0 = int((minx - 70.0) / 0.00025)
        c1 = int(np.ceil((maxx - 70.0) / 0.00025))
        r0 = int((20.0 - maxy) / 0.00025)
        r1 = int(np.ceil((20.0 - miny) / 0.00025))
        win = rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)
        arr = src.read(1, window=win)
        # transform of window
        tr = src.window_transform(win)
        return arr, tr

def polys_from_mask(arr, tr, predicate):
    mask = predicate(arr).astype(np.uint8)
    geoms = [shape(g) for g, v in shapes(mask, mask=mask, transform=tr) if v == 1]
    return [g for g in geoms if g.area > 0]

results = {}
for row in lakes.itertuples():
    name = row.name.split()[0].lower()  # 'bellandur' / 'varthur'
    osm_geom = row.geometry  # 32643
    b = osm_geom.bounds  # minx miny maxx maxy in metres

    # geographic bbox + margin
    inv = Transformer.from_crs(32643, 4326, always_xy=True)
    margin = 600.0
    w, s = inv.transform(b[0] - margin, b[1] - margin)
    e, n = inv.transform(b[2] + margin, b[3] + margin)

    occ, tr_occ = jrc_read("occurrence", w, s, e, n)
    ext, tr_ext = jrc_read("extent", w, s, e, n)
    print(f"\n{name}: occurrence window {occ.shape}, "
          f"px>=80: {(occ >= 80).sum()}, px>=50: {(occ >= 50).sum()}, "
          f"extent==1: {(ext == 1).sum()}")

    occ_polys = polys_from_mask(occ, tr_occ, lambda a: a >= OCC_THRESHOLD)
    ext_polys = polys_from_mask(ext, tr_ext, lambda a: a == 1)
    # to UTM
    to_utm = Transformer.from_crs(4326, 32643, always_xy=True)

    def reproj(geoms):
        import shapely.ops as ops
        from shapely.geometry import mapping
        g = gpd.GeoSeries([gpd.GeoSeries([g]).to_crs  if False else g for g in geoms], crs=4326)
        return list(g.to_crs(32643))

    occ_u = list(gpd.GeoSeries(occ_polys, crs=4326).to_crs(32643))
    ext_u = list(gpd.GeoSeries(ext_polys, crs=4326).to_crs(32643))

    # --- comparison numbers (Task 1b) ---
    osm_area = osm_geom.area / 1e6
    ext_near = [g for g in ext_u
                if g.centroid.distance(osm_geom) <= ENVELOPE_DIST_M]
    ext_union = unary_union(ext_near) if ext_near else None
    if ext_union is not None and ext_union.area > 0:
        inter = osm_geom.intersection(ext_union).area
        union = osm_geom.union(ext_union).area
        iou = inter / union
        ext_area_km2 = ext_union.area / 1e6
    else:
        iou, ext_area_km2 = float("nan"), 0.0
    print(f"  OSM area {osm_area:.3f} km2 | JRC-extent(near) {ext_area_km2:.3f} km2 "
          f"| IoU {iou:.3f}" if ext_union is not None else
          f"  OSM area {osm_area:.3f} km2 | no JRC extent nearby")

    # --- envelope ---
    parts = [osm_geom]
    for g in ext_near:
        if g.distance(osm_geom) > 0:  # not fully inside
            parts.append(g)
    envelope = unary_union(parts)
    if envelope.geom_type != "Polygon":
        envelope = MultiPolygon(
            [p for p in envelope.geoms]) if hasattr(envelope, "geoms") else envelope
    # smooth 50 m
    from shapely.geometry import MultiPolygon as MP
    env_buf = envelope.buffer(50.0).buffer(-50.0)

    # --- permanent core ---
    core_parts = [g for g in occ_u if g.intersects(env_buf)]
    if core_parts:
        core = unary_union(core_parts).intersection(env_buf)
    else:
        core = None
    print(f"  envelope {env_buf.area/1e6:.3f} km2 | core "
          f"{(core.area/1e6 if core else 0):.3f} km2 "
          f"({len(core_parts)} occurrence patches near)")

    results[name] = {
        "reference": osm_geom, "core": core, "envelope": env_buf,
        "osm_area_km2": osm_area, "ext_near_area_km2": ext_area_km2,
        "iou_osm_extent": iou,
        "n_occ_patches": len(core_parts), "n_ext_patches": len(ext_near),
    }

# save
def to_fc(geoms, props):
    feats = []
    for (nm, kind), g in geoms.items():
        feats.append({"type": "Feature",
                      "geometry": g.__geo_interface__,
                      "properties": {"lake": nm, "kind": kind,
                                      "area_km2": g.area / 1e6, **props}})
    return {"type": "FeatureCollection", "features": feats}

meta = {
    "built_utc": datetime.now(timezone.utc).isoformat(),
    "crs": "EPSG:32643",
    "rules": {
        "reference": "OSM multipolygon relation (best-judgement outline), PROVISIONAL",
        "core": f"JRC GSW v1.3 occurrence >= {OCC_THRESHOLD} polygonized, intersected with envelope",
        "envelope": "OSM union JRC extent==1 patches with centroid within "
                    f"{ENVELOPE_DIST_M} m of OSM, 50 m close-buffer smoothing",
    },
    "sources": {
        "osm": "ODbL 1.0, (c) OpenStreetMap contributors; relations 19751547/19306126",
        "jrc": "JRC Global Surface Water v1.3 via MS Planetary Computer (jrc-gsw, tile 70E_20Nv1_3_2020)",
    },
}
geoms = {}
for nm, r in results.items():
    for kind in ("reference", "core", "envelope"):
        g = r[kind]
        if g is None or g.is_empty:
            print(f"WARNING: {nm}.{kind} is empty")
            continue
        geoms[(nm, kind)] = g
fc = to_fc(geoms, {})
fc["metadata"] = meta
(OUT / "lake_geometries.geojson").write_text(json.dumps(fc, indent=1))
print("\nsaved", OUT / "lake_geometries.geojson")

# comparison numbers dump
summary = {nm: {k: v for k, v in r.items() if not hasattr(v, "geom_type")}
           for nm, r in results.items()}
(DATA / "boundary_comparison.json").write_text(json.dumps(summary, indent=1))
print("saved boundary_comparison.json")
