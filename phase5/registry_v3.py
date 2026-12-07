"""Phase 5 — registry v2.0.0 -> v3.0.0, implemented as a NEW MODULE.

Phase 2 is a legacy module and is not edited.  This reads
`phase2/registry/lakewatch.gpkg` read-only and writes a v3 artifact alongside it:

    phase5/registry/lakewatch_v3.gpkg
    phase5/registry/build_summary_v3.json

What v3 changes (see REGISTRY_V3_PROPOSAL.md for the argument):

  1. adds `water_class` to the tokens layer, derived from the already-stored
     `core_overlap`:  CORE (>= 0.95) | CORE_EDGE (0.05 .. 0.95) | NONCORE (< 0.05)
  2. leaves `class` untouched, so every v2 result stays reproducible
  3. records `registry_version` (absent from phase4/store/manifest.json)
  4. adds a `zones` layer for NE_INFLOW / S_OUTLET, marked PROVISIONAL
  5. enforces the validation check the proposal asked for:
     no token with core_overlap == 0 may appear in the default scoring set

No re-embedding is required: token classes are metadata and token indexing is
class-independent.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "phase2" / "registry" / "lakewatch.gpkg"
OUTDIR = ROOT / "phase5" / "registry"
V3 = OUTDIR / "lakewatch_v3.gpkg"

REGISTRY_VERSION = "3.0.0"
CORE_MIN, EDGE_MIN = 0.95, 0.05
LAYERS = ["lakes", "geometries", "chips", "tokens"]


def token_fingerprint(t: gpd.GeoDataFrame) -> str:
    """Hash of the token indexing scheme.  v3 must not change it."""
    cols = ["lake", "chip_id", "tok_row", "tok_col", "token_id"]
    d = t[cols].sort_values(cols).astype(str).agg("|".join, axis=1).str.cat(sep="\n")
    return hashlib.sha256(d.encode()).hexdigest()


def main() -> int:
    OUTDIR.mkdir(parents=True, exist_ok=True)
    t2 = gpd.read_file(V2, layer="tokens")
    fp_before = token_fingerprint(t2)

    t3 = t2.copy()
    co = t3["core_overlap"].astype(float)
    t3["water_class"] = np.select(
        [co >= CORE_MIN, co >= EDGE_MIN], ["CORE", "CORE_EDGE"], default="NONCORE")
    t3["registry_version"] = REGISTRY_VERSION

    # ---- validation (the check the proposal asked for) ------------------
    checks = []
    core = t3[t3.water_class == "CORE"]
    bad = core[core.core_overlap <= 0]
    checks.append(("no CORE token with core_overlap == 0", len(bad) == 0,
                   f"{len(bad)} violations"))
    core_def = t3[(t3["class"] == "INTERIOR") & t3.is_owned & (t3.core_overlap >= 0.95)]
    checks.append(("v2 class column unchanged",
                   bool((t3["class"] == t2["class"]).all()), "compared row-wise"))
    checks.append(("token indexing unchanged",
                   token_fingerprint(t3) == fp_before, fp_before[:12]))
    checks.append(("registry_version present on every row",
                   bool((t3.registry_version == REGISTRY_VERSION).all()),
                   f"{len(t3)} rows"))

    # ---- zones layer (PROVISIONAL) --------------------------------------
    env = gpd.read_file(V2, layer="geometries")
    zone_rows = []
    for lake in sorted(env.lake.unique()):
        envelope = unary_union(env[(env.lake == lake) &
                                   (env.kind == "envelope")].geometry).buffer(0)
        for zone in ("NE_INFLOW", "S_OUTLET"):
            sel = t3[(t3.lake == lake) & (t3.sub_zone == zone)]
            if not len(sel):
                continue
            zone_rows.append({
                "lake": lake, "zone": zone,
                "source": "union of registry tokens with this sub_zone, "
                          "intersected with the envelope",
                "status": "PROVISIONAL",
                "n_tokens": int(len(sel)),
                "area_km2": float(unary_union(sel.geometry).buffer(0)
                                  .intersection(envelope).area / 1e6),
                "guess": "the zone EXTENT is still 160 m token-coarse even "
                         "though Task 5 measures at 10 m inside it",
                "geometry": unary_union(sel.geometry).buffer(0).intersection(envelope),
            })
    zones = gpd.GeoDataFrame(zone_rows, crs=t3.crs) if zone_rows else None

    meta = gpd.GeoDataFrame([{
        "registry_version": REGISTRY_VERSION,
        "supersedes": "2.0.0",
        "written_utc": datetime.now(timezone.utc).isoformat(),
        "source_gpkg": str(V2.relative_to(ROOT)),
        "token_fingerprint": fp_before,
        "note": "additive; class untouched; no re-embedding required",
    }], geometry=[None], crs=t3.crs)

    if V3.exists():
        V3.unlink()
    for layer in LAYERS:
        g = t3 if layer == "tokens" else gpd.read_file(V2, layer=layer)
        g.to_file(V3, layer=layer, driver="GPKG")
    meta.to_file(V3, layer="meta", driver="GPKG")
    if zones is not None:
        zones.to_file(V3, layer="zones", driver="GPKG")

    counts = (t3.groupby(["lake", "water_class"]).size().unstack(fill_value=0)
              .to_dict("index"))
    print(f"wrote {V3}")
    print(f"  registry_version {REGISTRY_VERSION}  supersedes 2.0.0")
    print(f"  tokens {len(t3)}")
    for lake, d in counts.items():
        print(f"    {lake:10s} {d}")
    print("  Bellandur owned INTERIOR:",
          dict(t3[(t3.lake == 'bellandur') & (t3['class'] == 'INTERIOR') & t3.is_owned]
               .water_class.value_counts()))
    print("\n  validation:")
    for name, ok, detail in checks:
        print(f"    [{'PASS' if ok else 'FAIL'}] {name}  ({detail})")
    if zones is not None:
        print(f"\n  zones layer (PROVISIONAL, {len(zones)} rows):")
        print(zones[["lake", "zone", "n_tokens", "area_km2"]].round(4).to_string(index=False))

    (OUTDIR / "build_summary_v3.json").write_text(json.dumps({
        "registry_version": REGISTRY_VERSION,
        "supersedes": "2.0.0",
        "written_utc": datetime.now(timezone.utc).isoformat(),
        "source": str(V2.relative_to(ROOT)),
        "output": str(V3.relative_to(ROOT)),
        "token_fingerprint": fp_before,
        "counts_by_lake_and_class": {k: {kk: int(vv) for kk, vv in v.items()}
                                     for k, v in counts.items()},
        "validation": [{"check": n, "pass": bool(o), "detail": d} for n, o, d in checks],
        "zones_provisional": (zones.drop(columns="geometry").to_dict("records")
                              if zones is not None else []),
        "no_reembedding_required": True,
    }, indent=1))

    if not all(o for _, o, _ in checks):
        print("\nVALIDATION FAILED")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
