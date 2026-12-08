"""Phase 10 Tasks 5-9 — metrics, ablations, sensitivity, descriptive checks, events.

Everything here is descriptive.  No human labels exist, so nothing in this file
is an accuracy claim; it measures alert counts, timing, stability and burden.
"""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase8"))
sys.path.insert(0, str(ROOT / "phase10" / "scripts"))
import p5lib as P                                              # noqa: E402
from alert_rules import Engine, Observation                     # noqa: E402
import p10_replay as R                                          # noqa: E402

DATA = ROOT / "phase10" / "data"
OUT: dict = {}


def sequence():
    fit = pd.read_csv(ROOT / "phase8" / "data" / "observations.csv")
    fit["date"] = pd.to_datetime(fit.date)
    fit = fit.sort_values("date")
    held = pd.read_csv(DATA / "heldout_scenes.csv")
    held["date"] = pd.to_datetime(held.date)
    return ([R.to_obs_fit(r) for _, r in fit.iterrows()] +
            [R.to_obs_held(r) for _, r in held.iterrows()]), fit, held


def held_alerts(seq, profile="balanced", shift=0.0, rules=None):
    s = seq
    if shift:
        s = [replace(o, core_open_water_frac=float(np.clip(
            o.core_open_water_frac + shift, 0, 1)))
             if o.core_open_water_frac is not None else o for o in seq]
    res = Engine(profile=profile).run(s)
    al = [a for a in res["alerts"] if pd.Timestamp(a["date"]) >= R.HO_START]
    if rules:
        al = [a for a in al if a["rule_id"] in rules]
    return al, res


def main() -> int:
    seq, fit, held = sequence()
    print("=== 5. metrics (no ground truth: counts, timing, burden only) ===")
    al, res = held_alerts(seq)
    n_months = max(1, len(pd.period_range(held.date.min(), held.date.max(),
                                          freq="M")))
    n_seasons = held.date.dt.year.nunique()
    trans = [a for a in al if a["rule_id"] in ("R-10", "R-11")]
    dev = [a for a in al if a["rule_id"] == "R-12"]
    print(f"  alerts {len(al)} total: {len(trans)} transition, {len(dev)} deviation")
    print(f"  months in window {n_months}; transition alerts per season "
          f"{len(trans)/3:.2f} (window spans 3 season-years)")
    print(f"  budget <=3/season -> {'WITHIN' if len(trans)/3 <= 3 else 'EXCEEDED'}")
    print(f"  alerts per month: {len(al)/n_months:.2f}")
    OUT["counts"] = {"total": len(al), "transition": len(trans),
                     "deviation": len(dev), "months": n_months,
                     "transition_per_season": len(trans) / 3,
                     "budget": 3}

    print("\n=== 5e. time in each severity (observations) ===")
    sev = pd.Series([t["state"] for t in res["trace"]
                     if pd.Timestamp(t["date"]) >= R.HO_START]).value_counts()
    print(f"  state observations: {sev.to_dict()}")
    no_data_days = len(pd.date_range(held.date.min(), held.date.max()) ) - \
        len(held)
    print(f"  days in the window with NO usable observation: {no_data_days} of "
          f"{n_months*30}")
    OUT["burden"] = {"state_obs": {k: int(v) for k, v in sev.items()},
                     "days_without_observation": int(no_data_days)}

    print("\n=== 6. ablations (agreement and stability, NOT accuracy) ===")
    combos = {
        "combined (frozen)": seq,
        "drift only": None,
        "state only": None,
    }
    abl = {}
    for name, rules in (("combined (frozen)", None), ("drift only", {"R-12"}),
                        ("state only", {"R-10", "R-11"})):
        a, _ = held_alerts(seq, rules=rules)
        abl[name] = len(a)
        print(f"  {name:20s} alerts {len(a)}")
    # index-only baseline detector: fixed thresholds, no embedding, no state machine
    ho = held.copy()
    w = ho.CORE_water_frac.astype(float)
    idx_fire = int(((w < 0.20) & (w.shift(1).fillna(w.iloc[0]) >= 0.20)).sum())
    print(f"  index-only baseline   fires on {idx_fire} downward crossings of 0.20")
    print("  NOTE: without ground truth these compare AGREEMENT and RATE, not "
          "correctness. No winner can be declared.")
    OUT["ablations"] = {**abl, "index_only_downward_crossings": idx_fire}

    print("\n=== 7. sensitivity (do not retune) ===")
    sens = {}
    for prof in ("conservative", "balanced", "sensitive"):
        a, _ = held_alerts(seq, profile=prof)
        t = len([x for x in a if x["rule_id"] in ("R-10", "R-11")])
        sens[prof] = {"alerts": len(a), "transitions": t}
        print(f"  persistence {prof:13s} alerts {len(a):2d}  transitions {t}")
    for shift in (-0.05, 0.05):
        a, _ = held_alerts(seq, shift=shift)
        t = len([x for x in a if x["rule_id"] in ("R-10", "R-11")])
        sens[f"bias {shift:+.2f}"] = {"alerts": len(a), "transitions": t}
        print(f"  index bias {shift:+.2f}    alerts {len(a):2d}  transitions {t}")
    print("  MEPI: not used by any rule, so no sensitivity to report.")
    OUT["sensitivity"] = sens

    print("\n=== 8. DESCRIPTIVE: the 2019-2020 transition (not a test) ===")
    win = fit[(fit.date >= "2019-06-01") & (fit.date <= "2020-06-01")].copy()
    win = win.sort_values("date")
    thr = 0.425
    drop = win[win.core_open_water_frac < thr]
    first_state = drop.date.min() if len(drop) else None
    dv = win[win.drift_mean > 0.40]
    first_drift = dv.date.min() if len(dv) else None
    print(f"  first observation below the OPEN_WATER threshold ({thr}): "
          f"{first_state.date() if first_state is not None else 'none'}")
    print(f"  first drift above 0.40: "
          f"{first_drift.date() if first_drift is not None else 'none'}")
    if first_state is not None and first_drift is not None:
        print(f"  drift crossed {int((first_state-first_drift).days)} days "
              f"relative to the water-fraction crossing (negative = earlier)")
    print("  DESCRIPTIVE ONLY. The reference for 'visible change' here is the "
          "same index series, because no human labels exist; this is not an "
          "independent adjudication and no pass/fail follows from it.")
    OUT["transition_2019_2020"] = {
        "first_below_threshold": str(first_state.date()) if first_state is not None else None,
        "first_drift_above_0.40": str(first_drift.date()) if first_drift is not None else None}

    print("\n=== 9. dated events ===")
    ev_rows = []
    for d, name in P.EVENTS:
        dt = pd.Timestamp(d)
        near = fit[(fit.date - dt).abs() <= pd.Timedelta(days=30)]
        in_ho = dt >= R.HO_START
        win_ = ("held-out" if in_ho else
                "baseline" if pd.Timestamp(P.BASELINE_START) <= dt <= pd.Timestamp(P.BASELINE_END)
                else "outside both")
        # observable = a clear scene exists within a few days AND the event type
        # leaves a persistent 10 m signature
        persistent = {"hyacinth 60%": "marginal", "fish_kill": "unobservable",
                      "froth": "unobservable", "froth/fire": "unobservable",
                      "fire": "unobservable"}.get(name, "unobservable")
        ev_rows.append({"date": d, "event": name, "period": win_,
                        "nearby_scenes": int(len(near)),
                        "observable_by_S2": persistent})
        print(f"  {d}  {name:12s}  period {win_:12s}  nearby scenes "
              f"{len(near):2d}  observable: {persistent}")
    print("  NO PROBABILITY-TYPE DETECTION RATE IS REPORTED: with six events, "
          "most unobservable at 10 m, a rate would be a description dressed as "
          "a metric.")
    OUT["events"] = ev_rows

    (DATA / "analysis.json").write_text(json.dumps(OUT, indent=1, default=str))
    print(f"\nsaved -> {DATA/'analysis.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())