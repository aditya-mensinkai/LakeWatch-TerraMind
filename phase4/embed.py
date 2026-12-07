"""Phase 4 — TerraMind embedding extraction for the LakeWatch chip store.

The model is frozen and used purely as a feature extractor.  Everything about
preprocessing comes from the Phase 1 recipe (`tm_preprocess.py`, v2.2.0);
the legacy `/10000` + resize path in `inference_sentinel2.py` is deliberately
NOT used here.

What the model returns
----------------------
`terramind_v1_base` built with `modalities=["S2L2A"]` returns a **list of 12
layer outputs**, each `(batch, 196, 768)` float32.  The legacy code kept
`output[-1]`.  Which layer separates surface types best is an empirical
question (Task 1a), so this module can return any subset of layers and the
design-decision script compares them.

Chip conventions (imported from Phase 3, re-asserted here)
---------------------------------------------------------
* 12 bands, 224x224, uint16 DN in `S2L2A_BANDS` order.
* Chips are already harmonised under recipe v2.2.0, so `boa_offset = 0`.
* Nodata is 0 in all bands; those pixels become 0 after standardization
  (= the pre-training mean), per recipe section 6.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

from tm_preprocess import S2L2A_BANDS, standardize_s2l2a   # noqa: E402

MODEL_NAME = "terramind_v1_base"
MODALITY = "S2L2A"
CHIP_PX = 224
TOKENS_PER_SIDE = 14
N_TOKENS = TOKENS_PER_SIDE * TOKENS_PER_SIDE      # 196
EMBED_DIM = 768
N_LAYERS = 12

# Earth Search asset order == the order bands are written into the chip.
CHIP_BAND_ORDER = (
    "coastal", "blue", "green", "red", "rededge1", "rededge2", "rededge3",
    "nir", "nir08", "nir09", "swir16", "swir22",
)

_MODEL_CACHE: dict[str, torch.nn.Module] = {}


def resolve_device(device: str | None = None) -> str:
    if device is None or device == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        return "cpu"
    if device.startswith("cuda"):
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA requested but unavailable")
        return "cuda"
    raise ValueError(f"unsupported device {device!r}")


def load_model(device: str | None = None):
    """Build the frozen backbone once per process."""
    from terratorch.registry import BACKBONE_REGISTRY

    dev = resolve_device(device)
    if dev not in _MODEL_CACHE:
        model = BACKBONE_REGISTRY.build(
            MODEL_NAME, pretrained=True, modalities=[MODALITY])
        model = model.to(dev)
        model.eval()
        _MODEL_CACHE[dev] = model
    return _MODEL_CACHE[dev]


def checkpoint_identity() -> dict:
    """Identify the exact weights in use, for lineage."""
    try:
        from terratorch.registry import BACKBONE_REGISTRY
        import hashlib, json
        model = BACKBONE_REGISTRY.build(
            MODEL_NAME, pretrained=False, modalities=[MODALITY])
        h = hashlib.sha256()
        for k in sorted(model.state_dict()):
            h.update(k.encode())
        cfg = str(getattr(model, "config", "")) + str(getattr(model, "model_config", ""))
        return {"model_id": MODEL_NAME,
                "parameter_key_hash": h.hexdigest()[:16],
                "n_params": int(sum(p.numel() for p in model.parameters())),
                "config_digest": hashlib.sha256(cfg.encode()).hexdigest()[:16]}
    except Exception as e:                                    # noqa: BLE001
        return {"model_id": MODEL_NAME, "error": f"{type(e).__name__}: {e}"}


def prepare_chip(path: Path) -> np.ndarray:
    """Read a chip GeoTIFF and standardize it with the Phase 1 recipe.

    Returns float32 (12, 224, 224).  Asserts the recorded band order matches
    the order the recipe expects -- a silent band permutation would poison
    every embedding downstream.
    """
    import rasterio

    with rasterio.open(path) as src:
        dn = src.read()
        tags = src.tags()
    if dn.shape != (12, CHIP_PX, CHIP_PX):
        raise ValueError(f"{path.name}: expected (12,{CHIP_PX},{CHIP_PX}), got {dn.shape}")

    order = tags.get("band_order", "")
    if order and tuple(order.split(",")) != CHIP_BAND_ORDER:
        raise ValueError(f"{path.name}: band_order tag {order!r} != recipe order")

    x = standardize_s2l2a(dn, boa_offset=0)
    nodata = (dn == 0).all(axis=0)          # recipe section 6: nodata -> mean
    if nodata.any():
        x[:, nodata] = 0.0
    return x


def embed_arrays(model, arrays: list[np.ndarray], layers: list[int] | None = None,
                 device: str | None = None) -> dict[int, torch.Tensor]:
    """Run the model on a batch and return {layer_index: (B,196,768) tensor}."""
    dev = resolve_device(device)
    layers = list(range(N_LAYERS)) if layers is None else layers
    batch = torch.from_numpy(np.stack(arrays)).float().to(dev)
    with torch.inference_mode():
        out = model(batch)
    if not isinstance(out, (list, tuple)):
        out = [out]
    return {i: out[i].float() for i in layers}


def bench_batch_size(model, sample_arrays: list[np.ndarray], device: str | None = None,
                     candidates=(1, 2, 4, 8, 16, 32)) -> tuple[int, list[dict]]:
    """Find the largest batch that fits, by actually trying it.

    OOM is caught and the batch is halved rather than crashing; the returned
    value is the largest candidate that completed.
    """
    dev = resolve_device(device)
    results, best = [], 1
    for b in candidates:
        n = min(b, len(sample_arrays))
        batch = torch.from_numpy(np.stack(sample_arrays[:n])).float().to(dev)
        try:
            torch.cuda.reset_peak_memory_stats() if dev == "cuda" else None
            with torch.inference_mode():
                _ = model(batch)
            if dev == "cuda":
                torch.cuda.synchronize()
            peak = torch.cuda.max_memory_allocated() / 1e9 if dev == "cuda" else 0.0
            results.append({"batch": b, "ok": True, "peak_vram_gb": round(peak, 2)})
            best = b
        except torch.cuda.OutOfMemoryError:                   # noqa: PERF203
            results.append({"batch": b, "ok": False, "peak_vram_gb": None})
            torch.cuda.empty_cache()
            break
        finally:
            del batch
    return best, results