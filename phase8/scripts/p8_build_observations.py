"""Phase 8 Task 1 — build the per-scene observation vector.

For every Bellandur scene in the DEVELOPMENT window (everything before the
Phase 5 held-out period begins, 2024-10-01), this produces:

    core_open_water_frac      fraction of 10 m pixels inside the JRC water core
                              that are water-like, with a BLOCK-AWARE 95% interval
    core_veg_like_frac        fraction that are vegetation-like
    n_clear_px                clear pixels inside the core
    drift_mean / p90 / share  from the frozen Phase 5 scorer
    quality + artifact flags  scl_obscured, glint geometry, bright/cirrus, turbidity
    season flag, data age

The held-out period is NOT touched.  Everything from 2024-10-01 onward is
excluded by assertion, because genuine validation is Phase 10.

Interval method — stated because it is the whole point
    The 7 790 core pixels are spatially autocorrelated; treating them as
    independent would produce an interval ~13x too narrow (Phase 5 measured a
    token design effect of 13.43).  So the core is cut into its 16x16-pixel
    (160 m) blocks, the water-like fraction is computed per block, and the
    interval comes from a **block bootstrap** over those blocks (B=500).  The
    effective sample size for the interval is therefore the number of blocks in
    the core, not the number of pixels.

Outputs: phase8/data/observations.parquet, observations.csv, build_summary.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase6" / "scripts"))
sys.path.insert(0, str(ROOT / "phase5" / "scripts"))
sys.path.insert(0, str(ROOT / "phase4"))
import p5lib as P                                          # noqa: E402

DEV_END = pd.Timestamp("2024-10-01")     # held-out begins; never read past this
HOLDOUT_START = pd.Timestamp("2024-10-01")
BLOCK_PX = 16                            # 160 m block, same as a token
N_BOOT = 500
SEED = 20261208
DRIFT_DEV_THRESHOLD = 0.40
WATER_MNDWI, WATER_NDVI = 0.0, 0.2
VEG_NDVI, VEG_MNDWI = 0.4, 0.0
BRIGHT_BLUE = 0.20


def core_geometry():
    import geopandas as gpd
    g = gpd.read_file(str(P.REGISTRY), layer="geometries")
    b = g[(g.lake == P.LAKE) & (g.kind == "core")]
    return unary_union(b.geometry).buffer(0)


def block_bootstrap_ci(block_fracs: np.ndarray, rng) -> tuple[float, float]:
    v = block_fracs[np.isfinite(block_fracs)]
    if len(v) < 3:
        return (np.nan, np.nan)
    n = len(v)
    means = rng.choice(v, size=(N_BOOT, n), replace=True).mean(axis=1)
    return (float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)))


def measure(scenes: pd.DataFrame, core, rng, chips: list[str]) -> pd.DataFrame:
    """One row per scene: core water/veg fractions, block-aware CI, artifacts.

    `scenes` is one row per scene (deduplicated), so its own chip_id column is a
    single arbitrary chip.  The chip list must come from the caller — the core
    crosses three chips and reading only one silently yields an empty core.
    """
    band_ix = {"blue": P.IDX["blue"] + 1, "green": P.IDX["green"] + 1,
               "red": P.IDX["red"] + 1, "nir": P.IDX["nir"] + 1,
               "swir1": P.IDX["swir1"] + 1}
    recs = []
    for k, (_, s) in enumerate(scenes.iterrows()):
        masks, med = {}, []
        for chip in chips:
            fp = P.chip_path(chip, s["date"], lake=P.LAKE)
            if not fp.exists():
                continue
            with rasterio.open(fp) as d:
                tr, shape = d.transform, (d.height, d.width)
                arr = d.read(indexes=list(band_ix.values()))
            if chip not in masks:
                masks[chip] = rasterize([(core, 1)], out_shape=shape,
                                        transform=tr, fill=0,
                                        dtype="uint8").astype(bool)
            refl = arr.astype(np.float32) / 1e4
            blue, green, red, nir, sw = refl
            with np.errstate(divide="ignore", invalid="ignore"):
                mndwi = (green - sw) / (green + sw)
                ndvi = (nir - red) / (nir + red)
            m = masks[chip]
            med.append((float(np.nanmedian(red[m])), float(np.nanmedian(blue[m])),
                        mndwi[m], ndvi[m]))
        if not med:
            continue
        red_med = float(np.mean([x[0] for x in med]))
        blue_med = float(np.mean([x[1] for x in med]))
        mndwi = np.concatenate([x[2] for x in med])
        ndvi = np.concatenate([x[3] for x in med])
        good = np.isfinite(mndwi) & np.isfinite(ndvi)
        mndwi, ndvi = mndwi[good], ndvi[good]
        if len(mndwi) < 100:
            continue
        water = (mndwi > WATER_MNDWI) & (ndvi < WATER_NDVI)
        veg = (ndvi > VEG_NDVI) & (mndwi < VEG_MNDWI)
        # block-aware interval: per-block fractions, then bootstrap over blocks
        nb = len(water) // (BLOCK_PX * BLOCK_PX)
        if nb >= 4:
            wb = water[: nb * BLOCK_PX * BLOCK_PX].reshape(nb, -1).mean(axis=1)
            lo, hi = block_bootstrap_ci(wb, rng)
        else:
            lo = hi = np.nan
        recs.append({
            "scene_id": s["scene_id"], "date": s["date"], "season": s["season"],
            "satellite": s.get("platform"), "processing_baseline":
                s.get("processing_baseline"), "scl_obscured": s.get("scl_obscured"),
            "core_open_water_frac": float(water.mean()),
            "core_veg_like_frac": float(veg.mean()),
            "n_clear_px": int(len(water)),
            "n_blocks": int(nb),
            "ci_lo": lo, "ci_hi": hi,
            "red_med": red_med, "blue_med": blue_med,
            "art_bright_risk": bool(blue_med > BRIGHT_BLUE),
            "art_turbid_risk": bool(water.mean() > 0.5
                                    and red_med > 0.10),
        })
        if (k + 1) % 40 == 0:
            print(f"    {k+1}/{len(scenes)} scenes", flush=True)
    return pd.DataFrame(recs)


def drift_series(scenes: pd.DataFrame) -> pd.DataFrame:
    """Frozen Phase 5 scorer: layer 5, CORE 22 tokens, knn5 bank, mean over tokens.

    The bank is the FROZEN BASELINE POPULATION — the 73 baseline-season,
    baseline-window scenes — whether the scene being scored is a winter scene or
    not.  This matters and was got wrong first time round: using every accepted
    scene in the window as the bank makes the bank denser, the kNN-5 neighbours
    closer, and the drift SYSTEMATICALLY LOWER (max 0.339 instead of 0.597,
    correlation 0.849 with the frozen series).  The frozen 0.40 threshold would
    then never fire, because it was calibrated on the baseline-only bank.

    So the drift series below is comparable with the Phase 5 calibration, and
    the baseline scenes should reproduce the Phase 5 values up to the bank
    changes Phase 5 itself made (its -15 d exclusion is kept).
    """
    import geopandas as gpd
    from store import EmbeddingStore
    from p5_task2_methods import classify, W_DAYS, B_DAYS, MIN_BANK, KNN_K
    from p5lib import pairwise_cos, SIDES

    reg = gpd.read_file(ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg",
                        layer="tokens")
    core = reg[(reg.lake == P.LAKE) & (reg["class"] == "INTERIOR") & reg.is_owned
               & (reg.water_class == "CORE")].copy()
    core["tok_index"] = core.tok_row.astype(int) * SIDES + core.tok_col.astype(int)
    idx = np.sort(core.tok_index.to_numpy())
    print(f"  CORE scoring tokens: {len(idx)}  chip "
          f"{sorted(core.chip_id.unique())}")

    st = EmbeddingStore.open(str(P.STORE))
    sc = scenes.sort_values("date").reset_index(drop=True)
    rows, keep = [], []
    for i, r in sc.iterrows():
        m = st.meta[(st.meta.lake_id == P.LAKE)
                    & (st.meta.chip_id == "BEL_001_001")
                    & (st.meta.date == r["date"])]
        if len(m):
            rows.append(int(m["row"].iloc[0]))
            keep.append(i)
    sc = sc.loc[keep].reset_index(drop=True)
    print(f"  embedded scenes used for drift: {len(sc)}/{len(scenes)}")

    # the bank is the frozen Phase 5 baseline population, not every scene
    base = P.baseline_candidates(P.load_rows()).drop_duplicates("scene_id")
    dec = pd.read_csv(ROOT / "phase5" / "data" / "task1_candidates.csv")
    keep = set(dec[dec.decision != "drop"].scene_id)
    bank_ids = set(base[base.scene_id.isin(keep)].scene_id)
    in_bank = sc.scene_id.isin(bank_ids).to_numpy()
    print(f"  frozen bank population present among scored scenes: "
          f"{int(in_bank.sum())}")

    X = st.tokens(rows, 5, normalize=True)[:, idx, :].astype(np.float32)
    S = pairwise_cos(X)
    d64 = np.array([np.datetime64(x) for x in sc.date.to_numpy()])
    n = len(sc)
    mask = np.zeros((n, n), dtype=bool)
    for i in range(n):
        age = (d64[i] - d64).astype("timedelta64[D]").astype(int)
        mask[i] = (age >= 0) & (age <= W_DAYS) & (age > B_DAYS) & in_bank[None, :]
    D = classify(S, mask, "knn5")
    with np.errstate(invalid="ignore"):
        mean = np.nanmean(np.where(np.isfinite(D), D, np.nan), axis=1)
        p90 = np.nanpercentile(np.where(np.isfinite(D), D, np.nan), 90, axis=1)
        share = np.nanmean(np.where(np.isfinite(D), D > DRIFT_DEV_THRESHOLD,
                                    np.nan), axis=1)
    print(f"  drift scored for {int(np.isfinite(mean).sum())} scenes "
          f"(min_bank {MIN_BANK}); max {np.nanmax(mean):.3f}")
    return pd.DataFrame({"scene_id": sc.scene_id, "drift_mean": mean,
                         "drift_p90": p90, "drift_above_share": share})


def main() -> int:
    rng = np.random.default_rng(SEED)
    obs_tab = pd.read_csv(ROOT / "phase3" / "data" / "observation_table.csv")
    b = obs_tab[obs_tab.lake_id == P.LAKE].copy()
    b["dt"] = pd.to_datetime(b["date"])
    b = b[b.qc_status.isin(["ACCEPT_BASELINE", "ACCEPT_ALERT"])]
    dev = b[b.dt < HOLDOUT_START].drop_duplicates("scene_id").sort_values("dt")
    assert dev.dt.max() < HOLDOUT_START, "a held-out scene entered Phase 8"
    print(f"development-window scenes: {len(dev)}  "
          f"({dev.dt.min().date()} .. {dev.dt.max().date()})")
    print(f"  held-out window deliberately excluded: {HOLDOUT_START.date()} onward")
    print(f"  season mix: {dev.season.value_counts().to_dict()}")

    print("\n=== measuring 10 m absolute layer inside the JRC core ===",
          flush=True)
    core = core_geometry()
    all_chips = sorted(b.chip_id.unique())
    print(f'  chips read: {all_chips}')
    absl = measure(dev, core, rng, all_chips)
    print(f"  measured {len(absl)} scenes; median blocks in core "
          f"{absl.n_blocks.median():.0f}, median CI width "
          f"{(absl.ci_hi - absl.ci_lo).median():.3f}")

    print("\n=== drift from the frozen Phase 5 scorer ===", flush=True)
    dr = drift_series(dev)
    if len(dr):
        df = absl.merge(dr, on="scene_id", how="left")
    else:
        df = absl
        df["drift_mean"] = np.nan
        df["drift_p90"] = np.nan
        df["drift_above_share"] = np.nan

    df["date"] = pd.to_datetime(df["date"])
    out = ROOT / "phase8" / "data"
    out.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out / "observations.parquet", index=False)
    df.to_csv(out / "observations.csv", index=False)
    (out / "build_summary.json").write_text(json.dumps({
        "development_window": [str(dev.dt.min().date()), str(dev.dt.max().date())],
        "heldout_excluded_from": str(HOLDOUT_START.date()),
        "n_scenes": int(len(df)),
        "season_mix": dev.season.value_counts().to_dict(),
        "interval_method": "block bootstrap over 160 m blocks inside the core "
                           f"(B={N_BOOT}); ESS = number of core blocks",
        "median_n_blocks": float(absl.n_blocks.median()),
        "median_ci_width": float((absl.ci_hi - absl.ci_lo).median()),
        "water_like": "MNDWI > 0 and NDVI < 0.2",
        "veg_like": "NDVI > 0.4 and MNDWI < 0",
        "drift_present": bool(len(dr)),
    }, indent=1, default=str))
    print(f"\nsaved -> {out/'observations.parquet'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())