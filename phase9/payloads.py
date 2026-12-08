"""Phase 9 Task 1 — alert payloads: build, validate, write.

Rules this module encodes:

* **A payload is emitted for EVERY run**, including NO_ALERT and NO_DATA, so that
  silence can be distinguished from failure.
* **No causes.**  Sewage, hyacinth, encroachment etc. are never asserted.  The
  payload says what was observed and suggests what to inspect.
* **Limitations travel with the payload**, not in a separate document somebody
  may not read.
* **SYSTEM_HEALTH and LAKE never mix** — different `kind`, different files,
  different channels.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "phase9" / "payload_schema.json"

LAKE_PREFIX = {"bellandur": "BEL"}
IST = timezone(timedelta(hours=5, minutes=30), "IST")   # fixed offset fallback

LIMITATIONS = [
    "Open-water and vegetation-like fractions are derived from spectral indices "
    "and are UNCALIBRATED: they have not been checked against a ground-truth water mask.",
    "Vegetation-like cover means 'looks like vegetation from space'. The system "
    "does not distinguish floating vegetation from dry bed, emergent vegetation or "
    "an algal scum, and must not be read as identifying a particular plant.",
    "The lake-level number is measured on a 0.78 km2 water core at 160 m token "
    "resolution (about 30 independent blocks). Small features below that are invisible.",
    "Cause is not observed. Nothing in this payload identifies why a change happened.",
    "Probe status: unavailable. All figures come from the spectral index layer alone.",
]

DEFAULT_ACTIONS = {
    "CRITICAL": [
        # never name a LOCATION the payload does not measure: the first version
        # said "lake margin", which nothing here observes
        "Inspect the lake where the open-water area shrank, if safe access exists.",
        "Compare with the previous clear image to confirm the change is sustained.",
    ],
    "WARNING": [
        "Note the change and compare with the next clear image.",
    ],
    "WATCH": [
        "No action required. Recorded for trend.",
    ],
    "NO_ALERT": [],
    "NO_DATA": [
        "No usable observation. Do not assume the lake is unchanged.",
    ],
}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def versions() -> dict:
    rules = ROOT / "phase8" / "rules_config.json"
    return {
        "rules": json.loads(rules.read_text())["version"],
        "rules_sha256": _sha(rules),
        "baseline": "phase5 FREEZE 2026-12-07 (baseline 2017-10-01..2024-02-29)",
        "recipe": "v2.2.0",
        "model": "terramind_v1_base (layer 5)",
        "registry": "3.0.0",
        "schema": "1.0.0",
    }


def alert_id_for(lake_id: str, acquisition_utc: str) -> str:
    """Stable per (lake, acquisition DATE) so re-running a day never duplicates.

    Deliberately keyed on the date and NOT the scene id: a scene reprocessed
    under a newer processing baseline is the SAME alert, updated, not a new one.
    """
    d = datetime.fromisoformat(acquisition_utc.replace("Z", "+00:00"))
    return f"{LAKE_PREFIX.get(lake_id, lake_id[:3].upper())}-{d:%Y%m%d}"


def to_local(utc_iso: str) -> str:
    d = datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
    return d.astimezone(IST).isoformat()


def build_payload(*, lake_id: str, acquisition_utc: str, season: str,
                  status: str, severity: str, scene: dict, rules_fired: list,
                  metrics: dict, data_age_days: float, confidence: str,
                  affected_areas: list, links: dict, summary: str,
                  run_id: str, actions: list | None = None,
                  illustrative: bool = False) -> dict:
    p = {
        "schema_version": "1.0.0",
        "alert_id": alert_id_for(lake_id, acquisition_utc),
        "run_id": run_id,
        "kind": "LAKE",
        "lake_id": lake_id,
        "status": status,
        "severity": severity,
        "acquisition": {"utc": acquisition_utc, "local": to_local(acquisition_utc),
                        "timezone": "Asia/Kolkata", "season": season},
        "scene": scene,
        "rules_fired": rules_fired,
        "metrics": metrics,
        "data_age_days": float(data_age_days),
        "confidence": confidence,
        "affected_areas": affected_areas,
        "links": links,
        "limitations": LIMITATIONS,
        "recommended_actions": actions if actions is not None
        else DEFAULT_ACTIONS.get(severity, []),
        "versions": versions(),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
    }
    if illustrative:
        p["illustrative"] = True
    return p


def system_health_payload(*, run_id: str, problem: str, detail: str,
                          severity: str = "WARNING") -> dict:
    """Pipeline failure, catalog unreachable, stale data, hash mismatch.

    Kept structurally separate from a LAKE alert: different `kind`, its own
    directory, its own channel.  A health problem must never be read as a lake
    finding, and a lake finding must never be buried inside an error message.
    """
    now = datetime.now(timezone.utc).isoformat()
    return {
        "schema_version": "1.0.0", "alert_id": f"SYS-{run_id[:8].upper()}",
        "run_id": run_id, "kind": "SYSTEM_HEALTH", "lake_id": "bellandur",
        "status": "NEW", "severity": severity,
        "acquisition": {"utc": now, "local": to_local(now),
                        "timezone": "Asia/Kolkata", "season": "baseline"},
        "scene": {"scene_id": "", "satellite": "", "processing_baseline": None,
                  "scl_obscured": None,
                  "artifacts": {"glint_risk": False, "bright_cirrus_risk": False,
                                "turbidity_risk": False}},
        "rules_fired": [{"id": "R-30", "name": "SYSTEM_HEALTH", "severity": severity,
                         "evidence": {"problem": problem, "detail": detail}}],
        "metrics": {"open_water_fraction": {"value": None, "uncertainty": None,
                                            "unit": "fraction"},
                    "vegetation_like_fraction": {"value": None, "uncertainty": None,
                                                 "unit": "fraction"},
                    "baseline_comparison": {"state": "UNKNOWN",
                                            "reference": "n/a", "delta": None}},
        "data_age_days": 0.0, "confidence": "low",
        "affected_areas": [{"area": "lake", "status": "NO_DATA",
                            "note": "no lake observation for this run"}],
        "links": {"geometry_geojson": "", "geometry_utm": "",
                  "quicklook_true_colour": "", "quicklook_false_colour": ""},
        "limitations": LIMITATIONS, "recommended_actions":
            ["Check the pipeline log before reading any lake status."],
        "versions": versions(), "generated_utc": now,
        "summary": f"System health alert: {problem}. {detail}",
    }


def validate(payload: dict) -> None:
    """Raise on schema violation.  Fails loudly, never silently."""
    import jsonschema
    schema = json.loads(SCHEMA_PATH.read_text())
    jsonschema.validate(instance=payload, schema=schema)


def write(payload: dict, out_dir: Path) -> Path:
    validate(payload)
    kind = "health" if payload["kind"] == "SYSTEM_HEALTH" else "lake"
    d = out_dir / kind / payload["alert_id"]
    d.mkdir(parents=True, exist_ok=True)
    fp = d / "payload.json"
    fp.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    return fp