"""Phase 9 Task 1 — REGRESSION PROOF for B1-B4 and P1.

There is no pre-fix commit for the Phase 9 bugs: the whole output layer landed in
one commit.  So each pre-fix implementation is RECONSTRUCTED here verbatim from
the code as it was written, and the SAME assertion is run against the
reconstruction and against the live code.  A regression test that has never been
seen to fail is not known to test anything, so the run prints both outcomes.

Run: python phase9/scripts/p9_regression_proof.py
"""
from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase9"))
sys.path.insert(0, str(ROOT / "phase8"))

import credential_scan as cs                                    # noqa: E402
import lifecycle as lc                                          # noqa: E402
from summary import summarise                                   # noqa: E402

ROWS: list[dict] = []


# ===========================================================================
# B1 — the lifecycle key included the date
# ===========================================================================
def _old_event_key(lake_id: str, acquisition_utc: str, rule_id: str) -> str:
    """Verbatim pre-fix: the acquisition date was part of the LIFECYCLE key."""
    return f"{lake_id}:{acquisition_utc[:10]}:{rule_id}"


def _old_status_second_day() -> str:
    """Pre-fix behaviour: day 2 of a continuing alert, keyed by date.

    With the date in the key, day 2's key has never been seen, so `prev` is None
    and the machine answers NEW again.  ONGOING is unreachable.
    """
    seen = {}
    day1 = _old_event_key("bellandur", "2023-01-08T05:00:00+00:00", "R-12")
    seen[day1] = "NEW"
    day2 = _old_event_key("bellandur", "2023-01-09T05:00:00+00:00", "R-12")
    prev = seen.get(day2)
    return "NEW" if prev is None else "ONGOING"


def _new_status_second_day() -> str:
    import tempfile
    led = lc.Ledger(Path(tempfile.mkdtemp(prefix="p9_rp_b1_")) / "h.jsonl")
    d1 = lc.decide({"rules": [{"id": "R-12", "severity": "WATCH"}],
                    "severity": "WATCH"}, "bellandur",
                   "2023-01-08T05:00:00+00:00", led)["decisions"][0]
    led.append({**d1, "acquisition_utc": "2023-01-08T05:00:00+00:00"})
    d2 = lc.decide({"rules": [{"id": "R-12", "severity": "WATCH"}],
                    "severity": "WATCH"}, "bellandur",
                   "2023-01-09T05:00:00+00:00", led)["decisions"][0]
    return d2["status"]


# ===========================================================================
# B2-B4 — the summary templates
# ===========================================================================
def _payload(sev: str, state: str, value: float, status: str = "",
             confidence: str = "high", lo: float = None, hi: float = None,
             actions: list | None = None) -> dict:
    lo = value - 0.03 if lo is None else lo
    hi = value + 0.03 if hi is None else hi
    return {
        "severity": sev, "status": status, "confidence": confidence,
        "acquisition": {"local": "2022-10-25T10:50:00+05:30"},
        "data_age_days": 0.0,
        "metrics": {
            "open_water_fraction": {"value": value,
                                    "uncertainty": [lo, hi],
                                    "unit": "fraction"},
            "baseline_comparison": {"state": state, "reference": "baseline",
                                    "delta": None}},
        "recommended_actions": actions or [],
    }


def _old_summary_first_line(sev: str, state: str, status: str) -> str:
    """Verbatim pre-fix template: no PENDING branch, no COVERED qualifier, and
    WARNING described a recovery as a recession."""
    when = "2022-10-25"
    if sev == "NO_ALERT":
        return f"1. Nothing unusual on {when}."
    if sev == "WATCH":
        return f"1. A change was detected on {when}, at an early stage."
    if sev == "WARNING":
        return f"1. The water receded and stayed receded on {when}."
    return f"1. The open water shrank and stayed shrunk on {when}."


def _new_first_line(p: dict) -> str:
    return summarise(p).splitlines()[0]


def b2_ok(line: str) -> bool:
    """A RECOVERY must not be described with recession vocabulary."""
    bad = ("receded", "shrank", "shrunk", "less open water")
    return not any(b in line.lower() for b in bad) and \
        ("more open water" in line.lower())


def b3_ok(line: str) -> bool:
    """'Nothing unusual' on a normally-covered lake must say what is normal and when."""
    low = line.lower()
    return "nothing unusual" in low and "normally" in low and \
        ("time of year" in low or "this period" in low)


def b4_ok(line: str, status: str) -> bool:
    """A PENDING observation has decided nothing and must not claim normality."""
    return "nothing unusual" not in line.lower()


# ===========================================================================
# P1 — the secrets detector
# ===========================================================================
_OLD_SECRET_PAT = re.compile(
    r"(api[_-]?key|secret|password|token\s*=|BEGIN [A-Z ]*PRIVATE KEY"
    r"|smtp|webhook\s*=\s*https?://)", re.I)


def _old_detector_pass() -> bool:
    """Pre-fix: match vocabulary.  Flags the word 'smtp' from a clean fixture."""
    false_pos = [f for f in cs.CLEAN_FIXTURES if _OLD_SECRET_PAT.search(f)]
    caught = [f for f in cs.LEAK_FIXTURES if _OLD_SECRET_PAT.search(f)]
    return len(caught) == len(cs.LEAK_FIXTURES) and not false_pos


# ===========================================================================
def record(issue: str, what: str, old_ok: bool, new_ok: bool) -> None:
    ROWS.append({"issue": issue, "assertion": what,
                 "pre_fix": "PASS" if old_ok else "FAIL",
                 "current": "PASS" if new_ok else "FAIL",
                 "discriminates": (not old_ok) and new_ok})
    status = "OK" if (not old_ok) and new_ok else "PROBLEM"
    print(f"  [{status}] {issue}: {what}\n          pre-fix {ROWS[-1]['pre_fix']}"
          f"  ->  current {ROWS[-1]['current']}")


def main() -> int:
    print("=== B1  lifecycle key included the date ===")
    record("B1", "a continuing alert on day 2 is not NEW",
           _old_status_second_day() != "NEW", _new_status_second_day() != "NEW")

    print("\n=== B2  RECOVERY described as a recession ===")
    p_rec = _payload("WARNING", "OPEN_WATER_DOMINANT", 0.86)
    record("B2", "a RECOVERY summary uses increase wording, not recession",
           b2_ok(_old_summary_first_line("WARNING", "OPEN_WATER_DOMINANT", "")),
           b2_ok(_new_first_line(p_rec)))

    print("\n=== B3  NO_ALERT said 'nothing unusual' with no context ===")
    p_cov = _payload("NO_ALERT", "COVERED", 0.0, lo=0.0, hi=0.0)
    record("B3", "a NO_ALERT on a normally-covered lake says what is normal and when",
           b3_ok(_old_summary_first_line("NO_ALERT", "COVERED", "")),
           b3_ok(_new_first_line(p_cov)))

    print("\n=== B4  PENDING said 'nothing unusual' ===")
    p_pen = _payload("NO_ALERT", "MIXED", 0.45, status="PENDING", confidence="low")
    record("B4", "a PENDING summary does not claim the day was normal",
           b4_ok(_old_summary_first_line("NO_ALERT", "MIXED", "PENDING"), "PENDING"),
           b4_ok(_new_first_line(p_pen), "PENDING"))

    print("\n=== P1  secrets detector matched vocabulary ===")
    record("P1", "every leak caught AND no clean fixture flagged",
           _old_detector_pass(), cs.fixture_report()["pass"])

    print("\n=== verdict ===")
    bad = [r for r in ROWS if not r["discriminates"]]
    print(f"  {len(ROWS)} assertions, {len(bad)} that do not discriminate "
          f"(they must FAIL pre-fix and PASS now)")
    for r in bad:
        print(f"    {r['issue']}: pre-fix {r['pre_fix']}, current {r['current']}")

    import json
    (ROOT / "phase9" / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "phase9" / "data" / "regression_proof.json").write_text(
        json.dumps({"rows": ROWS, "all_discriminate": not bad}, indent=1))
    print("saved -> phase9/data/regression_proof.json")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())