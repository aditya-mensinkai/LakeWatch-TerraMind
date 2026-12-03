"""Task 7 sanity checks: determinism, device consistency, semantic
separation (MNDWI/NDVI + PCA + linear probe), resize-vs-chip comparison.
Temporal stability (7c) needs a second scene: NOT AVAILABLE in this repo."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import rasterio
import torch
import torch.nn.functional as F

import inference_sentinel2 as inf
import tm_preprocess as tp

model_gpu = inf.load_model(device="cuda")
model_cpu = inf.load_model(device="cpu")

with rasterio.open("sample_data/River_2.tif") as src:
    arr = np.delete(src.read(), 10, axis=0).astype(np.float64)  # 12 bands, assumed standard order
dn = arr

# Documented scaling, whole-image resize to 224 (for comparability with legacy path)
std = tp.standardize_s2l2a(dn, boa_offset=0.0)
t = torch.from_numpy(std)[None]
t224 = F.interpolate(t, size=(224, 224), mode="bilinear", align_corners=False)

def run(model, tensor, device):
    with torch.inference_mode():
        out = model(tensor.to(device))
    return out[-1].detach().cpu().numpy()

# --- 7a determinism (same device, two runs) ---
e1 = run(model_gpu, t224, "cuda")
e2 = run(model_gpu, t224, "cuda")
print("7a determinism: max abs diff =", float(np.abs(e1 - e2).max()))

# --- 7b device consistency ---
ec = run(model_cpu, t224, "cpu")
a, b = e1[0].astype(np.float64), ec[0].astype(np.float64)
cos = (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))
print("7b cpu-vs-gpu: per-token cosine min %.6f mean %.6f max %.6f; max abs diff %.4f"
      % (cos.min(), cos.mean(), cos.max(), float(np.abs(a - b).max())))

# --- 7d semantic separation ---
# per-token indices computed on the resized 224x224 DN (bands in model order)
dn224 = F.interpolate(torch.from_numpy(dn.astype(np.float32))[None], size=(224, 224),
                      mode="bilinear", align_corners=False)[0].numpy()
G = dn224[2]; SWIR1 = dn224[10]; NIR = dn224[7]; R = dn224[3]
mndwi = (G - SWIR1) / (G + SWIR1 + 1e-9)
ndvi = (NIR - R) / (NIR + R + 1e-9)
tok = 16
n_tok = 224 // tok
mndwi_t = mndwi.reshape(n_tok, tok, n_tok, tok).mean(axis=(1, 3))
ndvi_t = ndvi.reshape(n_tok, tok, n_tok, tok).mean(axis=(1, 3))
labels = np.full((n_tok, n_tok), 2, dtype=int)  # 2 = other
labels[mndwi_t > 0.2] = 0                        # water
labels[ndvi_t > 0.35] = 1                        # vegetation
print("7d token counts: water %d, vegetation %d, other %d"
      % ((labels == 0).sum(), (labels == 1).sum(), (labels == 2).sum()))

from sklearn.decomposition import PCA
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split

E = e1[0]  # (196, 768) from documented scaling
y = labels.reshape(-1)
pca = PCA(n_components=2, random_state=0)
P = pca.fit_transform(E)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig, axes = plt.subplots(1, 2, figsize=(12, 5))
for lab, name, color in [(0, "water", "tab:blue"), (1, "vegetation", "tab:green"), (2, "other/built-up", "tab:gray")]:
    m = y == lab
    axes[0].scatter(P[m, 0], P[m, 1], s=10, c=color, label=name, alpha=0.7)
axes[0].legend(); axes[0].set_title("TerraMind token embeddings, PCA (doc scaling)")
im = axes[1].imshow(labels, cmap="Paired", interpolation="nearest")
axes[1].set_title("MNDWI/NDVI token labels")
fig.savefig("outputs/task7d_semantic_pca.png", dpi=130, bbox_inches="tight")
print("7d figure saved: outputs/task7d_semantic_pca.png")

# linear probe, region split: left 7 token columns vs right 7
cols = np.arange(n_tok)
region = (cols[None, :].repeat(n_tok, 0) >= 7).reshape(-1)
tr, te = ~region, region
clf = LogisticRegression(max_iter=2000).fit(E[tr], y[tr])
acc_doc = clf.score(E[te], y[te])
print("7d linear probe (region split, doc scaling): accuracy %.3f" % acc_doc)

# same probe on legacy-scaled embeddings for comparison
e_legacy = np.load("outputs/task4_e_legacy.npy")[0]
clf2 = LogisticRegression(max_iter=2000).fit(e_legacy[tr], y[tr])
acc_legacy = clf2.score(e_legacy[te], y[te])
print("7d linear probe (region split, legacy scaling): accuracy %.3f" % acc_legacy)

# water-vs-vegetation separation distance in embedding space
w = E[y == 0].mean(0); v = E[y == 1].mean(0)
d_wv = np.linalg.norm(w - v) / (np.linalg.norm(w) + np.linalg.norm(v)) * 2
print("7d water-vs-vegetation normalized centroid distance (doc): %.3f" % d_wv)
wl = e_legacy[y == 0].mean(0); vl = e_legacy[y == 1].mean(0)
print("7d water-vs-vegetation normalized centroid distance (legacy): %.3f"
      % (np.linalg.norm(wl - vl) / (np.linalg.norm(wl) + np.linalg.norm(vl)) * 2))

# --- 7e resize-vs-chip ---
# Build a 256x256 synthetic scene by tiling the 64x64 DN image 4x4.
big = np.tile(dn, (1, 4, 4))  # (12, 256, 256) = 2.56 km at 10 m
std_big = tp.standardize_s2l2a(big)
tb = torch.from_numpy(std_big)[None]
# (a) whole-image resize (legacy spatial handling, documented scaling)
ta = F.interpolate(tb, size=(224, 224), mode="bilinear", align_corners=False)
ea = run(model_gpu, ta, "cuda")
# (b) native-resolution fixed chip: centre 224x224 crop
tb_chip = tb[:, :, 16:240, 16:240]
eb = run(model_gpu, tb_chip, "cuda")
pa, pb = ea[0].mean(0).astype(np.float64), eb[0].mean(0).astype(np.float64)
cos_p = float((pa * pb).sum() / (np.linalg.norm(pa) * np.linalg.norm(pb)))
print("7e resize-vs-chip pooled cosine: %.4f  (same 2.56 km scene, both doc scaling)" % cos_p)
# token ground size difference: resize token = 2560m/14 = 182.9 m; chip token = 160 m
print("7e resize token ground size: %.1f m vs chip token: 160 m" % (2560 / 14))

# --- 7c temporal: not possible, single scene ---
print("7c temporal stability: SKIPPED - only one scene (River_2.tif) available.")
