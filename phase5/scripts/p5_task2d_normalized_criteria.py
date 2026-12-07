"""Phase 5 Task 2d — does the bank-spread rescaling earn its place on LABEL-FREE
criteria, or would adopting it be selection on the answer?

Task 2c found that dividing drift by the bank's own spread turns the R3 -> R4
contrast from -0.041 into +0.194.  Adopting a score *because* it moves at a
regime boundary we already know about is exactly the peeking the contract
forbids.  So the repair is put through the same two label-free criteria that
selected the frozen method, over the same 8 eligible configurations:

  C1 bank-split agreement (higher better), C2 temporal noise (lower better)

If z wins or ties on C1/C2, adopting it is a reliability argument.  If it only
wins on the regime contrast, it is peeking and must be rejected.

Baseline window only; asserts no held-out date is read.

Output: phase5/data/task2d_criteria.csv, phase5/data/task2d_verdict.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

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
    CHIP, MIN_BANK, rolling_mask, classify, core_indices,
)
from p5_task2c_bank_spread import bank_spread, REGIME      # noqa: E402

LAYERS = [5, 11]
BANK_STATS = ["centroid", "knn5"]
AGG = ["mean", "max"]


def main() -> int:
    rows = P.load_rows()
    cand = P.baseline_candidates(rows).drop_duplicates("scene_id").copy()
    dec = pd.read_csv(P.DATA / "task1_candidates.csv")
    keep = set(dec[dec.decision != "drop"].scene_id)
    cand = cand[cand.scene_id.isin(keep)].sort_values("dt").reset_index(drop=True)
    assert cand.dt.max() <= pd.Timestamp(P.BASELINE_END), "non-baseline date in Task 2d"

    idx = core_indices()
    dates = cand.date.to_numpy()
    sy = np.array([str(pd.Timestamp(x).year if pd.Timestamp(x).month >= 10
                      else pd.Timestamp(x).year - 1) for x in dates])
    reg = np.array([REGIME.get(s, "?") for s in sy])
    d64 = np.array([np.datetime64(x) for x in dates])
    mask = rolling_mask(dates)
    parity = np.arange(len(cand)) % 2

    from store import EmbeddingStore
    st = EmbeddingStore.open(P.STORE)
    rws = []
    for _, r in cand.iterrows():
        s = st.meta[(st.meta.lake_id == P.LAKE) & (st.meta.chip_id == CHIP)
                    & (st.meta.date == r["date"])]
        rws.append(int(s["row"].iloc[0]))

    results = []
    for layer in LAYERS:
        X = st.tokens(rws, layer, normalize=True)[:, idx, :].astype(np.float32)
        S = P.pairwise_cos(X)
        sp_full = bank_spread(S, mask)
        mA = mask & (parity == 0)[None, :]
        mB = mask & (parity == 1)[None, :]
        spA, spB = bank_spread(S, mA), bank_spread(S, mB)
        for stat in BANK_STATS:
            D = classify(S, mask, stat)
            DA = classify(S, mA, stat, min_bank=2)
            DB = classify(S, mB, stat, min_bank=2)
            for how in AGG:
                agg = (lambda d: np.nanmean(np.where(np.isfinite(d), d, np.nan), axis=1)
                       if how == "mean"
                       else np.nanmax(np.where(np.isfinite(d), d, np.nan), axis=1))
                f, fa, fb = agg(D), agg(DA), agg(DB)

                # --- raw ---
                okr = np.isfinite(fa) & np.isfinite(fb)
                rho_raw = (float(spearmanr(fa[okr], fb[okr]).statistic)
                           if okr.sum() > 5 else np.nan)
                difr = [abs(f[i] - f[j]) for i in range(len(cand)) for j in range(i + 1, len(cand))
                        if np.isfinite(f[i]) and np.isfinite(f[j])
                        and abs((d64[i] - d64[j]).astype("timedelta64[D]").astype(int)) <= 7]
                iqrr = np.nanpercentile(f, 75) - np.nanpercentile(f, 25)
                c2_raw = float(np.mean(difr) / iqrr) if difr and iqrr > 0 else np.nan

                # --- bank-spread normalised ---
                with np.errstate(invalid="ignore", divide="ignore"):
                    z, za, zb = f / sp_full, fa / spA, fb / spB
                okz = np.isfinite(za) & np.isfinite(zb)
                rho_z = (float(spearmanr(za[okz], zb[okz]).statistic)
                         if okz.sum() > 5 else np.nan)
                difz = [abs(z[i] - z[j]) for i in range(len(cand)) for j in range(i + 1, len(cand))
                        if np.isfinite(z[i]) and np.isfinite(z[j])
                        and abs((d64[i] - d64[j]).astype("timedelta64[D]").astype(int)) <= 7]
                iqrz = np.nanpercentile(z, 75) - np.nanpercentile(z, 25)
                c2_z = float(np.mean(difz) / iqrz) if difz and iqrz > 0 else np.nan

                r3, r4 = np.isin(reg, ["R3"]), np.isin(reg, ["R4"])
                results.append({
                    "method": f"L{layer}-rolling-{stat}-{how}",
                    "C1_raw": rho_raw, "C2_raw": c2_raw,
                    "C1_z": rho_z, "C2_z": c2_z,
                    "R3R4_raw": float(np.nanmean(f[r4]) - np.nanmean(f[r3])),
                    "R3R4_z": float(np.nanmean(z[r4]) - np.nanmean(z[r3])),
                })

    tab = pd.DataFrame(results)
    tab.to_csv(P.DATA / "task2d_criteria.csv", index=False)
    print("=== label-free criteria: raw drift vs bank-spread-normalised z ===")
    print(tab.round(3).to_string(index=False))

    frozen = tab[tab["method"] == "L5-rolling-knn5-mean"].iloc[0]
    best_raw = tab.sort_values("C1_raw", ascending=False).iloc[0]
    best_z = tab.sort_values("C1_z", ascending=False).iloc[0]
    print(f"\nfrozen method      : {frozen['method']}  "
          f"C1_raw={frozen['C1_raw']:.3f}  C1_z={frozen['C1_z']:.3f}")
    print(f"best by C1_raw     : {best_raw['method']}  C1_raw={best_raw['C1_raw']:.3f}")
    print(f"best by C1_z       : {best_z['method']}  C1_z={best_z['C1_z']:.3f}")
    print(f"\nmedian C1_raw over 8 configs: {tab.C1_raw.median():.3f}"
          f"   median C1_z: {tab.C1_z.median():.3f}")
    print(f"median C2_raw over 8 configs: {tab.C2_raw.median():.3f}"
          f"   median C2_z: {tab.C2_z.median():.3f}")
    print(f"median |R3R4| raw: {tab.R3R4_raw.abs().median():.3f}"
          f"   z: {tab.R3R4_z.abs().median():.3f}")

    verdict = "z_wins_on_label_free" if tab.C1_z.median() > tab.C1_raw.median() else \
              "z_does_not_win_on_label_free"
    print(f"\nVERDICT: {verdict}")
    (P.DATA / "task2d_verdict.json").write_text(json.dumps({
        "frozen_method": frozen["method"],
        "frozen": {k: (None if pd.isna(v) else float(v))
                   for k, v in frozen.items() if k != "method"},
        "best_by_C1_raw": best_raw["method"], "best_by_C1_z": best_z["method"],
        "median_C1_raw": float(tab.C1_raw.median()),
        "median_C1_z": float(tab.C1_z.median()),
        "median_C2_raw": float(tab.C2_raw.median()),
        "median_C2_z": float(tab.C2_z.median()),
        "median_abs_R3R4_raw": float(tab.R3R4_raw.abs().median()),
        "median_abs_R3R4_z": float(tab.R3R4_z.abs().median()),
        "verdict": verdict,
        "rule": ("adopting z is legitimate only if it improves the label-free "
                 "criteria; improving the R3->R4 contrast alone is peeking"),
    }, indent=1))
    print(f"saved -> {P.DATA/'task2d_criteria.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
