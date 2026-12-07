"""Phase 3 Task 2b: SCL error-rate validation over the lake.

The brief requires the SCL error rate to be estimated by reviewing a
stratified sample of at least 30 scenes BEFORE fixing acceptance thresholds,
and to report false-obscured and false-clear rates.  The earlier session
printed a list of 30 scenes but never reviewed them, while a code comment in
scene_pipeline.py asserted the review had been done.  This script does it.

Method
------
* Deterministic stratified sample (fixed seed, same as the original printout):
  10 ACCEPT_BASELINE, 10 monsoon, 10 REJECT.
* For each scene, read a downsampled true-colour window over the Bellandur
  envelope straight from the COGs (red/green/blue, range reads only).
* Render a labelled contact sheet and a per-scene CSV of the SCL fractions.
* The sheet is then reviewed by eye and scored clear / partly-cloudy /
  clouded-over-the-lake, which is what yields the error rates.

Outputs:
  phase3/figures/scl_validation_contact_sheet.png
  phase3/data/scl_validation_sample.csv
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window

ROOT = Path(__file__).resolve().parent.parent.parent
PH3 = ROOT / "phase3"
sys.path.insert(0, str(PH3))
from scene_pipeline import DATA, FIGS, MGRS_TILE   # noqa: E402

# Bellandur envelope, EPSG:32643
MINX, MINY, MAXX, MAXY = 786791, 1430646, 790775, 1432512
PANEL = 200


def sample_scenes(inv: pd.DataFrame) -> pd.DataFrame:
    parts = [
        inv[inv["qc_status"] == "ACCEPT_BASELINE"].sample(
            min(10, (inv["qc_status"] == "ACCEPT_BASELINE").sum()), random_state=42),
        inv[inv["season"] == "monsoon"].sample(
            min(10, (inv["season"] == "monsoon").sum()), random_state=42),
        inv[inv["qc_status"] == "REJECT"].sample(
            min(10, (inv["qc_status"] == "REJECT").sum()), random_state=42),
    ]
    return pd.concat(parts).sort_values("date").reset_index(drop=True)


def rgb_panel(item: dict) -> np.ndarray | None:
    bands = []
    for key in ("red", "green", "blue"):
        try:
            with rasterio.open(item["assets"][key]["href"]) as src:
                r0, c0 = src.index(MINX, MAXY)
                r1, c1 = src.index(MAXX, MINY)
                win = Window(c0, r0, c1 - c0, r1 - r0)
                arr = src.read(1, window=win, out_shape=(PANEL, PANEL),
                               resampling=rasterio.enums.Resampling.bilinear,
                               boundless=True, fill_value=0).astype("float32")
        except Exception:                          # noqa: BLE001
            return None
        bands.append(arr)
    rgb = np.stack(bands, axis=-1)
    # simple percentile stretch so dark water and cloud are both visible
    lo, hi = np.percentile(rgb, 2), np.percentile(rgb, 98)
    if hi <= lo:
        hi = lo + 1
    return np.clip((rgb - lo) / (hi - lo), 0, 1)


def main() -> int:
    inv = pd.read_csv(DATA / "scene_inventory_qc.csv")
    cache = {it["id"]: it for it in json.loads(
        (DATA / "inventory_raw.json").read_text()) if MGRS_TILE in it["id"]}
    s = sample_scenes(inv)
    print(f"stratified sample: {len(s)} scenes")
    print(f"  ACCEPT_BASELINE: {(s.qc_status=='ACCEPT_BASELINE').sum()}")
    print(f"  monsoon season : {(s.season=='monsoon').sum()}")
    print(f"  REJECT         : {(s.qc_status=='REJECT').sum()}")

    cols, rows = 6, int(np.ceil(len(s) / 6))
    fig, axes = plt.subplots(rows, cols, figsize=(cols * 2.6, rows * 3.0))
    axes = np.atleast_1d(axes).ravel()

    recs = []
    for i, (_, r) in enumerate(s.iterrows()):
        ax = axes[i]
        item = cache.get(r["scene_id"])
        img = rgb_panel(item) if item else None
        if img is None:
            ax.text(0.5, 0.5, "no data", ha="center", va="center")
        else:
            ax.imshow(img)
        obsc = float(r.get("scl_obscured", np.nan))
        ax.set_title(f"{r['date']}\n{r['qc_status']}\nobsc={obsc:.2f} "
                     f"veg={float(r.get('scl_vegetation',0)):.2f}", fontsize=7)
        ax.set_xticks([]); ax.set_yticks([])
        recs.append({
            "scene_id": r["scene_id"], "date": r["date"],
            "qc_status": r["qc_status"], "season": r["season"],
            "scl_obscured": obsc,
            "scl_vegetation": r.get("scl_vegetation"),
            "scl_dark_area": r.get("scl_dark_area"),
            "scl_cloud_low": r.get("scl_cloud_low"),
            "scl_water": r.get("scl_water"),
            "panel_ok": img is not None,
        })
    for j in range(len(s), len(axes)):
        axes[j].axis("off")

    fig.suptitle("SCL validation sample — Bellandur envelope true colour "
                 "(read from COGs, 2nd-98th pct stretch)", fontsize=10)
    fig.tight_layout(rect=[0, 0, 1, 0.98])
    out = FIGS / "scl_validation_contact_sheet.png"
    fig.savefig(out, dpi=110)
    plt.close(fig)
    print(f"\ncontact sheet -> {out}")

    df = pd.DataFrame(recs)
    df.to_csv(DATA / "scl_validation_sample.csv", index=False)
    print(f"sample table  -> {DATA/'scl_validation_sample.csv'}")
    print(f"\npanels rendered: {int(df.panel_ok.sum())}/{len(df)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
