"""Phase 5 Task 2c — is the regime-dependent drift level fixable by a scale

Task 2b showed the frozen method's drift LEVEL is regime-dependent:
same-regime drift is ~0.041 in R1 (open water) but ~0.138 in R3 (mat-covered).
So one global threshold cannot work: any cut low enough to catch change in R1
false-alarms continuously in R3, and any cut high enough to be quiet in R3 is
blind in R1.

This script tests one repair that keeps the frozen method untouched and only
rescales its output:

    spread(i)  = median pairwise cosine distance BETWEEN THE BANK'S OWN MEMBERS
                 (how tightly does the recent past cluster?)
    z(i)       = drift_raw(i) / spread(i)

`spread` is computable at deployment from the bank alone; it needs no labels and
no future data.  If z is roughly constant across regimes while drift_raw is not,
the rescaling is the right reference and Task 3 should calibrate on z.

This is a DIAGNOSTIC.  It does not re-select among Task 2's 16 candidates and it
does not change the frozen choice; it asks whether the chosen score needs a
companion scale.  Baseline window only; asserts no held-out date is read.

Output: phase5/data/task2c_bank_spread.json, phase5/figures/task2c_bank_spread.png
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
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase5" / "scripts"))
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
import p5lib as P                                          # noqa: E402
from p5_task2_methods import (                             # noqa: E402
    CHIP, MIN_BANK, KNN_K, rolling_mask, classify, core_indices,
)

REGIME = {"2017": "R1", "2018": "R1", "2019": "R2",
          "2020": "R3", "2021": "R3", "2022": "R3", "2023": "R4"}
LAYER = 5


def bank_spread(S: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Median pairwise cosine distance among the bank's own members, per scene."""
    n = S.shape[0]
    out = np.full(n, np.nan)
    for i in range(n):
        js = np.where(mask[i])[0]
        if len(js) < MIN_BANK:
            continue
        sub = S[np.ix_(js, js)]                    # (m, m, T)
        m = len(js)
        iu = np.triu_indices(m, k=1)
        d = 1.0 - sub[iu[0], iu[1], :]             # (npairs, T)
        out[i] = float(np.median(np.nanmean(d, axis=1)))
    return out


def main() -> int:
    rows = P.load_rows()
    cand = P.baseline_candidates(rows).drop_duplicates("scene_id").copy()
    dec = pd.read_csv(P.DATA / "task1_candidates.csv")
    keep = set(dec[dec.decision != "drop"].scene_id)
    cand = cand[cand.scene_id.isin(keep)].sort_values("dt").reset_index(drop=True)

    assert cand.dt.max() <= pd.Timestamp(P.BASELINE_END), \
        f"a non-baseline date entered Task 2c: {cand.dt.max()}"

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

    D = classify(S, mask, "knn5")                       # frozen bank statistic
    raw = np.nanmean(np.where(np.isfinite(D), D, np.nan), axis=1)   # frozen agg
    spread = bank_spread(S, mask)
    with np.errstate(invalid="ignore", divide="ignore"):
        z = raw / spread

    df = pd.DataFrame({"date": dates, "season_year": sy, "regime": reg,
                       "drift_raw": raw, "bank_spread": spread, "z": z,
                       "bank_n": mask.sum(axis=1)})
    ok = df[np.isfinite(df.z)].copy()

    print("=== regime dependence: raw drift vs bank-spread-normalised z (L5-knn5-mean) ===")
    print(f"{'regime':7s} {'n':>3s} {'drift_raw med':>13s} {'spread med':>11s} {'z med':>7s}")
    for rg in ("R1", "R2", "R3", "R4"):
        g = ok[ok["regime"] == rg]
        if not len(g):
            print(f"{rg:7s}   0            -           -       -")
            continue
        print(f"{rg:7s} {len(g):3d} {g.drift_raw.median():13.3f} "
              f"{g.bank_spread.median():11.3f} {g.z.median():7.3f}")

    # dispersion of each score WITHIN a regime: how comparable across regimes?
    def rng(g, c):
        return float(g[c].max() - g[c].min())

    spread_of_medians = {}
    for c in ("drift_raw", "z"):
        med = [ok.loc[ok["regime"] == rg, c].median()
               for rg in ("R1", "R2", "R3", "R4")
               if len(ok[ok["regime"] == rg])]
        spread_of_medians[c] = {"medians": [float(x) for x in med],
                                "max_over_min": float(np.max(med) / np.min(med))}
    print(f"\n  regime median ratio (max/min): raw drift "
          f"{spread_of_medians['drift_raw']['max_over_min']:.2f}x   "
          f"z {spread_of_medians['z']['max_over_min']:.2f}x")

    # does the repaired score recover the R3 -> R4 contrast?
    contrasts = {}
    for c in ("drift_raw", "z"):
        r3 = ok[ok["regime"] == "R3"][c]
        r4 = ok[ok["regime"] == "R4"][c]
        contrasts[c] = {"R3_median": float(r3.median()), "R4_median": float(r4.median()),
                        "contrast": float(r4.median() - r3.median()),
                        "rho_with_raw": float(spearmanr(ok[c], ok["drift_raw"]).statistic)}
        print(f"  {c:9s} R3 {r3.median():.3f}  R4 {r4.median():.3f}  "
              f"contrast {r4.median()-r3.median():+.3f}")

    out = {
        "note": "diagnostic; the frozen Task 2 choice is unchanged",
        "layer": LAYER, "bank_stat": "knn5", "agg": "mean",
        "per_regime": {rg: {"n": int(len(ok[ok["regime"] == rg])),
                            "drift_raw_median": float(ok.loc[ok["regime"] == rg,
                                                             "drift_raw"].median()),
                            "bank_spread_median": float(ok.loc[ok["regime"] == rg,
                                                             "bank_spread"].median()),
                            "z_median": float(ok.loc[ok["regime"] == rg, "z"].median())}
                       for rg in ("R1", "R2", "R3", "R4")
                       if len(ok[ok["regime"] == rg])},
        "regime_median_ratio": spread_of_medians,
        "r3_r4": contrasts,
    }
    (P.DATA / "task2c_bank_spread.json").write_text(json.dumps(out, indent=1))

    fig, axes = plt.subplots(3, 1, figsize=(11, 9), sharex=True)
    t = pd.to_datetime(ok["date"])
    for ax, col, lab in ((axes[0], "drift_raw", "drift (raw, frozen method)"),
                         (axes[1], "bank_spread", "bank self-spread (median pairwise dist)"),
                         (axes[2], "z", "z = drift / bank self-spread")):
        ax.plot(t, ok[col], marker="o", ms=3, lw=0.9, color="tab:blue")
        ax.set_ylabel(lab, fontsize=8)
        ax.grid(alpha=0.25)
        band = {"R1": "#d9edf7", "R2": "#fcf3cf", "R3": "#fadbd8", "R4": "#d5f5e3"}
        for rg, c in band.items():
            g = ok[ok["regime"] == rg]
            if len(g):
                ax.axvspan(pd.Timestamp(g["date"].min()), pd.Timestamp(g["date"].max()),
                           color=c, alpha=0.7, zorder=0)
                if ax is axes[0]:
                    ax.text(pd.Timestamp(g["date"].min()), ax.get_ylim()[1] * 0.95, rg,
                            fontsize=9, color="#444")
    axes[2].axhline(1.0, color="crimson", ls="--", lw=1)
    axes[0].set_title("Task 2c — raw drift is regime-scaled; dividing by the bank's own "
                      "spread makes regimes comparable (baseline only)", fontsize=9)
    fig.tight_layout()
    fig.savefig(P.FIGS / "task2c_bank_spread.png", dpi=115)
    plt.close(fig)
    print(f"\nsaved -> {P.DATA/'task2c_bank_spread.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
