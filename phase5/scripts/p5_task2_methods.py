"""Phase 5 Task 2 — drift scoring method comparison.

Compares layer {5,11} x bank statistic {centroid, kNN k=5} x token aggregation
{mean,max} x validation {rolling-blocked, leave-one-out} = 16 candidates.

Selection uses ONLY the two label-free criteria frozen in SCORING_CONTRACT.md §3:

  C1 bank-split agreement : split the bank in two by date parity, score every
                            scene twice, Spearman rho between the two vectors.
  C2 temporal noise       : mean |delta drift| over scene pairs <= 7 days apart,
                            divided by the drift IQR.

Neither criterion references an anomaly, an event or a regime, so selecting on
them cannot leak the answer.  The R3 -> R4 regime contrast is printed AFTER the
choice is made, as a sanity check, and is not allowed to change it.

The bank is the rolling trailing window frozen in the contract:
    bank(t) = { j : t-730d <= date_j < t-15d },  |bank| >= 8

Held-out dates are never read.  Script asserts this.

Outputs: phase5/data/task2_methods.csv, phase5/data/task2_scores_<method>.csv,
         phase5/figures/task2_methods.png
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
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
import p5lib as P                                          # noqa: E402

CHIP = "BEL_001_001"
W_DAYS, B_DAYS, MIN_BANK = 730, 15, 8
LAYERS = [5, 11]
BANK_STATS = ["centroid", "knn5"]
AGG = ["mean", "max"]
SCHEMES = ["rolling", "loo"]
KNN_K = 5


def core_indices() -> np.ndarray:
    t = gpd.read_file(str(P.REGISTRY), layer="tokens")
    t = t[(t.lake == P.LAKE) & (t["class"] == "INTERIOR") & t.is_owned
          & (t.chip_id == CHIP) & (t.core_overlap >= 0.95)].copy()
    t["tok_index"] = t.tok_row.astype(int) * P.SIDES + t.tok_col.astype(int)
    return np.sort(t.tok_index.to_numpy())


def rolling_mask(dates: np.ndarray) -> np.ndarray:
    d = np.array([np.datetime64(x) for x in dates])
    n = len(d)
    m = np.zeros((n, n), dtype=bool)
    for i in range(n):
        age = (d[i] - d).astype("timedelta64[D]").astype(int)   # age[j] days
        m[i] = (age >= 0) & (age <= W_DAYS) & (age > B_DAYS)
    return m


def loo_mask(dates: np.ndarray) -> np.ndarray:
    n = len(dates)
    return ~np.eye(n, dtype=bool)


def classify(S, mask, stat, min_bank=MIN_BANK):
    """Cosine distance (n, T) from each scene to its bank."""
    n, _, T = S.shape
    out = np.full((n, T), np.nan, dtype=np.float32)
    for i in range(n):
        js = np.where(mask[i])[0]
        if len(js) < min_bank:
            continue
        v = S[i, js, :]
        if stat == "centroid":
            out[i] = 1.0 - v.mean(axis=0)
        else:
            k = min(KNN_K, len(js))
            out[i] = 1.0 - np.sort(v, axis=0)[-k:].mean(axis=0)
    return out


def aggregate(d, how):
    with np.errstate(invalid="ignore"):
        return np.nanmean(d, axis=1) if how == "mean" else np.nanmax(d, axis=1)


def main() -> int:
    rows = P.load_rows()
    cand = P.baseline_candidates(rows).drop_duplicates("scene_id").copy()
    dec = pd.read_csv(P.DATA / "task1_candidates.csv")
    keep = set(dec[dec.decision != "drop"].scene_id)
    cand = cand[cand.scene_id.isin(keep)].sort_values("dt").reset_index(drop=True)

    # ---- anti-peeking assertion ----
    assert cand.dt.max() <= pd.Timestamp(P.BASELINE_END), \
        f"a non-baseline date entered Task 2: {cand.dt.max()}"

    idx = core_indices()
    dates = cand.date.to_numpy()
    d64 = np.array([np.datetime64(x) for x in dates])
    sy = np.array([f"{pd.Timestamp(x).year if pd.Timestamp(x).month >= 10 else pd.Timestamp(x).year - 1}"
                   for x in dates])
    print(f"baseline scenes: {len(cand)}   core tokens: {len(idx)}   chip: {CHIP}")
    print(f"date range: {dates.min()} .. {dates.max()}  (contract end {P.BASELINE_END})")

    from store import EmbeddingStore
    st = EmbeddingStore.open(P.STORE)
    rmap = {}
    for i, r in cand.iterrows():
        s = st.meta[(st.meta.lake_id == P.LAKE) & (st.meta.chip_id == CHIP)
                    & (st.meta.date == r["date"])]
        rmap[i] = int(s["row"].iloc[0])
    rws = [rmap[i] for i in range(len(cand))]

    mask_r = rolling_mask(dates)
    mask_l = loo_mask(dates)
    avail = (mask_r.sum(axis=1) >= MIN_BANK)
    print(f"scenes with a bank >= {MIN_BANK} (rolling): {int(avail.sum())}/{len(cand)}"
          f"   unscored (no trailing history): {int((~avail).sum())}")

    # date parity split of the bank, for C1
    parity = np.arange(len(cand)) % 2

    results, score_store = [], {}
    for layer in LAYERS:
        X = st.tokens(rws, layer, normalize=True)[:, idx, :].astype(np.float32)
        S = P.pairwise_cos(X)                       # (n,n,T)
        for scheme, mask in (("rolling", mask_r), ("loo", mask_l)):
            for stat in BANK_STATS:
                D = classify(S, mask, stat)
                # C1: two half-banks.  The half-banks are half the size, so the
                # contract's min_bank must not be applied to them; 2 is the
                # minimum that still gives a mean.
                mA = mask & (parity == 0)[None, :]
                mB = mask & (parity == 1)[None, :]
                DA, DB = classify(S, mA, stat, min_bank=2), classify(S, mB, stat, min_bank=2)
                for how in AGG:
                    f = aggregate(D, how)
                    fa, fb = aggregate(DA, how), aggregate(DB, how)
                    ok = np.isfinite(fa) & np.isfinite(fb)
                    c1 = (float(spearmanr(fa[ok], fb[ok]).statistic)
                          if ok.sum() > 5 else np.nan)
                    # C2: temporal noise on pairs <= 7 days apart
                    dif = []
                    for i in range(len(cand)):
                        if not np.isfinite(f[i]):
                            continue
                        for j in range(i + 1, len(cand)):
                            if not np.isfinite(f[j]):
                                continue
                            if abs((d64[i] - d64[j]).astype("timedelta64[D]").astype(int)) <= 7:
                                dif.append(abs(f[i] - f[j]))
                    iqr = np.nanpercentile(f, 75) - np.nanpercentile(f, 25)
                    c2 = float(np.mean(dif) / iqr) if dif and iqr > 0 else np.nan

                    # post-hoc sanity only, never used for selection
                    r3 = np.isin(sy, ["2020", "2021", "2022"])
                    r4 = np.isin(sy, ["2023"])
                    contrast = (float(np.nanmean(f[r4]) - np.nanmean(f[r3]))
                                if r4.any() and r3.any() else np.nan)

                    key = f"L{layer}-{scheme}-{stat}-{how}"
                    results.append({
                        "method": key, "layer": layer, "scheme": scheme,
                        "bank_stat": stat, "agg": how,
                        "n_scored_full_bank": int(np.isfinite(f).sum()),
                        "n_pairs_for_C1": int(ok.sum()),
                        # D4 froze the bank as the rolling trailing window, so a
                        # leave-one-out scheme is a diagnostic only: it uses
                        # future scenes and violates the contract.
                        "eligible": scheme == "rolling",
                        "C1_bank_split_rho": c1, "C2_temporal_noise": c2,
                        "R3R4_contrast_posthoc": contrast,
                        "drift_median": float(np.nanmedian(f)),
                    })
                    score_store[key] = f

    tab = pd.DataFrame(results)
    # ---- selection: highest C1 among ELIGIBLE methods, tie within 0.02 on C2 ----
    elig = tab[tab.eligible].dropna(subset=["C1_bank_split_rho"])
    best = elig.sort_values("C1_bank_split_rho", ascending=False).iloc[0]
    close = elig[elig.C1_bank_split_rho >= best.C1_bank_split_rho - 0.02]
    chosen = close.sort_values("C2_temporal_noise").iloc[0]
    tab["chosen"] = tab.method == chosen.method
    tab.to_csv(P.DATA / "task2_methods.csv", index=False)

    print("\n=== all candidates (sorted by C1) ===")
    print(tab.sort_values("C1_bank_split_rho", ascending=False)[
        ["method", "eligible", "n_scored_full_bank", "n_pairs_for_C1",
         "C1_bank_split_rho", "C2_temporal_noise",
         "R3R4_contrast_posthoc", "drift_median"]].to_string(index=False))
    print(f"\nCHOSEN: {chosen.method}   C1={chosen.C1_bank_split_rho:.3f}  "
          f"C2={chosen.C2_temporal_noise:.3f}")
    print(f"  (post-hoc R3->R4 contrast for the chosen method: "
          f"{chosen.R3R4_contrast_posthoc:+.3f} — NOT used in selection)")

    f = score_store[chosen.method]
    out = cand[["scene_id", "date", "platform", "processing_baseline", "scl_obscured"]].copy()
    out["drift"] = f
    out["season_year"] = sy
    out.to_csv(P.DATA / "task2_scores_chosen.csv", index=False)

    fig, ax = plt.subplots(figsize=(11, 4.2))
    ok = np.isfinite(f)
    ax.plot(pd.to_datetime(cand.date[ok]), f[ok], marker="o", ms=3, lw=0.9)
    for b in pd.to_datetime(["2019-10-01", "2020-10-01", "2023-10-01"]):
        ax.axvline(b, color="crimson", ls="--", lw=1)
    ax.set_ylabel("drift (cosine distance to trailing bank)")
    ax.set_title(f"Task 2 chosen method: {chosen.method}  "
                 f"(C1={chosen.C1_bank_split_rho:.2f}, C2={chosen.C2_temporal_noise:.2f})",
                 fontsize=9)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(P.FIGS / "task2_methods.png", dpi=110)
    plt.close(fig)

    (P.DATA / "task2_choice.json").write_text(json.dumps({
        "chosen": chosen.method,
        "criteria": {"C1_bank_split_rho": float(chosen.C1_bank_split_rho),
                     "C2_temporal_noise": float(chosen.C2_temporal_noise)},
        "posthoc_R3R4_contrast": float(chosen.R3R4_contrast_posthoc),
        "n_scored": int(chosen.n_scored_full_bank),
        "selection_rule": "max C1; ties within 0.02 broken by min C2; no labels used",
        "chosen_drift_series": "phase5/data/task2_scores_chosen.csv",
    }, indent=1))
    print(f"\nsaved -> {P.DATA/'task2_methods.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
