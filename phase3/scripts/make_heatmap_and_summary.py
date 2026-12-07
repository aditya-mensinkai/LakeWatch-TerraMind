"""Generate heatmap figure and final summary JSON from QC CSV."""
import json, os
os.environ["AWS_NO_SIGN_REQUEST"] = "YES"
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd, numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(".")
DATA  = ROOT / "phase3" / "data"
FIGS  = ROOT / "phase3" / "figures"
FIGS.mkdir(parents=True, exist_ok=True)

inv_df = pd.read_csv(DATA / "scene_inventory_qc.csv")

# Heatmap: year × month, shade by n usable (ACCEPT_BASELINE)
accept = inv_df[inv_df["qc_status"].str.startswith("ACCEPT")].copy()
pivot = accept.groupby(["year","month"]).size().unstack(fill_value=0)
for m in range(1,13):
    if m not in pivot.columns: pivot[m] = 0
pivot = pivot[sorted(pivot.columns)]

# shade ACCEPT_BASELINE separately
base_pivot = inv_df[inv_df["qc_status"]=="ACCEPT_BASELINE"].groupby(
    ["year","month"]).size().unstack(fill_value=0)
for m in range(1,13):
    if m not in base_pivot.columns: base_pivot[m] = 0
base_pivot = base_pivot[sorted(base_pivot.columns)]

fig, axes = plt.subplots(2, 1, figsize=(14, 12))
for ax, pv, ttl, cmap in [
    (axes[0], base_pivot, "ACCEPT_BASELINE scenes per month (Bellandur = Varthur, tile 43PGQ)", "YlGn"),
    (axes[1], pivot,      "ALL ACCEPT (baseline + alert) scenes per month", "Blues"),
]:
    im = ax.imshow(pv.values, aspect="auto", cmap=cmap,
                   vmin=0, vmax=max(4, pv.values.max()))
    ax.set_xticks(range(12))
    ax.set_xticklabels(["Jan","Feb","Mar","Apr","May","Jun",
                        "Jul","Aug","Sep","Oct","Nov","Dec"])
    ax.set_yticks(range(len(pv)))
    ax.set_yticklabels(pv.index)
    for y in range(len(pv)):
        for m in range(12):
            v = int(pv.values[y,m])
            ax.text(m, y, str(v), ha="center", va="center",
                    fontsize=7, color="black" if v < 3 else "white")
    plt.colorbar(im, ax=ax, label="n scenes")
    ax.set_title(ttl)
    # shade summer (3-5) and monsoon (6-9) in background
    for m_idx in [2,3,4]:    ax.axvspan(m_idx-0.5, m_idx+0.5, color="yellow", alpha=0.1)
    for m_idx in [5,6,7,8]:  ax.axvspan(m_idx-0.5, m_idx+0.5, color="blue",   alpha=0.07)
fig.suptitle("LakeWatch Phase 3 — Sentinel-2 Availability 2017-2026\n"
             "(yellow=summer, blue=monsoon)", fontsize=11)
fig.tight_layout()
out = FIGS / "availability_heatmap.png"
fig.savefig(out, dpi=130, bbox_inches="tight")
print("saved", out)
plt.close(fig)

# Summary
base = inv_df[(inv_df["qc_status"]=="ACCEPT_BASELINE") & (inv_df["season"]=="baseline")].copy()
base["winter_year"] = base.apply(
    lambda r: r["year"] if r["month"]>=10 else r["year"]-1, axis=1)
bc = base.groupby("winter_year").size().to_dict()

accept_a = inv_df[inv_df["qc_status"].str.startswith("ACCEPT")].copy()
accept_a["date_dt"] = pd.to_datetime(accept_a["date"])
gaps = {}
for yr, grp in accept_a.groupby("year"):
    dates = sorted(grp["date_dt"].tolist())
    if len(dates) < 2: continue
    g = [(dates[i+1]-dates[i]).days for i in range(len(dates)-1)]
    gaps[int(yr)] = int(max(g))

chip_mb = 224*224*12*2/1024/1024
n_chips_written = 1485

summary = {
    "inventory_total": int(len(inv_df)),
    "date_range": f"{inv_df['date'].min()} to {inv_df['date'].max()}",
    "qc_summary": inv_df["qc_status"].value_counts().to_dict(),
    "accept_baseline": int((inv_df["qc_status"]=="ACCEPT_BASELINE").sum()),
    "accept_alert":    int((inv_df["qc_status"]=="ACCEPT_ALERT").sum()),
    "reject":          int((inv_df["qc_status"]=="REJECT").sum()),
    "baseline_window_start": base["date"].min(),
    "baseline_window_end":   base["date"].max(),
    "baseline_total_accept_baseline": int(len(base)),
    "baseline_counts_per_winter_year": {str(int(k)): int(v) for k,v in bc.items()},
    "longest_gap_per_year_days": {str(k): v for k,v in gaps.items()},
    "monsoon_accept": int(len(inv_df[(inv_df["season"]=="monsoon") & inv_df["qc_status"].str.startswith("ACCEPT")])),
    "monsoon_total":  int(len(inv_df[inv_df["season"]=="monsoon"])),
    "chips_written": n_chips_written,
    "chip_size_px": 224,
    "chip_size_m": 2240,
    "disk_accept_baseline_gb": round((inv_df["qc_status"]=="ACCEPT_BASELINE").sum()*6*chip_mb/3/1024, 2),
    "disk_all_accept_gb": round(inv_df["qc_status"].str.startswith("ACCEPT").sum()*6*chip_mb/3/1024, 2),
    "event_reachability": [
        {"date":"2015-05-01","type":"froth/fire","gap_days":10623,"note":"pre-S2B; first S2A scene 2015-06, L2A coverage unreliable before 2017","observability":"unobservable"},
        {"date":"2017-02-01","type":"fire","gap_days":10,"observability":"observable","days_before":8,"days_after":2},
        {"date":"2017-08-17","type":"froth","gap_days":180,"observability":"unobservable","note":"monsoon, 180d gap"},
        {"date":"2018-06-20","type":"hyacinth 60%","gap_days":100,"observability":"unobservable","note":"monsoon onset, 100d gap"},
        {"date":"2018-09-26","type":"froth","gap_days":30,"observability":"unobservable"},
        {"date":"2023-10-17","type":"fish_kill","gap_days":10,"observability":"observable","days_before":7,"days_after":3},
    ],
    "recipe_version": "v2.1.0",
    "collection": "sentinel-2-l2a",
    "built_utc": datetime.now(timezone.utc).isoformat(),
}
(DATA / "phase3_summary.json").write_text(json.dumps(summary, indent=1, default=str))
print("saved phase3/data/phase3_summary.json")

# print key numbers for report
print("\n=== KEY NUMBERS FOR REPORT ===")
print(json.dumps(summary, indent=1, default=str))
