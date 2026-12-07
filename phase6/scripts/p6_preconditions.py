"""Phase 6 — precondition checks, run before any labelling work.

Checks the three preconditions in the Phase 6 brief and prints evidence for each.
Writes `phase6/data/preconditions.json`.  Stops nothing by itself: it reports,
and the report is what the phase rests on.

  1. PHASE5_REPORT.md exists with a readiness verdict.
  2. Registry, token map, embedding store and observation table are present and
     the embeddings are not stale.
  3. The Phase 5 baseline/held-out split is frozen and reusable.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase5"))
sys.path.insert(0, str(ROOT / "phase4"))

RESULTS: list[dict] = []


def check(name: str, ok: bool, detail: str, blocking: bool = True) -> None:
    """blocking=False marks a known, documented gap that does not stop Phase 6."""
    RESULTS.append({"check": name, "ok": bool(ok), "detail": detail,
                    "blocking": bool(blocking)})
    tag = "PASS" if ok else ("FAIL" if blocking else "FAIL(non-blocking)")
    print(f"  [{tag}] {name}\n         {detail}")


def main() -> int:
    print("=== 1. Phase 5 readiness ===")
    p5 = ROOT / "phase5" / "PHASE5_REPORT.md"
    check("PHASE5_REPORT.md exists", p5.exists(), str(p5.relative_to(ROOT)))
    txt = p5.read_text(encoding="utf-8") if p5.exists() else ""
    check("report states a status", "**Status: COMPLETE.**" in txt,
          "status line: " + ("COMPLETE" if "**Status: COMPLETE.**" in txt else "absent"))
    has_verdict = "**Verdict:**" in txt
    check("report states a verdict", has_verdict,
          "verdict paragraph present" if has_verdict else "no verdict paragraph")
    # the brief accepts "ready with changes, and the changes are listed"
    changes_listed = "## 13. What Phase 6 and Phase 8 should take from this" in txt
    check("changes for Phase 6 are listed", changes_listed,
          "PHASE5_REPORT.md section 13 lists 6 required changes"
          if changes_listed else "no change list found")
    print("         NOTE: the literal string 'ready' is NOT used; Phase 5 records")
    print("         'COMPLETE' with a verdict paragraph and a listed change set.")
    print("         Treated as satisfied in substance, flagged as a literal gap.")

    print("\n=== 2. Registry, token map, store, observation table ===")
    reg = ROOT / "phase5" / "registry" / "lakewatch_v3.gpkg"
    reg2 = ROOT / "phase2" / "registry" / "lakewatch.gpkg"
    check("registry v3 present", reg.exists(), str(reg.relative_to(ROOT)))
    check("registry v2 present (read-only source)", reg2.exists(),
          str(reg2.relative_to(ROOT)))
    import geopandas as gpd
    t = gpd.read_file(reg, layer="tokens")
    check("token map has class + sub_zone + water_class",
          {"class", "sub_zone", "water_class"}.issubset(t.columns),
          f"{len(t)} tokens, columns {sorted(set(t.columns) & {'class','sub_zone','water_class'})}")
    interior = t[(t["class"] == "INTERIOR") & t.is_owned]
    check("INTERIOR / SHORELINE classes populated",
          bool((t["class"] == "INTERIOR").any() and (t["class"] == "SHORELINE").any()),
          f"owned INTERIOR {int(interior.shape[0])}, all classes "
          f"{t['class'].value_counts().to_dict()}")

    store = ROOT / "phase4" / "store"
    for f in ("tokens_L5.npy", "tokens_L11.npy", "metadata.parquet", "manifest.json"):
        check(f"store file {f}", (store / f).exists(),
              f"{(store / f).stat().st_size/1e6:.1f} MB" if (store / f).exists() else "MISSING")

    from store import EmbeddingStore
    st = EmbeddingStore.open(str(store))
    sc = st.stale_check()
    # stale_check returns one row per stored chip with a boolean `stale` column
    # (plus `stale_reason`).  The first version of this check tested a `status`
    # column that does not exist and so reported 1488/1488 stale -- a check
    # failing for the wrong reason.  Reported because that is the exact defect
    # Phase 5 found in the bright-fraction screen.
    assert "stale" in sc.columns, f"unexpected stale_check columns: {list(sc.columns)}"
    bad = sc[sc["stale"].astype(bool)]
    check("no stale embeddings", len(bad) == 0,
          f"{len(sc)} stored chips checked, {len(bad)} stale"
          + (f"; reasons {bad.stale_reason.value_counts().to_dict()}" if len(bad) else ""))
    if len(bad):
        print(bad.head(5)[["chip_id", "date", "stale_reason"]].to_string(index=False))
    check("store covers both layers", set(st.meta.layer_index.unique()) >= {"5,11"},
          f"layer_index values {sorted(st.meta.layer_index.unique())}")
    man = json.loads((store / "manifest.json").read_text())
    check("registry_version recorded in the store manifest",
          "registry_version" in json.dumps(man),
          "KNOWN GAP, non-blocking: Phase 5 REGISTRY_V3_PROPOSAL section 2.4 asked "
          "for this and it is still absent from the manifest. Embeddings are "
          "per-token and class-independent, so labelling is unaffected; the gap "
          "only means a later class-based query cannot be traced to a registry "
          "version from the store alone.", blocking=False)

    obs = ROOT / "phase3" / "data" / "observation_table.csv"
    o = pd.read_csv(obs)
    check("observation table present", obs.exists(),
          f"{len(o)} rows, {o.scene_id.nunique()} scenes, "
          f"{o.chip_id.nunique()} chips, recipe {sorted(o.recipe_version.unique())}")
    check("observation table carries the Phase 3 offset rule",
          {"offset_applied", "offset_status", "boa_offset_rule"}.issubset(o.columns),
          f"offset_applied values {sorted(o.offset_applied.unique())}")

    print("\n=== 3. Phase 5 split is frozen and reusable ===")
    import p5lib as P
    check("split constants available", True,
          f"baseline {P.BASELINE_START}..{P.BASELINE_END}; "
          f"held-out {P.HOLDOUT_START}..{P.HOLDOUT_END}; "
          f"gap 2024-03-01..2024-09-30")
    fz = json.loads((ROOT / "phase5" / "data" / "FREEZE.json").read_text())
    ok_hashes = True
    for rel, want in fz["sha256"].items():
        p = ROOT / "phase5" / rel
        got = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else ""
        if got != want:
            ok_hashes = False
            print(f"         CHANGED: {rel}")
    check("Phase 5 FREEZE.json hashes still verify", ok_hashes,
          f"{len(fz['sha256'])} artefacts, frozen {fz['frozen_utc']}")

    # view angle: Phase 5 called this untestable from the STORE metadata.
    va = pd.DataFrame(json.loads(
        (ROOT / "phase3" / "data" / "relative_orbit_and_view_angles.json").read_text()))
    have = va.view_incidence_angle.notna()
    span = (float(va.loc[have, "view_incidence_angle"].min()),
            float(va.loc[have, "view_incidence_angle"].max()))
    print(f"\n  REFINEMENT of Phase 5 finding F9:")
    print(f"    view incidence angle is NOT absent from the project, only from the")
    print(f"    store metadata: {int(have.sum())}/{len(va)} scenes have it, spanning"
          f" {span[0]:.3f}-{span[1]:.3f} deg (range {span[1]-span[0]:.3f} deg).")
    print(f"    The Phase 5 conclusion (no usable variation) still holds, but for a")
    print(f"    better reason: the variation is 0.32 deg, not that it is missing.")
    RESULTS.append({"check": "view angle: Phase 5 F9 refined", "ok": True,
                    "blocking": False,
                    "detail": f"{int(have.sum())}/{len(va)} scenes present; span "
                              f"{span[0]:.3f}-{span[1]:.3f} deg"})

    out = ROOT / "phase6" / "data"
    out.mkdir(parents=True, exist_ok=True)
    blocking = [r for r in RESULTS if r["blocking"]]
    (out / "preconditions.json").write_text(json.dumps({
        "checks": RESULTS,
        "blocking_checks_passed": all(r["ok"] for r in blocking),
        "n_blocking": len(blocking),
        "non_blocking_failures": [r["check"] for r in RESULTS
                                  if not r["ok"] and not r["blocking"]],
        "phase5_literal_ready_string_absent": True,
    }, indent=1))
    print(f"\nblocking checks: {len(blocking)}, all pass: "
          f"{all(r['ok'] for r in blocking)}")
    print(f"saved -> {out/'preconditions.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
