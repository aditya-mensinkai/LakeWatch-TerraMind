"""Phase 11 Tasks 6 & 7 — the two measurements Phase 10 left undone.

(6) REPROCESSING DIFFERENCE. The archive is Collection 1 and has been reprocessed;
    a real-time deployment would have seen other processing baselines at the time.
    The BOA offset is harmonised, but a residual processing-baseline effect may
    remain. Measured as the discontinuity in the core water fraction across
    acquisition pairs that straddle a processing-baseline change, against pairs of
    the same spacing that do not.

(7) QC TIERS AND CADENCE. Which quality tiers feed the alert path, and what the
    observation cadence would be without them. Cadence is the binding constraint
    (Phase 10: 93 % of days had no usable observation), so this is the highest-
    value measurement in the round.

Outputs: data/reprocessing.json, data/cadence.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
import p5lib as P                                              # noqa: E402

DATA = ROOT / "phase11" / "data"
DATA.mkdir(parents=True, exist_ok=True)
RNG = np.random.default_rng(20261208)
MAX_GAP = 10


def boot_ci(v, B=2000):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if len(v) < 3:
        return None, None
    m = RNG.choice(v, size=(B, len(v)), replace=True).mean(axis=1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def reprocessing() -> dict:
    print("=== 6. reprocessing difference (processing-baseline steps) ===")
    d = pd.read_csv(ROOT / "phase8" / "data" / "observations.csv")
    d["date"] = pd.to_datetime(d.date)
    d = d.sort_values("date").reset_index(drop=True)
    straddle, same = [], []
    for i in range(1, len(d)):
        gap = (d.date[i] - d.date[i - 1]).days
        if gap > MAX_GAP:
            continue
        delta = abs(float(d.core_open_water_frac[i]
                          - d.core_open_water_frac[i - 1]))
        if d.processing_baseline[i] != d.processing_baseline[i - 1]:
            straddle.append(delta)
        else:
            same.append(delta)
    lo_s, hi_s = boot_ci(straddle)
    lo_m, hi_m = boot_ci(same)
    print(f"  pairs <= {MAX_GAP} d apart")
    print(f"    straddling a processing-baseline change: n={len(straddle):3d}  "
          f"mean |dfrac| {np.mean(straddle):.4f}  CI [{lo_s}, {hi_s}]")
    print(f"    same processing baseline             : n={len(same):3d}  "
          f"mean |dfrac| {np.mean(same):.4f}  CI [{lo_m}, {hi_m}]")
    ratio = float(np.mean(straddle) / np.mean(same)) if same and np.mean(same) else None
    print(f"  ratio {ratio:.2f}x  (a step from reprocessing alone would show a "
          f"ratio well above 1)")
    verdict = ("no measurable step attributable to reprocessing"
               if hi_m is not None and lo_s is not None
               and lo_s <= hi_m and hi_s >= lo_m else
               "the intervals separate -- a reprocessing step is possible")
    print(f"  VERDICT: {verdict}")
    return {"n_straddle": len(straddle), "n_same": len(same),
            "straddle_mean_abs_dfrac": float(np.mean(straddle)) if straddle else None,
            "same_mean_abs_dfrac": float(np.mean(same)) if same else None,
            "straddle_ci": [lo_s, hi_s], "same_ci": [lo_m, hi_m],
            "ratio": ratio, "verdict": verdict,
            "caveat": ("Pairs straddling a baseline change are also pairs adjacent "
                       "in time across an administrative boundary, and the "
                       "baseline changes cluster in December/January, so the two "
                       "groups are not seasonally matched.")}


def cadence() -> dict:
    print("\n=== 7. QC tiers feeding the alert path, and the cadence ===")
    obs = pd.read_csv(ROOT / "phase3" / "data" / "observation_table.csv")
    obs["dt"] = pd.to_datetime(obs.date)
    bel = obs[obs.lake_id == "bellandur"].drop_duplicates("scene_id")
    print(f"  Bellandur scenes in the observation table: {len(bel)}")
    print(f"  qc_status: {bel.qc_status.value_counts().to_dict()}")
    print(f"  season  : {bel.season.value_counts().to_dict()}")

    # which tiers the alert path actually used
    fit = pd.read_csv(ROOT / "phase8" / "data" / "observations.csv")
    qc = bel.set_index("scene_id").qc_status
    fit["qc"] = fit.scene_id.map(qc)
    ho = pd.read_csv(ROOT / "phase10" / "data" / "heldout_scenes.csv")
    ho["qc"] = ho.scene_id.map(qc)
    print(f"\n  ALERT PATH — fitting period ({len(fit)} scenes): "
          f"{fit.qc.value_counts().to_dict()}")
    print(f"  ALERT PATH — held-out      ({len(ho)} scenes): "
          f"{ho.qc.value_counts().to_dict()}")

    out = {}
    for name, d in (("heldout", ho), ("fitting", fit)):
        d = d.copy()
        d["dt"] = pd.to_datetime(d.date)
        for tier, sub in (("both_tiers", d),
                          ("baseline_only", d[d.qc == "ACCEPT_BASELINE"])):
            if len(sub) < 2:
                continue
            dd = sub.sort_values("dt").dt.reset_index(drop=True)
            gaps = dd.diff().dt.days.dropna()
            span = (dd.max() - dd.min()).days + 1
            out[f"{name}_{tier}"] = {
                "n": int(len(dd)), "median_gap": float(gaps.median()),
                "p90_gap": float(gaps.quantile(0.90)),
                "share_days_with_observation": float(len(dd) / span)}
            print(f"  {name:8s} {tier:14s} n={len(dd):3d}  median gap "
                  f"{gaps.median():5.0f} d  p90 {gaps.quantile(0.9):5.0f} d  "
                  f"days with an observation {100*len(dd)/span:5.1f}%")

    # what a relaxed SCL ceiling would add (a PROPOSAL, not applied)
    relax = {}
    for thr in (0.10, 0.20, 0.30):
        sub = bel[(bel.season == "baseline")]
        n = int((sub.scl_obscured <= thr).sum())
        relax[f"scl<={thr}"] = n
    print(f"\n  baseline-season scenes by scl_obscured ceiling (a proposal, NOT "
          f"applied): {relax}")
    return {"table": out, "qc_counts": bel.qc_status.value_counts().to_dict(),
            "scl_ceiling_probe": relax}


if __name__ == "__main__":
    r = reprocessing()
    c = cadence()
    (DATA / "reprocessing.json").write_text(json.dumps(r, indent=1, default=str))
    (DATA / "cadence.json").write_text(json.dumps(c, indent=1, default=str))
    print(f"\nsaved -> {DATA/'reprocessing.json'}, {DATA/'cadence.json'}")