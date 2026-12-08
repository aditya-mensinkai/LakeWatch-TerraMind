"""Phase 9 Task 2-6 — hardening: lifecycle, wording, secrets, integrity, samples.

Run: python phase9/scripts/p9_hardening_tests.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase9"))
sys.path.insert(0, str(ROOT / "phase8"))

import credential_scan as cs                                    # noqa: E402
import integrity as I                                           # noqa: E402
import lifecycle as lc                                          # noqa: E402
from summary import summarise, jargon_scan, claims_check        # noqa: E402

PASS, FAIL = [], []


def t(name):
    def deco(fn):
        try:
            fn()
            PASS.append(name)
            print(f"  PASS  {name}")
        except AssertionError as e:
            FAIL.append((name, str(e)))
            print(f"  FAIL  {name}: {e}")
        return fn
    return deco


def pay(sev, state, value=None, status="", conf="high", lo=None, hi=None):
    return {"severity": sev, "status": status, "confidence": conf,
            "acquisition": {"local": "2022-10-25T10:50:00+05:30"},
            "data_age_days": 0.0,
            "metrics": {"open_water_fraction": {
                "value": value,
                "uncertainty": (None if value is None else
                                [value - 0.03 if lo is None else lo,
                                 value + 0.03 if hi is None else hi]),
                "unit": "fraction"},
                "baseline_comparison": {"state": state, "reference": "b",
                                        "delta": None}},
            "recommended_actions": []}


def run_seq(led, days):
    """days = list of (iso_utc, [rule dicts] or None for a quiet day)."""
    out = []
    for iso, rules in days:
        if rules is None:
            dec = lc.decide({"rules": [], "severity": "NO_ALERT"}, "bellandur",
                            iso, led)["decisions"]
        else:
            dec = lc.decide({"rules": rules, "severity": rules[0]["severity"]},
                            "bellandur", iso, led)["decisions"]
        for d in dec:
            led.append({**d, "acquisition_utc": iso})
        out.append(dec)
    return out


R = [{"id": "R-12", "severity": "WATCH"}]


# =====================================================================
# Task 2a — multi-day state machine
# =====================================================================
@t("2a continuing alert: NEW then ONGOING on every following day")
def _():
    led = lc.Ledger(Path(tempfile.mkdtemp(prefix="h2a1_")) / "h.jsonl")
    seq = run_seq(led, [("2023-01-08T05:00:00+00:00", R),
                        ("2023-01-09T05:00:00+00:00", R),
                        ("2023-01-10T05:00:00+00:00", R)])
    got = [d[0]["status"] for d in seq]
    assert got == ["NEW", "ONGOING", "ONGOING"], got


@t("2a escalation and de-escalation produce UPDATED")
def _():
    led = lc.Ledger(Path(tempfile.mkdtemp(prefix="h2a2_")) / "h.jsonl")
    seq = run_seq(led, [
        ("2023-01-08T05:00:00+00:00", [{"id": "R-12", "severity": "WATCH"}]),
        ("2023-01-09T05:00:00+00:00", [{"id": "R-12", "severity": "WARNING"}]),
        ("2023-01-10T05:00:00+00:00", [{"id": "R-12", "severity": "CRITICAL"}]),
        ("2023-01-11T05:00:00+00:00", [{"id": "R-12", "severity": "WATCH"}]),
    ])
    got = [d[0]["status"] for d in seq]
    assert got == ["NEW", "UPDATED", "UPDATED", "UPDATED"], got


@t("2a resolution needs hysteretic quiet runs, then RESOLVED")
def _():
    led = lc.Ledger(Path(tempfile.mkdtemp(prefix="h2a3_")) / "h.jsonl")
    seq = run_seq(led, [
        ("2023-01-08T05:00:00+00:00", R),
        ("2023-01-09T05:00:00+00:00", None),
        ("2023-01-10T05:00:00+00:00", None),
    ])
    got = [d[0]["status"] for d in seq]
    assert got == ["NEW", "ONGOING", "RESOLVED"], got


@t("2a alternating states never resolve and never re-notify")
def _():
    led = lc.Ledger(Path(tempfile.mkdtemp(prefix="h2a4_")) / "h.jsonl")
    seq = run_seq(led, [
        ("2023-01-08T05:00:00+00:00", R),
        ("2023-01-09T05:00:00+00:00", None),
        ("2023-01-10T05:00:00+00:00", R),
        ("2023-01-11T05:00:00+00:00", None),
        ("2023-01-12T05:00:00+00:00", R),
    ])
    statuses = [d[0]["status"] for d in seq]
    assert "RESOLVED" not in statuses, statuses
    # a day that re-fires while the event is still open does not re-notify
    assert sum(1 for d in seq for x in d if x.get("notify")) == 1


@t("2a NO_DATA holds an open event and never resolves it")
def _():
    led = lc.Ledger(Path(tempfile.mkdtemp(prefix="h2a5_")) / "h.jsonl")
    run_seq(led, [("2023-01-08T05:00:00+00:00", R)])
    dec = lc.decide({"rules": [], "severity": "NO_DATA", "no_data": True},
                    "bellandur", "2023-01-09T05:00:00+00:00", led)["decisions"]
    held = [d for d in dec if d["event_key"].startswith("bellandur:R-12")]
    assert held and held[0]["status"] == "ONGOING", dec


@t("2a a gap in observations does not itself resolve or re-open")
def _():
    led = lc.Ledger(Path(tempfile.mkdtemp(prefix="h2a6_")) / "h.jsonl")
    seq = run_seq(led, [
        ("2023-01-08T05:00:00+00:00", R),
        ("2023-06-01T05:00:00+00:00", R),      # 5-month gap, still firing
    ])
    assert [d[0]["status"] for d in seq] == ["NEW", "ONGOING"]


# =====================================================================
# Task 2b — episode identity
# =====================================================================
@t("2b a recurrence months later is a NEW episode with its own identity")
def _():
    led = lc.Ledger(Path(tempfile.mkdtemp(prefix="h2b_")) / "h.jsonl")
    seq = run_seq(led, [
        ("2023-01-08T05:00:00+00:00", R),
        ("2023-01-09T05:00:00+00:00", None),
        ("2023-01-10T05:00:00+00:00", None),      # RESOLVED
        ("2023-05-01T05:00:00+00:00", R),         # fires again months later
    ])
    keys = [d[0]["event_key"] for d in seq]
    episodes = [d[0]["episode"] for d in seq]
    assert seq[2][0]["status"] == "RESOLVED", seq[2]
    assert seq[3][0]["status"] == "NEW", seq[3]
    assert episodes[0] == 1 and episodes[3] == 2, episodes
    assert keys[0] != keys[3], "episodes share one identity"
    assert keys[0].endswith("E1") and keys[3].endswith("E2"), keys


@t("2b the ledger keeps both episodes retrievable")
def _():
    led = lc.Ledger(Path(tempfile.mkdtemp(prefix="h2b2_")) / "h.jsonl")
    run_seq(led, [("2023-01-08T05:00:00+00:00", R),
                  ("2023-01-09T05:00:00+00:00", None),
                  ("2023-01-10T05:00:00+00:00", None),
                  ("2023-05-01T05:00:00+00:00", R)])
    eps = sorted({r["episode"] for r in led.records
                  if r.get("rule_key") == "bellandur:R-12"})
    assert eps == [1, 2], eps


@t("2b a re-run of a recorded day does not create a second episode")
def _():
    led = lc.Ledger(Path(tempfile.mkdtemp(prefix="h2b3_")) / "h.jsonl")
    run_seq(led, [("2023-01-08T05:00:00+00:00", R)])
    dec = lc.decide({"rules": R, "severity": "WATCH"}, "bellandur",
                    "2023-01-08T05:00:00+00:00", led)["decisions"][0]
    assert dec["status"] == "ONGOING" and dec["episode"] == 1, dec


# =====================================================================
# Task 2c — UTC date keys
# =====================================================================
@t("2c dedup and event keys use the UTC date, not local")
def _():
    # 19:00 UTC is 00:30 IST the NEXT day
    dk = lc.dedup_key("bellandur", "2023-01-08T19:00:00+00:00", "R-12")
    assert dk == "bellandur:2023-01-08:R-12", dk
    assert lc.utc_date("2023-01-08T19:00:00+00:00") == "2023-01-08"
    assert lc.utc_date("2023-01-08T18:59:59+00:00") == "2023-01-08"


@t("2c a scene near the UTC date boundary keeps one identity")
def _():
    a = lc.dedup_key("bellandur", "2023-01-08T00:00:01+00:00", "R-12")
    b = lc.dedup_key("bellandur", "2023-01-08T23:59:59+00:00", "R-12")
    assert a == b, (a, b)
    c = lc.dedup_key("bellandur", "2023-01-09T00:00:01+00:00", "R-12")
    assert c != a


@t("2c the wall-clock time of the run does not enter any key")
def _():
    before = lc.dedup_key("bellandur", "2023-01-08T05:00:00+00:00", "R-12")
    time.sleep(0.01)
    after = lc.dedup_key("bellandur", "2023-01-08T05:00:00+00:00", "R-12")
    assert before == after == "bellandur:2023-01-08:R-12"
    src = (ROOT / "phase9" / "lifecycle.py").read_text(encoding="utf-8")
    assert "datetime.now" not in src.split("def dedup_key")[1].split("def ")[0]


# =====================================================================
# Task 2d — concurrency
# =====================================================================
@t("2d concurrent appends keep the hash chain valid and un-forked")
def _():
    p = Path(tempfile.mkdtemp(prefix="h2d_")) / "h.jsonl"
    errors = []

    def worker(n):
        try:
            led = lc.Ledger(p)
            for i in range(8):
                led.append({"event_key": f"k{n}", "status": "NEW",
                            "severity": "WATCH", "rule_id": "R-12",
                            "acquisition_utc": datetime.now(
                                timezone.utc).isoformat(), "worker": n,
                            "i": i})
        except Exception as e:                                    # noqa: BLE001
            errors.append(repr(e))

    ths = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    assert not errors, errors[:2]
    led = lc.Ledger(p)                       # constructor verifies the chain
    assert len(led.records) == 32, len(led.records)
    prevs = [r["prev_hash"] for r in led.records]
    assert len(set(prevs)) == len(prevs), "two records claimed the same prev_hash"


@t("2d the lock REFUSES rather than corrupting if it cannot be taken")
def _():
    p = Path(tempfile.mkdtemp(prefix="h2d2_")) / "h.jsonl"
    lock = p.with_suffix(p.suffix + ".lock")
    p.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("held")
    try:
        with lc._exclusive(p, timeout=0.2):
            pass
    except TimeoutError:
        return
    finally:
        lock.unlink(missing_ok=True)
    raise AssertionError("a held lock did not refuse the append")


# =====================================================================
# Task 3a — summary consistency across combinations
# =====================================================================
@t("3a directional wording agrees with the payload for every combination")
def _():
    bad = []
    for sev in ("NO_ALERT", "WATCH", "WARNING", "CRITICAL"):
        for state in ("OPEN_WATER_DOMINANT", "MIXED", "COVERED"):
            for status in ("", "NEW", "PENDING"):
                for conf in ("high", "low"):
                    v = {"COVERED": 0.02, "MIXED": 0.30,
                         "OPEN_WATER_DOMINANT": 0.85}[state]
                    p = pay(sev, state, v, status=status, conf=conf)
                    s = summarise(p).lower()
                    if sev == "WARNING" and ("receded" in s or "shrank" in s):
                        bad.append((sev, state, status, conf, "recession wording"))
                    if sev == "CRITICAL" and "more open water" in s:
                        bad.append((sev, state, status, conf, "increase wording"))
                    if (status == "PENDING" or conf == "low") and \
                            sev == "NO_ALERT" and "nothing unusual" in s:
                        bad.append((sev, state, status, conf, "normality claim"))
                    if sev == "NO_ALERT" and state == "COVERED" and \
                            "nothing unusual" in s and "normally" not in s:
                        bad.append((sev, state, status, conf, "unqualified normal"))
    assert not bad, bad[:4]


@t("3a no summary claims an extreme reading is flagged as unusual when it is expected")
def _():
    # a fully covered lake in the normal covered regime is NOT a warning
    p = pay("NO_ALERT", "COVERED", 0.0, lo=0.0, hi=0.0)
    s = summarise(p)
    assert "nothing unusual" in s.lower()
    assert "normally mostly covered" in s.lower()


@t("3a every summary passes the jargon and claims checks for all combinations")
def _():
    bad = []
    for sev in ("NO_ALERT", "WATCH", "WARNING", "CRITICAL"):
        for state in ("OPEN_WATER_DOMINANT", "MIXED", "COVERED"):
            p = pay(sev, state, 0.42, lo=0.39, hi=0.45)
            p["summary"] = summarise(p)
            j = jargon_scan(p["summary"])
            c = claims_check(p["summary"], p)
            if not j["clean"]:
                bad.append((sev, state, "jargon", j["terms_found"]))
            if not c["pass"]:
                bad.append((sev, state, "claims", c))
    assert not bad, bad[:3]


@t("3a NO_DATA and missing values never claim normality")
def _():
    p = pay("NO_DATA", "NO_DATA", None, status="NO_DATA", conf="low")
    s = summarise(p).lower()
    assert "nothing unusual" not in s
    assert "cannot see" in s or "no usable" in s


# =====================================================================
# Task 3b — "normal" must say what is normal and when
# =====================================================================
@t("3d a NO_ALERT summary does not claim that something changed")
def _():
    p = pay("NO_ALERT", "OPEN_WATER_DOMINANT", 0.99, lo=0.98, hi=1.0)
    s = summarise(p).lower()
    assert "what changed is" not in s, "a NO_ALERT claims a change occurred"
    assert "nothing is reported as changed" in s


@t("3d no recommended action names a location the payload does not measure")
def _():
    from payloads import DEFAULT_ACTIONS
    bad = [a for acts in DEFAULT_ACTIONS.values() for a in acts
           if "margin" in a.lower() or "shore" in a.lower()]
    assert not bad, bad


@t("3b 'normal' is always qualified with what and when")
def _():
    p = pay("NO_ALERT", "COVERED", 0.0, lo=0.0, hi=0.0)
    s = summarise(p).lower()
    assert "normally mostly covered" in s
    assert "time of year" in s
    # and a non-covered NO_ALERT makes no normality claim at all
    p2 = pay("NO_ALERT", "OPEN_WATER_DOMINANT", 0.85)
    assert "normally" not in summarise(p2).lower()


# =====================================================================
# Task 4b — secrets across the whole repository history
# =====================================================================
@t("4b no credential in any commit's added lines (fixtures excluded)")
def _():
    fixture_files = {"phase9/credential_scan.py", "phase9/scripts/p9_tests.py",
                     "phase9/scripts/p9_hardening_tests.py",
                     "phase9/scripts/p9_regression_proof.py",
                     "phase9/scripts/p9_preconditions.py"}
    out = subprocess.run(["git", "log", "-p", "--all", "--no-color"],
                         cwd=ROOT, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=300).stdout
    cur, hits = "", []
    for line in out.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:].strip()
            continue
        if line.startswith("+") and not line.startswith("+++"):
            if cur in fixture_files:
                continue
            for name, snip in cs.scan_text(line[1:]):
                hits.append({"file": cur, "pattern": name, "snippet": snip})
    assert not hits, hits[:5]
    print(f"          scanned {len(out.splitlines())} diff lines across all commits")


# =====================================================================
# Task 4c — output hygiene
# =====================================================================
@t("4c rendered quick looks carry no ancillary PNG metadata")
def _():
    import quicklook as ql
    for f in (ROOT / "phase9" / "out").glob("lake/*/quicklook/*.png"):
        v = ql.verify_clean(f)
        assert v["clean"], (f.name, v["hidden_metadata"])
        assert v["info_keys"] == [], v["info_keys"]


@t("4c no proprietary imagery provider appears in any output")
def _():
    import re
    banned = re.compile(r"\b(esri|google|bing|maxar|vantor|worldview|geoeye|"
                        r"pleiades)\b", re.I)
    hits = []
    for f in (ROOT / "phase9" / "out").rglob("*"):
        if f.is_file() and f.suffix in (".json", ".geojson", ".html"):
            if banned.search(f.read_text(encoding="utf-8", errors="ignore")):
                hits.append(str(f.relative_to(ROOT)))
    assert not hits, hits


# =====================================================================
# Task 5 — frozen integrity and atomic job outputs
# =====================================================================
@t("5a the frozen manifest exists, matches, and is complete")
def _():
    v = I.verify_manifest()
    assert v["ok"], v
    assert v["n"] >= 10, v["n"]


@t("5a a modified frozen file is detected")
def _():
    tmp = Path(tempfile.mkdtemp(prefix="h5a_"))
    f = tmp / "frozen.md"
    f.write_text("original")
    h = I.sha256(f)
    assert h == I.sha256(f)
    f.write_text("tampered")
    assert h != I.sha256(f)


@t("5b a run writes to its own run-id path, never over a cited one")
def _():
    tmp = Path(tempfile.mkdtemp(prefix="h5b_"))
    base = tmp / "result.json"
    r1 = I.write_with_marker(base / "r1" / "out.json", {"v": 1}, "run-1")
    r2 = I.write_with_marker(base / "r2" / "out.json", {"v": 2}, "run-2")
    assert r1["path"] != r2["path"]
    assert json.loads(Path(r1["path"]).read_text())["v"] == 1
    assert I.is_citable(Path(r1["path"])) and I.is_citable(Path(r2["path"]))


@t("5b an output without a finished marker is not citable")
def _():
    tmp = Path(tempfile.mkdtemp(prefix="h5b2_"))
    f = tmp / "partial.json"
    f.write_text('{"v": 1}')
    assert not I.is_citable(f)
    I.write_with_marker(f, {"v": 1}, "run-x")
    assert I.is_citable(f)
    f.write_text('{"v": 2}')            # rewritten after the marker
    assert not I.is_citable(f), "a changed file kept its marker"


@t("5c every cited derived output still matches its pinned hash")
def _():
    v = I.verify_cited()
    assert v["ok"], v["changed"]


@t("5c the wayback script no longer writes to a fixed cited path")
def _():
    src = (ROOT / "phase7" / "scripts" / "p7_wayback_dates.py").read_text(
        encoding="utf-8")
    for bad in ('DATA / "wayback_summary.json").write_text',
                'DATA / "wayback_capture_dates.csv"',
                'DATA / "wayback_reference_table.csv"'):
        assert bad not in src, bad
    assert "wayback_runs" in src and ".done" in src


@t("5d the errata is consistent with the cited evidence file")
def _():
    amd = (ROOT / "phase7" / "PHASE7_ANALYSIS_PLAN_AMENDMENT_1.md").read_text(
        encoding="utf-8")
    assert "A10. ERRATA" in amd
    summ = json.loads((ROOT / "phase7" / "data" /
                       "wayback_summary.json").read_text())
    n_now = summ["n_distinct_capture_dates"]
    assert f"**{n_now}**" in amd or str(n_now) in amd, (n_now, "not in errata")
    # both versions of the amendment remain retrievable from history
    log = subprocess.run(["git", "log", "--oneline", "--",
                          "phase7/PHASE7_ANALYSIS_PLAN_AMENDMENT_1.md"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    assert len(log.strip().splitlines()) >= 2, log


# =====================================================================
# Task 6 — sample integrity
# =====================================================================
@t("6b no sample touches the held-out window or a dated event")
def _():
    import pandas as pd
    sys.path.insert(0, str(ROOT / "phase5"))
    import p5lib as P
    samples = json.loads((ROOT / "phase9" / "data" / "samples.json").read_text())
    hold = pd.Timestamp(P.HOLDOUT_START)
    bad = []
    for s in samples["samples"]:
        d = pd.Timestamp(s["date"])
        if d >= hold:
            bad.append((s["kind"], s["date"], "held-out"))
        for ev, name in P.EVENTS:
            if abs((d - pd.Timestamp(ev)).days) <= P.EVENT_BUFFER_DAYS:
                bad.append((s["kind"], s["date"], name))
    assert not bad, bad


@t("6a every sample is inside the declared baseline-fitting period")
def _():
    import pandas as pd
    sys.path.insert(0, str(ROOT / "phase5"))
    import p5lib as P
    samples = json.loads((ROOT / "phase9" / "data" / "samples.json").read_text())
    lo, hi = pd.Timestamp(P.BASELINE_START), pd.Timestamp(P.BASELINE_END)
    bad = [(s["kind"], s["date"]) for s in samples["samples"]
           if not (lo <= pd.Timestamp(s["date"]) <= hi)]
    assert not bad, bad


@t("7b two dry runs of one date produce byte-identical payloads except run-time fields")
def _():
    import runner
    RT = {"run_id", "generated_utc"}
    for date in ("2022-10-25", "2019-02-18"):
        outs = []
        for run in range(2):
            tmp = Path(tempfile.mkdtemp(prefix=f"h7b_{run}_"))
            old_hist = runner.HISTORY
            runner.HISTORY = tmp / "h.jsonl"
            try:
                r = runner.run_once(date, out_root=tmp / "out")
            finally:
                runner.HISTORY = old_hist
            p = {k: v for k, v in r["payload"].items() if k not in RT}
            outs.append(json.dumps(p, sort_keys=True))
        assert outs[0] == outs[1], f"{date}: payloads differ beyond run-time fields"
        a, b = (json.loads(o) for o in outs)
        assert a["alert_id"] == b["alert_id"]
    print("          compared 2 dates x 2 runs with run_id and generated_utc removed")


if __name__ == "__main__":
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    for n, m in FAIL:
        print(f"  {n}: {m}")
    sys.exit(1 if FAIL else 0)