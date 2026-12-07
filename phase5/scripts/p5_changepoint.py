"""Phase 5 pre-flight item 2 — change-point analysis on the index series.

The Task 1 decision rule grouped the baseline by calendar year and I then
described "2020-2024" as one regime.  That was eyeballing yearly medians.  This
script does it properly:

  * observations are grouped by SEASON-YEAR (Oct-Feb), as asked, so a single
    Oct-Feb season is never split across two calendar years
  * the break is chosen by exhaustive-search binary segmentation with a BIC
    penalty, not by looking at a table
  * uncertainty comes from a block bootstrap over scenes WITHIN season-year
    (scenes in one season are the correlated unit, not the season-year mean)
  * three token sets and two statistics are run, so the answer is only believed
    if it does not depend on the choice

Statistics: (a) water-like fraction of the core tokens (MNDWI>0 & NDVI<0.2),
(b) median core NDVI.  The second matters because (a) is a threshold and (b) is
not: if only the thresholded statistic breaks, the "change" may be an artefact
of the threshold.

NOTHING here reads the held-out period (>= 2024-10-01).

Outputs:
  phase5/data/changepoint_seasonyear.csv   per season-year values
  phase5/data/changepoint_model.json       selected model, boundary posterior
  phase5/figures/changepoint.png
"""
from __future__ import annotations

import json
import sys
from itertools import combinations
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
import p5lib as P                                          # noqa: E402

SEED = 20261207
N_BOOT = 2000
MAX_K = 3                     # at most 3 breaks in 7 season-years


# --------------------------------------------------------------------------
# token sets
# --------------------------------------------------------------------------

def token_sets() -> dict[str, pd.DataFrame]:
    t = gpd.read_file(str(P.REGISTRY), layer="tokens")
    t = t[(t.lake == P.LAKE) & (t["class"] == "INTERIOR") & t.is_owned].copy()
    geo = gpd.read_file(str(P.REGISTRY), layer="geometries")
    core = geo[(geo.lake == P.LAKE) & (geo.kind == "core")].geometry.iloc[0]
    t["centroid_in_core"] = gpd.GeoSeries(t.geometry, crs=t.crs).centroid.within(core)
    t["tok_index"] = t.tok_row.astype(int) * P.SIDES + t.tok_col.astype(int)
    return {
        "core_area95": t[t.core_overlap >= 0.95],      # registry convention
        "core_centroid": t[t.centroid_in_core],        # what Phase 5 Task 1 used
        "interior_all": t,                             # includes the land tokens
    }


# --------------------------------------------------------------------------
# change-point machinery
# --------------------------------------------------------------------------

def segment_costs(y: np.ndarray) -> np.ndarray:
    """cost[i][j] = SSE of y[i:j] around its own mean."""
    n = len(y)
    c = np.full((n + 1, n + 1), np.inf)
    for i in range(n):
        for j in range(i + 1, n + 1):
            seg = y[i:j]
            c[i, j] = float(((seg - seg.mean()) ** 2).sum())
    return c


def best_partition(y: np.ndarray, k: int) -> tuple[float, tuple[int, ...]]:
    """Exhaustive best k-break partition of y.  Returns (RSS, break positions)."""
    n = len(y)
    cost = segment_costs(y)
    if k == 0:
        return cost[0, n], ()
    best = (np.inf, ())
    for cuts in combinations(range(1, n), k):
        edges = (0,) + cuts + (n,)
        s = sum(cost[edges[i], edges[i + 1]] for i in range(len(edges) - 1))
        if s < best[0]:
            best = (s, cuts)
    return best


def bic(y: np.ndarray, k: int) -> tuple[float, tuple[int, ...]]:
    n = len(y)
    rss, cuts = best_partition(y, k)
    if rss <= 0:
        rss = 1e-12
    # each segment: 1 mean; plus 1 variance term overall
    n_params = (k + 1) + 1
    return n * np.log(rss / n) + n_params * np.log(n), cuts


def select_model(y: np.ndarray, max_k: int = MAX_K):
    scores, cuts = [], []
    for k in range(max_k + 1):
        b, c = bic(y, k)
        scores.append(b); cuts.append(c)
    k = int(np.argmin(scores))
    return k, cuts[k], scores


# --------------------------------------------------------------------------
# data assembly
# --------------------------------------------------------------------------

def build_series():
    rows = P.load_rows()
    cand = P.baseline_candidates(rows).drop_duplicates("scene_id").copy()
    cand["dt"] = pd.to_datetime(cand["dt"])
    ts = token_sets()

    out = {}
    for name, sel in ts.items():
        per_scene = []
        for _, r in cand.iterrows():
            vals_w, vals_n = [], []
            for cid, grp in sel.groupby("chip_id"):
                p = P.chip_path(cid, r["date"])
                if not p.exists():
                    continue
                with rasterio.open(p) as src:
                    dn = src.read()
                d = P.indices_from_chip(dn)
                ix = grp.tok_index.to_numpy()
                vals_w.append(((d["mndwi"][ix] > 0) & (d["ndvi"][ix] < 0.2)).astype(float))
                vals_n.append(d["ndvi"][ix])
            if not vals_w:
                continue
            w = np.concatenate(vals_w)
            n = np.concatenate(vals_n)
            per_scene.append({
                "scene_id": r["scene_id"], "date": r["date"], "dt": r["dt"],
                "water_frac": float(w.mean()),
                "ndvi_med": float(np.median(n)),
            })
        df = pd.DataFrame(per_scene).sort_values("dt").reset_index(drop=True)
        # season-year: Oct 2017 - Feb 2018 -> "2017-18"
        df["sy_start"] = df.dt.apply(lambda d: d.year if d.month >= 10 else d.year - 1)
        df["sy"] = df.sy_start.apply(lambda y: f"{y}-{str(y+1)[2:]}")
        out[name] = df
    return out


def main() -> int:
    rng = np.random.default_rng(SEED)
    series = build_series()

    result = {}
    fig, axes = plt.subplots(len(series), 2, figsize=(13, 3.2 * len(series)))
    report_rows = []

    for row_i, (name, df) in enumerate(series.items()):
        sys_order = sorted(df.sy.unique())
        groups = {s: df[df.sy == s] for s in sys_order}

        for col_i, stat in enumerate(["water_frac", "ndvi_med"]):
            mu = np.array([groups[s][stat].mean() for s in sys_order])
            se = np.array([groups[s][stat].std(ddof=1) / np.sqrt(len(groups[s]))
                           if len(groups[s]) > 1 else 0.0 for s in sys_order])
            k, cuts, scores = select_model(mu)

            # ---- block bootstrap over scenes within season-year ----
            boot_k = np.zeros(N_BOOT, dtype=int)
            boot_cuts = np.zeros((N_BOOT, len(sys_order) - 1), dtype=bool)
            boot_mu = np.zeros((N_BOOT, len(sys_order)))
            for b in range(N_BOOT):
                yb = np.array([
                    rng.choice(groups[s][stat].to_numpy(), size=len(groups[s]),
                               replace=True).mean() for s in sys_order])
                boot_mu[b] = yb
                kb, cb, _ = select_model(yb)
                boot_k[b] = kb
                if kb >= 1:
                    for c in cb:
                        boot_cuts[b, c - 1] = True
            pk = {int(j): float((boot_k == j).mean()) for j in range(MAX_K + 1)}
            pcut = {f"{sys_order[i]}|{sys_order[i+1]}": float(boot_cuts[:, i].mean())
                    for i in range(len(sys_order) - 1)}

            result[f"{name}:{stat}"] = {
                "n_tokens": int(len(token_sets()[name])),
                "season_years": sys_order,
                "n_scenes_per_sy": {s: int(len(groups[s])) for s in sys_order},
                "sy_mean": mu.tolist(),
                "sy_se": se.tolist(),
                "selected_k": int(k),
                # a cut at position c separates [0..c-1] from [c..], i.e. it falls
                # between season-year c-1 and season-year c
                "selected_breaks": [sys_order[c - 1] + f"|{sys_order[c]}" for c in cuts],
                "bic": scores,
                "boot_P_k": pk,
                "boot_P_break_after": pcut,
                "boot_mean_ci": {
                    s: [float(np.percentile(boot_mu[:, i], 2.5)),
                        float(np.percentile(boot_mu[:, i], 97.5))]
                    for i, s in enumerate(sys_order)},
            }
            report_rows.append({
                "token_set": name, "stat": stat, "k": k,
                "breaks": ";".join(result[f"{name}:{stat}"]["selected_breaks"]) or "none",
                "P(k>=1)": 1 - pk[0],
                **{f"mu_{s}": round(mu[i], 3) for i, s in enumerate(sys_order)},
            })

            ax = axes[row_i, col_i]
            ax.errorbar(range(len(sys_order)), mu, yerr=1.96 * se, marker="o",
                        capsize=3, lw=1.2)
            if k >= 1:
                for c in cuts:
                    ax.axvline(c - 0.5, color="crimson", ls="--", lw=1.2)
            ax.set_xticks(range(len(sys_order)))
            ax.set_xticklabels(sys_order, rotation=45, fontsize=7)
            ax.set_title(f"{name} | {stat}  (k={k}, P(k>=1)={1-pk[0]:.2f})", fontsize=8)
            ax.grid(alpha=0.25)
    fig.suptitle("Season-year index series, BIC change-point model, "
                 "95% bootstrap error bars (baseline window only)", fontsize=10)
    fig.tight_layout(rect=[0, 0, 1, 0.97])
    fig.savefig(P.FIGS / "changepoint.png", dpi=110)
    plt.close(fig)

    tab = pd.DataFrame(report_rows)
    tab.to_csv(P.DATA / "changepoint_seasonyear.csv", index=False)
    (P.DATA / "changepoint_model.json").write_text(json.dumps(result, indent=1))

    print(tab.to_string(index=False))
    print("\n--- break-location posterior (P(break between season i and i+1)) ---")
    for name in series:
        for stat in ["water_frac", "ndvi_med"]:
            r = result[f"{name}:{stat}"]
            top = sorted(r["boot_P_break_after"].items(), key=lambda kv: -kv[1])[:3]
            print(f"  {name:14} {stat:10} k={r['selected_k']}  " +
                  "  ".join(f"{k}={v:.2f}" for k, v in top))
    print(f"\nsaved -> {P.DATA/'changepoint_model.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
