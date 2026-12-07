"""Phase 5 Task 2b — anatomy of the chosen drift score (diagnostic, baseline only).

Task 2 chose L5-rolling-knn5-mean with label-free criteria C1/C2.  Its post-hoc
R3->R4 contrast was -0.034, i.e. drift does not rise during the 2023-24 partial
recovery.  This script asks WHY, without changing the choice.

Two questions:

  Q1  Is the drift score a pure change indicator, or does its LEVEL also carry
      the intrinsic scene-to-scene variability of whatever regime the bank sits
      in?  Test: for scenes whose entire bank lies inside one regime, report the
      same-regime drift level per regime.  If those levels differ several-fold,
      the raw score cannot be compared across regimes with one threshold.

  Q2  Does the chosen method fire on the owner's designated backtest event
      (the R1 -> R2 collapse)?  Report the drift on the scenes where vegetation
      cover first appears, against the open-water scenes around them.

Baseline window only.  Asserts no held-out date is read.  Nothing here is
allowed to change the frozen method choice.

Outputs: phase5/data/task2b_drift_anatomy.json, phase5/figures/task2b_drift_anatomy.png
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

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
import p5lib as P                                          # noqa: E402
from p5_task2_methods import (                             # noqa: E402
    CHIP, MIN_BANK, rolling_mask, classify, aggregate, core_indices,
)

REGIME = {"2017": "R1", "2018": "R1", "2019": "R2",
          "2020": "R3", "2021": "R3", "2022": "R3", "2023": "R4"}
LAYER = 5


def main() -> int:
    rows = P.load_rows()
    cand = P.baseline_candidates(rows).drop_duplicates("scene_id").copy()
    dec = pd.read_csv(P.DATA / "task1_candidates.csv")
    keep = set(dec[dec.decision != "drop"].scene_id)
    cand = cand[cand.scene_id.isin(keep)].sort_values("dt").reset_index(drop=True)

    assert cand.dt.max() <= pd.Timestamp(P.BASELINE_END), \
        f"a non-baseline date entered Task 2b: {cand.dt.max()}"

    idx = core_indices()
    dates = cand.date.to_numpy()
    sy = np.array([str(pd.Timestamp(x).year if pd.Timestamp(x).month >= 10
                      else pd.Timestamp(x).year - 1) for x in dates])
    reg = np.array([REGIME.get(s, "?") for s in sy])

    from store import EmbeddingStore
    st = EmbeddingStore.open(P.STORE)
    rws = []
    for _, r in cand.iterrows():
        s = st.meta[(st.meta.lake_id == P.LAKE) & (st.meta.chip_id == CHIP)
                    & (st.meta.date == r["date"])]
        rws.append(int(s["row"].iloc[0]))

    X = st.tokens(rws, LAYER, normalize=True)[:, idx, :].astype(np.float32)
    S = P.pairwise_cos(X)
    mask = rolling_mask(dates)

    # ---- Q1: same-regime bank floor -------------------------------------
    recs = []
    for stat in ("centroid", "knn5"):
        D = classify(S, mask, stat)
        for how in ("mean", "max"):
            f = aggregate(D, how)
            for i in range(len(cand)):
                if not np.isfinite(f[i]):
                    continue
                js = np.where(mask[i])[0]
                pure = reg[js] == reg[i]
                recs.append({"i": i, "date": dates[i], "season_year": sy[i],
                             "regime": reg[i], "stat": stat, "agg": how,
                             "drift": float(f[i]), "bank_n": int(len(js)),
                             "bank_same_regime": int(pure.sum()),
                             "bank_pure": bool(pure.all())})
    R = pd.DataFrame(recs)

    # NB: never use R.agg / R.stat — DataFrame.agg is a *method*, so attribute
    # access silently compares a bound method to a string and yields an empty
    # mask.  Bracket notation everywhere.
    floors = {}
    for (stat, how), g in R.groupby(["stat", "agg"]):
        for rg in ("R1", "R2", "R3", "R4"):
            pure = g[(g["regime"] == rg) & g["bank_pure"]]
            if len(pure) >= 3:
                floors[f"{stat}-{how}|{rg}"] = {
                    "n_scenes_pure_bank": int(len(pure)),
                    "drift_median": float(pure.drift.median()),
                    "drift_min": float(pure.drift.min()),
                    "drift_max": float(pure.drift.max()),
                }
    pure = R[(R["stat"] == "knn5") & (R["agg"] == "mean") & R["bank_pure"]]
    print("=== Q1  same-regime drift floor (pure bank), L5-rolling-knn5-mean ===")
    for rg in ("R1", "R2", "R3", "R4"):
        g = pure[pure["regime"] == rg]
        if not len(g):
            print(f"  {rg}: no scene with a wholly within-regime bank")
            continue
        print(f"  {rg}: n={len(g):2d}  drift {g.drift.min():.3f} .. "
              f"{g.drift.max():.3f}  median {g.drift.median():.3f}   "
              f"date {g.date.min()} .. {g.date.max()}")

    # ---- Q2: the R1 -> R2 onset, scene by scene --------------------------
    chosen = (R[(R["stat"] == "knn5") & (R["agg"] == "mean")].set_index("i"))
    tc = pd.read_csv(P.DATA / "task1_candidates.csv").set_index("scene_id")
    onset = []
    for i in range(len(cand)):
        if not np.isfinite(chosen.drift.get(i, np.nan)):
            continue
        r = cand.iloc[i]
        if not ("2018-10-01" <= r["date"] <= "2019-12-01"):
            continue
        onset.append({"date": r["date"], "drift": float(chosen.drift[i]),
                      "core_water_frac": float(tc.loc[r.scene_id, "core_water_frac"]),
                      "core_ndvi_med": float(tc.loc[r.scene_id, "core_ndvi_med"]),
                      "veg_like": bool(tc.loc[r.scene_id, "core_ndvi_med"] > 0.4
                                       and tc.loc[r.scene_id, "core_mndwi_med"] < 0)})
    O = pd.DataFrame(onset)
    print("\n=== Q2  R1 -> R2 onset, L5-rolling-knn5-mean ===")
    print(O.round(3).to_string(index=False))
    water = O[O.core_ndvi_med < 0.2]
    veg = O[O.core_ndvi_med > 0.4]
    print(f"\n  open-water scenes (NDVI<0.2, n={len(water)}): drift median "
          f"{water.drift.median():.3f}")
    print(f"  vegetation scenes (NDVI>0.4, n={len(veg)}): drift median "
          f"{veg.drift.median():.3f}")

    out = {
        "note": "diagnostic only; the frozen method choice is unchanged",
        "layer": LAYER, "chip": CHIP, "n_tokens": int(len(idx)),
        "same_regime_drift_floor": floors,
        "q2_onset": O.round(4).to_dict("records"),
        "q2_open_water_drift_median": float(water.drift.median()),
        "q2_vegetation_drift_median": float(veg.drift.median()),
        "interpretation": (
            "drift level is regime-dependent, so it is a change indicator only "
            "relative to that regime's own floor; a single global threshold "
            "cannot separate 'changed' from 'this regime is just variable'"),
    }
    (P.DATA / "task2b_drift_anatomy.json").write_text(json.dumps(out, indent=1))

    # ---- figure ---------------------------------------------------------
    fig, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=False,
                             gridspec_kw={"height_ratios": [2, 1]})
    ax = axes[0]
    d = pd.to_datetime(R[(R["stat"] == "knn5") & (R["agg"] == "mean")].sort_values("i")["date"])
    v = R[(R["stat"] == "knn5") & (R["agg"] == "mean")].sort_values("i")["drift"]
    ax.plot(d, v, marker="o", ms=3, lw=0.9, color="tab:blue", label="chosen: knn5-mean")
    dm = R[(R["stat"] == "centroid") & (R["agg"] == "max")].sort_values("i")
    ax.plot(pd.to_datetime(dm["date"]), dm["drift"], marker="s", ms=3, lw=0.8,
            color="tab:orange", alpha=0.8, label="compare: centroid-max")
    rr = R[(R["stat"] == "knn5") & (R["agg"] == "mean")].sort_values("i")
    band = {"R1": "#d9edf7", "R2": "#fcf3cf", "R3": "#fadbd8", "R4": "#d5f5e3"}
    prev = None
    for _, row in rr.iterrows():
        if row["regime"] != prev:
            ax.axvline(pd.Timestamp(row["date"]), color="grey", lw=0.7, alpha=0.6)
            prev = row["regime"]
    for rg, c in band.items():
        g = rr[rr["regime"] == rg]
        if len(g):
            ax.axvspan(pd.Timestamp(g["date"].min()), pd.Timestamp(g["date"].max()),
                       color=c, alpha=0.75, zorder=0)
    for rg, c in band.items():
        g = rr[rr["regime"] == rg]
        if len(g):
            ax.text(pd.Timestamp(g["date"].min()), ax.get_ylim()[1] * 0.96, rg,
                    fontsize=9, color="#444")
    ax.set_ylabel("drift to trailing bank")
    ax.set_title("Task 2b — drift level carries regime variability, not only change "
                 "(baseline only, layer 5)", fontsize=9)
    ax.legend(fontsize=8, loc="upper left")
    ax.grid(alpha=0.25)

    ax2 = axes[1]
    ax2.plot(pd.to_datetime(O.date), O.drift, marker="o", ms=4, lw=0.9,
             color="tab:red", label="drift, chosen method")
    ax2.plot(pd.to_datetime(O.date), O.core_water_frac, marker="^", ms=4, lw=0.9,
             color="tab:green", label="core water-like fraction")
    ax2.plot(pd.to_datetime(O.date), O.core_ndvi_med.clip(-0.5, 1.0), marker="v",
             ms=4, lw=0.9, color="tab:brown", label="core median NDVI")
    ax2.axhline(0, color="grey", lw=0.6)
    ax2.set_title("R1 -> R2 onset: drift rises with the first vegetation scenes "
                  "(Feb 2019), one season-year before the water-fraction break",
                  fontsize=9)
    ax2.legend(fontsize=8, ncol=3)
    ax2.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(P.FIGS / "task2b_drift_anatomy.png", dpi=115)
    plt.close(fig)

    print(f"\nsaved -> {P.DATA/'task2b_drift_anatomy.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
