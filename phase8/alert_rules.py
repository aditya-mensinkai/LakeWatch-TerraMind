"""Phase 8 — the decision engine.  Pure functions, no I/O, no model, no probe.

Design constraints that shaped it:

* **Primary mode is B (absolute state tracking).** RECOVERY and RELAPSE are
  derived as *transitions* of the absolute state, and embedding drift is a
  secondary "unexplained change" signal.  The system therefore works with no
  probe at all, which is required because Phase 7 is blocked.
* **"Mat" is never named.**  The state is called COVERED and means
  *vegetation-like cover*: the mat / dry-bed / emergent-vegetation split is not
  validated.
* **Hysteresis and persistence.**  A single observation never changes the state.
  Enter and exit thresholds differ, a candidate state must be seen N times in a
  row, and the observations carrying it must span a minimum number of days.
* **Low confidence downgrades or holds; it never silently drops.**  Dropping
  would turn "we do not know" into "nothing happened".
* **Silence is not safety.**  NO_DATA / STALE are first-class statuses.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import date as _date, timedelta
from pathlib import Path
from typing import Any, Iterable

HERE = Path(__file__).resolve().parent   # phase8/
ROOT = HERE.parent

WETNESS = {"OPEN_WATER_DOMINANT": 3, "MIXED": 2, "COVERED": 1,
           "UNCERTAIN": 0, "NO_DATA": 0}
SEV_ORDER = ["NO_ALERT", "WATCH", "WARNING", "CRITICAL"]


# ---------------------------------------------------------------------------
@dataclass
class Observation:
    """One scene's view of the lake.  Fields the probe would fill are None."""
    date: _date
    core_open_water_frac: float | None = None
    core_veg_like_frac: float | None = None
    n_clear_px: int | None = None
    scl_obscured: float | None = None
    blue_med: float | None = None
    red_med: float | None = None
    scene_id: str = ""
    satellite: str = ""
    processing_baseline: float | None = None
    season: str = "baseline"
    # drift, from the frozen Phase 5 scorer
    drift_mean: float | None = None
    drift_p90: float | None = None
    drift_above_share: float | None = None
    # artifact flags computed upstream
    art_glint_risk: bool = False
    art_bright_risk: bool = False
    art_turbid_risk: bool = False
    # PROBE FIELDS — null until Phase 7 says otherwise
    probe_open_water: float | None = None
    probe_floating_veg: float | None = None
    probe_abstain: bool | None = None
    # provenance
    frac_interval: tuple[float, float] | None = None


@dataclass
class StateEstimate:
    state: str
    raw_state: str
    pending: str | None = None
    n_support: int = 0
    dwell_days: float = 0.0


@dataclass
class Alert:
    rule_id: str
    severity: str
    date: _date
    message: str
    evidence: dict[str, Any] = field(default_factory=dict)
    confidence: str = "unknown"
    suppressed_by: list[str] = field(default_factory=list)
    status: str | None = None
    reason: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["date"] = self.date.isoformat()
        return d


def silence_alerts(engine: "Engine", usable_dates: list[_date], *,
                   run_dates: list[_date] | None = None,
                   end_date: _date | None = None,
                   last_reject_reason: str = "") -> list["Alert"]:
    """Time-driven R-30 — the frozen spec's actual semantics.

    The rule's trigger is "> 45 d since the last usable observation", so it must
    be evaluated on the CALENDAR, at each date the system wakes up, not when a
    scene happens to arrive.  A scheduled run with no new scene is exactly the
    case the rule exists for.

    Emits once per crossing into `STALE` and once per crossing into `NO_DATA`,
    and arms again if a usable observation returns.
    """
    usable = sorted(usable_dates)
    if not usable:
        if end_date is None:
            return []
        return [Alert("R-30", "NO_DATA", end_date,
                      "no usable observation has ever been recorded",
                      {"days_since_last_usable": None,
                       "stale_days": engine.stale_days,
                       "dead_days": engine.dead_days,
                       "reason_last_rejected": last_reject_reason},
                      status="NO_DATA")]
    if run_dates is None:
        start = usable[0]
        end = end_date or usable[-1]
        run_dates = [start + timedelta(days=i)
                     for i in range((end - start).days + 1)]
    run_dates = sorted(run_dates)

    out: list[Alert] = []
    state = "OK"
    i = 0
    last_usable = None
    for rd in run_dates:
        while i < len(usable) and usable[i] < rd:
            last_usable = usable[i]
            i += 1
        if last_usable is None:
            continue
        age = (rd - last_usable).days
        new = ("NO_DATA" if age > engine.dead_days
               else "STALE" if age > engine.stale_days else "OK")
        if new != state:
            if new == "NO_DATA":
                out.append(Alert(
                    "R-30", "NO_DATA", rd,
                    f"no usable observation for {age} days",
                    {"days_since_last_usable": age,
                     "last_usable_date": str(last_usable),
                     "stale_days": engine.stale_days,
                     "dead_days": engine.dead_days,
                     "reason_last_rejected": last_reject_reason},
                    status="NO_DATA"))
            elif new == "STALE":
                out.append(Alert(
                    "R-30", "NO_DATA", rd,
                    f"observation stale: {age} days since last usable",
                    {"days_since_last_usable": age,
                     "last_usable_date": str(last_usable),
                     "stale_days": engine.stale_days},
                    status="STALE"))
        state = new
    return out


# ---------------------------------------------------------------------------
class Engine:
    def __init__(self, cfg: dict | None = None, profile: str | None = None):
        self.cfg = cfg or json.loads((HERE / "rules_config.json").read_text())
        self.profile_name = profile or self.cfg["persistence"]["default_profile"]
        self.profile = self.cfg["persistence"]["profiles"][self.profile_name]
        st = self.cfg["state_thresholds"]
        self.ow_enter, self.ow_exit = st["open_water_enter"], st["open_water_exit"]
        self.cv_enter, self.cv_exit = st["covered_enter"], st["covered_exit"]
        self.stale_days = self.cfg["confidence"]["stale_days"]
        self.dead_days = self.cfg["confidence"]["dead_days"]
        self.drift_thr = self.cfg["drift"]["deviation_threshold"]

    # -- raw state -------------------------------------------------------
    def raw_state(self, f: float | None, prev: str | None = None) -> str:
        """Hysteretic raw state from the core open-water fraction."""
        if f is None:
            return "NO_DATA"
        # hysteresis: enter and exit thresholds differ, and the previous state
        # decides which side of the band we are on
        if prev == "OPEN_WATER_DOMINANT":
            if f >= self.ow_exit:
                return "OPEN_WATER_DOMINANT"
        else:
            if f >= self.ow_enter:
                return "OPEN_WATER_DOMINANT"
        if prev == "COVERED":
            if f <= self.cv_exit:
                return "COVERED"
        else:
            if f <= self.cv_enter:
                return "COVERED"
        return "MIXED"

    # -- suppression -----------------------------------------------------
    def suppressions(self, o: Observation) -> list[str]:
        cfg = {s["id"]: s for s in self.cfg["suppression"]}
        out = []
        c = self.cfg["confidence"]
        if o.art_glint_risk:
            out.append("S-01")
        if o.art_turbid_risk:
            out.append("S-02")
        if o.art_bright_risk:
            out.append("S-04")
        if o.scl_obscured is not None and o.scl_obscured > c["scl_obscured_max"]:
            out.append("S-05")
        if o.n_clear_px is not None and o.n_clear_px < c["min_clear_pixels_lake"]:
            out.append("S-05")
        return [s for s in out if s in cfg]

    # -- confidence ------------------------------------------------------
    def confidence(self, o: Observation) -> tuple[str, float]:
        c = self.cfg["confidence"]
        w = c["weights"]
        px = 1.0
        if o.n_clear_px is not None:
            px = min(1.0, o.n_clear_px / max(c["min_clear_pixels_lake"], 1))
        obsc = 1.0
        if o.scl_obscured is not None:
            obsc = max(0.0, 1.0 - o.scl_obscured / max(c["scl_obscured_max"], 1e-6))
        art = 0.0 if (o.art_glint_risk or o.art_bright_risk or o.art_turbid_risk) else 1.0
        margin = 1.0
        if o.core_open_water_frac is not None:
            d = min(abs(o.core_open_water_frac - self.ow_enter),
                    abs(o.core_open_water_frac - self.cv_enter))
            margin = min(1.0, d / self.cfg["state_thresholds"]["hysteresis_margin"])
        score = w["pixels"] * px + w["obscured"] * obsc + w["artifact"] * art \
            + w["margin"] * margin
        lab = ("high" if score >= c["thresholds"]["high"]
               else "medium" if score >= c["thresholds"]["medium"] else "low")
        # The weighted sum alone can never demote a value sitting ON a decision
        # threshold: the other terms are all 1.0 and the margin carries only a
        # small weight, so the score stays above the "high" cut.  A unit test
        # caught this.  A state call within one hysteresis margin of a threshold
        # is ambiguous by construction, so it is capped rather than allowed to
        # report "high".
        if o.core_open_water_frac is not None:
            h = self.cfg["state_thresholds"]["hysteresis_margin"]
            dist = min(abs(o.core_open_water_frac - self.ow_enter),
                       abs(o.core_open_water_frac - self.cv_enter))
            if dist < 0.5 * h:
                lab = "low"
            elif dist < h and lab == "high":
                lab = "medium"
        return lab, float(score)

    def usable(self, o: Observation) -> bool:
        """Can this observation support a state call at all?"""
        return (o.core_open_water_frac is not None
                and o.n_clear_px is not None
                and o.n_clear_px >= self.cfg["confidence"]["min_clear_pixels_lake"]
                and (o.scl_obscured is None
                     or o.scl_obscured <= self.cfg["confidence"]["scl_obscured_max"]))

    # -- season policy ---------------------------------------------------
    def season_policy(self, season: str) -> str:
        """'full' | 'transition_only' | 'silent'.

        The baseline window is Oct-Feb.  Nothing outside it is calibrated, and the
        measured consequence is large: against a winter-only bank, summer and
        monsoon scenes reach drift 0.882 versus a baseline-season maximum of
        0.597, so DEVIATION would fire almost continuously.  Suppressing alerts
        out of season is therefore a calibration decision, not a claim that
        nothing happens out of season.
        """
        return {"baseline": "full", "summer": "transition_only",
                "monsoon": "silent"}.get(str(season).lower(), "transition_only")

    # -- the run ---------------------------------------------------------
    def run(self, obs: Iterable[Observation], initial_state: str | None = None,
            initial_date: _date | None = None,
            run_dates: list[_date] | None = None) -> dict:
        """Replay observations, then evaluate silence on the calendar.

        `run_dates` are the dates the system actually wakes up.  When omitted the
        schedule defaults to daily across the observation span, which is what a
        live deployment does; passing a coarser schedule models a coarser cron.
        """
        obs = sorted(obs, key=lambda x: x.date)
        state = initial_state or "UNCERTAIN"
        alerts: list[Alert] = []
        trace: list[dict] = []
        candidate, cand_obs, cand_first = None, [], None
        prev_accepted_date = initial_date
        last_usable_date = initial_date
        last_reject_reason = ""

        for o in obs:
            conf, conf_score = self.confidence(o)
            supp = self.suppressions(o)
            ok = self.usable(o)

            if not ok:
                last_reject_reason = ("too few clear pixels" if (o.n_clear_px or 0)
                                      < self.cfg["confidence"]["min_clear_pixels_lake"]
                                      else "obscured / missing")
                trace.append({"date": o.date.isoformat(), "usable": False,
                              "state": state, "confidence": conf,
                              "suppressed_by": supp,
                              "reason": last_reject_reason})
                continue

            last_usable_date = o.date
            raw = self.raw_state(o.core_open_water_frac, prev=state)

            # --- persistence -------------------------------------------
            if raw == state:
                candidate, cand_obs, cand_first = None, [], None
                n_support, dwell = 0, 0.0
            else:
                if raw != candidate:
                    candidate, cand_obs, cand_first = raw, [], o.date
                cand_obs.append(o)
                n_support = len(cand_obs)
                dwell = (o.date - cand_first).days
                if (n_support >= self.profile["n_consecutive"]
                        and dwell >= self.profile["min_dwell_days"]
                        and not supp):
                    # ACCEPT the transition
                    from_state = state
                    prior_season = o.season
                    state = raw
                    sev = self._transition_severity(from_state, raw)
                    policy = self.season_policy(prior_season)
                    if policy == "silent":
                        sev = "NO_ALERT"
                    elif policy == "transition_only" and sev != "NO_ALERT":
                        sev = "WATCH"      # uncalibrated season -> capped
                    if sev != "NO_ALERT":
                        alerts.append(Alert(
                            rule_id="R-10" if sev == "CRITICAL" else "R-11",
                            severity=sev, date=o.date,
                            message=(f"state {from_state} -> {raw} sustained over "
                                     f"{n_support} observations spanning {dwell} d"),
                            evidence={"from_state": from_state, "to_state": raw,
                                      "frac_after": o.core_open_water_frac,
                                      "frac_interval": o.frac_interval,
                                      "n_observations": n_support,
                                      "days_spanned": dwell,
                                      "drift_at_transition": o.drift_mean,
                                      "drift_threshold": self.drift_thr},
                            confidence=conf, suppressed_by=supp))
                    candidate, cand_obs, cand_first = None, [], None
                    prev_accepted_date = o.date

            # --- drift deviation (unexplained change) -----------------
            if (o.drift_mean is not None and o.drift_mean > self.drift_thr
                    and raw == state and not supp
                    and self.season_policy(o.season) == "full"):
                sev = "WATCH"
                if conf == "low":
                    sev = "NO_ALERT"
                alerts.append(Alert(
                    rule_id="R-12", severity=sev, date=o.date,
                    message=("embedding drift above the change threshold while the "
                             "absolute state is unchanged: unexplained change"),
                    evidence={"drift_mean": o.drift_mean,
                              "threshold": self.drift_thr,
                              "threshold_band": self.cfg["drift"]
                              ["deviation_threshold_uncertainty"],
                              "state": state, "satellite": o.satellite,
                              "processing_baseline": o.processing_baseline},
                    confidence=conf, suppressed_by=supp))

            trace.append({"date": o.date.isoformat(), "usable": True,
                          "state": state, "raw_state": raw,
                          "pending": candidate, "n_support": n_support,
                          "dwell": dwell, "confidence": conf,
                          "confidence_score": round(conf_score, 3),
                          "suppressed_by": supp,
                          "frac": o.core_open_water_frac,
                          "drift": o.drift_mean,
                          "season": o.season,
                          "season_policy": self.season_policy(o.season)})

        # --- silence is not safety --------------------------------------
        # CONFORMANCE FIX (Phase 11, dated deviation D-11-1): the frozen spec
        # says STALE fires on "> 45 d since the last usable observation" and the
        # rule's only input is `last_usable_date` -- a condition on elapsed TIME,
        # not on the arrival of data.  The previous implementation evaluated this
        # once, after the loop, against the final gap only, so a gap in the
        # MIDDLE of a series raised nothing and a scheduled run with no new scene
        # never ran the check at all.
        #
        # It is now evaluated at every scheduled run date against the last usable
        # observation, and emits on each threshold crossing.
        alerts.extend(silence_alerts(
            self, [o.date for o in sorted(obs, key=lambda x: x.date)
                   if self.usable(o)],
            run_dates=run_dates,
            end_date=(obs[-1].date if obs else None),
            last_reject_reason=last_reject_reason))
        return {"state": state, "alerts": [a.to_dict() for a in alerts],
                "trace": trace, "profile": self.profile_name}

    def _transition_severity(self, a: str, b: str) -> str:
        wa, wb = WETNESS.get(a, 0), WETNESS.get(b, 0)
        if wa == 0 or wb == 0:
            return "NO_ALERT"
        if wb < wa:
            return "CRITICAL"        # drying = RELAPSE
        if wb > wa:
            return "WARNING"         # wetting = RECOVERY
        return "NO_ALERT"


def downgrade(sev: str, levels: int = 1) -> str:
    """Low confidence downgrades severity; it never drops the observation."""
    if sev in ("NO_ALERT", "NO_DATA"):
        return sev
    i = max(0, SEV_ORDER.index(sev) - max(levels, 0))
    return SEV_ORDER[i]