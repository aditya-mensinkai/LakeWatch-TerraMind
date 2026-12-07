"""Phase 8 — precondition checks.  Run before writing any rule.

The brief names five frozen artifacts that must exist and hash-match, and states
that Phase 7 may be unfinished but the alert logic MUST run without the probe.

Writes `phase8/data/preconditions.json`.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase4"))
RESULTS: list[dict] = []


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check(name: str, ok: bool, detail: str, blocking: bool = True) -> None:
    RESULTS.append({"check": name, "ok": bool(ok), "detail": detail,
                    "blocking": bool(blocking)})
    tag = "PASS" if ok else ("FAIL" if blocking else "FAIL(non-blocking)")
    print(f"  [{tag}] {name}\n         {detail}")


def main() -> int:
    print("=== 1. registry with the version bump defining INTERIOR vs water core ===")
    reg = ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg"
    check("registry v3.0.0 present", reg.exists(), str(reg.relative_to(ROOT)))
    import geopandas as gpd
    t = gpd.read_file(reg, layer="tokens")
    has_wc = "water_class" in t.columns
    check("water_class column defines the scoring set", has_wc,
          f"water_class values {t.water_class.value_counts().to_dict()}"
          if has_wc else "MISSING")
    core = t[(t.lake == "bellandur") & (t["class"] == "INTERIOR") & t.is_owned
             & (t.water_class == "CORE")]
    check("Bellandur CORE scoring tokens", len(core) > 0,
          f"{len(core)} CORE tokens, chips {sorted(core.chip_id.unique())}, "
          f"sub-zones {sorted(core.sub_zone.unique())}")

    print("\n=== 2. Phase 5 baseline, contract D5, regimes ===")
    fz = ROOT / "phase5" / "data" / "FREEZE.json"
    free = json.loads(fz.read_text()) if fz.exists() else {}
    bad = []
    for rel, want in free.get("sha256", {}).items():
        p = ROOT / "phase5" / rel
        if not p.exists() or sha(p) != want:
            bad.append(rel)
    check("Phase 5 FREEZE hashes still verify", fz.exists() and not bad,
          f"{len(free.get('sha256', {}))} artifacts, changed: {bad or 'none'}")
    d5 = free.get("drift_scorer", {})
    check("Phase 5 drift scorer frozen (regime-aware baseline)", bool(d5),
          f"layer {d5.get('layer')}, {d5.get('n_tokens')} tokens, "
          f"bank W={d5.get('bank', {}).get('W_days')}d")
    ctr = ROOT / "phase5" / "data" / "scoring_contract.json"
    c = json.loads(ctr.read_text()) if ctr.exists() else {}
    purpose = c.get("decisions", {}).get("D5_purpose")
    check("contract D5 (purpose) present", bool(purpose), f"D5 = {purpose}")
    cp = ROOT / "phase5" / "data" / "changepoint_model.json"
    check("Phase 5 change-point / regime results present", cp.exists(),
          f"{cp.relative_to(ROOT)} ({cp.stat().st_size/1024:.1f} KB)")

    print("\n=== 3. Phase 4 findings ===")
    for rel, what in (("PHASE4_REPORT.md", "batch effect section 5.4"),
                      ("data/context_dependence.csv", "context dependence")):
        p = ROOT / "phase4" / rel
        check(f"Phase 4 {what}", p.exists(),
              f"{rel} ({p.stat().st_size/1024:.1f} KB)" if p.exists() else "MISSING")

    print("\n=== 4. Phase 7 plan v1.0.0 and Amendment 1 ===")
    plan = ROOT / "phase7" / "PHASE7_ANALYSIS_PLAN.md"
    amd = ROOT / "phase7" / "PHASE7_ANALYSIS_PLAN_AMENDMENT_1.md"
    side = ROOT / "phase7" / "data" / "amendment_1.sha256"
    want = {}
    if side.exists():
        for line in side.read_text().splitlines():
            if line and not line.startswith("#"):
                parts = line.split()
                if len(parts) < 2:
                    continue
                h, f = parts[0], parts[1]
                want[f] = h
    check("plan v1.0.0 hash matches", plan.exists()
          and want.get("PHASE7_ANALYSIS_PLAN.md") == sha(plan),
          f"{sha(plan)[:16]} vs recorded "
          f"{(want.get('PHASE7_ANALYSIS_PLAN.md') or 'none')[:16]}")
    check("Amendment 1 hash matches", amd.exists()
          and want.get("PHASE7_ANALYSIS_PLAN_AMENDMENT_1.md") == sha(amd),
          f"{sha(amd)[:16]} vs recorded "
          f"{(want.get('PHASE7_ANALYSIS_PLAN_AMENDMENT_1.md') or 'none')[:16]}")

    print("\n=== 5. the alert logic must run WITHOUT the probe ===")
    probe_artifacts = list((ROOT / "phase7" / "data").glob("*comparator*"))
    p7_blocked = ROOT / "phase7" / "PHASE7_BLOCKED.md"
    check("no probe exists, so every rule must be index-based", not probe_artifacts,
          f"probe artifacts found: {[p.name for p in probe_artifacts]}"
          if probe_artifacts else
          "no probe artifacts; Phase 7 is blocked at preconditions "
          f"({p7_blocked.exists()}), so the probe fields stay null")
    obs = ROOT / "phase3" / "data" / "observation_table.csv"
    check("observation table present", obs.exists(),
          f"{obs.stat().st_size/1024:.0f} KB")
    # the 10 m absolute indicator layer is a PHASE 5 artifact (Phase 5 Task 5),
    # not Phase 6 -- Phase 6 consumed it, it did not produce it
    absl = ROOT / "phase5" / "data" / "task5_absolute_baseline.csv"
    thr = ROOT / "phase5" / "data" / "task5_state_thresholds.json"
    check("Phase 5 absolute indicator layer (10 m) present", absl.exists(),
          f"{absl.relative_to(ROOT)} ({absl.stat().st_size/1024:.1f} KB)"
          if absl.exists() else "MISSING")
    check("Phase 5 state thresholds present", thr.exists(),
          json.loads(thr.read_text())["cuts_derived_by"] if thr.exists()
          else "MISSING")

    blocking = [r for r in RESULTS if r["blocking"]]
    fails = [r["check"] for r in blocking if not r["ok"]]
    print("\n=== verdict ===")
    print(f"  blocking checks {len(blocking)}, failing {len(fails)}")
    for f in fails:
        print(f"    FAIL {f}")
    print(f"  PROCEED: {not fails}")
    (ROOT / "phase8" / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "phase8" / "data" / "preconditions.json").write_text(json.dumps(
        {"checks": RESULTS, "blocking_failures": fails, "proceed": not fails},
        indent=1, default=str))
    print("saved -> phase8/data/preconditions.json")
    return 0 if not fails else 3


if __name__ == "__main__":
    sys.exit(main())
