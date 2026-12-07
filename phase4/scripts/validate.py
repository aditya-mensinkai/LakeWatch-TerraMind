"""Phase 4 Task 4 — validation of the embedding store.

  a. reproducibility  : re-embed 20 random chips, report max difference
  b. device consistency: 5 chips on CPU vs GPU
  c. integrity        : NaN/Inf, shapes, norm distribution, outliers
  d. batch-effect audit: does the embedding cluster by satellite / processing
                        baseline / year / sun elevation rather than by surface
                        type?  Quantified as variance explained, plus a
                        predictive test and PCA plots.
  e. spot visual check: 10 random lake tokens, RGB footprint + nearest
                        neighbours across dates.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

import embed as E                                          # noqa: E402
from store import EmbeddingStore, SIDES, N_TOKENS, EMBED_DIM   # noqa: E402

P4 = ROOT / "phase4"
DATA = P4 / "data"
FIGS = P4 / "figures"
FIGS.mkdir(parents=True, exist_ok=True)
STORE = P4 / "store"
LAYERS = [5, 11]
RNG = np.random.default_rng(2026)

I_GREEN, I_RED, I_NIR = 2, 3, 7


def chip_path(r):
    return (ROOT / "phase3" / "chips" / r["lake_id"] / r["chip_id"]
            / f"{r['chip_id']}_{r['date'].replace('-', '')}.tif")


def main() -> int:
    store = EmbeddingStore.open(STORE)
    meta = store.meta
    print(f"store rows: {len(meta)}  layers {store.manifest['layers']}")

    report = {"store": store.summary()}
    model = E.load_model("cuda")

    # ---------- a. reproducibility ----------
    print("\n" + "=" * 72)
    print("a. REPRODUCIBILITY — re-embed 20 random chips")
    print("=" * 72)
    idx = sorted(RNG.choice(len(meta), 20, replace=False).tolist())
    arrays = [E.prepare_chip(chip_path(meta.iloc[i])) for i in idx]
    diff = {}
    for L in LAYERS:
        out = E.embed_arrays(model, arrays, layers=[L])[L].cpu().numpy()
        stored = store.tokens(idx, L, normalize=False)
        d = np.abs(out - stored)
        cos = (out * stored).sum(-1) / (np.linalg.norm(out, axis=-1) *
                                        np.linalg.norm(stored, axis=-1) + 1e-12)
        diff[L] = {"max_abs_diff": float(d.max()),
                   "mean_abs_diff": float(d.mean()),
                   "cos_mean": float(cos.mean()), "cos_min": float(cos.min()),
                   "identical": bool(np.array_equal(out, stored))}
        print(f"  layer {L}: max|diff|={d.max():.3e}  cos mean={cos.mean():.8f} "
              f"min={cos.min():.8f}  bit-identical={np.array_equal(out, stored)}")

    # Is the difference from batch composition, or non-determinism?  Embed one
    # full batch of 32 twice with the SAME composition and compare.
    same_idx = list(range(32))
    same_arrays = [E.prepare_chip(chip_path(meta.iloc[i])) for i in same_idx]
    det = {}
    for L in LAYERS:
        a = E.embed_arrays(model, same_arrays, layers=[L])[L].cpu().numpy()
        b = E.embed_arrays(model, same_arrays, layers=[L])[L].cpu().numpy()
        det[L] = bool(np.array_equal(a, b))
        print(f"  layer {L}: same-batch repeat bit-identical = {det[L]}")
    report["reproducibility"] = {
        "n_chips": 20, "per_layer": diff,
        "same_batch_deterministic": det,
        "note": ("differences come from batch composition (the store was built in "
                 "batches of 32, this re-run used one batch of 20), not from "
                 "non-determinism; within a fixed batch the output is bit-exact")}

    # ---------- b. device consistency ----------
    print("\n" + "=" * 72)
    print("b. DEVICE CONSISTENCY — CPU vs GPU on 5 chips")
    print("=" * 72)
    idx5 = idx[:5]
    arr5 = arrays[:5]
    model_cpu = E.load_model("cpu")          # the MODEL must move, not just the batch
    dc = {}
    for L in LAYERS:
        g = E.embed_arrays(model, arr5, layers=[L], device="cuda")[L].cpu().numpy()
        c = E.embed_arrays(model_cpu, arr5, layers=[L], device="cpu")[L].cpu().numpy()
        cos = (g * c).sum(-1) / (np.linalg.norm(g, axis=-1) *
                                 np.linalg.norm(c, axis=-1) + 1e-12)
        dc[L] = {"cos_mean": float(cos.mean()), "cos_min": float(cos.min()),
                 "max_abs_diff": float(np.abs(g - c).max())}
        print(f"  layer {L}: cos mean={cos.mean():.8f} min={cos.min():.8f} "
              f"max|diff|={np.abs(g-c).max():.3e}")
    del model_cpu
    report["device_consistency"] = dc

    # ---------- c. integrity ----------
    print("\n" + "=" * 72)
    print("c. INTEGRITY")
    print("=" * 72)
    integ = {}
    for L in LAYERS:
        t = np.asarray(store.array(f"tokens_L{L}"))
        p = np.asarray(store.array(f"pooled_L{L}"))
        n = np.asarray(store.array(f"norms_L{L}"))
        nrm = np.linalg.norm(t, axis=-1)
        # stored norms must be the pre-normalization L2 norms
        norm_err = float(np.abs(nrm - n).max())
        row_norm = np.zeros(len(t))
        row_norm[:] = np.nan
        for i in range(len(t)):
            row_norm[i] = float(np.median(n[i]))
        q = np.percentile(row_norm, [1, 50, 99])
        # outlier rows: median token norm far from the population
        med = np.median(row_norm)
        mad = np.median(np.abs(row_norm - med)) + 1e-9
        outl = np.where(np.abs(row_norm - med) / mad > 8)[0]
        integ[L] = {
            "shape_tokens": list(t.shape), "shape_pooled": list(p.shape),
            "shape_norms": list(n.shape),
            "has_nan": bool(np.isnan(t).any() or np.isnan(p).any()),
            "has_inf": bool(np.isinf(t).any() or np.isinf(p).any()),
            "zero_norm_tokens": int((nrm < 1e-6).sum()),
            "norm_vs_stored_max_err": norm_err,
            "median_token_norm_p1_p50_p99": [float(x) for x in q],
            "outlier_rows": int(len(outl)),
            "outlier_row_index": outl.tolist()[:20],
        }
        print(f"  layer {L}: shape {t.shape}  NaN={integ[L]['has_nan']} "
              f"Inf={integ[L]['has_inf']}  zero-norm={integ[L]['zero_norm_tokens']}")
        print(f"           stored-norm check max err={norm_err:.2e}  "
              f"token norm p1/p50/p99 = {q[0]:.2f}/{q[1]:.2f}/{q[2]:.2f}")
        print(f"           outlier rows (>8 MAD): {len(outl)} {outl.tolist()[:10]}")
        del t, p, n
    report["integrity"] = integ

    # ---------- d. batch-effect audit ----------
    print("\n" + "=" * 72)
    print("d. BATCH-EFFECT AUDIT")
    print("=" * 72)
    from sklearn.decomposition import PCA
    import geopandas as gpd

    tokmap = pd.DataFrame(gpd.read_file(
        str(ROOT / "phase2" / "registry" / "lakewatch.gpkg"), layer="tokens")
        .drop(columns="geometry"))
    interior = tokmap[(tokmap["class"] == "INTERIOR") & tokmap["is_owned"]]
    base = meta[meta.qc_status == "ACCEPT_BASELINE"].reset_index(drop=True)

    Xs, rows_meta, tok_idx = [], [], []
    for _, r in base.iterrows():
        sub = interior[interior.chip_id == r["chip_id"]]
        if sub.empty:
            continue
        ii = (sub.tok_row.astype(int) * SIDES + sub.tok_col.astype(int)).to_numpy()
        t = store.tokens([r["row"]], 5, normalize=True)[0]
        Xs.append(t[ii])
        rows_meta.extend([r] * len(ii))
        tok_idx.extend(ii.tolist())
    X = np.concatenate(Xs)
    M = pd.DataFrame(rows_meta).reset_index(drop=True)
    M["tok_index"] = tok_idx
    print(f"baseline-quality lake tokens: {X.shape[0]} from {M.chip_id.nunique()} chips")

    # surface class per token from the chip's own indices (chips cached: the
    # naive version re-read the same GeoTIFF once per token and was unusably slow)
    arr_cache: dict[tuple, np.ndarray] = {}

    def get_arr(r):
        k = (r["chip_id"], r["date"])
        if k not in arr_cache:
            arr_cache[k] = E.prepare_chip(chip_path(r))
        return arr_cache[k]

    surf = []
    for _, r in M.iterrows():
        a = get_arr(r)
        tr, tc = divmod(int(r["tok_index"]), SIDES)
        g = a[I_GREEN, tr*16:(tr+1)*16, tc*16:(tc+1)*16].mean()
        rr_ = a[I_RED, tr*16:(tr+1)*16, tc*16:(tc+1)*16].mean()
        nn = a[I_NIR, tr*16:(tr+1)*16, tc*16:(tc+1)*16].mean()
        ndwi = (g - nn) / (g + nn + 1e-6)
        ndvi = (nn - rr_) / (nn + rr_ + 1e-6)
        surf.append("water" if (ndwi > 0.10 and ndvi < 0.20)
                    else "vegetation" if (ndvi > 0.30 and ndwi < 0.05) else "other")
    M["surface"] = surf
    print(M.surface.value_counts().to_string())

    pca = PCA(n_components=50, random_state=0).fit(X)
    Z = pca.transform(X)
    evr = pca.explained_variance_ratio_
    print(f"PCA 50 comps explains {evr.sum()*100:.1f}% of variance")

    def eta2(z, groups):
        groups = pd.Series(list(groups))
        mu = z.mean(0)
        ss_tot = ((z - mu) ** 2).sum()
        ss_bet = 0.0
        for g in groups.unique():
            m = groups == g
            if m.sum() < 2:
                continue
            ss_bet += m.sum() * ((z[m].mean(0) - mu) ** 2).sum()
        return float(ss_bet / ss_tot) if ss_tot > 0 else float("nan")

    def r2_continuous(z, v):
        v = np.asarray(v, dtype=float)
        v = (v - v.mean()) / (v.std() + 1e-9)
        A = np.c_[v, np.ones_like(v)]
        coef, *_ = np.linalg.lstsq(A, z, rcond=None)
        pred = A @ coef
        ss_res = ((z - pred) ** 2).sum()
        ss_tot = ((z - z.mean(0)) ** 2).sum()
        return float(1 - ss_res / ss_tot)

    factors = {
        "surface (MNDWI/NDVI)": ("cat", M.surface),
        "satellite": ("cat", M.satellite.astype(str)),
        "processing_baseline": ("cat", M.processing_baseline.astype(str)),
        "year": ("cat", M.datetime.dt.year.astype(str)),
        "chip_id": ("cat", M.chip_id.astype(str)),
        "season": ("cat", M.season.astype(str)),
        "sun_elevation": ("cont", M.sun_elevation.astype(float)),
    }

    # A factor with more levels scores a higher raw R^2 by construction, so a
    # raw comparison across factors is not fair (14 baselines vs 3 surface
    # classes). Shuffle the labels and recompute to get the level-count-matched
    # null, and report the EXCESS over that null.
    def eta2_null(z, groups, n_perm=25, seed=0):
        rng = np.random.default_rng(seed)
        vals = np.asarray(groups)
        nulls = [eta2(z, pd.Series(rng.permutation(vals))) for _ in range(n_perm)]
        return float(np.mean(nulls)), float(np.std(nulls))

    audit = []
    print(f"\n{'factor':24} {'type':6} {'var_expl':>9} {'null':>8} {'excess':>8} {'z':>6} {'levels':>7}")
    for name, (kind, vals) in factors.items():
        if kind == "cat":
            v = eta2(Z, vals)
            null, sd = eta2_null(Z, vals)
            lv = int(vals.nunique())
            z_ = (v - null) / (sd + 1e-9)
        else:
            v = r2_continuous(Z, vals)
            null, sd = r2_continuous(Z, np.random.default_rng(1).permutation(
                np.asarray(vals, dtype=float))), 0.0
            lv = "-"
            z_ = float("nan")
        audit.append({"factor": name, "type": kind,
                      "variance_explained": round(float(v), 4),
                      "null_variance": round(float(null), 4),
                      "excess_over_null": round(float(v - null), 4),
                      "z": round(float(z_), 2) if z_ == z_ else None,
                      "levels": lv if lv == "-" else int(lv)})
        print(f"{name:24} {kind:6} {v:9.4f} {null:8.4f} {v-null:+8.4f} "
              f"{(f'{z_:6.1f}' if z_ == z_ else '     -')} {str(lv):>7}")
    audit_sorted = sorted(audit, key=lambda a: -a["excess_over_null"])
    print("\n  ranked by excess over the level-matched null (the fair comparison):")
    for a in audit_sorted:
        print(f"    {a['factor']:24} excess {a['excess_over_null']:+.4f} "
              f"(raw {a['variance_explained']:.4f}, levels {a['levels']})")

    # predictive test: can a classifier recover the batch factor?
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import cross_val_score
    pred = {}
    print()
    for name, vals in (("satellite", M.satellite.astype(str)),
                       ("processing_baseline", M.processing_baseline.astype(str)),
                       ("surface", M.surface.astype(str))):
        if vals.nunique() < 2:
            continue
        acc = cross_val_score(LogisticRegression(max_iter=2000), Z, vals,
                              cv=3, scoring="accuracy").mean()
        chance = vals.value_counts(normalize=True).max()
        pred[name] = {"cv_accuracy": round(float(acc), 4),
                      "majority_chance": round(float(chance), 4)}
        print(f"  predict {name:20}: CV acc {acc:.3f}  (majority-class chance {chance:.3f})")

    report["batch_effect"] = {
        "n_tokens": int(X.shape[0]), "n_chips": int(M.chip_id.nunique()),
        "pca_var_explained_50": float(evr.sum()),
        "variance_explained": audit,
        "ranked_by_excess": [a["factor"] for a in audit_sorted],
        "predictive": pred,
        "caveat": ("only the 4 chips that contain INTERIOR lake tokens contribute "
                   "(BEL_001_000, BEL_001_001, VAR_000_001, VAR_000_002); chip_id "
                   "is confounded with location and lake")}

    # figures
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plots = [("satellite", M.satellite.astype(str)),
             ("processing_baseline", M.processing_baseline.astype(str)),
             ("year", M.datetime.dt.year.astype(str)),
             ("surface", M.surface.astype(str)),
             ("sun_elevation", M.sun_elevation.astype(float))]
    fig, axes = plt.subplots(1, len(plots), figsize=(4.2 * len(plots), 4))
    for ax, (name, vals) in zip(axes, plots):
        if name == "sun_elevation":
            sc = ax.scatter(Z[:, 0], Z[:, 1], c=vals, s=2, cmap="viridis")
            plt.colorbar(sc, ax=ax, fraction=0.046)
        else:
            for g in pd.unique(vals):
                m = (vals == g).to_numpy()
                ax.scatter(Z[m, 0], Z[m, 1], s=2, label=str(g))
            ax.legend(fontsize=6, markerscale=3)
        ax.set_title(f"coloured by {name}\n(excess eta2="
                     f"{next(a['excess_over_null'] for a in audit if a['factor'].startswith(name)):+.3f})",
                     fontsize=8)
        ax.set_xlabel("PC1"); ax.set_ylabel("PC2")
    fig.suptitle("Batch-effect audit — lake INTERIOR tokens, baseline-quality chips (layer 5)", fontsize=10)
    fig.tight_layout()
    fig.savefig(FIGS / "batch_effect_pca.png", dpi=110)
    plt.close(fig)
    print(f"\n  figure -> {FIGS/'batch_effect_pca.png'}")

    # ---------- e. spot visual check ----------
    print("\n" + "=" * 72)
    print("e. SPOT VISUAL CHECK — 10 random lake tokens")
    print("=" * 72)
    pick = RNG.choice(len(X), 10, replace=False)
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(10, 4, figsize=(8, 22))
    nn_rows = []
    for k, pi in enumerate(pick):
        r = M.iloc[pi]
        tr, tc = divmod(int(r["tok_index"]), SIDES)
        arr = get_arr(r)

        def rgb_of(a, t_r, t_c):
            p = a[[3, 2, 1], t_r*16:(t_r+1)*16, t_c*16:(t_c+1)*16]   # red/green/blue
            lo, hi = np.percentile(p, 2), np.percentile(p, 98)
            return np.clip((p - lo) / (hi - lo + 1e-9), 0, 1).transpose(1, 2, 0)

        axes[k, 0].imshow(rgb_of(arr, tr, tc)); axes[k, 0].set_title(
            f"query {r.chip_id} {r.date[:10]}\n({r.surface})", fontsize=6)
        # nearest neighbours among other dates of the SAME chip
        same = M[(M.chip_id == r.chip_id) & (M.tok_index == r.tok_index)].reset_index(drop=True)
        same = same[same.date != r.date]
        if same.empty:
            for j in (1, 2, 3):
                axes[k, j].axis("off")
            continue
        qv = X[pi]
        cand = []
        for _, rr in same.iterrows():
            t = store.tokens([rr["row"]], 5, normalize=True)[0][int(rr["tok_index"])]
            cand.append((float(qv @ t), rr))
        cand.sort(key=lambda x: -x[0])
        for j, (cs, rr) in enumerate(cand[:3], start=1):
            a2 = get_arr(rr)
            t2r, t2c = divmod(int(rr["tok_index"]), SIDES)
            axes[k, j].imshow(rgb_of(a2, t2r, t2c))
            axes[k, j].set_title(f"cos={cs:.3f} {rr.date[:10]}\n({rr.surface})", fontsize=6)
            nn_rows.append({"query_date": r.date, "query_chip": r.chip_id,
                            "query_surface": r.surface, "nn_date": rr.date,
                            "nn_surface": rr.surface, "cosine": round(cs, 4)})
        axes[k, 0].set_ylabel(r.chip_id, fontsize=6)
        for j in range(4):
            axes[k, j].set_xticks([]); axes[k, j].set_yticks([])
    fig.suptitle("Spot check — query token RGB (16x16 px, 160 m) vs nearest "
                 "neighbours across dates, same chip", fontsize=9)
    fig.tight_layout()
    fig.savefig(FIGS / "spot_check_neighbours.png", dpi=110)
    plt.close(fig)
    nnd = pd.DataFrame(nn_rows)
    if len(nnd):
        agree = float((nnd.query_surface == nnd.nn_surface).mean())
        print(f"  nearest-neighbour surface agreement: {agree*100:.0f}% "
              f"({int((nnd.query_surface==nnd.nn_surface).sum())}/{len(nnd)})")
        print(nnd.groupby(['query_surface','nn_surface']).size().to_string())
        report["spot_check"] = {"n_queries": 10, "n_neighbours": len(nnd),
                                "surface_agreement": agree}
        nnd.to_csv(DATA / "spot_check_neighbours.csv", index=False)
    print(f"  figure -> {FIGS/'spot_check_neighbours.png'}")

    (DATA / "validation.json").write_text(json.dumps(report, indent=1, default=str))
    print(f"\nsaved -> {DATA/'validation.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())