"""Phase 5 Task 4 — artifact and confounder tests on the drift score.

Phase 4 §9 requires Phase 5 to adopt a correction explicitly, because its
batch-effect audit found year (+0.0673 excess R^2) and processing_baseline
(+0.0660) explaining MORE variance than surface type (+0.0407), with satellite
recoverable at 0.671 vs 0.480 chance.  It proposed, in order: (1) restrict
comparisons to within-year, (2) regress out the per-year / per-baseline token
mean, (3) report year / PB / satellite as covariates and "if they dominate, the
alert logic is measuring the sensor, not the lake", (4) get more chips.

This script runs tests 1-3 and says what can and cannot be concluded.

Available factors, measured on the 73 baseline scenes BEFORE designing the tests:
    relative_orbit = 19 for all 73      -> view angle UNTESTABLE (no variation)
    glint_flag     = False for all 73   -> glint UNTESTABLE in the baseline
    satellite      = 2A 33 / 2B 40      -> alternates freely, NOT collinear with
                                           time or surface: the one clean test
    processing_baseline = 9 levels      -> nearly monotone in time: confounded
    sun_elevation  = 47.9 .. 58.1 deg   -> varies within each winter

Tests
-----
T1  Paired satellite test.  Consecutive S2A/S2B overpasses are ~5 days apart and
    see the same surface.  Compare |delta drift| for pairs that differ in
    satellite against pairs that do not.  This is the only factor that can be
    tested without confounding.
T2  Satellite-matched bank: drift to a bank of the SAME satellite only.
T3  Processing-baseline-matched bank, where the PB group is large enough.
T4  §9.2 correction: subtract the per-(PB) token mean (leave-one-out within
    group), renormalise, recompute drift.  Report the size of the removed
    component and what survives.  Repeated for per-year groups.
T5  Sun-elevation association, overall and within season-year.
T6  Variance decomposition: R^2 of drift on surface state vs on the acquisition
    covariates, with block-bootstrap intervals, plus the collinearity warning.
T7  The onset spike under a PB-matched, onset-free bank.

Baseline window only; asserts no held-out date is read.

Outputs: data/task4_covariates.csv, task4_tests.csv, task4_summary.json,
         task4_corrected_series.csv, figures/task4_confounders.png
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
sys.path.insert(0, str(ROOT / "phase5" / "scripts"))
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
import p5lib as P                                          # noqa: E402
from p5_task2_methods import (                             # noqa: E402
    CHIP, MIN_BANK, W_DAYS, B_DAYS, rolling_mask, classify, core_indices,
)
from p5_task2c_bank_spread import REGIME                   # noqa: E402

LAYER, STAT, HOW = 5, "knn5", "mean"
ON = 15            # onset window half-width, days (Feb 2019)
N_BOOT, SEED = 4000, 20261207
rng = np.random.default_rng(SEED)


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def agg_mean(D):
    return np.nanmean(np.where(np.isfinite(D), D, np.nan), axis=1)


def drift_from(S, mask, stat=STAT, min_bank=MIN_BANK):
    return agg_mean(classify(S, mask, stat, min_bank=min_bank))


def boot_ci(vals, stat_fn, n_boot=N_BOOT, blocks=None):
    """Bootstrap CI. iid if blocks is None, else resample whole blocks.

    blocks must be a per-ROW label array; selection is always by row index so
    this works for 1-D statistics and for paired 2-D inputs alike.
    """
    vals = np.asarray(vals, float)
    fin = (np.isfinite(vals).all(axis=1) if vals.ndim > 1 else np.isfinite(vals))
    vals = vals[fin]
    if len(vals) < 3:
        return np.nan, np.nan
    if blocks is None:
        groups = None
    else:
        bl = np.asarray(blocks)[fin]
        groups = [np.where(bl == g)[0] for g in np.unique(bl)]
        groups = [g for g in groups if len(g)]
    out = np.empty(n_boot)
    for b in range(n_boot):
        if groups is None:
            sel = rng.integers(0, len(vals), len(vals))
        else:
            pick = rng.integers(0, len(groups), len(groups))
            sel = np.concatenate([groups[i] for i in pick])
        try:
            out[b] = stat_fn(vals[sel])
        except Exception:
            out[b] = np.nan
    out = out[np.isfinite(out)]
    if not len(out):
        return np.nan, np.nan
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def ols_r2(y, Xs):
    """R^2 of OLS with intercept. Xs is a list of 1-D arrays."""
    y = np.asarray(y, float)
    ok = np.isfinite(y)
    for x in Xs:
        ok &= np.isfinite(np.asarray(x, float))
    if ok.sum() < 4:
        return np.nan, None
    A = np.column_stack([np.ones(ok.sum())] + [np.asarray(x, float)[ok] for x in Xs])
    yv = y[ok]
    beta, *_ = np.linalg.lstsq(A, yv, rcond=None)
    resid = yv - A @ beta
    ss_res, ss_tot = float(resid @ resid), float(((yv - yv.mean()) ** 2).sum())
    return (1.0 - ss_res / ss_tot if ss_tot > 0 else np.nan), beta


def main() -> int:
    rows = P.load_rows()
    cand = P.baseline_candidates(rows).drop_duplicates("scene_id").copy()
    dec = pd.read_csv(P.DATA / "task1_candidates.csv")
    keep = set(dec[dec.decision != "drop"].scene_id)
    cand = cand[cand.scene_id.isin(keep)].sort_values("dt").reset_index(drop=True)
    assert cand.dt.max() <= pd.Timestamp(P.BASELINE_END), "non-baseline date in Task 4"

    tc = pd.read_csv(P.DATA / "task1_candidates.csv").set_index("scene_id")
    n = len(cand)
    dates = cand.date.to_numpy()
    d64 = np.array([np.datetime64(x) for x in dates])
    daynum = (cand.dt - cand.dt.min()).dt.days.to_numpy()
    sy = np.array([str(pd.Timestamp(x).year if pd.Timestamp(x).month >= 10
                      else pd.Timestamp(x).year - 1) for x in dates])
    reg = np.array([REGIME.get(s, "?") for s in sy])
    pb = cand.processing_baseline.to_numpy(float)
    sat = cand.satellite.to_numpy()
    sune = cand.sun_elevation.to_numpy(float)
    scl = cand.scl_obscured.to_numpy(float)
    water = np.array([tc.loc[s, "core_water_frac"] for s in cand.scene_id], float)
    ndvi = np.array([tc.loc[s, "core_ndvi_med"] for s in cand.scene_id], float)

    idx = core_indices()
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
    drift = drift_from(S, mask)
    print(f"scenes {n}   scored {int(np.isfinite(drift).sum())}   tokens {len(idx)}")

    tests = []          # (name, statistic, value, lo, hi, verdict_note)
    out = {"n_scenes": n, "n_scored": int(np.isfinite(drift).sum()),
           "layer": LAYER, "method": f"L{LAYER}-rolling-{STAT}-{HOW}"}

    # ------------------------------------------------------------------
    # T1  paired satellite test on near-in-time pairs
    # ------------------------------------------------------------------
    print("\n=== T1  paired satellite test ===")
    diff_sat, same_sat = [], []
    for i in range(n):
        if not np.isfinite(drift[i]):
            continue
        for j in range(i + 1, n):
            if not np.isfinite(drift[j]):
                continue
            gap = abs(int((d64[i] - d64[j]).astype("timedelta64[D]").astype(int)))
            if gap == 5 and sat[i] != sat[j]:
                diff_sat.append(abs(drift[i] - drift[j]))
            elif gap == 10 and sat[i] == sat[j]:
                same_sat.append(abs(drift[i] - drift[j]))
    diff_sat, same_sat = np.array(diff_sat), np.array(same_sat)
    print(f"  5-day pairs, DIFFERENT satellite (A/B) : n={len(diff_sat):3d}  "
          f"mean |dDrift| = {diff_sat.mean():.4f}")
    print(f"  10-day pairs, SAME satellite (control) : n={len(same_sat):3d}  "
          f"mean |dDrift| = {same_sat.mean():.4f}")
    print("  NOTE: the control gap is 2x longer, so it is conservative in the")
    print("        wrong direction -- it mixes satellite change with elapsed time.")
    lo_ab, hi_ab = boot_ci(diff_sat, np.mean)
    lo_sm, hi_sm = boot_ci(same_sat, np.mean)

    # T1b: drift LEVEL by satellite, within each season-year.
    # S2A and S2B alternate every 5 days, so satellite is not collinear with
    # year or surface state: this is the one factor testable without confounding.
    print("\n  drift level by satellite, within each season-year:")
    within = []
    for s in np.unique(sy):
        sel = (sy == s) & np.isfinite(drift)
        a, b = drift[sel & (sat == "2A")], drift[sel & (sat == "2B")]
        if len(a) >= 2 and len(b) >= 2:
            d = float(np.median(a) - np.median(b))
            within.append(d)
            print(f"    {s}: nA={len(a):2d} medA={np.median(a):.3f}   "
                  f"nB={len(b):2d} medB={np.median(b):.3f}   diff(A-B)={d:+.3f}")
    from scipy.stats import mannwhitneyu
    okk = np.isfinite(drift)
    u, p = mannwhitneyu(drift[okk & (sat == "2A")], drift[okk & (sat == "2B")])
    print(f"  pooled Mann-Whitney U: p = {p:.3f}  "
          f"(median A {np.median(drift[okk & (sat=='2A')]):.3f}, "
          f"B {np.median(drift[okk & (sat=='2B')]):.3f})")
    lo, hi = boot_ci(np.array(within), np.mean)
    print(f"  mean within-year median difference: {np.mean(within):+.4f} "
          f"95% CI [{lo:+.4f}, {hi:+.4f}]")
    sat_verdict = ("no detectable satellite effect" if (lo < 0 < hi and p > 0.05)
                   else "satellite effect present")
    print(f"  VERDICT: {sat_verdict}")
    tests.append({"test": "T1_paired_satellite", "stat": "mean within-year median drift A-B",
                  "value": float(np.mean(within)), "lo": lo, "hi": hi,
                  "verdict": sat_verdict,
                  "detail": {"ab_5day_mean_absdiff": float(diff_sat.mean()),
                             "same_sat_10day_mean_absdiff": float(same_sat.mean()),
                             "ab_n": int(len(diff_sat)), "same_n": int(len(same_sat)),
                             "mannwhitney_p": float(p),
                             "per_year_diff": [float(x) for x in within]}})

    # ------------------------------------------------------------------
    # T2 / T3  matched banks
    # ------------------------------------------------------------------
    print("\n=== T2/T3  matched-bank drift ===")
    def matched_mask(keys):
        m = np.zeros((n, n), dtype=bool)
        for i in range(n):
            age = (d64[i] - d64).astype("timedelta64[D]").astype(int)
            window = (age >= 0) & (age <= W_DAYS) & (age > B_DAYS)
            m[i] = window & (keys == keys[i]) & (np.arange(n) != i)
        return m

    m_sat = matched_mask(sat)
    # a PB-matched bank only makes sense where the group has enough members;
    # the contract's min_bank is kept, so small PB groups simply stay unscored.
    m_pb = matched_mask(pb)
    drop_i = np.zeros(n, dtype=bool)     # placeholder for reuse
    print(f"  satellite-matched bank usable for {int((m_sat.sum(1) >= MIN_BANK).sum())} scenes")
    print(f"  PB-matched bank usable for        {int((m_pb.sum(1) >= MIN_BANK).sum())} scenes")
    d_sat = drift_from(S, m_sat)
    d_pb = drift_from(S, m_pb)
    for lab, d in (("satellite-matched", d_sat), ("PB-matched", d_pb)):
        ok = np.isfinite(d) & np.isfinite(drift)
        rho = float(pd.Series(d[ok]).corr(pd.Series(drift[ok]), method="spearman"))
        print(f"  {lab:19s} n={int(ok.sum()):2d}  median {np.nanmedian(d):.3f} "
              f"(full bank {np.nanmedian(drift[ok]):.3f})  Spearman vs full {rho:+.3f}")

    # ------------------------------------------------------------------
    # T4  §9.2 correction: remove the per-group token mean
    # ------------------------------------------------------------------
    print("\n=== T4  removing the per-group token mean (§9.2) ===")
    def group_corrected(keys, mode, jitter=None):
        """mode='mean'    : x - mu_g          (removes the group direction too)
           mode='centred' : x - (mu_g - mu..) (removes only the era offset,
                           which is what "regress out the per-year mean" means)"""
        Xc = np.empty_like(X)
        removed = np.full(n, np.nan)
        mu_all = X.mean(axis=0)
        for i in range(n):
            G = np.where((keys == keys[i]) & (np.arange(n) != i))[0]
            if len(G) < 2:
                Xc[i] = X[i]
                continue
            mu = X[G].mean(axis=0)                       # (T, D)
            sub = mu if mode == "mean" else (mu - mu_all)
            v = X[i] - sub
            nv = np.linalg.norm(v, axis=-1, keepdims=True)
            Xc[i] = v / np.maximum(nv, 1e-8)
            m = (mu if mode == "mean" else sub)
            removed[i] = float(np.mean(np.einsum("td,td->t", X[i], m)
                                       / np.maximum(np.linalg.norm(m, axis=-1), 1e-8)))
        return Xc, removed

    corrected, removed_cos = {}, {}
    for lab, keys in (("PB", pb), ("year", sy)):
        for mode in ("mean", "centred"):
            Xc, removed = group_corrected(keys, mode)
            Sc = P.pairwise_cos(Xc)
            dc = drift_from(Sc, mask)
            key = lab if mode == "mean" else f"{lab}_centred"
            corrected[key], removed_cos[key] = dc, float(np.nanmean(removed))
            print(f"  group={lab:4s} mode={mode:7s}  mean cos(token, removed dir) = "
                  f"{removed_cos[key]:.3f}   drift median {np.nanmedian(dc):.3f} "
                  f"(was {np.nanmedian(drift):.3f})")
            for rg in ("R1", "R2", "R3", "R4"):
                s = (reg == rg) & np.isfinite(dc)
                if s.sum():
                    print(f"      {rg}: median {np.median(dc[s]):.3f}  "
                          f"max {dc[s].max():.3f}   (uncorrected median "
                          f"{np.median(drift[(reg == rg) & np.isfinite(drift)]):.3f})")

    # ------------------------------------------------------------------
    # T5  sun elevation
    # ------------------------------------------------------------------
    print("\n=== T5  sun elevation ===")
    ok = np.isfinite(drift)
    rho_all = float(pd.Series(drift[ok]).corr(pd.Series(sune[ok]), method="spearman"))
    print(f"  Spearman(drift, sun_elevation), all scored scenes: {rho_all:+.3f}")
    for s in np.unique(sy):
        ss = ok & (sy == s)
        if ss.sum() >= 4:
            r = pd.Series(drift[ss]).corr(pd.Series(sune[ss]), method="spearman")
            print(f"    within {s}: n={int(ss.sum()):2d}  rho={r:+.3f}   "
                  f"sun {sune[ss].min():.1f}-{sune[ss].max():.1f} deg")
    lo, hi = boot_ci(np.c_[drift[ok], sune[ok]],
                     lambda a: float(pd.Series(a[:, 0]).corr(pd.Series(a[:, 1]), method="spearman")),
                     n_boot=1500, blocks=sy[ok])
    print(f"  block-bootstrap 95% CI on rho: [{lo:+.3f}, {hi:+.3f}]")
    tests.append({"test": "T5_sun_elevation", "stat": "Spearman rho", "value": rho_all,
                  "lo": lo, "hi": hi,
                  "verdict": "no association" if (lo < 0 < hi) else "association present"})

    # ------------------------------------------------------------------
    # T6  variance decomposition
    # ------------------------------------------------------------------
    print("\n=== T6  variance decomposition (OLS, R^2) ===")
    acq = [pb, (sat == "2B").astype(float), sune]
    models = {
        "surface (water_frac, ndvi)": [water, ndvi],
        "acquisition (PB, sat, sun)": acq,
        "surface + acquisition": [water, ndvi] + acq,
        "time only (day number)": [daynum],
        "PB only": [pb],
    }
    r2rows = []
    for lab, Xs in models.items():
        r2, _ = ols_r2(drift, Xs)
        # block bootstrap over season-years
        boots = []
        for b in range(600):
            pick = rng.integers(0, len(np.unique(sy)), len(np.unique(sy)))
            sel = np.concatenate([np.where(sy == s)[0] for s in
                                  np.unique(sy)[pick]]) if len(pick) else np.arange(n)
            boots.append(ols_r2(drift[sel], [np.asarray(x, float)[sel] for x in Xs])[0])
        boots = np.array([b for b in boots if np.isfinite(b)])
        print(f"  {lab:30s} R^2 = {r2:.3f}   95% CI "
              f"[{np.percentile(boots, 2.5):.3f}, {np.percentile(boots, 97.5):.3f}]")
        r2rows.append({"model": lab, "r2": float(r2),
                       "lo": float(np.percentile(boots, 2.5)),
                       "hi": float(np.percentile(boots, 97.5))})
    print("  collinearity: Spearman(PB, day number) = "
          f"{pd.Series(pb).corr(pd.Series(daynum.astype(float)), method='spearman'):+.3f}"
          "; Spearman(surface water_frac, day number) = "
          f"{pd.Series(water).corr(pd.Series(daynum.astype(float)), method='spearman'):+.3f}")
    print("  -> PB, year and surface state are all collinear with time; R^2 here")
    print("     cannot attribute variance, it can only fail to exonerate.")

    # ------------------------------------------------------------------
    # T7  the onset spike under a PB-matched, onset-free bank
    # ------------------------------------------------------------------
    print("\n=== T7  the two decisive matched-state tests ===")
    # T7a  Feb-2019 spike: bank = SAME processing baseline, SAME surface state
    #      (pre-onset open water, PB 2.11), different time only.  If the spike
    #      survives, it is not a processing-baseline artefact.
    ONSET_START = "2019-01-24"
    onset = (dates >= ONSET_START) & (dates <= "2019-02-28")
    pre_onset_pb = (dates < ONSET_START) & (pb == 2.11)
    m_t7a = np.zeros((n, n), dtype=bool)
    for i in range(n):
        age = (d64[i] - d64).astype("timedelta64[D]").astype(int)
        m_t7a[i] = ((age >= 0) & (age <= W_DAYS) & (age > B_DAYS) & pre_onset_pb)
    d_t7a = drift_from(S, m_t7a, min_bank=6)
    print(f"  T7a  bank = PB 2.11 AND pre-onset (open water)   "
          f"bank size for an onset scene: {int(m_t7a[onset][0].sum())}")
    rows_t7 = []
    for i in np.where(np.isfinite(drift))[0]:
        rows_t7.append({"date": dates[i], "regime": reg[i], "pb": pb[i],
                        "drift_full": float(drift[i]),
                        "drift_pb_preonset_bank": (float(d_t7a[i])
                                                   if np.isfinite(d_t7a[i]) else np.nan),
                        "onset": bool(onset[i])})
    T7 = pd.DataFrame(rows_t7)
    print(T7[T7.onset].round(3).to_string(index=False))
    print(f"  onset scenes with such a bank: "
          f"{int(T7[T7.onset].drift_pb_preonset_bank.notna().sum())}/{int(onset.sum())}")

    # T7b  R4-vs-R3 with the processing baseline MATCHED.  R4 scenes carry PB
    #      5.09/5.10; PB 5.09 also covers R3 scenes (Dec 2022 - Feb 2023).  So an
    #      R4 scene can be compared to a same-PB, different-regime bank.
    r4 = reg == "R4"
    r3_pb509 = (reg == "R3") & (pb == 5.09)
    m_t7b = np.zeros((n, n), dtype=bool)
    for i in range(n):
        # self must be excluded: an R3/5.09 scene is a member of this bank, and
        # including it would deflate the R3 reference against itself.
        m_t7b[i] = r3_pb509 & (np.arange(n) != i)
    d_t7b = drift_from(S, m_t7b, min_bank=6)
    print(f"\n  T7b  R4 scenes vs a PB-5.09 R3 bank "
          f"(bank n={int(r3_pb509.sum())})")
    for i in np.where(r4 & np.isfinite(d_t7b))[0]:
        print(f"    {dates[i]}  pb {pb[i]:.2f}  drift_full {drift[i]:.3f}   "
              f"drift_vs_samePB_R3_bank {d_t7b[i]:.3f}")
    okr3 = (reg == "R3") & (pb == 5.09) & np.isfinite(d_t7b)
    if okr3.any():
        print(f"    (R3 scenes 5.09 scored against that same bank: "
              f"median {np.nanmedian(d_t7b[okr3]):.3f})")
    T7.to_csv(P.DATA / "task4_onset_pbmatched.csv", index=False)

    # ------------------------------------------------------------------
    # covariates table + figure
    # ------------------------------------------------------------------
    cov = pd.DataFrame({
        "date": dates, "season_year": sy, "regime": reg, "satellite": sat,
        "processing_baseline": pb, "sun_elevation": sune, "scl_obscured": scl,
        "core_water_frac": water, "core_ndvi_med": ndvi, "drift_full": drift,
        "drift_sat_matched": d_sat, "drift_pb_matched": d_pb,
        "drift_pb_meanremoved": corrected["PB"],
        "drift_year_meanremoved": corrected["year"],
        "drift_pb_centred": corrected["PB_centred"],
        "drift_year_centred": corrected["year_centred"],
        "onset_feb2019": onset})
    cov.to_csv(P.DATA / "task4_covariates.csv", index=False)
    pd.DataFrame(r2rows).to_csv(P.DATA / "task4_r2.csv", index=False)
    pd.DataFrame(tests).to_csv(P.DATA / "task4_tests.csv", index=False)
    T7.to_csv(P.DATA / "task4_onset_pbmatched.csv", index=False)

    out.update({
        "untestable": {
            "view_angle": "relative_orbit is constant (19) across all 73 baseline scenes",
            "glint": "glint_flag is False for all 73 baseline scenes",
        },
        "t1_paired_satellite": tests[0],
        "t5_sun_elevation": tests[1],
        "r2_models": r2rows,
        "matched_bank": {
            "satellite_matched_usable": int((m_sat.sum(1) >= MIN_BANK).sum()),
            "pb_matched_usable": int((m_pb.sum(1) >= MIN_BANK).sum()),
            "sat_matched_median": float(np.nanmedian(d_sat)),
            "pb_matched_median": float(np.nanmedian(d_pb)),
            "full_bank_median": float(np.nanmedian(drift)),
        },
        "group_mean_removal": {
            k: {
                "mean_cos_token_with_removed_direction": removed_cos[k],
                "median_drift_corrected": float(np.nanmedian(corrected[k])),
                "median_drift_uncorrected": float(np.nanmedian(drift)),
                "regime_medians_corrected": {
                    rg: float(np.median(corrected[k][(reg == rg) & np.isfinite(corrected[k])]))
                    for rg in ("R1", "R2", "R3", "R4")
                    if ((reg == rg) & np.isfinite(corrected[k])).sum()},
                "R1R2_max_ratio": float(
                    np.nanmax(corrected[k]) / max(np.nanmedian(corrected[k]), 1e-9)),
            } for k in ("PB", "year", "PB_centred", "year_centred")},
    })

    fig, axes = plt.subplots(3, 1, figsize=(11, 10), sharex=True)
    t = pd.to_datetime(cov["date"])
    axes[0].plot(t, cov.drift_full, marker="o", ms=3, lw=0.9, label="full bank (frozen)")
    axes[0].plot(t, cov.drift_sat_matched, marker="s", ms=3, lw=0.8, alpha=0.8,
                 label="satellite-matched bank")
    axes[0].plot(t, cov.drift_pb_matched, marker="^", ms=3, lw=0.8, alpha=0.8,
                 label="processing-baseline-matched bank")
    axes[0].set_ylabel("drift"); axes[0].legend(fontsize=8); axes[0].grid(alpha=0.25)
    axes[0].set_title("Task 4 — does the drift survive acquisition matching?", fontsize=9)

    axes[1].plot(t, cov.drift_full, marker="o", ms=3, lw=0.9, label="full bank (frozen)")
    axes[1].plot(t, cov.drift_pb_centred, marker="v", ms=3, lw=0.8, alpha=0.8,
                 label="era offset removed, centred (§9.2 faithful)")
    axes[1].plot(t, cov.drift_pb_meanremoved, marker="x", ms=3, lw=0.8, alpha=0.6,
                 label="group mean removed wholesale (§9.2 literal)")
    axes[1].set_ylabel("drift"); axes[1].legend(fontsize=8); axes[1].grid(alpha=0.25)

    ax = axes[2]
    ax2 = ax.twinx()
    ax.plot(t, cov.drift_full, marker="o", ms=3, lw=0.9, color="tab:blue")
    ax.set_ylabel("drift", color="tab:blue")
    ax2.plot(t, cov.sun_elevation, lw=0.9, color="tab:orange", alpha=0.8)
    ax2.set_ylabel("sun elevation (deg)", color="tab:orange")
    ax.grid(alpha=0.25)
    ax.set_title(f"drift vs sun elevation: Spearman rho = {rho_all:+.3f}", fontsize=9)
    for a in axes:
        for rg, c in {"R1": "#d9edf7", "R2": "#fcf3cf", "R3": "#fadbd8",
                      "R4": "#d5f5e3"}.items():
            g = cov[cov.regime == rg]
            if len(g):
                a.axvspan(pd.Timestamp(g["date"].min()), pd.Timestamp(g["date"].max()),
                          color=c, alpha=0.55, zorder=0)
    fig.tight_layout()
    fig.savefig(P.FIGS / "task4_confounders.png", dpi=115)
    plt.close(fig)

    (P.DATA / "task4_summary.json").write_text(json.dumps(out, indent=1, default=str))
    print(f"\nsaved -> {P.DATA/'task4_summary.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
