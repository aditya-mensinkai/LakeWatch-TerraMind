"""Phase 9 Task 6 — plain-language summaries and the checks that keep them honest.

Task 6b asks for a read-aloud check: the jargon removed, and any claim the
summary makes that the payload does not support.  Both are mechanical here rather
than asserted:

* `jargon_scan` finds specialist terms and reports which were replaced.
* `claims_check` extracts every number from the summary and confirms it appears
  in the payload (within rounding), and flags causal wording, because the payload
  never establishes cause.

The FIRST version of `summarise` said "the water receded and stayed receded" for a
RECOVERY, which is the opposite of what a recovery is, and said "nothing
unusual" for a PENDING observation that had in fact decided nothing.  Wording is
now tied to the direction of the change and to the status, and the samples are
re-read every time the renderer changes.
"""
from __future__ import annotations

import math
import re

# terms a non-specialist should not have to decode, and what replaces them
JARGON = {
    "MNDWI": "water index",
    "NDVI": "vegetation index",
    "FAI": "algae index",
    "SCL": "image quality",
    "drift": "unexplained change signal",
    "embedding": "change signal",
    "token": "160 m square",
    "core": "central water area",
    "permanent-water core": "central water area",
    "hysteresis": "persistence rule",
    "L2A": "surface-reflectance product",
    "BOA": "surface reflectance",
    "CI": "range",
    "p90": "90th percentile",
    "backscatter": "radar return",
}
CAUSAL = re.compile(r"\b(because|due to|caused by|owing to|as a result of|"
                    r"from sewage|from pollution|hyacinth|encroachment)\b", re.I)
STATE_WORDS = {
    "OPEN_WATER_DOMINANT": "mostly open water",
    "MIXED": "a mix of water and vegetation",
    "COVERED": "mostly covered by vegetation-like material",
    "UNCERTAIN": "unclear",
    "NO_DATA": "no usable picture of the lake",
}


def _fmt_pct(x):
    return f"{x * 100:.0f}%"


def summarise(p: dict) -> str:
    """About five lines: what changed, where, how sure, what to check."""
    sev = p["severity"]
    status = p.get("status", "")
    m = p["metrics"]["open_water_fraction"]
    v = m.get("value")
    ci = m.get("uncertainty") or [None, None]
    cmp_state = p["metrics"]["baseline_comparison"]["state"]
    state = STATE_WORDS.get(cmp_state, cmp_state)
    when = p["acquisition"]["local"][:10]

    if sev == "NO_DATA" or v is None:
        return "\n".join([
            f"1. No usable Sentinel-2 picture of the lake on {when}.",
            f"2. The last good picture is {p['data_age_days']:.0f} days old.",
            f"3. Confidence: {p['confidence']}.",
            "4. This does NOT mean the lake is unchanged. It means we cannot see it.",
            "5. Check the pipeline log if this persists.",
        ])

    if status == "PENDING" or (sev == "NO_ALERT" and p["confidence"] == "low"):
        return "\n".join([
            f"1. No confident call for {when}.",
            f"2. About {_fmt_pct(v)} of the central water area reads as open water "
            f"(range {_fmt_pct(ci[0])} to {_fmt_pct(ci[1])}), which sits close to "
            f"the line between states.",
            "3. Confidence: low, so this is held back rather than sent as an alert.",
            "4. Nothing has been decided either way.",
            "5. Suggested: look again at the next clear image.",
        ])

    if sev == "CRITICAL":
        lead = f"1. The open water shrank and stayed shrunk on {when}."
    elif sev == "WARNING":
        lead = f"1. More open water appeared and stayed on {when}."
    elif sev == "WATCH":
        lead = (f"1. An early-stage change was detected on {when}, before the "
                f"amount of open water moved.")
    else:
        lead = f"1. Nothing unusual on {when}."
        if cmp_state == "COVERED":
            lead += (" The lake is normally mostly covered around this time of "
                     "year, so this is its expected state.")

    acts = p.get("recommended_actions") or []
    # On a NO_ALERT nothing changed, so claiming a change happened is a statement
    # the payload does not support.  The second read-aloud review caught this.
    line4 = ("4. Nothing is reported as changed. The cause of any change is not "
             "observed." if sev == "NO_ALERT" else
             "4. What changed is the amount of open water. The cause is not "
             "observed.")
    lines = [
        lead,
        f"2. About {_fmt_pct(v)} of the central water area is open water "
        f"(range {_fmt_pct(ci[0])} to {_fmt_pct(ci[1])}); the lake reads as {state}.",
        f"3. How sure: {p['confidence']}. This comes from satellite images, "
        f"not a boat survey.",
        line4,
    ]
    lines.append(f"5. Suggested: {acts[0]}" if acts else "5. No action suggested.")
    return "\n".join(lines)


def jargon_scan(text: str) -> dict:
    found = {}
    for term, plain in JARGON.items():
        n = len(re.findall(rf"\b{re.escape(term)}\b", text, flags=re.I))
        if n:
            found[term] = {"count": n, "plain": plain}
    return {"terms_found": found, "clean": not found}


def claims_check(summary: str, payload: dict) -> dict:
    """Every number in the summary must be traceable to the payload."""
    nums = re.findall(r"\d+(?:\.\d+)?", summary)
    allowed = {str(l) for l in range(1, 7)}            # line numbers
    allowed |= {str(y) for y in range(2000, 2100)}     # years
    allowed |= {"95", "160", "10"}                     # units stated in limitations
    payload_json = repr(payload)
    unsupported = []
    for n in nums:
        if n in allowed or n in payload_json:
            continue
        try:
            f = float(n)
        except ValueError:
            continue
        if any(_near(c, payload) for c in (f, f / 100.0, f / 1000.0)):
            continue
        unsupported.append(n)
    causal = [m.group(0) for m in CAUSAL.finditer(summary)]
    return {"unsupported_numbers": unsupported,
            "causal_language": causal,
            "pass": not unsupported and not causal}


def _near(x: float, payload: dict, tol: float = 0.011) -> bool:
    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                yield from walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                yield from walk(v)
        elif isinstance(o, (int, float)) and not isinstance(o, bool):
            yield float(o)
    return any(math.isfinite(v) and abs(v - x) <= tol for v in walk(payload))