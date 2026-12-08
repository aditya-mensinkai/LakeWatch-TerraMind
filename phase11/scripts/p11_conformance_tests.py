"""Phase 11 Task 1 — conformance proof for the time-driven silence rule (D-11-1).

The frozen spec: "`STALE` | > 45 d since the last usable observation",
"`NO_DATA` | > 90 d", input `last_usable_date`.  That is a condition on elapsed
TIME.  The engine evaluated it once, after the loop, against the final gap only,
so a mid-series gap raised nothing and a scheduled run with no new scene never
checked.

Verified here on SYNTHETIC sequences and on a replay of the BASELINE-FITTING
period.  The held-out window is NOT re-run: it is spent, and a fix must not be
judged on data that produced the failure.

Run: python phase11/scripts/p11_conformance_tests.py
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase8"))
sys.path.insert(0, str(ROOT / "phase10" / "scripts"))
from alert_rules import Engine, Observation                     # noqa: E402

PASS, FAIL = [], []
D0 = date(2020, 1, 1)
STALE, DEAD = 45, 90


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


def obs(day: int, frac: float = 0.8) -> Observation:
    return Observation(date=D0 + timedelta(days=day), core_open_water_frac=frac,
                       n_clear_px=7000, scl_obscured=0.0, season="baseline")


def r30(res):
    return [a for a in res["alerts"] if a["rule_id"] == "R-30"]


# ---------------------------------------------------------------- boundaries
@t("no gap -> no R-30")
def _():
    assert not r30(Engine().run([obs(0), obs(5), obs(10)]))


@t("a gap of exactly 45 days does NOT raise STALE (the rule is '> 45')")
def _():
    assert not r30(Engine().run([obs(0), obs(45)]))


@t("a gap of 46 days raises STALE on the crossing date")
def _():
    a = r30(Engine().run([obs(0), obs(46)]))
    assert len(a) == 1 and a[0]["status"] == "STALE", a
    assert a[0]["date"] == str(D0 + timedelta(days=46)), a[0]["date"]


@t("a gap of exactly 90 days raises STALE but not NO_DATA")
def _():
    a = r30(Engine().run([obs(0), obs(90)]))
    assert [x["status"] for x in a] == ["STALE"], a


@t("a gap of 91 days raises STALE then NO_DATA, in that order")
def _():
    a = r30(Engine().run([obs(0), obs(91)]))
    assert [x["status"] for x in a] == ["STALE", "NO_DATA"], a
    assert a[0]["date"] == str(D0 + timedelta(days=46))
    assert a[1]["date"] == str(D0 + timedelta(days=91))


# ---------------------------------------------------------------- the defect
@t("a MID-SERIES gap now fires (this is the Phase 10 defect)")
def _():
    a = r30(Engine().run([obs(0), obs(5), obs(300), obs(305)]))
    assert a, "mid-series silence was not reported"
    assert any(x["status"] == "NO_DATA" for x in a), a


@t("multiple gaps each fire")
def _():
    a = r30(Engine().run([obs(0), obs(100), obs(200), obs(300)]))
    assert len(a) >= 3, a


@t("a returning observation re-arms the rule for a later gap")
def _():
    a = r30(Engine().run([obs(0), obs(100), obs(105), obs(210)]))
    statuses = [x["status"] for x in a]
    assert statuses.count("NO_DATA") >= 2, statuses


@t("a scheduled run with NO new scene still evaluates silence")
def _():
    # two scenes close together, then the system wakes daily for 120 more days
    o = [obs(0), obs(5)]
    sched = [D0 + timedelta(days=i) for i in range(0, 126)]
    a = r30(Engine().run(o, run_dates=sched))
    assert any(x["status"] in ("STALE", "NO_DATA") for x in a), a


@t("no usable observation at all raises NO_DATA, not silence")
def _():
    o = [Observation(date=D0, core_open_water_frac=None, n_clear_px=0)]
    a = r30(Engine().run(o))
    assert a and a[0]["status"] == "NO_DATA", a


@t("every R-30 alert carries its evidence block")
def _():
    a = r30(Engine().run([obs(0), obs(300)]))
    assert a and all("days_since_last_usable" in x["evidence"] for x in a), a


# ---------------------------------------------------- conformance on the
# ---------------------------------------------------- baseline-fitting replay
@t("baseline-fitting replay now flags its real gaps (conformance replay)")
def _():
    import p10_replay as R
    fit = pd.read_csv(ROOT / "phase8" / "data" / "observations.csv")
    fit["date"] = pd.to_datetime(fit.date)
    fit = fit.sort_values("date")
    seq = [R.to_obs_fit(r) for _, r in fit.iterrows()]
    res = Engine(profile="balanced").run(seq)
    a = r30(res)
    d = fit.date.dt.date.tolist()
    real_gaps = [(d[i - 1], d[i], (d[i] - d[i - 1]).days)
                 for i in range(1, len(d)) if (d[i] - d[i - 1]).days > STALE]
    print(f"          baseline gaps > {STALE} d: {len(real_gaps)}; "
          f"R-30 now raised: {len(a)}")
    for g in real_gaps[:6]:
        print(f"            {g[0]} -> {g[1]}  {g[2]} d")
    assert len(real_gaps) > 0, "expected gaps in the baseline period"
    assert len(a) >= len(real_gaps), (len(a), len(real_gaps))


@t("the held-out window was NOT re-run to judge this fix")
def _():
    src = (ROOT / "phase11" / "scripts" / "p11_conformance_tests.py").read_text(
        encoding="utf-8")
    # build the tokens so the assertion cannot match itself
    for bad in ("hold" + "out_scenes", "task6_" + "hold" + "out"):
        assert bad not in src, bad


if __name__ == "__main__":
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    for n, m in FAIL:
        print(f"  {n}: {m}")
    (ROOT / "phase11" / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "phase11" / "data" / "conformance.json").write_text(json.dumps(
        {"passed": PASS, "failed": [f[0] for f in FAIL],
         "n_pass": len(PASS), "n_fail": len(FAIL)}, indent=1))
    sys.exit(1 if FAIL else 0)