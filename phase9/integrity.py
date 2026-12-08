"""Phase 9 Task 5 — frozen-file integrity and the P2 root cause.

P2 was not "an errata was forgotten".  A backgrounded Wayback sweep finished after
a document had already cited its output, and rewrote the cited file in place.  Two
process defects caused it:

    1. a long job wrote to the SAME path a document cites, so a later, larger run
       silently replaced the evidence under the citation;
    2. nothing recorded the hash of the cited content, so the document could not
       detect that the file had changed underneath it.

The fix has three parts, all here:

    * `FROZEN`       every frozen artifact, with SHA-256 and the commit that froze
                     it, checked by a test and by a pre-commit hook.
    * `atomic_output` a job writes to a RUN-ID path and never to a cited path.
    * `finished_marker` a job is only citable once its `.done` marker exists, so
                     nothing is ever cited from an incomplete run.

Documents cite outputs by hash (`cite()`), not by path alone.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "phase9" / "frozen_manifest.json"

# every artifact another phase relies on, and why it is frozen
FROZEN = [
    ("phase5/SCORING_CONTRACT.md", "Phase 5 scoring contract, confirmed by owner"),
    ("phase5/data/scoring_contract.json", "machine-readable contract, D1-D5"),
    ("phase5/data/FREEZE.json", "Phase 5 baseline freeze"),
    ("phase5/registry/lakewatch_v3.gpkg", "registry v3.0.0, defines water_class"),
    ("phase7/PHASE7_ANALYSIS_PLAN.md", "Phase 7 plan v1.0.0"),
    ("phase7/PHASE7_ANALYSIS_PLAN_AMENDMENT_1.md", "Amendment 1 incl. A10 errata"),
    ("phase7/data/amendment_1.sha256", "amendment hash sidecar"),
    ("phase8/rules_config.json", "frozen alert rules v1.0.0"),
    ("phase8/PHASE8_ALERT_RULES.md", "frozen alert rules document"),
    ("phase8/data/freeze.sha256", "Phase 8 freeze sidecar"),
    ("phase9/payload_schema.json", "Phase 9 payload schema v1.0.0"),
    ("phase9/delivery_config.json", "delivery channel defaults"),
]


def sha256(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception:                                            # noqa: BLE001
        return ""


def commit_for(rel: str) -> str:
    return _git("log", "-1", "--format=%H", "--", rel)


def build_manifest() -> dict:
    entries = []
    for rel, why in FROZEN:
        p = ROOT / rel
        if not p.exists():
            entries.append({"path": rel, "why": why, "sha256": None,
                            "commit": None, "missing": True})
            continue
        entries.append({"path": rel, "why": why, "sha256": sha256(p),
                        "commit": commit_for(rel), "missing": False})
    return {"version": "1.0.0",
            "written_utc": datetime.now(timezone.utc).isoformat(),
            "note": "Any change to a listed file must update this manifest AND "
                    "the documents that cite it. A pre-commit hook enforces it.",
            "entries": entries}


def write_manifest() -> dict:
    man = build_manifest()
    MANIFEST.write_text(json.dumps(man, indent=1), encoding="utf-8")
    return man


def verify_manifest() -> dict:
    if not MANIFEST.exists():
        return {"ok": False, "reason": "no manifest", "changed": [], "missing": []}
    man = json.loads(MANIFEST.read_text())
    changed, missing = [], []
    for e in man["entries"]:
        p = ROOT / e["path"]
        if not p.exists():
            missing.append(e["path"])
            continue
        if sha256(p) != e["sha256"]:
            changed.append({"path": e["path"], "recorded": e["sha256"][:16],
                            "current": sha256(p)[:16]})
    return {"ok": not changed and not missing, "changed": changed,
            "missing": missing, "n": len(man["entries"])}


# --------------------------------------------------------------- job outputs
def atomic_output(base: Path, run_id: str) -> Path:
    """A job's real output path: NEVER a path a document already cites.

    `<base>/<run_id>/<name>` — a new run cannot overwrite a cited result, because
    it writes somewhere new.
    """
    d = Path(base) / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_with_marker(path: Path, payload, run_id: str) -> dict:
    """Write a job output plus a `.done` marker, returning the citation handle.

    A document may cite an output ONLY after its marker exists, so a killed run
    can never be cited.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, (dict, list)):
        path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    else:
        path.write_text(str(payload), encoding="utf-8")
    h = sha256(path)
    marker = path.with_suffix(path.suffix + ".done")
    marker.write_text(json.dumps({"run_id": run_id, "sha256": h,
                                  "finished_utc":
                                  datetime.now(timezone.utc).isoformat()},
                                 indent=1), encoding="utf-8")
    return {"path": str(path), "sha256": h, "run_id": run_id,
            "marker": str(marker)}


def is_citable(path: Path) -> bool:
    """True only if the output has a `.done` marker matching its current hash."""
    p = Path(path)
    m = p.with_suffix(p.suffix + ".done")
    if not p.exists() or not m.exists():
        return False
    try:
        rec = json.loads(m.read_text())
    except Exception:                                            # noqa: BLE001
        return False
    return rec.get("sha256") == sha256(p)


def cite(path: Path) -> dict:
    """How a document should reference an output: by hash, with the marker check."""
    p = Path(path)
    return {"path": str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p),
            "sha256": sha256(p) if p.exists() else None,
            "citable": is_citable(p)}

# ------------------------------------------------- cited derived evidence
CITED = ROOT / "phase9" / "cited_outputs.json"


def verify_cited() -> dict:
    """Derived evidence files that a document cites.

    These are REGENERABLE, so a change is not an error -- but a rerun silently
    replacing cited content is exactly P2.  This makes the change visible instead
    of silent: the check reports what moved, and the document citing it must be
    updated (or the citation moved to a run-id path).
    """
    if not CITED.exists():
        return {"ok": False, "reason": "no cited-outputs manifest"}
    man = json.loads(CITED.read_text())
    moved = []
    for e in man["entries"]:
        p = ROOT / e["path"]
        if not p.exists():
            moved.append({"path": e["path"], "state": "missing"})
            continue
        cur = sha256(p)
        if cur != e["sha256"]:
            moved.append({"path": e["path"], "state": "changed",
                          "pinned": (e["sha256"] or "")[:16], "now": cur[:16]})
    return {"ok": not moved, "changed": moved, "n": len(man["entries"])}
