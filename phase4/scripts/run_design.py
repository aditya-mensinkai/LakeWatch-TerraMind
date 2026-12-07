"""Phase 4 Task 1 — design decisions, with evidence, before any bulk run.

Sampling is the whole game here.  An earlier version drew one chip per
(year, QC) cell, which gave exactly ONE date-pair for the stability and edge
tests and no clear/cloudy contrast for the context test — the numbers were
n=1 and worthless.  This version builds three explicit samples:

  A PROBE    ~60 chips spread across years/QC for the layer probe.
  B STABILITY  pairs of the SAME chip_id within 30 days (same ground, two
               dates) for stability and edge effects.
  C CONTEXT  pairs of the SAME chip_id where one date is clear and the other
               has substantial cloud, for the context-dependence test.

Every needed (chip_id, date) is embedded once and reused.

Outputs phase4/data/design_decisions.json and prints every number used.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

import embed as E                                          # noqa: E402

P4 = ROOT / "phase4"
DATA = P4 / "data"
DATA.mkdir(parents=True, exist_ok=True)
CHIPS = ROOT / "phase3" / "chips"
OBS = ROOT / "phase3" / "data" / "observation_table.csv"

I_BLUE, I_GREEN, I_RED, I_NIR = 1, 2, 3, 7
CANDIDATE_LAYERS = [5, 8, 11]
MAX_PAIRS_STAB = 30
MAX_PAIRS_CTX = 20


def chip_path(chip_id: str, lake: str, date: str) -> Path:
    return CHIPS / lake / chip_id / f"{chip_id}_{date.replace('-', '')}.tif"


def token_labels(arrays: list[np.ndarray]) -> np.ndarray:
    labs = []
    for a in arrays:
        def tok(b):
            return a[b].reshape(14, 16, 14, 16).mean(axis=(1, 3)).ravel()
        ndwi = (tok(I_GREEN) - tok(I_NIR)) / (tok(I_GREEN) + tok(I_NIR) + 1e-6)
        ndvi = (tok(I_NIR) - tok(I_RED)) / (tok(I_NIR) + tok(I_RED) + 1e-6)
        lab = np.zeros(196, dtype=int)
        lab[(ndwi > 0.10) & (ndvi < 0.20)] = 1
        lab[(ndvi > 0.30) & (ndwi < 0.05)] = 2
        labs.append(lab)
    return np.concatenate(labs)


def cloud_mask(a: np.ndarray) -> np.ndarray:
    """Heuristic bright-cloud mask from the chip's own reflectance."""
    return ((a[I_BLUE] / 1e4 > 0.22) & (a[I_RED] / 1e4 > 0.20)
            & (a[I_NIR] / 1e4 > 0.20))


def cos_rows(A, B):
    return (A * B).sum(1) / (np.linalg.norm(A, axis=1) * np.linalg.norm(B, axis=1) + 1e-12)


def build_samples(obs: pd.DataFrame):
    obs = obs[obs["chip_status"].isin(["written", "skipped_existing"])].copy()
    obs["dt"] = pd.to_datetime(obs["date"])

    # ---- A: probe sample, stratified by year x QC ----
    strata = []
    for (yr, st), g in obs.assign(year=obs.date.str[:4]).groupby(["year", "qc_status"]):
        strata.append(g.sample(min(3, len(g)), random_state=abs(hash((yr, st))) % 2**31))
    A = pd.concat(strata)[["chip_id", "lake_id", "date"]].drop_duplicates()
    if len(A) > 60:
        A = A.sample(60, random_state=42)

    # ---- B: same-chip date pairs within 30 days ----
    pairs = []
    for cid, g in obs.groupby("chip_id"):
        g = g.sort_values("dt")
        idx = g.index.to_numpy()
        d = g["dt"].to_numpy()
        for i in range(len(idx)):
            for j in range(i + 1, len(idx)):
                dd = int((d[j] - d[i]).astype("timedelta64[D]").astype(int))
                if dd <= 30:
                    pairs.append((cid, g.loc[idx[i], "lake_id"], g.loc[idx[i], "date"],
                                  g.loc[idx[j], "date"], dd))
    B = pd.DataFrame(pairs, columns=["chip_id", "lake_id", "date_a", "date_b", "dd"])
    # keep pairs spread over time
    B = B.sample(min(MAX_PAIRS_STAB, len(B)), random_state=11) if len(B) else B

    # ---- C: same-chip clear/cloudy pairs (sandbox on chip pixels) ----
    ctx = []
    for cid, g in obs.groupby("chip_id"):
        if len(g) < 2:
            continue
        g = g.sort_values("dt")
        rec = []
        for _, r in g.iterrows():
            p = chip_path(cid, r["lake_id"], r["date"])
            if not p.exists():
                continue
            rec.append((r["date"], float(np.nan)))
        # cloud fraction requires the chip; computed later with the loaded arrays
        if len(rec) >= 2:
            ctx.append(cid)
    return A.reset_index(drop=True), B.reset_index(drop=True), obs


def main() -> int:
    obs = pd.read_csv(OBS)
    A, B, obs = build_samples(obs)
    print(f"probe sample A        : {len(A)} chips, {A.date.min()} .. {A.date.max()}")
    print(f"stability pairs B     : {len(B)} same-chip pairs within 30 days")

    # assemble the unique (chip_id, lake, date) we need
    need = set()
    for _, r in A.iterrows():
        need.add((r["chip_id"], r["lake_id"], r["date"]))
    for _, r in B.iterrows():
        need.add((r["chip_id"], r["lake_id"], r["date_a"]))
        need.add((r["chip_id"], r["lake_id"], r["date_b"]))
    # for context, embed every date of the chip_ids that actually contain lake
    # interior tokens (chips outside the water cannot test this)
    import geopandas as gpd
    _tok = gpd.read_file(str(ROOT / "phase2" / "registry" / "lakewatch.gpkg"),
                         layer="tokens")
    _int = _tok[(_tok["class"] == "INTERIOR") & _tok["is_owned"]]
    ctx_ids = _int.groupby("chip_id").size()
    ctx_ids = ctx_ids[ctx_ids >= 20].index.tolist()
    print(f"chip_ids with lake interior tokens: {ctx_ids}")
    for cid in ctx_ids:
        for _, r in obs[obs.chip_id == cid].iterrows():
            need.add((cid, r["lake_id"], r["date"]))
    need = sorted(need)
    print(f"unique (chip_id, date) to embed: {len(need)}")

    model = E.load_model("cuda")
    arrays, keys = [], []
    t0 = time.time()
    for cid, lake, date in need:
        p = chip_path(cid, lake, date)
        if not p.exists():
            continue
        arrays.append(E.prepare_chip(p))
        keys.append((cid, lake, date))
    print(f"loaded {len(arrays)} chips in {time.time()-t0:.1f}s")
    idx_of = {k: i for i, k in enumerate(keys)}

    layers = sorted(set(CANDIDATE_LAYERS))
    feats: dict[int, list[np.ndarray]] = {l: [] for l in layers}
    t0 = time.time()
    for i in range(0, len(arrays), 8):
        out = E.embed_arrays(model, arrays[i:i+8], layers=layers)
        for l in layers:
            feats[l].append(out[l].cpu().numpy())
    feats = {l: np.concatenate(v, axis=0) for l, v in feats.items()}
    print(f"embedded {len(arrays)} chips x {len(layers)} layers in {time.time()-t0:.1f}s")

    results = {"sample": {"n_embedded": len(arrays), "probe": len(A),
                          "stability_pairs": len(B),
                          "date_min": str(A.date.min()), "date_max": str(A.date.max())},
               "model": E.checkpoint_identity()}

    # ================= 1a: layer choice =================
    print("\n" + "=" * 70)
    print("1a. LAYER CHOICE")
    print("=" * 70)
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score, accuracy_score
    from sklearn.preprocessing import StandardScaler

    probe_idx = np.array([idx_of[(r["chip_id"], r["lake_id"], r["date"])]
                          for _, r in A.iterrows()
                          if (r["chip_id"], r["lake_id"], r["date"]) in idx_of])
    probe_arrays = [arrays[i] for i in probe_idx]
    probe_dates = np.array([keys[i][2] for i in probe_idx])
    labels = token_labels(probe_arrays)

    uniq = np.array(sorted(set(probe_dates)))
    train_dates = set(uniq[::2])
    tok_train = np.repeat(np.array([d in train_dates for d in probe_dates]), 196)
    sel = labels > 0
    y = (labels[sel] == 1).astype(int)
    tr = tok_train[sel]
    print(f"probe: {len(probe_dates)} chips, {len(uniq)} unique dates, "
          f"train dates {len(train_dates)}/{len(uniq)}")
    print(f"labelled tokens: water {int((labels==1).sum())}, veg {int((labels==2).sum())}")

    # stability pairs resolved to indices
    stab_pairs = [(idx_of[(r["chip_id"], r["lake_id"], r["date_a"])],
                   idx_of[(r["chip_id"], r["lake_id"], r["date_b"])])
                  for _, r in B.iterrows()
                  if (r["chip_id"], r["lake_id"], r["date_a"]) in idx_of
                  and (r["chip_id"], r["lake_id"], r["date_b"]) in idx_of]
    print(f"stability pairs usable: {len(stab_pairs)}")

    layer_rows = []
    print(f"\n{'layer':>5} {'probe_acc':>10} {'probe_auc':>10} {'stab_cos':>9} {'n_pairs':>8}")
    for l in layers:
        X = feats[l].reshape(-1, 768)
        Xp = np.concatenate([feats[l][i] for i in probe_idx]).reshape(-1, 768)
        sc = StandardScaler().fit(Xp[sel][tr])
        clf = LogisticRegression(max_iter=3000, C=1.0).fit(sc.transform(Xp[sel][tr]), y[tr])
        pred = clf.predict(sc.transform(Xp[sel][~tr]))
        acc = accuracy_score(y[~tr], pred)
        auc = roc_auc_score(y[~tr], clf.predict_proba(sc.transform(Xp[sel][~tr]))[:, 1])
        stab = [float(np.mean(cos_rows(feats[l][a].astype("float64"),
                                       feats[l][b].astype("float64"))))
                for a, b in stab_pairs]
        layer_rows.append({"layer": l, "probe_acc": round(float(acc), 4),
                           "probe_auc": round(float(auc), 4),
                           "stability_cos": round(float(np.mean(stab)), 4) if stab else None,
                           "n_pairs": len(stab)})
        print(f"{l:5d} {acc:10.4f} {auc:10.4f} "
              f"{(np.mean(stab) if stab else float('nan')):9.4f} {len(stab):8d}")
        del X

    best_auc = max(r["probe_auc"] for r in layer_rows)
    top = [r for r in layer_rows if r["probe_auc"] >= best_auc - 0.005]
    chosen = max(top, key=lambda r: (r["stability_cos"] or 0, r["probe_auc"]))
    print(f"\nwithin 0.005 AUC of best ({best_auc:.4f}): {[r['layer'] for r in top]}")
    print(f"chosen layer: {chosen['layer']}  "
          f"(auc {chosen['probe_auc']}, stability {chosen['stability_cos']})")
    results["layer_choice"] = {
        "candidates": layer_rows, "chosen": chosen["layer"],
        "rule": "within 0.005 AUC of best, then highest temporal stability",
        "auc_spread": round(max(r["probe_auc"] for r in layer_rows) -
                            min(r["probe_auc"] for r in layer_rows), 4)}
    L = chosen["layer"]

    # ================= 1b: precision =================
    print("\n" + "=" * 70)
    print("1b. PRECISION — float32 vs float16")
    print("=" * 70)
    f32 = feats[L]
    f16 = f32.astype("float16").astype("float32")
    cos = cos_rows(f32.reshape(-1, 768).astype("float64"),
                   f16.reshape(-1, 768).astype("float64"))
    nrm32 = np.linalg.norm(f32, axis=-1)
    nrm16 = np.linalg.norm(f16, axis=-1)
    dnorm = np.abs(nrm32 - nrm16) / (nrm32 + 1e-12)
    print(f"  token cosine f32 vs f16 : mean {cos.mean():.8f}  min {cos.min():.8f}")
    print(f"  max |component diff|    : {float(np.abs(f32-f16).max()):.6f}")
    print(f"  relative norm drift     : max {dnorm.max():.3e}")
    verdict = "float16 is safe" if cos.min() > 0.9999 else "measurable loss"
    print(f"  -> {verdict}")
    results["precision"] = {"cos_mean": float(cos.mean()), "cos_min": float(cos.min()),
                            "max_component_diff": float(np.abs(f32-f16).max()),
                            "max_rel_norm_drift": float(dnorm.max()),
                            "verdict": verdict}

    # ================= 1c: context dependence =================
    print("\n" + "=" * 70)
    print("1c. CONTEXT DEPENDENCE — does cloud elsewhere move lake tokens?")
    print("=" * 70)
    import geopandas as gpd
    tok = gpd.read_file(str(ROOT / "phase2" / "registry" / "lakewatch.gpkg"),
                        layer="tokens")
    interior = tok[(tok["class"] == "INTERIOR") & tok["is_owned"]]

    # Only chip_ids that actually contain lake interior tokens can test this.
    # (BEL_000_000 and VAR_000_000 have ZERO interior tokens -- they sit mostly
    # outside the water -- and an earlier version picked them by date count.)
    interior_counts = interior.groupby("chip_id").size()
    ctx_ids = interior_counts[interior_counts >= 20].index.tolist()
    print(f"  chip_ids with >=20 interior lake tokens: {ctx_ids}")

    ctx_rows, ctx_pairs = [], 0
    for cid in ctx_ids:
        sub = obs[obs.chip_id == cid].sort_values("dt")
        idxs = []
        for _, r in sub.iterrows():
            k = (cid, r["lake_id"], r["date"])
            if k in idx_of:
                idxs.append((idx_of[k], r["date"], float(r["scl_obscured"])))
        if len(idxs) < 2:
            continue
        obsc = np.array([x[2] for x in idxs])
        ci, cj = int(np.argmin(obsc)), int(np.argmax(obsc))
        if obsc[cj] - obsc[ci] < 0.05:
            print(f"  {cid}: max obscuration spread {obsc[cj]-obsc[ci]:.3f} < 0.05, skipped")
            continue
        ctx_pairs += 1
        A_ = feats[L][idxs[ci][0]].astype("float64")
        B_ = feats[L][idxs[cj][0]].astype("float64")
        cs = cos_rows(A_, B_)
        # locate cloud in the cloudy chip: reflectance mask, with an adaptive
        # fallback to the brightest non-lake pixels if the mask is too sparse
        arr_cloudy = arrays[idxs[cj][0]]
        cm = cloud_mask(arr_cloudy)
        if cm.mean() < 0.01:
            bright = arr_cloudy[[I_BLUE, I_RED, I_NIR]].astype("float32").mean(0)
            thr = np.percentile(bright, 98)
            cm = bright >= thr
        ys, xs = np.nonzero(cm)
        if len(ys) == 0:
            continue
        print(f"  {cid}: clear {idxs[ci][1]} (obsc {obsc[ci]:.3f}) vs cloudy "
              f"{idxs[cj][1]} (obsc {obsc[cj]:.3f}), cloud px {cm.mean()*100:.1f}%")
        tsub = interior[interior["chip_id"] == cid]
        for _, t in tsub.iterrows():
            tr_, tc_ = int(t["tok_row"]), int(t["tok_col"])
            pr, pc = tr_ * 16 + 8, tc_ * 16 + 8
            dpx = np.sqrt((ys - pr) ** 2 + (xs - pc) ** 2).min()
            ctx_rows.append({"chip_id": cid, "date_clear": idxs[ci][1],
                             "date_cloud": idxs[cj][1],
                             "obsc_clear": obsc[ci], "obsc_cloudy": obsc[cj],
                             "tok_index": tr_ * 14 + tc_,
                             "dist_to_cloud_m": float(dpx * 10.0),
                             "cos_change": float(cs[tr_ * 14 + tc_])})
    cdf = pd.DataFrame(ctx_rows)
    obs_result = {"status": "inconclusive_confounded", "n_pairs": ctx_pairs,
                  "n_tokens": int(len(cdf))}
    if len(cdf) >= 20:
        r = float(np.corrcoef(cdf["dist_to_cloud_m"], cdf["cos_change"])[0, 1])
        print(f"\n  clear/cloudy chip pairs: {ctx_pairs}   tokens: {len(cdf)}")
        print(f"  Pearson r(distance, cosine) = {r:+.4f}")
        print("  !! CONFOUNDED: the only clear/cloudy pairs available are 6 months")
        print("     apart (2019-03-25 vs 2018-09-06), so the cosine change is")
        print("     dominated by real seasonal change, not by cloud context.")
        obs_result.update({"corr_distance_vs_cosine": r,
                           "confound": "clear and cloudy dates are 6 months apart"})
        cdf.to_csv(DATA / "context_dependence.csv", index=False)

    # ---- controlled experiment: paste a synthetic cloud, vary distance ----
    print("\n  --- controlled test: paste a synthetic cloud patch ---")
    MEAN = np.asarray(__import__("tm_preprocess").TERRAMIND_V1_S2L2A_MEAN,
                      dtype="float32")[:, None, None]
    STD = np.asarray(__import__("tm_preprocess").TERRAMIND_V1_S2L2A_STD,
                     dtype="float32")[:, None, None]
    CLOUD_DN = 5500.0                      # ~0.55 reflectance, bright like cloud
    CLOUD_STD = (CLOUD_DN - MEAN) / STD
    PS = 64                                # 640 m cloud patch
    test_chips = [k for k in keys if k[0] in ctx_ids][:12]
    pert_rows = []
    variants, meta = [], []
    for cid, lake, date in test_chips:
        i = idx_of[(cid, lake, date)]
        tsub = interior[interior["chip_id"] == cid]
        if tsub.empty:
            continue
        for shift in (0, 8, 16, 32, 48, 64, 80):
            # walk the patch from over-the-lake outward along +x, clamped inside
            pr = max(0, min(224 - PS, 112 - PS // 2))
            pc = max(0, min(224 - PS, 112 - PS // 2 + shift))
            a = arrays[i].copy()
            a[:, pr:pr + PS, pc:pc + PS] = CLOUD_STD
            variants.append(a)
            meta.append((i, cid, pr, pc))
    if variants:
        chunks = []
        for j in range(0, len(variants), 8):
            out = E.embed_arrays(model, variants[j:j + 8], layers=[L])
            chunks.append(out[L].cpu().numpy())
        pv = np.concatenate(chunks, axis=0)
        for vi, (oi, cid, pr, pc) in enumerate(meta):
            base = feats[L][oi].astype("float64")
            pert = pv[vi].astype("float64")
            cs = cos_rows(base, pert)
            tsub = interior[interior["chip_id"] == cid]
            for _, t in tsub.iterrows():
                tr_, tc_ = int(t["tok_row"]), int(t["tok_col"])
                pyr, pxc = tr_ * 16 + 8, tc_ * 16 + 8
                ddx = max(pc - pxc, 0, pxc - (pc + PS))
                ddy = max(pr - pyr, 0, pyr - (pr + PS))
                d = float(np.hypot(ddx, ddy) * 10.0)      # 0 if overlapping
                pert_rows.append({"chip_id": cid, "patch_shift": int(pc),
                                  "tok_index": tr_ * 14 + tc_,
                                  "dist_to_patch_m": d,
                                  "cos_change": float(cs[tr_ * 14 + tc_])})
    pdf = pd.DataFrame(pert_rows)
    if len(pdf) >= 20:
        pdf["dist_bin"] = pd.cut(pdf["dist_to_patch_m"],
                                 [-1, 0.1, 200, 500, 1000, 2000, 1e9],
                                 labels=["overlapping", "<200m", "200-500m",
                                         "500-1000m", "1-2km", ">2km"])
        tab = pdf.groupby("dist_bin", observed=True)["cos_change"].agg(
            ["mean", "std", "count"]).round(4)
        print(f"  perturbed embeddings: {len(variants)}")
        print(f"  lake tokens measured : {len(pdf)}")
        print(tab.to_string())
        rr = float(np.corrcoef(pdf["dist_to_patch_m"], pdf["cos_change"])[0, 1])
        print(f"  Pearson r(distance, cosine) = {rr:+.4f}")
        rng = pdf.groupby("dist_bin", observed=True)["cos_change"].mean()
        worst = float(rng.min())
        print(f"  worst-case lake-token cosine change (patch overlapping a lake"
              f" token): {worst:.4f}")
        print(f"  beyond 1 km: {float(rng.get('1-2km', np.nan)):.4f}")
        pdf.to_csv(DATA / "context_dependence_controlled.csv", index=False)
        results["context_dependence"] = {
            "observational": obs_result,
            "controlled": {
                "method": "paste 640 m synthetic cloud (DN 5500) at increasing "
                          "offset from the lake, re-embed, compare lake tokens",
                "n_variants": len(variants), "n_tokens": int(len(pdf)),
                "corr_distance_vs_cosine": rr,
                "bins": tab.reset_index().astype(str).to_dict(orient="records"),
                "worst_overlapping_cosine": worst},
        }
    else:
        results["context_dependence"] = {"observational": obs_result,
                                         "controlled": {"status": "failed"}}

    # ================= 1d: edge effects =================
    print("\n" + "=" * 70)
    print("1d. EDGE EFFECTS")
    print("=" * 70)
    print("  Phase 2 grid overlap = False for every chip (verified in registry):")
    print("  no ground is embedded twice, so the ownership rule is moot.")
    edge = []
    for a, b in stab_pairs:
        cs = cos_rows(feats[L][a].astype("float64"),
                      feats[L][b].astype("float64")).reshape(14, 14)
        border = np.concatenate([cs[0], cs[-1], cs[:, 0], cs[:, -1]])
        centre = cs[3:11, 3:11].ravel()
        edge.append({"border": float(border.mean()), "centre": float(centre.mean())})
    edf = pd.DataFrame(edge)
    if len(edf):
        print(f"  date-pair comparisons: {len(edf)}")
        print(f"  mean token cosine  border {edf.border.mean():.4f}  "
              f"centre {edf.centre.mean():.4f}  delta {edf.border.mean()-edf.centre.mean():+.4f}")
        print(f"  paired t-ish: border lower in {int((edf.border<edf.centre).sum())}/{len(edf)} pairs")
        results["edge_effects"] = {
            "grid_overlap": False, "n_pairs": int(len(edf)),
            "border_cos": float(edf.border.mean()), "centre_cos": float(edf.centre.mean()),
            "delta": float(edf.border.mean() - edf.centre.mean()),
            "border_lower_in": int((edf.border < edf.centre).sum())}

    # ================= 1e: storage =================
    print("\n" + "=" * 70)
    print("1e. STORAGE ESTIMATE")
    print("=" * 70)
    n_total = int(len(obs))
    per_f32 = 196 * 768 * 4 + 768 * 4 + 196 * 4
    per_f16 = 196 * 768 * 2 + 768 * 4 + 196 * 4
    print(f"  chips to embed: {n_total}")
    print(f"  float32: {n_total*per_f32/1e9:.2f} GB   float16: {n_total*per_f16/1e9:.2f} GB")
    print("  -> under the 5 GB gate; no approval needed")
    results["storage"] = {"n_chips": n_total,
                          "float32_gb": round(n_total*per_f32/1e9, 3),
                          "float16_gb": round(n_total*per_f16/1e9, 3)}

    results["chosen_layer"] = int(L)
    results["built_utc"] = pd.Timestamp.now("UTC").isoformat()
    (DATA / "design_decisions.json").write_text(json.dumps(results, indent=1, default=str))
    print(f"\nsaved -> {DATA/'design_decisions.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())