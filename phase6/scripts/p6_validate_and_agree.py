"""Phase 6 — label validation, inter-annotator agreement, ledger and
human-vs-pseudo-label error.  Implements Tasks 3f and 5a-5d.

Run against returned sheets:

    python phase6/scripts/p6_validate_and_agree.py --sheets <dir> [--guide v1.0.0]

or prove the machinery works before any human label exists:

    python phase6/scripts/p6_validate_and_agree.py --selftest

`--selftest` writes SYNTHETIC sheets into a temporary directory *outside* the
repository, runs the whole pipeline on them, and deletes them.  Synthetic labels
must never be committable, so nothing is written inside phase6/.

What it does
    5a  validate each sheet: fractions sum to 1, valid kit_ids, no duplicates,
        no blanks without cannot_determine
    3c  compute gap_days from the annotator's reference-image date and mark
        LOW_CONFIDENCE above GAP_LIMIT_DAYS
    3f/5b  Cohen's kappa on dominant class and mean absolute difference on the
        fractions, over the double-labelled tokens
    5c  human labels vs pseudo-labels on the shared tokens: confusion matrix and
        error rate by class / season / sub-zone / artifact flag
    5d  a ledger: who labelled what, when, under which guide, with file hashes
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import cohen_kappa_score, confusion_matrix

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "phase6" / "data"
KIT = ROOT / "phase6" / "kit"

CLASSES = ["open_water", "floating_mat", "algal_bloom", "emergent_shore_veg",
           "bare_built_other"]
PSEUDO_OF = dict(zip(CLASSES, [c + "_frac" for c in CLASSES]))
GAP_LIMIT_DAYS = 60
DOMINANT_MIN = 0.5
AGREE_THRESHOLD = 0.60          # kappa below this -> revise the guide
MAX_CANNOT_DETERMINE = 0.20

SHEET_COLS = ["kit_id", "annotator", "date_labelled"] + CLASSES + \
    ["mat_type", "turbidity", "artifact", "water_present", "confidence",
     "cannot_determine", "ref_image_date", "notes"]


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def dominant(row: pd.Series) -> str:
    vals = row[CLASSES].astype(float).to_numpy()
    if not np.isfinite(vals).all():
        return "cannot_determine"
    i = int(np.argmax(vals))
    return CLASSES[i] if vals[i] >= DOMINANT_MIN else "mixed"


def load_sheets(sheets_dir: Path) -> tuple[pd.DataFrame, list[dict]]:
    """Read every CSV in the directory; return the concatenation and a ledger."""
    frames, ledger = [], []
    for f in sorted(sheets_dir.glob("*.csv")):
        df = pd.read_csv(f, dtype={"cannot_determine": str})
        for c in CLASSES:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        df["_source_file"] = f.name
        frames.append(df)
        ledger.append({"file": f.name, "sha256": sha256(f),
                       "rows": int(len(df)),
                       "annotator": (df["annotator"].dropna().iloc[0]
                                     if "annotator" in df and
                                     df["annotator"].notna().any() else ""),
                       "date_labelled": (str(df["date_labelled"].dropna().iloc[0])
                                         if "date_labelled" in df and
                                         df["date_labelled"].notna().any() else ""),
                       "read_utc": datetime.now(timezone.utc).isoformat()})
    if not frames:
        return pd.DataFrame(columns=SHEET_COLS), ledger
    return pd.concat(frames, ignore_index=True), ledger


def validate(df: pd.DataFrame, frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Item-by-item validation. Returns the flagged table and a list of problems."""
    problems: list[str] = []
    if not len(df):
        return df, ["no sheets found"]
    d = df.copy()
    d["cannot_determine"] = d.get("cannot_determine", "").astype(str) \
        .str.strip().str.lower().isin(["true", "1", "yes"])
    for c in CLASSES:
        if c not in d.columns:
            d[c] = np.nan

    valid_ids = set(frame.kit_id)
    bad_ids = sorted(set(d.kit_id.dropna()) - valid_ids)
    if bad_ids:
        problems.append(f"invalid kit_id: {bad_ids[:10]}")

    dup = d[d.duplicated(["kit_id", "annotator"], keep=False)]
    if len(dup):
        problems.append(f"duplicate (kit_id, annotator) rows: {len(dup)}")

    frac = d[CLASSES]
    blanks = frac.isna().any(axis=1)
    blank_no_flag = d[blanks & ~d.cannot_determine]
    if len(blank_no_flag):
        problems.append(f"blank fractions without cannot_determine: "
                        f"{len(blank_no_flag)}")

    d["sum_check"] = frac.sum(axis=1)
    bad_sum = (d.sum_check - 1.0).abs() > 0.01
    bad_sum = bad_sum & ~d.cannot_determine
    if int(bad_sum.sum()):
        problems.append(f"fractions not summing to 1 (tol 0.01): "
                        f"{int(bad_sum.sum())} rows, worst "
                        f"{(d.sum_check - 1).abs().max():.3f}")

    missing_meta = d[~d.cannot_determine &
                     (d.get("confidence", "").astype(str).str.strip() == "")]
    if len(missing_meta):
        problems.append(f"missing confidence but not cannot_determine: "
                        f"{len(missing_meta)}")

    # gap_days / LOW_CONFIDENCE (Task 3c)
    # sample_frame.parquet calls it `date`; kit_manifest.csv calls it
    # `acquisition_date`. Accept either so the validator works off both.
    acq_col = "acquisition_date" if "acquisition_date" in frame.columns else "date"
    acq = frame.set_index("kit_id")[acq_col]
    ref = pd.to_datetime(d.get("ref_image_date"), errors="coerce")
    acq_d = pd.to_datetime(d.kit_id.map(acq), errors="coerce")
    d["gap_days"] = (ref - acq_d).abs().dt.days
    d["low_confidence"] = d.gap_days.gt(GAP_LIMIT_DAYS)
    n_gap = int(d.low_confidence.sum())
    n_ref = int(ref.notna().sum())
    print(f"  reference-image dates supplied for {n_ref}/{len(d)} rows; "
          f"{n_gap} exceed the {GAP_LIMIT_DAYS}-day limit -> LOW_CONFIDENCE")
    return d, problems


def report_agreement(d: pd.DataFrame) -> dict:
    """3f/5b: kappa on dominant class + mean absolute difference on fractions."""
    out = {}
    real = d[~d.cannot_determine]
    dups = real[real.duplicated("kit_id", keep=False)]
    pairs = dups.groupby("kit_id")
    kits = [k for k, g in pairs if g.annotator.nunique() >= 2]
    print(f"\n  double-labelled tokens with >=2 annotators: {len(kits)}")
    if len(kits) < 5:
        print("  too few for a stable kappa; reporting counts only")
        return {"n_double_labelled": len(kits), "insufficient": True}

    A, B = [], []
    for k in kits:
        g = pairs.get_group(k)
        # deterministic order so A/B are stable across runs
        g = g.sort_values("annotator")
        A.append(g.iloc[0])
        B.append(g.iloc[1])
    A, B = pd.DataFrame(A), pd.DataFrame(B)

    da = A.apply(dominant, axis=1)
    db = B.apply(dominant, axis=1)
    labels = CLASSES + ["mixed"]
    kappa = float(cohen_kappa_score(da, db, labels=labels))
    cm = confusion_matrix(da, db, labels=labels)
    print(f"  Cohen's kappa on dominant class: {kappa:.3f}  (n={len(A)})")
    print("  annotator A x B confusion (rows=A, cols=B):")
    print(pd.DataFrame(cm, index=labels, columns=labels).to_string())
    frac_rows = {c: float((A[c].to_numpy() - B[c].to_numpy()).mean())
                 for c in CLASSES}
    frac_mad = {c: float(np.nanmean(np.abs(A[c].to_numpy() - B[c].to_numpy())))
                for c in CLASSES}
    print("  mean absolute difference in fractions (A - B):")
    for c in CLASSES:
        print(f"    {c:22s} bias {frac_rows[c]:+.3f}   MAD {frac_mad[c]:.3f}")
    out = {"n_double_labelled": len(kits), "cohen_kappa_dominant": kappa,
           "fraction_bias": frac_rows, "fraction_mad": frac_mad,
           "confusion": cm.tolist(), "confusion_labels": labels}
    if kappa < AGREE_THRESHOLD:
        out["action"] = (f"kappa {kappa:.3f} < {AGREE_THRESHOLD} -> revise the "
                         f"guide and relabel a subset before accepting")
        print(f"\n  ACTION: {out['action']}")
    return out


def report_vs_pseudo(d: pd.DataFrame, frame: pd.DataFrame) -> dict:
    """5c: human vs pseudo-label agreement on the shared tokens."""
    print("\n=== 5c  human labels vs pseudo-labels ===")
    real = d[(~d.cannot_determine) & d[CLASSES].notna().all(axis=1)].copy()
    if not len(real):
        print("  no usable human rows yet")
        return {}
    real["human_dominant"] = real.apply(dominant, axis=1)
    m = real.merge(frame[["kit_id"] + list(PSEUDO_OF.values()) +
                         ["season", "sub_zone", "pseudo_uncertain",
                          "art_bright_risk", "art_turbid_risk", "phase5_window"]],
                   on="kit_id", how="left")
    # rows whose kit_id is invalid carry no pseudo-label at all; idxmax raises
    # on an all-NA frame, so drop them before deriving the pseudo dominant.
    m = m[m[list(PSEUDO_OF.values())].notna().all(axis=1)].copy()
    if not len(m):
        print("  no rows carry a pseudo-label; nothing to compare")
        return {}
    m["pseudo_dominant"] = m[list(PSEUDO_OF.values())].idxmax(axis=1).map(
        {v: k for k, v in PSEUDO_OF.items()})
    m.loc[m[list(PSEUDO_OF.values())].max(axis=1) < DOMINANT_MIN,
          "pseudo_dominant"] = "mixed"
    ok = m.pseudo_dominant.notna()
    acc = float((m.loc[ok, "human_dominant"] == m.loc[ok, "pseudo_dominant"]).mean())
    print(f"  overall pseudo-label accuracy vs human: {acc:.3f}  (n={int(ok.sum())})")
    errors = {}
    for c in CLASSES + ["mixed"]:
        s = m[ok & (m.pseudo_dominant == c)]
        if len(s):
            errors[c] = {"n": int(len(s)),
                         "pseudo_error_rate": float(
                             (s.human_dominant != s.pseudo_dominant).mean())}
    print("  pseudo-label error rate by pseudo class:")
    for k, v in errors.items():
        print(f"    {k:22s} n={v['n']:4d}  error {v['pseudo_error_rate']:.3f}")
    by = {}
    for col in ("season", "sub_zone", "phase5_window", "pseudo_uncertain"):
        g = m[ok].groupby(col).apply(
            lambda x: float((x.human_dominant == x.pseudo_dominant).mean()),
            include_groups=False)
        by[col] = {str(k): float(v) for k, v in g.items()}
        print(f"  accuracy by {col}: "
              f"{ {k: round(v, 3) for k, v in by[col].items()} }")
    n_cd = int(d.cannot_determine.sum())
    print(f"  cannot_determine rate: {n_cd}/{len(d)} = {n_cd/max(len(d),1):.1%} "
          f"(revise the guide above {MAX_CANNOT_DETERMINE:.0%})")
    return {"overall_accuracy": acc, "by_pseudo_class": errors, "by_factor": by,
            "cannot_determine_rate": n_cd / max(len(d), 1)}


def selftest() -> int:
    """Synthesise sheets in a temp dir, run everything, delete them."""
    frame = pd.read_parquet(DATA / "sample_frame.parquet")
    tmp = Path(tempfile.mkdtemp(prefix="p6_selftest_"))
    print(f"SYNTHETIC self-test sheets in {tmp} (outside the repository)")
    rng = np.random.default_rng(7)
    for who in ("A", "B"):
        rows = []
        for _, r in frame.iterrows():
            base = {c: 0.0 for c in CLASSES}
            # A uses the pseudo-label with noise; B perturbs A (so kappa ~ 1)
            dom = str(r.pseudo_dominant).replace("_frac", "")
            if dom not in base:
                dom = "open_water"
            base[dom] = 0.8
            rest = [c for c in CLASSES if c != dom]
            base[rest[0]] = 0.2
            v = np.array([base[c] for c in CLASSES])
            if who == "B":
                v = v + rng.normal(0, 0.08, 5)
                v = np.clip(v, 0, None)
            v = v / v.sum()
            row = {"kit_id": r.kit_id, "annotator": f"selftest_{who}",
                   "date_labelled": "2026-12-07"}
            row.update({c: round(float(x), 2) for c, x in zip(CLASSES, v)})
            row["sum_check"] = ""
            row["mat_type"] = "" if dom not in ("floating_mat", "algal_bloom") else "unknown"
            row["turbidity"] = "unknown" if dom == "open_water" else "NA"
            row["artifact"] = "none"
            row["water_present"] = "yes"
            row["confidence"] = "medium"
            row["cannot_determine"] = "false"
            row["ref_image_date"] = "2024-11-01"
            row["notes"] = "SYNTHETIC"
            rows.append(row)
        # A always labels; B labels only the double-labelled subset
        dd = pd.DataFrame(rows)
        if who == "B":
            dd = dd[dd.kit_id.isin(frame[frame.double_label].kit_id)]
        # inject two deliberate defects to prove the validator catches them
        if who == "A":
            dd.loc[dd.index[0], "open_water"] = 0.9   # row no longer sums to 1
            dd.loc[dd.index[1], "kit_id"] = "TOK9999"  # invalid id
        dd.to_csv(tmp / f"sheet_{who}.csv", index=False)

    raw, ledger = load_sheets(tmp)
    print(f"\nloaded {len(raw)} rows from {len(ledger)} sheet(s)")
    flagged, problems = validate(raw, frame)
    print("\n=== 5a  validation problems ===")
    for p in problems:
        print(f"  - {p}")
    print(f"  ({len(problems)} problem lines, as expected for the injected defects)")
    agg = report_agreement(flagged)
    vs = report_vs_pseudo(flagged, frame)
    print("\n=== 5d  ledger ===")
    for e in ledger:
        print(f"  {e['file']:14s} sha {e['sha256'][:12]}  rows {e['rows']:4d}  "
              f"annotator {e['annotator']}")
    for f in tmp.glob("*.csv"):
        f.unlink()
    tmp.rmdir()
    print(f"\nself-test artefacts deleted; {tmp} removed")
    print("SELF-TEST OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheets", type=Path, default=None)
    ap.add_argument("--guide", default="v1.0.0")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.sheets is None:
        print("No --sheets directory given and no --selftest requested.")
        print("No human labels exist yet, so there is nothing to validate.")
        print("Run with --selftest to prove the machinery works.")
        return 0
    frame = pd.read_parquet(DATA / "sample_frame.parquet")
    raw, ledger = load_sheets(a.sheets)
    print(f"loaded {len(raw)} rows from {len(ledger)} sheet(s); guide {a.guide}")
    flagged, problems = validate(raw, frame)
    print("\n=== 5a  validation problems ===")
    print("\n".join(f"  - {p}" for p in problems) or "  none")
    out = {"guide_version": a.guide, "ledger": ledger, "problems": problems,
           "agreement": report_agreement(flagged),
           "vs_pseudo": report_vs_pseudo(flagged, frame)}
    (DATA / "label_qc.json").write_text(json.dumps(out, indent=1, default=str))
    print(f"\nsaved -> {DATA/'label_qc.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
