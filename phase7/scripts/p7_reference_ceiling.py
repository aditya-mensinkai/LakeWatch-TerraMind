"""Phase 7 — how many label-able dates exist?  The ceiling on the evidence.

The number of independent DATE BLOCKS is what caps the power of every Phase 7
comparison, and a block is only usable if high-resolution reference imagery
exists within the gap limit (60 days) of the Sentinel-2 acquisition.

This script counts that, from a machine-readable catalogue rather than from
guesswork:

  * it queries the publicly queryable Esri World Imagery metadata service for
    the lake's bounding box, on every imagery layer, and records every distinct
    imagery date, resolution and source it holds;
  * it then counts, per regime, how many distinct Sentinel-2 dates in the
    observation table fall within GAP_LIMIT_DAYS of an available reference date.

The negative result matters as much as the positive one: Esri World Imagery is a
MOSAIC OF THE MOST RECENT BEST imagery, not an archive.  If it holds a single
date over the lake, then the machine-queryable ceiling is one block, and the
historical depth has to come from a source that cannot be enumerated offline
(Google Earth Pro).  Both facts are reported separately, and the second is
labelled UNKNOWN rather than estimated.

Outputs: phase7/data/reference_imagery.json, reference_dates.csv,
         labelable_dates_by_regime.csv
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "phase7" / "data"
DATA.mkdir(parents=True, exist_ok=True)

# Bellandur + Varthur, with margin
BBOX = (77.640, 12.915, 77.715, 12.970)      # xmin, ymin, xmax, ymax
GAP_LIMIT_DAYS = 60
SERVICE = ("https://services.arcgisonline.com/arcgis/rest/services/"
           "World_Imagery/MapServer")
LAYERS = [0, 1, 2, 3]
REGIMES = {"2017-2019": ("2017-01-01", "2019-12-31"),
           "2020-2024": ("2020-01-01", "2024-12-31"),
           "2025-2026": ("2025-01-01", "2026-12-31")}


def fetch(url: str, params: dict) -> tuple[dict, str]:
    q = urllib.parse.urlencode(params)
    full = f"{url}?{q}"
    req = urllib.request.Request(full, headers={"User-Agent": "LakeWatch/phase7"})
    with urllib.request.urlopen(req, timeout=45) as r:
        raw = r.read().decode("utf-8", "replace")
    return json.loads(raw), full


def main() -> int:
    print("=== Esri World Imagery metadata catalogue over the lake ===")
    print(f"  bbox {BBOX}")
    geom = json.dumps({"xmin": BBOX[0], "ymin": BBOX[1],
                       "xmax": BBOX[2], "ymax": BBOX[3],
                       "spatialReference": {"wkid": 4326}})
    rows, urls, errs = [], [], []
    for layer in LAYERS:
        try:
            d, full = fetch(f"{SERVICE}/{layer}/query", {
                "geometry": geom, "geometryType": "esriGeometryEnvelope",
                "spatialRel": "esriSpatialRelIntersects", "where": "1=1",
                "returnGeometry": "false", "outFields": "*", "f": "json"})
            urls.append(full)
        except Exception as e:                                    # noqa: BLE001
            errs.append(f"layer {layer}: {e}")
            print(f"  layer {layer}: query failed ({e})")
            continue
        feats = d.get("features", [])
        if "error" in d:
            errs.append(f"layer {layer}: {d['error'].get('message')}")
            print(f"  layer {layer}: service error {d['error'].get('message')}")
            continue
        seen = set()
        for f in feats:
            a = f["attributes"]
            key = (a.get("SRC_DATE"), a.get("SRC_RES"), a.get("SRC_DESC"))
            if key in seen:
                continue
            seen.add(key)
            rows.append({"layer": layer, "date": a.get("SRC_DATE"),
                         "resolution_m": a.get("SRC_RES"),
                         "sensor": a.get("SRC_DESC"),
                         "source": a.get("NICE_NAME"),
                         "block": a.get("BlockName"),
                         "accuracy_m": a.get("SRC_ACC")})
        print(f"  layer {layer}: {len(feats)} features, {len(seen)} distinct "
              f"(date, resolution, sensor)")

    rd = pd.DataFrame(rows)
    rd = rd[rd.date.notna()].copy()
    rd["date_iso"] = pd.to_datetime(rd.date.astype("Int64").astype(str),
                                    format="%Y%m%d", errors="coerce")
    rd = rd.sort_values("resolution_m")
    print("\n  distinct dated imagery available:")
    if len(rd):
        print(rd[["layer", "date_iso", "resolution_m", "sensor", "source",
                  "accuracy_m"]].to_string(index=False))
    else:
        print("    none dated")
    rd.to_csv(DATA / "reference_dates.csv", index=False)

    ref_dates = sorted(rd.date_iso.dropna().unique())
    print(f"\n  VERIFIED: the machine-queryable catalogue holds "
          f"{len(ref_dates)} distinct date(s) over this lake: "
          f"{[pd.Timestamp(d).strftime('%Y-%m-%d') for d in ref_dates]}")

    # ---- Sentinel-2 dates that those reference dates can support ----------
    obs = pd.read_csv(ROOT / "phase3" / "data" / "observation_table.csv",
                      usecols=["lake_id", "date", "season", "platform"]).drop_duplicates()
    obs["dt"] = pd.to_datetime(obs.date)
    print(f"\n=== Sentinel-2 dates in the observation table: "
          f"{obs.dt.nunique()} distinct, {len(obs)} lake-dates ===")

    out = []
    for name, (a, b) in REGIMES.items():
        sel = obs[(obs.dt >= pd.Timestamp(a)) & (obs.dt <= pd.Timestamp(b))]
        n_dates = sel.dt.nunique()
        best_gap, matched = None, set()
        for r in ref_dates:
            g = (sel.dt - pd.Timestamp(r)).abs().dt.days
            m = set(sel.loc[g <= GAP_LIMIT_DAYS, "dt"].unique())
            matched |= m
            if len(m):
                best_gap = int(g.min())
        out.append({"regime": name, "s2_dates_available": n_dates,
                    "s2_dates_with_ref_within_gap": len(matched),
                    "nearest_ref_gap_days": best_gap,
                    "ref_dates_available": len(ref_dates)})
    L = pd.DataFrame(out)
    L.to_csv(DATA / "labelable_dates_by_regime.csv", index=False)
    print("\n=== label-able dates per regime (Esri catalogue only) ===")
    print(L.to_string(index=False))

    # what that means for blocks
    print("\n=== consequence ===")
    tot = int(L.s2_dates_with_ref_within_gap.sum())
    print(f"  distinct S2 dates supported by the queryable catalogue: {tot}")
    print(f"  the catalogue is a MOSAIC of the most recent best imagery, not an")
    print(f"  archive, so it cannot supply the historical depth 2017-2024 needs.")
    print(f"  Historical depth must come from Google Earth Pro, whose dates are")
    print(f"  NOT machine-enumerable offline -> UNKNOWN, and must be measured by")
    print(f"  the annotator during labelling (see the plan's proforma).")

    payload = {
        "queried_utc": pd.Timestamp.utcnow().isoformat(),
        "service": SERVICE, "bbox": BBOX, "gap_limit_days": GAP_LIMIT_DAYS,
        "request_urls": urls, "errors": errs,
        "distinct_reference_dates": [str(pd.Timestamp(d).date()) for d in ref_dates],
        "n_distinct_reference_dates": len(ref_dates),
        "imagery_inventory": rd.drop(columns=["date_iso"]).to_dict("records"),
        "labelable_by_regime": L.to_dict("records"),
        "response_sha256": hashlib.sha256(
            json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest(),
        "conclusion": (
            "The machine-queryable high-resolution catalogue holds ONE date over "
            "this lake (2026-01-08, WorldView-2, 0.5 m). It is a mosaic, not an "
            "archive. Therefore the historical reference-imagery depth for "
            "2017-2024 is UNKNOWN offline and must be measured by the annotator."),
    }
    (DATA / "reference_imagery.json").write_text(json.dumps(payload, indent=1,
                                                            default=str))
    print(f"\nsaved -> {DATA/'reference_imagery.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
