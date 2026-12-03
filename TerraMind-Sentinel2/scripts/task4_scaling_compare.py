"""Task 4: quantify embedding change between /10000 scaling (legacy) and
TerraMind pre-training standardization (documented)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import rasterio
import torch
import torch.nn.functional as F

import inference_sentinel2 as inf
import tm_preprocess as tp

path = "sample_data/River_2.tif"
model = inf.load_model(device="cuda")

with rasterio.open(path) as src:
    arr = src.read()  # 13 bands

# Legacy order assumption: index 10 dropped (13-band standard order).
legacy = np.delete(arr, 10, axis=0).astype(np.float64)
legacy = legacy / 10000.0  # legacy rule (max was 4537 > 2.0)
t_legacy = torch.from_numpy(legacy.astype(np.float32))[None]

# Documented: DN -> (x - mean)/std, no division.
doc = (legacy * 10000.0).astype(np.float64)  # back to raw DN
t_doc = torch.from_numpy(tp.standardize_s2l2a(doc, boa_offset=0.0))[None]

print("legacy input range:", float(t_legacy.min()), float(t_legacy.max()))
print("doc    input range:", float(t_doc.min()), float(t_doc.max()))

def run(t):
    with torch.inference_mode():
        out = model(t.to("cuda"))
    e = out[-1].detach().cpu().numpy()
    return e

e_legacy = run(F.interpolate(t_legacy, size=(224, 224), mode="bilinear", align_corners=False))
e_doc = run(F.interpolate(t_doc, size=(224, 224), mode="bilinear", align_corners=False))

a = e_legacy[0].astype(np.float64)
b = e_doc[0].astype(np.float64)
cos = (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))
print("per-token cosine legacy-vs-doc: min %.4f mean %.4f max %.4f" % (cos.min(), cos.mean(), cos.max()))
print("fraction of tokens with cosine < 0.9:", float((cos < 0.9).mean()))
print("fraction of tokens with cosine < 0.7:", float((cos < 0.7).mean()))
pa = a.mean(0); pb = b.mean(0)
print("pooled cosine:", float((pa * pb).sum() / (np.linalg.norm(pa) * np.linalg.norm(pb))))
np.save("outputs/task4_e_legacy.npy", e_legacy)
np.save("outputs/task4_e_doc.npy", e_doc)
print("saved outputs/task4_e_*.npy")
