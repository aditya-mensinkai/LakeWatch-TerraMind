"""Phase 5 Task 6b — the held-out check.  RUN ONCE.

Reads `data/FREEZE.json`, refuses to proceed unless every hashed baseline
artifact is unchanged, then scores the held-out window (2024-10-01 .. 2026-11-30)
exactly once with the frozen configuration.  Nothing here is used to adjust any
threshold; the script writes its result and exits.

Two bank variants were declared in the freeze before this ran:
    V1 frozen baseline bank   -- tests the calibrated artifact
    V2 expanding history      -- the operational variant

Absolute state is computed on the same 10 m pixel layer as Task 5, inside the
JRC core, with the cuts frozen there.

Outputs: data/task6_holdout.csv, task6_holdout_absolute.csv,
         data/task6_verdict.json, figures/task6_holdout.png
"""
from __future__ import annotations

import hashlib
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
sys.path.insert(0, str(ROOT / "phase5" / "scripts"))
sys.path.insert(0, str(ROOT / "phase4"))
import p5lib as P                                          # noqa: E402
from p5_task2_methods import (                             # noqa: E402
    CHIP, MIN_BANK, W_DAYS, B_DAYS, classify, core_indices,
)
from p5_task5_absolute import zone_geometries, measure_scenes   # noqa: E402
import p5_task5_absolute as T5                             # noqa: E402


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    fz = json.loads((P.DATA / "FREEZE.json").read_text())
    print(f"FREEZE loaded, {fz['frozen_utc']}")
    for rel, want in fz["sha256"].items():
        got = sha256(ROOT / "phase5" / rel)
        if got != want:
            print(f"  FREEZE VOID: {rel} changed\n    want {want[:12]}\n    got  {got[:12]}")
            return 2
    print(f"  all {len(fz['sha256'])} hashed artifacts unchanged")

    idx = np.array(fz["drift_scorer"]["token_indices"], int)
    LAYER = fz["drift_scorer"]["layer"]
    change_thr = fz["reference_levels"]["drift_change"]
    elevated = fz["reference_levels"]["drift_elevated"]

    rows = P.load_rows()
    base = P.baseline_candidates(rows).drop_duplicates("scene_id").copy()
    dec = pd.read_csv(P.DATA / "task1_candidates.csv")
    keep = set(dec[dec.decision != "drop"].scene_id)
    base = base[base.scene_id.isin(keep)].sort_values("dt").reset_index(drop=True)

    ho = P.holdout_candidates(rows).drop_duplicates("scene_id").copy()
    print(f"\nheld-out candidates: {len(ho)}  {ho.date.min()} .. {ho.date.max()}")
    assert ho.date.min() >= P.HOLDOUT_START, "a pre-held-out scene entered the check"
    assert ho.date.max() <= P.HOLDOUT_END, "a post-held-out scene entered the check"
    assert not set(ho.scene_id) & set(base.scene_id), "baseline/held-out overlap"

    # ---------------- drift: build the joint scene list ----------------
    # All scenes are embedded, so both variants can be evaluated on one matrix.
    allsc = pd.concat([base.assign(_w="baseline"),
                       ho.assign(_w="heldout")]).sort_values("dt").reset_index(drop=True)
    d64 = np.array([np.datetime64(x) for x in allsc.date.to_numpy()])
    n = len(allsc)
    is_base = (allsc._w == "baseline").to_numpy()
    keep_mask = np.ones(n, bool)          # baseline kept scenes; held-out all in
    for i, sid in enumerate(allsc.scene_id):
        if is_base[i] and sid not in keep:
            keep_mask[i] = False

    from store import EmbeddingStore
    st = EmbeddingStore.open(P.STORE)
    rws = []
    for _, r in allsc.iterrows():
        s = st.meta[(st.meta.lake_id == P.LAKE) & (st.meta.chip_id == CHIP)
                    & (st.meta.date == r["date"])]
        if not len(s):
            rws.append(-1)
        else:
            rws.append(int(s["row"].iloc[0]))
    have = np.array(rws) >= 0
    print(f"  scenes embedded: {int(have.sum())}/{n}")
    ok = have & keep_mask
    rws_ok = [r for r, k in zip(rws, ok) if k]
    X = st.tokens(rws_ok, LAYER, normalize=True)[:, idx, :].astype(np.float32)
    S = P.pairwise_cos(X)
    pos = np.where(ok)[0]
    m = len(pos)

    # V1: frozen baseline bank;  V2: expanding history (all scenes before t)
    V1 = np.zeros((m, m), bool)
    V2 = np.zeros((m, m), bool)
    for a, i in enumerate(pos):
        age = (d64[i] - d64[pos]).astype("timedelta64[D]").astype(int)
        win = (age >= 0) & (age <= W_DAYS) & (age > B_DAYS)
        V1[a] = win & is_base[pos]
        V2[a] = win

    sc = allsc.iloc[pos].reset_index(drop=True)
    D1 = classify(S, V1, "knn5")
    D2 = classify(S, V2, "knn5")
    dV1 = np.nanmean(np.where(np.isfinite(D1), D1, np.nan), axis=1)
    dV2 = np.nanmean(np.where(np.isfinite(D2), D2, np.nan), axis=1)
    bank1 = V1.sum(axis=1)
    bank2 = V2.sum(axis=1)

    out = sc[["scene_id", "date", "platform", "processing_baseline", "qc_status",
              "sun_elevation"]].copy()
    out["window"] = np.where(is_base[pos], "baseline", "heldout")
    out["drift_V1_frozen_baseline_bank"] = dV1
    out["bank_n_V1"] = bank1
    out["drift_V2_expanding_history"] = dV2
    out["bank_n_V2"] = bank2
    out.to_csv(P.DATA / "task6_holdout.csv", index=False)

    h = out.window == "heldout"
    print(f"\n=== V1  frozen baseline bank ===")
    print(f"  held-out scenes scored: {int(out.loc[h, 'drift_V1_frozen_baseline_bank'].notna().sum())}"
          f"/{int(h.sum())}   (min_bank {MIN_BANK})")
    uns = out[h & out.drift_V1_frozen_baseline_bank.isna()]
    if len(uns):
        print(f"  UNSCORED (bank < {MIN_BANK}): {sorted(uns.date.tolist())}")
    print(f"\n=== V2  expanding history ===")
    print(f"  held-out scenes scored: {int(out.loc[h, 'drift_V2_expanding_history'].notna().sum())}"
          f"/{int(h.sum())}")
    for lab, col in (("V1", "drift_V1_frozen_baseline_bank"),
                     ("V2", "drift_V2_expanding_history")):
        v = out.loc[h, col].dropna()
        if not len(v):
            continue
        print(f"  {lab}: max {v.max():.3f}  median {v.median():.3f}   "
              f"> elevated {elevated}: {int((v > elevated).sum())}   "
              f"> change {change_thr}: {int((v > change_thr).sum())}")
        ex = out[h & (out[col] > change_thr)]
        if len(ex):
            print(ex[["date", col, "qc_status"]].to_string(index=False))

    # ---------------- absolute layer on held-out ----------------
    T5._CHIPS = sorted(rows.chip_id.unique())
    zones = zone_geometries()
    cache: dict = {}
    ho_abs = measure_scenes(ho, zones, cache)
    ho_abs["season_year"] = [str(pd.Timestamp(d).year if pd.Timestamp(d).month >= 10
                                else pd.Timestamp(d).year - 1) for d in ho_abs.date]
    cut_o = fz["absolute_layer"]["state_cut_open_water"]
    cut_m = fz["absolute_layer"]["state_cut_mixed"]

    def state(v):
        if not np.isfinite(v):
            return "UNKNOWN"
        return "OPEN_WATER" if v >= cut_o else ("MIXED" if v >= cut_m else "COVERED")
    ho_abs["CORE_state"] = [state(v) for v in ho_abs.CORE_water_frac]
    ho_abs.to_csv(P.DATA / "task6_holdout_absolute.csv", index=False)
    print(f"\n=== held-out absolute state (CORE, 10 m) ===")
    print(ho_abs.groupby("season_year").agg(
        n=("scene_id", "size"),
        water_frac_median=("CORE_water_frac", "median"),
        veg_frac_median=("CORE_veg_frac", "median")).round(3).to_string())
    print(ho_abs.CORE_state.value_counts().to_dict())
    print("\n  per scene:")
    print(ho_abs[["date", "CORE_water_frac", "CORE_veg_frac", "CORE_state"]]
          .round(3).to_string(index=False))

    # ---------------- verdict ----------------
    base_abs = pd.read_csv(P.DATA / "task5_absolute_baseline.csv")
    sy_base = pd.Series([str(pd.Timestamp(d).year if pd.Timestamp(d).month >= 10
                             else pd.Timestamp(d).year - 1) for d in base_abs.date])
    r4_med = float(base_abs.loc[sy_base == "2023", "CORE_water_frac"].median())
    r3_med = float(base_abs.loc[sy_base.isin(["2020", "2021", "2022"]),
                                "CORE_water_frac"].median())
    ho_med = float(ho_abs.CORE_water_frac.median())
    ho_by_sy = ho_abs.groupby("season_year").CORE_water_frac.median().round(3).to_dict()
    # two held-out scenes (2026-06-01, 2026-09-04) fall outside the Oct-Feb winter
    # definition the regimes were built on; report the winter-only view too.
    win = pd.to_datetime(ho_abs.date).dt.month.isin([10, 11, 12, 1, 2])
    ho_winter_med = float(ho_abs.loc[win, "CORE_water_frac"].median())
    print(f"\n  winter-only (Oct-Feb) held-out median water-like: {ho_winter_med:.3f}"
          f"   (n={int(win.sum())}; excluded {sorted(ho_abs.loc[~win, 'date'].tolist())})")

    verdict = {
        "ran_utc": pd.Timestamp.utcnow().isoformat(),
        "freeze_utc": fz["frozen_utc"],
        "heldout_scenes": int(len(ho)),
        "heldout_range": [ho.date.min(), ho.date.max()],
        "V1_scored": int(out.loc[h, "drift_V1_frozen_baseline_bank"].notna().sum()),
        "V1_unscored_dates": sorted(out.loc[h & out.drift_V1_frozen_baseline_bank.isna(),
                                            "date"].tolist()),
        "V2_scored": int(out.loc[h, "drift_V2_expanding_history"].notna().sum()),
        "V1_max_drift": (float(out.loc[h, "drift_V1_frozen_baseline_bank"].max())
                         if out.loc[h, "drift_V1_frozen_baseline_bank"].notna().any() else None),
        "V2_max_drift": (float(out.loc[h, "drift_V2_expanding_history"].max())
                         if out.loc[h, "drift_V2_expanding_history"].notna().any() else None),
        "V2_scenes_above_change_threshold": int(
            (out.loc[h, "drift_V2_expanding_history"] > change_thr).sum()),
        "absolute_R3_baseline_median": r3_med,
        "absolute_R4_baseline_median": r4_med,
        "absolute_heldout_median": ho_med,
        "absolute_heldout_winter_only_median": ho_winter_med,
        "absolute_heldout_by_season_year": ho_by_sy,
        "absolute_heldout_state_counts": ho_abs.CORE_state.value_counts().to_dict(),
        "thresholds_adjusted_after_seeing_heldout": False,
        "reporting_bug_note": (
            "the first execution completed ALL scoring and crashed in the "
            "reporting block (pandas KeyError). The scoring half is "
            "deterministic; task6_holdout.csv hashed identically across both "
            "executions, so no threshold, token set or bank definition moved."),
    }
    (P.DATA / "task6_verdict.json").write_text(json.dumps(verdict, indent=1))

    # ---------------- figure ----------------
    fig, axes = plt.subplots(2, 1, figsize=(11.5, 7.4), sharex=True)
    b = out[out.window == "baseline"]
    hh = out[out.window == "heldout"]
    axes[0].plot(pd.to_datetime(b.date), b.drift_V1_frozen_baseline_bank, marker="o",
                 ms=3, lw=0.9, color="tab:blue", label="baseline, V1")
    axes[0].plot(pd.to_datetime(hh.date), hh.drift_V1_frozen_baseline_bank, marker="o",
                 ms=4, lw=1.0, color="crimson", label="HELD-OUT, V1 (frozen bank)")
    axes[0].plot(pd.to_datetime(hh.date), hh.drift_V2_expanding_history, marker="s",
                 ms=4, lw=1.0, color="darkorange", alpha=0.85,
                 label="HELD-OUT, V2 (expanding history)")
    axes[0].axhline(change_thr, color="crimson", ls="--", lw=1,
                    label=f"change threshold {change_thr}")
    axes[0].axhline(elevated, color="grey", ls=":", lw=1, label=f"baseline p95 {elevated}")
    axes[0].axvspan(pd.Timestamp(P.HOLDOUT_START), pd.Timestamp(P.HOLDOUT_END),
                    color="mistyrose", alpha=0.5, zorder=0)
    axes[0].set_ylabel("drift"); axes[0].legend(fontsize=7, ncol=2)
    axes[0].grid(alpha=0.25)
    axes[0].set_title("Task 6 — held-out check, one run", fontsize=9)

    axes[1].plot(pd.to_datetime(base_abs.date), base_abs.CORE_water_frac, marker="o",
                 ms=3, lw=0.9, color="tab:blue", label="baseline CORE water-like")
    axes[1].plot(pd.to_datetime(ho_abs.date), ho_abs.CORE_water_frac, marker="o",
                 ms=4, lw=1.0, color="crimson", label="HELD-OUT CORE water-like")
    axes[1].axhline(cut_o, color="crimson", ls="--", lw=1, label=f"OPEN_WATER cut {cut_o:.2f}")
    axes[1].axhline(cut_m, color="darkorange", ls=":", lw=1, label=f"MIXED cut {cut_m:.2f}")
    axes[1].axvspan(pd.Timestamp(P.HOLDOUT_START), pd.Timestamp(P.HOLDOUT_END),
                    color="mistyrose", alpha=0.5, zorder=0)
    axes[1].set_ylabel("water-like fraction of 10 m px")
    axes[1].legend(fontsize=7, ncol=2); axes[1].grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(P.FIGS / "task6_holdout.png", dpi=115)
    plt.close(fig)
    print(f"\nsaved -> {P.DATA/'task6_verdict.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
