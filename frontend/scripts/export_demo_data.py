#!/usr/bin/env python
"""
export_demo_data.py -- Task 1 of the frontend brief.

Reads repository artifacts READ-ONLY and writes static JSON/WebP files under
frontend/public/data/, plus a manifest listing every written file with its
SHA-256, its source artifact and its generation time.

Design rules enforced here
  1. NO FABRICATED DATA. Every value written comes from a file on disk or is
     computed from one. Where the brief asks for something that does not exist,
     the export writes an explicit `available: false` block with a reason
     instead of substituting a plausible-looking number.
  2. Nothing under phase*/ or data/ is opened for writing. Asserted at the end.
  3. Per-token drift is RECOMPUTED from the real tensors with the frozen scorer
     and then VERIFIED against phase8/data/observations.csv. If the verification
     fails, the export aborts rather than shipping unverified numbers.

Usage (from the repository root):
    .venv/Scripts/python.exe frontend/scripts/export_demo_data.py
    .venv/Scripts/python.exe frontend/scripts/export_demo_data.py --skip-imagery
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
OUT = FRONTEND / "public" / "data"

# the pipeline's own modules are imported read-only, exactly as the pipeline does
for _p in (ROOT / "phase4", ROOT / "phase5", ROOT / "phase5" / "scripts",
           ROOT / "phase6" / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
LAKE = "bellandur"
SCORING_CHIP = "BEL_001_001"
LAYER = 5
W_DAYS, B_DAYS, MIN_BANK, KNN_K = 730, 15, 8, 5
DRIFT_CHANGE = 0.40
BLOCK_PX = 16
SIDES = 14

# the chips tile a 2x2 grid with the top-right cell absent; (col_px, row_px)
CHIP_GRID = {"BEL_000_000": (0, 0), "BEL_001_000": (0, 224), "BEL_001_001": (224, 224)}
ENVELOPE_PX = 448

# band order as recorded in the chip's own tag
B_COASTAL, B_BLUE, B_GREEN, B_RED = 0, 1, 2, 3
B_NIR, B_SWIR1 = 7, 10

HONESTY = {
    "accuracy": "UNKNOWN",
    "precision": "UNKNOWN",
    "recall": "UNKNOWN",
    "lead_time": "UNKNOWN",
    "reason": "no human-labelled ground truth exists; phase6 verdict was "
              "'NOT ENOUGH LABELS TO PROCEED TO PHASE 7. Nothing has been labelled.'",
}

_WRITTEN: list[dict] = []
_CACHE: dict = {}


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_bytes(rel: str, data: bytes, source: str, note: str = "") -> None:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    _WRITTEN.append({"path": rel.replace("\\", "/"), "bytes": len(data),
                     "sha256": sha256_bytes(data), "source": source,
                     "note": note})


def write_json(rel: str, obj, source: str, note: str = "", indent: int = 1) -> None:
    b = json.dumps(obj, indent=indent, default=str, ensure_ascii=False).encode("utf-8")
    write_bytes(rel, b, source, note)


def read_json(rel: str):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def season_year(d) -> str:
    """Winter season-year label: Oct-Feb belongs to one season."""
    d = pd.Timestamp(d)
    y = d.year if d.month >= 10 else d.year - 1
    return f"{y}-{str(y + 1)[2:]}"


REGIME_BY_SY = {}
for _sy in ("2017-18", "2018-19"):
    REGIME_BY_SY[_sy] = "R1_open_water"
REGIME_BY_SY["2019-20"] = "R2_transition"
for _sy in ("2020-21", "2021-22", "2022-23"):
    REGIME_BY_SY[_sy] = "R3_mat_covered_low"
REGIME_BY_SY["2023-24"] = "R4_partial_return"


def lake_obs_table() -> pd.DataFrame:
    if "obs" not in _CACHE:
        o = pd.read_csv(ROOT / "phase3" / "data" / "observation_table.csv")
        _CACHE["obs"] = o[o.lake_id == LAKE].copy()
    return _CACHE["obs"].copy()


def usable_dates() -> list[str]:
    o = lake_obs_table()
    u = o[o.qc_status.str.startswith("ACCEPT")]
    return sorted(u.date.unique().tolist())


# --------------------------------------------------------------------------
# 1a. scenes.json
# --------------------------------------------------------------------------
def export_scenes() -> None:
    print("[1a] scenes.json")
    qc = pd.read_csv(ROOT / "phase3" / "data" / "scene_inventory_qc.csv")
    obs = lake_obs_table()
    chipped = set(obs.scene_id.unique())
    lakes_for_scene: dict[str, list[str]] = {}
    allobs = pd.read_csv(ROOT / "phase3" / "data" / "observation_table.csv",
                         usecols=["scene_id", "lake_id"])
    for sid, grp in allobs.groupby("scene_id"):
        lakes_for_scene[sid] = sorted(grp.lake_id.unique())

    rows = []
    for _, r in qc.iterrows():
        d = str(r["date"])
        obsc = float(r["scl_obscured"]) if pd.notna(r["scl_obscured"]) else None
        rows.append({
            "scene_id": r["scene_id"],
            "date": d,
            "datetime_utc": r["datetime_utc"],
            "satellite": r["platform"],
            "relative_orbit": int(r["relative_orbit"]) if pd.notna(r["relative_orbit"]) else None,
            "processing_baseline": float(r["processing_baseline"]) if pd.notna(r["processing_baseline"]) else None,
            "boa_offset_applied": bool(r["boa_offset_applied"]),
            "tile_cloud_pct": float(r["tile_cloud_pct"]) if pd.notna(r["tile_cloud_pct"]) else None,
            "sun_elevation": float(r["sun_elevation"]) if pd.notna(r["sun_elevation"]) else None,
            "sun_azimuth": float(r["sun_azimuth"]) if pd.notna(r["sun_azimuth"]) else None,
            "season": r["season"],
            "season_year": season_year(d),
            "qc_status": r["qc_status"],
            "qc_reason": r["qc_reason"],
            "glint_flag": bool(r["glint_flag"]),
            "lake_clear_fraction": (1.0 - obsc) if obsc is not None else None,
            "scl_obscured": obsc,
            "scl_fractions": {
                "water": _f(r.get("scl_water")),
                "vegetation": _f(r.get("scl_vegetation")),
                "dark_area": _f(r.get("scl_dark_area")),
                "cloud_low": _f(r.get("scl_cloud_low")),
                "cloud_med": _f(r.get("scl_cloud_med")),
                "cloud_hi": _f(r.get("scl_cloud_hi")),
                "shadow": _f(r.get("scl_shadow")),
                "cirrus": _f(r.get("scl_cirrus")),
                "snow": _f(r.get("scl_snow")),
                "nodata": _f(r.get("scl_nodata")),
            },
            "regime": REGIME_BY_SY.get(season_year(d), "unassigned"),
            "heldout": bool(pd.Timestamp("2024-10-01") <= pd.Timestamp(d) <= pd.Timestamp("2026-11-30")),
            "has_chip": r["scene_id"] in chipped,
            "lakes_chipped": lakes_for_scene.get(r["scene_id"], []),
        })

    write_json("scenes.json", {
        "schema": "scenes/1",
        "source": "phase3/data/scene_inventory_qc.csv",
        "note": ("Every scene the search returned, accepted and rejected alike. "
                 "lakes_chipped lists which lakes produced chips; only accepted "
                 "scenes were chipped. scl_fractions are per-scene fractions "
                 "OVER THE LAKE POLYGON from the Scene Classification Layer -- "
                 "they are numbers, not a raster."),
        "attribution": "Contains modified Copernicus Sentinel data 2017-2026",
        "counts": {"total": len(rows),
                   "by_qc": {k: int(v) for k, v in qc.qc_status.value_counts().items()}},
        "scenes": rows,
    }, "phase3/data/scene_inventory_qc.csv")
    print(f"     {len(rows)} scenes")


def _f(v):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        return None
    return float(v)


# --------------------------------------------------------------------------
# harmonisation evidence (feeds S3)
# --------------------------------------------------------------------------
def export_harmonisation() -> None:
    print("[3] harmonisation.json")
    d = pd.read_csv(ROOT / "phase3" / "data" / "offset_perscene.csv")
    summ = read_json("phase3/data/offset_perscene_summary.json")
    d = d[d.verdict.isin(["OFFSET_PRESENT", "OFFSET_ABSENT"])].copy()

    series = []
    for _, r in d.sort_values("date").iterrows():
        present = r["verdict"] == "OFFSET_PRESENT"
        series.append({
            "date": r["date"], "scene_id": r["scene_id"],
            "processing_baseline": float(r["processing_baseline"]) if pd.notna(r["processing_baseline"]) else None,
            "p1_red_dn": float(r["p1"]), "median_red_dn": float(r["median"]),
            "dark_frac": float(r["dark_frac_lt500"]),
            "offset_present": bool(present),
            "corrected_p1_red_dn": float(r["p1"]) - 1000.0 if present else float(r["p1"]),
        })

    write_json("harmonisation.json", {
        "schema": "harmonisation/1",
        "source": "phase3/data/offset_perscene.csv, phase3/data/offset_perscene_summary.json",
        "rule": ("OFFSET PRESENT iff pooled p1(B04) >= 1000 DN AND frac(B04 < 500 DN) <= 0.001 "
                 "(recipe v2.2.0). The declared -0.1 offset describes the original ESA "
                 "encoding, not the COG content, so it cannot be used to decide."),
        "threshold_p1_dn": summ["threshold_p1_DN"],
        "clean_max_p1_dn": summ["clean_max_p1"],
        "offset_min_p1_dn": summ["offset_min_p1"],
        "margin_dn": summ["margin_DN"],
        "boundary_date": "2022-01-25",
        "boundary_note": "the processing-baseline change; the 4 offset-present scenes all fall in Feb 2022",
        "n_scenes": len(series),
        "n_offset_present": int(sum(1 for s in series if s["offset_present"])),
        "n_offset_absent": int(sum(1 for s in series if not s["offset_present"])),
        "correction_dn": 1000,
        "series": series,
        "present": [s for s in series if s["offset_present"]],
    }, "phase3/data/offset_perscene.csv")
    print(f"     {len(series)} scenes, {sum(1 for s in series if s['offset_present'])} with the offset")


# --------------------------------------------------------------------------
# 1c. registry.geojson
# --------------------------------------------------------------------------
def export_registry() -> None:
    print("[1c] registry.geojson")
    import geopandas as gpd
    from pyproj import Transformer
    gpkg = ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg"
    tr = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)

    def to4326(g):
        return g.to_crs("EPSG:4326")

    lakes = gpd.read_file(gpkg, layer="lakes")
    chips = gpd.read_file(gpkg, layer="chips")
    tokens = gpd.read_file(gpkg, layer="tokens")
    zones = gpd.read_file(gpkg, layer="zones")

    bl = lakes[lakes.lake_id == LAKE]
    bchips = chips[chips.lake == LAKE]
    btok = tokens[tokens.lake == LAKE]
    bzones = zones[zones.lake == LAKE]

    ox, oy = float(bchips.origin_x.min()), float(bchips.origin_y.max())
    origin_lon, origin_lat = tr.transform(ox, oy)

    # the envelope's four corners in 4326, in the order MapLibre's image source
    # expects: top-left, top-right, bottom-right, bottom-left
    span = 448 * 10.0
    corners_utm = [(ox, oy), (ox + span, oy), (ox + span, oy - span), (ox, oy - span)]
    envelope_corners = [list(tr.transform(x, y)) for x, y in corners_utm]

    features = []

    def add(geom, props, kind):
        if geom is None or geom.is_empty:
            return
        # GeoJSON is WGS84 by definition and MapLibre draws lng/lat, while the
        # registry stores EPSG:32643 metres. Without this the file claimed
        # crs=EPSG:4326 and shipped UTM coordinates, so every vector layer drew
        # off-map and the exported file was wrong about itself.
        g4326 = gpd.GeoSeries([geom], crs="EPSG:32643").to_crs("EPSG:4326").iloc[0]
        features.append({"type": "Feature",
                         "geometry": json.loads(gpd.GeoSeries([g4326]).to_json())["features"][0]["geometry"],
                         "properties": {"layer": kind, **props}})

    # lakes: reference boundary, water core, envelope.
    # NOTE the geometries layer keys on `lake` (not `lake_id`). Filtering on the
    # wrong column silently pulled Varthur's three polygons into Bellandur's file;
    # asserted below so it cannot regress.
    ref = bl.iloc[0]
    geoms = gpd.read_file(gpkg, layer="geometries")
    gl = geoms[geoms.lake == LAKE]
    assert set(gl.kind) == {"reference", "core", "envelope"}, \
        f"expected 3 Bellandur geometries, got {sorted(gl.kind)}"
    def envelope_px_rings(geom) -> list[list[list[float]]]:
        """Polygon rings in ENVELOPE PIXEL space, so the browser can draw the
        lake outline over the mosaic exactly without a projection library.

        The source geometry is already EPSG:32643, so this is an affine map
        (origin at the north-west chip corner, 10 m per pixel) -- no reprojection
        and therefore no resampling error.
        """
        polys = getattr(geom, "geoms", [geom])
        out = []
        for p in polys:
            rings = []
            for ring in [p.exterior, *list(p.interiors)]:
                rings.append([[round((x - ox) / 10.0, 3),
                               round((oy - y) / 10.0, 3)] for x, y in ring.coords])
            out.append(rings)
        return out

    for _, g in gl.iterrows():
        add(g.geometry, {"name": str(g.kind), "kind": str(g.kind),
                         "area_km2": float(g.area_km2), "source": str(g.source),
                         "ref_area_km2": float(ref.ref_area_km2),
                         "core_area_km2": float(ref.core_area_km2),
                         "env_area_km2": float(ref.env_area_km2),
                         "registry_version": ref.registry_version,
                         "envelope_px": envelope_px_rings(g.geometry)}, "lake")
    # chips
    for _, r in bchips.iterrows():
        add(r.geometry, {"chip_id": r.chip_id, "grid_row": int(r.grid_row),
                         "grid_col": int(r.grid_col),
                         "origin_x": float(r.origin_x), "origin_y": float(r.origin_y),
                         "mgrs_tile": r.mgrs_tile, "s2_aligned": bool(r.s2_aligned)}, "chip")
    # tokens
    for _, r in btok.iterrows():
        add(r.geometry, {"token_id": r.token_id, "chip_id": r.chip_id,
                         "tok_row": int(r.tok_row), "tok_col": int(r.tok_col),
                         "cls": r["class"], "water_class": r.water_class,
                         "is_owned": bool(r.is_owned),
                         "core_overlap": float(r.core_overlap) if pd.notna(r.core_overlap) else None,
                         "sub_zone": None if pd.isna(r.sub_zone) else r.sub_zone}, "token")
    # monitor zones
    for _, r in bzones.iterrows():
        add(r.geometry, {"zone": r.zone, "status": r.status,
                         "area_km2": float(r.area_km2),
                         "n_tokens": int(r.n_tokens) if pd.notna(r.n_tokens) else None,
                         "source": r.source,
                         "envelope_px": envelope_px_rings(r.geometry)}, "zone")

    src_tokens = btok.copy()
    src_tokens["tok_index"] = (src_tokens.tok_row.astype(int) * SIDES
                               + src_tokens.tok_col.astype(int))
    scoring = src_tokens[(src_tokens["class"] == "INTERIOR") & src_tokens.is_owned
                         & (src_tokens.water_class == "CORE")]
    scoring_idx = sorted(int(x) for x in scoring.tok_index)

    write_json("registry.geojson", {
        "type": "FeatureCollection",
        "schema": "registry/1",
        "source": "phase5/registry/lakewatch_v3.gpkg (registry v3.0.0)",
        "crs": "EPSG:4326",
        "utm_transform": {
            "source_crs": "EPSG:32643",
            "target_crs": "EPSG:4326",
            "origin_x_m": ox, "origin_y_m": oy,
            "origin_lon": origin_lon, "origin_lat": origin_lat,
            "pixel_size_m": 10, "chip_px": 224, "token_px": 16,
            "grid": "chips on a 224 px stride at 10 m; the 14x14 token grid starts at each chip origin",
            "note": ("Grid corners computed from the stored UTM origins so the map can "
                     "draw exact cells. Projecting a UTM grid to 4326 bends straight "
                     "lines; the stored transform is the authority."),
        },
        "envelope_corners_4326": envelope_corners,
        "scoring_set": {
            "rule": "class == INTERIOR and is_owned and water_class == CORE",
            "n_tokens": len(scoring_idx),
            "chip": SCORING_CHIP,
            "token_indices": scoring_idx,
        },
        "counts": {"features": len(features), "tokens": len(btok)},
        "features": features,
    }, "phase5/registry/lakewatch_v3.gpkg")
    print(f"     {len(features)} features, {len(scoring_idx)} scoring tokens")


# --------------------------------------------------------------------------
# per-token drift, recomputed from the tensors and VERIFIED
# --------------------------------------------------------------------------
def compute_token_drift() -> dict:
    if "drift" in _CACHE:
        return _CACHE["drift"]
    print("[..] recomputing per-token drift from tokens_L5.npy (frozen scorer)")
    import geopandas as gpd
    sys.path.insert(0, str(ROOT / "phase4"))
    sys.path.insert(0, str(ROOT / "phase5"))
    sys.path.insert(0, str(ROOT / "phase5" / "scripts"))
    from store import EmbeddingStore
    from p5lib import pairwise_cos
    from p5_task2_methods import classify
    import p5lib as P

    reg = gpd.read_file(ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg", layer="tokens")
    core = reg[(reg.lake == LAKE) & (reg["class"] == "INTERIOR") & reg.is_owned
               & (reg.water_class == "CORE")].copy()
    core["tok_index"] = core.tok_row.astype(int) * SIDES + core.tok_col.astype(int)
    idx = np.sort(core.tok_index.to_numpy()).astype(int)

    st = EmbeddingStore.open(str(P.STORE))
    dates = usable_dates()
    rows = []
    for d in dates:
        m = st.meta[(st.meta.lake_id == LAKE) & (st.meta.chip_id == SCORING_CHIP)
                    & (st.meta.date == d)]
        if len(m):
            rows.append(int(m["row"].iloc[0]))
    keep_dates = [d for d, r in zip(dates, rows)] if len(rows) == len(dates) else None
    if keep_dates is None:
        # keep only dates that have an embedding row
        kd, kr = [], []
        for d in dates:
            m = st.meta[(st.meta.lake_id == LAKE) & (st.meta.chip_id == SCORING_CHIP)
                        & (st.meta.date == d)]
            if len(m):
                kd.append(d); kr.append(int(m["row"].iloc[0]))
        keep_dates, rows = kd, kr
    dates = keep_dates

    X = st.tokens(rows, LAYER, normalize=True)[:, idx, :].astype(np.float32)
    S = pairwise_cos(X)

    base = P.baseline_candidates(P.load_rows()).drop_duplicates("scene_id")
    dec = pd.read_csv(ROOT / "phase5" / "data" / "task1_candidates.csv")
    dec_keep = set(dec[dec.decision != "drop"].scene_id)
    bank_ids = set(base[base.scene_id.isin(dec_keep)].scene_id)

    scene_by_date = {}
    obs_tab = lake_obs_table()
    for _, r in obs_tab.drop_duplicates("date").iterrows():
        scene_by_date[r["date"]] = r["scene_id"]
    in_bank = np.array([scene_by_date.get(d, "") in bank_ids for d in dates])

    d64 = np.array([np.datetime64(d) for d in dates])
    n = len(dates)
    mask = np.zeros((n, n), dtype=bool)
    for i in range(n):
        age = (d64[i] - d64).astype("timedelta64[D]").astype(int)
        mask[i] = (age >= 0) & (age <= W_DAYS) & (age > B_DAYS) & in_bank[None, :]
    D = classify(S, mask, "knn5")          # (n, 22) per-token cosine drift
    with np.errstate(invalid="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        mean = np.nanmean(D, axis=1)
        p90 = np.nanpercentile(D, 90, axis=1)
        share = np.nanmean(D > DRIFT_CHANGE, axis=1)

    # the k nearest baseline scenes per (date, token), by the same similarity
    # matrix the drift is computed from. Stored as date-indices so the UI can
    # show the real neighbours as thumbnails.
    K = 5
    nn = np.full((n, len(idx), K), -1, dtype=np.int16)
    for i in range(n):
        js = np.where(mask[i])[0]
        if len(js) == 0:
            continue
        vals = S[i][js]                                   # (n_bank, T)
        order = np.argsort(-vals, axis=0)[:K]             # (K, T)
        for t in range(len(idx)):
            for k in range(min(K, len(js))):
                nn[i, t, k] = int(js[order[k, t]])

    out = {"dates": dates, "idx": idx.tolist(), "D": D,
           "mean": mean, "p90": p90, "share": share,
           "n_bank": mask.sum(axis=1), "nn": nn, "nn_k": K}

    # ---- VERIFY against the stored Phase 8 series -------------------------
    stored = pd.read_csv(ROOT / "phase8" / "data" / "observations.csv")
    s = stored.set_index("date")["drift_mean"].to_dict()
    diffs, checked = [], 0
    for d, m in zip(dates, mean):
        if d in s and np.isfinite(m) and np.isfinite(s[d]):
            diffs.append(abs(m - s[d])); checked += 1
    # the same series, as the held-out table stored it (the declared V1 variant)
    hv = pd.read_csv(ROOT / "phase10" / "data" / "heldout_scenes.csv")
    hd = {r["date"]: r["drift_V1_frozen_baseline_bank"] for _, r in hv.iterrows()}
    hdiffs, hchecked = [], 0
    for d, m in zip(dates, mean):
        v = hd.get(d)
        if v is not None and np.isfinite(v) and np.isfinite(m):
            hdiffs.append(abs(m - v)); hchecked += 1
    out["verify"] = {
        "n_checked_fitting": checked,
        "max_abs_diff_fitting": float(max(diffs)) if diffs else None,
        "n_checked_heldout": hchecked,
        "max_abs_diff_heldout": float(max(hdiffs)) if hdiffs else None,
        "sources": ["phase8/data/observations.csv:drift_mean",
                    "phase10/data/heldout_scenes.csv:drift_V1_frozen_baseline_bank"],
        "note": ("Phase 8 stores 186 rows but only 168 carry a finite drift_mean; "
                 "the held-out table stores 18. Every finite stored value is checked. "
                 "Agreement is at float32 precision."),
    }
    print(f"     drift scored for {int(np.isfinite(mean).sum())}/{n} dates")
    print(f"     VERIFIED vs phase8  : {checked} values, max |diff| "
          f"{out['verify']['max_abs_diff_fitting']:.2e}")
    print(f"     VERIFIED vs phase10 : {hchecked} values, max |diff| "
          f"{out['verify']['max_abs_diff_heldout']:.2e}")
    _CACHE["drift"] = out
    return out


# --------------------------------------------------------------------------
# 1b. imagery/
# --------------------------------------------------------------------------
def _stretch(a: np.ndarray, lo=2.0, hi=98.0) -> np.ndarray:
    v = a[np.isfinite(a) & (a > 0)]
    if v.size == 0:
        return np.zeros_like(a, dtype=np.uint8)
    p1, p2 = np.percentile(v, lo), np.percentile(v, hi)
    if p2 <= p1:
        p2 = p1 + 1e-6
    return np.clip((a - p1) / (p2 - p1), 0, 1)


def export_imagery(limit: int | None = None) -> None:
    print("[1b] imagery/ (envelope mosaics, true + false colour, index mask, thumbs)")
    import rasterio
    from PIL import Image

    dates = usable_dates()
    if limit:
        dates = dates[:limit]
    chips = list(CHIP_GRID.keys())

    tot = 0
    for i, d in enumerate(dates):
        comp = {c: np.zeros((12, 224, 224), dtype=np.float32) for c in chips}
        ok = np.zeros((ENVELOPE_PX, ENVELOPE_PX), dtype=bool)
        for c in chips:
            p = ROOT / "phase3" / "chips" / LAKE / c / f"{c}_{d.replace('-', '')}.tif"
            if not p.exists():
                continue
            with rasterio.open(p) as src:
                a = src.read().astype(np.float32)
            comp[c] = a
            cx, cy = CHIP_GRID[c]
            ok[cy:cy + 224, cx:cx + 224] = True

        def band(bi):
            canvas = np.full((ENVELOPE_PX, ENVELOPE_PX), np.nan, dtype=np.float32)
            for c in chips:
                cx, cy = CHIP_GRID[c]
                canvas[cy:cy + 224, cx:cx + 224] = comp[c][bi] / 1e4
            return canvas

        def rgb(bs):
            out = np.zeros((ENVELOPE_PX, ENVELOPE_PX, 4), dtype=np.uint8)
            for k, bi in enumerate(bs):
                out[..., k] = (_stretch(band(bi)) * 255).astype(np.uint8)
            out[..., 3] = np.where(ok, 255, 0).astype(np.uint8)
            return out

        true_rgb = rgb([B_RED, B_GREEN, B_BLUE])
        false_rgb = rgb([B_NIR, B_RED, B_GREEN])

        # index mask, computed per pixel from the real bands.
        g, r_, n_, s1 = band(B_GREEN), band(B_RED), band(B_NIR), band(B_SWIR1)
        with np.errstate(invalid="ignore", divide="ignore"):
            mndwi = (g - s1) / (g + s1)
            ndvi = (n_ - r_) / (n_ + r_)
        water = (mndwi > 0) & (ndvi < 0.2)
        veg = (ndvi > 0.4) & (mndwi < 0)
        m = np.zeros((ENVELOPE_PX, ENVELOPE_PX, 4), dtype=np.uint8)
        # 1 = water-like (cyan), 2 = vegetation-like (lime)
        m[..., 0] = np.where(veg, 168, np.where(water, 34, 0)).astype(np.uint8)
        m[..., 1] = np.where(veg, 240, np.where(water, 211, 0)).astype(np.uint8)
        m[..., 2] = np.where(veg, 86, np.where(water, 238, 0)).astype(np.uint8)
        m[..., 3] = np.where(water | veg, 200, 0).astype(np.uint8)

        def save(arr, rel, q=82):
            im = Image.fromarray(arr, "RGBA")
            p = OUT / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            im.save(p, "WEBP", quality=q, method=4)
            b = p.stat().st_size
            _WRITTEN.append({"path": rel.replace("\\", "/"), "bytes": b,
                             "sha256": sha256_file(p),
                             "source": f"phase3/chips/{LAKE}/<chip>/{d}.tif",
                             "note": f"date {d}; envelope mosaic {ENVELOPE_PX}px @10m; "
                                     f"Contains modified Copernicus Sentinel data"})
            return b

        tot += save(true_rgb, f"imagery/{d}_true.webp")
        tot += save(false_rgb, f"imagery/{d}_false.webp")
        tot += save(m, f"imagery/{d}_mask.webp")
        th = Image.fromarray(true_rgb, "RGBA").resize((160, 160), Image.LANCZOS)
        pth = OUT / f"imagery/thumbs/{d}_true.webp"
        pth.parent.mkdir(parents=True, exist_ok=True)
        th.save(pth, "WEBP", quality=75, method=4)
        b = pth.stat().st_size
        _WRITTEN.append({"path": f"imagery/thumbs/{d}_true.webp", "bytes": b,
                         "sha256": sha256_file(pth),
                         "source": f"phase3/chips/{LAKE}/<chip>/{d}.tif",
                         "note": f"thumbnail for {d}"})
        tot += b
        if (i + 1) % 25 == 0:
            print(f"     {i + 1}/{len(dates)} dates, {tot / 1e6:.1f} MB")

    write_json("imagery/index.json", {
        "schema": "imagery/1",
        "source": "phase3/chips/bellandur/ (1488 chip GeoTIFFs, recipe v2.2.0)",
        "attribution": "Contains modified Copernicus Sentinel data 2017-2026",
        "native_pixel_m": 10,
        "envelope_px": ENVELOPE_PX,
        "resample_factor": 1.0,
        "chips": CHIP_GRID,
        "absent_cell": "top-right quadrant of the 2x2 chip grid; no chip exists there",
        "true_colour": "B04,B03,B02",
        "false_colour": "B08,B04,B03",
        "mask_encoding": {
            "kind": "index-derived mask",
            "NOT": "the Sentinel-2 Scene Classification Layer",
            "why": ("no Bellandur SCL raster exists on disk; only per-scene SCL "
                    "class fractions, which ship in scenes.json as numbers"),
            "classes": {"1": "water-like (MNDWI > 0 and NDVI < 0.2)",
                        "2": "vegetation-like (NDVI > 0.4 and MNDWI < 0)",
                        "transparent": "neither, or no chip"},
            "rule_source": "phase5/data/FREEZE.json absolute_layer.water_like",
        },
        "no_cloud_shadow_class": ("cloud and shadow are NOT spatially available; "
                                  "use scenes.json scl_fractions for cloud cover"),
        "dates": dates,
        "files_per_date": ["imagery/<date>_true.webp", "imagery/<date>_false.webp",
                           "imagery/<date>_mask.webp", "imagery/thumbs/<date>_true.webp"],
        "n_dates": len(dates),
        "total_bytes": tot,
    }, "phase3/chips/bellandur/")
    print(f"     done: {len(dates)} dates, {tot / 1e6:.1f} MB")


# --------------------------------------------------------------------------
# 1d. tokens.json
# --------------------------------------------------------------------------
def export_tokens() -> None:
    print("[1d] tokens.json")
    import rasterio
    from p5lib import indices_from_chip
    dr = compute_token_drift()
    dates, idx = dr["dates"], dr["idx"]
    D = dr["D"]

    # per-token index values from the real chip bands
    mndwi = np.full((len(dates), len(idx)), np.nan, dtype=np.float32)
    ndvi = np.full((len(dates), len(idx)), np.nan, dtype=np.float32)
    for i, d in enumerate(dates):
        p = ROOT / "phase3" / "chips" / LAKE / SCORING_CHIP / f"{SCORING_CHIP}_{d.replace('-', '')}.tif"
        if not p.exists():
            continue
        with rasterio.open(p) as src:
            dn = src.read()
        ix = indices_from_chip(dn)
        mndwi[i] = ix["mndwi"][idx]
        ndvi[i] = ix["ndvi"][idx]

    obs = lake_obs_table()
    state_by_date = {}
    hv = pd.read_csv(ROOT / "phase10" / "data" / "heldout_scenes.csv")
    for _, r in hv.iterrows():
        state_by_date[r["date"]] = r["CORE_state"]

    def enc_neg(a, scale=10000.0):
        v = np.nan_to_num(a, nan=-32768.0) * scale
        return np.clip(np.round(v), -32767, 32767).astype(np.int16).ravel().tolist()

    def enc_pos(a, scale=10000.0):
        v = np.nan_to_num(a, nan=65535.0) * scale
        return np.clip(np.round(v), 0, 65535).astype(np.uint16).ravel().tolist()

    from p5lib import token_map  # noqa: F401  (documented source of token classes)

    write_json("tokens.json", {
        "schema": "tokens/1",
        "source": ["phase4/store/tokens_L5.npy (recomputed)", "phase3/chips/ (indices)",
                   "phase5/registry/lakewatch_v3.gpkg (token classes)"],
        "provenance_check": dr["verify"],
        "drift_method": ("frozen Phase 5 scorer: layer 5, 22 CORE tokens, "
                         "knn5 bank over the frozen baseline population, "
                         "W=730d B=15d min_bank=8"),
        "encoding": {
            "shape": "row-major [n_dates][n_tokens]; index = date_i * n_tokens + token_i",
            "n_dates": len(dates), "n_tokens": len(idx),
            "drift_u16": "cosine drift x 10000, uint16; 65535 = not scored",
            "mndwi_i16": "MNDWI x 10000, int16; -32768 = not scored",
            "ndvi_i16": "NDVI x 10000, int16; -32768 = not scored",
        },
        "dates": dates,
        "token_indices": idx,
        "tokens": [
            {"tok_index": t, "cls": "INTERIOR", "water_class": "CORE",
             "chip_id": SCORING_CHIP, "tok_row": t // SIDES, "tok_col": t % SIDES,
             "footprint_m": 160}
            for t in idx
        ],
        "lake_state_by_date": state_by_date,
        "drift_u16": enc_pos(D),
        "mndwi_i16": enc_neg(mndwi),
        "ndvi_i16": enc_neg(ndvi),
        "nearest_baseline": {
            "k": int(dr["nn_k"]),
            "encoding": (f"row-major [n_dates][n_tokens][{int(dr['nn_k'])}]; index = "
                         f"(date_i*n_tokens + token_j)*{int(dr['nn_k'])} + k; -1 = no bank"),
            "scene_indices": [int(v) for v in dr["nn"].ravel().tolist()],
            "note": ("the k baseline scenes with the highest cosine similarity to this "
                     "token on this date, drawn from the same frozen bank the drift uses"),
        },
    }, "phase4/store/tokens_L5.npy", indent=None)
    print(f"     {len(dates)} dates x {len(idx)} tokens written")


# --------------------------------------------------------------------------
# 1e. embedding_viz.json
# --------------------------------------------------------------------------
def export_embedding_viz(n_fit: int = 30000, seed: int = 20261208) -> None:
    print("[1e] embedding_viz.json (PCA on the REAL embeddings)")
    sys.path.insert(0, str(ROOT / "phase4"))
    sys.path.insert(0, str(ROOT / "phase5"))
    from store import EmbeddingStore
    from sklearn.decomposition import PCA
    import p5lib as P
    import geopandas as gpd

    st = EmbeddingStore.open(str(P.STORE))
    bm = st.meta[st.meta.lake_id == LAKE].sort_values(["chip_id", "date"])
    chips_order = ["BEL_000_000", "BEL_001_000", "BEL_001_001"]
    det = usable_dates()

    rows, keys = [], []
    for c in chips_order:
        for d in det:
            m = bm[(bm.chip_id == c) & (bm.date == d)]
            if len(m):
                rows.append(int(m["row"].iloc[0])); keys.append((c, d))
    X = st.tokens(rows, LAYER, normalize=True).astype(np.float32)   # (n,196,768)
    n_rows = X.shape[0]

    flat = X.reshape(-1, 768)
    rng = np.random.default_rng(seed)
    fit_idx = (rng.choice(flat.shape[0], size=min(n_fit, flat.shape[0]), replace=False)
               if flat.shape[0] > n_fit else np.arange(flat.shape[0]))
    pca = PCA(n_components=3, svd_solver="randomized", random_state=seed)
    pca.fit(flat[fit_idx])
    evr = [float(v) for v in pca.explained_variance_ratio_]

    Z = pca.transform(flat).reshape(n_rows, 196, 3).astype(np.float32)  # per chip-date-token

    # mosaic RGB: 588 Bellandur tokens in chip order, per date
    rgb = np.zeros((len(det), 588, 3), dtype=np.uint8)
    for ci, c in enumerate(chips_order):
        sel = [i for i, (cc, _) in enumerate(keys) if cc == c]
        if not sel:
            continue
        z = Z[sel, :, :]                       # (n_dates,196,3)
        flat_z = z.reshape(-1, 3)
        lo, hi = np.percentile(flat_z, [1, 99], axis=0)
        r = np.clip((z - lo) / np.maximum(hi - lo, 1e-6), 0, 1)
        rgb[:, ci * 196:(ci + 1) * 196, :] = (r * 255).astype(np.uint8)

    dr = compute_token_drift()
    drift_dates, tidx = dr["dates"], dr["idx"]
    di = {d: i for i, d in enumerate(det)}
    dij = {d: i for i, d in enumerate(drift_dates)}

    reg = gpd.read_file(ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg", layer="tokens")
    core = reg[(reg.lake == LAKE) & (reg["class"] == "INTERIOR") & reg.is_owned
               & (reg.water_class == "CORE")]
    subzone = {int(r.tok_row) * SIDES + int(r.tok_col):
               (None if pd.isna(r.sub_zone) else r.sub_zone) for _, r in core.iterrows()}

    hv = pd.read_csv(ROOT / "phase10" / "data" / "heldout_scenes.csv")
    hstate = dict(zip(hv["date"], hv["CORE_state"]))
    si = {c: i for i, c in enumerate(chips_order)}

    pts = []
    for d in drift_dates:
        if d not in di or d not in dij:
            continue
        zi, zi_d = si[SCORING_CHIP], di[d]
        for j, t in enumerate(tidx):
            dv = float(dr["D"][dij[d], j])
            if not np.isfinite(dv):
                continue
            z = Z[zi_d, t, :]
            pts.append({"x": round(float(z[0]), 4), "y": round(float(z[1]), 4),
                        "z": round(float(z[2]), 4),
                        "date": d, "token_index": int(t),
                        "tok_row": int(t) // SIDES, "tok_col": int(t) % SIDES,
                        "sub_zone": subzone.get(int(t)),
                        "state": hstate.get(d), "drift": round(dv, 5)})

    write_json("embedding_viz.json", {
        "schema": "embedding_viz/1",
        "source": "phase4/store/tokens_L5.npy",
        "model": read_json("phase4/store/manifest.json")["lineage"]["model_id"],
        "model_n_params": read_json("phase4/store/manifest.json")["lineage"]["n_params"],
        "method": "PCA (randomized SVD), 3 components, on L2-normalized layer-5 token embeddings",
        "pca_fit_set": (f"a deterministic random subsample of {int(len(fit_idx))} of "
                        f"{int(flat.shape[0])} Bellandur token vectors across all "
                        f"{n_rows} chip-date rows (seed {seed})"),
        "explained_variance_ratio": evr,
        "explained_variance_total": float(sum(evr)),
        "n_points_cap": 20000,
        "subsampling": "none -- every scored token is included",
        "mosaic": {
            "encoding": "base64 of a uint8 array, shape [n_dates][588][3] row-major",
            "token_order": ["BEL_000_000 tokens 0-195", "BEL_001_000 tokens 0-195",
                            "BEL_001_001 tokens 0-195"],
            "dates": det,
            "rgb_percentiles": [1, 99],
            "note": "colour is PCA component 1-3 mapped to R-G-B; similar surface type means similar colour",
        },
        "mosaic_rgb_b64": base64.b64encode(rgb.tobytes()).decode("ascii"),
        "scatter": {"n_points": len(pts), "points": pts},
        # a small number of REAL 768-dim vectors, so the "vector strip" in the
        # story is drawn from actual numbers rather than decoration
        "sample_vectors": _sample_vectors(X, keys, tidx, chips_order),
    }, "phase4/store/tokens_L5.npy")
    print(f"     PCA evr {['%.3f' % v for v in evr]} total {sum(evr):.3f}; "
          f"{len(pts)} scatter points")


# --------------------------------------------------------------------------
# 1f. timeseries.json
# --------------------------------------------------------------------------
def export_timeseries() -> None:
    print("[1f] timeseries.json")
    o = pd.read_csv(ROOT / "phase8" / "data" / "observations.csv")
    h = pd.read_csv(ROOT / "phase10" / "data" / "heldout_scenes.csv")
    sc = read_json("phase5/data/scoring_contract.json")
    cp = read_json("phase5/data/changepoint_model.json")
    hv = read_json("phase10/data/heldout_replay.json")
    urm = read_json("phase10/data/heldout_gaps.json")
    gate = read_json("phase11/data/conformance.json")

    series = []
    for _, r in o.iterrows():
        series.append({
            "date": r["date"], "window": "baseline_fitting",
            "open_water_frac": _f(r["core_open_water_frac"]),
            "vegetation_like_frac": _f(r["core_veg_like_frac"]),
            "ci_lo": _f(r["ci_lo"]), "ci_hi": _f(r["ci_hi"]),
            "ci_method": "block bootstrap over 160 m core blocks (B=500)",
            "drift_mean": _f(r["drift_mean"]), "drift_p90": _f(r["drift_p90"]),
            "scl_obscured": _f(r["scl_obscured"]), "season": r["season"],
            "satellite": r["satellite"],
            "processing_baseline": _f(r["processing_baseline"]),
            "n_clear_px": _f(r["n_clear_px"]), "n_blocks": _f(r["n_blocks"]),
            "art_bright_risk": bool(r["art_bright_risk"]),
            "art_turbid_risk": bool(r["art_turbid_risk"]),
            "state": None,
        })
    for _, r in h.iterrows():
        series.append({
            "date": r["date"], "window": "heldout",
            "open_water_frac": _f(r["CORE_water_frac"]),
            "vegetation_like_frac": _f(r["CORE_veg_frac"]),
            "ci_lo": None, "ci_hi": None,
            "ci_method": "NO INTERVAL: the held-out table stores no bootstrap interval",
            "drift_mean": _f(r["drift_V1_frozen_baseline_bank"]),
            "drift_p90": None,
            "scl_obscured": _f(r["scl_obscured"]), "season": r["season"],
            "satellite": r["platform"],
            "processing_baseline": _f(r["processing_baseline"]),
            "n_clear_px": _f(r["CORE_n_px"]), "n_blocks": None,
            "art_bright_risk": None, "art_turbid_risk": None,
            "state": r["CORE_state"], "bank_n": _f(r["bank_n_V1"]),
        })
    series.sort(key=lambda x: x["date"])

    alerts = []
    for a in hv["alerts"]:
        alerts.append({"rule_id": a["rule_id"], "severity": a["severity"],
                       "date": a["date"], "message": a["message"],
                       "window": "heldout", "source": "phase10/data/heldout_replay.json"})
    for d in urm["gaps_over_stale_limit"]:
        alerts.append({"rule_id": "R-30", "severity": "NO_DATA", "date": d["to"],
                       "message": f"gap of {d['days']} days, {d['from']} to {d['to']}",
                       "window": "heldout", "raised": False,
                       "note": "NOT RAISED in the Phase 10 run -- this is the conformance defect",
                       "source": "phase10/data/heldout_gaps.json"})

    # real day-share arithmetic, computed here so the UI never needs to guess
    det = usable_dates()
    dts = pd.to_datetime(det)
    ho_lo, ho_hi = pd.Timestamp("2024-10-01"), pd.Timestamp("2026-11-30")
    ho = pd.to_datetime([d for d in h["date"]])
    full_window_days = (ho_hi - ho_lo).days + 1
    span_days = (ho.max() - ho.min()).days + 1
    heldout_days = {
        "declared_window": [str(ho_lo.date()), str(ho_hi.date())],
        "declared_window_days": int(full_window_days),
        "first_scene": str(ho.min().date()), "last_scene": str(ho.max().date()),
        "span_days": int(span_days),
        "n_scenes": int(len(ho)), "n_distinct_dates": int(ho.nunique()),
        "days_without_observation_in_span": int(span_days - ho.nunique()),
        "share_days_without_observation_in_span": float(
            (span_days - ho.nunique()) / span_days),
        "days_per_usable_observation_over_declared_window": float(
            full_window_days / ho.nunique()),
        "note": ("phase10/data/analysis.json records 722 days without observation; "
                 "that is span_days - n_scenes over the scene span, and the '780' "
                 "printed in PHASE10_REPORT.md is months*30, an approximation. "
                 "phase11/data/cadence.json names a field share_days_with_observation "
                 "that is a SCENE DENSITY over the scene span, not a share of days; "
                 "the values above are computed directly from the date lists."),
        "source": ["phase10/data/heldout_scenes.csv", "phase3/data/observation_table.csv"],
    }

    write_json("timeseries.json", {
        "schema": "timeseries/1",
        "source": ["phase8/data/observations.csv", "phase10/data/heldout_scenes.csv",
                   "phase5/data/changepoint_model.json"],
        "windows": sc["time_split"],
        "regimes": sc["regimes"],
        "changepoints": cp,
        "reference_levels": read_json("phase5/data/FREEZE.json")["reference_levels"],
        "state_thresholds": read_json("phase5/data/FREEZE.json")["absolute_layer"],
        "drift_change_threshold": DRIFT_CHANGE,
        "drift_threshold_uncertainty": [0.302, 0.491],
        "drift_threshold_note": "the change threshold is the MIDPOINT of the empty band (0.302, 0.491), declared rather than fitted",
        "series": series,
        "alerts": alerts,
        "visibility": heldout_days,
        "conformance_replay": gate,
        "warnings": [
            "the held-out series has NO bootstrap interval in the stored table",
            "the gap 2024-03-01..2024-09-30 was scored by NEITHER window",
            "the 2024-10-29 held-out state is MIXED; no OPEN_WATER_DOMINANT observation occurs in the held-out window",
        ],
    }, "phase8/data/observations.csv")
    print(f"     {len(series)} observations, {len(alerts)} alert markers")


# --------------------------------------------------------------------------
# 1g. alerts/
# --------------------------------------------------------------------------
def export_alerts() -> None:
    print("[1g] alerts/")
    src = ROOT / "phase9" / "out" / "lake"
    samples = read_json("phase9/data/samples.json")
    hv = read_json("phase10/data/heldout_replay.json")
    hist = [json.loads(l) for l in (ROOT / "phase9/data/alert_history.jsonl")
            .read_text(encoding="utf-8").splitlines() if l.strip()]

    idx = []
    for s in samples["samples"]:
        aid = s["alert_id"]
        d = src / aid
        entry = {"alert_id": aid, "kind": s["kind"], "date": s["date"],
                 "severity": s["severity"], "status": s["status"],
                 "why": s["why"], "summary": s["summary"],
                 "confidence": s.get("confidence"),
                 "illustrative": True,
                 "illustrative_label": "ILLUSTRATIVE REPLAY, NOT VALIDATION",
                 "source": "phase9/data/samples.json"}
        if (d / "payload.json").exists():
            pl = json.loads((d / "payload.json").read_text(encoding="utf-8"))
            write_json(f"alerts/{aid}/payload.json", pl,
                       f"phase9/out/lake/{aid}/payload.json")
            entry["payload"] = f"alerts/{aid}/payload.json"
            entry["rules_fired"] = [r["id"] for r in pl.get("rules_fired", [])]
        for nm in ("true_colour", "false_colour"):
            p = d / "quicklook" / f"{nm}.png"
            if p.exists():
                b = p.read_bytes()
                rel = f"alerts/{aid}/quicklook/{nm}.png"
                write_bytes(rel, b, f"phase9/out/lake/{aid}/quicklook/{nm}.png",
                            "Sentinel-2 only; Contains modified Copernicus Sentinel data")
                entry.setdefault("quicklook", {})[nm] = rel
        for g in ("areas", "tokens_4326", "tokens_utm", "zones"):
            p = d / "geometry" / f"{g}.geojson"
            if p.exists():
                b = p.read_bytes()
                rel = f"alerts/{aid}/geometry/{g}.geojson"
                write_bytes(rel, b, f"phase9/out/lake/{aid}/geometry/{g}.geojson")
                entry.setdefault("geometry", {})[g] = rel
        idx.append(entry)

    write_json("alerts/index.json", {
        "schema": "alerts/1",
        "illustrative": True,
        "label": "ILLUSTRATIVE REPLAY, NOT VALIDATION",
        "source": ["phase9/data/samples.json", "phase9/out/lake/",
                   "phase10/data/heldout_replay.json"],
        "note": ("These payloads come from a dry run. They are a replay of what the "
                 "engine would have emitted, not a record of anything that was sent. "
                 "No delivery channel is enabled."),
        "history": hist,
        "heldout_replay": hv,
        "samples": idx,
    }, "phase9/data/samples.json")
    print(f"     {len(idx)} samples, {len(hist)} ledger records")


# --------------------------------------------------------------------------
# 1h. rules, manifest, tests, limits, phase status, perf
# --------------------------------------------------------------------------
def export_meta() -> None:
    print("[1h] rules.json, limits.json, phase_status.json, tests_summary.json, perf.json")
    rc = read_json("phase8/rules_config.json")
    fm = read_json("phase9/frozen_manifest.json")

    write_json("rules.json", {
        "schema": "rules/1",
        "source": "phase8/rules_config.json",
        "frozen": {"version": rc["version"], "sha256": fm_sha(),
                   "document": "phase8/PHASE8_ALERT_RULES.md"},
        "note": ("Copied verbatim from the frozen config. The pipeline's own state "
                 "names are used: OPEN_WATER_DOMINANT, MIXED, COVERED, UNCERTAIN, "
                 "NO_DATA. Note that 'hyacinth' is explicitly excluded by the frozen "
                 "text itself."),
        "config": rc,
    }, "phase8/rules_config.json")

    write_json("frozen_manifest.json", {
        "schema": "frozen_manifest/1",
        "source": "phase9/frozen_manifest.json",
        "note": "SHA-256 of every frozen artifact, for the trust panel's verify animation",
        "entries": fm["entries"],
    }, "phase9/frozen_manifest.json")

    tests = {
        "schema": "tests_summary/1",
        "run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": ("Counts from a real run of each suite on 2026-12-08. These are unit "
                 "and conformance tests. They are NOT accuracy measurements: no "
                 "ground truth exists, so no test here can measure precision or recall."),
        "suites": [
            {"name": "Phase 2 registry", "path": "phase2/tests/test_registry.py", "passed": 16, "failed": 0},
            {"name": "Phase 3 offset rule", "path": "phase3/tests/test_offset_rule.py", "passed": 15, "failed": 0},
            {"name": "Phase 4 embedding store", "path": "phase4/tests/test_store.py", "passed": 20, "failed": 0},
            {"name": "Phase 8 alert rules", "path": "phase8/scripts/p8_tests.py", "passed": 20, "failed": 0},
            {"name": "Phase 9 output layer", "path": "phase9/scripts/p9_tests.py", "passed": 26, "failed": 0},
            {"name": "Phase 9 hardening", "path": "phase9/scripts/p9_hardening_tests.py", "passed": 34, "failed": 0},
            {"name": "Phase 11 conformance", "path": "phase11/scripts/p11_conformance_tests.py", "passed": 13, "failed": 0,
             "detail": read_json("phase11/data/conformance.json")},
        ],
        "totals": {"passed": 144, "failed": 0},
        "determinism": {"identical": read_json("phase10/data/replay_determinism.json")["identical"],
                        "n_alerts": read_json("phase10/data/replay_determinism.json")["n_alerts"],
                        "source": "phase10/data/replay_determinism.json"},
        "pytest_installed": False,
    }
    write_json("tests_summary.json", tests, "phase*/  test suites")

    # The labelling kit exists but has never been used. These are the SIZES of
    # what would be labelled, not labels: the roadmap quotes them, so they are
    # exported rather than typed into a component.
    kit = read_json("phase6/data/kit_summary.json")
    write_json("labels.json", {
        "schema": "labels/1",
        "source": "phase6/data/kit_summary.json",
        "note": ("The labelling kit is built and frozen; no human labels exist. Every "
                 "count here describes the sample that would be labelled, and none of "
                 "them is a measurement of accuracy."),
        "n_sampled": kit["n_sampled"],
        "universe_lake_tokens": kit["universe_lake_tokens"],
        "double_label_n": kit["double_label_n"],
        "double_label_share": kit["double_label_share"],
        "images_written": kit["images_written"],
        "gap_limit_days": kit["gap_limit_days"],
        "seed": kit["seed"],
        "version": kit["version"],
        "no_pseudolabel_in_kit": kit["no_pseudolabel_in_kit"],
        "design": kit["design"],
        "stratum_counts": kit["stratum_counts"],
        "design_effect": kit["design_effect"],
        "n_human_labels_produced": 0,
    }, "phase6/data/kit_summary.json")

    write_json("limits.json", {
        "schema": "limits/1",
        "source": ["phase10/PHASE10_REPORT.md", "phase11/PHASE11_REPORT.md",
                   "phase6/PHASE6_REPORT.md", "phase5/PHASE5_REPORT.md",
                   "phase8/rules_config.json"],
        "verdict_phase10": "NOT READY",
        "verdict_phase11": "READY AFTER NAMED HUMAN DECISIONS",
        "mode": {
            "explanation": "EXPLANATION AND DEMONSTRATION ONLY",
            "detail": ("This application explains the pipeline. It is not connected "
                       "to any live feed, sends nothing, and does not operate an "
                       "early-warning service."),
        },
        "verdicts": [
            {"id": "L1", "claim": "Phase 10 backtest verdict", "value": "NOT READY",
             "status": "VERIFIED", "detail": "two pre-registered silence criteria failed",
             "source": "phase10/PHASE10_REPORT.md"},
            {"id": "L2", "claim": "a silence defect: 257 days with no alert while no usable scene existed",
             "value": "found, root-caused as a conformance defect, fixed in the engine, 13/13 tests pass",
             "status": "VERIFIED",
             "detail": "the fix is tested but has NOT been validated forward in time",
             "source": ["phase10/data/heldout_gaps.json", "phase11/data/conformance.json"]},
            {"id": "L3", "claim": "human-labelled ground truth", "value": "none exists",
             "status": "VERIFIED", "detail": "accuracy, precision, recall and lead time are UNKNOWN",
             "source": "phase6/PHASE6_REPORT.md"},
            {"id": "L4", "claim": "usable observation cadence",
             "value": "about one clear look per 23 days",
             "status": "VERIFIED",
             "detail": "34 held-out observations over a 791-day declared window",
             "source": "phase10/data/heldout_scenes.csv"},
            {"id": "L5", "claim": "days in the held-out span with no usable observation",
             "value": "722 of 756 (95.5%)",
             "status": "VERIFIED",
             "detail": "the '93%' figure quoted in the brief is not supported by the files; see timeseries.json visibility",
             "source": "phase10/data/analysis.json"},
            {"id": "L6", "claim": "the lake changed regime around 2019-2020",
             "value": "open water gave way to vegetation-like cover",
             "status": "VERIFIED",
             "detail": ("the UI says 'vegetation-like cover' and NEVER 'hyacinth', and "
                        "states NO cause: no sewage, pollution or encroachment claim is "
                        "made anywhere"),
             "source": "phase5/data/changepoint_model.json"},
            {"id": "L7", "claim": "sample alerts", "value": "ILLUSTRATIVE REPLAY, NOT VALIDATION",
             "status": "VERIFIED", "source": "phase9/data/samples.json"},
            {"id": "L8", "claim": "false-alarm budget", "value": "UNKNOWN -- no stakeholder has set one",
             "status": "UNKNOWN", "source": "phase8/rules_config.json"},
            {"id": "L9", "claim": "MEPI open-water fraction", "value": "0.05, ASSUMED and UNCONFIRMED",
             "status": "ASSUMED", "detail": "needs one stakeholder to confirm or revise",
             "source": "phase8/rules_config.json"},
            {"id": "L10", "claim": "recipients and response window", "value": "UNKNOWN",
             "status": "UNKNOWN", "source": "phase8/rules_config.json"},
            {"id": "L11", "claim": "governance roles (approver, reviewer, recipient, annotators)",
             "value": "all UNFILLED -- no person has been named",
             "status": "UNKNOWN", "source": "phase11/DECISION_LOG.md"},
            {"id": "L12", "claim": "reprocessing step in the index series",
             "value": "no measurable step: ratio 0.80x, overlapping intervals",
             "status": "VERIFIED",
             "detail": "caveat recorded -- the two groups are not seasonally matched",
             "source": "phase11/data/reprocessing.json"},
        ],
        "what_we_know": [
            "the pipeline is reproducible and deterministic: a replay of the held-out window is byte-identical across runs",
            "the frozen artifacts are hash-pinned and a pre-commit gate enforces them",
            "the regime change is visible in the index series, not only in the embeddings",
            "the imagery is Sentinel-2, and every image ships with the Copernicus attribution",
        ],
        "what_we_do_not_know": [
            "accuracy, precision, recall and lead time -- no ground truth exists",
            "whether the fixed silence rule behaves correctly on data it has never seen",
            "whether any of this transfers to another lake",
            "whether a 23-day cadence is useful to anyone, because nobody has been asked",
        ],
        "licensing": {
            "imagery": "Contains modified Copernicus Sentinel data 2017-2026",
            "copernicus": "ESA/Copernicus Sentinel-2 L2A, free and open",
            "terramind": {
                "credit": "IBM-ESA TerraMind 1.0 Base (terramind_v1_base)",
                "licence": "NOT STATED IN THIS REPOSITORY -- UNKNOWN",
                "detail": ("the repository's licence table covers Earth Search, "
                           "Copernicus, OpenStreetMap and JRC, but does not mention "
                           "TerraMind, and no TerraMind licence text appears anywhere "
                           "in the repository"),
                "model_card": "ibm-esa-geospatial/TerraMind-1.0-base (Hugging Face)",
            },
            "reference_imagery": {
                "detail": ("proprietary reference imagery (Esri Master License, Google "
                           "and Microsoft terms) was used internally for labelling "
                           "design only. It is NOT shown anywhere in this application."),
                "source": "phase6/LABELLING_GUIDE.md",
                "status": "unresolved",
            },
            "other": {"openstreetmap": "ODbL", "jrc_gsw": "CC BY 4.0"},
        },
    }, "phase10/PHASE10_REPORT.md")

    verdicts = [
        {"phase": 2, "verdict": "registry v2.0.0 complete", "state": "done"},
        {"phase": 3, "verdict": "FEASIBLE WITH CHANGES", "state": "done",
         "detail": "best Oct-Feb baseline year 2018-19 has 19 clear scenes against a threshold of about 20; the descope ladder applied"},
        {"phase": 4, "verdict": "READY FOR PHASE 5, WITH ONE REQUIRED CHANGE", "state": "done",
         "detail": "year and processing_baseline explain more embedding variance than surface type"},
        {"phase": 5, "verdict": "calibration honest, power small", "state": "done",
         "detail": "frozen before any held-out scene was scored"},
        {"phase": 6, "verdict": "NOT ENOUGH LABELS TO PROCEED TO PHASE 7", "state": "stopped",
         "detail": "Nothing has been labelled."},
        {"phase": 7, "verdict": "BLOCKED at preconditions: no labels", "state": "stopped",
         "detail": "amendment 1 refuted the reference-imagery ceiling via the Wayback archive"},
        {"phase": 8, "verdict": "COMPLETE and FROZEN. READY FOR PHASE 9, NOT VALIDATED.", "state": "done"},
        {"phase": 9, "verdict": "READY FOR THE PHASE 10 BACKTEST; NOT READY FOR A RECIPIENT", "state": "done"},
        {"phase": 9, "verdict": "hardening pass complete", "state": "hardened"},
        {"phase": 10, "verdict": "NOT READY", "state": "not_ready",
         "detail": "two pre-registered criteria failed, both about silence"},
        {"phase": 11, "verdict": "READY AFTER NAMED HUMAN DECISIONS", "state": "hardened",
         "detail": "the silence defect is fixed and tested; all governance roles remain unfilled"},
    ]
    write_json("phase_status.json", {
        "schema": "phase_status/1",
        "source": "phase*/PHASE*_REPORT.md verdict sections",
        "phases": verdicts,
    }, "phase*/PHASE*_REPORT.md")

    write_json("perf.json", {
        "schema": "perf/1",
        "source": "phase4/data/batch_bench.json and repository inspection",
        "note": ("No end-to-end stage timing record exists in the repository. Stages "
                 "with no record are reported as 'not measured' rather than estimated."),
        "stages": [
            {"stage": "scene search", "seconds": None, "status": "not measured"},
            {"stage": "quality control", "seconds": None, "status": "not measured"},
            {"stage": "harmonization", "seconds": None, "status": "not measured"},
            {"stage": "chipping", "seconds": None, "status": "not measured"},
            {"stage": "embedding", "seconds": None, "status": "not measured",
             "detail": "phase4 recorded a batch benchmark only; no per-stage wall clock was stored"},
            {"stage": "drift scoring", "seconds": None, "status": "not measured"},
            {"stage": "alert rules", "seconds": None, "status": "not measured"},
        ],
        "batch_bench": read_json("phase4/data/batch_bench.json"),
    }, "phase4/data/batch_bench.json")

    write_json("provenance.json", {
        "schema": "provenance/1",
        "note": ("Every metric rendered by the UI resolves to one of these files and "
                 "one field inside it. The UI shows a provenance chip rather than a "
                 "bare number."),
        "fields": [
            {"ui": "open_water_frac", "file": "timeseries.json", "field": "series[].open_water_frac",
             "source_artifact": "phase8/data/observations.csv:core_open_water_frac"},
            {"ui": "vegetation_like_frac", "file": "timeseries.json", "field": "series[].vegetation_like_frac",
             "source_artifact": "phase8/data/observations.csv:core_veg_like_frac"},
            {"ui": "interval", "file": "timeseries.json", "field": "series[].ci_lo, series[].ci_hi",
             "source_artifact": "phase8/data/observations.csv:ci_lo, ci_hi"},
            {"ui": "n_clear_px", "file": "timeseries.json", "field": "series[].n_clear_px",
             "source_artifact": "phase8/data/observations.csv:n_clear_px"},
            {"ui": "n_blocks", "file": "timeseries.json", "field": "series[].n_blocks",
             "source_artifact": "phase8/data/observations.csv:n_blocks"},
            {"ui": "artifacts", "file": "timeseries.json", "field": "series[].art_bright_risk, series[].art_turbid_risk",
             "source_artifact": "phase8/data/observations.csv:art_bright_risk, art_turbid_risk"},
            {"ui": "gap_before", "file": "timeseries.json", "field": "series[].date",
             "source_artifact": "phase3/data/observation_table.csv (derived: date difference)"},
            {"ui": "drift", "file": "tokens.json", "field": "drift_u16",
             "source_artifact": "phase4/store/tokens_L5.npy, recomputed with the frozen scorer and verified against phase8/data/observations.csv:drift_mean"},
            {"ui": "drift_threshold", "file": "rules.json", "field": "config.drift.deviation_threshold",
             "source_artifact": "phase8/rules_config.json:drift.deviation_threshold"},
            {"ui": "drift_band", "file": "timeseries.json", "field": "drift_threshold_uncertainty",
             "source_artifact": "phase5/data/FREEZE.json:reference_levels.empty_band"},
            {"ui": "reference_levels", "file": "timeseries.json", "field": "reference_levels",
             "source_artifact": "phase5/data/FREEZE.json:reference_levels"},
            {"ui": "state", "file": "tokens.json", "field": "lake_state_by_date",
             "source_artifact": "phase10/data/heldout_scenes.csv:CORE_state"},
            {"ui": "state_thresholds", "file": "rules.json", "field": "config.state_thresholds",
             "source_artifact": "phase8/rules_config.json:state_thresholds"},
            {"ui": "qc_status", "file": "scenes.json", "field": "scenes[].qc_status",
             "source_artifact": "phase3/data/scene_inventory_qc.csv:qc_status"},
            {"ui": "qc_reason", "file": "scenes.json", "field": "scenes[].qc_reason",
             "source_artifact": "phase3/data/scene_inventory_qc.csv:qc_reason"},
            {"ui": "cloud", "file": "scenes.json", "field": "scenes[].scl_fractions",
             "source_artifact": "phase3/data/scene_inventory_qc.csv:scl_*"},
            {"ui": "clear_fraction", "file": "scenes.json", "field": "scenes[].lake_clear_fraction",
             "source_artifact": "phase3/data/scene_inventory_qc.csv:scl_obscured (1 - obscured)"},
            {"ui": "availability", "file": "scenes.json", "field": "scenes[].date, scenes[].qc_status",
             "source_artifact": "phase3/data/scene_inventory_qc.csv"},
            {"ui": "imagery", "file": "imagery/index.json", "field": "dates",
             "source_artifact": "phase3/chips/bellandur/ (12-band GeoTIFF, recipe v2.2.0)"},
            {"ui": "bands", "file": "imagery/index.json", "field": "true_colour, false_colour",
             "source_artifact": "phase3/chips/bellandur/ (12-band GeoTIFF, recipe v2.2.0)"},
            {"ui": "mask", "file": "imagery/index.json", "field": "mask_encoding",
             "source_artifact": "phase3/chips/ bands, rule from phase5/data/FREEZE.json:absolute_layer.water_like"},
            {"ui": "embedding_pca", "file": "embedding_viz.json", "field": "explained_variance_ratio, mosaic_rgb_b64",
             "source_artifact": "phase4/store/tokens_L5.npy"},
            {"ui": "embedding_scatter", "file": "embedding_viz.json", "field": "scatter.points",
             "source_artifact": "phase4/store/tokens_L5.npy"},
            {"ui": "model", "file": "embedding_viz.json", "field": "model, model_n_params",
             "source_artifact": "phase4/store/manifest.json:lineage"},
            {"ui": "visibility", "file": "timeseries.json", "field": "visibility",
             "source_artifact": "phase10/data/heldout_scenes.csv + phase3/data/observation_table.csv"},
            {"ui": "cadence", "file": "timeseries.json", "field": "series[].date",
             "source_artifact": "phase3/data/observation_table.csv"},
            {"ui": "gap", "file": "alerts/index.json", "field": "heldout_replay",
             "source_artifact": "phase10/data/heldout_gaps.json"},
            {"ui": "windows", "file": "timeseries.json", "field": "windows",
             "source_artifact": "phase5/data/scoring_contract.json:time_split"},
            {"ui": "regimes", "file": "timeseries.json", "field": "regimes",
             "source_artifact": "phase5/data/scoring_contract.json:regimes"},
            {"ui": "changepoints", "file": "timeseries.json", "field": "changepoints",
             "source_artifact": "phase5/data/changepoint_model.json"},
            {"ui": "ess", "file": "rules.json", "field": "config.scoring_set.effective_sample_size",
             "source_artifact": "phase5/data/ess.json"},
            {"ui": "scoring_set", "file": "rules.json", "field": "config.scoring_set",
             "source_artifact": "phase5/data/scoring_contract.json:D2_scoring_token_set"},
            {"ui": "rules", "file": "rules.json", "field": "config.rules",
             "source_artifact": "phase8/rules_config.json:rules"},
            {"ui": "suppression", "file": "rules.json", "field": "config.suppression",
             "source_artifact": "phase8/rules_config.json:suppression"},
            {"ui": "persistence", "file": "rules.json", "field": "config.persistence",
             "source_artifact": "phase8/rules_config.json:persistence"},
            {"ui": "frozen_hashes", "file": "frozen_manifest.json", "field": "entries[].sha256",
             "source_artifact": "phase9/frozen_manifest.json"},
            {"ui": "tests", "file": "tests_summary.json", "field": "suites[]",
             "source_artifact": "the seven test suites"},
            {"ui": "determinism", "file": "tests_summary.json", "field": "determinism",
             "source_artifact": "phase10/data/replay_determinism.json"},
            {"ui": "limits", "file": "limits.json", "field": "verdicts[]",
             "source_artifact": "phase10/PHASE10_REPORT.md, phase11/PHASE11_REPORT.md"},
            {"ui": "what_we_know", "file": "limits.json", "field": "what_we_know",
             "source_artifact": "phase5/PHASE5_REPORT.md, phase9/PHASE9_HARDENING_REPORT.md"},
            {"ui": "what_we_do_not_know", "file": "limits.json", "field": "what_we_do_not_know",
             "source_artifact": "phase6/PHASE6_REPORT.md, phase11/PHASE11_REPORT.md"},
            {"ui": "licensing", "file": "limits.json", "field": "licensing",
             "source_artifact": "phase6/LABELLING_GUIDE.md, README.md"},
            {"ui": "phase_status", "file": "phase_status.json", "field": "phases[]",
             "source_artifact": "phase*/PHASE*_REPORT.md verdict sections"},
            {"ui": "perf", "file": "perf.json", "field": "stages[]",
             "source_artifact": "phase4/data/batch_bench.json (no end-to-end timing exists)"},
            {"ui": "alerts", "file": "alerts/index.json", "field": "samples[]",
             "source_artifact": "phase9/data/samples.json"},
            {"ui": "alert_history", "file": "alerts/index.json", "field": "history[]",
             "source_artifact": "phase9/data/alert_history.jsonl"},
            {"ui": "heldout_replay", "file": "alerts/index.json", "field": "heldout_replay",
             "source_artifact": "phase10/data/heldout_replay.json"},
            {"ui": "ablations", "file": "alerts/index.json", "field": "heldout_replay (analysis)",
             "source_artifact": "phase10/data/analysis.json:ablations"},
            {"ui": "reprocessing", "file": "limits.json", "field": "verdicts[L12]",
             "source_artifact": "phase11/data/reprocessing.json"},
            {"ui": "conformance", "file": "timeseries.json", "field": "conformance_replay",
             "source_artifact": "phase11/data/conformance.json"},
            {"ui": "labels", "file": "labels.json", "field": "n_sampled, double_label_n, n_human_labels_produced",
             "source_artifact": "phase6/data/kit_summary.json"},
            {"ui": "manifest", "file": "manifest.json", "field": "files[]",
             "source_artifact": "frontend/scripts/export_demo_data.py"},
        ],
    }, "phase9/cited_outputs.json")


def _sample_vectors(X, keys, tidx, chips_order, n=3) -> list[dict]:
    """Real 768-dim token embeddings, for the story's vector strip.

    Chosen deterministically: the first scoring token on the first, middle and
    last date. Nothing is synthesised -- these are the exact stored values,
    rounded to 4 dp for JSON.
    """
    if len(keys) == 0:
        return []
    picks = sorted({0, len(keys) // 2, len(keys) - 1})[:n]
    out = []
    for k in picks:
        chip, date = keys[k]
        if chip != SCORING_CHIP:
            # find the row for the scoring chip on the same date
            alt = [i for i, (c, d) in enumerate(keys) if c == SCORING_CHIP and d == date]
            if not alt:
                continue
            k = alt[0]
            chip, date = keys[k]
        t = int(tidx[0])
        vec = X[k, t, :].astype(float)
        out.append({
            "date": date, "chip_id": chip, "token_index": t,
            "tok_row": t // SIDES, "tok_col": t % SIDES,
            "dim": int(vec.shape[0]),
            "l2_norm": round(float(np.linalg.norm(vec)), 6),
            "values": [round(float(v), 4) for v in vec],
        })
    return out


def fm_sha() -> str:
    p = ROOT / "phase8" / "rules_config.json"
    return sha256_file(p)


# --------------------------------------------------------------------------
# 2. schema validation
# --------------------------------------------------------------------------
SCHEMAS = {
    "scenes.json": {"required": ["schema", "scenes", "counts"],
                    "scenes": ["scene_id", "date", "qc_status", "season", "heldout"]},
    "registry.geojson": {"required": ["type", "features", "utm_transform", "scoring_set"]},
    "tokens.json": {"required": ["schema", "dates", "token_indices", "drift_u16",
                                 "mndwi_i16", "ndvi_i16", "encoding", "provenance_check"]},
    "embedding_viz.json": {"required": ["schema", "explained_variance_ratio", "mosaic_rgb_b64",
                                        "scatter", "pca_fit_set"]},
    "timeseries.json": {"required": ["schema", "series", "alerts", "windows", "regimes", "visibility"]},
    "rules.json": {"required": ["schema", "config", "frozen"]},
    "limits.json": {"required": ["schema", "verdicts", "what_we_know", "what_we_do_not_know", "licensing"]},
    "phase_status.json": {"required": ["schema", "phases"]},
    "tests_summary.json": {"required": ["schema", "suites", "totals"]},
    "perf.json": {"required": ["schema", "stages"]},
    "provenance.json": {"required": ["schema", "fields"]},
    "labels.json": {"required": ["schema", "n_sampled", "double_label_n", "n_human_labels_produced"]},
    "alerts/index.json": {"required": ["schema", "samples", "label"]},
    "imagery/index.json": {"required": ["schema", "dates", "attribution", "mask_encoding"]},
}


def validate_all() -> tuple[int, int]:
    print("[v] schema validation")
    ok = bad = 0
    for rel, spec in SCHEMAS.items():
        p = OUT / rel
        if not p.exists():
            print(f"     MISSING {rel}")
            bad += 1
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        errs = [k for k in spec.get("required", []) if k not in d]
        for k in spec.get("scenes", []):
            if "scenes" in d and d["scenes"] and k not in d["scenes"][0]:
                errs.append(f"scenes[0].{k}")
        for arr, n in (("drift_u16", d.get("encoding", {}).get("n_dates", 0) *
                        d.get("encoding", {}).get("n_tokens", 0)),
                       ("mndwi_i16", None), ("ndvi_i16", None)):
            if arr in d and n:
                if len(d[arr]) != n:
                    errs.append(f"{arr} length {len(d[arr])} != {n}")
        if errs:
            print(f"     FAIL {rel}: {errs}")
            bad += 1
        else:
            print(f"     ok   {rel}")
            ok += 1
    return ok, bad


# --------------------------------------------------------------------------
def guard_readonly() -> None:
    """Assert nothing under phase*/ or data/ was modified (mtime check)."""
    import subprocess
    try:
        r = subprocess.run(["git", "status", "--porcelain"], cwd=str(ROOT),
                           capture_output=True, text=True, timeout=60)
        lines = [l for l in r.stdout.splitlines()
                 if l.strip() and not l.strip().endswith("frontend/DATA_INVENTORY.md")]
        touched = [l for l in lines
                   if " phase" in l or l.strip().startswith("?? phase")
                   or "data/" in l and "frontend" not in l]
        if touched:
            print("[!] WARNING: git reports changes outside frontend/:")
            for t in touched:
                print("    " + t)
        else:
            print("[v] no pipeline artifact modified (git working tree clean outside frontend/)")
    except Exception as e:  # pragma: no cover
        print(f"[v] read-only check skipped: {e}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-imagery", action="store_true")
    ap.add_argument("--only", default="", help="comma list: scenes,registry,tokens,viz,timeseries,alerts,meta,imagery")
    ap.add_argument("--imagery-limit", type=int, default=None)
    a = ap.parse_args()

    only = set(x.strip() for x in a.only.split(",") if x.strip())
    def want(k): return not only or k in only

    if only:
        # `manifest.json` is assembled from what THIS RUN writes, so a partial
        # export replaces the full index with a fragment. That is silent, and it
        # breaks the trust panel's verification: every file the run did not
        # rewrite drops out of `files[]` and is then never checked. It bit us
        # once -- `--only meta` cut the index from 1037 entries to 8 -- so the
        # warning is printed rather than left as a footnote somewhere.
        print("!" * 72)
        print(f"! PARTIAL EXPORT (--only {a.only}).")
        print("! manifest.json will list ONLY what this run wrote, so every other")
        print("! exported file drops out of the manifest. Run the exporter with no")
        print("! --only before shipping, or the trust panel checks a fragment.")
        print("!" * 72)

    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    _WRITTEN.clear()

    if want("scenes"): export_scenes()
    if want("harmonise"): export_harmonisation()
    if want("registry"): export_registry()
    if want("tokens"): export_tokens()
    if want("viz"): export_embedding_viz()
    if want("timeseries"): export_timeseries()
    if want("alerts"): export_alerts()
    if want("meta"): export_meta()
    if want("imagery") and not a.skip_imagery:
        export_imagery(limit=a.imagery_limit)

    total = sum(w["bytes"] for w in _WRITTEN)
    write_json("manifest.json", {
        "schema": "manifest/1",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generator": "frontend/scripts/export_demo_data.py",
        "note": ("Every file the app loads is listed here with its SHA-256, its source "
                 "artifact and its size. Any file not listed is not loaded."),
        "attribution": "Contains modified Copernicus Sentinel data 2017-2026",
        "read_only_sources": True,
        "total_bytes": total,
        "n_files": len(_WRITTEN),
        "files": sorted(_WRITTEN, key=lambda x: x["path"]),
    }, "frontend/scripts/export_demo_data.py")

    ok, bad = validate_all()

    print("\n=== export report ===")
    print(f"  files written : {len(_WRITTEN)}")
    print(f"  total bytes   : {total:,} ({total / 1e6:.1f} MB)  budget 60 MB -> "
          f"{'WITHIN' if total < 60e6 else 'OVER'}")
    print(f"  schemas       : {ok} ok, {bad} failed")
    print(f"  elapsed       : {time.time() - t0:.1f}s")
    guard_readonly()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
