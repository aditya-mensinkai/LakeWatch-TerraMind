"""Phase 4 — embedding store: format, lineage, read API.

Format choice: **memory-mapped `.npy` arrays + Parquet metadata**, not Zarr.

Why
---
* Size and access pattern. 1488 chips x 196 tokens x 768 dims is 0.90 GB per
  layer in float32. Everything fits comfortably on disk and the working set is
  small, so we need fast random access, not distributed chunking.
* `numpy.memmap` is in the standard library. Zarr is not installed, and the
  rules for this phase say to ask before installing anything; a format that
  needs no new dependency is the better engineering call here.
* Parquet (pyarrow, already present) gives columnar filtering over metadata,
  which is what queries actually touch, and stays readable with or without
  this module.
* The store stays inspectable with `np.load(..., mmap_mode="r")` and any
  Parquet reader, so it does not depend on this code to be usable.

Layout
------
    phase4/store/
        manifest.json          format version, layers, model + recipe lineage
        metadata.parquet       one row per (lake_id, chip_id, datetime)
        progress.json          per-row completion + checksums (resumability)
        tokens_L{layer}.npy    (N, 196, 768) float32, memory-mappable
        pooled_L{layer}.npy    (N, 768)      float32
        norms_L{layer}.npy     (N, 196)      float32, L2 norm BEFORE normalization

`norms_*` is stored so L2 normalization can be undone exactly. Normalized
tokens are computed on read rather than stored, because they are a pure
function of the two arrays above.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

N_TOKENS = 196
EMBED_DIM = 768
SIDES = 14
FORMAT_VERSION = "1.0.0"

REGISTRY = ROOT / "phase2" / "registry" / "lakewatch.gpkg"


def current_code_identity() -> dict:
    """Recipe + model identity of the code as it stands right now."""
    import importlib.metadata as md
    import embed as E
    sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
    from tm_preprocess import PREPROCESSING_RECIPE_VERSION
    import torch
    ident = {
        "recipe_version": PREPROCESSING_RECIPE_VERSION,
        "terratorch_version": md.version("terratorch"),
        "torch_version": torch.__version__,
        "numpy_version": np.__version__,
    }
    ident.update(E.checkpoint_identity())
    return ident


def git_commit() -> str:
    try:
        import subprocess
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(ROOT),
            stderr=subprocess.DEVNULL).decode().strip()
    except Exception:                                    # noqa: BLE001
        return "unknown"


class EmbeddingStore:
    """Read/write access to an embedding store directory."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.manifest: dict = {}
        self.meta: pd.DataFrame = pd.DataFrame()

    # ---------------- construction ----------------

    @classmethod
    def create(cls, root: Path, n_rows: int, layers: list[int],
               meta: pd.DataFrame, force: bool = False) -> "EmbeddingStore":
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        s = cls(root)
        if (root / "manifest.json").exists() and not force:
            raise FileExistsError(
                f"{root} already holds a store; pass force=True to rebuild")
        for L in layers:
            for name, shape in ((f"tokens_L{L}", (n_rows, N_TOKENS, EMBED_DIM)),
                                (f"pooled_L{L}", (n_rows, EMBED_DIM)),
                                (f"norms_L{L}", (n_rows, N_TOKENS))):
                arr = np.lib.format.open_memmap(root / f"{name}.npy",
                                                mode="w+", dtype="float32",
                                                shape=shape)
                arr[:] = 0.0
                del arr
        s.manifest = {
            "format_version": FORMAT_VERSION,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "n_rows": int(n_rows),
            "layers": list(layers),
            "dtype": "float32",
            "index": ["lake_id", "chip_id", "datetime"],
            "arrays": {f"L{L}": {"tokens": [n_rows, N_TOKENS, EMBED_DIM],
                                 "pooled": [n_rows, EMBED_DIM],
                                 "norms": [n_rows, N_TOKENS]} for L in layers},
            "lineage": current_code_identity(),
            "git_commit": git_commit(),
        }
        s._write_manifest()
        s.meta = meta.reset_index(drop=True)
        if "row" not in s.meta.columns:
            s.meta.insert(0, "row", np.arange(len(s.meta)))
        s.meta.to_parquet(root / "metadata.parquet", index=False)
        s._write_progress({})
        return s

    @classmethod
    def open(cls, root: Path) -> "EmbeddingStore":
        root = Path(root)
        s = cls(root)
        s.manifest = json.loads((root / "manifest.json").read_text())
        s.meta = pd.read_parquet(root / "metadata.parquet")
        return s

    # ---------------- internals ----------------

    def _write_manifest(self):
        tmp = self.root / "manifest.json.tmp"
        tmp.write_text(json.dumps(self.manifest, indent=1, default=str))
        tmp.replace(self.root / "manifest.json")

    def _progress_path(self) -> Path:
        return self.root / "progress.json"

    def _write_progress(self, prog: dict):
        tmp = self._progress_path().with_suffix(".json.tmp")
        tmp.write_text(json.dumps(prog, indent=1))
        tmp.replace(self._progress_path())

    def progress(self) -> dict:
        p = self._progress_path()
        return json.loads(p.read_text()) if p.exists() else {}

    def write_rows(self, rows: list[int], tokens: dict[int, np.ndarray],
                   pooled: dict[int, np.ndarray], norms: dict[int, np.ndarray]):
        """Write a batch of rows into the memmapped arrays."""
        rows = list(rows)
        for L in self.manifest["layers"]:
            t = np.lib.format.open_memmap(self.root / f"tokens_L{L}.npy", mode="r+")
            p = np.lib.format.open_memmap(self.root / f"pooled_L{L}.npy", mode="r+")
            n = np.lib.format.open_memmap(self.root / f"norms_L{L}.npy", mode="r+")
            t[rows] = tokens[L]
            p[rows] = pooled[L]
            n[rows] = norms[L]
            t.flush(); p.flush(); n.flush()
            del t, p, n

    def mark_done(self, done: dict[str, dict]):
        prog = self.progress()
        prog.update(done)
        self._write_progress(prog)

    def array(self, name: str, mmap: bool = True) -> np.ndarray:
        return np.load(self.root / f"{name}.npy", mmap_mode="r" if mmap else None)

    # ---------------- read API ----------------

    def filter(self, **kw) -> pd.DataFrame:
        """Metadata filter over any column, e.g. filter(qc_status='ACCEPT_BASELINE')."""
        df = self.meta
        for k, v in kw.items():
            if k not in df.columns:
                raise KeyError(f"no metadata column {k!r}")
            if isinstance(v, (list, tuple, set)):
                df = df[df[k].isin(list(v))]
            else:
                df = df[df[k] == v]
        return df

    def for_chip(self, lake_id: str, chip_id: str) -> pd.DataFrame:
        """All embeddings for one chip, ordered by date."""
        df = self.meta[(self.meta.lake_id == lake_id) & (self.meta.chip_id == chip_id)]
        return df.sort_values("datetime").reset_index(drop=True)

    def tokens(self, rows, layer: int, normalize: bool = True) -> np.ndarray:
        """Token array for row indices; L2-normalized on read by default."""
        rows = np.asarray(rows, dtype=int)
        t = np.load(self.root / f"tokens_L{layer}.npy", mmap_mode="r")[rows].astype("float32")
        if not normalize:
            return t
        nrm = np.linalg.norm(t, axis=-1, keepdims=True)
        return t / np.where(nrm == 0, 1.0, nrm)

    def denormalize(self, tokens_norm: np.ndarray, rows, layer: int) -> np.ndarray:
        """Undo L2 normalization using the stored pre-normalization norms."""
        rows = np.asarray(rows, dtype=int)
        nrm = np.load(self.root / f"norms_L{layer}.npy", mmap_mode="r")[rows]
        return tokens_norm * nrm[..., None]

    def pooled(self, rows, layer: int) -> np.ndarray:
        rows = np.asarray(rows, dtype=int)
        return np.load(self.root / f"pooled_L{layer}.npy", mmap_mode="r")[rows]

    def token_map(self) -> pd.DataFrame:
        """Registry token map: (lake, chip_id, tok_row, tok_col) -> class/sub_zone."""
        import geopandas as gpd
        t = gpd.read_file(str(REGISTRY), layer="tokens")
        return pd.DataFrame(t.drop(columns="geometry"))

    def tokens_for_subzone(self, sub_zone: str, lake_id: str | None = None,
                           start: str | None = None, end: str | None = None,
                           layer: int = 5, classes=("INTERIOR",),
                           normalize: bool = True) -> dict:
        """Token embeddings whose registry token falls in `sub_zone`.

        Returns {"meta": DataFrame, "tokens": (n_rows, n_tokens, 768), "mask": bool}
        where `mask` selects the in-sub-zone tokens along the token axis.
        """
        tm = self.token_map()
        tm = tm[tm["sub_zone"] == sub_zone]
        if lake_id:
            tm = tm[tm["lake"] == lake_id]
        if classes is not None:
            tm = tm[tm["class"].isin(list(classes))]
        if tm.empty:
            raise KeyError(f"no tokens in sub_zone {sub_zone!r}"
                           + (f" for lake {lake_id!r}" if lake_id else ""))

        df = self.meta
        if lake_id:
            df = df[df.lake_id == lake_id]
        if start:
            df = df[df.datetime >= pd.Timestamp(start, tz="UTC")]
        if end:
            df = df[df.datetime <= pd.Timestamp(end, tz="UTC")]
        rows_meta, blocks = [], []
        for _, r in df.iterrows():
            sub = tm[(tm["chip_id"] == r["chip_id"])]
            if sub.empty:
                continue
            idx = (sub["tok_row"].astype(int) * SIDES + sub["tok_col"].astype(int)).to_numpy()
            tok = self.tokens([r["row"]], layer, normalize=normalize)[0]
            blocks.append(tok[idx])
            rows_meta.append(r)
        if not blocks:
            return {"meta": pd.DataFrame(), "tokens": np.zeros((0, 0, EMBED_DIM))}
        return {"meta": pd.DataFrame(rows_meta).reset_index(drop=True),
                "tokens": np.stack(blocks)}

    def stale_check(self) -> pd.DataFrame:
        """Flag rows whose lineage differs from the current code.

        A stale row means: the recipe version, model checkpoint, or layer set
        recorded when it was written no longer matches what this code would
        produce now. Those rows must not be compared against fresh ones.
        """
        cur = current_code_identity()
        df = self.meta.copy()
        available = {str(x) for x in self.manifest["layers"]}
        reasons = []
        for _, r in df.iterrows():
            why = []
            if str(r.get("recipe_version")) != str(cur["recipe_version"]):
                why.append(f"recipe {r.get('recipe_version')} != {cur['recipe_version']}")
            if str(r.get("model_id")) != str(cur["model_id"]):
                why.append(f"model {r.get('model_id')} != {cur['model_id']}")
            if str(r.get("checkpoint_key_hash")) != str(cur.get("parameter_key_hash")):
                why.append("checkpoint differs")
            # a row may legitimately carry several layers ("5,11"); it is stale
            # only if any layer it claims is no longer in the store. An exact
            # string test here flagged every row, which is the opposite of a
            # useful check.
            claimed = {s.strip() for s in str(r.get("layer_index", "")).split(",")
                       if s.strip()}
            missing = claimed - available
            if missing:
                why.append(f"layers {sorted(missing)} not in store")
            reasons.append("; ".join(why))
        df["stale"] = [bool(x) for x in reasons]
        df["stale_reason"] = reasons
        return df

    def summary(self) -> dict:
        return {
            "root": str(self.root),
            "n_rows": int(len(self.meta)),
            "layers": self.manifest.get("layers"),
            "format_version": self.manifest.get("format_version"),
            "lineage": self.manifest.get("lineage"),
            "completed_rows": len(self.progress()),
            "disk_gb": round(sum(f.stat().st_size for f in self.root.glob("*")
                                 if f.is_file()) / 1e9, 3),
        }
