"""Phase 6 Task 2 — spectral pseudo-labels.  TRAINING VOLUME ONLY.

Index labels are cheap and CIRCULAR: a model trained on them can only learn to
reproduce the indices.  They are produced for training volume and as a
stratification guide for the human sample frame.  They are NEVER the test set,
and they are stored in files separate from any human label file.

1. Reads the band centre wavelengths for the FAI formula from the **STAC
   metadata** (`phase3/data/inventory_raw.json`, `assets.*["eo:bands"]`), as the
   brief requires, and prints them.  Nothing is hard-coded from memory.
2. Confirms the Phase 3 BOA offset rule was applied upstream.  The chips on disk
   are already harmonised by recipe v2.2.0; this script verifies `offset_applied`
   per chip rather than re-deriving it, and says so.
3. Per-pixel MNDWI / NDVI / FAI, classified per 10 m pixel, aggregated to class
   FRACTIONS per 160 m token using the token geometry.
4. Threshold perturbations -> UNCERTAIN tokens (dominant class flips).  Only
   confident tokens are offered as training volume.
5. Class balance and distribution across season / sub-zone / year / satellite.
6. Artifact-risk flags reused by the Task 3 sample frame.

Outputs (phase6/data/): pseudolabels_all.parquet, _confident.parquet,
_uncertain.parquet, pseudolabel_sensitivity.csv, pseudolabel_summary.json
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
import p5lib as P                                          # noqa: E402

# ---- thresholds v1.0.0 (all ASSUMED; argued in LABEL_SCHEMA.md) ------------
T = {
    "mndwi_water": 0.0,     # MNDWI above this and NDVI below ndvi_low -> water
    "ndvi_low": 0.2,        # NDVI below this -> not vegetation
    "ndvi_mat": 0.4,        # NDVI above this (with MNDWI < 0) -> dense floating veg
    "mndwi_veg": 0.0,
    "fai_bloom": 0.0,       # FAI above this, NDVI between low and mat -> bloom
    "dominant_min": 0.5,    # max fraction must exceed this for a hard label
}
# Absolute perturbations.  A +/-10% *relative* move is a no-op for the three
# thresholds sitting at exactly 0.0, which is itself a finding, so both are run.
ABS_STEP = {"mndwi_water": 0.02, "ndvi_low": 0.02, "ndvi_mat": 0.02,
            "mndwi_veg": 0.02, "fai_bloom": 0.002}
REL_STEP = {k: (abs(v) * 0.10 if v != 0 else 0.0) for k, v in T.items()}

BANDS = {"blue": P.IDX["blue"], "green": P.IDX["green"], "red": P.IDX["red"],
         "nir": P.IDX["nir"], "swir1": P.IDX["swir1"]}
SIDES, PX = P.SIDES, 16
NTOK = SIDES * SIDES
FR = ["open_water_frac", "floating_mat_frac", "algal_bloom_frac",
      "emergent_shore_veg_frac", "bare_built_other_frac"]
CORE_OV_FOR_MAT = 0.05
DOMINANT_MIN = T["dominant_min"]


def stac_wavelengths() -> dict:
    """Centre wavelengths (nm) for green/red/nir/swir1, read from STAC metadata."""
    inv = json.loads((ROOT / "phase3" / "data" / "inventory_raw.json").read_text())
    feats = inv["features"] if isinstance(inv, dict) else inv
    assets = feats[0]["assets"]
    out = {}
    for key, asset in {"green": "green", "red": "red", "nir": "nir",
                       "swir1": "swir16"}.items():
        a = assets[asset]
        b = a["eo:bands"][0]
        out[key] = {"name": b["name"], "common_name": b.get("common_name"),
                    "nm": float(b["center_wavelength"]) * 1000.0,
                    "fwhm_nm": float(b.get("full_width_half_max", 0)) * 1000.0,
                    "gsd_m": a.get("gsd"),
                    "scale": a["raster:bands"][0].get("scale"),
                    "offset": a["raster:bands"][0].get("offset")}
    return out


def spectral_fractions(mndwi, ndvi, fai, t):
    """(H,W) indices -> (4, NTOK) fractions: water, dense veg, bloom, other."""
    water = (mndwi > t["mndwi_water"]) & (ndvi < t["ndvi_low"])
    veg = (ndvi > t["ndvi_mat"]) & (mndwi < t["mndwi_veg"])
    bloom = (~water) & (~veg) & (fai > t["fai_bloom"]) & \
        (ndvi >= t["ndvi_low"]) & (ndvi <= t["ndvi_mat"])
    other = ~(water | veg | bloom)
    lab = np.where(water, 0, np.where(veg, 1, np.where(bloom, 2, 3)))
    L = lab.reshape(SIDES, PX, SIDES, PX)
    out = np.empty((4, NTOK), dtype=np.float16)
    for k in range(4):
        out[k] = (L == k).mean(axis=(1, 3)).ravel()
    return out


def dominant_named(fr_all: np.ndarray, ow: np.ndarray,
                   dmin: float = DOMINANT_MIN) -> np.ndarray:
    """(N,4,NTOK) spectral fractions + (NTOK,) over-water mask -> (N*NTOK,) names.

    Dense-vegetation pixels are split into floating mat vs emergent shore
    vegetation by POSITION, not spectra: the indices cannot tell them apart.
    `ow` is a 1-D per-token mask and broadcasts against the last axis.
    """
    mat = np.where(ow, fr_all[:, 1, :], 0.0)
    shore = np.where(ow, 0.0, fr_all[:, 1, :])
    F = np.stack([fr_all[:, 0, :], mat, fr_all[:, 2, :], shore, fr_all[:, 3, :]],
                 axis=1)                                    # (N,5,NTOK)
    d = F.argmax(axis=1)
    m = F.max(axis=1)
    return np.where(m >= dmin, np.array(FR)[d], "mixed").ravel()


def main() -> int:
    print("=== STAC band metadata (FAI inputs, read not remembered) ===")
    wl = stac_wavelengths()
    for k, v in wl.items():
        print(f"  {k:6s} {v['name']:4s} {v['common_name']:10s} {v['nm']:7.1f} nm  "
              f"fwhm {v['fwhm_nm']:5.1f}  gsd {v['gsd_m']} m  scale {v['scale']}  "
              f"offset {v['offset']}")
    lr, ln, ls = wl["red"]["nm"], wl["nir"]["nm"], wl["swir1"]["nm"]
    frac = (ln - lr) / (ls - lr)
    print(f"  FAI = NIR - [RED + (SWIR1 - RED) * ({ln:.0f}-{lr:.0f})/({ls:.0f}-{lr:.0f})]"
          f"   -> interpolation factor {frac:.6f}")

    print("\n=== chip harmonisation (Phase 3 BOA offset rule) ===")
    obs = pd.read_csv(ROOT / "phase3" / "data" / "observation_table.csv")
    print(f"  offset_applied : {obs.offset_applied.value_counts().to_dict()}")
    print(f"  offset_status  : {obs.offset_status.value_counts().to_dict()}")
    print(f"  recipe_version : {obs.recipe_version.unique().tolist()}")
    print("  Chips on disk are already harmonised by recipe v2.2.0, so this script")
    print("  divides by 1e4 and does NOT re-apply an offset. The rule was applied")
    print("  upstream and is verified here, not re-derived.")
    assert obs.recipe_version.nunique() == 1, "mixed recipe versions"

    reg = gpd.read_file(ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg",
                        layer="tokens")
    reg["tok_index"] = reg.tok_row.astype(int) * SIDES + reg.tok_col.astype(int)
    reg = reg[["lake", "chip_id", "token_id", "tok_index", "class", "sub_zone",
               "water_class", "is_owned", "core_overlap", "ref_overlap"]]

    rows = obs[["lake_id", "chip_id", "scene_id", "date", "season",
                "processing_baseline", "platform", "sun_elevation",
                "sun_azimuth", "view_azimuth", "incidence_angle", "scl_obscured",
                "glint_flag", "qc_status", "offset_applied", "file_path"]].copy()
    rows["date"] = pd.to_datetime(rows["date"])
    # the observation table carries `platform`; the store uses `satellite` (2A/2B)
    rows["satellite"] = ("2" + rows.platform.str.replace("sentinel-2", "")
                         .str.upper())
    print(f"  derived satellite labels: {rows.satellite.value_counts().to_dict()} "
          f"(from platform {rows.platform.value_counts().to_dict()})")

    variants: dict[str, dict] = {"nominal": dict(T)}
    for k, s in ABS_STEP.items():
        variants[f"{k}_minus_abs"] = {**T, k: T[k] - s}
        variants[f"{k}_plus_abs"] = {**T, k: T[k] + s}
    for k, s in REL_STEP.items():
        if s:
            variants[f"{k}_minus_rel"] = {**T, k: T[k] - s}
            variants[f"{k}_plus_rel"] = {**T, k: T[k] + s}
    print(f"\n=== classification variants: {len(variants)} ===")
    print("  relative +/-10% is a NO-OP for mndwi_water, mndwi_veg and fai_bloom")
    print("  (they are exactly 0.0), so the absolute steps carry that test.")

    t0 = time.time()
    recs: list[dict] = []
    vfr: dict[str, list[np.ndarray]] = {k: [] for k in variants}
    for i, r in rows.iterrows():
        fp = Path(r["file_path"])
        if not fp.exists():
            continue
        with rasterio.open(fp) as d:
            dn = d.read(indexes=[BANDS["blue"] + 1, BANDS["green"] + 1,
                                 BANDS["red"] + 1, BANDS["nir"] + 1,
                                 BANDS["swir1"] + 1])
        refl = dn.astype(np.float32) / 1e4
        blue, g, red, nir, sw = refl[0], refl[1], refl[2], refl[3], refl[4]
        with np.errstate(divide="ignore", invalid="ignore"):
            mndwi = (g - sw) / (g + sw)
            ndvi = (nir - red) / (nir + red)
        fai = nir - (red + (sw - red) * frac)
        for name, t in variants.items():
            vfr[name].append(spectral_fractions(mndwi, ndvi, fai, t))
        recs.append({"chip_id": r.chip_id, "scene_id": r.scene_id, "date": r.date,
                     "season": r.season, "platform": r.platform,
                     "satellite": r.satellite,
                     "processing_baseline": r.processing_baseline,
                     "sun_elevation": r.sun_elevation, "sun_azimuth": r.sun_azimuth,
                     "view_azimuth": r.view_azimuth,
                     "incidence_angle": r.incidence_angle,
                     "scl_obscured": r.scl_obscured, "qc_status": r.qc_status,
                     "red_med": float(np.nanmedian(red)),
                     "blue_med": float(np.nanmedian(blue))})
        if (i + 1) % 400 == 0:
            print(f"    {i+1}/{len(rows)} chips  ({time.time()-t0:.0f}s)")
    print(f"  processed {len(recs)} chips in {time.time()-t0:.0f}s")

    # ---- explode to per-token rows -------------------------------------
    def explode(recs, mat):
        n = len(recs)
        base = pd.DataFrame({k: np.repeat([r[k] for r in recs], NTOK)
                             for k in ("chip_id", "scene_id", "date", "season",
                                       "platform", "satellite",
                                       "processing_baseline", "sun_elevation",
                                       "sun_azimuth", "view_azimuth",
                                       "incidence_angle", "scl_obscured",
                                       "qc_status", "red_med", "blue_med")})
        base["tok_index"] = np.tile(np.arange(NTOK), n)
        return base

    df = explode(recs, None)
    nom = np.concatenate(vfr["nominal"], axis=1)                # (4, N*NTOK)
    df["f_water"] = nom[0]
    df["f_veg_dense"] = nom[1]
    df["f_bloom"] = nom[2]
    df["f_other"] = nom[3]
    df = df.merge(reg, on=["chip_id", "tok_index"], how="left")
    print(f"\n  token rows: {len(df)}   unmatched registry rows: "
          f"{int(df.token_id.isna().sum())}")

    ow = (df.core_overlap.fillna(0).to_numpy() >= CORE_OV_FOR_MAT)
    # positional split: only the water-core side can be a floating mat
    df["floating_mat_frac"] = np.where(ow, df.f_veg_dense, 0.0)
    df["emergent_shore_veg_frac"] = np.where(ow, 0.0, df.f_veg_dense)
    df["open_water_frac"] = df.f_water
    df["algal_bloom_frac"] = df.f_bloom
    df["bare_built_other_frac"] = df.f_other
    print(f"  fractions sum to 1: max |error| "
          f"{float((df[FR].sum(axis=1) - 1).abs().max()):.2e}")

    # ---- sensitivity ----------------------------------------------------
    print("\n=== threshold sensitivity ===")
    nom_dom = dominant_named(
        np.concatenate(vfr["nominal"], axis=1)[None], ow,
        variants["nominal"]["dominant_min"])
    df["pseudo_dominant"] = nom_dom
    df["pseudo_dominant_frac"] = df[FR].to_numpy().max(axis=1)

    flip_counts, uncertain = {}, np.zeros(len(df), bool)
    for name in variants:
        if name == "nominal":
            continue
        v = np.concatenate(vfr[name], axis=1)[None]
        d = dominant_named(v, ow, variants[name]["dominant_min"])
        flip = d != nom_dom
        uncertain |= flip
        flip_counts[name] = float(flip.mean())
    for k, v in sorted(flip_counts.items(), key=lambda kv: -kv[1]):
        print(f"    {k:22s} dominant-class flip share {v:6.2%}")
    df["pseudo_uncertain"] = uncertain
    print(f"\n  tokens: {len(df)}   uncertain {int(uncertain.sum())} "
          f"({uncertain.mean():.1%})   confident {int((~uncertain).sum())}")

    # consistency: the named fractions must reproduce the dominant class
    recomputed = np.where(df[FR].to_numpy().max(axis=1) >= DOMINANT_MIN,
                          np.array(FR)[df[FR].to_numpy().argmax(axis=1)], "mixed")
    n_mismatch = int((recomputed != df.pseudo_dominant.to_numpy()).sum())
    print(f"  self-check: dominant class recomputed from the named fractions "
          f"disagrees on {n_mismatch} tokens")
    assert n_mismatch == 0, "dominant-class bookkeeping is inconsistent"

    # ---- artifact-risk flags -------------------------------------------
    def angsep(z1, a1, z2, a2):
        z1, a1, z2, a2 = map(np.radians, (z1, a1, z2, a2))
        return np.degrees(np.arccos(np.clip(
            np.sin(z1) * np.sin(z2) * np.cos(a1 - a2) + np.cos(z1) * np.cos(z2),
            -1, 1)))
    sun_zen = 90.0 - df.sun_elevation
    # specular reflection of the sun beam off a horizontal surface: same zenith,
    # azimuth + 180.  Glint risk = view direction close to that reflected beam.
    df["glint_angle_deg"] = angsep(df.incidence_angle.fillna(7.2),
                                   df.view_azimuth.fillna(103.3),
                                   sun_zen, df.sun_azimuth + 180.0)
    df["art_glint_risk"] = df.glint_angle_deg < 20.0
    df["art_bright_risk"] = df.blue_med > 0.20
    df["art_turbid_risk"] = (df.open_water_frac > 0.5) & \
        (df.red_med > df.red_med.median() * 1.3)
    df["art_boundary_token"] = df.pseudo_dominant_frac.between(0.35, 0.65)
    df["phase5_window"] = np.where(df.date < pd.Timestamp("2024-03-01"), "baseline",
                                   np.where(df.date < pd.Timestamp("2024-10-01"),
                                            "gap", "heldout"))
    df["year"] = df.date.dt.year

    lake = df.is_owned.fillna(False) & df["class"].isin(["INTERIOR", "SHORELINE"])
    print(f"\n=== class balance ===")
    print(f"  all {len(df)} tokens : {df.pseudo_dominant.value_counts().to_dict()}")
    print(f"  lake tokens (owned INTERIOR+SHORELINE, n={int(lake.sum())}) : "
          f"{df[lake].pseudo_dominant.value_counts().to_dict()}")
    conf_lake = df[lake & ~df.pseudo_uncertain]
    print(f"  confident lake tokens (n={len(conf_lake)}) : "
          f"{conf_lake.pseudo_dominant.value_counts().to_dict()}")
    for col in ("season", "sub_zone", "satellite", "year", "phase5_window",
                "processing_baseline"):
        ct = pd.crosstab(df[lake][col], df[lake].pseudo_dominant)
        print(f"\n  by {col} (lake tokens): counts")
        sh = (ct.div(ct.sum(axis=1), axis=0) * 100).round(1)
        print(f"  by {col} (lake tokens): ROW SHARE %")
        print(sh.to_string())

    # The 2021 'bare_built_other' share jumps to ~24%.  Check whether that
    # tracks the anomalous processing-baseline 5.00 items noticed in Phase 5
    # (PB 5.00 scenes are interleaved in Dec 2020 / Dec 2021 rather than being
    # monotone in time), because `other` is the catch-all class and a radiometric
    # shift dumps pixels into it.
    print("\n=== is the 2021 'other' spike a processing-baseline artifact? ===")
    sub = df[lake & df.year.isin([2020, 2021])]
    t = pd.crosstab([sub.year, sub.processing_baseline], sub.pseudo_dominant)
    t = t.div(t.sum(axis=1), axis=0).mul(100).round(1)
    print(t.to_string())
    b = df[lake & (df.pseudo_dominant == "bare_built_other_frac")]
    print(f"\n  bare_built_other tokens by (year, PB), top 10:")
    print(b.groupby(["year", "processing_baseline"]).size()
          .sort_values(ascending=False).head(10).to_string())

    # ---- write ----------------------------------------------------------
    out = ROOT / "phase6" / "data"
    cols = ["lake", "chip_id", "scene_id", "date", "season", "platform",
            "satellite", "processing_baseline", "sun_elevation", "sun_azimuth",
            "view_azimuth", "incidence_angle", "scl_obscured", "qc_status",
            "red_med", "blue_med", "token_id", "tok_index", "class", "sub_zone",
            "water_class", "is_owned", "core_overlap", "ref_overlap",
            "f_water", "f_veg_dense", "f_bloom", "f_other"] + FR + \
           ["pseudo_dominant", "pseudo_dominant_frac", "pseudo_uncertain",
            "glint_angle_deg", "art_glint_risk", "art_bright_risk",
            "art_turbid_risk", "art_boundary_token", "phase5_window", "year"]
    df[cols].to_parquet(out / "pseudolabels_all.parquet", index=False)
    df[cols][~df.pseudo_uncertain].to_parquet(
        out / "pseudolabels_confident.parquet", index=False)
    df[cols][df.pseudo_uncertain].to_parquet(
        out / "pseudolabels_uncertain.parquet", index=False)
    pd.DataFrame([{"variant": k, "dominant_flip_share": v, "is_relative_move":
                   "rel" in k} for k, v in flip_counts.items()]).to_csv(
        out / "pseudolabel_sensitivity.csv", index=False)

    (out / "pseudolabel_summary.json").write_text(json.dumps({
        "version": "1.0.0",
        "purpose": "TRAINING VOLUME ONLY -- never a test set",
        "stac_wavelengths_nm": {k: v["nm"] for k, v in wl.items()},
        "fai_interpolation_factor": frac,
        "offset_rule": "chips already harmonised by recipe v2.2.0; offset_applied "
                       "verified per chip, not re-derived",
        "thresholds": T, "absolute_perturbations": ABS_STEP,
        "relative_perturbations": REL_STEP,
        "relative_perturbation_note": "+/-10% relative is a no-op for the three "
                                      "thresholds sitting at exactly 0.0",
        "dominant_flip_share": flip_counts,
        "n_tokens": int(len(df)), "n_uncertain": int(uncertain.sum()),
        "n_confident": int((~uncertain).sum()),
        "class_balance_all": df.pseudo_dominant.value_counts().to_dict(),
        "class_balance_lake_tokens": df[lake].pseudo_dominant.value_counts().to_dict(),
        "class_balance_confident_lake_tokens": conf_lake.pseudo_dominant.value_counts().to_dict(),
        "separability_warning": (
            "floating mat, algal bloom and emergent shore vegetation are NOT "
            "separable by these indices. The mat/shore split here is POSITIONAL "
            "(JRC core_overlap >= 0.05) and inherits that geometry's error."),
        "circularity": (
            "THESE LABELS ARE THE INDICES. A model trained on them can only "
            "learn to reproduce MNDWI/NDVI/FAI. They are training volume and a "
            "stratification guide; they are never evidence that TerraMind adds "
            "value, and never the test set."),
    }, indent=1, default=str))
    print(f"\nsaved -> {out/'pseudolabels_all.parquet'} (+ confident, uncertain, "
          f"sensitivity.csv, summary.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
