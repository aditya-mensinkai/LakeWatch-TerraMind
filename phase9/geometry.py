"""Phase 9 Task 2 — geometry outputs.

Produces, for one alert:
    flagged token footprints      GeoJSON EPSG:4326 and EPSG:32643
    dissolved polygon per area    one polygon per affected area
    inflow/outlet monitor polys   with clear-pixel coverage as a property

Validation is not optional: every polygon is checked for validity, plausible
area, containment in the lake envelope, and correct axis order (lon, lat for
4326 — the classic GeoJSON mistake is lat, lon).  A round-trip check maps ten
flagged tokens back to their registry chip/row/column.
"""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
from shapely.geometry import mapping
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent
REG = ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg"
UTM = "EPSG:32643"
WGS = "EPSG:4326"
LAKE = "bellandur"


def load_registry():
    t = gpd.read_file(REG, layer="tokens")
    t = t[t.lake == LAKE].copy()
    t["tok_index"] = t.tok_row.astype(int) * 14 + t.tok_col.astype(int)
    g = gpd.read_file(REG, layer="geometries")
    env = unary_union(g[(g.lake == LAKE) & (g.kind == "envelope")].geometry)
    return t, env


def lake_envelope():
    g = gpd.read_file(REG, layer="geometries")
    return unary_union(g[(g.lake == LAKE) & (g.kind == "envelope")].geometry)


def _feature(geom, props):
    return {"type": "Feature", "geometry": mapping(geom), "properties": props}


def build(flagged_tokens: list[str], zone_cover: dict | None = None) -> dict:
    """Return {'features_4326', 'features_utm', 'areas', 'validation'}."""
    t, env = load_registry()
    sel = t[t.token_id.isin(flagged_tokens)].copy()
    if not len(sel):
        raise ValueError("no flagged tokens found in the registry")

    # --- token footprints, both CRS -----------------------------------
    # keep the shapely objects alongside the GeoJSON features: validation must
    # run on geometry, not on the serialised dict (the first version called
    # .is_valid on a dict and failed every geometry stage)
    geoms_utm = [r.geometry for _, r in sel.iterrows()]
    geoms_wgs = [r.geometry for _, r in sel.to_crs(WGS).iterrows()]
    props = [{"token_id": r.token_id, "chip_id": r.chip_id,
              "tok_row": int(r.tok_row), "tok_col": int(r.tok_col),
              "class": r["class"], "water_class": r.water_class,
              "core_overlap": float(r.core_overlap)}
             for _, r in sel.iterrows()]
    props_wgs = [{"token_id": r.token_id, "chip_id": r.chip_id,
                  "tok_row": int(r.tok_row), "tok_col": int(r.tok_col)}
                 for _, r in sel.iterrows()]
    f4326 = [_feature(g, p) for g, p in zip(geoms_utm, props)]
    f_wgs = [_feature(g, p) for g, p in zip(geoms_wgs, props_wgs)]

    # --- dissolved polygon per affected area ---------------------------
    areas = {}
    for name, sub in (("lake", sel), ("main_basin",
                                      sel[sel.sub_zone == "MAIN_BASIN"])):
        if len(sub):
            areas[name] = unary_union(sub.geometry).buffer(0)
    zones = {}
    if zone_cover is None:
        zone_cover = {}
    for zname in ("NE_INFLOW", "S_OUTLET"):
        sub = t[t.sub_zone == zname]
        if len(sub):
            poly = unary_union(sub.geometry).buffer(0).intersection(env)
            zones[zname] = {"geometry": poly,
                            "n_clear_px": zone_cover.get(zname, {}).get("n_clear_px"),
                            "open_water_fraction":
                                zone_cover.get(zname, {}).get("open_water_fraction"),
                            "status": zone_cover.get(zname, {}).get("status",
                                                                    "PROVISIONAL_GEOMETRY")}

    # --- validation -----------------------------------------------------
    checks = []
    for name, poly in areas.items():
        checks.append((f"{name} polygon valid", bool(poly.is_valid)))
        a_km2 = poly.area / 1e6
        checks.append((f"{name} area plausible (0.001-10 km2)",
                       0.001 <= a_km2 <= 10.0))
        checks.append((f"{name} inside lake envelope",
                       bool(poly.within(env.buffer(50)))))
    checks.append(("all token footprints valid",
                   all(g.is_valid for g in geoms_utm)))
    checks.append(("4326 coordinates are lon,lat for Bengaluru",
                   all(77.0 < f["geometry"]["coordinates"][0][0][0] < 78.0
                       and 12.0 < f["geometry"]["coordinates"][0][0][1] < 13.5
                       for f in f_wgs)))
    checks.append(("UTM coordinates are metres in the 600k-800k easting band",
                   all(600_000 < f["geometry"]["coordinates"][0][0][0] < 800_000
                       for f in f4326)))

    return {
        "tokens_4326": {"type": "FeatureCollection", "crs": {
            "type": "name", "properties": {"name": WGS}}, "features": f_wgs},
        "tokens_utm": {"type": "FeatureCollection", "crs": {
            "type": "name", "properties": {"name": UTM}}, "features": f4326},
        "areas": {k: {"type": "Feature", "geometry": mapping(v),
                      "properties": {"area": k, "area_km2": v.area / 1e6,
                                     "n_flagged_tokens": int(
                                         (sel.sub_zone == "MAIN_BASIN").sum()
                                         if k == "main_basin" else len(sel))}}
                  for k, v in areas.items()},
        "zones": {k: {"type": "Feature", "geometry": mapping(v["geometry"]),
                      "properties": {"zone": k, "n_clear_px": v["n_clear_px"],
                                     "open_water_fraction":
                                         v["open_water_fraction"],
                                     "status": v["status"],
                                     "geometry_status": "PROVISIONAL"}}
                  for k, v in zones.items()},
        "checks": checks,
        "all_checks_pass": all(ok for _, ok in checks),
    }


def write(out: dict, directory: Path) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, obj in (("tokens_4326", out["tokens_4326"]),
                      ("tokens_utm", out["tokens_utm"])):
        p = directory / f"{name}.geojson"
        p.write_text(json.dumps(obj, indent=1), encoding="utf-8")
        paths[name] = p
    areas_fc = {"type": "FeatureCollection",
                "features": list(out["areas"].values())}
    p = directory / "areas.geojson"
    p.write_text(json.dumps(areas_fc, indent=1), encoding="utf-8")
    paths["areas"] = p
    if out["zones"]:
        zfc = {"type": "FeatureCollection", "features": list(out["zones"].values())}
        p = directory / "zones.geojson"
        p.write_text(json.dumps(zfc, indent=1), encoding="utf-8")
        paths["zones"] = p
    return paths


def round_trip(path_4326: Path, n: int = 10) -> dict:
    """Read the written GeoJSON back and confirm chip/row/col through the registry."""
    import random
    fc = json.loads(Path(path_4326).read_text())
    feats = fc["features"]
    rnd = random.Random(20261208)
    sample = rnd.sample(feats, min(n, len(feats)))
    t, _ = load_registry()
    reg = t.set_index("token_id")
    ok, rows = 0, []
    for f in sample:
        tid = f["properties"]["token_id"]
        r = reg.loc[tid]
        same = (int(f["properties"]["tok_row"]) == int(r.tok_row)
                and int(f["properties"]["tok_col"]) == int(r.tok_col)
                and f["properties"]["chip_id"] == r.chip_id)
        ok += int(same)
        rows.append({"token_id": tid, "chip_id": r.chip_id,
                     "row": int(r.tok_row), "col": int(r.tok_col),
                     "round_trip_ok": same})
    return {"n_checked": len(sample), "n_ok": ok, "rows": rows,
            "pass": ok == len(sample)}


def read_with_independent_reader(paths: dict) -> dict:
    """Open each written file with GeoPandas/fiona rather than our own writer."""
    res = {}
    for name, p in paths.items():
        try:
            g = gpd.read_file(p)
            res[name] = {"loaded": True, "features": int(len(g)),
                         "crs": str(g.crs)}
        except Exception as e:                                    # noqa: BLE001
            res[name] = {"loaded": False, "error": str(e)}
    return res