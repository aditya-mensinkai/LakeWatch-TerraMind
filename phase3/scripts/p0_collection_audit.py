"""Task 0 pre-work: audit which Earth Search collections exist for 43PGQ
and what their temporal range, processing baselines, and raster:bands
scale/offset fields look like."""
import json, sys
from pathlib import Path
from datetime import datetime, timezone

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"; DATA.mkdir(parents=True, exist_ok=True)

ES = "https://earth-search.aws.element84.com/v1"
BBOX = [77.60, 12.90, 77.80, 13.00]   # over Bellandur

# ---- 1. list collections that have S2 L2A ----
r = requests.get(f"{ES}/collections", timeout=30)
cols = [c for c in r.json()["collections"] if "sentinel-2" in c["id"]]
print("S2 collections on Earth Search:")
for c in cols:
    ex = c.get("extent", {}).get("temporal", {}).get("interval", [[None,None]])[0]
    print(f"  {c['id']}  temporal: {ex}")

# ---- 2. sample earliest and latest items per collection ----
for col_id in [c["id"] for c in cols]:
    for label, dt_range in [("EARLIEST","2017-01-01T00:00:00Z/2017-06-30T23:59:59Z"),
                             ("2021-PRE", "2021-10-01T00:00:00Z/2022-01-14T23:59:59Z"),
                             ("2022-POST","2022-02-01T00:00:00Z/2022-06-30T23:59:59Z"),
                             ("LATEST",  "2026-10-01T00:00:00Z/2026-12-03T23:59:59Z")]:
        body = {"collections":[col_id],"bbox":BBOX,
                "datetime":dt_range,"limit":1,
                "query":{"eo:cloud_cover":{"lt":30}}}
        r2 = requests.post(f"{ES}/search", json=body, timeout=30)
        items = r2.json().get("features", [])
        if not items:
            print(f"  {col_id} [{label}]: no items")
            continue
        it = items[0]
        p = it["properties"]
        print(f"  {col_id} [{label}]: {it['id']}")
        print(f"    pb={p.get('s2:processing_baseline')}  "
              f"boa_offset={p.get('earthsearch:boa_offset_applied')}  "
              f"cloud={p.get('eo:cloud_cover'):.2f}%")
        # raster:bands from green band (10m)
        green = it["assets"].get("green", {})
        rb = green.get("raster:bands", [])
        if rb:
            print(f"    green raster:bands: {rb[0]}")
        else:
            print(f"    green raster:bands: not present")
        # save one full item for inspection
        outf = DATA / f"sample_item_{col_id.replace('-','_')}_{label}.json"
        outf.write_text(json.dumps(it, indent=1))
