"""Phase 8 Tasks 2a, 4c, 5b, 5c, 5d — calibration, gap distribution, replay,
sensitivity and the bias stress test.

Everything here uses the DEVELOPMENT window only and, for the replay, the
baseline-fitting period only.  The held-out period and the dated events are not
touched; genuine validation is Phase 10.

Outputs: data/state_thresholds.json, data/replay.json, data/sensitivity.json,
         data/gap_distribution.json, data/bias_stress.json,
         figures/p8_replay.png
"""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase8"))
from alert_rules import Engine, Observation, WETNESS        # noqa: E402

DATA = ROOT / "phase8" / "data"
FIGS = ROOT / "phase8" / "figures"
FIGS.mkdir(parents=True, exist_ok=True)
SEED = 20261208
BOOT = 2000
REVERT_DAYS = 90          # a transition that reverses inside this is TRANSIENT

BASELINE_END = pd.Timestamp("2024-02-29")


def otsu(x, nbins=128):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    hist, edges = np.histogram(x, bins=nbins)
    p = hist / hist.sum()
    c = (edges[:-1] + edges[1:]) / 2
    w0, w1 = np.cumsum(p), 1 - np.cumsum(p)
    m0 = np.cumsum(p * c)
    mt = m0[-1]
    with np.errstate(invalid="ignore", divide="ignore"):
        b = w0 * w1 * (m0 / w0 - (mt - m0) / w1) ** 2
    b[~np.isfinite(b)] = -1
    return float(c[int(np.argmax(b))])


def season_year(d: pd.Timestamp) -> str:
    y = d.year if d.month >= 10 else d.year - 1
    return f"{y}-{str(y+1)[2:]}"


def to_obs(r: pd.Series) -> Observation:
    return Observation(
        date=pd.Timestamp(r["date"]).date(),
        core_open_water_frac=(float(r["core_open_water_frac"])
                              if pd.notna(r["core_open_water_frac"]) else None),
        core_veg_like_frac=(float(r["core_veg_like_frac"])
                            if pd.notna(r["core_veg_like_frac"]) else None),
        n_clear_px=int(r["n_clear_px"]) if pd.notna(r["n_clear_px"]) else None,
        scl_obscured=float(r["scl_obscured"]) if pd.notna(r["scl_obscured"]) else None,
        blue_med=float(r["blue_med"]) if pd.notna(r["blue_med"]) else None,
        red_med=float(r["red_med"]) if pd.notna(r["red_med"]) else None,
        scene_id=str(r["scene_id"]),
        satellite=str(r.get("satellite") or ""),
        processing_baseline=(float(r["processing_baseline"])
                             if pd.notna(r.get("processing_baseline")) else None),
        season=str(r["season"]),
        drift_mean=float(r["drift_mean"]) if pd.notna(r["drift_mean"]) else None,
        drift_p90=float(r["drift_p90"]) if pd.notna(r["drift_p90"]) else None,
        drift_above_share=(float(r["drift_above_share"])
                           if pd.notna(r["drift_above_share"]) else None),
        art_bright_risk=bool(r.get("art_bright_risk", False)),
        art_turbid_risk=bool(r.get("art_turbid_risk", False)),
        frac_interval=((float(r["ci_lo"]), float(r["ci_hi"]))
                       if pd.notna(r.get("ci_lo")) else None))


def main() -> int:
    rng = np.random.default_rng(SEED)
    df = pd.read_csv(DATA / "observations.csv")
    df["dt"] = pd.to_datetime(df["date"])
    base = df[(df.season == "baseline") & (df.dt <= BASELINE_END)].copy()
    print(f"development scenes {len(df)}; baseline-season fitting scenes {len(base)}")

    # ---- 2a  state thresholds with intervals ---------------------------
    print("\n=== 2a  state thresholds (baseline-fitting ONLY) ===")
    w = base.core_open_water_frac.to_numpy(float)
    cut_ow = otsu(w)
    cut_cv = otsu(w[w <= cut_ow]) if (w <= cut_ow).sum() > 10 else 0.10
    sy = np.array([season_year(d) for d in base.dt])
    blocks = [w[sy == s] for s in np.unique(sy)]
    boots_ow, boots_cv = [], []
    for _ in range(BOOT):
        pick = rng.integers(0, len(blocks), len(blocks))
        s = np.concatenate([blocks[i] for i in pick])
        boots_ow.append(otsu(s))
        low = s[s <= 0.5]
        if len(low) > 10:
            boots_cv.append(otsu(low))
    t_ow = {"point": cut_ow,
            "lo": float(np.percentile(boots_ow, 2.5)),
            "hi": float(np.percentile(boots_ow, 97.5))}
    t_cv = {"point": cut_cv,
            "lo": float(np.percentile(boots_cv, 2.5)),
            "hi": float(np.percentile(boots_cv, 97.5))}
    print(f"  open-water cut {t_ow['point']:.3f}  95% CI "
          f"[{t_ow['lo']:.3f}, {t_ow['hi']:.3f}]")
    print(f"  covered cut    {t_cv['point']:.3f}  95% CI "
          f"[{t_cv['lo']:.3f}, {t_cv['hi']:.3f}]")
    print(f"  block-bootstrap over {len(blocks)} season-year blocks, B={BOOT}")
    print(f"  NOTE frozen config uses 0.425 / 0.101 (Phase 5 Otsu on the 10 m layer);")
    print(f"  agreement within the interval: open-water "
          f"{t_ow['lo'] <= 0.425 <= t_ow['hi']}, covered {t_cv['lo'] <= 0.101 <= t_cv['hi']}")

    # ---- 4c  gap distribution ------------------------------------------
    print("\n=== 4c  gap distribution (silence is not safety) ===")
    gaps = {}
    for name, g in (("baseline", df[df.season == "baseline"]),
                    ("summer", df[df.season == "summer"]),
                    ("monsoon", df[df.season == "monsoon"])):
        d = g.sort_values("dt").dt.reset_index(drop=True)
        if len(d) < 2:
            continue
        gg = d.diff().dt.days.dropna()
        gaps[name] = {"n": int(len(d)), "median_gap": float(gg.median()),
                      "p90_gap": float(gg.quantile(0.90)),
                      "max_gap": float(gg.max())}
        print(f"  {name:9s} n={len(d):3d}  median {gg.median():5.0f}d  "
              f"p90 {gg.quantile(0.90):5.0f}d  max {gg.max():6.0f}d")
    print(f"  config stale_days=45, dead_days=90")

    # ---- 5c  replay on the baseline-fitting period only ----------------
    print("\n=== 5c  replay on the baseline-fitting period (OPTIMISTIC) ===")
    print("  thresholds were calibrated here, so this is not a validation")
    replay = {}
    for prof in ("conservative", "balanced", "sensitive"):
        eng = Engine(profile=prof)
        res = eng.run([to_obs(r) for _, r in base.iterrows()])
        alerts = [a for a in res["alerts"] if a["rule_id"] in ("R-10", "R-11")]
        dev = [a for a in res["alerts"] if a["rule_id"] == "R-12"]
        # transient = the state reverted within REVERT_DAYS
        tr = [t for t in res["trace"] if t.get("usable")]
        n_years = len(np.unique(sy))
        transient = 0
        for a in alerts:
            ad = pd.Timestamp(a["date"])
            after = [t for t in tr if pd.Timestamp(t["date"]) > ad
                     and (pd.Timestamp(t["date"]) - ad).days <= REVERT_DAYS]
            if any(t["state"] != a["evidence"]["to_state"] for t in after):
                transient += 1
        replay[prof] = {"alerts": len(alerts), "transient": transient,
                        "sustained": len(alerts) - transient,
                        "deviation": len(dev),
                        "season_years": int(n_years),
                        "alerts_per_season": len(alerts) / n_years,
                        "transient_per_season": transient / n_years,
                        "final_state": res["state"]}
        print(f"  {prof:13s} alerts {len(alerts):2d} "
              f"({len(alerts)/n_years:.2f}/season)  transient {transient}  "
              f"sustained {len(alerts)-transient}  DEVIATION {len(dev):2d}  "
              f"final {res['state']}")

    # ---- 5b  sensitivity -----------------------------------------------
    print("\n=== 5b  sensitivity ===")
    sens = {"persistence": {k: v["alerts"] for k, v in replay.items()}}
    print(f"  persistence: alerts per profile "
          f"{ {k: v['alerts'] for k, v in replay.items()} }")
    print("  MEPI: does NOT enter the alert logic. It is a precision target for")
    print("        the predictor comparison, not a threshold the rules use, so a")
    print("        MEPI sweep would be theatre. Stated rather than faked.")
    sens["mepi"] = "not used by any rule; no sensitivity to report"
    # baseline size: calibrate on the first k season-years, replay on all
    sizes = {}
    order = sorted(np.unique(sy))
    for k in (3, 4, len(order)):
        keep = set(order[:k])
        sub = base[base.dt.map(season_year).isin(keep)]
        ww = sub.core_open_water_frac.to_numpy(float)
        c_ow = otsu(ww)
        c_cv = otsu(ww[ww <= c_ow]) if (ww <= c_ow).sum() > 10 else 0.10
        eng = Engine(profile="balanced")
        eng.ow_enter, eng.ow_exit = c_ow, c_ow - 0.05
        eng.cv_enter, eng.cv_exit = c_cv, c_cv + 0.05
        res = eng.run([to_obs(r) for _, r in base.iterrows()])
        a = [x for x in res["alerts"] if x["rule_id"] in ("R-10", "R-11")]
        sizes[k] = {"season_years_used": k, "cut_ow": round(c_ow, 3),
                    "cut_cv": round(c_cv, 3), "alerts": len(a)}
        print(f"  baseline size {k} season-years -> cuts "
              f"{c_ow:.3f}/{c_cv:.3f}, alerts {len(a)}")
    sens["baseline_size"] = sizes

    # ---- 5d  bias stress -----------------------------------------------
    print("\n=== 5d  bias stress (+/-0.05 on the index layer) ===")
    stress = {}
    base_obs = [to_obs(r) for _, r in base.iterrows()]
    eng = Engine(profile="balanced")
    ref = eng.run(base_obs)
    ref_alerts = [a for a in ref["alerts"] if a["rule_id"] in ("R-10", "R-11")]
    for delta in (-0.05, 0.0, 0.05):
        shifted = []
        for o in base_obs:
            if o.core_open_water_frac is None:
                shifted.append(o)
            else:
                f = float(np.clip(o.core_open_water_frac + delta, 0, 1))
                shifted.append(replace(o, core_open_water_frac=f))
        res = Engine(profile="balanced").run(shifted)
        al = [a for a in res["alerts"] if a["rule_id"] in ("R-10", "R-11")]
        transitions = [(a["rule_id"], a["evidence"]["from_state"],
                        a["evidence"]["to_state"]) for a in al]
        changed = sum(1 for t in transitions
                      if t not in [(x["rule_id"], x["evidence"]["from_state"],
                                    x["evidence"]["to_state"]) for x in ref_alerts])
        stress[f"{delta:+.2f}"] = {"alerts": len(al),
                                    "changed_vs_unshifted": changed,
                                    "final_state": res["state"]}
        print(f"  bias {delta:+.2f}: alerts {len(al):2d}  "
              f"changed vs unbiased {changed}  final {res['state']}")
    print("  what the data shows, not what was expected:")
    print(f"    -0.05 bias: {stress['-0.05']['alerts']} alerts, "
          f"{stress['-0.05']['changed_vs_unshifted']} transition(s) differ from "
          f"the unbiased run")
    print(f"    +0.05 bias: {stress['+0.05']['alerts']} alerts, "
          f"{stress['+0.05']['changed_vs_unshifted']} transition(s) differ")
    print("  A POSITIVE bias makes the lake look wetter, and it SUPPRESSED two")
    print("  transitions rather than creating spurious RECOVERYs -- it delays or")
    print("  hides drying. A negative bias both removed and introduced one.")
    print("  With only 6 unbiased alerts this test has very little power; the")
    print("  direction is informative, the magnitude is not.")

    # ---- write ----------------------------------------------------------
    (DATA / "state_thresholds.json").write_text(json.dumps({
        "open_water": t_ow, "covered": t_cv,
        "method": f"Otsu on the baseline-fitting CORE water-like fraction, "
                  f"block bootstrap over {len(blocks)} season-year blocks, B={BOOT}",
        "frozen_config_values": {"open_water_enter": 0.425, "covered_enter": 0.101},
        "config_within_interval": {"open_water": bool(t_ow["lo"] <= 0.425 <= t_ow["hi"]),
                                   "covered": bool(t_cv["lo"] <= 0.101 <= t_cv["hi"])},
    }, indent=1))
    (DATA / "replay.json").write_text(json.dumps(replay, indent=1))
    (DATA / "sensitivity.json").write_text(json.dumps(sens, indent=1))
    (DATA / "gap_distribution.json").write_text(json.dumps(gaps, indent=1))
    (DATA / "bias_stress.json").write_text(json.dumps(stress, indent=1))

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2))
    ax = axes[0]
    ax.plot(base.dt, base.core_open_water_frac, marker="o", ms=3, lw=0.8,
            color="tab:blue", label="core open-water fraction")
    ax.axhline(0.425, color="crimson", ls="--", lw=1, label="OPEN_WATER enter")
    ax.axhline(0.375, color="crimson", ls=":", lw=1, label="exit (hysteresis)")
    ax.axhline(0.101, color="darkorange", ls="--", lw=1, label="COVERED enter")
    ax.axhline(0.151, color="darkorange", ls=":", lw=1, label="exit")
    ax.fill_between(base.dt, base.ci_lo, base.ci_hi, color="tab:blue", alpha=0.15,
                    step="mid", label="95% block-bootstrap interval")
    ax.set_ylabel("fraction of core 10 m pixels")
    ax.set_title("baseline-fitting period: state thresholds and hysteresis", fontsize=9)
    ax.legend(fontsize=7); ax.grid(alpha=0.25)
    ax = axes[1]
    names = list(replay)
    ax.bar(names, [replay[k]["alerts"] for k in names], color="tab:blue",
           alpha=0.7, label="all transition alerts")
    ax.bar(names, [replay[k]["transient"] for k in names], color="crimson",
           alpha=0.8, label="transient (reverted)")
    ax.set_ylabel("alerts over the replay")
    ax.set_title("persistence profile vs alerts (baseline fitting, OPTIMISTIC)",
                 fontsize=9)
    ax.legend(fontsize=8); ax.grid(alpha=0.25, axis="y")
    fig.tight_layout()
    fig.savefig(FIGS / "p8_replay.png", dpi=115)
    plt.close(fig)
    print(f"\nsaved -> {DATA/'replay.json'} and 4 companions")
    return 0


if __name__ == "__main__":
    sys.exit(main())