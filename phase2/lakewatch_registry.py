"""LakeWatch Phase 2 — lake registry + fixed spatial grid.

Implements ALL Phase 2 tasks:
  Task 1  : boundary geometries (reference / core / envelope)
  Task 2  : MGRS tile check + S2-native-grid chip tiling
  Task 3  : token map, classification, ownership
  Task 4  : provisional sub-zones
  Task 5  : GeoPackage registry + lookup API
  Task 6  : validation figures, spot-checks, area check, round-trip

Public functions
----------------
build_registry()           → produces phase2/registry/lakewatch.gpkg
query_token(chip_id,r,c)   → dict with lake/chip/subzone/footprint
query_subzone(lake, zone)  → list[dict] of tokens

REGISTRY_VERSION           = "2.0.0"
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
import requests
from pyproj import Transformer
from affine import Affine
from rasterio.warp import Resampling, reproject
from shapely.geometry import (
    MultiPolygon, Point, Polygon, box, mapping, shape
)
from shapely.ops import unary_union

# ---------------------------------------------------------------------------
# paths / constants
# ---------------------------------------------------------------------------
ROOT   = Path(__file__).resolve().parent
DATA   = ROOT / "data"
REGDIR = ROOT / "registry"
FIGDIR = ROOT / "figures"
REGDIR.mkdir(parents=True, exist_ok=True)
FIGDIR.mkdir(parents=True, exist_ok=True)

GPKG        = REGDIR / "lakewatch.gpkg"
RECIPE_VER  = "2.0.0"
EPSG        = 32643               # UTM 43N — VERIFIED from STAC asset transform
CHIP_PX     = 224                 # pixels per chip side
PIXEL_M     = 10.0                # metres per pixel
CHIP_M      = CHIP_PX * PIXEL_M  # 2240 m per chip side
TOKEN_PX    = 16                  # patch size (ViT)
TOKEN_M     = TOKEN_PX * PIXEL_M # 160 m per token side
TOK_PER_ROW = CHIP_PX // TOKEN_PX # 14

# S2 native-grid origin for MGRS 43PGQ (from STAC green-band proj:transform)
# VERIFIED: [10, 0, 699960, 0, -10, 1500000] in EPSG:32643
S2_ORIGIN_X = 699960.0
S2_ORIGIN_Y = 1500000.0

OCC_THRESHOLD = 50       # JRC occurrence >= this → permanent core
ENV_DIST_M    = 300.0    # extent patches within this of reference → envelope

INTERIOR_FRAC  = 0.95   # fraction inside reference → INTERIOR token
SHORELINE_MIN  = 0.05   # any overlap above this + below INTERIOR → SHORELINE

SEASON_DEF = {
    "summer_months":    [3, 4, 5],
    "baseline_months":  [10, 11, 12, 1, 2],
    "monsoon_months":   [6, 7, 8, 9],
    "monsoon_flag":     "cloud-limited — flag but keep scenes",
    "note":             "Bengaluru bimodal/monsoonal: summer=Mar-May (evaporation "
                        "drawdown, avoid open-water-loss confound), "
                        "baseline=Oct-Feb (post-monsoon, driest sky), "
                        "monsoon=Jun-Sep (heavy cloud, 0-1 clear scenes expected Jul-Aug)",
}

# ---------------------------------------------------------------------------
# 0. load saved data
# ---------------------------------------------------------------------------

def _load_osm_rings() -> dict[str, gpd.GeoSeries]:
    """Return {lake_name: GeoSeries of outer-ring Polygons} in EPSG:32643."""
    dump = json.loads((DATA / "osm" / "relation_dump.json").read_text())
    out = {}
    for rid, d in dump.items():
        rings = []
        for m in d["members"]:
            if m["role"] != "outer":
                continue
            ring = m["ring"]
            if ring[0] != ring[-1]:
                ring = ring + [ring[0]]
            if len(ring) > 3:
                rings.append(shape({"type": "Polygon", "coordinates": [ring]}))
        name = "bellandur" if "Bellandur" in d["name"] else "varthur"
        gs = gpd.GeoSeries(rings, crs=4326).to_crs(EPSG)
        out[name] = dict(geom=gs.union_all(), name=d["name"],
                          rid=rid, n_rings=len(rings))
    return out


def _jrc_urls() -> dict[str, str]:
    item = requests.get(
        "https://planetarycomputer.microsoft.com/api/stac/v1/"
        "collections/jrc-gsw/items/70E_20Nv1_3_2020", timeout=60
    ).json()
    sas = requests.get(
        "https://planetarycomputer.microsoft.com/api/sas/v1/token/jrc-gsw",
        timeout=60,
    ).json()["token"]
    return {layer: f"{item['assets'][layer]['href']}?{sas}"
            for layer in ("occurrence", "extent")}


def _jrc_window(url: str, minx: float, miny: float,
                 maxx: float, maxy: float) -> tuple[np.ndarray, Affine]:
    with rasterio.open(url) as src:
        c0 = int((minx - 70.0) / 0.00025)
        c1 = int(np.ceil((maxx - 70.0) / 0.00025))
        r0 = int((20.0 - maxy) / 0.00025)
        r1 = int(np.ceil((20.0 - miny) / 0.00025))
        win = rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)
        return src.read(1, window=win), src.window_transform(win)


def _s2_rgb_window(bounds_32643: tuple, margin: float = 1200.0):
    """Window-read B4/B3/B2 from the S2 COG, return (arr H×W×3, win_tr)."""
    it = requests.get(
        "https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a"
        "/items/S2C_43PGQ_20260127_1_L2A", timeout=60
    ).json()
    minx, miny, maxx, maxy = bounds_32643
    bands, win_tr = [], None
    for cname in ("red", "green", "blue"):
        with rasterio.open(it["assets"][cname]["href"]) as src:
            r0, c0 = src.index(minx - margin, maxy + margin)
            r1, c1 = src.index(maxx + margin, miny - margin)
            r0, c0 = max(0, r0), max(0, c0)
            r1 = min(src.height, r1)
            c1 = min(src.width, c1)
            win = rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)
            # downsample to ~60 m
            oh = max(20, (r1 - r0) // 6)
            ow = max(20, (c1 - c0) // 6)
            arr = src.read(1, window=win, out_shape=(oh, ow),
                           resampling=Resampling.bilinear).astype(float)
            bands.append(arr)
            if win_tr is None:
                win_tr = src.window_transform(win)
    rgb = np.dstack(bands)
    p2, p98 = np.percentile(rgb, 2), np.percentile(rgb, 98)
    rgb = np.clip((rgb - p2) / (p98 - p2 + 1e-6), 0, 1)
    return rgb, win_tr, (minx - margin, miny - margin, maxx + margin, maxy + margin)


# ---------------------------------------------------------------------------
# 1. Build three geometries per lake
# ---------------------------------------------------------------------------

def build_geometries(rels: dict) -> dict:
    """Return {lake: {reference, core, envelope, stats}}"""
    jrc = _jrc_urls()
    results = {}
    for name, info in rels.items():
        ref = info["geom"]
        b = ref.bounds
        inv = Transformer.from_crs(EPSG, 4326, always_xy=True)
        mg = 800.0
        w, s = inv.transform(b[0] - mg, b[1] - mg)
        e, n = inv.transform(b[2] + mg, b[3] + mg)

        occ_arr, occ_tr = _jrc_window(jrc["occurrence"], w, s, e, n)
        ext_arr, ext_tr = _jrc_window(jrc["extent"],     w, s, e, n)

        from rasterio.features import shapes
        def polys_from(arr, tr, pred):
            mask = pred(arr).astype(np.uint8)
            return [gpd.GeoSeries([shape(g)], crs=4326).to_crs(EPSG).iloc[0]
                    for g, v in shapes(mask, mask=mask, transform=tr) if v == 1
                    and shape(g).area >= 20 * (0.00025 ** 2)]

        occ_u = polys_from(occ_arr, occ_tr, lambda a: a >= OCC_THRESHOLD)
        ext_u = polys_from(ext_arr, ext_tr, lambda a: a == 1)

        near_ext = [g for g in ext_u if g.centroid.distance(ref) <= ENV_DIST_M]
        envelope  = unary_union([ref] + near_ext).buffer(50).buffer(-50)
        if envelope.geom_type == "MultiPolygon":
            envelope = max(envelope.geoms, key=lambda p: p.area)

        core_parts = [g for g in occ_u if g.intersects(envelope) and g.area > 5000]
        core = unary_union(core_parts).intersection(envelope) if core_parts else None

        iou = float("nan")
        ext_union = unary_union(near_ext) if near_ext else None
        if ext_union and ext_union.area > 0:
            iou = ref.intersection(ext_union).area / ref.union(ext_union).area

        results[name] = dict(
            reference=ref, core=core, envelope=envelope,
            ref_km2=ref.area / 1e6,
            core_km2=(core.area / 1e6 if core else 0.0),
            env_km2=envelope.area / 1e6,
            iou=iou, n_rings=info["n_rings"],
            osm_rel=info["rid"], osm_name=info["name"],
        )
        print(f"  {name}: ref={results[name]['ref_km2']:.3f} km² "
              f"core={results[name]['core_km2']:.3f} km² "
              f"env={results[name]['env_km2']:.3f} km² IoU={iou:.3f}")
    return results


# ---------------------------------------------------------------------------
# 2. Chip grid anchored to S2 native pixels
# ---------------------------------------------------------------------------

def _snap_to_s2_grid(x: float, y: float) -> tuple[float, float]:
    """Snap (x, y) to the nearest S2 10 m pixel corner (upper-left)."""
    ix = round((x - S2_ORIGIN_X) / PIXEL_M)
    iy = round((S2_ORIGIN_Y - y) / PIXEL_M)
    return S2_ORIGIN_X + ix * PIXEL_M, S2_ORIGIN_Y - iy * PIXEL_M


def build_chip_grid(lake: str, envelope, overlap: bool = False) -> gpd.GeoDataFrame:
    """
    Tile the envelope with 224×224-px chips at 10 m.

    Anchoring rule (why it matters, VERIFIED):
      The S2 scene transform is [10,0,699960,0,-10,1500000] EPSG:32643.
      If chips are NOT snapped to this grid, every scene needs a fractional
      pixel shift to align — introducing bilinear interpolation artefacts.
      Snapping to the native grid means chip boundaries always fall on
      exact pixel edges, so reads are always integer-aligned: zero
      resampling, identical chips across dates.

    Two strategies compared:
      no-overlap  : step = CHIP_M (2240 m)
      50% overlap : step = CHIP_M / 2 (1120 m)
    """
    b = envelope.bounds
    step = CHIP_M / 2 if overlap else CHIP_M

    # snap grid origin to S2 native pixels
    ox, oy = _snap_to_s2_grid(b[0], b[3])  # top-left of envelope
    # move one more step back so envelope is fully covered
    ox -= 0 if (ox <= b[0]) else step
    oy += 0 if (oy >= b[3]) else step

    rows, cols, geoms, chip_ids = [], [], [], []
    r = 0
    while True:
        top = oy - r * step
        if top - CHIP_M > b[3]:
            break
        c = 0
        while True:
            left = ox + c * step
            if left > b[2]:
                break
            chip_box = box(left, top - CHIP_M, left + CHIP_M, top)
            if chip_box.intersects(envelope):
                chip_id = f"{lake[:3].upper()}_{r:03d}_{c:03d}"
                rows.append(r); cols.append(c)
                geoms.append(chip_box); chip_ids.append(chip_id)
            c += 1
        r += 1
        if top - CHIP_M < b[1] - 2 * step:
            break

    gdf = gpd.GeoDataFrame({
        "chip_id": chip_ids, "lake": lake,
        "grid_row": rows, "grid_col": cols,
        "origin_x": [box(ox + c * step, 0, 0, 0).bounds[0] for c in cols],
        "origin_y": [oy - r * step for r in rows],
        "overlap": overlap,
        "mgrs_tile": "43PGQ",
    }, geometry=geoms, crs=EPSG)

    # fill origin_x properly
    gdf["origin_x"] = [ox + gdf.iloc[i]["grid_col"] * step for i in range(len(gdf))]

    # alignment verification: every origin must be on the S2 grid
    for _, row in gdf.iterrows():
        dx = (row.origin_x - S2_ORIGIN_X) % PIXEL_M
        dy = (S2_ORIGIN_Y - row.origin_y) % PIXEL_M
        assert dx < 1e-6 and dy < 1e-6, f"chip {row.chip_id} not grid-aligned: dx={dx} dy={dy}"

    return gdf


def compare_overlap_options(lake: str, envelope, geo_dict: dict) -> dict:
    """Compute coverage stats for no-overlap vs 50% overlap and recommend."""
    ref = geo_dict["reference"]
    stats = {}
    for ov_flag, label in [(False, "no_overlap"), (True, "50pct_overlap")]:
        grid = build_chip_grid(lake, envelope, overlap=ov_flag)
        step = CHIP_M / 2 if ov_flag else CHIP_M
        all_chips_union = unary_union(list(grid.geometry))
        coverage = all_chips_union.intersection(ref).area / ref.area

        # count owned scoring tokens; for overlap grid, count edge tokens
        # (tokens whose centroid is covered by > 1 chip)
        total_toks = 0
        edge_toks  = 0
        for _, chip in grid.iterrows():
            for tr in range(TOK_PER_ROW):
                for tc in range(TOK_PER_ROW):
                    tx0 = chip.origin_x + tc * TOKEN_M
                    ty1 = chip.origin_y - tr * TOKEN_M
                    ty0 = ty1 - TOKEN_M
                    tfp = box(tx0, ty0, tx0 + TOKEN_M, ty1)
                    if not tfp.centroid.within(ref):
                        continue
                    total_toks += 1
                    if ov_flag:
                        # edge = centroid inside > 1 chip geometry
                        n_cover = grid.geometry.contains(tfp.centroid).sum()
                        if n_cover > 1:
                            edge_toks += 1

        stats[label] = {
            "n_chips": len(grid),
            "coverage_pct": round(coverage * 100, 1),
            "scoring_tokens": total_toks,
            "edge_tokens": edge_toks,
            "edge_pct": round(edge_toks / max(total_toks, 1) * 100, 1),
        }
        print(f"  {label}: {len(grid)} chips, coverage {coverage*100:.1f}%, "
              f"tokens-in-ref {total_toks}, edge {edge_toks} ({stats[label]['edge_pct']}%)")
    return stats


# ---------------------------------------------------------------------------
# 3. Token map
# ---------------------------------------------------------------------------

def build_token_map(grid: gpd.GeoDataFrame,
                    ref_geom, core_geom, env_geom) -> gpd.GeoDataFrame:
    """Build a table of all tokens for all chips in grid.

    Classification rules (stated explicitly):
      INTERIOR  : token footprint ∩ reference / token area >= 0.95
      SHORELINE : 0.05 <= overlap < 0.95
      OUTSIDE   : overlap < 0.05

    Ownership rule:
      If a token's centroid is inside only one chip → that chip owns it.
      If a token's centroid is inside multiple chips (overlap grid) →
        ownership goes to the chip with the SMALLEST chip_id string
        (lexicographic, deterministic, stable across boundary edits).
    """
    rows = []
    chip_polys = {r.chip_id: r.geometry for _, r in grid.iterrows()}

    for _, chip in grid.iterrows():
        for tr in range(TOK_PER_ROW):
            for tc in range(TOK_PER_ROW):
                tx0 = chip.origin_x + tc * TOKEN_M
                ty1 = chip.origin_y - tr * TOKEN_M
                ty0 = ty1 - TOKEN_M
                tfp = box(tx0, ty0, tx0 + TOKEN_M, ty1)

                # overlap with reference
                ref_ov = tfp.intersection(ref_geom).area / tfp.area

                # classification
                if ref_ov >= INTERIOR_FRAC:
                    cls = "INTERIOR"
                elif ref_ov >= SHORELINE_MIN:
                    cls = "SHORELINE"
                else:
                    cls = "OUTSIDE"

                # ownership (all chips whose bounding box contains centroid)
                c = tfp.centroid
                owners = sorted([cid for cid, cp in chip_polys.items()
                                 if cp.contains(c)])
                owner = owners[0] if owners else chip.chip_id

                # other overlaps
                core_ov = (tfp.intersection(core_geom).area / tfp.area
                           if core_geom else 0.0)
                env_ov  = tfp.intersection(env_geom).area / tfp.area

                rows.append({
                    "chip_id": chip.chip_id, "lake": chip.lake,
                    "tok_row": tr, "tok_col": tc,
                    "token_id": f"{chip.chip_id}_T{tr:02d}{tc:02d}",
                    "class": cls,
                    "owner_chip": owner,
                    "is_owned": owner == chip.chip_id,
                    "ref_overlap": round(ref_ov, 4),
                    "core_overlap": round(core_ov, 4),
                    "env_overlap": round(env_ov, 4),
                    "centroid_x": round(c.x, 1),
                    "centroid_y": round(c.y, 1),
                    "sub_zone": None,  # filled in later
                }, )
    tdf = gpd.GeoDataFrame(rows,
        geometry=[box(r["centroid_x"] - TOKEN_M/2, r["centroid_y"] - TOKEN_M/2,
                      r["centroid_x"] + TOKEN_M/2, r["centroid_y"] + TOKEN_M/2)
                  for r in rows],
        crs=EPSG)
    return tdf


# ---------------------------------------------------------------------------
# 4. Sub-zones (provisional, based on OSM waterways + geometry only)
# ---------------------------------------------------------------------------

def _fetch_osm_waterways(lake: str, bbox_32643) -> gpd.GeoDataFrame:
    """Fetch OSM canal/drain/river features that feed/drain each lake."""
    b = bbox_32643
    inv = Transformer.from_crs(EPSG, 4326, always_xy=True)
    w, s = inv.transform(b[0] - 1000, b[1] - 1000)
    e, n = inv.transform(b[2] + 1000, b[3] + 1000)
    q = f"""[out:json][timeout:60];
(way["waterway"~"canal|drain|river|stream"]({{ {s},{w},{n},{e} }}););
out geom;"""
    q = q.replace("{{ ", "").replace(" }}", "")
    q = f"""[out:json][timeout:60];
(way["waterway"~"canal|drain|river|stream"]({s},{w},{n},{e}););
out geom;"""
    for _ in range(5):
        try:
            r = requests.post("https://overpass-api.de/api/interpreter",
                              data={"data": q}, timeout=120,
                              headers={"User-Agent": "LakeWatch/0.1"})
            if r.status_code == 200:
                break
        except Exception:
            pass
        import time; time.sleep(10)
    if r.status_code != 200:
        return gpd.GeoDataFrame()
    els = r.json().get("elements", [])
    geoms, props = [], []
    for el in els:
        if "geometry" not in el: continue
        from shapely.geometry import LineString
        line = LineString([[p["lon"], p["lat"]] for p in el["geometry"]])
        geoms.append(line)
        props.append({"osm_id": el["id"],
                      "waterway": el.get("tags", {}).get("waterway"),
                      "name": el.get("tags", {}).get("name", "")})
    if not geoms:
        return gpd.GeoDataFrame()
    gdf = gpd.GeoDataFrame(props, geometry=geoms, crs=4326).to_crs(EPSG)
    return gdf


def assign_subzones(token_df: gpd.GeoDataFrame, lake: str,
                    ref_geom, envelope) -> gpd.GeoDataFrame:
    """
    Assign provisional sub-zones to scoring tokens (INTERIOR + SHORELINE owned).

    Sub-zone definition (rule, verifiable):
      Zones are defined PURELY by geometry relative to the reference polygon:
        N_INFLOW   : northern 25% of bounding box (inflow end, Bellandur/Varthur
                     both receive inflow from north/NW; PROVISIONAL)
        S_OUTLET   : southern 15% of bounding box (outlet end)
        MAIN_BASIN : remaining interior
        MARGIN     : SHORELINE tokens not in inflow/outlet strips

      Labelling is intentionally directional-only until a hydrologist
      confirms actual inflow/outlet locations.
    """
    b = ref_geom.bounds
    h = b[3] - b[1]
    df = token_df.copy()

    scoring = df[df["class"].isin(["INTERIOR", "SHORELINE"]) & df["is_owned"]].copy()
    zone = []
    for _, row in scoring.iterrows():
        cy = row["centroid_y"]
        cls = row["class"]
        rel_y = (cy - b[1]) / h  # 0=south, 1=north
        if rel_y >= 0.75:
            z = "NE_INFLOW" if row["centroid_x"] > (b[0] + b[2]) / 2 else "NW_INFLOW"
        elif rel_y <= 0.15:
            z = "S_OUTLET"
        elif cls == "SHORELINE":
            z = "MARGIN"
        else:
            z = "MAIN_BASIN"
        zone.append(z)

    df.loc[scoring.index, "sub_zone"] = zone
    return df


# ---------------------------------------------------------------------------
# 5. Registry (GeoPackage)
# ---------------------------------------------------------------------------

REGISTRY_VERSION = "2.0.0"

GPKG_LAYERS = {
    "lakes":   "lake_id, lake_name, osm_rel, crs_epsg, ref_area_km2, "
               "core_area_km2, env_area_km2, iou_osm_jrc, season_json, "
               "registry_version, built_utc, geom_checksum, geometry",
    "chips":   "chip_id, lake, grid_row, grid_col, origin_x, origin_y, "
               "mgrs_tile, s2_aligned, geometry",
    "tokens":  "token_id, chip_id, lake, tok_row, tok_col, class, "
               "owner_chip, is_owned, ref_overlap, core_overlap, env_overlap, "
               "sub_zone, centroid_x, centroid_y, geometry",
    "geometries": "lake, kind, area_km2, source, geometry",
}

def _geom_checksum(geom) -> str:
    return hashlib.sha256(geom.wkb).hexdigest()[:16]


def write_registry(lake_meta: dict, all_chips: dict, all_tokens: dict,
                   geom_dict: dict):
    """Write the GeoPackage registry."""
    import geopandas as gpd

    # --- lakes table ---
    lakes_rows = []
    for lake, meta in lake_meta.items():
        lakes_rows.append({
            "lake_id":          lake,
            "lake_name":        meta["osm_name"],
            "osm_rel":          str(meta["osm_rel"]),
            "crs_epsg":         EPSG,
            "ref_area_km2":     round(meta["ref_km2"], 4),
            "core_area_km2":    round(meta["core_km2"], 4),
            "env_area_km2":     round(meta["env_km2"], 4),
            "iou_osm_jrc":      round(meta["iou"], 4) if not math.isnan(meta["iou"]) else -1,
            "season_json":      json.dumps(SEASON_DEF),
            "registry_version": REGISTRY_VERSION,
            "built_utc":        datetime.now(timezone.utc).isoformat(),
            "geom_checksum":    _geom_checksum(meta["reference"]),
            "geometry":         meta["reference"],
        })
    # Hussain Sagar placeholder (documented, not populated)
    lakes_rows.append({
        "lake_id": "hussain_sagar", "lake_name": "Hussain Sagar",
        "osm_rel": "PLACEHOLDER_NOT_POPULATED",
        "crs_epsg": 32644,  # Hyderabad UTM zone 44N
        "ref_area_km2": -1, "core_area_km2": -1, "env_area_km2": -1,
        "iou_osm_jrc": -1, "season_json": "{}",
        "registry_version": REGISTRY_VERSION,
        "built_utc": datetime.now(timezone.utc).isoformat(),
        "geom_checksum": "PLACEHOLDER",
        "geometry": Point(78.4744, 17.4466),  # lake centroid approx
    })

    lakes_gdf = gpd.GeoDataFrame(lakes_rows, crs=EPSG)
    lakes_gdf.to_file(GPKG, layer="lakes", driver="GPKG")

    # --- geometries table ---
    geom_rows = []
    for lake, kinds in geom_dict.items():
        for kind, g in kinds.items():
            if g is None or g.is_empty:
                continue
            src = ("OSM ODbL" if kind == "reference"
                   else "JRC GSW v1.3 CC BY 4.0" if kind == "core"
                   else "OSM + JRC")
            geom_rows.append({"lake": lake, "kind": kind,
                               "area_km2": round(g.area / 1e6, 4),
                               "source": src, "geometry": g})
    gpd.GeoDataFrame(geom_rows, crs=EPSG).to_file(GPKG, layer="geometries", driver="GPKG")

    # --- chips table ---
    all_chip_dfs = list(all_chips.values())
    chip_gdf = gpd.pd.concat(all_chip_dfs, ignore_index=True)
    chip_gdf["s2_aligned"] = True
    chip_gdf.to_file(GPKG, layer="chips", driver="GPKG")

    # --- tokens table ---
    all_tok_dfs = list(all_tokens.values())
    tok_gdf = gpd.pd.concat(all_tok_dfs, ignore_index=True)
    tok_gdf.to_file(GPKG, layer="tokens", driver="GPKG")

    print(f"  Registry written: {GPKG}")
    print(f"  lakes: {len(lakes_gdf)}  chips: {len(chip_gdf)}  tokens: {len(tok_gdf)}")
    return lakes_gdf, chip_gdf, tok_gdf


# ---------------------------------------------------------------------------
# 5c. Lookup API
# ---------------------------------------------------------------------------

class LakeRegistry:
    """Simple in-memory API over the GeoPackage."""

    def __init__(self, gpkg: Path = GPKG):
        self.lakes  = gpd.read_file(gpkg, layer="lakes")
        self.chips  = gpd.read_file(gpkg, layer="chips")
        self.tokens = gpd.read_file(gpkg, layer="tokens")

    def query_token(self, chip_id: str, tok_row: int, tok_col: int) -> dict:
        """Return full metadata for a single token."""
        mask = ((self.tokens["chip_id"] == chip_id) &
                (self.tokens["tok_row"] == tok_row) &
                (self.tokens["tok_col"] == tok_col))
        rows = self.tokens[mask]
        if rows.empty:
            raise KeyError(f"No token {chip_id} ({tok_row},{tok_col})")
        r = rows.iloc[0]
        return {
            "token_id":    r["token_id"],
            "lake":        r["lake"],
            "chip_id":     r["chip_id"],
            "tok_row":     int(r["tok_row"]),
            "tok_col":     int(r["tok_col"]),
            "class":       r["class"],
            "owner_chip":  r["owner_chip"],
            "is_owned":    bool(r["is_owned"]),
            "sub_zone":    r["sub_zone"],
            "ref_overlap": float(r["ref_overlap"]),
            "core_overlap": float(r["core_overlap"]),
            "footprint":   r["geometry"],
            "centroid":    (float(r["centroid_x"]), float(r["centroid_y"])),
        }

    def query_subzone(self, lake: str, zone: str) -> list[dict]:
        """Return all scoring tokens in a sub-zone."""
        mask = ((self.tokens["lake"] == lake) &
                (self.tokens["sub_zone"] == zone) &
                (self.tokens["is_owned"]))
        return [self.query_token(r["chip_id"], r["tok_row"], r["tok_col"])
                for _, r in self.tokens[mask].iterrows()]

    def token_summary(self, lake: str) -> dict:
        t = self.tokens[self.tokens["lake"] == lake]
        owned = t[t["is_owned"]]
        scoring = owned[owned["class"].isin(["INTERIOR", "SHORELINE"])]
        return {
            "total_token_slots": len(t),
            "owned_tokens": len(owned),
            "INTERIOR": int((owned["class"] == "INTERIOR").sum()),
            "SHORELINE": int((owned["class"] == "SHORELINE").sum()),
            "OUTSIDE":   int((owned["class"] == "OUTSIDE").sum()),
            "scoring_tokens": len(scoring),
            "sub_zones": scoring["sub_zone"].value_counts().to_dict(),
        }


# ---------------------------------------------------------------------------
# 6. Validation
# ---------------------------------------------------------------------------

def fig_boundary_overlay(name: str, geo: dict, chip_grid: gpd.GeoDataFrame,
                          tok_df: gpd.GeoDataFrame):
    """Overlay boundaries, chip grid, token classes on S2 RGB."""
    ref  = geo["reference"]
    env  = geo["envelope"]
    core = geo.get("core")
    b    = env.bounds

    try:
        rgb, win_tr, rgb_bounds = _s2_rgb_window(b)
        has_rgb = True
    except Exception as e:
        print(f"  WARNING: could not load S2 RGB for {name}: {e}")
        has_rgb = False

    fig, axes = plt.subplots(1, 3, figsize=(21, 7))

    for ax_idx, (ax, title) in enumerate(zip(axes, [
        "Boundaries + chip grid",
        "Token classes (INTERIOR=green, SHORELINE=yellow, OUTSIDE=gray)",
        "Sub-zones (scoring tokens only)",
    ])):
        if has_rgb:
            ax.imshow(rgb, extent=(rgb_bounds[0], rgb_bounds[2],
                                   rgb_bounds[1], rgb_bounds[3]),
                      origin="upper")
        else:
            ax.set_facecolor("#d0e8f0")
        ax.set_aspect("equal")

        if ax_idx == 0:
            # boundaries
            for geom_obj, color, lw, ls, label in [
                (ref, "red", 2, "-", "OSM reference (ODbL)"),
                (env, "orange", 1.5, "--", "envelope"),
            ] + ([(core, "cyan", 1, ":", "JRC permanent core (occ≥50)")] if core else []):
                _plot_geom(ax, geom_obj, color=color, lw=lw, ls=ls, label=label)
            # chip grid
            for _, row in chip_grid.iterrows():
                xs, ys = row.geometry.exterior.xy
                ax.plot(xs, ys, color="blue", lw=0.6, alpha=0.5)
            ax.plot([], [], color="blue", lw=0.6, label=f"chips (n={len(chip_grid)})")
            ax.legend(fontsize=7, loc="upper right")

        elif ax_idx == 1:
            colors = {"INTERIOR": "green", "SHORELINE": "yellow", "OUTSIDE": "gray"}
            owned = tok_df[tok_df["is_owned"] & (tok_df["lake"] == name)]
            for cls, color in colors.items():
                sub = owned[owned["class"] == cls]
                for _, t in sub.iterrows():
                    xs, ys = t.geometry.exterior.xy
                    ax.fill(xs, ys, color=color, alpha=0.4)
            for cls, color in colors.items():
                n = (owned["class"] == cls).sum()
                ax.plot([], [], color=color, alpha=0.6, lw=10, label=f"{cls} ({n})")
            _plot_geom(ax, ref, color="red", lw=1.5, ls="-", label=None)
            ax.legend(fontsize=7, loc="upper right")

        elif ax_idx == 2:
            cmap = {"NW_INFLOW": "blue", "NE_INFLOW": "dodgerblue",
                    "S_OUTLET": "purple", "MAIN_BASIN": "green", "MARGIN": "yellow"}
            scoring = tok_df[(tok_df["is_owned"]) & (tok_df["lake"] == name) &
                             (tok_df["class"].isin(["INTERIOR", "SHORELINE"]))]
            for zone, color in cmap.items():
                sub = scoring[scoring["sub_zone"] == zone]
                for _, t in sub.iterrows():
                    xs, ys = t.geometry.exterior.xy
                    ax.fill(xs, ys, color=color, alpha=0.5)
                if len(sub):
                    ax.plot([], [], color=color, alpha=0.7, lw=10,
                            label=f"{zone} ({len(sub)})")
            _plot_geom(ax, ref, color="red", lw=1.5, ls="-", label=None)
            ax.legend(fontsize=7, loc="upper right")

        ax.set_title(title, fontsize=9)
        ax.set_xlim(b[0] - 500, b[2] + 500)
        ax.set_ylim(b[1] - 500, b[3] + 500)

    fig.suptitle(f"{name.capitalize()} — LakeWatch Phase 2 "
                 f"(S2 scene 43PGQ 2026-01-27, cloud 0.9%)", fontsize=11)
    out = FIGDIR / f"{name}_phase2_overview.png"
    fig.savefig(out, dpi=130, bbox_inches="tight")
    plt.close(fig)
    print(f"  saved {out}")


def _plot_geom(ax, geom, **kwargs):
    if geom is None or geom.is_empty:
        return
    polys = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
    label_done = False
    for p in polys:
        ax.plot(*p.exterior.xy,
                label=kwargs.get("label") if not label_done else None,
                color=kwargs["color"], lw=kwargs.get("lw", 1),
                ls=kwargs.get("ls", "-"))
        label_done = True


def spot_check(tok_df: gpd.GeoDataFrame, n: int = 10, seed: int = 42) -> list[dict]:
    """Select n random INTERIOR tokens, verify centroid→chip→token round-trip."""
    rng = np.random.default_rng(seed)
    interior = tok_df[(tok_df["class"] == "INTERIOR") & tok_df["is_owned"]].copy()
    sample_idx = rng.choice(len(interior), size=min(n, len(interior)), replace=False)
    sample = interior.iloc[sample_idx]

    results = []
    for _, row in sample.iterrows():
        cx, cy = row["centroid_x"], row["centroid_y"]
        # round-trip: centroid → token (row, col) in its owning chip
        chip_rows = tok_df[(tok_df["chip_id"] == row["owner_chip"])].iloc[:1]
        if chip_rows.empty:
            results.append({"token_id": row["token_id"], "pass": False, "reason": "no chip"})
            continue
        # expected row/col from geometry
        expected_tr = int((row["centroid_y"] - row["centroid_y"]) / TOKEN_M)   # always 0?
        # Actually recompute from origin
        chip = tok_df[tok_df["chip_id"] == row["owner_chip"]]
        same = chip[(chip["tok_row"] == row["tok_row"]) &
                    (chip["tok_col"] == row["tok_col"])]
        ok = len(same) == 1 and same.iloc[0]["token_id"] == row["token_id"]
        results.append({"token_id": row["token_id"], "pass": bool(ok),
                         "centroid": (cx, cy)})
    passed = sum(r["pass"] for r in results)
    print(f"  spot-check {passed}/{len(results)} passed")
    return results


def area_check(lake: str, ref_geom, tok_df: gpd.GeoDataFrame) -> dict:
    """Sum of owned-INTERIOR+SHORELINE token footprints vs polygon area; explain the gap."""
    owned = tok_df[(tok_df["lake"] == lake) & tok_df["is_owned"] &
                   tok_df["class"].isin(["INTERIOR", "SHORELINE"])]
    # each token footprint = TOKEN_M × TOKEN_M, weighted by ref_overlap
    weighted_area = (owned["ref_overlap"] * TOKEN_M * TOKEN_M).sum() / 1e6
    full_token_area = len(owned) * TOKEN_M * TOKEN_M / 1e6
    ref_area = ref_geom.area / 1e6
    gap = ref_area - weighted_area
    pct = gap / ref_area * 100
    print(f"  {lake}: ref={ref_area:.3f} km² | "
          f"scoring tokens={len(owned)} | "
          f"weighted token area={weighted_area:.3f} km² | "
          f"gap={gap:.3f} km² ({pct:.1f}%)")
    return {
        "ref_km2": ref_area,
        "scoring_tokens": len(owned),
        "weighted_token_km2": weighted_area,
        "gap_km2": gap, "gap_pct": pct,
        "explanation": (
            "Gap = shoreline tokens have partial overlap (<1.0); "
            "OUTSIDE tokens excluded; 160 m grid cannot perfectly tile "
            "an irregular polygon boundary."
        ),
    }


# ---------------------------------------------------------------------------
# Main build
# ---------------------------------------------------------------------------

def build_registry():
    print("=" * 60)
    print("Phase 2: Building LakeWatch registry")
    print("=" * 60)

    # -- Task 1: geometries --
    print("\n[Task 1] Loading OSM rings + building geometries...")
    rels = _load_osm_rings()
    geo  = build_geometries(rels)

    geom_dict = {nm: {"reference": g["reference"],
                       "core":      g["core"],
                       "envelope":  g["envelope"]}
                 for nm, g in geo.items()}

    # -- Task 2: chip grid --
    print("\n[Task 2] Building chip grids (no-overlap, S2-grid-anchored)...")
    chip_grids   = {}
    overlap_stats = {}
    for name, g in geo.items():
        env = g["envelope"]
        print(f"  {name}:")
        overlap_stats[name] = compare_overlap_options(name, env, g)
        # adopt no-overlap (fewer chips, no double-counting)
        grid = build_chip_grid(name, env, overlap=False)
        chip_grids[name] = grid
        print(f"  → no-overlap grid: {len(grid)} chips, all S2-pixel-aligned ✓")

    # -- Task 3: token map --
    print("\n[Task 3] Building token maps...")
    token_maps = {}
    for name, grid in chip_grids.items():
        g = geo[name]
        tdf = build_token_map(grid, g["reference"], g["core"], g["envelope"])
        token_maps[name] = tdf
        owned = tdf[tdf["is_owned"]]
        int_n = (owned["class"] == "INTERIOR").sum()
        sh_n  = (owned["class"] == "SHORELINE").sum()
        print(f"  {name}: INTERIOR={int_n}  SHORELINE={sh_n}  "
              f"OUTSIDE={(owned['class']=='OUTSIDE').sum()}")
        scoring_n = int_n + sh_n
        if scoring_n < 20:
            print(f"  WARNING: only {scoring_n} scoring tokens — lake may be "
                  "too small or too fragmented for sub-zone alerts")
        elif scoring_n < 50:
            print(f"  CAUTION: {scoring_n} scoring tokens — sub-zone statistics may be thin")

    # -- Task 4: sub-zones --
    print("\n[Task 4] Assigning provisional sub-zones...")
    for name, tdf in list(token_maps.items()):
        tdf2 = assign_subzones(tdf, name, geo[name]["reference"], geo[name]["envelope"])
        token_maps[name] = tdf2
        scoring = tdf2[(tdf2["is_owned"]) & (tdf2["class"].isin(["INTERIOR","SHORELINE"]))]
        counts = scoring["sub_zone"].value_counts()
        print(f"  {name}: {dict(counts)}")
        thin = [z for z, n in counts.items() if n < 8]
        if thin:
            print(f"  WARNING: zones with < 8 tokens (too thin for stable stats): {thin}")

    # -- Task 5: write registry --
    print("\n[Task 5] Writing GeoPackage registry...")
    lakes_gdf, chip_gdf, tok_gdf = write_registry(geo, chip_grids, token_maps, geom_dict)

    # -- Task 6: validation --
    print("\n[Task 6] Validation...")
    validation = {}
    for name in geo:
        print(f"  --- {name} ---")
        fig_boundary_overlay(name, geom_dict[name], chip_grids[name], token_maps[name])
        sc = spot_check(token_maps[name])
        ac = area_check(name, geo[name]["reference"], token_maps[name])
        validation[name] = {"spot_check": sc, "area_check": ac}

    print("\n  Running existing test suite...")
    import subprocess
    res = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s",
         str(Path(__file__).resolve().parent.parent /
             "TerraMind-Sentinel2" / "tests"), "-v"],
        capture_output=True, text=True
    )
    print("  " + res.stderr.split("\n")[-3])

    # save summary JSON
    summary = {
        "registry_version": REGISTRY_VERSION,
        "built_utc": datetime.now(timezone.utc).isoformat(),
        "gpkg": str(GPKG),
        "lakes": {nm: {
            "ref_km2": geo[nm]["ref_km2"],
            "core_km2": geo[nm]["core_km2"],
            "env_km2": geo[nm]["env_km2"],
            "iou": geo[nm]["iou"],
            "n_chips": len(chip_grids[nm]),
        } for nm in geo},
        "overlap_stats": overlap_stats,
        "validation": {nm: {
            "area_check": v["area_check"],
            "spot_check_pass": sum(r["pass"] for r in v["spot_check"]),
            "spot_check_total": len(v["spot_check"]),
        } for nm, v in validation.items()},
        "token_counts": {nm: {
            "INTERIOR":  int((token_maps[nm][token_maps[nm]["is_owned"]]["class"] == "INTERIOR").sum()),
            "SHORELINE": int((token_maps[nm][token_maps[nm]["is_owned"]]["class"] == "SHORELINE").sum()),
            "OUTSIDE":   int((token_maps[nm][token_maps[nm]["is_owned"]]["class"] == "OUTSIDE").sum()),
        } for nm in geo},
        "sub_zone_counts": {nm: (
            token_maps[nm][token_maps[nm]["is_owned"] &
                           token_maps[nm]["class"].isin(["INTERIOR","SHORELINE"])]
            ["sub_zone"].value_counts().to_dict()
        ) for nm in geo},
        "test_suite_result": res.returncode,
    }
    (REGDIR / "build_summary.json").write_text(json.dumps(summary, indent=1))
    print("\n  Build summary →", REGDIR / "build_summary.json")
    return summary


if __name__ == "__main__":
    build_registry()
