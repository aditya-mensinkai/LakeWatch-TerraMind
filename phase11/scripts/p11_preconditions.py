"""Phase 11 — precondition gate.

The brief's first precondition is a hard gate:

    "PHASE10_REPORT.md exists. Its verdict is READY or READY WITH CHANGES.
     If NOT READY or INCONCLUSIVE, stop and report what is missing."

This script checks that gate and the frozen manifest, and if the gate fails it
stops rather than starting Tasks 1-3 and 6-8.  The "can start now" list in the
brief is scoped by the RECIPIENT gate (Tasks 4-5); it does not override the
verdict gate, which is upstream of everything.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase9"))
RESULTS: list[dict] = []

READY_TOKENS = ("READY WITH CHANGES", "READY FOR SHADOW")
STOP_TOKENS = ("NOT READY", "INCONCLUSIVE")


def check(name, ok, detail):
    RESULTS.append({"check": name, "ok": bool(ok), "detail": detail})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}\n         {detail}")


def main() -> int:
    print("=== 1. Phase 10 verdict gate ===")
    rep = ROOT / "phase10" / "PHASE10_REPORT.md"
    check("PHASE10_REPORT.md exists", rep.exists(), str(rep.relative_to(ROOT)))
    txt = rep.read_text(encoding="utf-8") if rep.exists() else ""
    m = re.search(r"\*\*Verdict:\s*([^*]+)\*\*", txt)
    verdict = m.group(1).strip() if m else "not stated"
    print(f"         verdict reads: {verdict}")

    stopped = any(t in verdict.upper() for t in STOP_TOKENS)
    ready = any(t in verdict.upper() for t in READY_TOKENS)
    check("verdict permits Phase 11 to start", ready and not stopped,
          f"'{verdict}' -> "
          + ("STOP: the gate requires READY or READY WITH CHANGES"
             if stopped else "permitted"))

    print("\n=== 2. Frozen-file manifest ===")
    import integrity as I
    v = I.verify_manifest()
    check("frozen manifest passes", v["ok"],
          f"{v.get('n')} artifacts; changed {v.get('changed')}, "
          f"missing {v.get('missing')}")

    print("\n=== 3. What Phase 10 recorded as failing ===")
    fails = re.findall(r"\|\s*\*\*?\(([cd])\)[^|]*\|\s*\*\*FAIL\*\*", txt)
    print(f"         pre-registered criteria recorded as FAIL: {fails or 'none found'}")
    for line in txt.splitlines():
        if "FAIL" in line and ("silence" in line.lower() or "NO_DATA" in line):
            print(f"         {line.strip()[:110]}")

    print("\n=== 4. Missing decisions (the recipient gate, Tasks 4-5) ===")
    dcfg = json.loads((ROOT / "phase9" / "delivery_config.json").read_text())
    recips = dcfg.get("recipients", {})
    needed = {
        "named recipient": recips.get("status") != "UNKNOWN"
        and bool(recips.get("value")),
        "named feedback reviewer": False,
        "approved delivery channel": any(
            dcfg["channels"][c].get("enabled") for c in ("email", "webhook",
                                                         "dashboard")),
        "agreed response window": dcfg.get("recipients", {}).get("response_window")
        not in (None, "UNKNOWN"),
    }
    for k, ok in needed.items():
        print(f"         {'HAVE ' if ok else 'MISSING'}  {k}")

    gate_failed = stopped and not ready
    print("\n=== verdict ===")
    print(f"  Phase 10 verdict gate: {'FAILED' if gate_failed else 'passed'}")
    print(f"  frozen manifest: {'passed' if v['ok'] else 'FAILED'}")
    print(f"  PROCEED TO PHASE 11 TASKS: {not gate_failed and v['ok']}")
    if gate_failed:
        print("\n  STOPPED per the brief's first precondition. Tasks 1-3 and 6-8")
        print("  are not started: the recipient gate scopes Tasks 4-5, but the")
        print("  verdict gate is upstream of every task.")

    (ROOT / "phase11" / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "phase11" / "data" / "preconditions.json").write_text(json.dumps({
        "phase10_verdict": verdict,
        "verdict_gate_passed": ready and not stopped,
        "frozen_manifest_ok": v["ok"],
        "proceed": (not gate_failed) and v["ok"],
        "blocked_decisions": [k for k, ok in needed.items() if not ok],
        "checks": RESULTS,
    }, indent=1, default=str))
    print("saved -> phase11/data/preconditions.json")
    return 0 if (not gate_failed and v["ok"]) else 3


if __name__ == "__main__":
    sys.exit(main())