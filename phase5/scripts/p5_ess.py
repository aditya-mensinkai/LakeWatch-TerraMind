"""Phase 5 pre-flight item 4 — effective sample size of the core token set.

The Task 1 report quoted "30 core tokens" and shares like 25/76 and 0/76.  The
review is right that those overstate the evidence: all core tokens sit in ONE
chip, are spatially adjacent, and are observed on the same dates, so the
effective sample is far below 30.  This script measures it instead of asserting
it, in three separate ways, because they answer different questions.

  (a) chip dimension      — how many independent locations?
  (b) token dimension     — how many independent tokens, given their correlation
                            across scenes (Kish design effect)
  (c) scene dimension     — how many independent scenes, given within-season
                            correlation, and what the interval widths become
                            under iid / moving-block / season-year bootstraps

Also quantifies the review's rule of thumb: one token moves a lake-level share
by 1/m.

NOTHING here reads the held-out period.

Outputs: phase5/data/ess.json, phase5/data/bootstrap_intervals.csv,
         phase5/figures/ess_token_correlation.png
"""
from __future__ import annotations

import json
import sys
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
N_BOOT = 5000
BLOCK_LENS = [1, 3, 5, 10]
LOW_REGIME = ["2020-21", "2021-22", "2022-23"]
HIGH_REGIME = ["2023-24"]


def core_selection(rule: str) -> gpd.GeoDataFrame:
    t = gpd.read_file(str(P.REGISTRY), layer="tokens")
    t = t[(t.lake == P.LAKE) & (t["class"] == "INTERIOR") & t.is_owned].copy()
    t["tok_index"] = t.tok_row.astype(int) * P.SIDES + t.tok_col.astype(int)
    if rule == "area95":
        return t[t.core_overlap >= 0.95]
    geo = gpd.read_file(str(P.REGISTRY), layer="geometries")
    core = geo[(geo.lake == P.LAKE) & (geo.kind == "core")].geometry.iloc[0]
    return t[gpd.GeoSeries(t.geometry, crs=t.crs).centroid.within(core)]


def indicator_matrix(sel: gpd.GeoDataFrame):
    """(n_scenes, n_tokens) water-like indicator, plus dates."""
    rows = P.load_rows()
    cand = P.baseline_candidates(rows).drop_duplicates("scene_id").copy()
    cand["dt"] = pd.to_datetime(cand["dt"])
    cand = cand.sort_values("dt")
    M, dates, sy = [], [], []
    for _, r in cand.iterrows():
        vals = []
        ok = False
        for cid, grp in sel.groupby("chip_id"):
            p = P.chip_path(cid, r["date"])
            if not p.exists():
                continue
            with rasterio.open(p) as src:
                dn = src.read()
            d = P.indices_from_chip(dn)
            ix = grp.tok_index.to_numpy()
            vals.append(((d["mndwi"][ix] > 0) & (d["ndvi"][ix] < 0.2)).astype(float))
            ok = True
        if ok:
            M.append(np.concatenate(vals))
            dates.append(r["date"])
            y = r["dt"].year if r["dt"].month >= 10 else r["dt"].year - 1
            sy.append(f"{y}-{str(y + 1)[2:]}")
    return np.array(M), np.array(dates), np.array(sy)


def kish_ess(corr: np.ndarray, m: int) -> float:
    off = corr[~np.eye(m, dtype=bool)]
    rbar = float(np.mean(off))
    deff = 1.0 + (m - 1) * rbar
    return m / deff, rbar, deff


def moving_block_boot(x: np.ndarray, block: int, rng, n_boot=N_BOOT):
    n = len(x)
    if block <= 1:
        return np.array([rng.choice(x, n, replace=True).mean() for _ in range(n_boot)])
    n_blocks = int(np.ceil(n / block))
    starts = np.arange(n - block + 1)
    out = np.empty(n_boot)
    for b in range(n_boot):
        s = rng.choice(starts, n_blocks, replace=True)
        idx = np.concatenate([np.arange(i, i + block) for i in s])[:n]
        out[b] = x[idx].mean()
    return out


def main() -> int:
    rng = np.random.default_rng(SEED)
    out, table = {}, []

    for rule in ["area95", "centroid"]:
        sel = core_selection(rule)
        M, dates, syt = indicator_matrix(sel)
        n_scenes, n_tok = M.shape
        f = M.mean(axis=1)                       # per-scene lake-level share

        # ---- (a) chip dimension ----
        chips = sorted(sel.chip_id.unique())

        # ---- (b) token dimension ----
        c = np.corrcoef(M, rowvar=False)
        ess_tok, rbar, deff_tok = kish_ess(c, n_tok)

        # ---- (c) scene dimension: ICC within season-year ----
        sy_codes = {s: i for i, s in enumerate(sorted(set(syt)))}
        codes = np.array([sy_codes[s] for s in syt])
        grand = f.mean()
        ss_between = sum(len(f[codes == g]) * (f[codes == g].mean() - grand) ** 2
                         for g in set(codes))
        ss_within = sum(((f[codes == g] - f[codes == g].mean()) ** 2).sum()
                        for g in set(codes))
        ms_b = ss_between / (len(set(codes)) - 1)
        ms_w = ss_within / (n_scenes - len(set(codes)))
        m_bar = n_scenes / len(set(codes))
        icc = max(0.0, (ms_b - ms_w) / (ms_b + (m_bar - 1) * ms_w))
        deff_scene = 1 + (m_bar - 1) * icc
        ess_scene = n_scenes / deff_scene

        # ---- bootstrap intervals under three resampling schemes ----
        lo_hi = {}
        for L in BLOCK_LENS:
            bs = moving_block_boot(f, L, rng)
            lo_hi[L] = (float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5)),
                        float(bs.std()))
        # season-year blocks: resample whole season-years
        sy_list = sorted(set(syt))
        bs_sy = np.empty(N_BOOT)
        for b in range(N_BOOT):
            pick = rng.choice(len(sy_list), len(sy_list), replace=True)
            bs_sy[b] = np.concatenate([f[syt == sy_list[i]] for i in pick]).mean()
        lo_hi["season_year"] = (float(np.percentile(bs_sy, 2.5)),
                                float(np.percentile(bs_sy, 97.5)), float(bs_sy.std()))

        # naive binomial, as if the 22*11 observations were independent
        p = float(f.mean())
        n_naive = n_scenes * n_tok
        se_naive = np.sqrt(p * (1 - p) / n_naive)
        naive = (p - 1.96 * se_naive, p + 1.96 * se_naive, se_naive)

        # ---- regime contrast: low regime vs 2023-24, block bootstrapped ----
        low = np.isin(syt, LOW_REGIME)
        high = np.isin(syt, HIGH_REGIME)
        d_obs = float(f[high].mean() - f[low].mean())
        d_boot = np.empty(N_BOOT)
        for b in range(N_BOOT):
            dl = moving_block_boot(f[low], 5, rng, 1)[0]
            dh = moving_block_boot(f[high], 5, rng, 1)[0]
            d_boot[b] = dh - dl

        out[rule] = {
            "n_tokens": int(n_tok), "n_scenes": int(n_scenes), "chips": chips,
            "chip_level_replicates": len(chips),
            "token_dim": {"mean_token_corr": rbar, "design_effect": deff_tok,
                          "effective_tokens": ess_tok},
            "scene_dim": {"icc_within_season_year": icc,
                          "mean_scenes_per_season_year": m_bar,
                          "design_effect": deff_scene,
                          "effective_scenes": ess_scene},
            "intervals_lake_mean": {
                "naive_binomial": naive,
                "iid_scene_bootstrap": lo_hi[1],
                "block3": lo_hi[3], "block5": lo_hi[5], "block10": lo_hi[10],
                "season_year_blocks": lo_hi["season_year"],
            },
            "one_token_moves_share_by": 1.0 / n_tok,
            "recovery_contrast_2023_24_minus_2020_23": {
                "observed": d_obs,
                "ci95_block5": [float(np.percentile(d_boot, 2.5)),
                                float(np.percentile(d_boot, 97.5))],
                "P_gt_0": float((d_boot > 0).mean()),
            },
        }

        print(f"\n=== core selection '{rule}': {n_tok} tokens, {n_scenes} scenes, "
              f"chips={chips} ===")
        print(f"  (a) chip-level replicates            : {len(chips)}")
        print(f"  (b) mean token-token corr            : {rbar:.3f}")
        print(f"      design effect / effective tokens  : {deff_tok:.2f} / "
              f"{ess_tok:.1f}  (nominal {n_tok})")
        print(f"  (c) ICC within season-year           : {icc:.3f}")
        print(f"      design effect / effective scenes  : {deff_scene:.2f} / "
              f"{ess_scene:.1f}  (nominal {n_scenes})")
        print(f"  one token moves the share by         : {1/n_tok*100:.1f} pp")
        print("  interval for the lake mean (width):")
        for nm, v in [("naive binomial", naive), ("iid scenes", lo_hi[1]),
                      ("block 3", lo_hi[3]), ("block 5", lo_hi[5]),
                      ("block 10", lo_hi[10]), ("season-year blocks", lo_hi["season_year"])]:
            print(f"    {nm:20} [{v[0]:+.3f}, {v[1]:+.3f}]  width {v[1]-v[0]:.3f}")
        print(f"  recovery contrast 2023-24 minus 2020-23: {d_obs:+.3f} "
              f"[{np.percentile(d_boot,2.5):+.3f}, {np.percentile(d_boot,97.5):+.3f}]  "
              f"P(>0)={float((d_boot>0).mean()):.3f}")
        table.append({"token_set": rule, "n_tokens": n_tok, "n_scenes": n_scenes,
                      "effective_tokens": ess_tok, "effective_scenes": ess_scene,
                      "contrast": d_obs,
                      "contrast_lo": float(np.percentile(d_boot, 2.5)),
                      "contrast_hi": float(np.percentile(d_boot, 97.5))})

        if rule == "area95":
            fig, ax = plt.subplots(figsize=(6.4, 5.6))
            im = ax.imshow(c, vmin=-1, vmax=1, cmap="RdBu_r")
            ax.set_title(f"token-token correlation across {n_scenes} scenes\n"
                         f"{n_tok} core tokens, mean off-diagonal r = {rbar:.2f}",
                         fontsize=9)
            fig.colorbar(im, ax=ax, shrink=0.8)
            fig.tight_layout()
            fig.savefig(P.FIGS / "ess_token_correlation.png", dpi=110)
            plt.close(fig)

    (P.DATA / "ess.json").write_text(json.dumps(out, indent=1))
    pd.DataFrame(table).to_csv(P.DATA / "bootstrap_intervals.csv", index=False)
    print(f"\nsaved -> {P.DATA/'ess.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
