"""Inspect asset naming and raster:bands for all three sentinel-2-l2a epochs."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

for label in ("EARLIEST", "2021-PRE", "2022-POST", "LATEST"):
    fn = DATA / f"sample_item_sentinel_2_l2a_{label}.json"
    if not fn.exists():
        print(f"{label}: file missing"); continue
    it = json.loads(fn.read_text())
    p = it["properties"]
    print(f"\n{'='*70}")
    print(f"[{label}]  {it['id']}")
    print(f"  pb={p.get('s2:processing_baseline')}  "
          f"boa_offset_applied={p.get('earthsearch:boa_offset_applied')}  "
          f"datetime={p.get('datetime','')[:10]}")
    print("  ASSETS:")
    for k, v in sorted(it["assets"].items()):
        rb = v.get("raster:bands", [{}])
        r0 = rb[0] if rb else {}
        eo = v.get("eo:bands", [{}])
        e0 = eo[0] if eo else {}
        scale   = r0.get("scale")
        offset  = r0.get("offset")
        dtype   = r0.get("data_type")
        eo_name = e0.get("name") or e0.get("common_name")
        center  = e0.get("center_wavelength")
        print(f"    {k:20s}  eo_name={str(eo_name):20s}  "
              f"scale={scale}  offset={offset}  dtype={dtype}  "
              f"wl={center}")
