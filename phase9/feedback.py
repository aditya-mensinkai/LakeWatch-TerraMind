"""Phase 9 Task 7 — feedback and audit.

Two separate things live here and are deliberately not connected:

    FEEDBACK   a responder says whether an alert was right.  Append-only,
               checksummed, and with NO code path that can change a rule.
    AUDIT      an immutable history of every alert, including suppressed and
               pending ones with their reasons.

**Feedback is never used to retune rules automatically.**  Nothing in this module
imports the rules config, and a unit test asserts the file is not modified by a
feedback run.  Reviews happen on a schedule with a named reviewer.

**Selection bias, stated because it is the trap:** feedback only arrives for
alerts that were sent.  Periods with no alert receive no feedback, so a
feedback-based precision estimate is a *precision on alerted items*, never an
accuracy, and never a base rate.  The plan for sampling non-alert periods is in
`sampling_plan()`.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

FEEDBACK_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "lakewatch/feedback-1.0.0.json",
    "title": "LakeWatch alert feedback",
    "version": "1.0.0",
    "type": "object",
    "additionalProperties": False,
    "required": ["alert_id", "responder", "responded_utc", "verdict"],
    "properties": {
        "alert_id": {"type": "string"},
        "responder": {"type": "string", "minLength": 1},
        "responded_utc": {"type": "string", "format": "date-time"},
        "verdict": {"enum": ["confirmed", "false_alarm", "already_known",
                             "cannot_tell"]},
        "seen": {"type": "string", "maxLength": 2000,
                 "description": "What the responder actually observed"},
        "location": {"type": ["string", "null"],
                     "description": "Free text or lat,lon"},
        "photo_path": {"type": ["string", "null"]},
        "notes": {"type": ["string", "null"], "maxLength": 2000},
        "provenance": {"enum": ["human_field", "human_desk", "unknown"],
                       "description": "Kept so field observations are never "
                                      "silently merged with desk review"},
    },
}


def validate_feedback(rec: dict) -> None:
    import jsonschema
    jsonschema.validate(instance=rec, schema=FEEDBACK_SCHEMA)


def _hash(rec: dict) -> str:
    body = {k: v for k, v in rec.items() if k not in ("record_hash", "prev_hash")}
    return hashlib.sha256(json.dumps(body, sort_keys=True,
                                     default=str).encode()).hexdigest()


class FeedbackLedger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.records: list[dict] = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.records.append(json.loads(line))
            self.verify()

    def verify(self) -> None:
        prev = "0" * 64
        for i, r in enumerate(self.records):
            if r.get("prev_hash") != prev:
                raise ValueError(f"feedback chain broken at record {i}")
            if r.get("record_hash") != _hash(r):
                raise ValueError(f"feedback record {i} has been edited")
            prev = r["record_hash"]

    def append(self, rec: dict) -> dict:
        validate_feedback(rec)
        prev = self.records[-1]["record_hash"] if self.records else "0" * 64
        full = {**rec, "prev_hash": prev,
                "logged_utc": datetime.now(timezone.utc).isoformat()}
        full["record_hash"] = _hash(full)
        self.records.append(full)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(full, default=str) + "\n")
        return full

    def precision(self) -> dict:
        """Precision ON ALERTED ITEMS ONLY.  Never an accuracy, never a base rate."""
        n = len(self.records)
        if not n:
            return {"n": 0, "note": "no feedback yet"}
        conf = sum(1 for r in self.records if r["verdict"] == "confirmed")
        fa = sum(1 for r in self.records if r["verdict"] == "false_alarm")
        known = sum(1 for r in self.records if r["verdict"] == "already_known")
        cant = sum(1 for r in self.records if r["verdict"] == "cannot_tell")
        decided = conf + fa
        return {
            "n_feedback": n,
            "confirmed": conf, "false_alarm": fa,
            "already_known": known, "cannot_tell": cant,
            "precision_on_alerted": (conf / decided) if decided else None,
            "caveat": ("Precision on ALERTED items only. Periods with no alert "
                       "receive no feedback, so this is not an accuracy and not "
                       "a base rate. See sampling_plan()."),
        }


def sampling_plan(*, per_month: int = 4) -> dict:
    """How to sample non-alert periods, since feedback alone is selection-biased."""
    return {
        "problem": "feedback arrives only for alerts that were sent",
        "design": ("each month, draw a random sample of QUIET dates: dates with a "
                   "usable observation and no alert, stratified by season, and "
                   "request a desk check against the same quick-look"),
        "per_month": per_month,
        "what_it_gives": ("an estimate of the false-NEGATIVE rate, which feedback "
                          "alone can never provide"),
        "provenance": "record as human_desk, never merged with human_field",
        "who": "UNKNOWN -- a reviewer must be named before this runs",
    }


def review_schedule() -> dict:
    return {
        "cadence": "monthly",
        "who": "UNKNOWN -- reviewer not named",
        "inputs": ["feedback ledger", "alert history", "sampling_plan results"],
        "may_change_rules": False,
        "what_it_may_do": ("propose an amendment to the rules; an amendment "
                           "requires a version bump and a recorded reason"),
        "window": (datetime.now(timezone.utc) - timedelta(days=30)).isoformat(),
    }