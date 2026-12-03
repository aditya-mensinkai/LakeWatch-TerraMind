"""Tasks 2/3/5 verification: by-name band selection, resampling alignment,
fixed-grid chipping determinism, token footprint geometry."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.transform import from_origin

import tm_preprocess as tp

# --- 1. by-name selection, odd spellings ---
assets = {"B8A": None, "b1": None, "blue": None, "red": None,
          "green": None, "B05": None, "B06": None, "B07": None,
          "B08": None, "B09": None, "B11": None, "B12": None, "B10": None}
keys = tp.select_bands_by_name(assets)
expected = ["b1", "blue", "green", "red", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12"]
print("selection result:", keys)
assert keys == expected, "band selection order mismatch"
print("PASS by-name selection with mixed spellings + cirrus tolerated")

# missing band
try:
    tp.select_bands_by_name({"B01": 1, "B02": 1})
    print("FAIL: missing band not detected")
except ValueError as e:
    print("PASS missing-band error:", str(e)[:80])

# ambiguous
try:
    tp.select_bands_by_name({"B04": 1, "red": 1, "B01": 1, "B02": 1, "B03": 1, "B05": 1,
                             "B06": 1, "B07": 1, "B08": 1, "B8A": 1, "B09": 1, "B11": 1, "B12": 1})
    print("FAIL: ambiguity not detected")
except ValueError as e:
    print("PASS ambiguity error:", str(e)[:80])

# --- 2. resampling: 20 m band -> 10 m grid ---
grid = from_origin(0, 200, 10, 10)  # 10 m, 20x20 px
gh, gw = 20, 20
src20 = from_origin(0, 200, 20, 20)  # 20 m, 10x10 px
arr20 = np.arange(100, dtype=np.float32).reshape(1, 10, 10) + 1000
from rasterio.warp import reproject
dst = np.full((gh, gw), np.nan)
reproject(source=arr20, destination=dst, src_transform=src20, src_crs=CRS.from_epsg(32633),
          dst_transform=grid, dst_crs=CRS.from_epsg(32633),
          src_nodata=np.nan, dst_nodata=np.nan, resampling=rasterio.warp.Resampling.bilinear)
print("20m->10m dst shape:", dst.shape, "finite:", np.isfinite(dst).all())
print("value at (0,0):", dst[0, 0], " source (0,0):", arr20[0, 0, 0])
assert dst.shape == (20, 20) and np.isfinite(dst).all()
print("PASS resample shape/finiteness")

# --- 3. chip grid: determinism + token footprint ---
crs = CRS.from_epsg(32643)  # Bengaluru UTM
chips = tp.make_chip_grid(crs, grid_origin_x=0.0, grid_origin_y=10000.0, n_rows=2, n_cols=3)
c00 = chips[0]
print("chip (0,0) bounds:", c00.pixel_bounds())
assert c00.pixel_bounds() == (0.0, 10000 - 2240, 2240, 10000.0)
c12 = [c for c in chips if c.chip_id == (1, 2)][0]
print("chip (1,2) bounds:", c12.pixel_bounds())
assert c12.pixel_bounds() == (2 * 2240.0, 10000 - 2 * 2240.0, 3 * 2240.0, 10000 - 2240.0)
fp = c12.token_footprint(3, 5)
print("token(3,5) footprint of chip(1,2):", fp)
ex = 2 * 2240.0 + 5 * 160.0
ey = 10000 - 2240 - 3 * 160.0
assert fp == (ex, ey - 160.0, ex + 160.0, ey)
print("PASS chip geometry + token footprint arithmetic")

# identical chip windows across two calls
chips2 = tp.make_chip_grid(crs, 0.0, 10000.0, 2, 3)
assert all(a.transform == b.transform for a, b in zip(chips, chips2))
print("PASS chip grid determinism (same origin -> same transforms)")

# --- 4. extract_chip on synthetic 12 single-band files ---
import tempfile
tmp = Path(tempfile.mkdtemp())
# Build one 12-band synthetic scene on the same 10 m grid as chip (0,0),
# 256x256 px so a 224 chip sits fully inside.
big_h = big_w = 256
sources = {}
band_names = ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12"]
tr = from_origin(0.0, 10000.0, 10.0, 10.0)
for i, bn in enumerate(band_names):
    data = np.full((1, big_h, big_w), (i + 1) * 1000, dtype=np.uint16)
    p = tmp / f"{bn}.tif"
    with rasterio.open(p, "w", driver="GTiff", height=big_h, width=big_w, count=1,
                       dtype="uint16", crs=crs, transform=tr) as dstf:
        dstf.write(data)
    sources[bn] = str(p)

chips_local = tp.make_chip_grid(crs, 0.0, 10000.0, 1, 1)
cd = tp.extract_chip(sources, chips_local[0])
print("synthetic chip coverage:", cd.coverage, "stack shape:", cd.stack.shape)
assert cd.coverage == 1.0
assert cd.stack.shape == (12, 224, 224)
# band identity preserved by name: model idx 3 = RED = B04 file (4000 DN)
assert np.nanmax(cd.stack[3]) == 4000.0 and np.nanmin(cd.stack[3]) == 4000.0
# model idx 8 = NIR_NARROW = B8A file (9000)
assert np.nanmax(cd.stack[8]) == 9000.0
print("PASS extract_chip maps files to model channels BY NAME")

# chip shifted half off the scene edge (origin beyond scene)
edge_chip = tp.ChipWindow(crs=crs, origin_x=1200.0, origin_y=10000.0, chip_id=(0, 0))
cd2 = tp.extract_chip(sources, edge_chip)
print("edge chip coverage:", round(cd2.coverage, 3), "notes:", cd2.notes)
assert 0.0 < cd2.coverage < 1.0
far_chip = tp.ChipWindow(crs=crs, origin_x=100000.0, origin_y=10000.0, chip_id=(0, 0))
cd3 = tp.extract_chip(sources, far_chip)
print("far chip coverage:", cd3.coverage, "notes:", cd3.notes)
assert cd3.coverage == 0.0
print("PASS edge + off-scene handling")

# determinism of chip extraction
cd_a = tp.extract_chip(sources, chips_local[0])
cd_b = tp.extract_chip(sources, chips_local[0])
assert np.array_equal(np.nan_to_num(cd_a.stack, nan=-1), np.nan_to_num(cd_b.stack, nan=-1))
print("PASS chip extraction determinism")

# standardization round trip
t, cov = tp.chip_to_model_tensor(cd)
print("model tensor:", t.shape, t.dtype, "coverage:", cov)
assert t.shape == (1, 12, 224, 224) and cov == 1.0
z = (4000.0 - tp.TERRAMIND_V1_S2L2A_MEAN[3]) / tp.TERRAMIND_V1_S2L2A_STD[3]
assert abs(t[0, 3, 0, 0] - z) < 1e-4
print("PASS standardize check: RED band z-score = %.4f" % z)
print("\nALL TASK 2/3/5 CHECKS PASSED")
