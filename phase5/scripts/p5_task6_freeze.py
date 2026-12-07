"""Phase 5 Task 6a — FREEZE the scoring artifact, before anything held-out is read.

This script touches the baseline only.  It writes `data/FREEZE.json`, which
records the exact configuration, the reference levels, the two pre-declared
held-out bank variants, and a sha256 for every baseline artifact that the
held-out run consumes.  `p5_task6_holdout.py` refuses to run unless the hashes
still match, so the held-out number cannot be produced against a moved target.

Output: phase5/data/FREEZE.json
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase5" / "scripts"))
sys.path.insert(0, str(ROOT / "phase4"))
import p5lib as P                                          # noqa: E402
from p5_task2_methods import core_indices, MIN_BANK, W_DAYS, B_DAYS   # noqa: E402

# artifacts the held-out run depends on.  If any changes, the freeze is void.
DEPENDS = [
    "data/task1_candidates.csv",
    "data/task3_calibration.json",
    "data/task3_quantiles.csv",
    "data/task4_covariates.csv",
    "data/task5_state_thresholds.json",
    "data/task5_absolute_baseline.csv",
    "SCORING_CONTRACT.md",
]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    h.update(p.read_bytes())
    return h.hexdigest()


def main() -> int:
    idx = core_indices()
    cal = json.loads((P.DATA / "task3_calibration.json").read_text())
    thr = json.loads((P.DATA / "task5_state_thresholds.json").read_text())
    q95 = [q for q in cal["quantiles"] if q["token_set"] == "CORE" and q["q"] == 95][0]

    # Reference levels, read off the baseline artefacts rather than re-derived
    # here, so the freeze cannot silently disagree with its own evidence.
    band_lo, band_hi = 0.302, 0.491        # d) task3 §1: the empty band
    freeze = {
        "frozen_utc": datetime.now(timezone.utc).isoformat(),
        "phase": 5,
        "status": "FROZEN BEFORE ANY HELD-OUT SCENE WAS SCORED",
        "heldout_window": [P.HOLDOUT_START, P.HOLDOUT_END],
        "heldout_read_at_freeze_time": False,

        "drift_scorer": {
            "layer": 5,
            "token_set_rule": "class == INTERIOR and is_owned and core_overlap >= 0.95",
            "token_indices": [int(i) for i in idx],
            "n_tokens": int(len(idx)),
            "chip": "BEL_001_001",
            "bank_statistic": "knn5",
            "knn_k": 5,
            "aggregation": "mean over tokens",
            "bank": {"definition": "bank(t) = { j : t-W <= date_j < t-B }",
                     "W_days": W_DAYS, "B_days": B_DAYS, "min_bank": MIN_BANK},
            "chosen_by": "label-free criteria C1 (bank-split agreement) then C2",
            "known_limitation": (
                "insensitive to a PARTIAL RETURN toward the bank state; the "
                "2023-24 recovery is not flagged by this score (R3->R4 = -0.034)"),
        },

        "reference_levels": {
            "drift_p95": q95["point"],
            "drift_p95_ci_lo": q95["sy_lo"],
            "drift_p95_ci_hi": q95["sy_hi"],
            "empty_band": [band_lo, band_hi],
            "drift_elevated": 0.292,
            "drift_change": 0.40,
            "drift_change_note": (
                "midpoint of the empty band; every value in (0.302, 0.491) is "
                "equally consistent with the baseline, so the midpoint is "
                "declared rather than fitted"),
        },

        "absolute_layer": {
            "pixel_size_m": 10,
            "primary_region": "CORE (JRC permanent-water core, 0.7753 km2)",
            "water_like": "MNDWI > 0 and NDVI < 0.2",
            "state_cut_open_water": thr["state_cut_open_water"],
            "state_cut_mixed": thr["state_cut_mixed"],
            "states": "OPEN_WATER >= 0.425 ; MIXED >= 0.101 ; COVERED below",
        },

        "heldout_bank_variants_declared_in_advance": {
            "V1_frozen_baseline_bank": (
                "bank = baseline scenes in [t-730d, t-15d]; tests the frozen "
                "artifact as calibrated.  Predicted to go unscored for late "
                "2026 scenes, because the baseline recedes out of the window."),
            "V2_expanding_history": (
                "bank = every accepted scene before t (baseline + gap + earlier "
                "held-out), excluding t-15d..t; the operational variant."),
        },

        "sha256": {rel: sha256(ROOT / "phase5" / rel) for rel in DEPENDS},
    }
    (P.DATA / "FREEZE.json").write_text(json.dumps(freeze, indent=1))
    print("FROZEN ->", P.DATA / "FREEZE.json")
    print(f"  tokens {freeze['drift_scorer']['n_tokens']}  "
          f"layer {freeze['drift_scorer']['layer']}  W={W_DAYS} B={B_DAYS} min={MIN_BANK}")
    print(f"  drift_change threshold {freeze['reference_levels']['drift_change']} "
          f"(band {band_lo}-{band_hi})")
    print(f"  absolute cuts {thr['state_cut_open_water']} / {thr['state_cut_mixed']}")
    print("  hashed artifacts:")
    for k, v in freeze["sha256"].items():
        print(f"    {v[:12]}  {k}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
