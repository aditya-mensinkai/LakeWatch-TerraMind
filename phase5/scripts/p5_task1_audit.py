"""Phase 5 Task 1 — baseline scene selection and contamination audit.

Chooses the time split BEFORE any drift score exists, excludes scenes near the
dated Phase 0 events, renders every surviving candidate as a true-colour panel
with the token grid for visual review, and quantifies how much of the lake is
already mat-like in "normal" scenes.

Outputs:
  phase5/data/task1_candidates.csv     one row per candidate, with decisions
  phase5/data/task1_summary.json       counts, split, exclusion reasons
  phase5/figures/baseline_review_*.png visual review sheets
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

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
import p5lib as P                                          # noqa: E402

# chips that contain lake: 000 is almost all land (0 INTERIOR tokens)
LAKE_CHIPS = ["BEL_001_000", "BEL_001_001"]
PER_SHEET = 20


def rgb(chip_id, date):
    p = P.chip_path(chip_id, date)
    with rasterio.open(p) as src:
        a = src.read().astype(np.float32)
    img = a[[P.IDX["red"], P.IDX["green"], P.IDX["blue"]]]
    lo, hi = np.percentile(img, 2), np.percentile(img, 98)
    return np.clip((img - lo) / (hi - lo + 1e-9), 0, 1).transpose(1, 2, 0)


def draw_grid(ax, chip_id, tm):
    sub = tm[tm.chip_id == chip_id]
    ax.set_xticks([]); ax.set_yticks([])
    for k in range(15):
        ax.axvline(k * 16 - 0.5, color="white", lw=0.25, alpha=0.35)
        ax.axhline(k * 16 - 0.5, color="white", lw=0.25, alpha=0.35)
    inter = sub[sub["class"] == "INTERIOR"]
    for _, t in inter.iterrows():
        ax.add_patch(plt.Rectangle((t.tok_col * 16, t.tok_row * 16), 16, 16,
                                   fill=False, edgecolor="cyan", lw=0.5))


def main() -> int:
    rows = P.load_rows()
    tm = P.token_map()
    # cand_all keeps every (scene, chip) pair; `cand` is the scene-level view.
    # Collapsing to one chip per scene early silently dropped the 24 scenes
    # whose arbitrary surviving chip was the all-land BEL_000_000.
    cand_all = P.baseline_candidates(rows)
    cand = cand_all.drop_duplicates("scene_id").reset_index(drop=True)
    print(f"baseline candidates (ACCEPT_BASELINE, Oct-Feb, "
          f"{P.BASELINE_START}..{P.BASELINE_END}): {cand.scene_id.nunique()} scenes, "
          f"{len(cand_all)} scene-chip rows")
    cand["wy"] = cand.dt.apply(lambda d: d.year if d.month >= 10 else d.year - 1)
    print("\nper winter year:")
    print(cand.groupby("wy").size().to_string())

    # ---- contamination ----
    cont = P.event_contamination(cand)
    print(f"\nscenes within {P.EVENT_BUFFER_DAYS} days of a dated event: {len(cont)}")
    if len(cont):
        print(cont.to_string(index=False))
    dropped = set(cont.scene_id) if len(cont) else set()
    cand["event_drop"] = cand.scene_id.isin(dropped)

    # ---- indices / mat-like cover ----
    # NOTE: iterate over (scene, chip) pairs. An earlier version de-duplicated
    # to one row per scene, which kept an ARBITRARY chip -- 24 of 76 scenes kept
    # the all-land BEL_000_000 and were silently dropped from the statistics.
    print("\ncomputing per-token indices for all candidates ...")
    interior = tm[(tm["class"] == "INTERIOR") & tm.is_owned]
    idx_by_key = {}
    for key, grp in cand_all.groupby(["scene_id", "date"]):
        sid, date = key
        for cid in grp["chip_id"].unique():
            p = P.chip_path(cid, date)
            if not p.exists():
                continue
            with rasterio.open(p) as src:
                dn = src.read()
            idx_by_key[(cid, date)] = P.indices_from_chip(dn)
    print(f"  chips with indices: {len(idx_by_key)} "
          f"({len(cand_all)} scene-chip pairs expected)")

    rows_mat = []
    for key, grp in cand_all.groupby(["scene_id", "date"]):
        sid, date = key
        d_vals, ii_all = [], []
        for cid in grp["chip_id"].unique():
            d = idx_by_key.get((cid, date))
            if d is None:
                continue
            ii = interior[interior.chip_id == cid]["tok_index"].to_numpy()
            if not len(ii):
                continue
            d_vals.append(d)
            ii_all.append(ii)
        if not d_vals:
            continue
        mnd = np.concatenate([d["mndwi"][ii] for d, ii in zip(d_vals, ii_all)])
        ndv = np.concatenate([d["ndvi"][ii] for d, ii in zip(d_vals, ii_all)])
        fai = np.concatenate([d["fai"][ii] for d, ii in zip(d_vals, ii_all)])
        rows_mat.append({
            "scene_id": sid, "date": date, "n_tokens": int(len(ndv)),
            "mndwi_med": float(np.median(mnd)),
            "ndvi_med": float(np.median(ndv)),
            "fai_med": float(np.median(fai)),
            "frac_fai_pos": float((fai > 0).mean()),
            "frac_ndvi_gt_0p3": float((ndv > 0.3).mean()),
            "frac_veg_like": float(((ndv > 0.3) | (fai > 0)).mean()),
        })
    mat = pd.DataFrame(rows_mat)
    print("\n'mat-like' cover over INTERIOR tokens in NORMAL baseline scenes:")
    print(f"  scenes scored            : {len(mat)}")
    print(f"  median frac FAI>0        : {mat.frac_fai_pos.median():.3f} "
          f"(p10 {mat.frac_fai_pos.quantile(.1):.3f}, p90 {mat.frac_fai_pos.quantile(.9):.3f})")
    print(f"  median frac NDVI>0.3     : {mat.frac_ndvi_gt_0p3.median():.3f} "
          f"(p10 {mat.frac_ndvi_gt_0p3.quantile(.1):.3f}, p90 {mat.frac_ndvi_gt_0p3.quantile(.9):.3f})")
    print(f"  median frac veg-like     : {mat.frac_veg_like.median():.3f} "
          f"(p10 {mat.frac_veg_like.quantile(.1):.3f}, p90 {mat.frac_veg_like.quantile(.9):.3f})")
    print(f"  scenes with >50% veg-like: {int((mat.frac_veg_like>0.5).sum())}/{len(mat)}")

    # per sub-zone
    print("\nper sub-zone (median over scenes):")
    sz = []
    for z, g in interior.groupby("sub_zone"):
        vals = []
        for (cid, date), d in idx_by_key.items():
            ii = g[g.chip_id == cid]["tok_index"].to_numpy()
            if not len(ii):
                continue
            vals.append(float(((d["ndvi"][ii] > 0.3) | (d["fai"][ii] > 0)).mean()))
        if vals:
            sz.append({"sub_zone": z, "n_tokens": int(len(g)),
                       "median_veg_like_frac": float(np.median(vals)),
                       "n_scene_chips": len(vals)})
            print(f"  {z:12} tokens={len(g):3d}  median veg-like frac="
                  f"{np.median(vals):.3f}  (n={len(vals)})")
    pd.DataFrame(sz).to_csv(P.DATA / "task1_subzone_veglike.csv", index=False)

    # ---- visual review sheets ----
    print("\nrendering review sheets ...")
    keep = cand[~cand.event_drop].reset_index(drop=True)
    n_sheets = int(np.ceil(len(keep) / PER_SHEET))
    for s in range(n_sheets):
        chunk = keep[s * PER_SHEET:(s + 1) * PER_SHEET]
        fig, axes = plt.subplots(4, 5, figsize=(20, 13))
        for ax in axes.ravel():
            ax.axis("off")
        for j, (_, r) in enumerate(chunk.iterrows()):
            ax = axes.ravel()[j]
            imgs = [rgb(c, r["date"]) for c in LAKE_CHIPS]
            ax.imshow(np.concatenate(imgs, axis=1))
            draw_grid(ax, LAKE_CHIPS[0], tm)
            ax.set_title(f"{r['date']}  {r['platform']}  obsc={r['scl_obscured']:.2f}",
                         fontsize=7)
        fig.suptitle(f"Baseline review sheet {s+1}/{n_sheets} — BEL_001_000 | BEL_001_001, "
                     f"cyan = INTERIOR tokens", fontsize=10)
        fig.tight_layout(rect=[0, 0, 1, 0.98])
        out = P.FIGS / f"baseline_review_{s+1}.png"
        fig.savefig(out, dpi=100)
        plt.close(fig)
        print(f"  {out}")

    # ---- write decisions (visual pass fills 'visual' below) ----
    keep2 = keep.merge(mat, on=["scene_id", "date"], how="left")
    keep2["decision"] = np.where(keep2.event_drop, "drop", "keep")
    keep2["decision_reason"] = np.where(keep2.event_drop,
                                         "within event buffer", "candidate")
    keep2.to_csv(P.DATA / "task1_candidates.csv", index=False)

    summary = {
        "pilot_lake": P.LAKE,
        "baseline_fitting": [P.BASELINE_START, P.BASELINE_END],
        "holdout": [P.HOLDOUT_START, P.HOLDOUT_END],
        "gap": "2024-03-01..2024-09-30 (summer+monsoon; scored by neither)",
        "candidate_scenes": int(len(cand)),
        "event_excluded": int(len(dropped)),
        "final_baseline_scenes": int(len(keep)),
        "per_winter_year": {str(int(k)): int(v) for k, v in cand.groupby("wy").size().items()},
        "event_buffer_days": P.EVENT_BUFFER_DAYS,
        "mat_like": {
            "median_frac_fai_pos": float(mat.frac_fai_pos.median()),
            "median_frac_ndvi_gt_0p3": float(mat.frac_ndvi_gt_0p3.median()),
            "median_frac_veg_like": float(mat.frac_veg_like.median()),
            "scenes_gt_50pct_veglike": int((mat.frac_veg_like > 0.5).sum()),
            "n_scenes_scored": int(len(mat)),
        },
        "baseline_scene_dates": keep.date.tolist(),
    }
    (P.DATA / "task1_summary.json").write_text(json.dumps(summary, indent=1))
    print(f"\nsaved -> {P.DATA/'task1_summary.json'}")
    print(f"final baseline scenes: {len(keep)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())