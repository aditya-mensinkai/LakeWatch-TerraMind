"""Phase 5 Task 5 — the absolute indicator layer (purpose B).

Purpose A (the drift score) tracks *change relative to the recent past*.  Task 2
and Task 4 established that it cannot report *absolute state*: a partial return
toward the bank's state scores LOW by construction, which is why 2023-24 is
invisible to it.  Purpose B is the instrument that carries state, and it is the
only one of the two that can answer "how much of the lake surface is water right
now".

This layer is computed on the chips' native **10 m** pixels, inside lake
geometry, not on 160 m tokens.  That is required rather than convenient: the
review found the 3-4 token inflow/outlet zones cannot carry token-level alerts,
because one token spans the whole channel.

Regions (`phase2/registry/lakewatch.gpkg`, layer `geometries` unless noted):

    CORE        JRC permanent-water core, 0.7753 km2   <- primary
    REFERENCE   OSM reference polygon,    3.1536 km2   <- context; 4.07x CORE
    NE_INFLOW   union of registry tokens labelled NE_INFLOW, inside the envelope
    S_OUTLET    union of registry tokens labelled S_OUTLET, inside the envelope

Pixel classes (indices at 10 m, band medians not required):

    water-like      MNDWI > 0    and NDVI < 0.2
    vegetation-like NDVI  > 0.4  and MNDWI < 0
    other           the remainder

State cuts are placed by **Otsu's method** on the baseline water-like fraction
itself, twice (once pooled, once on the lower group), so the three state classes
are derived from the data rather than chosen to reproduce the regimes a Task 2
analysis had already named.  The cuts are printed with the classes they induce.

Outputs: data/task5_absolute_baseline.csv, task5_zone_by_seasonyear.csv,
         task5_state_thresholds.json, figures/task5_absolute.png
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase4"))
import p5lib as P                                          # noqa: E402

LAKE = "bellandur"
WATER_MNDWI, WATER_NDVI = 0.0, 0.2
VEG_NDVI, VEG_MNDWI = 0.4, 0.0
LAMBDA = {"red": 665.0, "nir": 842.0, "swir1": 1610.0}


# --------------------------------------------------------------------------
def zone_geometries() -> dict[str, object]:
    g = gpd.read_file(str(P.REGISTRY), layer="geometries")
    b = g[g.lake == LAKE]
    out = {
        "CORE": unary_union(b[b.kind == "core"].geometry).buffer(0),
        "REFERENCE": unary_union(b[b.kind == "reference"].geometry).buffer(0),
    }
    envelope = unary_union(b[b.kind == "envelope"].geometry).buffer(0)
    t = gpd.read_file(str(P.REGISTRY), layer="tokens")
    t = t[t.lake == LAKE]
    for zone in ("NE_INFLOW", "S_OUTLET"):
        sel = t[t.sub_zone == zone]
        if not len(sel):
            continue
        out[zone] = unary_union(sel.geometry).buffer(0).intersection(envelope)
    return out


def chip_masks(chip_id: str, zones: dict) -> tuple[dict, object, tuple]:
    with rasterio.open(P.chip_path(chip_id, "20171110")) as d:
        tr, shape = d.transform, (d.height, d.width)
    masks = {}
    for name, geom in zones.items():
        m = rasterize([(geom, 1)], out_shape=shape, transform=tr,
                      fill=0, dtype="uint8").astype(bool)
        if m.any():
            masks[name] = m
    return masks, tr, shape


def indices(dn: np.ndarray) -> dict[str, np.ndarray]:
    """dn is (12, H, W) raw uint16-ish.  Returns reflectance-scale indices."""
    r = dn.astype(np.float32) / 1e4
    b03, b04, b08, b11 = (r[P.IDX["green"]], r[P.IDX["red"]],
                          r[P.IDX["nir"]], r[P.IDX["swir1"]])
    with np.errstate(divide="ignore", invalid="ignore"):
        mndwi = (b03 - b11) / (b03 + b11)
        ndvi = (b08 - b04) / (b08 + b04)
    # Hu (2009) Floating Algae Index
    base = b04 + (b11 - b04) * ((LAMBDA["nir"] - LAMBDA["red"]) /
                                (LAMBDA["swir1"] - LAMBDA["red"]))
    fai = b08 - base
    return {"mndwi": mndwi, "ndvi": ndvi, "fai": fai}


def measure_scenes(scenes: pd.DataFrame, zones: dict, masks_cache: dict) -> pd.DataFrame:
    """One row per scene: pooled 10 m pixel statistics per zone."""
    recs = []
    for _, s in scenes.iterrows():
        accs: dict[str, list] = {}
        for chip_id in sorted(scenes_chips(scenes)):
            if chip_id not in masks_cache:
                masks_cache[chip_id] = chip_masks(chip_id, zones)[0]
            masks = masks_cache[chip_id]
            path = P.chip_path(chip_id, s["date"], lake=LAKE)
            if not path.exists():
                continue
            with rasterio.open(path) as d:
                dn = d.read()
            idx = indices(dn)
            for name, m in masks.items():
                accs.setdefault(name, []).append(
                    (m, idx["mndwi"][m], idx["ndvi"][m], idx["fai"][m]))
        row = {"scene_id": s["scene_id"], "date": s["date"]}
        for name, chunks in accs.items():
            mndwi = np.concatenate([c[1] for c in chunks])
            ndvi = np.concatenate([c[2] for c in chunks])
            fai = np.concatenate([c[3] for c in chunks])
            good = np.isfinite(mndwi) & np.isfinite(ndvi) & np.isfinite(fai)
            mndwi, ndvi, fai = mndwi[good], ndvi[good], fai[good]
            if len(mndwi) == 0:
                continue
            water = (mndwi > WATER_MNDWI) & (ndvi < WATER_NDVI)
            veg = (ndvi > VEG_NDVI) & (mndwi < VEG_MNDWI)
            row.update({
                f"{name}_n_px": int(len(mndwi)),
                f"{name}_water_frac": float(water.mean()),
                f"{name}_veg_frac": float(veg.mean()),
                f"{name}_ndvi_med": float(np.median(ndvi)),
                f"{name}_mndwi_med": float(np.median(mndwi)),
                f"{name}_fai_med": float(np.median(fai)),
                f"{name}_fai_p95": float(np.percentile(fai, 95)),
            })
        recs.append(row)
    return pd.DataFrame(recs)


_CHIPS: list[str] = []


def scenes_chips(scenes: pd.DataFrame) -> list[str]:
    return _CHIPS


# --------------------------------------------------------------------------
def otsu(x: np.ndarray, nbins: int = 128) -> float:
    """1-D Otsu threshold. Label-free: maximises between-class variance."""
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    hist, edges = np.histogram(x, bins=nbins)
    p = hist / hist.sum()
    centres = (edges[:-1] + edges[1:]) / 2
    w0 = np.cumsum(p)
    w1 = 1 - w0
    m0 = np.cumsum(p * centres)
    mt = m0[-1]
    with np.errstate(invalid="ignore", divide="ignore"):
        mu0 = m0 / w0
        mu1 = (mt - m0) / w1
        between = w0 * w1 * (mu0 - mu1) ** 2
    between[~np.isfinite(between)] = -1
    return float(centres[int(np.argmax(between))])


def main() -> int:
    global _CHIPS
    rows = P.load_rows()
    base = P.baseline_candidates(rows).drop_duplicates("scene_id").copy()
    dec = pd.read_csv(P.DATA / "task1_candidates.csv")
    keep = set(dec[dec.decision != "drop"].scene_id)
    base = base[base.scene_id.isin(keep)].sort_values("dt").reset_index(drop=True)
    assert base.dt.max() <= pd.Timestamp(P.BASELINE_END), "non-baseline date in Task 5"

    zones = zone_geometries()
    _CHIPS = sorted(rows.chip_id.unique())
    print(f"lake {LAKE}  chips {_CHIPS}")
    for k, v in zones.items():
        print(f"  zone {k:10s} {v.area/1e6:.4f} km2")

    cache: dict = {}
    df = measure_scenes(base, zones, cache)
    print("\n=== pixel support (median across scenes) ===")
    for name in zones:
        c = f"{name}_n_px"
        if c in df:
            # 1 pixel = 10 m x 10 m = 100 m2 = 1e-4 km2
            print(f"  {name:10s} median {df[c].median():9.0f} px "
                  f"= {df[c].median()*1e-4:.4f} km2   "
                  f"min {df[c].min():.0f}   scenes with data {int(df[c].notna().sum())}")

    # cross-check the 10 m pixel layer against the 160 m token layer (Task 1)
    tc = pd.read_csv(P.DATA / "task1_candidates.csv")
    j = (df[["scene_id", "date", "CORE_water_frac"]]
         .merge(tc[["scene_id", "core_water_frac"]], on="scene_id").dropna())
    j["season_year"] = [str(pd.Timestamp(d).year if pd.Timestamp(d).month >= 10
                            else pd.Timestamp(d).year - 1) for d in j.date]
    print(f"\n=== cross-check vs the token layer (Task 1, 160 m tokens) ===")
    print(f"  n={len(j)}  Spearman "
          f"{j.CORE_water_frac.corr(j.core_water_frac, method='spearman'):+.3f}"
          f"   mean |difference| "
          f"{(j.CORE_water_frac - j.core_water_frac).abs().mean():.4f}")
    print("  season-year medians: 10 m pixel layer vs 160 m token layer")
    print(j.groupby("season_year")[["CORE_water_frac", "core_water_frac"]]
          .median().round(3).to_string())

    # ---- state cuts by Otsu on the baseline water-like fraction, CORE ----
    w = df["CORE_water_frac"].to_numpy(float)
    cut1 = otsu(w)
    lower = w[w <= cut1]
    cut2 = otsu(lower) if len(lower) > 10 else 0.0
    print(f"\n=== state cuts (Otsu on the baseline CORE water-like fraction) ===")
    print(f"  cut1 (open water vs rest)      = {cut1:.3f}")
    print(f"  cut2 (mixed vs covered)        = {cut2:.3f}")

    def state(v):
        if not np.isfinite(v):
            return "UNKNOWN"
        if v >= cut1:
            return "OPEN_WATER"
        if v >= cut2:
            return "MIXED"
        return "COVERED"

    df["CORE_state"] = [state(v) for v in w]
    df["season_year"] = [str(pd.Timestamp(d).year if pd.Timestamp(d).month >= 10
                            else pd.Timestamp(d).year - 1) for d in df.date]
    print(f"  class counts: {df.CORE_state.value_counts().to_dict()}")
    print("\n  state by season-year:")
    piv = pd.crosstab(df.season_year, df.CORE_state)
    print(piv.to_string())

    # ---- zone summary by season-year -------------------------------------
    aggs = {}
    for name in zones:
        c = f"{name}_water_frac"
        if c in df:
            aggs[f"{name}_water_frac"] = "median"
            aggs[f"{name}_veg_frac"] = "median"
            aggs[f"{name}_n_px"] = "median"
    zs = df.groupby("season_year").agg(aggs).round(4)
    zs.to_csv(P.DATA / "task5_zone_by_seasonyear.csv")
    print("\n=== water-like fraction by season-year, every zone ===")
    print(zs.to_string())

    # ---- does purpose B see 2023-24? (it must, or nothing does) ----------
    r3 = df.season_year.isin(["2020", "2021", "2022"])
    r4 = df.season_year.eq("2023")
    print("\n=== purpose B check: does the absolute layer see the recovery? ===")
    for name in zones:
        c = f"{name}_water_frac"
        if c in df:
            print(f"  {name:10s} R3 {df.loc[r3, c].median():.3f} -> "
                  f"R4 {df.loc[r4, c].median():.3f}   "
                  f"delta {df.loc[r4, c].median() - df.loc[r3, c].median():+.3f}")

    df.to_csv(P.DATA / "task5_absolute_baseline.csv", index=False)
    (P.DATA / "task5_state_thresholds.json").write_text(json.dumps({
        "region_primary": "CORE",
        "region_geometry": "JRC permanent-water core, 0.7753 km2",
        "pixel_size_m": 10,
        "pixel_classes": {"water_like": f"MNDWI > {WATER_MNDWI} and NDVI < {WATER_NDVI}",
                          "vegetation_like": f"NDVI > {VEG_NDVI} and MNDWI < {VEG_MNDWI}"},
        "state_cut_open_water": cut1,
        "state_cut_mixed": cut2,
        "cuts_derived_by": "Otsu on the baseline CORE water-like fraction (label-free)",
        "calibrated_on": ["2017-10-01", P.BASELINE_END],
        "heldout_read": False,
    }, indent=1))

    # ---- figure ---------------------------------------------------------
    t = pd.to_datetime(df["date"])
    fig, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    axes[0].plot(t, df.CORE_water_frac, marker="o", ms=3, lw=0.9, label="CORE water-like")
    axes[0].plot(t, df.CORE_veg_frac, marker="s", ms=3, lw=0.9, alpha=0.8,
                 label="CORE vegetation-like")
    if "REFERENCE_water_frac" in df:
        axes[0].plot(t, df.REFERENCE_water_frac, lw=0.8, alpha=0.6,
                     label="REFERENCE water-like (context)")
    axes[0].axhline(cut1, color="crimson", ls="--", lw=1, label=f"OPEN_WATER cut {cut1:.2f}")
    axes[0].axhline(cut2, color="darkorange", ls=":", lw=1, label=f"MIXED cut {cut2:.2f}")
    axes[0].set_ylabel("fraction of 10 m pixels")
    axes[0].legend(fontsize=7, ncol=2)
    axes[0].grid(alpha=0.25)
    axes[0].set_title("Task 5 — absolute indicator layer (purpose B), 10 m pixels, baseline",
                      fontsize=9)
    for name, col in (("NE_INFLOW", "tab:purple"), ("S_OUTLET", "tab:brown")):
        c = f"{name}_water_frac"
        if c in df:
            axes[1].plot(t, df[c], marker="o", ms=3, lw=0.9, color=col,
                         label=f"{name} water-like")
    axes[1].set_ylabel("fraction of 10 m pixels")
    axes[1].legend(fontsize=8)
    axes[1].grid(alpha=0.25)
    axes[1].set_title("minor zones at 10 m (a 160 m token spans these channels whole)",
                      fontsize=9)
    for a in axes:
        for rg, c in {"R1": "#d9edf7", "R2": "#fcf3cf", "R3": "#fadbd8",
                      "R4": "#d5f5e3"}.items():
            sy_r = {"R1": ["2017", "2018"], "R2": ["2019"], "R3": ["2020", "2021", "2022"],
                    "R4": ["2023"]}[rg]
            g = df[df.season_year.isin(sy_r)]
            if len(g):
                a.axvspan(pd.Timestamp(g["date"].min()), pd.Timestamp(g["date"].max()),
                          color=c, alpha=0.55, zorder=0)
    fig.tight_layout()
    fig.savefig(P.FIGS / "task5_absolute.png", dpi=115)
    plt.close(fig)
    print(f"\nsaved -> {P.DATA/'task5_absolute_baseline.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
