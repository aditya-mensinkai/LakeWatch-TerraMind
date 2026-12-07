"""Phase 9 Task 4 — alert lifecycle: state machine, dedup, rate limits, ledger.

The lifecycle is per EVENT, not per date.  An alert that starts on a date stays
open across subsequent dates while the condition persists, and closes only when
the condition has genuinely gone away — with hysteresis, because a single quiet
observation is not a resolution.

Dedup: the stable key combines the lake, the acquisition DATE and the rule that
fired.  Re-running a day therefore updates the same record instead of creating a
second one, and a scene reprocessed under a newer processing baseline is the SAME
event, updated.

Notification policy: NEW, a severity change, and RESOLVED.  ONGOING never
re-notifies.  Plus a periodic digest.  Nothing is sent anywhere by this module —
it decides what *would* be sent and records the decision.

Ledger: append-only JSONL where each record carries the hash of the previous
record, so a silent edit breaks the chain.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

OPEN = {"NEW", "UPDATED", "ONGOING"}
CLOSED = {"RESOLVED", "SUPERSEDED"}


def event_key(lake_id: str, rule_id: str) -> str:
    """LIFECYCLE identity: stable ACROSS dates, so an event that persists becomes
    ONGOING instead of being reborn every day.

    The first version folded the acquisition date into this key, which made
    every day a new event and made ONGOING and UPDATED unreachable.  Per-day
    dedup needs its own key -- see `dedup_key`.
    """
    return f"{lake_id}:{rule_id}"


def dedup_key(lake_id: str, acquisition_utc: str, rule_id: str) -> str:
    """PER-RUN identity: re-running a day must not create a second record."""
    return f"{lake_id}:{acquisition_utc[:10]}:{rule_id}"


def _hash(rec: dict) -> str:
    body = {k: v for k, v in rec.items() if k not in ("record_hash", "prev_hash")}
    return hashlib.sha256(json.dumps(body, sort_keys=True,
                                     default=str).encode()).hexdigest()


class Ledger:
    """Append-only, hash-chained alert history."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.records: list[dict] = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.records.append(json.loads(line))
            self.verify_chain()

    # -- integrity ------------------------------------------------------
    def verify_chain(self) -> None:
        prev = "0" * 64
        for i, r in enumerate(self.records):
            if r.get("prev_hash") != prev:
                raise ValueError(f"ledger chain broken at record {i}")
            if r.get("record_hash") != _hash(r):
                raise ValueError(f"ledger record {i} has been edited")
            prev = r["record_hash"]

    def append(self, rec: dict) -> dict:
        prev = self.records[-1]["record_hash"] if self.records else "0" * 64
        rec = {**rec, "prev_hash": prev, "recorded_utc":
               datetime.now(timezone.utc).isoformat()}
        rec["record_hash"] = _hash(rec)
        self.records.append(rec)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        return rec

    # -- queries --------------------------------------------------------
    def open_events(self) -> dict[str, dict]:
        last: dict[str, dict] = {}
        for r in self.records:
            last[r["event_key"]] = r
        return {k: v for k, v in last.items() if v["status"] in OPEN}

    def last_severity(self, key: str) -> str | None:
        for r in reversed(self.records):
            if r["event_key"] == key:
                return r["severity"]
        return None

    def seen_dedup(self, key: str) -> dict | None:
        for r in reversed(self.records):
            if r.get("dedup_key") == key:
                return r
        return None

    def recent(self, days: int = 7) -> list[dict]:
        cut = datetime.now(timezone.utc) - timedelta(days=days)
        out = []
        for r in self.records:
            try:
                t = datetime.fromisoformat(r["acquisition_utc"])
            except Exception:                                     # noqa: BLE001
                continue
            if t >= cut:
                out.append(r)
        return out


def decide(lake_state: dict, lake_id: str, acquisition_utc: str,
           ledger: Ledger, *, resolved_after: int = 2) -> dict:
    """Apply the state machine.

    lake_state = {"rules": [{"id": ..., "severity": ...}], "severity": ...,
                  "no_data": bool}
    Returns the lifecycle decisions for this run.
    """
    now_key_sev = {}
    now_dedup = {}
    for r in lake_state.get("rules", []):
        ek = event_key(lake_id, r["id"])
        now_key_sev[ek] = r["severity"]
        now_dedup[ek] = dedup_key(lake_id, acquisition_utc, r["id"])

    decisions = []
    open_ev = ledger.open_events()

    if lake_state.get("no_data"):
        # NO_DATA never resolves an open event: not seeing the lake is not
        # evidence that the condition ended.
        for k, ev in open_ev.items():
            decisions.append({"event_key": k, "status": "ONGOING",
                              "severity": ev["severity"],
                              "note": "no usable observation; open event held open",
                              "notify": False})
        decisions.append({"event_key": f"{lake_id}:{acquisition_utc[:10]}:NO_DATA",
                          "status": "NO_DATA", "severity": "NO_DATA",
                          "note": "no usable observation", "notify": True})
        return {"decisions": decisions}

    # rules that fired this run
    for k, sev in now_key_sev.items():
        prev = ledger.last_severity(k)
        prev_rec = next((r for r in reversed(ledger.records)
                         if r["event_key"] == k), None)
        if ledger.seen_dedup(now_dedup[k]) is not None:
            # this exact day has already been recorded: a re-run, not news
            status, notify, note = "ONGOING", False, "re-run of an already-recorded day"
        elif prev is None:
            status, notify, note = "NEW", True, ""
        elif prev_rec and prev_rec["status"] in CLOSED:
            status, notify, note = "NEW", True, "recurrence after resolution"
        elif prev == sev:
            status, notify, note = "ONGOING", False, ""
        else:
            status, notify, note = "UPDATED", True, ""
        decisions.append({"event_key": k, "dedup_key": now_dedup[k],
                          "status": status, "severity": sev,
                          "note": note, "notify": notify})

    # open events that did not fire this run -> RESOLVED after hysteresis
    for k, ev in open_ev.items():
        if k in now_key_sev:
            continue
        quiet = ev.get("quiet_runs", 0) + 1
        if quiet >= resolved_after:
            decisions.append({"event_key": k, "status": "RESOLVED",
                              "severity": ev["severity"],
                              "note": f"condition absent for {quiet} runs",
                              "notify": True, "quiet_runs": quiet})
        else:
            decisions.append({"event_key": k, "status": "ONGOING",
                              "severity": ev["severity"],
                              "note": f"held open; {quiet}/{resolved_after} quiet runs",
                              "notify": False, "quiet_runs": quiet})
    return {"decisions": decisions}


def apply_rate_limit(decisions: list[dict], ledger: Ledger, *,
                     max_per_day: int = 3, max_per_week: int = 10) -> dict:
    """Count only notifications, never ONGOING ones."""
    today = datetime.now(timezone.utc).date()
    week = [r for r in ledger.records
            if r.get("status") in {"NEW", "UPDATED", "RESOLVED"}
            and _within_days(r, 7)]
    day_n = sum(1 for r in week if _within_days(r, 1))
    out, n_day, n_week = [], day_n, len(week)
    for d in decisions:
        if d.get("notify"):
            if n_day >= max_per_day or n_week >= max_per_week:
                d = {**d, "notify": False, "rate_limited": True}
            else:
                n_day += 1
                n_week += 1
        out.append(d)
    return {"decisions": out, "rate_limited": n_day >= max_per_day,
            "counts": {"today": n_day, "week": n_week},
            "limits": {"max_per_day": max_per_day, "max_per_week": max_per_week}}


def _within_days(rec: dict, days: int) -> bool:
    try:
        t = datetime.fromisoformat(rec["acquisition_utc"])
    except Exception:                                             # noqa: BLE001
        return False
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - t) <= timedelta(days=days)


def digest(ledger: Ledger) -> str:
    """Weekly digest text: what would be sent on a schedule rather than immediately."""
    recs = ledger.recent(7)
    if not recs:
        return "LakeWatch weekly digest: no alerts this week."
    lines = ["LakeWatch weekly digest"]
    for r in recs[-20:]:
        lines.append(f"  {r['acquisition_utc'][:10]}  {r['status']:<9} "
                     f"{r['severity']:<10} {r.get('rule_id','')}")
    return "\n".join(lines)