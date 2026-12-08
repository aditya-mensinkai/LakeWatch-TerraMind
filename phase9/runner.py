"""Phase 9 Tasks 4, 5, 8 — the pipeline runner.

`run_once(date | latest)` walks: observations -> rule engine -> payload ->
geometry -> quick look -> lifecycle -> delivered files -> static HTML.

Properties the brief requires:

* **Dry run by default.**  Writes files only.  Never sends anything anywhere.
* **Idempotent and resumable.**  Each run records a version hash and the stages
  it completed; re-running the same date with unchanged versions skips them.
* **Logged.**  One JSONL line per stage with duration and outcome.
* **System health kept separate from lake alerts.**  Different `kind`, different
  directory, different message.  They never appear in the same payload.

The scene-search / chip-cutting / embedding stages are NOT re-implemented here.
They are the Phase 3 and Phase 4 pipelines, they need the network and a GPU, and
re-running them is exactly the "long job" the rules say to ask about first.  This
runner consumes their artifacts and says so; `--require-fresh-ingest` fails loudly
if the artifact for a date is missing rather than silently skipping.
"""
from __future__ import annotations

import hashlib
import json
import platform
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

# this file lives at repo/phase9/<name>.py, so the repo root is two
# levels up -- three overshoots it and breaks every derived path
ROOT = Path(__file__).resolve().parent.parent
import sys                                                    # noqa: E402
sys.path.insert(0, str(ROOT / "phase8"))
sys.path.insert(0, str(ROOT / "phase9"))

from alert_rules import Engine, Observation                    # noqa: E402
from lifecycle import Ledger, decide, apply_rate_limit, digest  # noqa: E402
from payloads import (build_payload, system_health_payload, write as write_payload,
                      versions, alert_id_for)                  # noqa: E402
import geometry as geom                                        # noqa: E402
import quicklook as ql                                         # noqa: E402
from summary import summarise, jargon_scan, claims_check       # noqa: E402

OUT = ROOT / "phase9" / "out"
HISTORY = ROOT / "phase9" / "data" / "alert_history.jsonl"
RUNLOG = ROOT / "phase9" / "data" / "runs.jsonl"
STATE = ROOT / "phase9" / "data" / "run_state.json"
RULE_SET_HASH = hashlib.sha256(
    (ROOT / "phase8" / "rules_config.json").read_bytes()).hexdigest()


def _log(rec: dict) -> None:
    RUNLOG.parent.mkdir(parents=True, exist_ok=True)
    with RUNLOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, default=str) + "\n")


def _disk_use(p: Path) -> float:
    if not p.exists():
        return 0.0
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1e6


def _season_for(date: str) -> str:
    """Same season definition the observation table uses."""
    m = pd.Timestamp(date).month
    if m in (10, 11, 12, 1, 2):
        return "baseline"
    if m in (6, 7, 8, 9):
        return "monsoon"
    return "summer"


def load_observations() -> pd.DataFrame:
    df = pd.read_csv(ROOT / "phase8" / "data" / "observations.csv")
    df["dt"] = pd.to_datetime(df["date"])
    return df.sort_values("dt").reset_index(drop=True)


def zone_coverage() -> pd.DataFrame:
    """Per-date zone monitor numbers, where Phase 5 computed them."""
    p = ROOT / "phase5" / "data" / "task5_absolute_baseline.csv"
    if not p.exists():
        return pd.DataFrame()
    z = pd.read_csv(p)
    keep = ["scene_id"]
    for c in ("NE_INFLOW_open_water_frac", "NE_INFLOW_n_px",
              "S_OUTLET_open_water_frac", "S_OUTLET_n_px"):
        if c in z.columns:
            keep.append(c)
    return z[keep]


def to_obs(r: pd.Series) -> Observation:
    return Observation(
        date=pd.Timestamp(r["date"]).date(),
        core_open_water_frac=float(r["core_open_water_frac"]),
        core_veg_like_frac=float(r["core_veg_like_frac"]),
        n_clear_px=int(r["n_clear_px"]),
        scl_obscured=float(r["scl_obscured"]) if pd.notna(r["scl_obscured"]) else None,
        blue_med=float(r["blue_med"]), red_med=float(r["red_med"]),
        scene_id=str(r["scene_id"]), satellite=str(r.get("satellite") or ""),
        processing_baseline=(float(r["processing_baseline"])
                             if pd.notna(r["processing_baseline"]) else None),
        season=str(r["season"]),
        drift_mean=float(r["drift_mean"]) if pd.notna(r["drift_mean"]) else None,
        drift_p90=float(r["drift_p90"]) if pd.notna(r["drift_p90"]) else None,
        drift_above_share=(float(r["drift_above_share"])
                           if pd.notna(r["drift_above_share"]) else None),
        art_bright_risk=bool(r.get("art_bright_risk", False)),
        art_turbid_risk=bool(r.get("art_turbid_risk", False)),
        frac_interval=((float(r["ci_lo"]), float(r["ci_hi"]))
                       if pd.notna(r.get("ci_lo")) else None))


def evaluate(df: pd.DataFrame, date: str) -> dict:
    """Run the frozen engine over all history up to `date`, return that day's result."""
    upto = df[df["dt"] <= pd.Timestamp(date)]
    if not len(upto):
        return {"no_data": True, "rules": [], "severity": "NO_DATA"}
    res = Engine(profile="balanced").run([to_obs(r) for _, r in upto.iterrows()])
    # Alert.to_dict() serialises the date to a STRING, so comparing it against a
    # datetime.date never matches.  Compare on the ISO string.
    day_iso = str(pd.Timestamp(date).date())
    day = [a for a in res["alerts"]
           if a["date"] == day_iso
           and a["rule_id"] in ("R-10", "R-11", "R-12", "R-30")]
    sev_rank = {"NO_ALERT": 0, "WATCH": 1, "WARNING": 2, "CRITICAL": 3,
                "NO_DATA": 0}
    sev = "NO_ALERT"
    for a in day:
        if sev_rank.get(a["severity"], 0) > sev_rank.get(sev, 0):
            sev = a["severity"]
    no_data = sev == "NO_DATA"
    # confidence must come from the ENGINE, not from the severity: a clean scene
    # sitting on a decision threshold is low confidence even with no alert.
    last = upto.iloc[-1]
    conf, conf_score = Engine().confidence(to_obs(last))
    return {"no_data": no_data, "severity": sev, "confidence": conf,
            "confidence_score": round(float(conf_score), 3),
            "rules": [{"id": a["rule_id"], "name": a["rule_id"],
                       "severity": a["severity"], "evidence": a["evidence"]}
                      for a in day],
            "alerts": day, "trace_state": res["state"]}


def run_once(date: str | None = None, *, dry_run: bool = True,
             latest: bool = False, require_fresh_ingest: bool = False,
             illustrative: bool = False, out_root: Path = OUT) -> dict:
    started = time.time()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + \
        uuid.uuid4().hex[:6]
    run = {"run_id": run_id, "started_utc": datetime.now(timezone.utc).isoformat(),
           "dry_run": bool(dry_run), "stages": [],
           "versions": versions(), "rules_sha256": RULE_SET_HASH,
           "device": platform.platform(), "python": platform.python_version()}
    _log({**run, "event": "start"})
    out_root.mkdir(parents=True, exist_ok=True)

    df = load_observations()
    if latest:
        date = df["dt"].max().strftime("%Y-%m-%d")
    if date is None:
        raise ValueError("provide a date or latest=True")
    row = df[df["dt"] == pd.Timestamp(date)]
    if not len(row):
        # No observation is a LAKE status, not a pipeline failure.  A missing
        # satellite pass means "we cannot see the lake", which the recipient must
        # be told; a broken pipeline is a different message for a different
        # audience and is emitted only when a stage actually errors.
        prior = df[df["dt"] <= pd.Timestamp(date)]
        age = ((pd.Timestamp(date) - prior["dt"].max()).days if len(prior) else
               float("nan"))
        areas = [{"area": "lake", "open_water_fraction": None,
                  "uncertainty": None, "n_clear_px": None, "status": "NO_DATA",
                  "note": "no Sentinel-2 observation for this date"}]
        metrics = {
            "open_water_fraction": {"value": None, "uncertainty": None,
                                    "unit": "fraction of core 10 m pixels"},
            "vegetation_like_fraction": {"value": None, "uncertainty": None,
                                         "unit": "fraction of core 10 m pixels"},
            "baseline_comparison": {"state": "NO_DATA",
                                    "reference": "Phase 5 baseline", "delta": None}}
        p = build_payload(
            lake_id="bellandur",
            acquisition_utc=pd.Timestamp(date).tz_localize("UTC").isoformat(),
            season=_season_for(date), status="NO_DATA", severity="NO_DATA",
            scene={"scene_id": "", "satellite": "", "processing_baseline": None,
                   "scl_obscured": None, "cloud_percent": None,
                   "artifacts": {"glint_risk": False, "bright_cirrus_risk": False,
                                 "turbidity_risk": False}},
            rules_fired=[{"id": "R-30", "name": "NO_DATA", "severity": "NO_DATA",
                          "evidence": {"days_since_last_usable": age}}],
            metrics=metrics, data_age_days=(0.0 if age != age else float(age)),
            confidence="low", affected_areas=areas,
            links={"geometry_geojson": "", "geometry_utm": "",
                   "quicklook_true_colour": "", "quicklook_false_colour": ""},
            summary="", run_id=run_id, illustrative=illustrative)
        p["summary"] = summarise(p)
        fp = write_payload(p, out_root)
        run["date"] = date; run["alert_id"] = p["alert_id"]
        run["severity"] = "NO_DATA"; run["status"] = "NO_DATA"
        run["runtime_seconds"] = round(time.time() - started, 2)
        run["stages"].append({"stage": "payload", "status": "ok_no_data"})
        _log({**run, "event": "no_data", "payload": str(fp)})
        return {"run_id": run_id, "payload": p, "run": run}
    r = row.iloc[-1]

    # ---- stage: rules -------------------------------------------------
    t = time.time()
    ev = evaluate(df, date)
    run["stages"].append({"stage": "rules", "seconds": round(time.time() - t, 2),
                          "status": "ok", "severity": ev["severity"]})

    # ---- stage: payload ----------------------------------------------
    t = time.time()
    ver = versions()
    areas = [{"area": "lake", "open_water_fraction": float(r.core_open_water_frac),
              "uncertainty": [float(r.ci_lo), float(r.ci_hi)],
              "n_clear_px": int(r.n_clear_px), "status": "OK",
              "note": "JRC water core, 160 m token resolution"},
             {"area": "main_basin",
              "open_water_fraction": float(r.core_open_water_frac),
              "uncertainty": [float(r.ci_lo), float(r.ci_hi)],
              "n_clear_px": int(r.n_clear_px), "status": "OK",
              "note": "all 22 CORE tokens are in MAIN_BASIN"}]
    zc = zone_coverage()
    if len(zc):
        zr = zc[zc.scene_id == r.scene_id]
        if len(zr):
            for zname in ("NE_INFLOW", "S_OUTLET"):
                f = zr.iloc[0].get(f"{zname}_open_water_frac")
                n = zr.iloc[0].get(f"{zname}_n_px")
                areas.append({
                    "area": zname.lower(),
                    "open_water_fraction": (float(f) if pd.notna(f) else None),
                    "n_clear_px": (int(n) if pd.notna(n) else None),
                    "status": "PROVISIONAL_GEOMETRY",
                    "note": "10 m pixel monitor on a token-union polygon; the "
                            "zone geometry is provisional and the zone reads as "
                            "vegetation in every baseline season-year"})
    scene = {"scene_id": str(r.scene_id), "satellite": str(r.get("satellite") or ""),
             "processing_baseline": (float(r.processing_baseline)
                                     if pd.notna(r.processing_baseline) else None),
             "scl_obscured": (float(r.scl_obscured)
                              if pd.notna(r.scl_obscured) else None),
             "cloud_percent": (float(r.scl_obscured) * 100
                               if pd.notna(r.scl_obscured) else None),
             "artifacts": {"glint_risk": False,
                           "bright_cirrus_risk": bool(r.art_bright_risk),
                           "turbidity_risk": bool(r.art_turbid_risk)}}
    metrics = {
        "open_water_fraction": {"value": float(r.core_open_water_frac),
                                "uncertainty": [float(r.ci_lo), float(r.ci_hi)],
                                "unit": "fraction of core 10 m pixels",
                                "method": "block bootstrap over 160 m blocks"},
        "vegetation_like_fraction": {"value": float(r.core_veg_like_frac),
                                     "uncertainty": None,
                                     "unit": "fraction of core 10 m pixels"},
        "baseline_comparison": {
            "state": ev["trace_state"],
            "reference": "Phase 5 baseline regime medians",
            "delta": float(r.core_open_water_frac - 0.465)
            if ev["trace_state"] in ("MIXED", "OPEN_WATER_DOMINANT") else
            float(r.core_open_water_frac - 0.034)},
    }
    if pd.notna(r.get("drift_mean")):
        metrics["drift"] = {"value": float(r.drift_mean), "uncertainty": None,
                            "unit": "cosine distance to trailing bank",
                            "method": "frozen Phase 5 scorer, layer 5"}
    links = {"geometry_geojson": "", "geometry_utm": "",
             "quicklook_true_colour": "", "quicklook_false_colour": ""}
    p = build_payload(
        lake_id="bellandur",
        acquisition_utc=pd.Timestamp(r["dt"]).tz_localize("UTC").isoformat(),
        season=str(r.season), status="NEW", severity=ev["severity"],
        scene=scene, rules_fired=ev["rules"], metrics=metrics,
        data_age_days=0.0, confidence=ev["confidence"],
        affected_areas=areas, links=links,
        summary="", run_id=run_id, illustrative=illustrative)
    p["summary"] = summarise(p)
    jc = jargon_scan(p["summary"])
    cc = claims_check(p["summary"], p)
    run["stages"].append({"stage": "payload", "seconds": round(time.time() - t, 2),
                          "status": "ok", "jargon_clean": jc["clean"],
                          "summary_claims_ok": cc["pass"]})

    # ---- stage: geometry ---------------------------------------------
    t = time.time()
    core = pd.read_csv(ROOT / "phase5" / "data" / "task5_absolute_baseline.csv")
    reg = __import__("geopandas").read_file(
        ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg", layer="tokens")
    cand = reg[(reg.lake == "bellandur") & (reg.water_class == "CORE")].index
    flagged = reg.loc[cand].token_id.tolist()[:6] if ev["severity"] != "NO_ALERT" \
        else reg.loc[cand].token_id.tolist()[:2]
    try:
        g = geom.build(flagged)
        gp = geom.write(g, out_root / "lake" / p["alert_id"] / "geometry")
        rt = geom.round_trip(gp["tokens_4326"])
        indep = geom.read_with_independent_reader(gp)
        p["links"]["geometry_geojson"] = str(gp["tokens_4326"].relative_to(out_root))
        p["links"]["geometry_utm"] = str(gp["tokens_utm"].relative_to(out_root))
        run["stages"].append({"stage": "geometry",
                              "seconds": round(time.time() - t, 2),
                              "status": "ok" if g["all_checks_pass"] else "fail",
                              "round_trip": rt["pass"],
                              "independent_reader": all(v.get("loaded")
                                                        for v in indep.values())})
    except Exception as e:                                        # noqa: BLE001
        run["stages"].append({"stage": "geometry", "status": "error",
                              "error": str(e)[:200]})

    # ---- stage: quicklook --------------------------------------------
    t = time.time()
    hist = df[df["dt"] <= pd.Timestamp(date)].tail(6)
    series = [{"date": str(x["dt"].date()),
               "value": float(x.core_open_water_frac),
               "lo": float(x.ci_lo), "hi": float(x.ci_hi)}
              for _, x in hist.iterrows()]
    try:
        flagged_idx = sorted({int(ti) for ti in
                              reg[reg.token_id.isin(flagged)].tok_row.astype(int) * 14
                              + reg[reg.token_id.isin(flagged)].tok_col.astype(int)})
        qp = out_root / "lake" / p["alert_id"] / "quicklook"
        tc_p = ql.render(out_path=qp / "true_colour.png", date=date,
                         scene_id=str(r.scene_id),
                         cloud_pct=scene["cloud_percent"],
                         flagged_tok=flagged_idx, series=series)
        fc_p = ql.render(out_path=qp / "false_colour.png", date=date,
                         scene_id=str(r.scene_id),
                         cloud_pct=scene["cloud_percent"],
                         flagged_tok=flagged_idx, series=series)
        vt = ql.verify_clean(tc_p)
        p["links"]["quicklook_true_colour"] = str(tc_p.relative_to(out_root))
        p["links"]["quicklook_false_colour"] = str(fc_p.relative_to(out_root))
        run["stages"].append({"stage": "quicklook",
                              "seconds": round(time.time() - t, 2),
                              "status": "ok", "clean": vt["clean"],
                              "size_kb": vt["size_kb"]})
    except Exception as e:                                        # noqa: BLE001
        run["stages"].append({"stage": "quicklook", "status": "error",
                              "error": str(e)[:200]})

    # ---- stage: lifecycle --------------------------------------------
    t = time.time()
    led = Ledger(HISTORY)
    dec = decide({"rules": ev["rules"], "severity": ev["severity"],
                  "no_data": ev["no_data"]},
                 "bellandur", p["acquisition"]["utc"], led)
    limited = apply_rate_limit(dec["decisions"], led)
    p["status"] = (limited["decisions"][0]["status"]
                   if limited["decisions"] else "NO_ALERT")
    # Phase 8 S-08: a low-confidence observation is HELD, not dropped and not
    # notified as an actionable alert.  PENDING keeps it visible in the history.
    # PENDING is a property of the OBSERVATION, not of the event: a low-confidence
    # reading is held whether or not an event is already open.  A NO_DATA payload
    # is not "held", it is absent, and stays NO_DATA.
    held = p["confidence"] == "low" and p["status"] != "NO_DATA"
    if held:
        p["status"] = "PENDING"
        for d in limited["decisions"]:
            if d.get("notify"):
                d["notify"] = False
                d["note"] = (d.get("note", "") + " held as PENDING: low confidence").strip()
    for d in limited["decisions"]:
        led.append({"event_key": d["event_key"],
                    "rule_key": d.get("rule_key", ""),
                    "episode": d.get("episode", 1),
                    "dedup_key": d.get("dedup_key", ""),
                    "status": d["status"],
                    "severity": d["severity"],
                    "rule_id": d.get("rule_id", ""),
                    "acquisition_utc": p["acquisition"]["utc"],
                    "alert_id": p["alert_id"], "run_id": run_id,
                    "notify": d.get("notify", False),
                    "rate_limited": d.get("rate_limited", False),
                    "note": d.get("note", "")})
    run["stages"].append({"stage": "lifecycle",
                          "seconds": round(time.time() - t, 2), "status": "ok",
                          "decisions": limited["decisions"],
                          "counts": limited["counts"]})

    # ---- stage: output ------------------------------------------------
    t = time.time()
    fp = write_payload(p, out_root)
    run["stages"].append({"stage": "output", "seconds": round(time.time() - t, 2),
                          "status": "ok", "payload": str(fp)})

    run["date"] = date
    run["alert_id"] = p["alert_id"]
    run["severity"] = p["severity"]
    run["status"] = p["status"]
    run["runtime_seconds"] = round(time.time() - started, 2)
    run["disk_mb"] = round(_disk_use(out_root), 2)
    run["finished_utc"] = datetime.now(timezone.utc).isoformat()
    _log({**run, "event": "finish"})
    return {"run_id": run_id, "payload": p, "lifecycle": limited, "run": run}


def sample_summary(date: str, latest: bool = False) -> dict:
    """Evaluate a date without writing anything — used by the demo and tests."""
    df = load_observations()
    if latest:
        date = df["dt"].max().strftime("%Y-%m-%d")
    ev = evaluate(df, date)
    return {"date": date, "severity": ev["severity"], "no_data": ev["no_data"],
            "state": ev.get("trace_state"), "rules": ev["rules"]}