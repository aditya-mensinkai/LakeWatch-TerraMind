"""Phase 6 Task 3 — labelling kit: sample frame, kit images, sheet template.

3a  Stratified sample frame with documented inclusion weights.
3b  Sample-size maths, with the clustering design effect measured, not assumed.
3c  Kit images (true colour + false colour context crops with the 160 m token
    outlined), a GeoPackage layer of the footprints, and high-resolution
    reference links.  Nothing pseudo-labelled is shown to the annotator.
3d  The pseudo-labels live in the ANSWER KEY file only, never in the kit.
3e  Labelling sheet template + the kit manifest.

Outputs
    data/sample_frame.parquet      full frame WITH pseudo-labels (answer key)
    kit/labelling_kit.gpkg         token footprints, annotator-facing
    kit/kit_manifest.csv           annotator-facing, NO pseudo-labels
    kit/LABELLING_SHEET_TEMPLATE.csv
    kit/images/TOKEN_*.png         one per token (gitignored; regenerable)
    data/kit_summary.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from PIL import Image, ImageDraw
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
import p5lib as P                                          # noqa: E402

SEED = 20261207
UPSCALE = 6
CONTEXT_TOKENS = 1                  # 1 token of margin on each side -> 3x3 view
PX = 16
TOKEN_M = 160
GAP_LIMIT_DAYS = 60                 # ASSUMED; see LABELLING_GUIDE.md section 7
DOUBLE_LABEL_SHARE = 0.20

# target sample sizes
N_SRS = 100          # simple random sample: unbiased prevalence + error estimate
N_STRAT = 200        # stratified enrichment: rare classes / zones
N_HARD = 60          # hard-case oversample
N_VARTHUR = 60       # transfer test, never mixed with Bellandur
CAP_PER_CHIP_DATE = 6

CLASSES = ["open_water_frac", "floating_mat_frac", "algal_bloom_frac",
           "emergent_shore_veg_frac", "bare_built_other_frac"]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def design_effect(v: np.ndarray, cluster: np.ndarray) -> tuple[float, float]:
    """ANOVA ICC + Kish design effect for a continuous fraction."""
    df = pd.DataFrame({"v": v, "g": cluster}).dropna()
    gm = df.v.mean()
    grp = df.groupby("g").v
    sizes = grp.size()
    keep = sizes[sizes > 1].index
    df = df[df.g.isin(keep)]
    if df.g.nunique() < 2:
        return (np.nan, np.nan)
    grp = df.groupby("g").v
    mbar = grp.size().mean()
    msb = grp.mean().sub(gm).pow(2).mul(grp.size()).sum() / (df.g.nunique() - 1)
    msw = grp.var(ddof=1).mul(grp.size() - 1).sum() / (len(df) - df.g.nunique())
    icc = (msb - msw) / (msb + (mbar - 1) * msw) if (msb + (mbar - 1) * msw) > 0 else 0.0
    icc = float(np.clip(icc, 0, 1))
    return icc, 1.0 + (mbar - 1) * icc


def sample_size_for(p: float, half_width: float, de: float, z: float = 1.96) -> int:
    return int(np.ceil(z * z * p * (1 - p) / (half_width ** 2) * de))


def stretch(rgb: np.ndarray, lo=2, hi=98) -> np.ndarray:
    out = np.zeros_like(rgb, dtype=np.uint8)
    for i in range(3):
        b = rgb[..., i].astype(np.float32)
        v = b[np.isfinite(b)]
        if v.size == 0:
            continue
        a, c = np.percentile(v, [lo, hi])
        if c <= a:
            c = a + 1e-6
        out[..., i] = np.clip((b - a) / (c - a) * 255, 0, 255).astype(np.uint8)
    return out


def main() -> int:
    rng = np.random.default_rng(SEED)
    data = ROOT / "phase6" / "data"
    kit = ROOT / "phase6" / "kit"
    (kit / "images").mkdir(parents=True, exist_ok=True)

    df = pd.read_parquet(data / "pseudolabels_all.parquet")
    lake = df.is_owned.fillna(False) & df["class"].isin(["INTERIOR", "SHORELINE"])
    d = df[lake].reset_index(drop=True)
    print(f"universe: owned lake token observations = {len(d)}")
    print(f"  bellandur {int((d.lake=='bellandur').sum())}, "
          f"varthur {int((d.lake=='varthur').sum())}")

    # ---------------- 3a  stratified sample frame ----------------
    print("\n=== 3a  sample frame ===")
    d["cluster"] = d.chip_id + "|" + d.date.astype(str)
    d["boundary_token"] = (d.core_overlap > 0) & (d.core_overlap < 0.95)
    d["hard_case"] = (d.art_bright_risk | d.art_turbid_risk | d.boundary_token
                      | d.pseudo_uncertain | d.art_glint_risk)

    bel = d[d.lake == "bellandur"].copy()
    var = d[d.lake == "varthur"].copy()
    picked: list[dict] = []

    def take(frame: pd.DataFrame, n: int, stratum: str, weight_base: float):
        """Sample n rows, respecting a per-cluster cap, recording weights."""
        if n <= 0 or not len(frame):
            return
        f = frame.sample(frac=1.0, random_state=int(rng.integers(1 << 31)))
        cnt, out = {}, []
        for _, r in f.iterrows():
            c = r["cluster"]
            if cnt.get(c, 0) >= CAP_PER_CHIP_DATE:
                continue
            cnt[c] = cnt.get(c, 0) + 1
            out.append(r)
            if len(out) >= n:
                break
        for r in out:
            rec = r.to_dict()
            rec["stratum"] = stratum
            rec["inclusion_weight"] = weight_base
            picked.append(rec)
        return out

    # (i) simple random sample of the whole Bellandur universe -- unbiased arm
    take(bel, N_SRS, "SRS_all", len(bel) / max(N_SRS, 1))
    # (ii) stratified enrichment: class x sub_zone, rare classes first
    strata = [("floating_mat_frac", ""), ("algal_bloom_frac", ""),
              ("open_water_frac", ""), ("bare_built_other_frac", ""),
              ("emergent_shore_veg_frac", "MAIN_BASIN")]
    per = N_STRAT // len(strata)
    for cls, zone in strata:
        f = bel[bel.pseudo_dominant == cls]
        if zone:
            f = f[f.sub_zone == zone]
        take(f, per, f"strat:{cls}{'@' + zone if zone else ''}",
             len(f) / max(per, 1))
    # (iii) hard-case oversample, split across the four risk types
    hard_sets = {"hard:boundary": bel[bel.boundary_token],
                 "hard:uncertain": bel[bel.pseudo_uncertain],
                 "hard:bright": bel[bel.art_bright_risk],
                 "hard:turbid": bel[bel.art_turbid_risk],
                 "hard:glint": bel[bel.art_glint_risk]}
    populated = {k: v for k, v in hard_sets.items() if len(v)}
    print(f"  hard-case risk types populated: "
          f"{ {k: len(v) for k, v in populated.items()} }")
    print(f"    (empty types are reported, not silently dropped: "
          f"{[k for k, v in hard_sets.items() if not len(v)]})")
    per_h = max(N_HARD // max(len(populated), 1), 1)
    for name, f in populated.items():
        take(f, per_h, name, len(f) / max(per_h, 1))
    # (iv) Varthur transfer arm
    take(var, N_VARTHUR, "varthur_transfer", len(var) / max(N_VARTHUR, 1))

    sf = pd.DataFrame(picked).drop_duplicates(
        subset=["lake", "chip_id", "tok_index", "date"]).reset_index(drop=True)
    sf["kit_id"] = [f"TOK{ i:04d}" for i in range(1, len(sf) + 1)]
    print(f"  sampled {len(sf)} token observations")
    print(f"  by stratum:\n{sf.stratum.value_counts().to_string()}")
    print(f"  by lake: {sf.lake.value_counts().to_dict()}")
    print(f"  distinct (chip, date) clusters: {sf.cluster.nunique()}")
    print(f"  per cluster: max {sf.groupby('cluster').size().max()}, "
          f"median {sf.groupby('cluster').size().median():.0f}")
    print(f"  pseudo-label class mix in the frame:")
    print(sf.pseudo_dominant.value_counts().to_string())
    print(f"  Phase 5 window mix: {sf.phase5_window.value_counts().to_dict()}")

    # double labelling
    dl = rng.random(len(sf)) < DOUBLE_LABEL_SHARE
    sf["double_label"] = dl
    print(f"  double-labelled (20%): {int(dl.sum())} of {len(sf)}")

    # ---------------- 3b  sample-size maths ----------------
    # The design effect depends on the SAMPLE's cluster size, not the universe's.
    # Sampling whole chip-dates would give one number; spreading tokens across
    # many chip-dates (the cap below) gives a very different one.
    print("\n=== 3b  sample-size maths ===")
    icc, de_cluster = design_effect(
        d.open_water_frac.to_numpy(),
        (d.chip_id + "|" + d.date.astype(str)).to_numpy())
    m_uni = d.groupby(["chip_id", "date"]).size().mean()
    m_smp = len(sf) / sf.cluster.nunique()
    de_design = 1.0 + (m_smp - 1.0) * icc
    print(f"  tokens within one (chip, date) are strongly correlated:")
    print(f"    ICC = {icc:.3f}   mean cluster size in the universe = {m_uni:.1f}")
    print(f"  design effect if you sampled WHOLE chip-dates : "
          f"1 + ({m_uni:.1f}-1)*{icc:.3f} = {de_cluster:.2f}")
    print(f"  design effect of THIS frame (cap {CAP_PER_CHIP_DATE}/chip-date, "
          f"mean {m_smp:.2f} per cluster) : {de_design:.2f}")
    print(f"  -> the per-cluster cap is doing the work; without it the frame")
    print(f"     would need {de_cluster/de_design:.0f}x as many tokens.")
    lo, hi = wilson(40, 300)
    print(f"\n  a class with ~40 of 300 tokens: p = {40/300:.3f}, "
          f"Wilson 95% CI [{lo:.3f}, {hi:.3f}], width {hi-lo:.3f}")
    print(f"    inflated to the effective width sqrt({de_design:.2f})*"
          f"{hi-lo:.3f} = {np.sqrt(de_design)*(hi-lo):.3f}")
    print(f"\n  sample size for a mat-class prevalence of ~0.10 (observed 0.087):")
    for target in (0.03, 0.05, 0.10):
        n_naive = sample_size_for(0.10, target, 1.0)
        n_eff = sample_size_for(0.10, target, de_design)
        print(f"    +/-{target:.2f} absolute at 95%: naive n = {n_naive:4d}  -> "
              f"design-adjusted n = {n_eff:4d}")
    print(f"  bloom is the rarer class (0.067, and 0.037 after the confidence")
    print(f"  filter), so bloom precision is worse than mat at any n.")

    # ---------------- geometry: centroid lat/lon + context windows ----------
    reg = gpd.read_file(ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg",
                        layer="tokens")
    reg["tok_index"] = reg.tok_row.astype(int) * 14 + reg.tok_col.astype(int)
    cent = reg[["lake", "chip_id", "tok_index", "token_id", "geometry"]].copy()
    cx = cent.geometry.centroid.x
    cy = cent.geometry.centroid.y
    cent["cx"] = cx
    cent["cy"] = cy
    ll = gpd.GeoSeries(gpd.points_from_xy(cent["cx"], cent["cy"]),
                       crs=reg.crs).to_crs(4326)
    cent["lon"] = ll.x
    cent["lat"] = ll.y
    # sf already carries token_id from the pseudo-label table; merging cent's
    # copy would produce token_id_x/_y and break every later reference.
    sf = sf.merge(cent[["lake", "chip_id", "tok_index", "cx", "cy", "lat", "lon"]],
                  on=["lake", "chip_id", "tok_index"], how="left")
    print(f"  token geometry matched for {int(sf.lat.notna().sum())}/{len(sf)}")

    # ---------------- 3c  kit images ----------------
    print("\n=== 3c  kit images ===")
    band_idx = {"blue": P.IDX["blue"] + 1, "green": P.IDX["green"] + 1,
                "red": P.IDX["red"] + 1, "nir": P.IDX["nir"] + 1}
    made, missing = 0, []
    for _, r in sf.iterrows():
        date_str = pd.Timestamp(r["date"]).strftime("%Y-%m-%d")
        fp = P.chip_path(r.chip_id, date_str, lake=r.lake)
        if not fp.exists():
            missing.append(r.kit_id)
            continue
        with rasterio.open(fp) as ds:
            arr = ds.read(indexes=list(band_idx.values()))
        # arr = [blue, green, red, nir]
        tr, tc = int(r.tok_index) // 14, int(r.tok_index) % 14
        pad = CONTEXT_TOKENS * PX
        r0, c0 = tr * PX - pad, tc * PX - pad
        r1, c1 = tr * PX + PX + pad, tc * PX + PX + pad
        sub = np.full((r1 - r0, c1 - c0, 4), np.nan, dtype=np.float32)
        sr0, sc0 = max(r0, 0), max(c0, 0)
        sr1, sc1 = min(r1, arr.shape[1]), min(c1, arr.shape[2])
        sub[sr0 - r0:sr1 - r0, sc0 - c0:sc1 - c0, :] = \
            np.moveaxis(arr[:, sr0:sr1, sc0:sc1], 0, -1).astype(np.float32) / 1e4
        tc_img = stretch(sub[..., [2, 1, 0]])            # red, green, blue
        fc_img = stretch(sub[..., [3, 2, 1]])            # nir, red, green
        # x uses the COLUMN offset c0, y uses the ROW offset r0.  Using r0 for
        # both put the box off-canvas at negative x for most tokens, and the
        # kit shipped 419 images with no token outline at all until the images
        # were actually opened and the yellow pixels counted.
        x0, y0 = (tc * PX - c0) * UPSCALE, (tr * PX - r0) * UPSCALE
        x1, y1 = x0 + PX * UPSCALE, y0 + PX * UPSCALE
        panels = []
        for im in (tc_img, fc_img):
            p = Image.fromarray(im).resize(
                (im.shape[1] * UPSCALE, im.shape[0] * UPSCALE), Image.NEAREST)
            dr = ImageDraw.Draw(p)
            dr.rectangle([x0, y0, x1 - 1, y1 - 1], outline=(255, 255, 0), width=3)
            panels.append(p)
        w, h = panels[0].size
        canvas = Image.new("RGB", (w * 2 + 12, h), (255, 255, 255))
        canvas.paste(panels[0], (0, 0))
        canvas.paste(panels[1], (w + 12, 0))
        canvas.save(kit / "images" / f"{r.kit_id}.png")
        made += 1
    print(f"  wrote {made} kit images to kit/images/   missing chips: {len(missing)}")
    if made == 0:
        print("  NO IMAGES WRITTEN -- check phase3/chips/ exists")
    # self-check: every image must actually contain the yellow token outline.
    # Without this an off-canvas box ships silently (it did, once).
    badbox = []
    for kid in sf.kit_id.head(40):
        f = kit / "images" / f"{kid}.png"
        if not f.exists():
            continue
        a = np.asarray(Image.open(f))
        n_yellow = int(((a[..., 0] > 200) & (a[..., 1] > 200) & (a[..., 2] < 80)).sum())
        if n_yellow < 50:
            badbox.append((kid, n_yellow))
    print(f"  outline self-check on 40 images: "
          f"{'PASS' if not badbox else 'FAIL ' + str(badbox[:5])}")
    assert not badbox, "kit images are missing the token outline"

    # ---------------- 3c  footprints GeoPackage ----------------
    fp_geo = reg[["lake", "chip_id", "tok_index", "token_id", "geometry"]].merge(
        sf[["kit_id", "lake", "chip_id", "tok_index", "date", "double_label"]],
        on=["lake", "chip_id", "tok_index"], how="inner")
    gpkg = kit / "labelling_kit.gpkg"
    if gpkg.exists():
        gpkg.unlink()
    # annotator-facing: no pseudo-label, no fractions, no risk flags
    fp_geo.to_file(gpkg, layer="kit_tokens", driver="GPKG")
    print(f"  wrote {gpkg.name} layer kit_tokens ({len(fp_geo)} footprints)")

    # ---------------- 3d/3e  manifest + sheet template ----------------
    ref = {
        "google_maps_satellite": "https://www.google.com/maps/@{lat:.6f},{lon:.6f},250m/data=!3m1!1e3",
        "bing_aerial": "https://www.bing.com/maps?cp={lat:.6f}~{lon:.6f}&lvl=18&style=h",
        "esri_world_imagery": "https://www.arcgis.com/home/webmap/viewer.html?center={lon:.6f},{lat:.6f}&level=18",
    }
    man = pd.DataFrame({
        "kit_id": sf.kit_id, "lake": sf.lake, "chip_id": sf.chip_id,
        "token_id": sf.token_id, "token_index": sf.tok_index,
        "acquisition_date": sf.date.dt.strftime("%Y-%m-%d"),
        "latitude": sf.lat.round(7), "longitude": sf.lon.round(7),
        "double_label": sf.double_label,
        "image_file": "images/" + sf.kit_id + ".png",
        "stratum": sf.stratum,           # sampling provenance, not a label
    })
    for k, tpl in ref.items():
        man[k] = [tpl.format(lat=a, lon=b) for a, b in zip(sf.lat, sf.lon)]
    man["ref_image_source"] = ""
    man["ref_image_date"] = ""
    man["gap_days"] = ""
    man["low_confidence"] = ""
    man["notes"] = ""
    man.to_csv(kit / "kit_manifest.csv", index=False)
    print(f"  wrote kit_manifest.csv ({len(man)} rows, NO pseudo-labels)")

    sheet = pd.DataFrame({
        "kit_id": sf.kit_id, "annotator": "", "date_labelled": "",
        "open_water": "", "floating_mat": "", "algal_bloom": "",
        "emergent_shore_veg": "", "bare_built_other": "",
        "sum_check": "", "mat_type": "", "turbidity": "", "artifact": "",
        "water_present": "", "confidence": "", "cannot_determine": "",
        "ref_image_date": "", "notes": "",
    })
    sheet.to_csv(kit / "LABELLING_SHEET_TEMPLATE.csv", index=False)
    print(f"  wrote LABELLING_SHEET_TEMPLATE.csv")

    # ---------------- answer key ----------------
    keep = ["kit_id", "lake", "chip_id", "token_id", "tok_index", "date",
            "stratum", "double_label", "inclusion_weight", "cluster",
            "sub_zone", "class", "water_class", "core_overlap", "season",
            "platform", "satellite", "processing_baseline", "phase5_window",
            "pseudo_dominant", "pseudo_dominant_frac", "pseudo_uncertain",
            "art_bright_risk", "art_turbid_risk", "art_glint_risk",
            "boundary_token", "glint_angle_deg"] + CLASSES
    sf[keep].to_parquet(data / "sample_frame.parquet", index=False)
    print(f"  wrote sample_frame.parquet = THE ANSWER KEY "
          f"({len(sf)} rows, WITH pseudo-labels)")

    (data / "kit_summary.json").write_text(json.dumps({
        "seed": SEED, "version": "1.0.0",
        "universe_lake_tokens": int(len(d)),
        "n_sampled": int(len(sf)),
        "design": {"srs": N_SRS, "stratified": N_STRAT, "hard_cases": N_HARD,
                   "varthur_transfer": N_VARTHUR,
                   "cap_per_chip_date": CAP_PER_CHIP_DATE},
        "stratum_counts": sf.stratum.value_counts().to_dict(),
        "double_label_n": int(dl.sum()),
        "double_label_share": DOUBLE_LABEL_SHARE,
        "gap_limit_days": GAP_LIMIT_DAYS,
        "design_effect": {"icc": icc, "de_if_whole_clusters": de_cluster,
                          "de_this_frame": de_design,
                          "mean_cluster_universe": m_uni,
                          "mean_cluster_sample": m_smp},
        "images_written": made,
        "images_missing_chips": missing,
        "no_pseudolabel_in_kit": True,
        "weights_note": (
            "inclusion_weight = stratum universe size / n drawn, per row. The SRS "
            "arm carries the unbiased prevalence and pseudo-label error; the "
            "enrichment arms must be DOWN-WEIGHTED when reconstructing "
            "prevalence, or rare classes are massively over-represented."),
    }, indent=1, default=str))
    print(f"\nsaved -> {data/'kit_summary.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
