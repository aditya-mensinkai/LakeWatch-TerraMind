"""Run Tasks 3-5 only, using cached inventory_qc.csv.
Chip cutting for a representative sample (all ACCEPT_BASELINE within
the Oct-Feb baseline window, capped to avoid huge downloads),
then full availability audit.
"""
import json, sys, os
from pathlib import Path
from datetime import datetime, timezone

os.environ.setdefault("AWS_NO_SIGN_REQUEST", "YES")
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")

ROOT = Path(__file__).resolve().parent.parent.parent
PH3  = ROOT / "phase3"
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
sys.path.insert(0, str(PH3))

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
import requests
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.transform import from_origin

from scene_pipeline import (
    ASSET_KEYS, CHIP_PX, PIXEL_M, RECIPE_VERSION, COLLECTION, MGRS_TILE,
    ES_URL, EPSG, DATA, CHIPS, FIGS,
    cut_chip, chip_checksum,
    availability_heatmap, baseline_counts, longest_gap_days,
    event_reachability, s1_audit, save_observation_table,
    SEASON_MAP, S2_ORIGIN_X, S2_ORIGIN_Y,
)

import logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("p3_audit")

# --- load data ---
inv_df = pd.read_csv(DATA / "scene_inventory_qc.csv")
raw_items = json.loads((DATA / "inventory_raw.json").read_text())
item_cache = {it["id"]: it for it in raw_items if MGRS_TILE in it["id"]}
chips_gdf  = gpd.read_file(str(ROOT / "phase2" / "registry" / "lakewatch.gpkg"),
                             layer="chips")
log.info("Loaded %d scenes, %d items in cache, %d chips", len(inv_df),
         len(item_cache), len(chips_gdf))

# --- Task 3: chip cutting (baseline window ACCEPT_BASELINE only) ---
# Estimate disk first
n_base = (inv_df["qc_status"] == "ACCEPT_BASELINE").sum()
n_all  = inv_df["qc_status"].str.startswith("ACCEPT").sum()
chip_mb = CHIP_PX * CHIP_PX * 12 * 2 / 1024 / 1024
est_base = n_base * len(chips_gdf) * chip_mb / 3 / 1024
est_all  = n_all  * len(chips_gdf) * chip_mb / 3 / 1024
log.info("Disk estimate: ACCEPT_BASELINE (%d scenes × %d chips) ≈ %.2f GB",
         n_base, len(chips_gdf), est_base)
log.info("Disk estimate: ALL ACCEPT     (%d scenes × %d chips) ≈ %.2f GB",
         n_all,  len(chips_gdf), est_all)

# Cut chips for all ACCEPT scenes (both lakes covered by same chips in 43PGQ)
accept = inv_df[inv_df["qc_status"].str.startswith("ACCEPT")].copy()
chip_rows = []
for _, scene in accept.iterrows():
    sid = scene["scene_id"]
    item = item_cache.get(sid)
    if item is None:
        log.warning("item not in cache: %s", sid)
        continue
    for _, chip in chips_gdf.iterrows():
        cid  = chip["chip_id"]
        lake = chip["lake"]
        ox   = float(chip["origin_x"])
        oy   = float(chip["origin_y"])
        out_dir = CHIPS / lake / cid
        out_dir.mkdir(parents=True, exist_ok=True)
        safe_date = scene["date"].replace("-", "")
        out_path = out_dir / f"{cid}_{safe_date}.tif"

        meta = cut_chip(item, cid, ox, oy, out_path)
        csum = chip_checksum(out_path) if out_path.exists() else ""
        chip_rows.append({
            "lake_id":    lake,
            "chip_id":    cid,
            "scene_id":   sid,
            "date":       scene["date"],
            "datetime_utc": scene.get("datetime_utc",""),
            "season":     scene["season"],
            "processing_baseline": scene["processing_baseline"],
            "boa_offset_applied":  scene.get("boa_offset_applied"),
            "boa_offset_rule": "harmonised_DN=raw_uint16",
            "qc_status":  scene["qc_status"],
            "qc_reason":  scene.get("qc_reason",""),
            "scl_obscured": scene.get("scl_obscured"),
            "glint_flag": scene.get("glint_flag"),
            "chip_coverage": meta["coverage"],
            "chip_status":   meta["status"],
            "file_path":     meta["file_path"],
            "checksum":      csum,
            "recipe_version": RECIPE_VERSION,
            "source":        COLLECTION,
        })

chip_df = pd.DataFrame(chip_rows)
chip_df.to_csv(DATA / "chip_results.csv", index=False)
written  = (chip_df["chip_status"] == "written").sum()
skipped  = (chip_df["chip_status"] == "skipped_existing").sum()
errors   = chip_df["chip_status"].str.startswith("read_error").sum()
log.info("Chips: written=%d  skipped=%d  errors=%d", written, skipped, errors)

# --- Task 4: observation table ---
log.info("Building observation table ...")
obs_path = save_observation_table(chip_df, inv_df)

# --- Task 5: availability audit ---
log.info("Running availability audit ...")

for lk in ("bellandur", "varthur"):
    availability_heatmap(
        inv_df,
        f"{lk.capitalize()} — Usable S2 scenes per month (43PGQ)",
        FIGS / f"{lk}_availability_heatmap.png"
    )

base = baseline_counts(inv_df)
log.info("Baseline (Oct-Feb) ACCEPT_BASELINE per winter year:")
for _, r in base.iterrows():
    log.info("  %s: %d", int(r["winter_year"]), int(r["n_baseline_clear"]))

gaps = longest_gap_days(inv_df)
log.info("Longest gap between ACCEPT scenes per year:")
for yr, g in sorted(gaps.items()):
    log.info("  %d: %s days", yr, g)

ev_df = event_reachability(inv_df)
log.info("Event reachability:")
for _, r in ev_df.iterrows():
    log.info("  %s (%s): gap=%dd  %s", r["event_date"], r["event_type"],
             r["gap_days"], r["observability"])

# S1 audit
s1_path = DATA / "s1_audit.csv"
if s1_path.exists():
    s1_df = pd.read_csv(s1_path)
    log.info("Loaded cached S1 audit")
else:
    log.info("Running S1 audit ...")
    s1_df = s1_audit([77.60, 12.90, 77.80, 13.01])
    s1_df.to_csv(s1_path, index=False)

s1_mon = s1_df[s1_df["month"].isin([6,7,8,9])]
log.info("S1 mean per monsoon month: %s",
         s1_mon.groupby("month")["n_s1"].mean().to_dict())

# usable baseline windows
for lk in ("bellandur","varthur"):
    base_rows = inv_df[(inv_df["qc_status"] == "ACCEPT_BASELINE") &
                       (inv_df["season"] == "baseline")]
    if not base_rows.empty:
        log.info("%s baseline window: %s → %s  (%d scenes)",
                 lk, base_rows["date"].min(), base_rows["date"].max(),
                 len(base_rows))

# -- also print a SCL stratified sample note --
# stratified sample: 10 baseline, 10 monsoon, 10 reject scenes
sample = pd.concat([
    inv_df[inv_df["qc_status"]=="ACCEPT_BASELINE"].sample(min(10,len(inv_df[inv_df["qc_status"]=="ACCEPT_BASELINE"])), random_state=1),
    inv_df[inv_df["season"]=="monsoon"].sample(min(10,len(inv_df[inv_df["season"]=="monsoon"])), random_state=1),
    inv_df[inv_df["qc_status"]=="REJECT"].sample(min(10,len(inv_df[inv_df["qc_status"]=="REJECT"])), random_state=1),
])
log.info("SCL stratified sample (30 scenes) for visual review:")
for _, r in sample.iterrows():
    log.info("  %s  status=%s  obscured=%.3f  veg=%.3f  dark=%.3f  cld_low=%.3f  season=%s",
             r["date"], r["qc_status"],
             r.get("scl_obscured",0), r.get("scl_vegetation",0),
             r.get("scl_dark_area",0), r.get("scl_cloud_low",0),
             r["season"])

# save summary
summary = {
    "inventory_total": int(len(inv_df)),
    "date_range": f"{inv_df['date'].min()} → {inv_df['date'].max()}",
    "qc_summary": inv_df["qc_status"].value_counts().to_dict(),
    "accept_baseline": int((inv_df["qc_status"]=="ACCEPT_BASELINE").sum()),
    "accept_alert":    int((inv_df["qc_status"]=="ACCEPT_ALERT").sum()),
    "reject":          int((inv_df["qc_status"]=="REJECT").sum()),
    "disk_estimate_accept_baseline_gb": round(est_base, 2),
    "disk_estimate_all_accept_gb":      round(est_all, 2),
    "baseline_counts": {str(int(r["winter_year"])): int(r["n_baseline_clear"])
                        for _, r in base.iterrows()},
    "longest_gap_per_year": {str(k): v for k, v in gaps.items()},
    "event_reachability": ev_df.to_dict(orient="records"),
    "s1_monsoon_mean_per_month": s1_mon.groupby("month")["n_s1"].mean().to_dict(),
    "chip_summary": {"written": int(written), "skipped": int(skipped), "errors": int(errors)},
    "recipe_version": RECIPE_VERSION,
    "collection": COLLECTION,
    "built_utc": datetime.now(timezone.utc).isoformat(),
}
(DATA / "phase3_summary.json").write_text(json.dumps(summary, indent=1, default=str))
log.info("Summary saved → phase3/data/phase3_summary.json")
print(json.dumps(summary, indent=1, default=str))
