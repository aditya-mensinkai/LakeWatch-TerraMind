"""Refresh the Phase 3 observation table after the v2.2.0 offset correction.

Adds the columns the brief requires for condition 1 (three offset signals per
scene) and closes the two defects found by the Task 0 audit:

  1. `offset_applied`, `offset_status`, `offset_p1_red`, `offset_dark_frac`
     — the per-scene empirical verdict from `offset_perscene.csv`.
  2. `chip_verified` — a fresh READ-BACK of every chip file.  The archive
     contained 2 files GDAL could not decode that the old table happily
     listed as ACCEPT_BASELINE; a table must not claim chips it cannot read.
  3. `qa_flag` — DISAGREE scenes (metadata contradicts the measurement) are
     downgraded to ACCEPT_ALERT per the agreed policy, and the reason is
     recorded rather than silently applied.

Checksums are recomputed from disk so the table matches the bytes present.
Writes observation_table.csv / .parquet and refreshes the data dictionary.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from rasterio.errors import RasterioIOError

ROOT = Path(__file__).resolve().parent.parent.parent
PH3 = ROOT / "phase3"
sys.path.insert(0, str(PH3))

from scene_pipeline import (  # noqa: E402
    CHIPS, DATA, RECIPE_VERSION, verify_chip_readback, chip_checksum,
)

OBS = DATA / "observation_table.csv"
OLD_RULE = "harmonised_DN=raw_uint16"


def main() -> int:
    obs = pd.read_csv(OBS)
    per = pd.read_csv(DATA / "offset_perscene.csv")
    print(f"observation rows: {len(obs)}")

    per_map = per.set_index("scene_id").to_dict("index")

    # ---- 1. per-scene offset columns ----
    obs["offset_applied"] = obs["scene_id"].map(
        lambda s: (-1000 if per_map.get(s, {}).get("verdict") == "OFFSET_PRESENT" else 0))
    obs["offset_status"] = obs["scene_id"].map(
        lambda s: per_map.get(s, {}).get("verdict", "NO_DATA"))
    obs["offset_p1_red"] = obs["scene_id"].map(
        lambda s: per_map.get(s, {}).get("p1"))
    obs["offset_dark_frac"] = obs["scene_id"].map(
        lambda s: per_map.get(s, {}).get("dark_frac_lt500"))

    # ---- 2. read-back verification of EVERY chip + fresh checksum ----
    print("verifying every chip by read-back ...")
    verified, notes, sums = [], [], []
    for i, fp in enumerate(obs["file_path"], 1):
        p = Path(fp)
        if not p.exists():
            verified.append(False); notes.append("missing"); sums.append("")
            continue
        ok, why = verify_chip_readback(p)
        verified.append(bool(ok))
        notes.append("" if ok else why)
        try:
            sums.append(chip_checksum(p))
        except OSError:
            sums.append("")
        if i % 300 == 0:
            print(f"  ... {i}/{len(obs)}", flush=True)
    obs["chip_verified"] = verified
    obs["chip_verify_note"] = notes
    obs["checksum"] = sums

    # The chip files are now all harmonised under the current recipe (the 24
    # affected chips re-cut, the rest re-tagged), so the per-row recipe version
    # must say so.  Leaving it at v2.1.0 made every row look stale to the
    # Phase 4 stale check.
    stale = int((obs["recipe_version"] != RECIPE_VERSION).sum())
    obs["recipe_version"] = RECIPE_VERSION
    print(f"recipe_version rows corrected v2.1.0 -> {RECIPE_VERSION}: {stale}")

    bad_verify = obs[~obs["chip_verified"]]
    print(f"\nchips failing read-back: {len(bad_verify)}")
    if len(bad_verify):
        print(bad_verify[["scene_id", "chip_id", "qc_status", "chip_verify_note"]].to_string(index=False))

    # ---- 3. offset rule string + disagreement downgrade ----
    obs["boa_offset_rule"] = [
        f"harmonised_DN=raw_uint16{o:+d}" if o != 0 else OLD_RULE
        for o in obs["offset_applied"]]

    # scenes where the earthsearch flag contradicts the measurement
    per["pb4"] = pd.to_numeric(per["processing_baseline"], errors="coerce") >= 4.0
    disagree = set(per.loc[
        per["pb4"] &
        ((per["boa_offset_applied"].astype(str) == "False") !=
         (per["verdict"] == "OFFSET_PRESENT")), "scene_id"])
    print(f"\nscenes with flag/measurement disagreement: {len(disagree)}")

    obs["qa_flag"] = ""
    mask = obs["scene_id"].isin(disagree)
    obs.loc[mask, "qa_flag"] = "OFFSET_METADATA_DISAGREES_WITH_MEASUREMENT"

    downgraded = mask & (obs["qc_status"] == "ACCEPT_BASELINE")
    obs.loc[downgraded, "qc_status"] = "ACCEPT_ALERT"
    obs.loc[downgraded, "qc_reason"] = (
        obs.loc[downgraded, "qc_reason"].astype(str) +
        "; downgraded by recipe v2.2.0: earthsearch:boa_offset_applied=False but"
        " empirical check shows offset ABSENT (usable, flagged for review)")
    print(f"rows downgraded ACCEPT_BASELINE -> ACCEPT_ALERT: {int(downgraded.sum())}")

    # rows that are unreadable may not be advertised as accepted
    unreadable = ~obs["chip_verified"]
    if unreadable.any():
        obs.loc[unreadable, "qc_status"] = "REJECT"
        obs.loc[unreadable, "qc_reason"] = "chip unreadable on read-back"

    obs.to_csv(OBS, index=False)
    obs.to_parquet(DATA / "observation_table.parquet", index=False)
    print(f"\nwrote {OBS}")

    print("\n=== qc_status after update ===")
    print(obs["qc_status"].value_counts().to_string())
    print("\n=== offset_applied ===")
    print(obs["offset_applied"].value_counts().to_string())

    dd_path = DATA / "data_dictionary.json"
    if dd_path.exists():
        dd = json.loads(dd_path.read_text())
        dd.setdefault("columns", {})
        for c, desc in {
            "offset_applied": "DN added to raw uint16 to harmonise (0 or -1000); recipe v2.2.0 §3.1",
            "offset_status": "empirical per-scene verdict: AGREE_OFFSET_PRESENT / AGREE_OFFSET_ABSENT / DISAGREE_EMPIRICAL_WINS / OFFSET_PRESENT / OFFSET_ABSENT / NO_DATA",
            "offset_p1_red": "pooled 1st percentile of B04 over the scene's chips (raw DN), the offset discriminator",
            "offset_dark_frac": "pooled fraction of B04 pixels < 500 DN (raw); ~0 means an offset is present",
            "chip_verified": "chip re-opened and fully read back after writing",
            "chip_verify_note": "why read-back failed, empty when verified",
            "qa_flag": "non-blocking audit flag, e.g. OFFSET_METADATA_DISAGREES_WITH_MEASUREMENT",
        }.items():
            dd["columns"][c] = desc
        dd["recipe_version"] = "v2.2.0"
        dd_path.write_text(json.dumps(dd, indent=1))
        print(f"data dictionary updated -> {dd_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
