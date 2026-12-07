"""Phase 9 Task 8 — five ILLUSTRATIVE sample alerts, the HTML report and the
review questions.

All five are drawn from the BASELINE-FITTING period and are marked
"ILLUSTRATIVE REPLAY, NOT VALIDATION" in the payload, in the HTML and in the file
names.  The held-out period is not touched and no dated Phase 0 event is used.
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase9"))
sys.path.insert(0, str(ROOT / "phase8"))
import runner                                                  # noqa: E402

OUT = ROOT / "phase9" / "out"

# one of each requested kind; every date is inside the baseline-fitting period
SAMPLES = [
    ("NO_ALERT", "2021-02-02", "a quiet winter date: nothing unusual"),
    ("WATCH", "2019-02-18", "decision R-12: the change signal is high while the "
                            "measured state is unchanged — an unexplained change"),
    ("RECOVERY", "2022-10-25", "decision R-11: the lake moved from covered to "
                               "mostly open water and stayed there"),
    ("NO_DATA", "2021-08-15", "a monsoon date with no usable Sentinel-2 "
                              "observation — the system must say so"),
    ("PENDING", "2020-01-29", "the open-water fraction sits on the decision "
                              "threshold, so confidence is low and the alert is "
                              "held rather than sent"),
]

REVIEW_QUESTIONS = [
    "What would you do with this alert, and who would you tell?",
    "Does 'mostly covered by vegetation-like material' mean what you would call "
    "it, or would you use a different phrase?",
    "What is missing that you would need before acting?",
    "Which panel or number is confusing, and what would make it clear?",
    "How quickly would this have to reach you to be useful, and in what form?",
]


def main() -> int:
    made = []
    for kind, date, why in SAMPLES:
        r = runner.run_once(date, dry_run=True, illustrative=True, out_root=OUT)
        p = r.get("payload")
        if p is None:
            print(f"  {kind}: no payload")
            continue
        p["illustrative_label"] = "ILLUSTRATIVE REPLAY, NOT VALIDATION"
        # re-validate AFTER the marker is added: a payload written to disk must
        # always satisfy the schema, and the marker was added post-validation
        from payloads import validate as _validate
        _validate(p)
        fp = OUT / "lake" / p["alert_id"] / "payload.json"
        fp.write_text(json.dumps(p, indent=1))
        made.append({"kind": kind, "date": date, "why": why,
                     "alert_id": p["alert_id"], "severity": p["severity"],
                     "status": p["status"], "summary": p["summary"],
                     "payload": str(fp.relative_to(OUT)),
                     "quicklook": p["links"].get("quicklook_true_colour", ""),
                     "confidence": p["confidence"]})
        print(f"  {kind:9s} {date}  severity={p['severity']:<9} "
              f"status={p['status']:<9} conf={p['confidence']}")

    (ROOT / "phase9" / "data" / "samples.json").write_text(json.dumps(
        {"illustrative": True, "label": "ILLUSTRATIVE REPLAY, NOT VALIDATION",
         "samples": made, "review_questions": REVIEW_QUESTIONS}, indent=1))
    _write_html(made)
    print(f"\nwrote {len(made)} samples + out/index.html")
    return 0


def _write_html(made: list[dict]) -> None:
    css = """
:root{--ink:#1b1b1b;--muted:#555;--bg:#fff;--line:#ddd;--crit:#b3261e;
--warn:#8a5a00;--watch:#1f5fa8;--ok:#1e6b3a;--pend:#6b4fa0}
*{box-sizing:border-box}body{margin:0;padding:16px;max-width:980px;
margin:0 auto;font:16px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;
color:var(--ink);background:var(--bg)}
h1{font-size:1.35rem;margin:.2em 0}h2{font-size:1.1rem;margin-top:1.4em}
.banner{background:#fff3cd;border:2px solid #c99700;padding:10px 12px;
border-radius:6px;font-weight:600;margin:12px 0}
.card{border:1px solid var(--line);border-radius:8px;padding:14px;margin:14px 0}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;color:#fff;
font-size:.8rem;font-weight:700;margin-right:6px}
.CRITICAL{background:var(--crit)}.WARNING{background:var(--warn)}
.WATCH{background:var(--watch)}.NO_ALERT{background:var(--ok)}
.NO_DATA{background:var(--muted)}.PENDING{background:var(--pend)}
pre.sum{background:#f6f8fa;border:1px solid var(--line);border-radius:6px;
padding:10px;white-space:pre-wrap;font-family:inherit;font-size:.95rem}
img{max-width:100%;height:auto;border:1px solid var(--line);border-radius:6px}
table{border-collapse:collapse;width:100%;font-size:.92rem}
td,th{border-bottom:1px solid var(--line);padding:6px;text-align:left;
vertical-align:top}
.muted{color:var(--muted);font-size:.9rem}
ul{padding-left:1.2em}
"""
    esc = html.escape
    parts = [f"<!doctype html><html lang=en><head><meta charset=utf-8>"
             f"<meta name=viewport content='width=device-width,initial-scale=1'>"
             f"<title>LakeWatch — illustrative alerts</title><style>{css}</style>"
             f"</head><body>",
             "<h1>LakeWatch — Bellandur alert samples</h1>",
             "<div class='banner'>ILLUSTRATIVE REPLAY, NOT VALIDATION. "
             "These are past dates replayed to show what an alert looks like. "
             "They are not a test of the system and were not scored against "
             "ground truth.</div>",
             "<p class='muted'>Every image is Sentinel-2 (Copernicus). No "
             "proprietary imagery is used. Fractions are index-derived and "
             "uncalibrated.</p>"]
    for s in made:
        parts.append("<div class='card'>")
        parts.append(f"<span class='badge {esc(s['severity'])}'>"
                     f"{esc(s['severity'])}</span>"
                     f"<span class='badge {esc(s['status'])}'>"
                     f"{esc(s['status'])}</span>"
                     f"<b>{esc(s['date'])}</b>")
        parts.append(f"<h2>{esc(s['kind'])}</h2>")
        parts.append(f"<pre class='sum'>{esc(s['summary'])}</pre>")
        parts.append(f"<p class='muted'>Why this sample: {esc(s['why'])}. "
                     f"Confidence: {esc(s['confidence'])}.</p>")
        if s["quicklook"] and (OUT / "lake" / s["alert_id"] / "quicklook"
                               / "true_colour.png").exists():
            parts.append(f"<img alt='Sentinel-2 true and false colour with the "
                         f"flagged 160 m squares outlined' "
                         f"src='lake/{esc(s["alert_id"])}/quicklook/"
                         f"true_colour.png'>")
        parts.append("<p class='muted'>What this system cannot see: cloud and "
                     "haze; channels narrower than about 160 m; plants below the "
                     "water surface; and the cause of any change.</p>")
        parts.append("</div>")
    parts.append("<h2>Questions for a lake official</h2><ol>")
    parts.extend(f"<li>{esc(q)}</li>" for q in REVIEW_QUESTIONS)
    parts.append("</ol></body></html>")
    (OUT / "index.html").write_text("\n".join(parts), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())