"""Phase 8 Task 5a — unit tests for every rule and the state machine.

Plain asserts, no framework dependency, run with `python p8_tests.py`.
Edge cases the brief names: single outlier, missing data, alternating states,
long gaps.  Also: hysteresis, persistence, season gating, suppression,
confidence handling, and determinism.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from alert_rules import Engine, Observation, downgrade   # noqa: E402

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


def obs(i, frac, season="baseline", days=10, **kw):
    """Build an observation; kwargs may override any default field."""
    base = dict(core_open_water_frac=frac, n_clear_px=7000,
                scl_obscured=0.0, season=season)
    base.update(kw)
    return Observation(date=date(2020, 1, 1) + timedelta(days=i * days), **base)


def eng(profile="balanced"):
    return Engine(profile=profile)


# --- state classification with hysteresis ---------------------------------
@t("hysteresis: high fraction is OPEN_WATER_DOMINANT")
def _():
    e = eng()
    assert e.raw_state(0.9) == "OPEN_WATER_DOMINANT"
    assert e.raw_state(0.05) == "COVERED"
    assert e.raw_state(0.30) == "MIXED"


@t("hysteresis: a value in the band keeps the previous state")
def _():
    e = eng()
    assert e.raw_state(0.40, prev="OPEN_WATER_DOMINANT") == "OPEN_WATER_DOMINANT"
    assert e.raw_state(0.40, prev="MIXED") == "MIXED"
    assert e.raw_state(0.12, prev="COVERED") == "COVERED"
    assert e.raw_state(0.12, prev="MIXED") == "MIXED"


@t("hysteresis: without a previous state the ENTER thresholds are used")
def _():
    e = eng()
    assert e.raw_state(0.426) == "OPEN_WATER_DOMINANT"
    assert e.raw_state(0.424) == "MIXED"
    assert e.raw_state(0.100) == "COVERED"
    assert e.raw_state(0.102) == "MIXED"


@t("missing fraction yields NO_DATA")
def _():
    assert eng().raw_state(None) == "NO_DATA"


# --- persistence -----------------------------------------------------------
@t("a single outlier does not change the state")
def _():
    o = [obs(i, 0.8) for i in range(4)] + [obs(4, 0.02)] + \
        [obs(i, 0.8) for i in range(5, 8)]
    r = eng().run(o)
    assert r["state"] == "OPEN_WATER_DOMINANT", r["state"]
    assert not [a for a in r["alerts"] if a["rule_id"] in ("R-10", "R-11")]


@t("N consecutive + dwell promotes the state and fires RELAPSE")
def _():
    o = [obs(i, 0.8) for i in range(4)] + [obs(i, 0.02) for i in range(4, 7)]
    r = eng().run(o)
    assert r["state"] == "COVERED", r["state"]
    al = [a for a in r["alerts"] if a["rule_id"] == "R-10"]
    assert len(al) == 1 and al[0]["severity"] == "CRITICAL", r["alerts"]


@t("N consecutive but NOT enough dwell does not promote")
def _():
    # 3 consecutive zeros but only 2 days apart -> dwell 4 d < 15 d
    o = [obs(i * 0.2, 0.8) for i in range(4)] + \
        [obs(3 + i * 0.2, 0.02) for i in range(1, 4)]
    r = eng().run(o)
    assert r["state"] != "COVERED", r["state"]


@t("alternating states never promote")
def _():
    o = [obs(i, 0.8 if i % 2 == 0 else 0.02) for i in range(10)]
    r = eng().run(o)
    assert not [a for a in r["alerts"] if a["rule_id"] in ("R-10", "R-11")]


# --- transitions -----------------------------------------------------------
@t("drying is CRITICAL (RELAPSE) and wetting is WARNING (RECOVERY)")
def _():
    e = eng()
    o = [obs(i, 0.02) for i in range(4)] + [obs(i + 4, 0.9) for i in range(4)]
    r = e.run(o)
    rec = [a for a in r["alerts"] if a["rule_id"] == "R-11"]
    assert len(rec) == 1 and rec[0]["severity"] == "WARNING", r["alerts"]
    o2 = [obs(i, 0.9) for i in range(4)] + [obs(i + 4, 0.02) for i in range(4)]
    r2 = eng().run(o2)
    rel = [a for a in r2["alerts"] if a["rule_id"] == "R-10"]
    assert len(rel) == 1 and rel[0]["severity"] == "CRITICAL", r2["alerts"]


# --- missing data / silence ------------------------------------------------
@t("obscured observations are rejected but recorded, not dropped")
def _():
    o = [obs(0, 0.8), obs(1, 0.8), Observation(
        date=date(2020, 1, 21), core_open_water_frac=0.1, n_clear_px=12,
        scl_obscured=0.6), obs(3, 0.8)]
    r = eng().run(o)
    assert any(not x["usable"] for x in r["trace"]), "rejection not recorded"
    assert any(x["usable"] for x in r["trace"])


@t("a long gap at the end raises NO_DATA (silence is not safety)")
def _():
    o = [obs(i, 0.8) for i in range(3)]
    o.append(Observation(date=o[-1].date + timedelta(days=200),
                         core_open_water_frac=None, n_clear_px=0))
    r = eng().run(o)
    assert any(a["rule_id"] == "R-30" for a in r["alerts"]), r["alerts"]


@t("a stale (but not dead) gap raises STALE with status STALE")
def _():
    o = [obs(i, 0.8) for i in range(3)]
    o.append(Observation(date=o[-1].date + timedelta(days=60),
                         core_open_water_frac=None, n_clear_px=0))
    r = eng().run(o)
    st = [a for a in r["alerts"] if a["rule_id"] == "R-30"]
    assert st and st[0]["status"] == "STALE", r["alerts"]


# --- season gating ---------------------------------------------------------
@t("monsoon is silent: no transition alerts")
def _():
    o = [obs(i, 0.8, season="monsoon") for i in range(4)] + \
        [obs(i + 4, 0.02, season="monsoon") for i in range(4)]
    r = eng().run(o)
    assert not [a for a in r["alerts"] if a["rule_id"] in ("R-10", "R-11")]


@t("summer is capped at WATCH")
def _():
    o = [obs(i, 0.8, season="summer") for i in range(4)] + \
        [obs(i + 4, 0.02, season="summer") for i in range(4)]
    r = eng().run(o)
    al = [a for a in r["alerts"] if a["rule_id"] in ("R-10", "R-11")]
    assert al and all(a["severity"] == "WATCH" for a in al), r["alerts"]


@t("DEVIATION is suppressed outside the baseline season")
def _():
    o = [obs(i, 0.8, season="monsoon", drift_mean=0.9) for i in range(5)]
    r = eng().run(o)
    assert not [a for a in r["alerts"] if a["rule_id"] == "R-12"]


# --- drift deviation -------------------------------------------------------
@t("drift above threshold with a stable state raises WATCH")
def _():
    o = [obs(i, 0.8, drift_mean=0.9) for i in range(5)]
    r = eng().run(o)
    d = [a for a in r["alerts"] if a["rule_id"] == "R-12"]
    assert d and d[0]["severity"] == "WATCH", r["alerts"]


# --- suppression and confidence -------------------------------------------
@t("a suppressed observation blocks a transition even when sustained")
def _():
    o = [obs(i, 0.8) for i in range(4)] + \
        [obs(i + 4, 0.02, scl_obscured=0.5) for i in range(4)]
    r = eng().run(o)
    assert not [a for a in r["alerts"] if a["rule_id"] in ("R-10", "R-11")]


@t("low confidence downgrades severity, never drops it")
def _():
    assert downgrade("CRITICAL", 1) == "WARNING"
    assert downgrade("WARNING", 1) == "WATCH"
    assert downgrade("WATCH", 1) == "NO_ALERT"
    assert downgrade("NO_ALERT", 1) == "NO_ALERT"


@t("confidence is lower when pixels are few or the value is near a threshold")
def _():
    e = eng()
    hi = e.confidence(obs(0, 0.8))[0]
    lo = e.confidence(obs(0, 0.43))[0]
    assert hi == "high", hi
    assert lo in ("medium", "low"), lo


# --- determinism -----------------------------------------------------------
@t("the engine is deterministic")
def _():
    o = [obs(i, 0.8 if i < 5 else 0.02) for i in range(10)]
    a = eng().run(o)
    b = eng().run(list(o))
    assert a == b


if __name__ == "__main__":
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    for n, m in FAIL:
        print(f"  {n}: {m}")
    sys.exit(1 if FAIL else 0)