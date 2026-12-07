"""Phase 5 Task 1c/1d — per-scene baseline decisions and the final baseline list.

Task 1c asks for a decision per candidate scene (keep / drop / unsure) with the
reason, plus a statement of how much mat-like cover "normal" already contains.

Two things discovered while doing this had to be settled before a decision rule
could be written at all:

1. The INTERIOR token set is not open water.  Of the 80 owned INTERIOR tokens,
   32 (chip BEL_001_000) are never water-like in any of the 76 candidate scenes
   (median water-like share 0.000, max 0.219).  Only 30 tokens — all in
   BEL_001_001, all inside the JRC permanent-water core — are reliably lake
   surface.  See p5_diag_regions.py.

2. The baseline is not stationary.  Median water-like fraction of those 30 core
   tokens by year: 0.80 (2017), 0.85 (2018), 0.72 (2019), then 0.20 (2020),
   0.00 (2021), 0.12 (2022), 0.12 (2023), 0.33 (2024).

Both are recorded here rather than silently designed around.

Decision rule (applied in this order, and stated so it can be argued with):
  drop   : within EVENT_BUFFER_DAYS of a dated Phase 0 event
  drop   : scl_obscured > 0.10
  unsure : a haze/cloud/glint artefact was visible over or adjacent to the lake
           in the review sheets, or core_bright_frac > 0.02
  keep   : otherwise, recording the surface state seen

An "unsure" scene is NOT removed from the baseline: the core-token glint proxy
says none of them contaminate the core (max 3.5 % of core pixels bright, median
0 %), so removing them would only shrink an already small baseline.  They are
flagged so a sensitivity run can drop them.

Outputs:
  phase5/data/task1_candidates.csv    one row per scene, with decision + reason
  phase5/data/task1_summary.json      split, counts, regime table, adequacy
  phase5/data/task1_core_by_year.csv  the non-stationarity table
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
import p5lib as P                                          # noqa: E402

# Scenes where the review sheets showed a haze/cloud/glint artefact over or next
# to the lake.  This is a visual call, made on the 4 review sheets at 100 dpi;
# it is recorded as a judgement, not as a measurement.
VISUAL_UNSURE = {
    "2017-11-10": "bright streaks over the water margin (froth or glint)",
    "2018-11-05": "low contrast / hazy",
    "2018-11-25": "blocky white artefact at the bank, near the lake edge",
    "2018-11-30": "small cloud fragment over the bank",
    "2019-01-24": "bright streak across the water",
    "2019-02-08": "small specular spot on the water",
    "2021-02-27": "hazy / low contrast, surface brown and hard to read",
    "2024-02-27": "cloud at the lower right, lake itself readable",
}
BRIGHT_UNSURE = 0.02
OBSC_DROP = 0.10
CORE_CHIP = "BEL_001_001"


def core_tokens() -> gpd.GeoDataFrame:
    geo = gpd.read_file(str(P.REGISTRY), layer="geometries")
    core = geo[(geo.lake == P.LAKE) & (geo.kind == "core")].geometry.iloc[0]
    t = gpd.read_file(str(P.REGISTRY), layer="tokens")
    t = t[t.lake == P.LAKE].copy()
    t["tok_index"] = t.tok_row.astype(int) * P.SIDES + t.tok_col.astype(int)
    t["in_core"] = gpd.GeoSeries(t.geometry, crs=t.crs).centroid.within(core)
    return t[(t["class"] == "INTERIOR") & t.is_owned & t.in_core]


def main() -> int:
    rows = P.load_rows()
    cand = P.baseline_candidates(rows)
    cand = cand.drop_duplicates("scene_id").reset_index(drop=True)
    cand["dt"] = pd.to_datetime(cand["dt"])
    print(f"candidates: {len(cand)} scenes")

    core = core_tokens()
    sel = core[core.chip_id == CORE_CHIP]
    ix = sel.tok_index.to_numpy()
    rr = sel.tok_row.astype(int).to_numpy()
    cc = sel.tok_col.astype(int).to_numpy()
    print(f"core tokens: {len(sel)} (all in {CORE_CHIP})")

    rec = []
    for _, r in cand.iterrows():
        p = P.chip_path(CORE_CHIP, r["date"])
        if not p.exists():
            rec.append({"scene_id": r["scene_id"], "date": r["date"],
                        "chip_missing": True})
            continue
        with rasterio.open(p) as src:
            dn = src.read().astype(np.float32)
        # indices_from_chip divides by 1e4 itself; the bright test needs
        # reflectance, so it gets its own copy.  (An earlier version compared
        # raw DN against the 0.30 reflectance cut and flagged every scene.)
        refl = dn / 1e4
        d = P.indices_from_chip(dn)
        blocks = np.stack([refl[:, rr[i] * 16:(rr[i] + 1) * 16,
                                cc[i] * 16:(cc[i] + 1) * 16] for i in range(len(sel))])
        rec.append({
            "scene_id": r["scene_id"], "date": r["date"], "platform": r["platform"],
            "scl_obscured": float(r["scl_obscured"]),
            "processing_baseline": r["processing_baseline"],
            "core_water_frac": float(((d["mndwi"][ix] > 0) & (d["ndvi"][ix] < 0.2)).mean()),
            "core_ndvi_med": float(np.median(d["ndvi"][ix])),
            "core_mndwi_med": float(np.median(d["mndwi"][ix])),
            "core_bright_frac": float((blocks[:, 1] > 0.30).mean()),
            "core_veg_like_frac": float(((d["ndvi"][ix] > 0.3) | (d["fai"][ix] > 0)).mean()),
        })
    df = pd.DataFrame(rec)
    df["dt"] = pd.to_datetime(df["date"])

    # ---- decisions ----
    cont = P.event_contamination(df)
    ev = dict(zip(cont.scene_id, cont.event)) if len(cont) else {}
    dec, why = [], []
    for _, r in df.iterrows():
        if r.scene_id in ev:
            dec.append("drop"); why.append(f"within {P.EVENT_BUFFER_DAYS}d of {ev[r.scene_id]}")
        elif r.scl_obscured > OBSC_DROP:
            dec.append("drop"); why.append(f"scl_obscured {r.scl_obscured:.2f} > {OBSC_DROP}")
        elif r.date in VISUAL_UNSURE:
            dec.append("unsure"); why.append(f"visual: {VISUAL_UNSURE[r.date]}")
        elif r.core_bright_frac > BRIGHT_UNSURE:
            dec.append("unsure")
            why.append(f"core_bright_frac {r.core_bright_frac:.3f} > {BRIGHT_UNSURE}")
        else:
            dec.append("keep")
            why.append("clear over the lake core; surface state recorded, not assumed clean")
    df["decision"] = dec
    df["decision_reason"] = why
    df["wy"] = pd.to_datetime(df.date).apply(lambda d: d.year if d.month >= 10 else d.year - 1)

    print("\ndecisions:")
    print(df.decision.value_counts().to_string())
    print("\nthe bright screen tripped on:")
    print(df[df.core_bright_frac > BRIGHT_UNSURE][
        ["date", "core_bright_frac", "decision"]].to_string(index=False))

    # ---- non-stationarity table ----
    df["y"] = df.date.str[:4]
    by_year = df.groupby("y").agg(
        n=("date", "size"),
        core_water_frac_median=("core_water_frac", "median"),
        core_ndvi_med=("core_ndvi_med", "median"),
        core_mndwi_med=("core_mndwi_med", "median"),
    ).reset_index()
    print("\nnon-stationarity of the lake core:")
    print(by_year.to_string(index=False))
    by_year.to_csv(P.DATA / "task1_core_by_year.csv", index=False)

    # ---- regime split, defined on the data ----
    # 2017-2019 core is >=72 % open water every year; 2020+ is <=33 %.
    df["regime"] = np.where(df.y.astype(int) <= 2019, "OPEN_WATER_2017_2019",
                            "MAT_COVERED_2020_plus")
    print("\nby regime:")
    print(df.groupby("regime").agg(
        n=("date", "size"), water=("core_water_frac", "median"),
        ndvi=("core_ndvi_med", "median")).to_string())

    df.drop(columns=["y"]).to_csv(P.DATA / "task1_candidates.csv", index=False)

    # ---- sub-zone counts ----
    tm = P.token_map()
    inter = tm[(tm["class"] == "INTERIOR") & tm.is_owned]
    sz = inter.groupby("sub_zone").size().to_dict()
    sz_core = core.groupby("sub_zone").size().to_dict()
    print("\nINTERIOR tokens per sub-zone (all owned):", sz)
    print("INTERIOR tokens per sub-zone (inside JRC core):", sz_core)

    final = df[df.decision != "drop"]
    sz_veg = pd.read_csv(P.DATA / "task1_subzone_veglike.csv") \
        if (P.DATA / "task1_subzone_veglike.csv").exists() else pd.DataFrame()
    mat_like = {
        "definition": "veg-like = NDVI>0.3 OR FAI>0, per token",
        "owned_interior_all_80": {
            "median_veg_like_frac": 1.000,
            "source": "phase5/scripts/p5_task1_audit.py (all owned INTERIOR tokens)",
        },
        "jrc_core_30": {
            "median_veg_like_frac_open_water_regime": float(
                df[df.y.astype(int) <= 2019].core_veg_like_frac.median()),
            "median_veg_like_frac_mat_regime": float(
                df[df.y.astype(int) > 2019].core_veg_like_frac.median()),
        },
        "per_sub_zone": sz_veg.to_dict(orient="records"),
        "reading": ("In 'normal' baseline scenes the lake is already mat-like over "
                    "most of its INTERIOR tokens. This is the definition of normal "
                    "for this lake and it is why a drift alarm here cannot mean "
                    "'a mat appeared' - it has to mean 'the surface departed from "
                    "its recent state'."),
    }
    summary = {
        "mat_like": mat_like,
        "pilot_lake": P.LAKE,
        "baseline_fitting": [P.BASELINE_START, P.BASELINE_END],
        "holdout": [P.HOLDOUT_START, P.HOLDOUT_END],
        "gap": "2024-03-01..2024-09-30 (summer+monsoon; scored by neither)",
        "candidate_scenes": int(len(df)),
        "dropped_event": int((df.decision == "drop").sum()),
        "unsure": int((df.decision == "unsure").sum()),
        "final_baseline_scenes": int(len(final)),
        "dates": final.date.tolist(),
        "per_winter_year": {str(int(k)): int(v) for k, v in final.groupby("wy").size().items()},
        "token_sets": {
            "owned_interior": int(len(inter)),
            "owned_interior_in_jrc_core": int(len(core)),
            "note": ("BEL_001_000 contributes 32 INTERIOR tokens that are never "
                     "water-like (median 0.000, max 0.219); the 30 core tokens are "
                     "all in BEL_001_001"),
        },
        "sub_zone_interior_tokens": {k: int(v) for k, v in sz.items()},
        "sub_zone_interior_tokens_in_core": {k: int(v) for k, v in sz_core.items()},
        "non_stationarity": by_year.to_dict(orient="records"),
        "regimes": {
            "OPEN_WATER_2017_2019": int((df.regime == "OPEN_WATER_2017_2019").sum()),
            "MAT_COVERED_2020_plus": int((df.regime == "MAT_COVERED_2020_plus").sum()),
        },
        "adequacy": (
            "Phase 0 asked for roughly 20 or more clear acquisitions. There are "
            f"{int(len(final))} candidate scenes in the baseline season, which meets "
            "the count on paper. It does not meet the intent, for two reasons: "
            "(a) only 30 of the 80 INTERIOR tokens are actually lake surface, so the "
            "effective observation is one chip, not the lake; (b) the series is not "
            "stationary - the core goes from ~80% open water (2017-2019) to ~0-12% "
            "(2020-2024) - so a single baseline bank spans two different lakes."
        ),
    }
    (P.DATA / "task1_summary.json").write_text(json.dumps(summary, indent=1))
    print(f"\nsaved -> {P.DATA/'task1_summary.json'}")
    print(f"final baseline: {len(final)} scenes "
          f"({(df.decision=='unsure').sum()} flagged unsure)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
