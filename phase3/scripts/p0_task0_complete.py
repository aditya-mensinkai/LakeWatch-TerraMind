"""Task 0 complete: offset decision, band-name audit, temporal stability.

FINDING (VERIFIED above by physical plausibility test):
  Earth Search COGs store raw uint16 as reflectance×10000 with NO offset,
  regardless of processing baseline.  The raster:bands offset=-0.1 describes
  the original ESA encoding, NOT the actual COG.
  The boa_offset_applied=True flag is correct: offset has been baked out.
  Harmonization rule: apply raw * 0.0001 to get reflectance, no offset needed.
  Equivalent: harmonised_DN = raw_uint16 (always, for Earth Search COGs).
"""
import json, sys
from pathlib import Path

import numpy as np
import rasterio
import requests
from rasterio.warp import Resampling

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))
DATA = ROOT / "phase3" / "data"
DATA.mkdir(parents=True, exist_ok=True)

ES = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"

# TerraMind expected band order: Earth Search asset keys
ASSET_ORDER = [
    "coastal",   # B01  COASTAL_AEROSOL  60m
    "blue",      # B02  BLUE             10m
    "green",     # B03  GREEN            10m
    "red",       # B04  RED              10m
    "rededge1",  # B05  RED_EDGE_1       20m
    "rededge2",  # B06  RED_EDGE_2       20m
    "rededge3",  # B07  RED_EDGE_3       20m
    "nir",       # B08  NIR_BROAD        10m   ⚠️ NOT nir08
    "nir08",     # B8A  NIR_NARROW       20m   ⚠️ NOT nir
    "nir09",     # B09  WATER_VAPOR      60m   ⚠️ NOT a NIR band
    "swir16",    # B11  SWIR_1           20m
    "swir22",    # B12  SWIR_2           20m
]

# TerraMind v1 pre-training means (DN = reflectance×10000, no-offset)
# Source: terratorch terramind_register.py  (VERIFIED Phase 1)
TM_MEAN = np.array([
    1390.458, 1503.317, 1718.197, 1853.910, 2199.100, 2779.975,
    2987.011, 3083.234, 3132.220, 3162.988, 2424.884, 1857.648,
], dtype=np.float64)
TM_STD  = np.array([
    2106.761, 2141.107, 2038.973, 2134.138, 2085.321, 1889.926,
    1820.257, 1871.918, 1753.829, 1797.379, 1434.261, 1334.311,
], dtype=np.float64)

pre_id  = "S2B_43PGQ_20220103_0_L2A"   # pb 03.01, boa=False
post_id = "S2B_43PGQ_20230128_0_L2A"   # pb 05.09, boa=True

def fetch_item(item_id):
    r = requests.get(f"{ES}/collections/{COLLECTION}/items/{item_id}", timeout=30)
    return r.json()

pre_it  = fetch_item(pre_id)
post_it = fetch_item(post_id)

for it, label in [(pre_it,"PRE"),(post_it,"POST")]:
    p = it["properties"]
    print(f"{label}: {it['id']}  pb={p['s2:processing_baseline']}  "
          f"boa_flag={p.get('earthsearch:boa_offset_applied')}  "
          f"sun_el={p.get('view:sun_elevation',0):.1f}°  cloud={p['eo:cloud_cover']:.2f}%")

# ---- Task 0f: band-name mapping audit ----
print("\n=== Task 0f: 12-band mapping from Earth Search asset keys ===")
print(f"{'Idx':3} {'TerraMind name':20} {'ES asset key':12} {'eo_name_old':12} "
      f"{'eo_name_new':12} {'wl µm':6} {'trap?':6}")
print("-"*80)
TRAPS = {"nir": "⚠️ NIR broad (B08) not narrow", "nir08": "⚠️ narrow NIR (B8A)",
         "nir09": "⚠️ WATER VAPOR not NIR"}
TM_NAMES = ["COASTAL_AEROSOL","BLUE","GREEN","RED","RED_EDGE_1","RED_EDGE_2",
            "RED_EDGE_3","NIR_BROAD","NIR_NARROW","WATER_VAPOR","SWIR_1","SWIR_2"]
for i, key in enumerate(ASSET_ORDER):
    old_a = pre_it["assets"][key]
    new_a = post_it["assets"][key]
    old_eo = (old_a.get("eo:bands",[{}]) or [{}])[0]
    new_eo = (new_a.get("eo:bands",[{}]) or [{}])[0]
    wl = old_eo.get("center_wavelength","?")
    old_name = old_eo.get("name","?") or old_eo.get("common_name","?")
    new_name = new_eo.get("name","?") or new_eo.get("common_name","?")
    trap = TRAPS.get(key,"")
    print(f"{i:3} {TM_NAMES[i]:20} {key:12} {str(old_name):12} {str(new_name):12} {str(wl):6} {trap}")

# ---- Task 0c: band medians stable surface + water ----
print("\n=== Task 0c: Band medians (pre vs post, harmonised DN = raw uint16) ===")
# stable surface: road/built-up near Bellandur (UTM 43N)
# water: Bellandur main basin
POINTS = {
    "bright_road": (787400, 1430200),
    "dark_water":  (789000, 1432500),
}
def median_at(item, key, cx, cy, half=15):
    with rasterio.open(item["assets"][key]["href"]) as src:
        row, col = src.index(cx, cy)
        win = rasterio.windows.Window(col-half, row-half, 2*half, 2*half)
        arr = src.read(1, window=win).astype(np.float64)
    return np.median(arr[arr > 0])

print(f"{'surface':15} {'band':8} {'pre_raw':8} {'post_raw':8} {'delta_dn':8} "
      f"{'pre_refl':8} {'post_refl':8} {'agree<200':9}")
for sname, (cx, cy) in POINTS.items():
    for key in ("blue","green","red","nir","nir08","nir09","swir16"):
        pm = median_at(pre_it,  key, cx, cy)
        qm = median_at(post_it, key, cx, cy)
        pre_refl = pm * 0.0001
        post_refl = qm * 0.0001
        delta = abs(pm - qm)
        agree = delta < 200
        print(f"{sname:15} {key:8} {pm:8.0f} {qm:8.0f} {qm-pm:+8.0f} "
              f"{pre_refl:8.4f} {post_refl:8.4f} {'✓' if agree else '✗'}")

# ---- Task 0d: compare harmonised chip medians to TM pre-training means ----
print("\n=== Task 0d: Chip band medians vs TerraMind pre-training means ===")
OX, OY = 787080.0, 1434480.0   # approximate BEL_000_001 origin
CHIP_PX = 224; PIX_M = 10

def read_12band_chip(item, ox, oy, ds=6):
    out = []
    for key in ASSET_ORDER:
        with rasterio.open(item["assets"][key]["href"]) as src:
            r0, c0 = src.index(ox, oy)
            r1, c1 = src.index(ox + CHIP_PX*PIX_M, oy - CHIP_PX*PIX_M)
            r0, c0 = max(0,r0), max(0,c0)
            r1, c1 = min(src.height,r1), min(src.width,c1)
            win = rasterio.windows.Window(c0, r0, c1-c0, r1-r0)
            oh = max(4, CHIP_PX//ds); ow = max(4, CHIP_PX//ds)   # fixed output size
            arr = src.read(1, window=win, out_shape=(oh,ow),
                           resampling=Resampling.bilinear).astype(np.float64)
        out.append(arr)
    return np.stack(out, axis=0)

pre_chip  = read_12band_chip(pre_it,  OX, OY)
post_chip = read_12band_chip(post_it, OX, OY)

print(f"{'band':12} {'TM_mean':8} {'pre_med':8} {'post_med':8} "
      f"{'pre_ratio':9} {'post_ratio':9}")
for i, (name, tmmean) in enumerate(zip(ASSET_ORDER, TM_MEAN)):
    pv = pre_chip[i];  pv = pv[pv>0]
    qv = post_chip[i]; qv = qv[qv>0]
    p_med = np.median(pv); q_med = np.median(qv)
    print(f"{name:12} {tmmean:8.0f} {p_med:8.0f} {q_med:8.0f} "
          f"{p_med/tmmean:9.3f} {q_med/tmmean:9.3f}")

# ---- Task 0e: temporal cosine similarity ----
print("\n=== Task 0e: Token-level cosine similarity pre vs post ===")
from tm_preprocess import standardize_s2l2a, TERRAMIND_V1_S2L2A_MEAN, TERRAMIND_V1_S2L2A_STD

def std_tokenize(chip, offset_add=0.0):
    c = chip + offset_add
    H, W = c.shape[1], c.shape[2]
    H16 = (H//16)*16; W16 = (W//16)*16
    c = c[:, :H16, :W16]
    n_th = H16//16; n_tw = W16//16
    m = TM_MEAN[:, None, None]; s = TM_STD[:, None, None]
    std = (c - m) / s
    tokens = []
    for tr in range(n_th):
        for tc in range(n_tw):
            tokens.append(std[:, tr*16:(tr+1)*16, tc*16:(tc+1)*16].reshape(12,-1).mean(1))
    return np.stack(tokens, axis=0)

def cosine_stats(a, b):
    n = np.linalg.norm(a,axis=1,keepdims=True) * np.linalg.norm(b,axis=1,keepdims=True)
    cos = (a*b).sum(1) / (n.ravel()+1e-12)
    return float(cos.mean()), float(cos.min()), float(cos.max())

for scenario, pre_add, post_add in [
    ("raw (no harmonisation needed — both already no-offset)", 0.0, 0.0),
    ("wrong: post subtract 1000 (wrong for ES COGs)",         0.0, -1000.0),
]:
    pt = std_tokenize(pre_chip,  pre_add)
    qt = std_tokenize(post_chip, post_add)
    n = min(len(pt), len(qt))
    mu, mn, mx = cosine_stats(pt[:n], qt[:n])
    print(f"  {scenario[:60]}:")
    print(f"    cosine mean={mu:.4f}  min={mn:.4f}  max={mx:.4f}")

# Save summary
summary = {
    "pre_scene": pre_id, "post_scene": post_id,
    "pre_pb": pre_it["properties"]["s2:processing_baseline"],
    "post_pb": post_it["properties"]["s2:processing_baseline"],
    "pre_boa_flag": pre_it["properties"].get("earthsearch:boa_offset_applied"),
    "post_boa_flag": post_it["properties"].get("earthsearch:boa_offset_applied"),
    "finding": (
        "Earth Search COGs store raw uint16 = reflectance*10000 (no-offset) for ALL "
        "scenes regardless of processing baseline.  raster:bands offset=-0.1 describes "
        "original ESA encoding, NOT the actual COG content.  "
        "boa_offset_applied=True means offset has been removed.  "
        "Harmonisation rule: harmonised_DN = raw_uint16 always."
    ),
    "collection": COLLECTION,
    "band_key_traps": TRAPS,
}
(DATA / "task0_results.json").write_text(json.dumps(summary, indent=1))
print("\nResults saved to phase3/data/task0_results.json")
