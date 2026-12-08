"""Phase 9 Task 4 — alert lifecycle: state machine, dedup, rate limits, ledger.

The lifecycle is per EVENT, not per date.  An alert that starts on a date stays
open across subsequent dates while the condition persists, and closes only when
the condition has genuinely gone away — with hysteresis, because a single quiet
observation is not a resolution.

THREE identities, and conflating any two of them was a bug:

    rule_key    lake:rule            the rule, forever
    episode     an integer          one CONTINUOUS firing of that rule
    event_key   lake:rule:E<n>      one episode — the unit a recipient tracks
    dedup_key   lake:UTCdate:rule   one run — re-running a day must not duplicate

The first version folded the acquisition date into the *lifecycle* key, which
made every day a new event and made ONGOING and UPDATED unreachable (B1).  The
second kept only lake:rule, so a rule that fired, resolved and fired again months
later was recorded as ONE continuous event — two episodes merged into one
identity.  The episode counter fixes that.

All dates in keys are the UTC acquisition date, declared once in `utc_date`, so a
run performed after local midnight cannot re-key a scene.

Ledger: append-only JSONL, each record carrying the hash of the previous record.
Appends take an exclusive lock and re-read the tail under it, so two processes
cannot fork the chain; if the lock cannot be taken the append REFUSES rather than
risk corruption.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path

OPEN = {"NEW", "UPDATED", "ONGOING"}
CLOSED = {"RESOLVED", "SUPERSEDED"}


# ---------------------------------------------------------------- identity
def utc_date(acquisition_utc: str) -> str:
    """The UTC calendar date of an acquisition.  Declared once, used by every key.

    A scene acquired at 19:00 UTC is 00:30 IST the NEXT day.  Keying on local
    time would make the same scene change identity depending on when it was
    processed, so every key uses UTC and only the payload's human-facing
    `acquisition.local` is local.
    """
    d = datetime.fromisoformat(acquisition_utc.replace("Z", "+00:00"))
    return d.astimezone(timezone.utc).date().isoformat()


def rule_key(lake_id: str, rule_id: str) -> str:
    return f"{lake_id}:{rule_id}"


def event_key(lake_id: str, rule_id: str, episode: int = 1) -> str:
    """One CONTINUOUS firing of a rule.  A recurrence months later is a new one."""
    return f"{lake_id}:{rule_id}:E{int(episode)}"


def dedup_key(lake_id: str, acquisition_utc: str, rule_id: str) -> str:
    """PER-RUN identity: re-running a day must not create a second record."""
    return f"{lake_id}:{utc_date(acquisition_utc)}:{rule_id}"


def _hash(rec: dict) -> str:
    body = {k: v for k, v in rec.items() if k not in ("record_hash", "prev_hash")}
    return hashlib.sha256(json.dumps(body, sort_keys=True,
                                     default=str).encode()).hexdigest()


@contextmanager
def _exclusive(path: Path, timeout: float = 10.0):
    """Cross-process mutex via atomic lock-file creation.

    Two runs at once must not interleave appends into a hash chain: each would
    read the same tail and both would write a record claiming the same
    prev_hash, which forks the chain and breaks verification forever.
    """
    lock = path.with_suffix(path.suffix + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    fd = None
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            if time.monotonic() > deadline:
                raise TimeoutError(
                    f"could not acquire {lock} within {timeout}s; refusing to "
                    f"append rather than risk forking the ledger chain")
            time.sleep(0.02)
    try:
        yield
    finally:
        os.close(fd)
        try:
            lock.unlink()
        except FileNotFoundError:
            pass


class Ledger:
    """Append-only, hash-chained alert history."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.records: list[dict] = []
        if self.path.exists():
            self._load()
            self.verify_chain()

    def _load(self) -> None:
        self.records = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                self.records.append(json.loads(line))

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
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _exclusive(self.path):
            # re-read under the lock: another process may have appended since
            # we loaded, and prev_hash must reflect the real tail
            tail_hash = "0" * 64
            if self.path.exists():
                lines = [l for l in self.path.read_text(encoding="utf-8")
                         .splitlines() if l.strip()]
                if lines:
                    tail = json.loads(lines[-1])
                    tail_hash = tail["record_hash"]
            full = {**rec, "prev_hash": tail_hash,
                    "recorded_utc": datetime.now(timezone.utc).isoformat()}
            full["record_hash"] = _hash(full)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(full, default=str) + "\n")
            self.records.append(full)
            return full

    # -- queries --------------------------------------------------------
    def open_events(self) -> dict[str, dict]:
        last: dict[str, dict] = {}
        for r in self.records:
            last[r["event_key"]] = r
        return {k: v for k, v in last.items() if v["status"] in OPEN}

    def last_for_rule(self, rk: str) -> dict | None:
        for r in reversed(self.records):
            if r.get("rule_key", r["event_key"].rsplit(":", 1)[0]) == rk:
                return r
        return None

    def seen_dedup(self, key: str) -> dict | None:
        for r in reversed(self.records):
            if r.get("dedup_key") == key:
                return r
        return None


def decide(lake_state: dict, lake_id: str, acquisition_utc: str,
           ledger: Ledger, *, resolved_after: int = 2) -> dict:
    """Apply the state machine.

    lake_state = {"rules": [{"id": ..., "severity": ...}], "severity": ...,
                  "no_data": bool}
    """
    decisions = []
    fired: dict[str, tuple[str, str]] = {}
    for r in lake_state.get("rules", []):
        fired[rule_key(lake_id, r["id"])] = (r["severity"],
                                             dedup_key(lake_id, acquisition_utc,
                                                       r["id"]))

    if lake_state.get("no_data"):
        # NO_DATA never resolves an open event: not seeing the lake is not
        # evidence that the condition ended.
        for k, ev in ledger.open_events().items():
            decisions.append({"event_key": k, "rule_key": k.rsplit(":", 1)[0],
                              "rule_id": k.rsplit(":", 2)[-2],
                              "episode": ev.get("episode", 1),
                              "dedup_key": "", "status": "ONGOING",
                              "severity": ev["severity"],
                              "note": "no usable observation; open event held open",
                              "notify": False})
        decisions.append({"event_key": f"{lake_id}:NO_DATA:E1",
                          "rule_key": f"{lake_id}:NO_DATA", "rule_id": "R-30",
                          "episode": 1,
                          "dedup_key": f"{lake_id}:{utc_date(acquisition_utc)}:NO_DATA",
                          "status": "NO_DATA", "severity": "NO_DATA",
                          "note": "no usable observation", "notify": True})
        return {"decisions": decisions}

    for rk, (sev, dk) in fired.items():
        prev = ledger.last_for_rule(rk)
        seen = ledger.seen_dedup(dk)
        if seen is not None:
            # this exact day already recorded: a re-run, not news
            decisions.append({"event_key": seen["event_key"], "rule_key": rk,
                              "rule_id": rk.split(":", 1)[1],
                              "episode": seen.get("episode", 1), "dedup_key": dk,
                              "status": "ONGOING", "severity": sev,
                              "note": "re-run of an already-recorded day",
                              "notify": False})
            continue
        if prev is None:
            ep, status, notify, note = 1, "NEW", True, ""
        elif prev["status"] in CLOSED:
            # A RECURRENCE IS A NEW EPISODE with its own identity.  Merging it
            # into the closed one would make a resolved alert un-resolve itself
            # and lose the boundary between two distinct events.
            ep = int(prev.get("episode", 1)) + 1
            status, notify, note = "NEW", True, "recurrence: new episode"
        else:
            ep = int(prev.get("episode", 1))
            if prev["severity"] == sev:
                status, notify, note = "ONGOING", False, ""
            else:
                status, notify, note = "UPDATED", True, ""
        decisions.append({"event_key": event_key(lake_id, rk.split(":", 1)[1], ep),
                          "rule_key": rk, "rule_id": rk.split(":", 1)[1],
                          "episode": ep, "dedup_key": dk, "status": status,
                          "severity": sev, "note": note, "notify": notify})

    # open events that did not fire this run -> RESOLVED after hysteresis
    for k, ev in ledger.open_events().items():
        rk = ev.get("rule_key", k.rsplit(":", 1)[0])
        if rk in fired:
            continue
        quiet = ev.get("quiet_runs", 0) + 1
        base = {"event_key": k, "rule_key": rk,
                "rule_id": rk.split(":", 1)[1] if ":" in rk else "",
                "episode": ev.get("episode", 1), "dedup_key": "",
                "severity": ev["severity"]}
        if quiet >= resolved_after:
            decisions.append({**base, "status": "RESOLVED",
                              "note": f"condition absent for {quiet} runs",
                              "notify": True, "quiet_runs": quiet})
        else:
            decisions.append({**base, "status": "ONGOING",
                              "note": f"held open; {quiet}/{resolved_after} quiet runs",
                              "notify": False, "quiet_runs": quiet})
    return {"decisions": decisions}


def apply_rate_limit(decisions: list[dict], ledger: Ledger, *,
                     max_per_day: int = 3, max_per_week: int = 10) -> dict:
    """Count only notifications, never ONGOING ones."""
    week = [r for r in ledger.records
            if r.get("status") in {"NEW", "UPDATED", "RESOLVED"}
            and _within_days(r, 7)]
    n_day = sum(1 for r in week if _within_days(r, 1))
    out, n_week = [], len(week)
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
    recs = ledger.recent if hasattr(ledger, "recent") else []
    if not recs:
        return "LakeWatch weekly digest: no alerts this week."
    lines = ["LakeWatch weekly digest"]
    for r in recs[-20:]:
        lines.append(f"  {r['acquisition_utc'][:10]}  {r['status']:<9} "
                     f"{r['severity']:<10} {r.get('rule_id','')}")
    return "\n".join(lines)