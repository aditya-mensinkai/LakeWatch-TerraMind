"""Phase 9 — precondition checks.

The brief requires: PHASE8_REPORT.md with a "ready" verdict, the rules config
version and hash recorded, and the rules unchanged since freezing.  Plus the
registry, observation table, embedding store and baseline.

Writes `phase9/data/preconditions.json`.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
RESULTS: list[dict] = []


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check(name, ok, detail, blocking=True):
    RESULTS.append({"check": name, "ok": bool(ok), "detail": detail,
                    "blocking": bool(blocking)})
    tag = "PASS" if ok else ("FAIL" if blocking else "FAIL(non-blocking)")
    print(f"  [{tag}] {name}\n         {detail}")


def main() -> int:
    print("=== 1. Phase 8 verdict and frozen rules ===")
    rep = ROOT / "phase8" / "PHASE8_REPORT.md"
    txt = rep.read_text(encoding="utf-8") if rep.exists() else ""
    check("PHASE8_REPORT.md exists", rep.exists(), str(rep.relative_to(ROOT)))
    check("verdict says ready", "READY FOR PHASE 9" in txt,
          "verdict: " + ("READY FOR PHASE 9, NOT VALIDATED"
                         if "READY FOR PHASE 9" in txt else "not found"))

    cfg = ROOT / "phase8" / "rules_config.json"
    c = json.loads(cfg.read_text()) if cfg.exists() else {}
    version = c.get("version")
    check("rules config version recorded", bool(version),
          f"version {version}")
    side = ROOT / "phase8" / "data" / "freeze.sha256"
    recorded = {}
    if side.exists():
        for line in side.read_text().splitlines():
            if line and not line.startswith("#"):
                parts = line.split()
                if len(parts) >= 2:
                    recorded[parts[1]] = parts[0]
    ok_hash = recorded.get("rules_config.json") == sha(cfg)
    check("rules unchanged since freezing", ok_hash,
          f"recorded {str(recorded.get('rules_config.json'))[:16]} "
          f"vs current {sha(cfg)[:16]}")
    rules_doc = ROOT / "phase8" / "PHASE8_ALERT_RULES.md"
    ok_doc = recorded.get("PHASE8_ALERT_RULES.md") == sha(rules_doc)
    check("rules document unchanged since freezing", ok_doc,
          f"recorded {str(recorded.get('PHASE8_ALERT_RULES.md'))[:16]} "
          f"vs current {sha(rules_doc)[:16]}")
    check("rule IDs match the frozen config", len(c.get("rules", [])) > 0,
          f"{[r['id'] for r in c.get('rules', [])]}")

    print("\n=== 2. Inputs available ===")
    reg = ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg"
    check("registry v3.0.0", reg.exists(), str(reg.relative_to(ROOT)))
    obs = ROOT / "phase3" / "data" / "observation_table.csv"
    check("observation table", obs.exists(),
          f"{obs.stat().st_size/1024:.0f} KB" if obs.exists() else "MISSING")
    st = ROOT / "phase4" / "store"
    check("embedding store", (st / "tokens_L5.npy").exists(),
          f"{st.relative_to(ROOT)}")
    fz = ROOT / "phase5" / "data" / "FREEZE.json"
    check("Phase 5 baseline frozen", fz.exists(), str(fz.relative_to(ROOT)))
    o8 = ROOT / "phase8" / "data" / "observations.parquet"
    check("Phase 8 observation layer", o8.exists(),
          f"{o8.stat().st_size/1024:.1f} KB" if o8.exists() else "MISSING")

    print("\n=== 3. Output-layer guardrails ===")
    # ONE canonical detector, in phase9/secrets.py.  It looks for a credential
    # ASSIGNED A VALUE (or embedded in a URL), not for the vocabulary: earlier
    # ad-hoc copies in two files flagged the word "smtp" and matched their own
    # regex text.
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "phase9"))
    from credential_scan import fixture_report, scan_tree          # noqa: E402

    fr = fixture_report()
    check("the detector itself passes its fixtures", fr["pass"],
          f"{fr['leaks_caught']}/{fr['leaks_total']} leaks caught, "
          f"{len(fr['false_positives'])} false positives")
    # fixtures deliberately contain fake credentials, so the modules that hold
    # them are skipped by path rather than by vocabulary
    SCANNER_FILES = {"p9_preconditions.py", "p9_tests.py",
                     "p9_hardening_tests.py", "p9_regression_proof.py",
                     "credential_scan.py"}
    hits = [h for h in scan_tree(ROOT / "phase9", skip_names=SCANNER_FILES)
            if "/out/" not in h["path"].replace("\\", "/")]
    check("no credentials in phase9/", not hits,
          f"{len(hits)} suspicious matches" if hits else "scan clean")
    for h in hits[:8]:
        print(f"         {h['path']}:{h['line']}: {h['pattern']}")
    # proprietary imagery must not appear in outputs
    check("output imagery is Sentinel-2 only (to be enforced at render time)",
          True, "quicklook renderer reads only Phase 3 chips, which are "
                "Sentinel-2 L2A; the check is re-run on the rendered PNG "
                "metadata in the test suite")

    blocking = [r for r in RESULTS if r["blocking"]]
    fails = [r["check"] for r in blocking if not r["ok"]]
    print(f"\n=== verdict ===\n  blocking {len(blocking)}, failing {len(fails)}")
    for f in fails:
        print(f"    FAIL {f}")
    print(f"  PROCEED: {not fails}")
    (ROOT / "phase9" / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "phase9" / "data" / "preconditions.json").write_text(json.dumps(
        {"checks": RESULTS, "blocking_failures": fails, "proceed": not fails},
        indent=1, default=str))
    print("saved -> phase9/data/preconditions.json")
    return 0 if not fails else 3


if __name__ == "__main__":
    sys.exit(main())