"""Re-validate after the recipe v2.2.0 offset correction.

Three things, all local (no downloads):

1. Task 0e, done properly.  The earlier run compared two scenes that were
   BOTH offset-free, so it could not test the correction.  Here a corrected
   Feb-2022 scene is compared against its offset-free neighbour, with and
   without the -1000 correction applied, using token-level cosine over the
   real 224x224 chips (14x14 = 196 tokens each, 6 chips = 1176 tokens).

2. Propagate the metadata-disagreement downgrade to the SCENE level so the
   availability audit sees the same QC the observation table does
   (ACCEPT_BASELINE -> ACCEPT_ALERT for the 14 disagreement scenes).

3. Recompute the Oct-Feb baseline counts and the Phase 0 go/no-go, because
   the downgrade changes them.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parent.parent.parent
PH3 = ROOT / "phase3"
sys.path.insert(0, str(PH3))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

from scene_pipeline import DATA, FIGS, CHIPS, availability_heatmap      # noqa: E402
from tm_preprocess import TERRAMIND_V1_S2L2A_MEAN, TERRAMIND_V1_S2L2A_STD  # noqa: E402

MEAN = np.asarray(TERRAMIND_V1_S2L2A_MEAN, dtype="float64")[:, None, None]
STD = np.asarray(TERRAMIND_V1_S2L2A_STD, dtype="float64")[:, None, None]
TPX = 16


def tokens(stack: np.ndarray) -> np.ndarray:
    """(12,224,224) DN -> (196, 12) standardized token means."""
    std = (stack.astype("float64") - MEAN) / STD
    out = []
    for tr in range(stack.shape[1] // TPX):
        for tc in range(stack.shape[2] // TPX):
            out.append(std[:, tr*TPX:(tr+1)*TPX, tc*TPX:(tc+1)*TPX].reshape(12, -1).mean(1))
    return np.stack(out)


def cosine(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    na = np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1)
    return (a * b).sum(1) / (na + 1e-12)


def load_scene_chips(date: str, add: float = 0.0) -> np.ndarray:
    arrs = []
    for f in sorted(CHIPS.rglob(f"*_{date}.tif")):
        with rasterio.open(f) as src:
            arrs.append(src.read().astype("float64") + add)
    return np.concatenate([tokens(a) for a in arrs])


def main() -> int:
    print("=" * 72)
    print("1. Task 0e — token cosine, Feb-2022 corrected vs uncorrected")
    print("=" * 72)
    ref = load_scene_chips("20220123")            # offset-free neighbour
    fixed = load_scene_chips("20220202")          # as on disk now (-1000 applied)
    uncorrected = load_scene_chips("20220202", add=1000.0)   # pre-fix state
    print(f"tokens per date: {ref.shape[0]} (6 chips x 196)")
    for label, other in (("as stored now (corrected)", fixed),
                         ("pre-fix (+1000, wrong)", uncorrected)):
        c = cosine(ref, other)
        print(f"  2022-01-23 vs 2022-02-02 {label:28} "
              f"cos mean={c.mean():.4f} min={c.min():.4f} p5={np.percentile(c,5):.4f}")

    print()
    print("=" * 72)
    print("2. Propagate the disagreement downgrade to scene level")
    print("=" * 72)
    inv = pd.read_csv(DATA / "scene_inventory_qc.csv")
    per = pd.read_csv(DATA / "offset_perscene.csv")
    per["pb4"] = pd.to_numeric(per["processing_baseline"], errors="coerce") >= 4.0
    disagree = set(per.loc[
        per["pb4"] &
        ((per["boa_offset_applied"].astype(str) == "False") !=
         (per["verdict"] == "OFFSET_PRESENT")), "scene_id"])
    print(f"disagreement scenes: {len(disagree)}")

    inv["qa_flag"] = np.where(inv["scene_id"].isin(disagree),
                              "OFFSET_METADATA_DISAGREES_WITH_MEASUREMENT", "")
    mask = inv["scene_id"].isin(disagree) & (inv["qc_status"] == "ACCEPT_BASELINE")
    print(f"scene-level downgrades ACCEPT_BASELINE -> ACCEPT_ALERT: {int(mask.sum())}")
    inv.loc[mask, "qc_status"] = "ACCEPT_ALERT"
    inv.loc[mask, "qc_reason"] = (inv.loc[mask, "qc_reason"].astype(str) +
                                  "; downgraded by recipe v2.2.0 (offset metadata"
                                  " contradicts measurement; data usable, flagged)")
    inv.to_csv(DATA / "scene_inventory_qc.csv", index=False)
    print(inv["qc_status"].value_counts().to_string())

    print()
    print("=" * 72)
    print("3. Baseline (Oct-Feb) counts and go/no-go after the change")
    print("=" * 72)

    def counts(df, label):
        base = df[(df["qc_status"] == "ACCEPT_BASELINE") &
                  (df["season"] == "baseline")].copy()
        base["winter_year"] = base.apply(
            lambda r: r["year"] if r["month"] >= 10 else r["year"] - 1, axis=1)
        c = base.groupby("winter_year").size()
        print(f"\n{label}")
        for y, n in c.items():
            print(f"   winter {int(y)}-{int(y)+1}: {int(n):2d} baseline-quality scenes")
        go = c[c >= 20]
        print(f"   years meeting the >=20 threshold: "
              f"{[f'{int(y)}-{int(y)+1}' for y in go.index] or 'NONE'}")
        if len(c):
            print(f"   best year: {int(c.idxmax())}-{int(c.idxmax())+1} with {int(c.max())}")
        return c

    # pre-fix state: undo the downgrade for comparison
    inv_pre = inv.copy()
    inv_pre.loc[inv_pre["scene_id"].isin(disagree), "qc_status"] = "ACCEPT_BASELINE"
    c_pre = counts(inv_pre, "BEFORE (rule v2.1.0, all ACCEPT_BASELINE kept):")
    c_post = counts(inv, "AFTER (v2.2.0, disagreement scenes -> ACCEPT_ALERT):")

    print("\n--- per-lake usable baseline window (ACCEPT_OK = baseline or alert) ---")
    for lk in ("bellandur", "varthur"):
        ok = inv[(inv["qc_status"].str.startswith("ACCEPT")) &
                 (inv["season"] == "baseline")]
        strict = inv[(inv["qc_status"] == "ACCEPT_BASELINE") &
                     (inv["season"] == "baseline")]
        print(f"  {lk:10} ACCEPT_BASELINE only: {len(strict):3d} scenes "
              f"({strict['date'].min()} → {strict['date'].max()})")
        print(f"  {lk:10} plus ACCEPT_ALERT  : {len(ok):3d} scenes "
              f"({ok['date'].min()} → {ok['date'].max()})")

    for lk in ("bellandur", "varthur"):
        availability_heatmap(inv, f"{lk.capitalize()} — usable S2 scenes per month (43PGQ, v2.2.0)",
                             FIGS / f"{lk}_availability_heatmap.png")

    summary = {
        "recipe_version": "v2.2.0",
        "offset_downgraded_scenes": int(mask.sum()),
        "baseline_counts_before": {str(int(k)): int(v) for k, v in c_pre.items()},
        "baseline_counts_after": {str(int(k)): int(v) for k, v in c_post.items()},
        "token_cosine_feb2022": {
            "corrected": float(cosine(ref, fixed).mean()),
            "uncorrected_pre_fix": float(cosine(ref, uncorrected).mean()),
        },
        "built_utc": datetime.now(timezone.utc).isoformat(),
    }
    (DATA / "revalidation_v220.json").write_text(json.dumps(summary, indent=1))
    print(f"\nsaved -> {DATA/'revalidation_v220.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
