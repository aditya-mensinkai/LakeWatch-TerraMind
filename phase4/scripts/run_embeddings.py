"""Phase 4 Task 2 — the embedding job.

Embeds every ACCEPT_BASELINE and ACCEPT_ALERT chip, never REJECT.  Resumable
and idempotent: a row already recorded in progress.json is skipped, failures
are logged with a reason, and CUDA OOM shrinks the batch instead of crashing.

Run:
    python phase4/scripts/run_embeddings.py --segment 200
    python phase4/scripts/run_embeddings.py --bench     # batch-size probe only
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

import embed as E                                          # noqa: E402
from store import EmbeddingStore, current_code_identity, git_commit, N_TOKENS, EMBED_DIM

P4 = ROOT / "phase4"
DATA = P4 / "data"
STORE = P4 / "store"
OBS = ROOT / "phase3" / "data" / "observation_table.csv"
LAYERS = [5, 11]          # decided in Task 1a; see PHASE4_REPORT.md
ACCEPT = ("ACCEPT_BASELINE", "ACCEPT_ALERT")


def chip_path(r) -> Path:
    return (ROOT / "phase3" / "chips" / r["lake_id"] / r["chip_id"]
            / f"{r['chip_id']}_{r['date'].replace('-', '')}.tif")


def build_metadata(obs: pd.DataFrame) -> pd.DataFrame:
    """One row per accepted chip, with all the lineage columns Task 3b asks for."""
    acc = obs[obs["qc_status"].isin(ACCEPT)].copy()
    acc = acc.sort_values(["lake_id", "chip_id", "datetime_utc"]).reset_index(drop=True)
    keep = ["lake_id", "chip_id", "date", "datetime_utc", "scene_id", "qc_status",
            "season", "processing_baseline", "offset_applied", "offset_status",
            "boa_offset_rule", "recipe_version", "sun_elevation", "platform",
            "scl_obscured", "glint_flag", "checksum", "file_path"]
    keep = [c for c in keep if c in acc.columns]
    m = acc[keep].copy()
    m.insert(0, "row", np.arange(len(m)))
    m["datetime"] = pd.to_datetime(m["datetime_utc"], utc=True)
    m["satellite"] = m["platform"].astype(str).str.upper().str.extract(r"(2[ABC])")[0]
    m["relative_orbit"] = 19          # constant for tile 43PGQ; see PHASE3_REPORT §3
    m["model_id"] = E.MODEL_NAME
    m["layer_index"] = ",".join(str(l) for l in LAYERS)
    m["dtype"] = "float32"
    m["device"] = "cuda"
    m["token_side"] = 14
    m["n_tokens"] = N_TOKENS
    m["embed_dim"] = EMBED_DIM
    ident = current_code_identity()
    m["checkpoint_key_hash"] = ident.get("parameter_key_hash")
    m["terratorch_version"] = ident.get("terratorch_version")
    m["torch_version"] = ident.get("torch_version")
    m["numpy_version"] = ident.get("numpy_version")
    m["git_commit"] = git_commit()
    m["created_utc"] = pd.Timestamp.now("UTC").isoformat()
    return m


def bench(model, arrays):
    print("\n=== batch-size probe on 6 GB VRAM ===")
    best, rows = E.bench_batch_size(model, arrays[:32])
    for r in rows:
        print(f"  batch {r['batch']:>2}: ok={r['ok']}  peak_vram={r['peak_vram_gb']}")
    print(f"  -> largest fitting batch: {best}")
    (DATA / "batch_bench.json").write_text(json.dumps({"best_batch": best, "rows": rows}, indent=1))
    return best


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--segment", type=int, default=200,
                    help="chips per interruptible segment")
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--rebuild", action="store_true")
    args = ap.parse_args()

    obs = pd.read_csv(OBS)
    meta = build_metadata(obs)
    print(f"accepted chips: {len(meta)}")
    print(meta.groupby(["lake_id", "qc_status"]).size().to_string())
    # REJECT scenes were never chipped, so they have no rows here at all; count
    # them from the scene inventory so the exclusion is explicit, not silent.
    try:
        inv = pd.read_csv(ROOT / "phase3" / "data" / "scene_inventory_qc.csv")
        n_reject = int((inv["qc_status"] == "REJECT").sum())
        print(f"REJECT scenes deliberately not embedded: {n_reject} "
              f"(no chips exist for them)")
    except FileNotFoundError:
        pass

    model = E.load_model("cuda")

    # warm the loader for the bench
    sample = [E.prepare_chip(chip_path(r)) for _, r in meta.head(16).iterrows()]
    batch = bench(model, sample)

    if args.bench:
        return 0

    if STORE.exists() and args.rebuild:
        import shutil
        shutil.rmtree(STORE)
    if not (STORE / "manifest.json").exists():
        EmbeddingStore.create(STORE, len(meta), LAYERS, meta)
        print(f"created store at {STORE}")
    store = EmbeddingStore.open(STORE)
    if len(store.meta) != len(meta):
        raise RuntimeError("store metadata length does not match the observation table")

    done = store.progress()
    todo = [i for i in range(len(meta)) if str(i) not in done]
    print(f"already done: {len(done)}   to do: {len(todo)}")
    if not todo:
        print("nothing to do")
        return 0

    ident = current_code_identity()
    t_start = time.time()
    n_done_this = 0
    failures = []

    for seg_start in range(0, len(todo), args.segment):
        seg = todo[seg_start:seg_start + args.segment]
        t0 = time.time()
        seg_done = {}
        for bs in range(0, len(seg), batch):
            chunk = seg[bs:bs + batch]
            arrays, keep = [], []
            for i in chunk:
                p = chip_path(meta.iloc[i])
                if not p.exists():
                    failures.append({"row": int(i), "reason": "chip file missing",
                                     "path": str(p)})
                    continue
                try:
                    arrays.append(E.prepare_chip(p))
                    keep.append(i)
                except Exception as e:                        # noqa: BLE001
                    failures.append({"row": int(i), "reason": f"prepare: {e}"})
            if not arrays:
                continue
            try:
                feats = E.embed_arrays(model, arrays, layers=LAYERS)
            except torch.cuda.OutOfMemoryError:               # noqa: F821
                torch.cuda.empty_cache()                      # noqa: F821
                batch = max(1, batch // 2)
                print(f"  OOM -> batch reduced to {batch}")
                continue
            tok = {L: feats[L].cpu().numpy() for L in LAYERS}
            pooled = {L: tok[L].mean(axis=1) for L in LAYERS}
            norms = {L: np.linalg.norm(tok[L], axis=-1) for L in LAYERS}
            store.write_rows(keep, tok, pooled, norms)
            for i in keep:
                seg_done[str(i)] = {"scene_id": str(meta.iloc[i]["scene_id"]),
                                    "written_utc": pd.Timestamp.now("UTC").isoformat(),
                                    "recipe_version": ident["recipe_version"]}
            n_done_this += len(keep)
        store.mark_done(seg_done)
        dt = time.time() - t0
        print(f"  segment {seg_start//args.segment + 1}: +{len(seg_done)} rows "
              f"in {dt:.1f}s  ({len(seg_done)/max(dt,1e-9):.1f} chips/s)")
        print(f"  progress {len(store.progress())}/{len(meta)}")

    elapsed = time.time() - t_start
    print(f"\nwrote {n_done_this} rows in {elapsed:.1f}s")
    if failures:
        pd.DataFrame(failures).to_csv(DATA / "embed_failures.csv", index=False)
        print(f"FAILURES: {len(failures)} -> {DATA/'embed_failures.csv'}")
        for f in failures[:10]:
            print(f"  row {f['row']}: {f['reason']}")
    else:
        print("failures: 0")
    print(f"store summary: {store.summary()}")
    return 0


if __name__ == "__main__":
    import torch                                             # noqa: E402
    sys.exit(main())