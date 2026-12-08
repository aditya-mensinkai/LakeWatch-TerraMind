"""Phase 10 Tasks 2-3 — information-time replay and the HELD-OUT ONE-SHOT run.

Information-time discipline: scenes are processed in strict acquisition order and
each date sees only the frozen baseline, the frozen rules, and scenes acquired at
or before it.  The observation layer for the fitting period was built by Phase 8
and stops at 2024-09-19; the held-out layer was built by Phase 5 Task 6.

Every held-out scene's drift uses the FROZEN bank definition (baseline population
inside the trailing window), which is what the frozen system implements.  Where
the bank is thinner than min_bank the scene is unscored, and that is reported
rather than papered over.

Outputs: data/heldout_replay.json, data/heldout_alerts.csv,
         data/heldout_gaps.json, data/replay_determinism.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase8"))
sys.path.insert(0, str(ROOT / "phase9"))
import p5lib as P                                              # noqa: E402
from alert_rules import Engine, Observation                     # noqa: E402

DATA = ROOT / "phase10" / "data"
DATA.mkdir(parents=True, exist_ok=True)
HO_START = pd.Timestamp(P.HOLDOUT_START)
BRIGHT_BLUE = 0.20
STALE, DEAD = 45, 90


def artifacts_for(dates: list[str]) -> dict:
    """red/blue medians over the water core, per date, from the Sentinel-2 chips."""
    import geopandas as gpd
    from rasterio.features import rasterize
    from shapely.ops import unary_union
    g = gpd.read_file(str(P.REGISTRY), layer="geometries")
    core = unary_union(g[(g.lake == P.LAKE) & (g.kind == "core")].geometry).buffer(0)
    band_ix = [P.IDX["blue"] + 1, P.IDX["red"] + 1]
    out = {}
    for d in dates:
        reds, blues = [], []
        for chip in ("BEL_000_000", "BEL_001_000", "BEL_001_001"):
            fp = P.chip_path(chip, d, lake=P.LAKE)
            if not fp.exists():
                continue
            with rasterio.open(fp) as ds:
                arr = ds.read(indexes=band_ix)
                m = rasterize([(core, 1)], out_shape=(ds.height, ds.width),
                              transform=ds.transform, fill=0,
                              dtype="uint8").astype(bool)
            refl = arr.astype(np.float32) / 1e4
            reds.append(float(np.nanmedian(refl[1][m])))
            blues.append(float(np.nanmedian(refl[0][m])))
        if reds:
            out[d] = {"red_med": float(np.mean(reds)),
                      "blue_med": float(np.mean(blues))}
    return out


def build_heldout_observations() -> pd.DataFrame:
    absl = pd.read_csv(ROOT / "phase5" / "data" / "task6_holdout_absolute.csv")
    drift = pd.read_csv(ROOT / "phase5" / "data" / "task6_holdout.csv")
    drift = drift[drift.window == "heldout"][
        ["scene_id", "drift_V1_frozen_baseline_bank", "bank_n_V1"]]
    obs_tab = pd.read_csv(ROOT / "phase3" / "data" / "observation_table.csv")
    obs_tab = obs_tab.drop_duplicates("scene_id")[
        ["scene_id", "scl_obscured", "season", "platform", "processing_baseline"]]
    d = (absl.merge(drift, on="scene_id", how="left")
             .merge(obs_tab, on="scene_id", how="left"))
    d["date"] = pd.to_datetime(d.date)
    art = artifacts_for([pd.Timestamp(x).strftime("%Y-%m-%d")
                         for x in d.date])
    d["red_med"] = [art.get(pd.Timestamp(x).strftime("%Y-%m-%d"), {}).get("red_med")
                    for x in d.date]
    d["blue_med"] = [art.get(pd.Timestamp(x).strftime("%Y-%m-%d"), {}).get("blue_med")
                     for x in d.date]
    return d.sort_values("date").reset_index(drop=True)


def to_obs_fit(r: pd.Series) -> Observation:
    """Adapter for the Phase 8 fitting-period layer (lower-case column names)."""
    return Observation(
        date=pd.Timestamp(r["date"]).date(),
        core_open_water_frac=float(r["core_open_water_frac"]),
        core_veg_like_frac=float(r["core_veg_like_frac"]),
        n_clear_px=int(r["n_clear_px"]),
        scl_obscured=(float(r["scl_obscured"]) if pd.notna(r.get("scl_obscured"))
                      else None),
        blue_med=(float(r["blue_med"]) if pd.notna(r.get("blue_med")) else None),
        red_med=(float(r["red_med"]) if pd.notna(r.get("red_med")) else None),
        scene_id=str(r["scene_id"]), satellite=str(r.get("satellite") or ""),
        processing_baseline=(float(r["processing_baseline"])
                             if pd.notna(r.get("processing_baseline")) else None),
        season=str(r["season"]) if pd.notna(r.get("season")) else "baseline",
        drift_mean=(float(r["drift_mean"]) if pd.notna(r.get("drift_mean")) else None),
        art_bright_risk=bool(pd.notna(r.get("art_bright_risk"))
                             and r.get("art_bright_risk")),
        art_turbid_risk=bool(pd.notna(r.get("art_turbid_risk"))
                             and r.get("art_turbid_risk")),
    )


def to_obs_held(r: pd.Series) -> Observation:
    """Adapter for the Phase 5 held-out layer (upper-case column names)."""
    return Observation(
        date=pd.Timestamp(r["date"]).date(),
        core_open_water_frac=float(r["CORE_water_frac"]),
        core_veg_like_frac=float(r["CORE_veg_frac"]),
        n_clear_px=int(r["CORE_n_px"]),
        scl_obscured=(float(r["scl_obscured"]) if pd.notna(r.get("scl_obscured"))
                      else None),
        blue_med=(float(r["blue_med"]) if pd.notna(r.get("blue_med")) else None),
        red_med=(float(r["red_med"]) if pd.notna(r.get("red_med")) else None),
        scene_id=str(r["scene_id"]), satellite=str(r.get("platform") or ""),
        processing_baseline=(float(r["processing_baseline"])
                             if pd.notna(r.get("processing_baseline")) else None),
        season=str(r["season"]) if pd.notna(r.get("season")) else "baseline",
        drift_mean=(float(r["drift_V1_frozen_baseline_bank"])
                    if pd.notna(r.get("drift_V1_frozen_baseline_bank")) else None),
        art_bright_risk=bool(pd.notna(r.get("blue_med")) and r.get("blue_med", 0) > BRIGHT_BLUE),
        art_turbid_risk=bool(pd.notna(r.get("red_med")) and r.get("red_med", 0) > 0.10),
    )


def replay() -> dict:
    fit = pd.read_csv(ROOT / "phase8" / "data" / "observations.csv")
    fit["date"] = pd.to_datetime(fit.date)
    fit = fit.sort_values("date")
    held = build_heldout_observations()
    print(f"  fitting scenes {len(fit)} (to {fit.date.max().date()}); "
          f"held-out scenes {len(held)} ({held.date.min().date()} .. "
          f"{held.date.max().date()})")

    # ONE ordered sequence: information time. A date sees only what precedes it.
    seq = [to_obs_fit(r) for _, r in fit.iterrows()] + \
          [to_obs_held(r) for _, r in held.iterrows()]
    eng = Engine(profile="balanced")
    res = eng.run(seq)
    ho_alerts = [a for a in res["alerts"]
                 if pd.Timestamp(a["date"]) >= HO_START]
    ho_trace = [t for t in res["trace"]
                if pd.Timestamp(t["date"]) >= HO_START]
    return {"res": res, "held": held, "ho_alerts": ho_alerts, "ho_trace": ho_trace,
            "seq": seq}


def gap_audit(held: pd.DataFrame, res: dict) -> dict:
    """Task 5f — every gap longer than the limit, and whether the system said so.

    The frozen engine's R-30 check only inspects the gap at the END of a series.
    A gap in the MIDDLE therefore produces no STALE and no NO_DATA, which is a
    rule defect this audit is designed to catch.
    """
    d = held.sort_values("date").date.reset_index(drop=True)
    gaps = []
    for i in range(1, len(d)):
        g = (d[i] - d[i - 1]).days
        if g > STALE:
            gaps.append({"from": str(d[i - 1].date()), "to": str(d[i].date()),
                         "days": int(g)})
    flagged = [a for a in res["alerts"] if a["rule_id"] == "R-30"]
    return {"gaps_over_stale_limit": gaps, "n_gaps": len(gaps),
            "r30_alerts": flagged,
            "audit_status": "NO_STALE_OR_NO_DATA_FOR_MID_SERIES_GAPS"
            if gaps and not flagged else "clean",
            "note": "R-30 is evaluated once, at the end of the run, so a long gap "
                    "in the middle of a series raises nothing."}


def main() -> int:
    print("=== HELD-OUT ONE-SHOT REPLAY ===")
    r1 = replay()
    held, ho_alerts = r1["held"], r1["ho_alerts"]

    # determinism: a second, independent run must give an identical ledger
    r2 = replay()
    det = {"identical": r1["res"]["alerts"] == r2["res"]["alerts"],
           "n_alerts": len(r1["res"]["alerts"])}
    print(f"  determinism: two replays identical = {det['identical']}")

    print(f"\n=== alerts dated inside the held-out window ===")
    for a in ho_alerts:
        print(f"  {a['date']}  {a['rule_id']}  {a['severity']:<9} {a['message'][:70]}")
    print(f"  total {len(ho_alerts)}")

    ho = held.copy()
    ho["month"] = ho.date.dt.to_period("M").astype(str)
    ho["season_year"] = np.where(ho.date.dt.month >= 10,
                                 ho.date.dt.year.astype(str) + "-" +
                                 (ho.date.dt.year + 1).astype(str).str[2:],
                                 (ho.date.dt.year - 1).astype(str) + "-" +
                                 ho.date.dt.year.astype(str).str[2:])
    print(f"\n=== scenes per month / season-year ===")
    print(ho.groupby("month").size().to_string())
    print(ho.groupby("season_year").size().to_string())
    print(f"\n=== drift availability under the FROZEN bank ===")
    n_scored = int(ho.drift_V1_frozen_baseline_bank.notna().sum())
    print(f"  scored {n_scored}/{len(ho)}; unscored because bank < 8: "
          f"{sorted(ho.loc[ho.drift_V1_frozen_baseline_bank.isna(), 'date'].dt.date.astype(str).tolist())}")

    print(f"\n=== state timeline (held-out) ===")
    states = {}
    for t in r1["ho_trace"]:
        states[t["state"]] = states.get(t["state"], 0) + 1
    print(f"  observations by state: {states}")

    ga = gap_audit(held, r1["res"])
    print(f"\n=== silence audit ===")
    print(f"  gaps > {STALE} d: {ga['n_gaps']}")
    for g in ga["gaps_over_stale_limit"]:
        print(f"    {g['from']} -> {g['to']}  {g['days']} d")
    print(f"  R-30 alerts raised on the whole run: {len(ga['r30_alerts'])}")
    print(f"  AUDIT: {ga['audit_status']}")

    ho.to_csv(DATA / "heldout_scenes.csv", index=False)
    pd.DataFrame(ho_alerts).to_csv(DATA / "heldout_alerts.csv", index=False)
    (DATA / "heldout_replay.json").write_text(json.dumps({
        "heldout_window": [str(P.HOLDOUT_START), str(P.HOLDOUT_END)],
        "n_heldout_scenes": int(len(held)),
        "n_alerts": len(ho_alerts),
        "alerts": ho_alerts,
        "state_counts": states,
        "drift_scored": n_scored,
        "drift_unscored_dates": sorted(ho.loc[
            ho.drift_V1_frozen_baseline_bank.isna(), "date"].dt.date.astype(str)),
        "final_state": r1["res"]["state"],
    }, indent=1, default=str))
    (DATA / "heldout_gaps.json").write_text(json.dumps(ga, indent=1, default=str))
    (DATA / "replay_determinism.json").write_text(json.dumps(det, indent=1))
    print(f"\nsaved -> {DATA/'heldout_replay.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())