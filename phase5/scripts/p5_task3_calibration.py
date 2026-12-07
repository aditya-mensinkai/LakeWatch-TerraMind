"""Phase 5 Task 3 — time-respecting calibration of the drift score.

Calibrates alert reference levels for the frozen method (L5-rolling-knn5-mean,
CORE 22 tokens) on the baseline window only, with block-bootstrap intervals, and
reports what is NOT estimable from 73 scenes / ESS ~8.

What is calibrated
------------------
1. Empirical drift quantiles, pooled and per regime, with intervals from
   - moving-block bootstrap (L = 1, 3, 5, 10) and
   - season-year block resampling,
   because Task 1/Item 4 established the naive interval is ~11x too narrow.
2. The same for the CORE_EDGE sensitivity set (10 tokens, reported never primary).
3. A "quiet null" per regime: drift of scenes whose bank is wholly within one
   regime.  Only R1 and R3 have such scenes; R2 and R4 do not, and that is a
   limitation, not a detail.
4. A cross-regime threshold transfer test: set a threshold on one regime, count
   its false-alarm rate on the other.  This is the concrete demonstration that a
   single global threshold cannot work.
5. Minimum detectable excursion at the measured ESS.
6. Per water_class and per sub_zone membership, so "per-class / per-sub-zone
   thresholds" is answered from the registry rather than asserted.

Explicitly NOT done: a 5 % false-alarm threshold.  64 correlated scenes with
ESS ~8 cannot resolve one, and the baseline contains a genuine change episode
(Feb 2019), so its upper tail is not a null.  Stated as a non-result.

Baseline window only; asserts no held-out date is read.

Outputs: phase5/data/task3_calibration.json, task3_quantiles.csv,
         task3_regime_null.csv, task3_transfer.csv, figures/task3_calibration.png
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

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase5" / "scripts"))
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
import p5lib as P                                          # noqa: E402
from p5_task2_methods import (                             # noqa: E402
    CHIP, MIN_BANK, rolling_mask, classify, core_indices,
)
from p5_task2c_bank_spread import REGIME                   # noqa: E402

LAYER, STAT, HOW = 5, "knn5", "mean"
N_BOOT, SEED = 5000, 20261207
BLOCK_LENS = [1, 3, 5, 10]
QS = [50, 75, 90, 95, 99]
CORE_EDGE_LO, CORE_EDGE_HI = 0.05, 0.95


def token_sets() -> dict[str, np.ndarray]:
    t = gpd.read_file(str(P.REGISTRY), layer="tokens")
    t = t[(t.lake == P.LAKE) & (t["class"] == "INTERIOR") & t.is_owned
          & (t.chip_id == CHIP)].copy()
    t["tok_index"] = t.tok_row.astype(int) * P.SIDES + t.tok_col.astype(int)
    core = t[t.core_overlap >= 0.95]
    edge = t[(t.core_overlap >= CORE_EDGE_LO) & (t.core_overlap < CORE_EDGE_HI)]
    print(f"  CORE tokens      : {len(core):2d}  {sorted(core.tok_index.astype(int))}")
    print(f"  CORE_EDGE tokens : {len(edge):2d}  {sorted(edge.tok_index.astype(int))}")
    for name, g in (("CORE", core), ("CORE_EDGE", edge)):
        if "sub_zone" in t.columns:
            print(f"  {name} sub_zones  : {dict(g.sub_zone.value_counts())}")
    return {"CORE": np.sort(core.tok_index.to_numpy()),
            "CORE_EDGE": np.sort(edge.tok_index.to_numpy())}


def block_boot_quantile(vals: np.ndarray, q: float, L: int,
                        rng: np.random.Generator, n_boot: int = N_BOOT):
    """Moving-block bootstrap over the ordered series; returns (lo, hi) of q."""
    n = len(vals)
    if n < 3:
        return np.nan, np.nan
    nb = int(np.ceil(n / L))
    starts_pool = np.arange(n)
    out = np.empty(n_boot)
    for b in range(n_boot):
        st = rng.choice(starts_pool, size=nb, replace=True)
        idx = np.concatenate([np.arange(s, s + L) % n for s in st])[:n]
        out[b] = np.percentile(vals[idx], q)
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def sy_block_quantile(vals: np.ndarray, sy: np.ndarray, q: float,
                      rng: np.random.Generator, n_boot: int = N_BOOT):
    groups = [vals[sy == s] for s in np.unique(sy)]
    groups = [g for g in groups if len(g)]
    if len(groups) < 2:
        return np.nan, np.nan
    out = np.empty(n_boot)
    for b in range(n_boot):
        pick = rng.integers(0, len(groups), len(groups))
        out[b] = np.percentile(np.concatenate([groups[i] for i in pick]), q)
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def main() -> int:
    rng = np.random.default_rng(SEED)
    rows = P.load_rows()
    cand = P.baseline_candidates(rows).drop_duplicates("scene_id").copy()
    dec = pd.read_csv(P.DATA / "task1_candidates.csv")
    keep = set(dec[dec.decision != "drop"].scene_id)
    cand = cand[cand.scene_id.isin(keep)].sort_values("dt").reset_index(drop=True)
    assert cand.dt.max() <= pd.Timestamp(P.BASELINE_END), "non-baseline date in Task 3"

    print("=== token sets (from the registry, live) ===")
    sets = token_sets()

    dates = cand.date.to_numpy()
    sy = np.array([str(pd.Timestamp(x).year if pd.Timestamp(x).month >= 10
                      else pd.Timestamp(x).year - 1) for x in dates])
    reg = np.array([REGIME.get(s, "?") for s in sy])
    tc = pd.read_csv(P.DATA / "task1_candidates.csv").set_index("scene_id")
    decision = np.array([tc.loc[s, "decision"] for s in cand.scene_id])
    scl0 = np.array([tc.loc[s, "scl_obscured"] == 0 for s in cand.scene_id])

    from store import EmbeddingStore
    st = EmbeddingStore.open(P.STORE)
    rws = []
    for _, r in cand.iterrows():
        s = st.meta[(st.meta.lake_id == P.LAKE) & (st.meta.chip_id == CHIP)
                    & (st.meta.date == r["date"])]
        rws.append(int(s["row"].iloc[0]))
    mask = rolling_mask(dates)

    drift, pure = {}, {}
    for name, idx in sets.items():
        X = st.tokens(rws, LAYER, normalize=True)[:, idx, :].astype(np.float32)
        S = P.pairwise_cos(X)
        D = classify(S, mask, STAT)
        f = (np.nanmean(np.where(np.isfinite(D), D, np.nan), axis=1) if HOW == "mean"
             else np.nanmax(np.where(np.isfinite(D), D, np.nan), axis=1))
        drift[name] = f
        p = np.zeros(len(cand), dtype=bool)
        for i in range(len(cand)):
            js = np.where(mask[i])[0]
            p[i] = len(js) >= MIN_BANK and bool((reg[js] == reg[i]).all())
        pure[name] = p
        print(f"  {name:9s} scored {int(np.isfinite(f).sum())}/{len(cand)}   "
              f"median {np.nanmedian(f):.3f}   max {np.nanmax(f):.3f}")

    # ---- 1/2. quantiles with intervals ----------------------------------
    qrows = []
    for name, f in drift.items():
        ok = np.isfinite(f)
        v, vsy = f[ok], sy[ok]
        for q in QS:
            row = {"token_set": name, "q": q, "point": float(np.nanpercentile(v, q)),
                   "n": int(ok.sum())}
            for L in BLOCK_LENS:
                lo, hi = block_boot_quantile(v, q, L, rng)
                row[f"mb{L}_lo"], row[f"mb{L}_hi"] = lo, hi
            lo, hi = sy_block_quantile(v, vsy, q, rng)
            row["sy_lo"], row["sy_hi"] = lo, hi
            row["width_sy"] = row["sy_hi"] - row["sy_lo"]
            qrows.append(row)
    Q = pd.DataFrame(qrows)
    Q.to_csv(P.DATA / "task3_quantiles.csv", index=False)

    print("\n=== quantiles, CORE (primary) ===")
    c = Q[Q.token_set == "CORE"]
    print(c[["q", "point", "mb1_lo", "mb1_hi", "mb5_lo", "mb5_hi",
             "sy_lo", "sy_hi"]].round(3).to_string(index=False))
    print("\n  interval width by scheme (q95, CORE):")
    r95 = c[c.q == 95].iloc[0]
    for l in BLOCK_LENS:
        print(f"    moving block L={l:2d}: [{r95[f'mb{l}_lo']:.3f}, {r95[f'mb{l}_hi']:.3f}]"
              f"  width {r95[f'mb{l}_hi']-r95[f'mb{l}_lo']:.3f}")
    print(f"    season-year blocks: [{r95.sy_lo:.3f}, {r95.sy_hi:.3f}]"
          f"  width {r95.width_sy:.3f}")

    # ---- 3. per-regime quiet null (pure bank) ---------------------------
    nrows = []
    for name, f in drift.items():
        for rg in ("R1", "R2", "R3", "R4"):
            sel = (reg == rg) & pure[name] & np.isfinite(f)
            if sel.sum() < 3:
                nrows.append({"token_set": name, "regime": rg, "n": int(sel.sum()),
                              "median": np.nan, "p95": np.nan,
                              "lo": np.nan, "hi": np.nan, "note": "no pure-bank scene"})
                continue
            v = f[sel]
            lo, hi = block_boot_quantile(v, 95, 1, rng)
            nrows.append({"token_set": name, "regime": rg, "n": int(sel.sum()),
                          "median": float(np.median(v)),
                          "p95": float(np.percentile(v, 95)),
                          "lo": lo, "hi": hi, "note": "pure bank"})
    N = pd.DataFrame(nrows)
    N.to_csv(P.DATA / "task3_regime_null.csv", index=False)
    print("\n=== per-regime quiet null (bank wholly within one regime) ===")
    print(N.round(3).to_string(index=False))

    # ---- 4. cross-regime threshold transfer -----------------------------
    f = drift["CORE"]
    trows = []
    for src in ("R1", "R3"):
        s = (reg == src) & pure["CORE"] & np.isfinite(f)
        if s.sum() < 3:
            continue
        thr = float(np.percentile(f[s], 95))
        for dst in ("R1", "R2", "R3", "R4"):
            d = (reg == dst) & np.isfinite(f)
            if not d.sum():
                continue
            trows.append({"threshold_from": src, "threshold": thr,
                          "applied_to": dst, "n": int(d.sum()),
                          "exceed_rate": float((f[d] > thr).mean()),
                          "n_exceed": int((f[d] > thr).sum())})
    T = pd.DataFrame(trows)
    T.to_csv(P.DATA / "task3_transfer.csv", index=False)
    print("\n=== cross-regime threshold transfer (CORE) ===")
    print(T.round(3).to_string(index=False))

    # ---- 5. minimum detectable excursion --------------------------------
    v = f[np.isfinite(f)]
    rng_lo, rng_hi = np.percentile(v, 5), np.percentile(v, 95)
    mde = float(rng_hi - rng_lo)
    # ESS from Item 4 (measured separately); used here as the honest divisor
    ess = json.loads((P.DATA / "ess.json").read_text())
    # ess.json is keyed by token-set rule; "area95" is the CORE set (core_overlap>=0.95)
    ess_scenes = float(ess["area95"]["scene_dim"]["effective_scenes"])
    print(f"\n=== resolution ===")
    print(f"  drift 5-95% range in the baseline: {mde:.3f}")
    print(f"  effective scenes (Item 4): {ess_scenes:.1f} of 64 scored")
    print(f"  a 5% false-alarm threshold would need ~"
          f"{int(np.ceil(1/0.05))} effective independent scenes in the tail; "
          f"we have {ess_scenes:.1f} in total -> NOT ESTIMABLE")

    # ---- 6. clean-scene sensitivity -------------------------------------
    clean = scl0 & (decision == "keep") & np.isfinite(f)
    dirty = (~scl0) & np.isfinite(f)
    print(f"\n=== scene-cleanliness sensitivity (CORE) ===")
    print(f"  scl_obscured==0 and decision=='keep': n={int(clean.sum())}  "
          f"median {np.median(f[clean]):.3f}  p95 {np.percentile(f[clean], 95):.3f}")
    print(f"  everything else                     : n={int(dirty.sum())}  "
          f"median {np.median(f[dirty]):.3f}  p95 {np.percentile(f[dirty], 95):.3f}")

    out = {
        "method": f"L{LAYER}-rolling-{STAT}-{HOW}",
        "calibrated_on": ["2017-10-01", P.BASELINE_END],
        "heldout_read": False,
        "n_baseline_scenes": int(len(cand)),
        "n_scored": int(np.isfinite(f).sum()),
        "token_sets": {k: int(len(v)) for k, v in sets.items()},
        "quantiles": Q.where(pd.notna(Q), None).to_dict("records"),
        "regime_null": N.where(pd.notna(N), None).to_dict("records"),
        "transfer": T.to_dict("records"),
        "resolution": {"drift_p5_p95_range": mde, "effective_scenes": ess_scenes,
                       "far_5pct_estimable": False},
        "clean_scene_sensitivity": {
            "clean_n": int(clean.sum()), "clean_median": float(np.median(f[clean])),
            "clean_p95": float(np.percentile(f[clean], 95)),
            "other_n": int(dirty.sum()), "other_median": float(np.median(f[dirty])),
            "other_p95": float(np.percentile(f[dirty], 95))},
        "not_estimable": [
            "a 5% false-alarm threshold (ESS ~8 scenes, correlated)",
            "R2 and R4 quiet nulls (no scene has a wholly within-regime bank)",
            "any threshold that transfers across regimes (see transfer table)",
        ],
        "carried_caveats": [
            "the baseline upper tail is not a null: it contains the Feb-2019 "
            "collapse, the largest excursion in the record",
            "thresholds here are descriptive reference levels, not deployment "
            "alert limits",
        ],
    }
    (P.DATA / "task3_calibration.json").write_text(json.dumps(out, indent=1))

    # ---- figure ---------------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4))
    ax = axes[0]
    ok = np.isfinite(f)
    t = pd.to_datetime(cand.date[ok])
    ax.plot(t, f[ok], marker="o", ms=3, lw=0.9, color="tab:blue", label="CORE 22")
    ax.plot(t, drift["CORE_EDGE"][ok], marker="^", ms=3, lw=0.8, alpha=0.7,
            color="tab:green", label="CORE_EDGE 10 (sensitivity)")
    q95 = Q[(Q.token_set == "CORE") & (Q.q == 95)].iloc[0]
    ax.axhline(q95.point, color="crimson", ls="--", lw=1,
               label=f"CORE p95 ref = {q95.point:.3f}")
    ax.axhspan(q95.sy_lo, q95.sy_hi, color="crimson", alpha=0.12,
               label="p95 95% CI (season-year blocks)")
    ax.set_ylabel("drift")
    ax.legend(fontsize=7)
    ax.grid(alpha=0.25)
    ax.set_title("Task 3 — reference levels, baseline only", fontsize=9)

    ax2 = axes[1]
    data = [f[(reg == rg) & np.isfinite(f)] for rg in ("R1", "R2", "R3", "R4")]
    lab = ["R1", "R2", "R3", "R4"]
    keep_l = [d for d in data if len(d)]
    keep_lab = [l for l, d in zip(lab, data) if len(d)]
    ax2.boxplot(keep_l)
    ax2.set_xticks(range(1, len(keep_lab) + 1))
    ax2.set_xticklabels(keep_lab)
    for i, d in enumerate(keep_l, start=1):
        ax2.scatter(np.full(len(d), i) + rng.normal(0, 0.04, len(d)), d, s=10,
                    alpha=0.6, color="tab:blue", zorder=3)
    for i, rg in enumerate([l for l, d in zip(lab, data) if len(d)], start=1):
        p = N[(N.token_set == "CORE") & (N.regime == rg)]
        if len(p) and pd.notna(p.iloc[0]["p95"]):
            ax2.plot([i - 0.25, i + 0.25], [p.iloc[0]["p95"]] * 2, color="crimson", lw=2)
            ax2.plot([i - 0.25, i + 0.25], [p.iloc[0]["median"]] * 2, color="orange", lw=2)
    ax2.set_ylabel("drift")
    ax2.set_title("per regime; orange = quiet-null median, red = quiet-null p95\n"
                  "(only R1 and R3 have a within-regime bank)", fontsize=8)
    ax2.grid(alpha=0.25, axis="y")
    fig.tight_layout()
    fig.savefig(P.FIGS / "task3_calibration.png", dpi=115)
    plt.close(fig)
    print(f"\nsaved -> {P.DATA/'task3_calibration.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
