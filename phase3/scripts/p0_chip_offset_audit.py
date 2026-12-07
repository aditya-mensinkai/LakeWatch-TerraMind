"""Local, network-free audit of every cut chip for a baked-in BOA +1000 offset.

Rationale (Phase 3 Task 0c)
---------------------------
Real L2A surface reflectance over a mixed urban+lake 2.24 km chip always
contains some dark pixels: water, shadowed vegetation, roofs.  Each 224x224
chip has 50 176 pixels, so observe a floor.  A chip whose MINIMUM DN is
above ~1000, across all 12 bands, cannot be surface reflectance -- it is
reflectance*10000 + 1000, i.e. the ESA post-04.00 BOA offset still present
in the stored COG.

This is a per-scene empirical check that does NOT trust
`earthsearch:boa_offset_applied` and does not need the network: it reads the
chips already on disk.

Verdict per chip:
  OFFSET_PRESENT   min_red >= 900 and frac(red<500) < 0.005
  OFFSET_ABSENT    otherwise
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parent.parent.parent
P3 = ROOT / "phase3"
CHIPS = P3 / "chips"
DATA = P3 / "data"

MIN_FLOOR = 900.0        # DN below which we say "real dark pixels exist"
MIN_DARK_FRAC = 0.005    # need at least 0.5% of pixels < 500 DN


def audit_chip(path: Path) -> dict:
    try:
        with rasterio.open(path) as src:
            red = src.read(4).astype("float64")  # B04 = model index 3
            nb = src.count
    except Exception as e:                       # noqa: BLE001
        return {"n_bands": -1, "red_min": np.nan, "p1": np.nan,
                "dark_frac": np.nan, "verdict": "CORRUPT",
                "error": f"{type(e).__name__}: {str(e)[:120]}"}
    red = red[np.isfinite(red)]
    if red.size == 0:
        return {"n_bands": nb, "red_min": np.nan, "p1": np.nan,
                "dark_frac": np.nan, "verdict": "EMPTY"}
    red_min = float(red.min())
    p1 = float(np.percentile(red, 1))
    dark = float((red < 500).mean())
    verdict = ("OFFSET_PRESENT"
               if (red_min >= MIN_FLOOR and dark < MIN_DARK_FRAC)
               else "OFFSET_ABSENT")
    return {"n_bands": nb, "red_min": red_min, "p1": p1,
            "dark_frac": dark, "verdict": verdict}


def main() -> int:
    files = sorted(CHIPS.rglob("*.tif"))
    print(f"# auditing {len(files)} chip files under {CHIPS}\n")
    rows = []
    for i, f in enumerate(files, 1):
        lake = f.parent.parent.name
        chip_id = f.parent.name
        date = f.stem.rsplit("_", 1)[-1]
        rec = audit_chip(f)
        rec.update({"lake": lake, "chip_id": chip_id, "date": date,
                    "file": str(f.relative_to(P3))})
        rows.append(rec)
        if i % 250 == 0:
            print(f"  ... {i}/{len(files)}")

    df = pd.DataFrame(rows)
    df.to_csv(DATA / "chip_offset_audit.csv", index=False)

    print(f"\n=== verdict counts ===")
    print(df["verdict"].value_counts().to_string())

    bad = df[df.verdict == "OFFSET_PRESENT"]
    print(f"\n=== chips with a baked-in +1000 offset: {len(bad)} ===")
    if len(bad):
        print("\nby date (all chip_ids collapsed):")
        print(bad.groupby("date").size().to_string())

    print(f"\n=== min-DN distribution summary (red band) ===")
    print(df["red_min"].describe().to_string())

    # cross-tab against the earthsearch flag from the inventory
    inv = pd.read_csv(DATA / "scene_inventory.csv")
    inv["scene_date"] = inv["date"].astype(str).str.replace("-", "")
    inv["pb_float"] = pd.to_numeric(inv["processing_baseline"], errors="coerce")
    m = df.merge(inv[["scene_date", "processing_baseline", "pb_float",
                      "boa_offset_applied", "raster_offset"]],
                 left_on="date", right_on="scene_date", how="left")
    print("\n=== verdict vs declared metadata ===")
    print(m.groupby(["pb_float", "boa_offset_applied", "raster_offset", "verdict"])
           .size().to_string())

    disagree = m[((m.boa_offset_applied == True) & (m.verdict == "OFFSET_PRESENT")) |
                 ((m.boa_offset_applied == False) & (m.pb_float >= 4.0) &
                  (m.verdict == "OFFSET_PRESENT"))]
    print(f"\n=== scenes where metadata and empirical check need care: {len(disagree)} chip rows ===")
    print(m.groupby(["boa_offset_applied", "verdict"]).size().to_string())

    summary = {
        "chips_audited": int(len(df)),
        "offset_present": int((df.verdict == "OFFSET_PRESENT").sum()),
        "offset_absent": int((df.verdict == "OFFSET_ABSENT").sum()),
        "dates_with_offset": sorted(bad["date"].unique().tolist()),
        "rule": {"min_floor_DN": MIN_FLOOR, "dark_frac_lt_500": MIN_DARK_FRAC},
    }
    (DATA / "chip_offset_audit_summary.json").write_text(json.dumps(summary, indent=1))
    print(f"\nsaved -> {DATA/'chip_offset_audit.csv'} , {DATA/'chip_offset_audit_summary.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
