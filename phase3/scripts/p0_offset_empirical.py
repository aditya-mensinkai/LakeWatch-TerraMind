"""Task 0c-e: empirical offset check and temporal stability.

Finds one clear pre-2022 and one clear post-2022 Bellandur scene from Oct-Feb
(same season, comparable geometry), reads band medians over:
  - a stable bright surface (rooftop / built-up pixel cluster near Bellandur)
  - deep-water pixels inside the lake

Harmonises both to reflectance-×-10000-no-offset (the convention TerraMind
pre-training statistics are in), then computes cosine similarity of token
embeddings before and after harmonisation.
"""
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
import requests
from pyproj import Transformer
from rasterio.warp import Resampling
from shapely.geometry import box

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
sys.path.insert(0, str(ROOT / "phase2"))

DATA = ROOT / "phase3" / "data"
DATA.mkdir(parents=True, exist_ok=True)

ES = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"
BBOX = [77.60, 12.90, 77.80, 13.00]
EPSG = 32643

# TerraMind v1 pre-training means and stds (from terratorch terramind_register.py,
# VERIFIED in Phase 1 report). These are in DN (reflectance × 10000, no offset).
TERRAMIND_MEAN = np.array([
    1390.458, 1503.317, 1718.197, 1853.910, 2199.100, 2779.975,
    2987.011, 3083.234, 3132.220, 3162.988, 2424.884, 1857.648,
], dtype=np.float64)

# Earth Search asset key → TerraMind band index (12 bands)
ASSET_KEYS = [
    "coastal", "blue", "green", "red",
    "rededge1", "rededge2", "rededge3", "nir",
    "nir08", "nir09", "swir16", "swir22",
]

# ---- find clear scenes ----
def search(dt_range, limit=20, cloud_lt=5):
    r = requests.post(f"{ES}/search", json={
        "collections": [COLLECTION], "bbox": BBOX,
        "datetime": dt_range,
        "query": {"eo:cloud_cover": {"lt": cloud_lt}},
        "limit": limit,
    }, timeout=60)
    return r.json().get("features", [])

def pick_43pgq(items):
    return [it for it in items if "43PGQ" in it["id"]]

# pre-2022: Oct-Feb 2021-22 (before PB 04.00 cutover 25 Jan 2022)
pre_items = search("2021-10-01T00:00:00Z/2022-01-14T23:59:59Z", limit=30, cloud_lt=5)
pre_pgq   = pick_43pgq(pre_items)
# post-2022: Oct-Feb 2022-23
post_items = search("2022-10-01T00:00:00Z/2023-01-31T23:59:59Z", limit=30, cloud_lt=5)
post_pgq   = pick_43pgq(post_items)

print(f"pre-2022 candidates (43PGQ, cloud<5%): {len(pre_pgq)}")
for it in pre_pgq[:5]:
    p = it["properties"]
    print(f"  {it['id']}  pb={p['s2:processing_baseline']}  "
          f"boa={p.get('earthsearch:boa_offset_applied')}  "
          f"cloud={p['eo:cloud_cover']:.2f}%  sun_el={p.get('view:sun_elevation',0):.1f}°")

print(f"\npost-2022 candidates (43PGQ, cloud<5%): {len(post_pgq)}")
for it in post_pgq[:5]:
    p = it["properties"]
    print(f"  {it['id']}  pb={p['s2:processing_baseline']}  "
          f"boa={p.get('earthsearch:boa_offset_applied')}  "
          f"cloud={p['eo:cloud_cover']:.2f}%  sun_el={p.get('view:sun_elevation',0):.1f}°")

pre_scene  = pre_pgq[0]  if pre_pgq  else None
post_scene = post_pgq[0] if post_pgq else None
if not pre_scene or not post_scene:
    print("ERROR: could not find both scenes"); sys.exit(1)

print(f"\nSELECTED:")
print(f"  PRE : {pre_scene['id']}  pb={pre_scene['properties']['s2:processing_baseline']}  "
      f"boa_offset_applied={pre_scene['properties'].get('earthsearch:boa_offset_applied')}")
print(f"  POST: {post_scene['id']}  pb={post_scene['properties']['s2:processing_baseline']}  "
      f"boa_offset_applied={post_scene['properties'].get('earthsearch:boa_offset_applied')}")

# ---- read a small window over two reference areas ----
# Stable bright surface: roof cluster near Bellandur (Outer Ring Road area)
# Approximate centre: 12.924°N 77.660°E (utm approx 787000, 1429000)
# Deep water: Bellandur main basin centre approx 12.936°N 77.665°E
REF_POINTS = {
    "bright_roof":  (787200, 1430800),   # UTM 43N approx
    "deep_water":   (789000, 1431800),
}

def dn_window(item, asset_key, cx, cy, half_px=10):
    """Read a 2*half_px square centred at UTM (cx,cy), return raw uint16 array."""
    href = item["assets"][asset_key]["href"]
    with rasterio.open(href) as src:
        row, col = src.index(cx, cy)
        win = rasterio.windows.Window(col - half_px, row - half_px,
                                      2 * half_px, 2 * half_px)
        return src.read(1, window=win).astype(np.float64)

def raw_to_reflectance(arr, offset_flag: bool) -> np.ndarray:
    """Convert raw uint16 to reflectance."""
    r = arr * 0.0001
    if offset_flag:
        r = r - 0.1
    return r

def raw_to_harmonised_dn(arr, offset_flag: bool) -> np.ndarray:
    """
    Convert raw uint16 → harmonised DN (reflectance × 10000, no-offset convention).
    Pre-2022 (offset_flag=False): harmonised_DN = raw DN  (already no-offset)
    Post-2022 (offset_flag=True): harmonised_DN = raw DN - 1000  (subtract the +1000 baked in)
    """
    if offset_flag:
        return arr - 1000.0
    return arr.copy()

print("\n=== Band medians over reference surfaces ===")
header = f"{'surface':15s} {'band':12s}  pre_raw   post_raw  pre_refl  post_refl  "
header += "pre_harm  post_harm  agree?"
print(header)
print("-" * len(header))

results = {}
for surface, (cx, cy) in REF_POINTS.items():
    results[surface] = {}
    for key in ("blue", "green", "red", "nir", "swir16"):
        pre_arr  = dn_window(pre_scene,  key, cx, cy)
        post_arr = dn_window(post_scene, key, cx, cy)
        pre_flag  = bool(pre_scene["properties"].get("earthsearch:boa_offset_applied"))
        post_flag = bool(post_scene["properties"].get("earthsearch:boa_offset_applied"))

        pm_raw = np.median(pre_arr[pre_arr > 0])
        qm_raw = np.median(post_arr[post_arr > 0])
        pm_refl = raw_to_reflectance(pm_raw, pre_flag)
        qm_refl = raw_to_reflectance(qm_raw, post_flag)
        pm_harm = raw_to_harmonised_dn(pm_raw, pre_flag)
        qm_harm = raw_to_harmonised_dn(qm_raw, post_flag)
        agree = abs(pm_harm - qm_harm) < 300  # within 3% reflectance
        print(f"{surface:15s} {key:12s}  "
              f"{pm_raw:7.0f}  {qm_raw:7.0f}  "
              f"{pm_refl:8.4f}  {qm_refl:8.4f}  "
              f"{pm_harm:8.0f}  {qm_harm:8.0f}  {'✓' if agree else '✗ MISMATCH'}")
        results[surface][key] = dict(
            pre_raw=pm_raw, post_raw=qm_raw,
            pre_refl=pm_refl, post_refl=qm_refl,
            pre_harm=pm_harm, post_harm=qm_harm,
        )

# ---- compare harmonised band medians to TerraMind pre-training means ----
print("\n=== TerraMind pre-training mean comparison ===")
# read full 12-band array for the chip covering the lake
# chip origin from phase 2 registry
# BEL_000_001 is the main chip: origin_x=789120, origin_y=1434400 (from registry)
# (fetch exact from GPKG if available, else use approximate)
try:
    import geopandas as gpd
    chips = gpd.read_file(str(ROOT / "phase2" / "registry" / "lakewatch.gpkg"),
                          layer="chips")
    bel_chip = chips[chips["chip_id"] == "BEL_000_001"].iloc[0]
    ox, oy = bel_chip.origin_x, bel_chip.origin_y
    print(f"  Using chip BEL_000_001: origin ({ox}, {oy})")
except Exception as ex:
    print(f"  Warning: could not read registry ({ex}), using approximate origin")
    ox, oy = 787080.0, 1434480.0

CHIP_PX = 224; PIXEL_M = 10.0

def read_12bands_chip(item, ox, oy, downsample=4):
    """Read all 12 bands over one chip region, return (12, H, W) in raw uint16."""
    out = []
    for key in ASSET_KEYS:
        href = item["assets"][key]["href"]
        with rasterio.open(href) as src:
            row0, col0 = src.index(ox, oy)                   # top-left
            row1, col1 = src.index(ox + CHIP_PX * PIXEL_M,
                                   oy - CHIP_PX * PIXEL_M)   # bottom-right
            win = rasterio.windows.Window(col0, row0,
                                          col1 - col0, row1 - row0)
            oh = max(4, (row1 - row0) // downsample)
            ow = max(4, (col1 - col0) // downsample)
            arr = src.read(1, window=win, out_shape=(oh, ow),
                           resampling=Resampling.bilinear).astype(np.float64)
        out.append(arr)
    return np.stack(out, axis=0)   # (12, H, W)

print("\nReading 12-band chip (downsampled ×4) for pre and post scenes...")
pre_chip  = read_12bands_chip(pre_scene,  ox, oy)
post_chip = read_12bands_chip(post_scene, ox, oy)
pre_flag  = bool(pre_scene["properties"].get("earthsearch:boa_offset_applied"))
post_flag = bool(post_scene["properties"].get("earthsearch:boa_offset_applied"))

pre_chip_harm  = pre_chip  - (1000.0 if pre_flag  else 0.0)
post_chip_harm = post_chip - (1000.0 if post_flag else 0.0)

print("\nBand median comparison (harmonised DN, water mask = val > 0):")
print(f"{'band':12s}  {'TM_mean':8s}  {'pre_harm':8s}  {'post_harm':8s}  "
      f"{'pre_ok':7s}  {'post_ok':7s}  notes")
print("-" * 80)
band_names_short = [
    "coastal","blue","green","red",
    "rededge1","rededge2","rededge3","nir",
    "nir08","nir09","swir16","swir22",
]
pre_ok = post_ok = 0
for i, (name, tm_mean) in enumerate(zip(band_names_short, TERRAMIND_MEAN)):
    p_vals = pre_chip_harm[i]
    q_vals = post_chip_harm[i]
    p_med = np.median(p_vals[p_vals > 0])
    q_med = np.median(q_vals[q_vals > 0])
    # 'ok' = within 50% of TM mean (loose check for scene-averaged values)
    p_ok = abs(p_med - tm_mean) / tm_mean < 0.5
    q_ok = abs(q_med - tm_mean) / tm_mean < 0.5
    if p_ok: pre_ok += 1
    if q_ok: post_ok += 1
    note = ""
    if name in ("nir08","nir09"): note = "⚠️ trap band"
    print(f"{name:12s}  {tm_mean:8.1f}  {p_med:8.1f}  {q_med:8.1f}  "
          f"{'ok' if p_ok else 'FAR':7s}  {'ok' if q_ok else 'FAR':7s}  {note}")
print(f"\nBands within 50% of TM mean: pre={pre_ok}/12  post={post_ok}/12")

# ---- temporal cosine similarity before / after harmonisation ----
print("\n=== Token-level cosine similarity (harmonised vs raw) ===")
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
from tm_preprocess import standardize_s2l2a, TERRAMIND_V1_S2L2A_MEAN, TERRAMIND_V1_S2L2A_STD

# resize both chips to 56×56 for speed
from rasterio.warp import reproject
def resize_to(arr_12hw, h, w):
    from skimage.transform import resize as ski_resize
    return np.stack([
        ski_resize(arr_12hw[i], (h, w), anti_aliasing=True, preserve_range=True)
        for i in range(12)
    ], axis=0)

try:
    from skimage.transform import resize as ski_resize
    has_skimage = True
except ImportError:
    has_skimage = False
    print("skimage not available; using simple slicing for resize")

H, W = pre_chip.shape[1], pre_chip.shape[2]
h56 = min(56, H); w56 = min(56, W)

def std_and_tokenize(chip_hw, offset_applied, harmonise):
    """chip_hw: raw uint16 (12,H,W). Returns (n_tokens,768) of standardised values
    without running the model (we use the standardised chip as a proxy for the token)."""
    # harmonise
    if harmonise:
        c = chip_hw - (1000.0 if offset_applied else 0.0)
    else:
        c = chip_hw.copy()
    # crop to multiple of 16
    H, W = c.shape[1], c.shape[2]
    H16 = (H // 16) * 16; W16 = (W // 16) * 16
    c = c[:, :H16, :W16]
    n_th = H16 // 16; n_tw = W16 // 16
    # standardize
    m = np.array(TERRAMIND_V1_S2L2A_MEAN, dtype=np.float64)[:, None, None]
    s = np.array(TERRAMIND_V1_S2L2A_STD,  dtype=np.float64)[:, None, None]
    std = (c - m) / s   # (12, H16, W16)
    # pool each 16×16 token into a (12,) vector
    tokens = []
    for tr in range(n_th):
        for tc in range(n_tw):
            patch = std[:, tr*16:(tr+1)*16, tc*16:(tc+1)*16]  # (12,16,16)
            tokens.append(patch.reshape(12, -1).mean(axis=1))
    return np.stack(tokens, axis=0)   # (n_tokens, 12)

def cosine_stats(a, b):
    norms_a = np.linalg.norm(a, axis=1, keepdims=True)
    norms_b = np.linalg.norm(b, axis=1, keepdims=True)
    cos = (a * b).sum(axis=1) / (norms_a.ravel() * norms_b.ravel() + 1e-12)
    return float(cos.mean()), float(cos.min()), float(cos.max()), float(cos.std())

for scenario in ["raw (no harmonisation)", "harmonised (subtract 1000 from pb≥04)"]:
    harm = "harmonised" in scenario
    pre_tok  = std_and_tokenize(pre_chip,  pre_flag,  harm)
    post_tok = std_and_tokenize(post_chip, post_flag, harm)
    n = min(len(pre_tok), len(post_tok))
    mu, mn, mx, sd = cosine_stats(pre_tok[:n], post_tok[:n])
    print(f"  {scenario}:")
    print(f"    cosine mean={mu:.4f}  min={mn:.4f}  max={mx:.4f}  std={sd:.4f}")

# save results
(DATA / "task0_offset_results.json").write_text(json.dumps({
    "pre_scene":  pre_scene["id"],
    "post_scene": post_scene["id"],
    "pre_pb":     pre_scene["properties"]["s2:processing_baseline"],
    "post_pb":    post_scene["properties"]["s2:processing_baseline"],
    "pre_boa":    pre_scene["properties"].get("earthsearch:boa_offset_applied"),
    "post_boa":   post_scene["properties"].get("earthsearch:boa_offset_applied"),
    "ref_medians": results,
    "pre_bands_within_50pct_tm": pre_ok,
    "post_bands_within_50pct_tm": post_ok,
}, indent=1, default=str))
print("\nResults saved to phase3/data/task0_offset_results.json")
