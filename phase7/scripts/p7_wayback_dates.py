"""Phase 7 — historical reference-imagery dates from Esri World Imagery Wayback.

Supersedes the conclusion in `p7_reference_ceiling.py`.  That script queried the
LIVE World Imagery service, which by design returns only the current mosaic, so
finding one date was exactly what it should have found.  Wayback keeps every past
release of the basemap, and each release exposes a metadata layer carrying the
CAPTURE date, resolution and provider of the image at a location.

Three things forced the shape of this script:

1. The metadata services are SLOW — measured 1.2 s to 20.8 s for the same kind of
   request, and some historical releases never answer at all.  A sequential sweep
   of all 167 releases x 5 layers is 3-6 hours, so requests run concurrently and
   the release list is SAMPLED.
2. Because of the sampling, the distinct-capture-date count is a **LOWER BOUND**,
   and is labelled as one everywhere it is reported.
3. Release dates are publication dates, NOT capture dates.  Only SRC_DATE is used.

Reporting rules, per review
    * a "reference cluster" is one distinct capture date.  Sentinel-2 dates that
      share a reference image are ONE cluster, not independent blocks.
    * gaps counted at 14, 30 and 60 days: floating mats move in weeks, so 60 days
      is the weak tier, not the headline tier.

Outputs: data/wayback_capture_dates.csv, data/wayback_reference_table.csv,
         data/wayback_summary.json
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "phase7" / "data"
DATA.mkdir(parents=True, exist_ok=True)

BBOX = {"xmin": 77.632, "ymin": 12.905, "xmax": 77.722, "ymax": 12.978,
        "spatialReference": {"wkid": 4326}}
CONFIG = ("https://s3-us-west-2.amazonaws.com/config.maptiles.arcgis.com/"
          "waybackconfig.json")
LAYERS = [4, 5, 6, 7, 8]        # 30cm, 60cm, 1.2m, 2.4m, 4.8m — all finer than
                                # a 10 m Sentinel-2 pixel.  9.6 m+ excluded.
MIN_RES_M = 5.0
TIMEOUT = 30
MAX_WORKERS = 6
SAMPLE_PER_HALF = 1             # latest N releases per half-year
GAPS = [14, 30, 60]
REGIMES = {"2017-2019": ("2017-01-01", "2019-12-31"),
           "2020-2024": ("2020-01-01", "2024-12-31"),
           "2025-2026": ("2025-01-01", "2026-12-31")}


def query(base: str, layer: int):
    params = urllib.parse.urlencode({
        "geometry": json.dumps(BBOX), "geometryType": "esriGeometryEnvelope",
        "spatialRel": "esriSpatialRelIntersects", "where": "1=1",
        "returnGeometry": "false", "outFields": "*", "f": "json"})
    req = urllib.request.Request(f"{base}/{layer}/query?{params}",
                                 headers={"User-Agent": "LakeWatch/phase7"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def main() -> int:
    print("=== 1. Wayback release list ===", flush=True)
    req = urllib.request.Request(CONFIG, headers={"User-Agent": "LakeWatch/phase7"})
    with urllib.request.urlopen(req, timeout=90) as r:
        cfg = json.loads(r.read().decode())
    rel = [{"release": int(k),
            "published": v.get("itemTitle", "").split("Wayback ")[-1].rstrip(")"),
            "metadata_url": v.get("metadataLayerUrl", "")}
           for k, v in cfg.items()]
    rel = pd.DataFrame(rel).sort_values("published")
    rel = rel[rel.published >= "2016-01-01"].reset_index(drop=True)
    rel["yq"] = (pd.to_datetime(rel.published).dt.year.astype(str) + "H"
                 + ((pd.to_datetime(rel.published).dt.month > 6)
                    .astype(int) + 1).astype(str))
    # the LATEST releases in a quarter are the ones most likely to carry newer
    # imagery, so the sample takes those rather than the first of the quarter
    smp = (rel.groupby("yq").tail(SAMPLE_PER_HALF)
           .sort_values("published").reset_index(drop=True))
    print(f"  {len(cfg)} releases total, {len(rel)} published 2016+ "
          f"({rel.published.min()} .. {rel.published.max()})", flush=True)
    print(f"  SAMPLED {len(smp)} releases (latest {SAMPLE_PER_HALF} per "
          f"half-year) x {len(LAYERS)} layers = {len(smp)*len(LAYERS)} requests",
          flush=True)

    print("\n=== 2. concurrent query ===", flush=True)
    t0 = time.time()
    rows, errs = [], []
    tasks = [(int(r.release), r.published, L, r.metadata_url)
             for r in smp.itertuples() for L in LAYERS]
    done = 0
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        fut = {ex.submit(query, t[3], t[2]): t for t in tasks}
        for f in as_completed(fut):
            t = fut[f]
            done += 1
            try:
                d = f.result()
            except Exception as e:                                # noqa: BLE001
                errs.append({"release": t[0], "layer": t[2],
                             "error": f"{type(e).__name__}: {str(e)[:70]}"})
                d = None
            if d is not None:
                if "error" in d:
                    errs.append({"release": t[0], "layer": t[2],
                                 "error": str(d["error"].get("message"))[:70]})
                else:
                    for feat in d.get("features", []):
                        a = feat["attributes"]
                        if not a.get("SRC_DATE"):
                            continue
                        rows.append({"release": t[0], "published": t[1],
                                     "layer": t[2], "src_date": int(a["SRC_DATE"]),
                                     "src_res_m": a.get("SRC_RES"),
                                     "src_acc_m": a.get("SRC_ACC"),
                                     "sensor": a.get("SRC_DESC"),
                                     "provider": a.get("NICE_NAME")})
            if done % 25 == 0:
                print(f"    {done}/{len(tasks)}  ({time.time()-t0:.0f}s, "
                      f"{len(rows)} records, {len(errs)} errors)", flush=True)
                pd.DataFrame(rows).to_json(
                    DATA / "wayback_partial.json", orient="records")

    print(f"  finished in {time.time()-t0:.0f}s: {len(rows)} records, "
          f"{len(errs)} failed of {len(tasks)}", flush=True)
    if errs:
        from collections import Counter
        print(f"  error kinds: "
              f"{dict(Counter(e['error'][:38] for e in errs).most_common(4))}",
              flush=True)
    if not len(rows):
        print("  NO RECORDS — cannot answer the ceiling question from here")
        return 1

    df = pd.DataFrame(rows)
    df["capture"] = pd.to_datetime(df.src_date.astype(str), format="%Y%m%d",
                                   errors="coerce")
    df = df[df.capture.notna()]
    keep = df[df.src_res_m.notna() & (df.src_res_m <= MIN_RES_M)]
    cl = (keep.groupby(["capture", "src_res_m", "sensor", "provider"])
          .agg(n_releases=("release", "nunique")).reset_index()
          .sort_values("capture"))
    # written to the run-id directory below, never to a fixed cited path
    print(f"\n=== 3. distinct CAPTURE dates at <= {MIN_RES_M} m "
          f"(LOWER BOUND — sampled releases) ===")
    print(cl.to_string(index=False), flush=True)
    cap = sorted(keep.capture.unique())
    n17 = sum(1 for c in cap if c >= pd.Timestamp("2017-01-01"))
    print(f"\n  {len(cap)} distinct capture date(s); {n17} are 2017+")

    obs = pd.read_csv(ROOT / "phase3" / "data" / "observation_table.csv",
                      usecols=["date"]).drop_duplicates()
    obs["dt"] = pd.to_datetime(obs.date)
    out = []
    for name, (a, b) in REGIMES.items():
        sel = obs[(obs.dt >= pd.Timestamp(a)) & (obs.dt <= pd.Timestamp(b))]
        rec = {"regime": name, "s2_dates": int(sel.dt.nunique())}
        for g in GAPS:
            m, clus = set(), set()
            for cd in cap:
                hit = sel.loc[(sel.dt - cd).abs().dt.days <= g, "dt"]
                if len(hit):
                    m |= set(hit.unique())
                    clus.add(cd)
            rec[f"s2_dates_within_{g}d"] = len(m)
            rec[f"reference_clusters_{g}d"] = len(clus)
        out.append(rec)
    T = pd.DataFrame(out)
    print("\n=== 4. Sentinel-2 dates with reference imagery, by gap ===")
    print("    reference_clusters = distinct capture dates = the block proxy")
    print(T.to_string(index=False), flush=True)

    print("\n=== 5. terms of use (recorded, not interpreted) ===")
    tou = {}
    try:
        rr = urllib.request.Request(
            "https://www.arcgis.com/sharing/rest/content/items/"
            "c98ec6ff1b26457db28dfa9ca27f144a?f=json",
            headers={"User-Agent": "LakeWatch/phase7"})
        with urllib.request.urlopen(rr, timeout=40) as r:
            it = json.loads(r.read().decode())
        tou = {"title": it.get("title"),
               "licenseInfo": (it.get("licenseInfo") or "")[:300],
               "accessInformation": it.get("accessInformation")}
        print(f"  {tou['licenseInfo'][:200]}")
    except Exception as e:                                        # noqa: BLE001
        tou = {"error": str(e)}
        print(f"  lookup failed: {e}")

    run_id = pd.Timestamp.now("UTC").strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "run_id": run_id,
        "queried_utc": pd.Timestamp.now("UTC").isoformat(),
        "releases_total": len(cfg), "releases_2016plus": int(len(rel)),
        "releases_sampled": int(len(smp)),
        "sample_rule": f"latest {SAMPLE_PER_HALF} release per half-year, 2016+",
        "IS_A_LOWER_BOUND": True,
        "layers": LAYERS, "min_reference_res_m": MIN_RES_M,
        "requests": len(tasks), "failed_requests": len(errs),
        "error_sample": errs[:8],
        "n_records": int(len(df)),
        "distinct_capture_dates": [str(pd.Timestamp(c).date()) for c in cap],
        "n_distinct_capture_dates": len(cap),
        "capture_dates_table": cl.astype(str).to_dict("records"),
        "reference_table": T.to_dict("records"),
        "terms_of_use": tou,
    }
    # P2 ROOT CAUSE: this script used to overwrite paths a document already cited
    # (Amendment 1 cited wayback_summary.json, then a later, larger sweep rewrote
    # it underneath the citation).  Outputs now go to a RUN-ID directory, carry a
    # finished marker, and a `latest` pointer names the run -- so a re-run cannot
    # silently replace cited evidence.
    import hashlib
    run_id = payload["run_id"]
    outdir = DATA / "wayback_runs" / run_id
    outdir.mkdir(parents=True, exist_ok=True)
    summary_path = outdir / "wayback_summary.json"
    summary_path.write_text(json.dumps(payload, indent=1, default=str),
                            encoding="utf-8")
    cl.to_csv(outdir / "wayback_capture_dates.csv", index=False)
    T.to_csv(outdir / "wayback_reference_table.csv", index=False)
    digest = hashlib.sha256(summary_path.read_bytes()).hexdigest()
    (outdir / "wayback_summary.json.done").write_text(json.dumps({
        "run_id": run_id, "sha256": digest,
        "finished_utc": pd.Timestamp.now("UTC").isoformat()}, indent=1))
    (DATA / "wayback_latest.json").write_text(json.dumps({
        "run_id": run_id,
        "summary": str(summary_path.relative_to(ROOT)),
        "sha256": digest,
        "note": "Run-ID outputs. A citing document must reference this path and "
                "hash, not a fixed filename that a later run can overwrite."},
        indent=1))
    print(f"\nsaved -> {summary_path}  sha256 {digest[:16]}", flush=True)
    print(f"pointer -> {DATA/'wayback_latest.json'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
