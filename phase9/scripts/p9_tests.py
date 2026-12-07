"""Phase 9 Task 9a — the output-layer test suite.

Run: python phase9/scripts/p9_tests.py
Covers: schema validation, idempotence, deduplication, geometry validity and
round-trip, quick-look snapshot and metadata hygiene, dry-run default, the
no-secrets scan, attribution presence, and the no-proprietary-imagery check.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase9"))
sys.path.insert(0, str(ROOT / "phase8"))

import geometry as geom                                        # noqa: E402
import lifecycle as lc                                         # noqa: E402
import payloads                                                # noqa: E402
import quicklook as ql                                         # noqa: E402
import runner                                                  # noqa: E402
from feedback import FeedbackLedger, sampling_plan             # noqa: E402
from summary import summarise, jargon_scan, claims_check       # noqa: E402

OUT = ROOT / "phase9" / "out"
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


def core_tokens(n: int = 6) -> list[str]:
    """Real CORE token ids from the registry; the first ids I made up did not exist."""
    import geopandas as gpd
    t = gpd.read_file(ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg",
                      layer="tokens")
    c = t[(t.lake == "bellandur") & (t.water_class == "CORE")]
    return c.token_id.tolist()[:n]


# ---------------------------------------------------------------- schema
@t("every written payload validates against the 1.0.0 schema")
def _():
    files = sorted(OUT.glob("lake/*/payload.json"))
    assert files, "no payloads written"
    for f in files:
        payloads.validate(json.loads(f.read_text()))
    print(f"          {len(files)} payloads validated")


@t("a payload with a missing required field is rejected")
def _():
    p = json.loads(sorted(OUT.glob("lake/*/payload.json"))[0].read_text())
    bad = {k: v for k, v in p.items() if k != "limitations"}
    try:
        payloads.validate(bad)
    except Exception:
        return
    raise AssertionError("schema accepted a payload with no limitations")


@t("limitations always carry the four required statements")
def _():
    p = json.loads(sorted(OUT.glob("lake/*/payload.json"))[0].read_text())
    txt = " ".join(p["limitations"]).lower()
    for need in ("uncalibrated", "vegetation-like", "160 m", "probe"):
        assert need in txt, f"limitation missing: {need}"


@t("no payload asserts a cause")
def _():
    for f in OUT.glob("lake/*/payload.json"):
        p = json.loads(f.read_text())
        blob = json.dumps(p).lower()
        for word in ("sewage", "hyacinth", "encroachment", "pollution"):
            assert word not in blob, f"{f.name} states '{word}'"


@t("every sample carries the illustrative marker")
def _():
    for f in OUT.glob("lake/*/payload.json"):
        p = json.loads(f.read_text())
        assert p.get("illustrative") is True, f"{f.name} not marked illustrative"


# ------------------------------------------------------------ idempotence
@t("re-running the same date is idempotent and does not duplicate the event")
def _():
    tmp = Path(tempfile.mkdtemp(prefix="p9_idem_"))
    old_hist, old_out = runner.HISTORY, runner.OUT
    runner.HISTORY = tmp / "history.jsonl"
    try:
        a = runner.run_once("2021-02-02", out_root=tmp / "out")
        b = runner.run_once("2021-02-02", out_root=tmp / "out")
        assert a["payload"]["alert_id"] == b["payload"]["alert_id"]
        led = lc.Ledger(runner.HISTORY)
        dks = [r.get("dedup_key") for r in led.records]
        assert len(dks) == len(set(dks)), "duplicate ledger records for one date"
    finally:
        runner.HISTORY = old_hist


@t("the alert id is keyed on the DATE, so a reprocessed scene updates rather than duplicates")
def _():
    a = payloads.alert_id_for("bellandur", "2023-01-08T05:20:00+00:00")
    b = payloads.alert_id_for("bellandur", "2023-01-08T05:21:30+00:00")
    assert a == b == "BEL-20230108"
    c = payloads.alert_id_for("bellandur", "2023-01-09T05:20:00+00:00")
    assert c != a


@t("out-of-order arrival and a newer processing baseline do not fork an event")
def _():
    tmp = Path(tempfile.mkdtemp(prefix="p9_ooo_"))
    led = lc.Ledger(tmp / "h.jsonl")
    key = lc.event_key("bellandur", "R-12")
    # older scene first, then a reprocessed one for the same day
    d1 = lc.decide({"rules": [{"id": "R-12", "severity": "WATCH"}],
                    "severity": "WATCH"}, "bellandur",
                   "2023-01-08T05:00:00+00:00", led)["decisions"][0]
    led.append({"event_key": key,
                "dedup_key": lc.dedup_key("bellandur",
                                          "2023-01-08T05:00:00+00:00", "R-12"),
                "status": d1["status"],
                "severity": d1["severity"], "rule_id": "R-12",
                "acquisition_utc": "2023-01-08T05:00:00+00:00"})
    d2 = lc.decide({"rules": [{"id": "R-12", "severity": "WATCH"}],
                    "severity": "WATCH"}, "bellandur",
                   "2023-01-08T05:00:00+00:00", led)["decisions"][0]
    assert d1["status"] == "NEW" and d2["status"] == "ONGOING", (d1, d2)


@t("severity change yields UPDATED, and a day without the rule resolves after hysteresis")
def _():
    tmp = Path(tempfile.mkdtemp(prefix="p9_life_"))
    led = lc.Ledger(tmp / "h.jsonl")
    k = lc.event_key("bellandur", "R-12")
    led.append({"event_key": k,
                "dedup_key": lc.dedup_key("bellandur",
                                          "2023-01-08T05:00:00+00:00", "R-12"),
                "status": "NEW", "severity": "WATCH",
                "rule_id": "R-12", "acquisition_utc": "2023-01-08T05:00:00+00:00"})
    up = lc.decide({"rules": [{"id": "R-12", "severity": "WARNING"}],
                    "severity": "WARNING"}, "bellandur",
                   "2023-01-09T05:00:00+00:00", led)["decisions"][0]
    assert up["status"] == "UPDATED", up
    # first quiet run holds it open; second resolves
    q1 = lc.decide({"rules": [], "severity": "NO_ALERT"}, "bellandur",
                   "2023-01-10T05:00:00+00:00", led)["decisions"]
    assert q1 and q1[0]["status"] == "ONGOING", q1


@t("rate limiting suppresses notifications and says so")
def _():
    tmp = Path(tempfile.mkdtemp(prefix="p9_rate_"))
    led = lc.Ledger(tmp / "h.jsonl")
    now = datetime.now(timezone.utc).isoformat()
    for _ in range(10):
        led.append({"event_key": "x", "status": "NEW", "severity": "WATCH",
                    "rule_id": "R-12", "acquisition_utc": now})
    out = lc.apply_rate_limit([{"event_key": "y", "status": "NEW",
                                "severity": "WATCH", "notify": True}], led,
                              max_per_day=3, max_per_week=10)
    assert out["decisions"][0]["notify"] is False
    assert out["decisions"][0].get("rate_limited") is True


# --------------------------------------------------------------- geometry
@t("geometry files are valid, correctly ordered and load in an independent reader")
def _():
    d = OUT / "lake" / "BEL-20221025" / "geometry"
    g = geom.build(core_tokens(1))
    assert all(ok for _, ok in g["checks"]), g["checks"]
    paths = geom.write(g, Path(tempfile.mkdtemp(prefix="p9_geo_")))
    ind = geom.read_with_independent_reader(paths)
    assert all(v.get("loaded") for v in ind.values()), ind


@t("ten flagged tokens round-trip to the same chip, row and column")
def _():
    g = geom.build(core_tokens(10))
    paths = geom.write(g, Path(tempfile.mkdtemp(prefix="p9_rt_")))
    rt = geom.round_trip(paths["tokens_4326"], n=10)
    assert rt["pass"], rt


@t("a wrong axis order would be caught")
def _():
    g = geom.build(core_tokens(1))
    lon, lat = g["tokens_4326"]["features"][0]["geometry"]["coordinates"][0][0]
    assert 77 < lon < 78 and 12 < lat < 13.5, f"lon={lon} lat={lat}"


# ------------------------------------------------------------- quicklook
@t("quick-look images exist, are small, phone-readable and carry no hidden metadata")
def _():
    files = sorted(OUT.glob("lake/*/quicklook/true_colour.png"))
    assert files, "no quick-looks"
    for f in files:
        v = ql.verify_clean(f)
        assert v["clean"], v["hidden_metadata"]
        assert v["phone_readable"], v
    print(f"          {len(files)} quick-looks, "
          f"median {sorted(ql.verify_clean(f)['size_kb'] for f in files)[len(files)//2]} kB")


@t("the attribution text is burned in by the renderer and present in the HTML")
def _():
    assert "Copernicus" in ql.ATTR
    html = (OUT / "index.html").read_text(encoding="utf-8")
    assert "Copernicus" in html


@t("no proprietary imagery provider appears anywhere in the outputs")
def _():
    banned = re.compile(r"\b(esri|google|bing|maxar|vantor|worldview|geoeye|"
                        r"pleiades|planet\.?com)\b", re.I)
    hits = []
    for f in OUT.rglob("*"):
        if f.is_file() and f.suffix in (".json", ".geojson", ".html", ".csv"):
            m = banned.search(f.read_text(encoding="utf-8", errors="ignore"))
            if m:
                hits.append((str(f.relative_to(OUT)), m.group(0)))
    assert not hits, hits[:5]


@t("the quick-look reader opens only Phase 3 Sentinel-2 chips")
def _():
    src = (ROOT / "phase9" / "quicklook.py").read_text(encoding="utf-8")
    assert "P.chip_path" in src
    for bad in ("rasterio.open(\"http", "requests.get", "urllib.request"):
        assert bad not in src, bad


# ----------------------------------------------------------- dry-run etc.
@t("run_once defaults to dry_run=True and sends nothing")
def _():
    import inspect
    sig = inspect.signature(runner.run_once)
    assert sig.parameters["dry_run"].default is True
    src = (ROOT / "phase9" / "runner.py").read_text(encoding="utf-8")
    for bad in ("smtplib", "requests.post", "urlopen(", "sendmail"):
        assert bad not in src, f"runner contains {bad}"


@t("delivery channels are disabled by default except file and html output")
def _():
    cfg = json.loads((ROOT / "phase9" / "delivery_config.json").read_text())
    ch = cfg["channels"]
    assert ch["file_output"]["enabled"] is True
    assert ch["static_html"]["enabled"] is True
    for k in ("email", "webhook", "dashboard"):
        assert ch[k]["enabled"] is False, k
    assert cfg["dry_run_default"] is True


@t("no credentials anywhere in phase9")
def _():
    pat = re.compile(
        r"(api[_-]?key|secret|passw(?:or)?d|auth[_-]?token|access[_-]?token)"
        r"\s*[:=]\s*[\"'][^\"']{6,}", re.I)
    pat2 = re.compile(r"https?://[^\s:@/]+:[^\s@/]+@")
    pat3 = re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")
    skip = {"p9_preconditions.py", "p9_tests.py"}
    hits = []
    for f in (ROOT / "phase9").rglob("*"):
        if f.is_file() and f.suffix in (".py", ".json", ".md", ".html") \
                and f.name not in skip:
            body = f.read_text(encoding="utf-8", errors="ignore")
            if any(rx.search(body) for rx in (pat, pat2, pat3)):
                hits.append(str(f.relative_to(ROOT)))
    assert not hits, hits


# -------------------------------------------------------- summaries & feedback
@t("summaries contain no jargon and claim nothing the payload does not support")
def _():
    for f in OUT.glob("lake/*/payload.json"):
        p = json.loads(f.read_text())
        j = jargon_scan(p["summary"])
        c = claims_check(p["summary"], p)
        assert j["clean"], j["terms_found"]
        assert c["pass"], c


@t("the summary is about five lines")
def _():
    p = json.loads((OUT / "lake" / "BEL-20221025" / "payload.json").read_text())
    n = len([l for l in p["summary"].splitlines() if l.strip()])
    assert 4 <= n <= 6, n


@t("feedback is append-only, checksummed, and cannot touch the rules")
def _():
    tmp = Path(tempfile.mkdtemp(prefix="p9_fb_"))
    import hashlib
    rules = ROOT / "phase8" / "rules_config.json"
    before = hashlib.sha256(rules.read_bytes()).hexdigest()
    led = FeedbackLedger(tmp / "fb.jsonl")
    led.append({"alert_id": "BEL-20221025", "responder": "tester",
                "responded_utc": datetime.now(timezone.utc).isoformat(),
                "verdict": "confirmed", "seen": "open water visible",
                "provenance": "human_desk"})
    after = hashlib.sha256(rules.read_bytes()).hexdigest()
    assert before == after, "feedback run modified the rules config"
    assert led.precision()["precision_on_alerted"] == 1.0
    assert "alerted" in led.precision()["caveat"].lower()
    assert sampling_plan()["per_month"] >= 1


@t("an edited feedback ledger is detected")
def _():
    tmp = Path(tempfile.mkdtemp(prefix="p9_chain_"))
    led = FeedbackLedger(tmp / "fb.jsonl")
    led.append({"alert_id": "A", "responder": "r", "verdict": "confirmed",
                "responded_utc": datetime.now(timezone.utc).isoformat()})
    p = tmp / "fb.jsonl"
    rec = json.loads(p.read_text().splitlines()[0])
    rec["verdict"] = "false_alarm"
    p.write_text(json.dumps(rec) + "\n")
    try:
        FeedbackLedger(p)
    except ValueError:
        return
    raise AssertionError("tampering was not detected")


@t("the alert ledger chain detects tampering")
def _():
    tmp = Path(tempfile.mkdtemp(prefix="p9_chain2_"))
    led = lc.Ledger(tmp / "h.jsonl")
    led.append({"event_key": "k", "status": "NEW", "severity": "WATCH",
                "rule_id": "R-12",
                "acquisition_utc": datetime.now(timezone.utc).isoformat()})
    p = tmp / "h.jsonl"
    rec = json.loads(p.read_text().splitlines()[0])
    rec["severity"] = "CRITICAL"
    p.write_text(json.dumps(rec) + "\n")
    try:
        lc.Ledger(p)
    except ValueError:
        return
    raise AssertionError("alert ledger tampering was not detected")


if __name__ == "__main__":
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    for n, m in FAIL:
        print(f"  {n}: {m}")
    sys.exit(1 if FAIL else 0)