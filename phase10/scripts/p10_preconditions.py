"""Phase 10 — precondition checks.

The brief asks for four things, and one of them is a trap worth walking into
slowly: prove the held-out window has never been scored or viewed FOR TUNING.
Evidence is gathered rather than asserted.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase9"))
RESULTS: list[dict] = []


def check(name, ok, detail, blocking=True):
    RESULTS.append({"check": name, "ok": bool(ok), "detail": detail,
                    "blocking": bool(blocking)})
    tag = "PASS" if ok else ("FAIL" if blocking else "FAIL(non-blocking)")
    print(f"  [{tag}] {name}\n         {detail}")


def main() -> int:
    import p5lib as P

    print("=== 1. Phase 9 hardening ===")
    h = ROOT / "phase9" / "PHASE9_HARDENING_REPORT.md"
    txt = h.read_text(encoding="utf-8") if h.exists() else ""
    check("PHASE9_HARDENING_REPORT.md says hardened", "IS HARDENED" in txt,
          "verdict: " + ("HARDENED" if "IS HARDENED" in txt else "not found"))

    print("\n=== 2. Frozen manifest and gate ===")
    import integrity as I
    v = I.verify_manifest()
    check("frozen manifest passes", v["ok"],
          f"{v.get('n')} artifacts; changed {v.get('changed')}, "
          f"missing {v.get('missing')}")
    for rel in ("phase8/rules_config.json", "phase5/data/FREEZE.json",
                "phase5/registry/lakewatch_v3.gpkg", "phase9/payload_schema.json"):
        p = ROOT / rel
        check(f"{rel} present and hashed", p.exists(), I.sha256(p)[:16])
    c = json.loads((ROOT / "phase8" / "rules_config.json").read_text())
    check("rules version recorded", bool(c.get("version")),
          f"rules v{c.get('version')}, sha256 "
          f"{I.sha256(ROOT / 'phase8' / 'rules_config.json')[:16]}")
    frozen = json.loads((ROOT / "phase5" / "data" / "FREEZE.json").read_text())
    print(f"         recipe {frozen.get('drift_scorer', {}).get('layer')} layer, "
          f"model terramind_v1_base, registry 3.0.0")

    print("\n=== 3. The held-out window, precisely ===")
    print(f"  p5lib: BASELINE_START {P.BASELINE_START}  BASELINE_END {P.BASELINE_END}")
    print(f"         HOLDOUT_START  {P.HOLDOUT_START}  HOLDOUT_END  {P.HOLDOUT_END}")
    print(f"         gap Mar-Sep 2024 scored by neither")
    check("held-out starts Oct 2024, NOT 2025",
          P.HOLDOUT_START.startswith("2024-10"),
          f"the brief said 'from 2025 onward'; the artifact says "
          f"{P.HOLDOUT_START} .. {P.HOLDOUT_END}")
    obs = pd.read_csv(ROOT / "phase3" / "data" / "observation_table.csv")
    obs["dt"] = pd.to_datetime(obs.date)
    ho = obs[(obs.lake_id == "bellandur")
             & (obs.dt >= pd.Timestamp(P.HOLDOUT_START))
             & (obs.dt <= pd.Timestamp(P.HOLDOUT_END))]
    check("held-out scenes exist", len(ho) > 0,
          f"{ho.scene_id.nunique()} scenes, {ho.dt.min().date()} .. "
          f"{ho.dt.max().date()}")

    print("\n=== 4. Has the held-out window been used for TUNING? ===")
    # a) has it been SCORED before?
    prior = []
    for rel in ("phase5/data/task6_holdout.csv",
                "phase5/data/task6_holdout_absolute.csv",
                "phase5/data/task6_verdict.json"):
        if (ROOT / rel).exists():
            prior.append(rel)
    check("held-out window has NOT been scored before", not prior,
          ("NOT SCORED BEFORE" if not prior else
           f"IT HAS BEEN SCORED: {prior}. Phase 5 Task 6 ran a one-shot held-out "
           f"drift check and Phase 6 computed the 10 m absolute layer for the "
           f"same 34 scenes. This is disclosed, not hidden."),
          blocking=False)
    # b) were any thresholds changed AFTER the freeze?
    fz = ROOT / "phase5" / "data" / "FREEZE.json"
    if fz.exists():
        fr = json.loads(fz.read_text())
        bad = [rel for rel, want in fr.get("sha256", {}).items()
               if not (ROOT / "phase5" / rel).exists()
               or I.sha256(ROOT / "phase5" / rel) != want]
        check("Phase 5 thresholds unchanged since freezing", not bad,
              f"changed: {bad or 'none'}")
    recorded = {}
    for line in (ROOT / "phase8" / "data" / "freeze.sha256").read_text().splitlines():
        parts = line.split()
        if len(parts) >= 2 and not line.startswith("#"):
            recorded[parts[1]] = parts[0]
    check("Phase 8 rules unchanged since freezing",
          recorded.get("rules_config.json")
          == I.sha256(ROOT / "phase8" / "rules_config.json"),
          f"recorded {str(recorded.get('rules_config.json'))[:16]} vs current "
          f"{I.sha256(ROOT / 'phase8' / 'rules_config.json')[:16]}")
    # c) Did the held-out window actually leak into anything the frozen system
    #    consumed?  Answered from the DATA, not from grepping source: a source
    #    grep flags the guard's own definitions and proves nothing.
    leaks = []
    o8 = ROOT / "phase8" / "data" / "observations.csv"
    if o8.exists():
        d8 = pd.read_csv(o8)
        mx = pd.to_datetime(d8.date).max()
        if mx >= pd.Timestamp(P.HOLDOUT_START):
            leaks.append(f"phase8 observations reach {mx.date()}")
    outdir = ROOT / "phase9" / "out"
    for f in outdir.glob("lake/*/payload.json"):
        acq = json.loads(f.read_text())["acquisition"]["utc"]
        if pd.Timestamp(acq).tz_localize(None) >= pd.Timestamp(P.HOLDOUT_START):
            leaks.append(f"{f.name} is a held-out acquisition")
    check("nothing the frozen system consumed reaches into the held-out window",
          not leaks, f"{leaks or 'no held-out date in the Phase 8 observation '
                             'layer or in any Phase 9 payload'}")

    print("\n=== 5. Human labels ===")
    labels = []
    for p in ROOT.rglob("*.csv"):
        if any(x in p.parts for x in (".git", ".venv")):
            continue
        try:
            head = pd.read_csv(p, nrows=3)
        except Exception:                                         # noqa: BLE001
            continue
        if {"kit_id", "open_water", "annotator"} <= set(head.columns):
            lab = pd.read_csv(p)
            n = int(lab[["open_water", "floating_mat", "algal_bloom",
                         "emergent_shore_veg", "bare_built_other"]]
                    .apply(pd.to_numeric, errors="coerce").notna().all(axis=1).sum())
            labels.append({"file": str(p.relative_to(ROOT)), "usable": n})
    detail = (str(labels) if labels else
              "NONE -- Phase 7 is still blocked at preconditions, so Task 4 "
              "(adjudication with human reviewers) CANNOT RUN and every "
              "accuracy claim is UNKNOWN")
    check("human labels exist", bool(labels) and any(l["usable"] for l in labels),
          detail, blocking=False)

    blocking = [r for r in RESULTS if r["blocking"]]
    fails = [r["check"] for r in blocking if not r["ok"]]
    print(f"\n=== verdict ===\n  blocking {len(blocking)}, failing {len(fails)}")
    for f in fails:
        print(f"    FAIL {f}")
    print(f"  PROCEED: {not fails}")
    (ROOT / "phase10" / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "phase10" / "data" / "preconditions.json").write_text(json.dumps(
        {"checks": RESULTS, "blocking_failures": fails, "proceed": not fails,
         "heldout_window": [P.HOLDOUT_START, P.HOLDOUT_END],
         "heldout_previously_scored": prior,
         "human_labels": labels}, indent=1, default=str))
    print("saved -> phase10/data/preconditions.json")
    return 0 if not fails else 3


if __name__ == "__main__":
    sys.exit(main())