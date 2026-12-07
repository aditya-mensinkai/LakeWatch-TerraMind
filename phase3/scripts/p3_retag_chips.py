"""Re-tag chips whose provenance strings are stale (recipe v2.1.0 -> v2.2.0).

Why this is safe and why it is not a fudge
------------------------------------------
The v2.1.0 rule was "harmonised_DN = raw_uint16 always", which is wrong for
4 scenes.  Those 24 chips were already re-cut with -1000 under v2.2.0.  The
remaining 1462 chips were cut with no offset applied -- and the per-scene
audit (phase3/data/offset_perscene.csv) independently establishes that every
one of their scenes is OFFSET_ABSENT.  So the pixels are right; only the tag
is stale.  Setting offset_applied=0 is therefore an accurate statement of
what was actually done, not an assumption.

That audit is the justification, so this script refuses to re-tag any chip
whose scene is not established as OFFSET_ABSENT -- it re-derives the verdict
per scene rather than trusting the caller.

Safety
------
Tags live in the TIFF directory next to the pixels, so an in-place header
rewrite is the obvious move and also the risky one.  Instead each file is
read, rewritten to a temp path with the tag corrected, read back, and
compared PIXEL-FOR-PIXEL against the original.  The original is replaced
only if every band is bit-identical.  A failure leaves the original alone.

Run:  python phase3/scripts/p3_retag_chips.py [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parent.parent.parent
PH3 = ROOT / "phase3"
sys.path.insert(0, str(PH3))

from scene_pipeline import CHIPS, DATA, RECIPE_VERSION       # noqa: E402

NEW_RULE = f"harmonised_DN=raw_uint16+0 (recipe {RECIPE_VERSION})"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    per = pd.read_csv(DATA / "offset_perscene.csv")
    verdict = dict(zip(per["scene_date"].astype(str), per["verdict"]))

    files = sorted(CHIPS.rglob("*.tif"))
    print(f"chip files: {len(files)}")
    print(f"target recipe_version: {RECIPE_VERSION}\n")

    retagged, skipped, refused, failed = [], [], [], []

    for i, f in enumerate(files, 1):
        date_key = f.stem.rsplit("_", 1)[-1]
        try:
            with rasterio.open(f) as src:
                tags = src.tags()
                data = src.read()
                profile = src.profile
        except Exception as e:                              # noqa: BLE001
            failed.append((f.name, f"unreadable: {e}"))
            continue

        if tags.get("recipe_version") == RECIPE_VERSION:
            skipped.append(f.name)
            continue

        v = verdict.get(date_key)
        if v != "OFFSET_ABSENT":
            # never re-label a chip we cannot show was offset-free
            refused.append((f.name, f"scene verdict={v}"))
            continue

        if args.dry_run:
            retagged.append(f.name)
            continue

        new_tags = dict(tags)
        new_tags["recipe_version"] = RECIPE_VERSION
        new_tags["offset_applied"] = "0"
        new_tags["boa_offset_rule"] = NEW_RULE

        tmp = f.with_suffix(f.suffix + ".retag")
        try:
            with rasterio.open(tmp, "w", **profile) as dst:
                dst.write(data)
                dst.update_tags(**new_tags)

            with rasterio.open(tmp) as chk:
                if chk.tags().get("recipe_version") != RECIPE_VERSION:
                    raise RuntimeError("tag did not stick")
                if not np.array_equal(chk.read(), data):
                    raise RuntimeError("pixels changed — refusing to publish")

            f.unlink()
            tmp.replace(f)
            retagged.append(f.name)
        except Exception as e:                              # noqa: BLE001
            tmp.unlink(missing_ok=True)
            failed.append((f.name, str(e)[:120]))

        if i % 200 == 0:
            print(f"  ... {i}/{len(files)}  retagged={len(retagged)} "
                  f"skipped={len(skipped)} refused={len(refused)} failed={len(failed)}",
                  flush=True)

    print(f"\n=== result ===")
    print(f"  retagged : {len(retagged)}")
    print(f"  skipped  : {len(skipped)}  (already {RECIPE_VERSION})")
    print(f"  refused  : {len(refused)}")
    print(f"  failed   : {len(failed)}")
    for n, why in refused[:10]:
        print(f"    refused {n}: {why}")
    for n, why in failed[:10]:
        print(f"    FAILED  {n}: {why}")

    if not args.dry_run:
        (DATA / "retag_report.json").write_text(json.dumps({
            "target_recipe_version": RECIPE_VERSION,
            "retagged": len(retagged), "skipped": len(skipped),
            "refused": refused, "failed": failed,
        }, indent=1))
        print(f"\nsaved -> {DATA/'retag_report.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
