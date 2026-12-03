"""Task 1: baseline reproduction + comparison to sample_outputs."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
import torch
import inference_sentinel2 as inf

print("device:", inf.resolve_device("auto"))
model = inf.load_model(device="auto")
emb, pooled = inf.extract_features("sample_data/River_2.tif", model=model, device="auto")
print("fresh embeddings:", emb.shape, emb.dtype, "min", emb.min(), "max", emb.max())
print("fresh pooled:", pooled.shape, pooled.dtype)

ref_e = np.load("sample_outputs/River_2_embeddings.npy")
ref_p = np.load("sample_outputs/River_2_pooled_features.npy")
print("ref embeddings:", ref_e.shape, ref_e.dtype)

def cos(a, b):
    a = a.reshape(-1, a.shape[-1]).astype(np.float64)
    b = b.reshape(-1, b.shape[-1]).astype(np.float64)
    num = (a * b).sum(axis=1)
    den = np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1)
    return num / den

d_e = np.abs(emb.astype(np.float64) - ref_e.astype(np.float64))
print("embeddings max abs diff:", d_e.max(), "mean abs diff:", d_e.mean())
c_tok = cos(emb, ref_e)
print("per-token cosine: min", c_tok.min(), "mean", c_tok.mean(), "max", c_tok.max())
c_p = cos(pooled, ref_p)
print("pooled cosine:", c_p)
d_p = np.abs(pooled.astype(np.float64) - ref_p.astype(np.float64))
print("pooled max abs diff:", d_p.max())
