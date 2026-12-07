"""Phase 7 — precondition checks.  Run before anything else.

The Phase 7 brief lists three preconditions and says "check first; stop and
report if any fails", and separately: "If there are no human labels, stop and
say so."

This script checks all three, prints the evidence for each, counts any human
labels that exist anywhere in the repository, and writes
`phase7/data/preconditions.json`.  It trains nothing.

  1. PHASE6_REPORT.md verdict allows proceeding, and the frozen split manifest
     exists (hand-labelled VALIDATION and TEST, date/zone blocked).
  2. Human labels exist, with documented annotator agreement.
  3. Embedding store has no stale embeddings; Phase 4 context-dependence and
     batch-effect findings are available.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "phase6" / "scripts"))

FRACTIONS = ["open_water", "floating_mat", "algal_bloom",
             "emergent_shore_veg", "bare_built_other"]
RESULTS: list[dict] = []


def check(name: str, ok: bool, detail: str, blocking: bool = True) -> None:
    RESULTS.append({"check": name, "ok": bool(ok), "detail": detail,
                    "blocking": bool(blocking)})
    tag = "PASS" if ok else ("FAIL" if blocking else "FAIL(non-blocking)")
    print(f"  [{tag}] {name}\n         {detail}")


def find_human_labels() -> list[dict]:
    """Every CSV in the repo that looks like a returned labelling sheet."""
    skip = {".git", ".venv", "venv", "__pycache__", "node_modules"}
    found = []
    for p in ROOT.rglob("*.csv"):
        if any(part in skip for part in p.parts):
            continue
        try:
            head = pd.read_csv(p, nrows=5)
        except Exception:
            continue
        if "kit_id" not in head.columns:
            continue
        try:
            df = pd.read_csv(p)
        except Exception as e:                                    # noqa: BLE001
            found.append({"path": str(p.relative_to(ROOT)), "error": str(e)})
            continue
        have = [c for c in FRACTIONS if c in df.columns]
        if len(have) < len(FRACTIONS):
            found.append({"path": str(p.relative_to(ROOT)), "rows": int(len(df)),
                          "usable_rows": 0,
                          "why": "does not carry all five fraction columns"})
            continue
        num = df[have].apply(pd.to_numeric, errors="coerce")
        cd = df.get("cannot_determine", pd.Series([""] * len(df))) \
            .astype(str).str.strip().str.lower().isin(["true", "1", "yes"])
        ann = df.get("annotator", pd.Series([""] * len(df))) \
            .astype(str).str.strip()
        usable = num.notna().all(axis=1) & (~cd) & (ann != "")
        found.append({"path": str(p.relative_to(ROOT)), "rows": int(len(df)),
                      "usable_rows": int(usable.sum()),
                      "annotators": sorted(set(ann[ann != ""])),
                      "why": ("template or manifest only"
                              if int(usable.sum()) == 0 else "usable labels")})
    return found


def main() -> int:
    print("=== 1. Phase 6 verdict and the frozen split ===")
    p6 = ROOT / "phase6" / "PHASE6_REPORT.md"
    check("PHASE6_REPORT.md exists", p6.exists(), str(p6.relative_to(ROOT)))
    txt = p6.read_text(encoding="utf-8") if p6.exists() else ""
    blocked = "NOT ENOUGH LABELS TO PROCEED TO PHASE 7" in txt
    check("PHASE6_REPORT.md verdict allows proceeding", not blocked,
          "verdict reads: 'NOT ENOUGH LABELS TO PROCEED TO PHASE 7' -- it does "
          "NOT allow proceeding" if blocked
          else "verdict allows proceeding")

    man_p = ROOT / "phase6" / "data" / "split_manifest.json"
    check("frozen split manifest exists", man_p.exists(),
          str(man_p.relative_to(ROOT)))
    man = json.loads(man_p.read_text()) if man_p.exists() else {}
    sa = ROOT / "phase6" / "data" / "split_assignment.csv"
    if sa.exists() and man.get("sha256", {}).get("split_assignment.csv"):
        got = hashlib.sha256(sa.read_bytes()).hexdigest()
        want = man["sha256"]["split_assignment.csv"]
        check("split_assignment.csv matches the manifest hash", got == want,
              f"{got[:16]} vs {want[:16]}")
    else:
        check("split_assignment.csv present", sa.exists(), str(sa))
    print(f"         rule: {man.get('rule', {}).get('primary_block', '?')}; "
          f"forced TEST blocks {len(man.get('blocks_forced_to_test', []))}")
    print(f"         frozen {man.get('frozen_utc', '?')} "
          f"status: {man.get('status', '?')}")

    print("\n=== 2. Human labels ===")
    found = find_human_labels()
    total_usable = 0
    print("  candidate files carrying a `kit_id` column:")
    for f in found:
        if "error" in f:
            print(f"    {f['path']}: unreadable ({f['error']})")
            continue
        total_usable += f["usable_rows"]
        print(f"    {f['path']:52s} rows {f['rows']:4d}  "
              f"usable {f['usable_rows']:4d}  {f['why']}")
    print(f"  TOTAL usable human-labelled rows in the repository: {total_usable}")
    check("human labels exist", total_usable > 0,
          f"{total_usable} usable rows found; the kit template and manifest are "
          f"empty of labels")
    agr = ROOT / "phase6" / "data" / "label_qc.json"
    check("documented annotator agreement exists", agr.exists(),
          str(agr.relative_to(ROOT)) if agr.exists()
          else "no label_qc.json -- agreement cannot be computed without labels")

    print("\n=== 3. Embeddings and Phase 4 findings ===")
    from store import EmbeddingStore
    st = EmbeddingStore.open(str(ROOT / "phase4" / "store"))
    sc = st.stale_check()
    bad = sc[sc["stale"].astype(bool)]
    check("no stale embeddings", len(bad) == 0,
          f"{len(sc)} stored chips checked, {len(bad)} stale")
    cd = ROOT / "phase4" / "data" / "context_dependence.csv"
    check("Phase 4 context-dependence available", cd.exists(),
          f"{cd.relative_to(ROOT)} ({cd.stat().st_size/1024:.1f} KB)"
          if cd.exists() else "missing")
    p4 = ROOT / "phase4" / "PHASE4_REPORT.md"
    has_be = p4.exists() and "5.4 Batch-effect audit" in p4.read_text(encoding="utf-8")
    check("Phase 4 batch-effect findings available", has_be,
          "PHASE4_REPORT.md section 5.4 present" if has_be else "missing")

    blocking = [r for r in RESULTS if r["blocking"]]
    fails = [r["check"] for r in blocking if not r["ok"]]
    print("\n=== verdict ===")
    print(f"  blocking checks: {len(blocking)}   failing: {len(fails)}")
    for f in fails:
        print(f"    FAIL {f}")
    print(f"  PROCEED: {not fails}")

    (ROOT / "phase7" / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "phase7" / "data" / "preconditions.json").write_text(json.dumps({
        "checks": RESULTS, "blocking_failures": fails,
        "proceed": not fails,
        "human_labelled_rows": total_usable,
        "candidate_files": found,
    }, indent=1, default=str))
    print(f"\nsaved -> phase7/data/preconditions.json")
    return 0 if not fails else 3


if __name__ == "__main__":
    sys.exit(main())
