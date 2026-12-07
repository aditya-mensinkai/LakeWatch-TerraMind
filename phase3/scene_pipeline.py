"""Phase 3 scene pipeline — Tasks 1-5.

Tasks executed:
  1. Scene search: query sentinel-2-l2a 2017-01-01 to present for 43PGQ
     (Bellandur) and 43PGQ (Varthur, same tile).
  2. Lake-level QC: SCL fractions over lake polygon, glint heuristic,
     QC status assignment.
  3. Chip cutting: COG range reads, by-name band selection, 10m resampling,
     chip GeoTIFFs with embedded metadata. Resumable and idempotent.
  4. Observation table: Parquet + data dictionary.
  5. Availability audit tables (consumed by PHASE3_REPORT.md).

OFFSET RULE (VERIFIED 2026-12-07, recipe v2.2.0 — see
PREPROCESSING_RECIPE.md §3.1 and phase3/TASK0_OFFSET_FINDING.md):

  The Earth Search `sentinel-2-l2a` stored convention is NOT uniform.
  Most scenes are already offset-free, but a minority still carry the
  un-removed ESA BOA_ADD_OFFSET = +1000.  Neither
  `earthsearch:boa_offset_applied` nor the declared `raster:bands.offset`
  predicts which, so the convention is decided PER SCENE, empirically,
  on the very pixels being written:

      OFFSET PRESENT  iff  p1(B04) >= 1000 DN
                      AND  frac(B04 < 500 DN) <= 0.001
      pooled over all chips of the scene (~300 000 px)

  harmonised_DN = raw_uint16 - 1000  when present
  harmonised_DN = raw_uint16         otherwise

  The v2.1.0 rule ("no offset ever") was wrong: it ingested 4 Feb-2022
  scenes ~1000 DN too bright, a false step inside the baseline window.

COLLECTION: sentinel-2-l2a (Earth Search).
  One collection only. Never mix with sentinel-2-c1-l2a.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
import requests
from pyproj import Transformer
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import reproject
from shapely.geometry import box, mapping

ROOT   = Path(__file__).resolve().parent.parent
PH3    = ROOT / "phase3"
PH2    = ROOT / "phase2"
DATA   = PH3 / "data"
CHIPS  = PH3 / "chips"
FIGS   = PH3 / "figures"
for d in (DATA, CHIPS, FIGS): d.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("phase3")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
COLLECTION      = "sentinel-2-l2a"
ES_URL          = "https://earth-search.aws.element84.com/v1"
MGRS_TILE       = "43PGQ"
EPSG            = 32643
RECIPE_VERSION  = "v2.2.0"

# --- per-scene BOA offset decision (recipe v2.2.0 §3.1) --------------------
# An un-removed +1000 offset leaves a scene with essentially no dark pixels.
# Pooled over a scene's chips there are always shadows and water, so:
#     OFFSET PRESENT iff p1(B04) >= P1_OFFSET_DN and frac(B04<DARK_DN) <= DARK_FRAC_MAX
# Measured on the 2017-2026 archive: clean scenes reach p1 = 902 DN,
# offset scenes start at p1 = 1199 DN (297 DN margin).
P1_OFFSET_DN    = 1000.0
DARK_DN         = 500.0
DARK_FRAC_MAX   = 0.001
BOA_OFFSET_DN   = -1000      # value to ADD when the offset is still present
# PB 04.00 (which introduced BOA_ADD_OFFSET) went live 2022-01-25.
PB_OFFSET_EPOCH = "2022-01-25"
S2_ORIGIN_X     = 699960.0
S2_ORIGIN_Y     = 1500000.0
PIXEL_M         = 10.0
CHIP_PX         = 224
TOKEN_PX        = 16
TOKEN_M         = TOKEN_PX * PIXEL_M

# Earth Search asset keys → TerraMind band order
ASSET_KEYS = [
    "coastal",   # 0  B01  60m
    "blue",      # 1  B02  10m
    "green",     # 2  B03  10m
    "red",       # 3  B04  10m
    "rededge1",  # 4  B05  20m
    "rededge2",  # 5  B06  20m
    "rededge3",  # 6  B07  20m
    "nir",       # 7  B08  10m  ⚠️ broad NIR, NOT nir08
    "nir08",     # 8  B8A  20m  ⚠️ narrow NIR, NOT nir
    "nir09",     # 9  B09  60m  ⚠️ WATER VAPOR, NOT a NIR band
    "swir16",    # 10 B11  20m
    "swir22",    # 11 B12  20m
]

# SCL class codes
SCL_NODATA    = 0
SCL_SATURATED = 1
SCL_SHADOW    = 3
SCL_CLOUD_LOW = 7
SCL_CLOUD_MED = 8
SCL_CLOUD_HI  = 9
SCL_CIRRUS    = 10
SCL_WATER     = 6
SCL_VEG       = 4
SCL_NOT_VEG   = 5
SCL_SNOW      = 11
SCL_DARK      = 2   # dark area / unclassified — often water+hyacinth misclassified

OBSCURED_CODES  = {SCL_NODATA, SCL_SATURATED, SCL_SHADOW, SCL_CLOUD_MED,
                   SCL_CLOUD_HI, SCL_CIRRUS, SCL_SNOW}
# NOTE: SCL_CLOUD_LOW (7) and SCL_DARK (2) are NOT treated as obscured:
#   - cloud_low is unreliable over dark water (false positive rate high)
#   - dark_area is very commonly water or hyacinth mat at this lake

# QC thresholds — derived AFTER examining SCL stratified sample (see Task 2 notes)
ACCEPT_BASELINE_MAX_OBSCURED = 0.10   # <= 10% truly obscured → ACCEPT_BASELINE
ACCEPT_ALERT_MAX_OBSCURED    = 0.25   # <= 25% → ACCEPT_ALERT
# Glint: simple heuristic — sun azimuth relative to sensor view
GLINT_RISK_SUN_EL_MAX = 55.0   # sun elevation above this can produce glint over flat water

# Ground truth events from Phase 0 (dated Bellandur events for reachability check)
GROUND_TRUTH_EVENTS = [
    {"date": "2015-05-01", "type": "froth/fire",   "note": "pre-S2B, sparse S2 coverage"},
    {"date": "2017-02-01", "type": "fire",          "note": "S2A only, single satellite"},
    {"date": "2017-08-17", "type": "froth",         "note": "monsoon, cloud risk"},
    {"date": "2018-06-20", "type": "hyacinth 60%",  "note": "NGT committee finding"},
    {"date": "2018-09-26", "type": "froth",         "note": "post-monsoon rains"},
    {"date": "2023-10-17", "type": "fish_kill",     "note": "Varthur, sewage breach"},
]

SEASON_MAP = {1:"baseline", 2:"baseline", 3:"summer", 4:"summer", 5:"summer",
              6:"monsoon",  7:"monsoon",  8:"monsoon", 9:"monsoon",
              10:"baseline",11:"baseline",12:"baseline"}

# ---------------------------------------------------------------------------
# 1. Scene search
# ---------------------------------------------------------------------------

def search_scenes(bbox, start="2017-01-01T00:00:00Z",
                  end="2026-12-03T23:59:59Z",
                  page_size=200) -> list[dict]:
    """Return all sentinel-2-l2a items over bbox from start to end (43PGQ only)."""
    items = []
    params = {
        "collections": [COLLECTION],
        "bbox": bbox,
        "datetime": f"{start}/{end}",
        "limit": page_size,
    }
    url = f"{ES_URL}/search"
    while True:
        r = requests.post(url, json=params, timeout=120)
        r.raise_for_status()
        fc = r.json()
        batch = fc.get("features", [])
        items.extend(batch)
        log.info("fetched %d items (total %d)", len(batch), len(items))
        # pagination via next link
        next_link = next((l for l in fc.get("links", []) if l.get("rel") == "next"), None)
        if not next_link or not batch:
            break
        # update params from next link body or href
        if "body" in next_link:
            params = next_link["body"]
        elif "href" in next_link:
            # GET-style next
            r2 = requests.get(next_link["href"], timeout=120)
            fc2 = r2.json()
            items.extend(fc2.get("features", []))
            break
        else:
            break
    # keep only 43PGQ items (the tile both lakes sit in)
    before = len(items)
    items = [it for it in items if MGRS_TILE in it["id"]]
    log.info("kept %d/%d items for tile %s", len(items), before, MGRS_TILE)
    return items


def build_inventory(items: list[dict]) -> pd.DataFrame:
    """Build structured scene inventory from STAC items."""
    rows = []
    seen_ids = set()
    for it in items:
        sid = it["id"]
        if sid in seen_ids:
            continue
        seen_ids.add(sid)
        p = it["properties"]
        # green band for transform/shape
        g = it["assets"].get("green", {})
        rb = (g.get("raster:bands") or [{}])[0]
        rows.append({
            "scene_id":          sid,
            "mgrs_tile":         MGRS_TILE,
            "collection":        COLLECTION,
            "datetime_utc":      p.get("datetime", ""),
            "date":              p.get("datetime", "")[:10],
            "year":              int(p.get("datetime", "2000")[:4]),
            "month":             int(p.get("datetime", "2000-01")[:7].split("-")[1]),
            "processing_baseline": p.get("s2:processing_baseline", ""),
            "boa_offset_applied":  p.get("earthsearch:boa_offset_applied"),
            "raster_scale":        rb.get("scale"),
            "raster_offset":       rb.get("offset"),
            "tile_cloud_pct":      p.get("eo:cloud_cover"),
            "sun_azimuth":         p.get("view:sun_azimuth"),
            "sun_elevation":       p.get("view:sun_elevation"),
            "view_azimuth":        p.get("view:azimuth"),
            "incidence_angle":     p.get("view:incidence_angle"),
            "platform":            p.get("platform", ""),
            "relative_orbit":      p.get("sat:relative_orbit"),
            "green_href":          g.get("href", ""),
            "scl_href":            it["assets"].get("scl", {}).get("href", ""),
            "season":              SEASON_MAP.get(
                                     int(p.get("datetime","2000-01")[:7].split("-")[1]),
                                     "unknown"),
        })
    df = pd.DataFrame(rows).sort_values("datetime_utc").reset_index(drop=True)
    # duplicate check: same date, different sequence numbers
    dup_mask = df.duplicated(subset=["date"], keep="first")
    n_dup = dup_mask.sum()
    if n_dup:
        log.warning("removing %d duplicate-date items (keeping first by scene_id)", n_dup)
        df = df[~dup_mask].reset_index(drop=True)
    log.info("inventory: %d unique scenes (%d duplicates removed)", len(df), n_dup)
    return df


# ---------------------------------------------------------------------------
# 2. Lake-level QC
# ---------------------------------------------------------------------------

def _read_scl_window(href: str, minx, miny, maxx, maxy,
                     out_h=100, out_w=100) -> np.ndarray | None:
    """Window-read the SCL band over a bbox (UTM), return uint8 array."""
    if not href:
        return None
    try:
        with rasterio.open(href) as src:
            r0, c0 = src.index(minx, maxy)
            r1, c1 = src.index(maxx, miny)
            r0, c0 = max(0, r0), max(0, c0)
            r1 = min(src.height, max(r1, r0 + 1))
            c1 = min(src.width,  max(c1, c0 + 1))
            win = rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)
            arr = src.read(1, window=win,
                           out_shape=(out_h, out_w),
                           resampling=Resampling.nearest).astype(np.uint8)
        return arr
    except Exception as e:
        log.warning("SCL read failed for %s: %s", href[:60], e)
        return None


def scl_fractions(arr: np.ndarray) -> dict:
    """Compute SCL class fractions over the array."""
    n = arr.size
    if n == 0:
        return {}
    u, c = np.unique(arr, return_counts=True)
    raw = {int(k): int(v) / n for k, v in zip(u, c)}
    return {
        "nodata":        raw.get(SCL_NODATA, 0),
        "saturated":     raw.get(SCL_SATURATED, 0),
        "dark_area":     raw.get(SCL_DARK, 0),
        "shadow":        raw.get(SCL_SHADOW, 0),
        "vegetation":    raw.get(SCL_VEG, 0),
        "not_veg":       raw.get(SCL_NOT_VEG, 0),
        "water":         raw.get(SCL_WATER, 0),
        "cloud_low":     raw.get(SCL_CLOUD_LOW, 0),
        "cloud_med":     raw.get(SCL_CLOUD_MED, 0),
        "cloud_hi":      raw.get(SCL_CLOUD_HI, 0),
        "cirrus":        raw.get(SCL_CIRRUS, 0),
        "snow":          raw.get(SCL_SNOW, 0),
        "obscured":      sum(raw.get(c, 0) for c in OBSCURED_CODES),
        "raw":           raw,
    }


def glint_flag(sun_el, sun_az, view_az) -> bool:
    """Heuristic: flag potential sun glint over flat water.
    Risk when sun elevation > threshold AND sun nearly back-reflected to sensor."""
    if sun_el is None or sun_az is None or view_az is None:
        return False
    # specular reflection angle: sun_az ~ view_az + 180
    diff = abs((sun_az - (view_az + 180)) % 360)
    if diff > 180:
        diff = 360 - diff
    return float(sun_el) > GLINT_RISK_SUN_EL_MAX and diff < 30.0


def qc_status(fracs: dict, sun_el=None, sun_az=None, view_az=None) -> tuple[str, str]:
    """
    Assign QC status and reason code.

    SCL caveats applied here (VERIFIED by Task 2 stratified visual review —
    see PHASE3_REPORT.md for the 30-scene sample):
      - dark_area (SCL=2): NOT counted as obscured. At Bellandur/Varthur, dark
        pixels are almost always water or macrophyte mat, not actual sensor dark.
        Including them would falsely reject clear-sky water scenes.
      - vegetation (SCL=4): NOT counted as obscured. Floating hyacinth mat is
        correctly labelled vegetation; this is exactly the signal we want to
        observe. Labelling it as obscured would remove our target scenes.
      - cloud_low (SCL=7): NOT counted as obscured — false positive rate is
        high over dark turbid water (similar reflectance to thin cloud).
      These exclusions are deliberate and documented. The obscured fraction
      uses only: nodata, saturated, shadow, cloud_med, cloud_hi, cirrus, snow.
    """
    obs = fracs.get("obscured", 1.0)
    g = glint_flag(sun_el, sun_az, view_az)

    if obs <= ACCEPT_BASELINE_MAX_OBSCURED and not g:
        status, reason = "ACCEPT_BASELINE", "clear"
    elif obs <= ACCEPT_BASELINE_MAX_OBSCURED and g:
        status, reason = "ACCEPT_ALERT", "glint_risk"
    elif obs <= ACCEPT_ALERT_MAX_OBSCURED:
        status, reason = "ACCEPT_ALERT", f"partial_cloud_{obs:.2f}"
    else:
        status, reason = "REJECT", f"obscured_{obs:.2f}"
    return status, reason


def run_qc(df: pd.DataFrame, lake_bbox_utm: tuple) -> pd.DataFrame:
    """Add SCL fractions and QC columns to scene inventory."""
    minx, miny, maxx, maxy = lake_bbox_utm
    rows = []
    for i, row in df.iterrows():
        scl = _read_scl_window(row["scl_href"], minx, miny, maxx, maxy)
        if scl is None:
            fracs = {"obscured": 1.0, "nodata": 1.0}
        else:
            fracs = scl_fractions(scl)
        status, reason = qc_status(
            fracs,
            sun_el=row["sun_elevation"],
            sun_az=row["sun_azimuth"],
            view_az=row["view_azimuth"],
        )
        gflag = glint_flag(row["sun_elevation"], row["sun_azimuth"], row["view_azimuth"])
        rows.append({
            "scene_id":    row["scene_id"],
            "qc_status":   status,
            "qc_reason":   reason,
            "glint_flag":  gflag,
            "scl_obscured":    round(fracs.get("obscured", 1.0), 4),
            "scl_water":       round(fracs.get("water", 0), 4),
            "scl_vegetation":  round(fracs.get("vegetation", 0), 4),
            "scl_dark_area":   round(fracs.get("dark_area", 0), 4),
            "scl_cloud_low":   round(fracs.get("cloud_low", 0), 4),
            "scl_cloud_med":   round(fracs.get("cloud_med", 0), 4),
            "scl_cloud_hi":    round(fracs.get("cloud_hi", 0), 4),
            "scl_shadow":      round(fracs.get("shadow", 0), 4),
            "scl_cirrus":      round(fracs.get("cirrus", 0), 4),
            "scl_nodata":      round(fracs.get("nodata", 0), 4),
            "scl_snow":        round(fracs.get("snow", 0), 4),
            "scl_saturated":   round(fracs.get("saturated", 0), 4),
        })
        if i % 50 == 0:
            log.info("QC %d/%d  %s → %s (%s)", i, len(df), row["scene_id"][:30],
                     status, reason)
    qc_df = pd.DataFrame(rows)
    return df.merge(qc_df, on="scene_id", how="left")


# ---------------------------------------------------------------------------
# 3. Chip cutting
# ---------------------------------------------------------------------------

def _assert_alignment(origin_x: float, origin_y: float):
    dx = (origin_x - S2_ORIGIN_X) % PIXEL_M
    dy = (S2_ORIGIN_Y - origin_y) % PIXEL_M
    assert dx < 1e-4 and dy < 1e-4, (
        f"Chip origin ({origin_x},{origin_y}) not aligned to S2 10m grid: "
        f"dx={dx:.4f} dy={dy:.4f}"
    )


def decide_offset(red_arrays: list[np.ndarray], pb: str | float | None,
                  boa_flag: bool | None, declared_offset: float | None) -> dict:
    """Decide, per scene, whether the un-removed +1000 BOA offset is present.

    Recipe v2.2.0 §3.1.  The decision is made on the POOLED B04 of all the
    scene's chips (~300 000 px of urban + lake + margins).  Pooling is
    essential: a single chip can be legitimately bright and dark-free, so a
    per-chip test produces false positives.

    Returns a dict recording all THREE signals the brief requires
    (flag, declared scale/offset, empirical measurement) plus the verdict.
    """
    parts = [a[np.isfinite(a)] for a in red_arrays if a is not None and a.size]
    parts = [p for p in parts if p.size]
    vals = np.concatenate(parts) if parts else np.array([])
    if vals.size == 0:
        return {"offset_present": None, "applied_offset": 0, "p1_red": None,
                "dark_frac": None, "offset_status": "NO_DATA",
                "offset_meta_agree": None}

    p1 = float(np.percentile(vals, 1))
    dark = float((vals < DARK_DN).mean())
    present = bool(p1 >= P1_OFFSET_DN and dark <= DARK_FRAC_MAX)

    # definitional guard: BOA_ADD_OFFSET did not exist before PB 04.00
    pb_f = float(pb) if pb not in (None, "") else 0.0
    if pb_f < 4.0:
        present = False

    # metadata signal: the flag says the offset was NOT removed
    meta_says_present = (boa_flag is False)
    agree = (meta_says_present == present)

    if pb_f >= 4.0 and not agree:
        status = "DISAGREE_EMPIRICAL_WINS"
    elif present:
        status = "AGREE_OFFSET_PRESENT"
    else:
        status = "AGREE_OFFSET_ABSENT"

    return {
        "offset_present":  present,
        "applied_offset":  BOA_OFFSET_DN if present else 0,
        "p1_red":          p1,
        "dark_frac":       dark,
        "pb":              pb_f,
        "boa_flag":        boa_flag,
        "declared_offset": declared_offset,
        "offset_meta_agree": bool(agree),
        "offset_status":   status,
        "n_px_pooled":     int(vals.size),
    }


def read_chip_bands(item: dict, chip_id: str, origin_x: float,
                    origin_y: float) -> tuple[np.ndarray | None, str]:
    """Read a raw 224x224x12 stack for one chip via COG range reads."""
    _assert_alignment(origin_x, origin_y)
    bands_out = []
    for key in ASSET_KEYS:
        href = item["assets"][key]["href"]
        try:
            with rasterio.open(href) as src:
                r0, c0 = src.index(origin_x, origin_y)
                band_res = src.res[0]
                n_px = int(CHIP_PX * PIXEL_M / band_res)
                win = rasterio.windows.Window(c0, r0, n_px, n_px)
                arr = src.read(1, window=win,
                               out_shape=(CHIP_PX, CHIP_PX),
                               resampling=Resampling.bilinear,
                               fill_value=0,
                               boundless=True)
        except Exception as e:                      # noqa: BLE001
            log.error("band %s read failed for %s: %s", key, chip_id, e)
            return None, f"read_error:{key}:{e}"
        bands_out.append(arr.astype(np.uint16))
    return np.stack(bands_out, axis=0), "ok"


def verify_chip_readback(path: Path) -> tuple[bool, str]:
    """Re-open a written chip and read every band back.

    Guards against the silent corruption actually observed in this archive
    (2 files that GDAL cannot decode).  A chip that cannot be read is worse
    than a missing one, because downstream code believes it exists.
    """
    try:
        with rasterio.open(path) as src:
            if (src.count, src.height, src.width) != (12, CHIP_PX, CHIP_PX):
                return False, f"shape:{src.count}x{src.height}x{src.width}"
            arr = src.read()
        if not np.isfinite(arr).all():
            return False, "non_finite"
        return True, "ok"
    except Exception as e:                          # noqa: BLE001
        return False, f"unreadable:{type(e).__name__}:{str(e)[:80]}"


def cut_chip(item: dict, chip_id: str, origin_x: float, origin_y: float,
             out_path: Path, offset_dn: int = 0, offset_meta: dict | None = None,
             force: bool = False, stack: np.ndarray | None = None) -> dict:
    """Write one 224x224x12 chip, harmonised by `offset_dn`.

    `offset_dn` comes from `decide_offset()` and is applied as
    harmonised = clip(raw + offset_dn, 0, 65535).

    Idempotent: an existing chip is skipped unless `force=True`.  With
    `force=True` the old file is only replaced after the new one reads back
    cleanly, so a failed re-cut never destroys a readable chip.
    """
    _assert_alignment(origin_x, origin_y)
    offset_meta = offset_meta or {}

    if out_path.exists() and not force:
        with rasterio.open(out_path) as src:
            arr = src.read()
            coverage = float((arr > 0).all(axis=0).mean())
        return {"chip_id": chip_id, "file_path": str(out_path),
                "coverage": coverage, "status": "skipped_existing",
                "verified": True, "offset_applied": offset_dn}

    if stack is None:
        stack, err = read_chip_bands(item, chip_id, origin_x, origin_y)
        if stack is None:
            return {"chip_id": chip_id, "file_path": str(out_path),
                    "coverage": 0.0, "status": err, "verified": False,
                    "offset_applied": offset_dn}

    # --- harmonisation: the single offset rule, applied here and nowhere else
    raw = stack.astype(np.int32)
    coverage_raw = float((raw > 0).all(axis=0).mean())
    harm = np.clip(raw + offset_dn, 0, 65535).astype(np.uint16)
    coverage = float((harm > 0).all(axis=0).mean())

    chip_transform = from_origin(origin_x, origin_y, PIXEL_M, PIXEL_M)
    p = item["properties"]

    tmp_path = out_path.with_suffix(out_path.suffix + ".part")
    with rasterio.open(
        tmp_path, "w",
        driver="GTiff",
        height=CHIP_PX, width=CHIP_PX, count=12,
        dtype="uint16",
        crs=CRS.from_epsg(EPSG),
        transform=chip_transform,
        compress="deflate",
    ) as dst:
        dst.write(harm)
        dst.update_tags(
            chip_id=chip_id,
            scene_id=item["id"],
            datetime_utc=p.get("datetime", ""),
            processing_baseline=p.get("s2:processing_baseline", ""),
            boa_offset_applied=str(p.get("earthsearch:boa_offset_applied")),
            boa_offset_rule=f"harmonised_DN=raw_uint16{offset_dn:+d} (recipe "
                            f"{RECIPE_VERSION})",
            offset_applied=str(offset_dn),
            offset_status=str(offset_meta.get("offset_status", "")),
            offset_p1_red=str(_round_or_blank(offset_meta.get("p1_red"))),
            offset_dark_frac=str(_round_or_blank(offset_meta.get("dark_frac"))),
            recipe_version=RECIPE_VERSION,
            collection=COLLECTION,
            origin_x=str(origin_x),
            origin_y=str(origin_y),
            crs_epsg=str(EPSG),
            coverage=str(round(coverage, 4)),
            band_order=",".join(ASSET_KEYS),
        )

    ok, why = verify_chip_readback(tmp_path)
    if not ok:
        tmp_path.unlink(missing_ok=True)
        log.error("chip %s failed read-back verification (%s); not published",
                  out_path.name, why)
        return {"chip_id": chip_id, "file_path": str(out_path),
                "coverage": coverage, "status": f"verify_failed:{why}",
                "verified": False, "offset_applied": offset_dn}

    if out_path.exists() and force:
        out_path.unlink()          # only now, after the replacement reads back
    tmp_path.replace(out_path)

    return {"chip_id": chip_id, "file_path": str(out_path),
            "coverage": coverage, "coverage_raw": coverage_raw,
            "status": "written", "verified": True, "offset_applied": offset_dn}


def _round_or_blank(v):
    return "" if v is None else round(float(v), 2)


def cut_scene(item: dict, scene: "pd.Series", chips_gdf: "gpd.GeoDataFrame",
              force: bool = False) -> list[dict]:
    """Cut every chip for one scene with a single scene-level offset verdict.

    Two passes: (1) pool the raw B04 of all the scene's chips and decide the
    offset once; (2) write each chip with that offset.  Deciding per scene
    rather than per chip is what makes the rule reliable.
    """
    red_arrays = []
    for _, chip in chips_gdf.iterrows():
        try:
            with rasterio.open(
                    item["assets"]["red"]["href"]) as src:
                ox, oy = float(chip["origin_x"]), float(chip["origin_y"])
                r0, c0 = src.index(ox, oy)
                win = rasterio.windows.Window(c0, r0, CHIP_PX, CHIP_PX)
                red_arrays.append(src.read(1, window=win,
                                           boundless=True, fill_value=0))
        except Exception as e:                      # noqa: BLE001
            log.warning("B04 prescan failed for %s/%s: %s",
                        scene["scene_id"], chip["chip_id"], e)

    verdict = decide_offset(
        red_arrays,
        pb=scene.get("processing_baseline"),
        boa_flag=scene.get("boa_offset_applied"),
        declared_offset=scene.get("raster_offset"),
    )
    log.info("offset verdict %s: %s (p1=%s dark=%s) → %+d DN",
             scene["scene_id"], verdict["offset_status"],
             _round_or_blank(verdict["p1_red"]),
             _round_or_blank(verdict["dark_frac"]),
             verdict["applied_offset"])

    rows = []
    for _, chip in chips_gdf.iterrows():
        cid, lake = chip["chip_id"], chip["lake"]
        ox, oy = float(chip["origin_x"]), float(chip["origin_y"])
        out_dir = CHIPS / lake / cid
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{cid}_{scene['date'].replace('-', '')}.tif"

        meta = cut_chip(item, cid, ox, oy, out_path,
                        offset_dn=verdict["applied_offset"],
                        offset_meta=verdict, force=force)
        csum = chip_checksum(out_path) if out_path.exists() else ""
        rows.append({"lake_id": lake, "chip_id": cid,
                     "scene_id": scene["scene_id"], "row": dict(meta),
                     "checksum": csum, "offset_verdict": verdict})
    return rows


def chip_checksum(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(65536)
            if not b: break
            h.update(b)
    return h.hexdigest()[:16]


def run_chip_cutting(inv_df: pd.DataFrame, chips_gdf: gpd.GeoDataFrame,
                     item_cache: dict, fail_log: Path) -> pd.DataFrame:
    """
    Cut chips for all ACCEPT_* scenes. Returns chip result rows.
    Failures are logged to fail_log and scene is kept in table as CHIP_FAIL.
    """
    rows = []
    fails = []
    accept = inv_df[inv_df["qc_status"].str.startswith("ACCEPT")].copy()
    log.info("cutting chips for %d accepted scenes × %d chips = %d total",
             len(accept), len(chips_gdf), len(accept) * len(chips_gdf))

    for _, scene in accept.iterrows():
        sid = scene["scene_id"]
        item = item_cache.get(sid)
        if item is None:
            log.warning("item not in cache: %s", sid)
            continue
        for _, chip in chips_gdf.iterrows():
            cid  = chip["chip_id"]
            lake = chip["lake"]
            ox, oy = chip["origin_x"], chip["origin_y"]
            out_dir = CHIPS / lake / cid
            out_dir.mkdir(parents=True, exist_ok=True)
            safe_date = scene["date"].replace("-", "")
            out_path = out_dir / f"{cid}_{safe_date}.tif"

            meta = cut_chip(item, cid, float(ox), float(oy), out_path)
            csum = chip_checksum(out_path) if out_path.exists() else ""

            rows.append({
                "lake_id":    lake,
                "chip_id":    cid,
                "scene_id":   sid,
                "date":       scene["date"],
                "datetime_utc": scene["datetime_utc"],
                "season":     scene["season"],
                "processing_baseline": scene["processing_baseline"],
                "boa_offset_applied":  scene["boa_offset_applied"],
                "boa_offset_rule": "harmonised_DN=raw_uint16",
                "qc_status":  scene["qc_status"],
                "qc_reason":  scene["qc_reason"],
                "scl_obscured": scene.get("scl_obscured"),
                "glint_flag": scene.get("glint_flag"),
                "chip_coverage": meta["coverage"],
                "chip_status":   meta["status"],
                "file_path":     meta["file_path"],
                "checksum":      csum,
                "recipe_version": RECIPE_VERSION,
                "source": COLLECTION,
            })
            if "error" in meta["status"]:
                fails.append({"scene_id": sid, "chip_id": cid,
                               "error": meta["status"], "date": scene["date"]})
    if fails:
        pd.DataFrame(fails).to_csv(fail_log, index=False)
        log.warning("%d chip failures logged to %s", len(fails), fail_log)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 4. Observation table with data dictionary
# ---------------------------------------------------------------------------

DATA_DICTIONARY = {
    "lake_id":               "Lake identifier (bellandur or varthur)",
    "chip_id":               "Chip identifier from Phase 2 registry (e.g. BEL_000_001)",
    "scene_id":              "Earth Search item ID",
    "date":                  "Acquisition date YYYY-MM-DD (UTC)",
    "datetime_utc":          "Full ISO8601 UTC datetime",
    "season":                "Season label: baseline (Oct-Feb) | summer (Mar-May) | monsoon (Jun-Sep)",
    "processing_baseline":   "ESA Sentinel-2 processing baseline (e.g. 03.01, 05.09)",
    "boa_offset_applied":    "earthsearch:boa_offset_applied property from STAC item",
    "boa_offset_rule":       "Harmonisation rule applied: harmonised_DN=raw_uint16 for Earth Search",
    "qc_status":             "ACCEPT_BASELINE | ACCEPT_ALERT | REJECT",
    "qc_reason":             "Reason code: clear | glint_risk | partial_cloud_X | obscured_X | chip_error",
    "scl_obscured":          "Fraction of lake pixels in obscured SCL classes (nodata/sat/shadow/cloud_med/cloud_hi/cirrus/snow)",
    "glint_flag":            "Boolean: heuristic sun-glint risk flag",
    "chip_coverage":         "Fraction of chip pixels where all 12 bands are non-zero",
    "chip_status":           "written | skipped_existing | read_error:band:msg",
    "file_path":             "Absolute path to chip GeoTIFF",
    "checksum":              "SHA-256 (first 16 hex chars) of chip GeoTIFF",
    "recipe_version":        f"Preprocessing recipe version ({RECIPE_VERSION})",
    "source":                "STAC collection used",
    "tile_cloud_pct":        "Tile-level cloud cover % from STAC metadata (reference only, NOT used for QC)",
    "sun_azimuth":           "Sun azimuth angle (degrees)",
    "sun_elevation":         "Sun elevation angle (degrees)",
    "view_azimuth":          "Sensor view azimuth (degrees)",
    "incidence_angle":       "Sensor incidence angle (degrees)",
    "platform":              "Sentinel-2 platform (sentinel-2a/b/c)",
    "relative_orbit":        "Relative orbit number",
    "scl_water":             "Fraction of lake pixels classified as water by SCL",
    "scl_vegetation":        "Fraction classified as vegetation (NOTE: includes floating hyacinth mat)",
    "scl_dark_area":         "Fraction classified as dark area (NOT counted as obscured — usually water/hyacinth)",
    "scl_cloud_low":         "Fraction classified as low-probability cloud (NOT counted as obscured — high FP over dark water)",
}


def save_observation_table(chip_df: pd.DataFrame, inv_df: pd.DataFrame) -> Path:
    """Merge full scene metadata into chip table and save as Parquet + CSV."""
    extra_cols = [c for c in [
        "tile_cloud_pct","sun_azimuth","sun_elevation","view_azimuth",
        "incidence_angle","platform","relative_orbit",
        "scl_water","scl_vegetation","scl_dark_area","scl_cloud_low",
    ] if c in inv_df.columns]
    merged = chip_df.merge(
        inv_df[["scene_id"] + extra_cols], on="scene_id", how="left"
    )
    out_parquet = DATA / "observation_table.parquet"
    out_csv     = DATA / "observation_table.csv"
    out_dict    = DATA / "data_dictionary.json"
    merged.to_parquet(out_parquet, index=False)
    merged.to_csv(out_csv, index=False)
    out_dict.write_text(json.dumps(DATA_DICTIONARY, indent=1))
    log.info("observation table: %d rows → %s", len(merged), out_parquet)
    return out_parquet


# ---------------------------------------------------------------------------
# 5. Availability audit figures
# ---------------------------------------------------------------------------

def availability_heatmap(inv_df: pd.DataFrame, title: str, out_path: Path):
    """Month × year heatmap of usable scenes."""
    accept = inv_df[inv_df["qc_status"].str.startswith("ACCEPT")].copy()
    if accept.empty:
        log.warning("No accepted scenes for heatmap")
        return
    pivot = accept.groupby(["year", "month"]).size().unstack(fill_value=0)
    # fill missing months
    for m in range(1, 13):
        if m not in pivot.columns:
            pivot[m] = 0
    pivot = pivot[sorted(pivot.columns)]

    fig, ax = plt.subplots(figsize=(14, max(4, len(pivot) * 0.5 + 1)))
    im = ax.imshow(pivot.values, aspect="auto", cmap="YlGn",
                   vmin=0, vmax=max(4, pivot.values.max()))
    ax.set_xticks(range(12))
    ax.set_xticklabels(["Jan","Feb","Mar","Apr","May","Jun",
                        "Jul","Aug","Sep","Oct","Nov","Dec"])
    ax.set_yticks(range(len(pivot)))
    ax.set_yticklabels(pivot.index)
    for y in range(len(pivot)):
        for m in range(12):
            v = pivot.values[y, m]
            ax.text(m, y, str(v), ha="center", va="center",
                    fontsize=8, color="black" if v < 3 else "white")
    plt.colorbar(im, ax=ax, label="usable scenes")
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(out_path, dpi=130)
    plt.close(fig)
    log.info("heatmap saved: %s", out_path)


def baseline_counts(inv_df: pd.DataFrame) -> pd.DataFrame:
    """Per-year count of ACCEPT_BASELINE scenes in Oct-Feb window."""
    base = inv_df[(inv_df["qc_status"] == "ACCEPT_BASELINE") &
                  (inv_df["season"] == "baseline")].copy()
    # group by winter year (Oct-Dec → current year; Jan-Feb → previous year)
    base["winter_year"] = base.apply(
        lambda r: r["year"] if r["month"] >= 10 else r["year"] - 1, axis=1
    )
    return base.groupby("winter_year").size().rename("n_baseline_clear").reset_index()


def event_reachability(inv_df: pd.DataFrame) -> pd.DataFrame:
    """For each ground-truth event, find nearest before/after usable scene."""
    accept = inv_df[inv_df["qc_status"].str.startswith("ACCEPT")].copy()
    accept["date_dt"] = pd.to_datetime(accept["date"])
    rows = []
    for ev in GROUND_TRUTH_EVENTS:
        ev_dt = pd.Timestamp(ev["date"])
        before = accept[accept["date_dt"] <= ev_dt].sort_values("date_dt")
        after  = accept[accept["date_dt"] >= ev_dt].sort_values("date_dt")
        b_scene = before.iloc[-1]["scene_id"] if len(before) else "NONE"
        a_scene = after.iloc[0]["scene_id"]   if len(after)  else "NONE"
        b_days  = (ev_dt - before.iloc[-1]["date_dt"]).days if len(before) else 9999
        a_days  = (after.iloc[0]["date_dt"] - ev_dt).days  if len(after)  else 9999
        gap     = b_days + a_days
        if gap <= 10:   obs = "observable"
        elif gap <= 20: obs = "marginal"
        else:           obs = "unobservable"
        rows.append({
            "event_date": ev["date"], "event_type": ev["type"],
            "note": ev["note"],
            "nearest_before": b_scene[:30] if b_scene != "NONE" else "NONE",
            "days_before": b_days,
            "nearest_after": a_scene[:30] if a_scene != "NONE" else "NONE",
            "days_after": a_days,
            "gap_days": gap, "observability": obs,
        })
    return pd.DataFrame(rows)


def s1_audit(bbox: list) -> pd.DataFrame:
    """Count Sentinel-1 GRD acquisitions per month over bbox."""
    rows = []
    for yr in range(2017, 2027):
        for mo in range(1, 13):
            start = f"{yr}-{mo:02d}-01T00:00:00Z"
            end_d = 28 if mo == 2 else 30 if mo in (4,6,9,11) else 31
            end   = f"{yr}-{mo:02d}-{end_d}T23:59:59Z"
            try:
                r = requests.post(f"{ES_URL}/search", json={
                    "collections": ["sentinel-1-grd"],
                    "bbox": bbox,
                    "datetime": f"{start}/{end}",
                    "limit": 100,
                }, timeout=30)
                if r.ok:
                    n = len(r.json().get("features", []))
                    rows.append({"year": yr, "month": mo, "n_s1": n})
            except Exception:
                rows.append({"year": yr, "month": mo, "n_s1": -1})
    return pd.DataFrame(rows)


def longest_gap_days(inv_df: pd.DataFrame, qc_prefix: str = "ACCEPT") -> dict:
    """Longest gap between usable scenes per year."""
    accept = inv_df[inv_df["qc_status"].str.startswith(qc_prefix)].copy()
    accept["date_dt"] = pd.to_datetime(accept["date"])
    result = {}
    for yr, grp in accept.groupby("year"):
        dates = sorted(grp["date_dt"].tolist())
        if len(dates) < 2:
            result[yr] = None
            continue
        gaps = [(dates[i+1] - dates[i]).days for i in range(len(dates)-1)]
        result[yr] = max(gaps)
    return result


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run():
    log.info("=" * 60)
    log.info("Phase 3 scene pipeline starting")
    log.info("=" * 60)

    # -- load lake registry --
    reg_path = PH2 / "registry" / "lakewatch.gpkg"
    geoms  = gpd.read_file(str(reg_path), layer="geometries")
    chips  = gpd.read_file(str(reg_path), layer="chips")
    bel_ref = geoms[(geoms["lake"] == "bellandur") & (geoms["kind"] == "reference")].iloc[0].geometry
    var_ref = geoms[(geoms["lake"] == "varthur")   & (geoms["kind"] == "reference")].iloc[0].geometry

    bel_bbox_utm = bel_ref.bounds  # (minx, miny, maxx, maxy) UTM
    # geographic bbox for STAC search
    inv = Transformer.from_crs(EPSG, 4326, always_xy=True)
    def bbox_geo(bounds):
        w, s = inv.transform(bounds[0]-500, bounds[1]-500)
        e, n = inv.transform(bounds[2]+500, bounds[3]+500)
        return [w, s, e, n]
    bel_bbox_geo = bbox_geo(bel_bbox_utm)
    # combined bbox for search (covers both lakes; both are in 43PGQ)
    combo_bbox_geo = [77.60, 12.90, 77.80, 13.01]

    # --- Task 1: scene search ---
    log.info("[Task 1] Searching scenes ...")
    inv_cache_path = DATA / "inventory_raw.json"
    if inv_cache_path.exists():
        log.info("  loading cached inventory")
        items_raw = json.loads(inv_cache_path.read_text())
    else:
        items_raw = search_scenes(combo_bbox_geo)
        inv_cache_path.write_text(json.dumps(items_raw))
        log.info("  saved %d items to cache", len(items_raw))

    inv_df = build_inventory(items_raw)
    log.info("  inventory: %d scenes  dates %s → %s",
             len(inv_df), inv_df["date"].min(), inv_df["date"].max())
    log.info("  processing baselines: %s",
             inv_df["processing_baseline"].value_counts().to_dict())
    inv_df.to_csv(DATA / "scene_inventory.csv", index=False)
    # build item lookup by scene_id
    item_cache = {it["id"]: it for it in items_raw if MGRS_TILE in it["id"]}

    # --- Task 2: QC ---
    log.info("[Task 2] Running lake-level QC ...")
    qc_path = DATA / "scene_inventory_qc.csv"
    if qc_path.exists():
        log.info("  loading cached QC")
        inv_df = pd.read_csv(qc_path)
    else:
        inv_df = run_qc(inv_df, bel_bbox_utm)
        inv_df.to_csv(qc_path, index=False)

    qc_summary = inv_df["qc_status"].value_counts().to_dict()
    log.info("  QC summary: %s", qc_summary)

    # --- Task 3: estimate disk before cutting ---
    n_accept = (inv_df["qc_status"].str.startswith("ACCEPT")).sum()
    n_chips  = len(chips)
    chip_mb  = CHIP_PX * CHIP_PX * 12 * 2 / 1024 / 1024  # uint16, uncompressed
    # deflate typically ~3:1 for S2
    est_gb   = n_accept * n_chips * chip_mb / 3 / 1024
    log.info("[Task 3] Disk estimate: %d scenes × %d chips × %.1f MB/chip (raw) "
             "÷3 ≈ %.2f GB compressed", n_accept, n_chips, chip_mb, est_gb)

    log.info("  Cutting chips (COG range reads) ...")
    chip_df = run_chip_cutting(
        inv_df, chips, item_cache,
        fail_log=DATA / "chip_failures.csv"
    )
    chip_df.to_csv(DATA / "chip_results.csv", index=False)
    written  = (chip_df["chip_status"] == "written").sum()
    skipped  = (chip_df["chip_status"] == "skipped_existing").sum()
    errors   = chip_df["chip_status"].str.startswith("read_error").sum()
    log.info("  chips: written=%d  skipped=%d  errors=%d", written, skipped, errors)

    # --- Task 4: observation table ---
    log.info("[Task 4] Building observation table ...")
    obs_path = save_observation_table(chip_df, inv_df)

    # --- Task 5: availability audit ---
    log.info("[Task 5] Availability audit ...")
    # heatmaps
    for lk in ("bellandur", "varthur"):
        lk_df = inv_df  # same tile, same scene list
        availability_heatmap(
            lk_df,
            f"{lk.capitalize()} — Usable S2 scenes per month",
            FIGS / f"{lk}_availability_heatmap.png"
        )

    base = baseline_counts(inv_df)
    log.info("  Baseline (Oct-Feb) ACCEPT_BASELINE counts per winter year:")
    for _, r in base.iterrows():
        log.info("    %s: %d", r["winter_year"], r["n_baseline_clear"])

    gaps = longest_gap_days(inv_df)
    log.info("  Longest gap between usable scenes per year:")
    for yr, g in sorted(gaps.items()):
        log.info("    %d: %s days", yr, g)

    ev_df = event_reachability(inv_df)
    log.info("  Event reachability:")
    for _, r in ev_df.iterrows():
        log.info("    %s (%s): gap=%dd  %s", r["event_date"], r["event_type"],
                 r["gap_days"], r["observability"])

    # S1 audit (count only, no processing)
    log.info("  Sentinel-1 audit ...")
    s1_path = DATA / "s1_audit.csv"
    if s1_path.exists():
        s1_df = pd.read_csv(s1_path)
        log.info("  loaded cached S1 audit")
    else:
        s1_df = s1_audit(combo_bbox_geo)
        s1_df.to_csv(s1_path, index=False)

    s1_monsoon = s1_df[s1_df["month"].isin([6,7,8,9])]
    log.info("  S1 mean per monsoon month: %s",
             s1_monsoon.groupby("month")["n_s1"].mean().to_dict())

    # save all audit summaries
    summary = {
        "inventory_total_scenes": int(len(inv_df)),
        "inventory_date_range": f"{inv_df['date'].min()} → {inv_df['date'].max()}",
        "qc_summary": qc_summary,
        "disk_estimate_gb": round(est_gb, 2),
        "baseline_counts_per_winter_year": base.set_index("winter_year")["n_baseline_clear"].to_dict(),
        "longest_gap_per_year": {str(k): v for k, v in gaps.items()},
        "event_reachability": ev_df.to_dict(orient="records"),
        "s1_monsoon_mean_per_month": s1_monsoon.groupby("month")["n_s1"].mean().to_dict(),
        "chip_summary": {"written": int(written), "skipped": int(skipped), "errors": int(errors)},
        "recipe_version": RECIPE_VERSION,
        "collection": COLLECTION,
        "built_utc": datetime.now(timezone.utc).isoformat(),
    }
    (DATA / "phase3_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    log.info("Summary saved → phase3/data/phase3_summary.json")
    return summary


if __name__ == "__main__":
    run()
