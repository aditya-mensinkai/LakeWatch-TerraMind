"""Task 1b v2: build ~60 m/px RGB previews by window-reading the B04/B03/B02
COGs of the selected S2 scene (partial reads, no full-scene download), then
overlay OSM reference + envelope + JRC extent."""
import json
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
import requests
from pyproj import Transformer
from shapely.geometry import Polygon

PH2 = Path(__file__).resolve().parent.parent
DATA = PH2 / "data"
FIG = PH2 / "figures"
FIG.mkdir(parents=True, exist_ok=True)

meta = json.loads((DATA / "s2" / "scene_meta.json").read_text())
print("scene:", meta["item_id"], "epsg:", meta["proj_epsg"])
EPSG = 32643

geoms = gpd.read_file(DATA / "geometries" / "lake_geometries.geojson")
ref = {r.lake: r.geometry for r in geoms[geoms.kind == "reference"].itertuples()}
env = {r.lake: r.geometry for r in geoms[geoms.kind == "envelope"].itertuples()}
core = {r.lake: r.geometry for r in geoms[geoms.kind == "core"].itertuples()}

# fetch asset hrefs for the chosen item
it = requests.get(
    f"https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/{meta['item_id']}",
    timeout=60,
).json()
rgb = {c: it["assets"][c]["href"] for c in ("red", "green", "blue")}
print({c: u[-30:] for c, u in rgb.items()})

for name in ("bellandur", "varthur"):
    r = ref[name]
    b = r.bounds
    margin = 1200.0
    bands = []
    for c in ("red", "green", "blue"):
        with rasterio.open(rgb[c]) as src:
            # window in pixels at 10 m
            row0, col0 = src.index(b[0] - margin, b[3] + margin)
            row1, col1 = src.index(b[2] + margin, b[1] - margin)
            win = rasterio.windows.Window(col0, row0, col1 - col0, row1 - row0)
            # downsample to ~60 m
            out_h = max(20, int((row1 - row0) / 6))
            arr = src.read(1, window=win, out_shape=(out_h, int((col1 - col0) / 6)),
                           resampling=rasterio.enums.Resampling.bilinear)
            bands.append(arr)
            if c == "red":
                win_tr = src.window_transform(win)
                scale = (row1 - row0) / arr.shape[0]
                sub_tr = win_tr * rasterio.Affine.scale(
                    (col1 - col0) / arr.shape[1], (row1 - row0) / arr.shape[0])
    rgb_arr = np.dstack(bands)
    lo, hi = np.percentile(rgb_arr, (2, 98))
    rgb_show = np.clip((rgb_arr - lo) / (hi - lo), 0, 1)
    print(name, "rgb window:", rgb_arr.shape)

    fig, ax = plt.subplots(figsize=(10, 10))
    ax.imshow(rgb_show, extent=(0, rgb_arr.shape[1], rgb_arr.shape[0], 0))
    ax.plot([], [], color="red", lw=2, label="OSM reference (ODbL)")
    ax.plot([], [], color="orange", lw=2, ls="--", label="envelope (OSM + JRC extent)")
    ax.plot([], [], color="cyan", lw=1.5, ls=":", label="JRC permanent core (occ>=50)")

    def to_px(poly):
        from shapely.geometry import MultiPolygon
        polys = list(poly.geoms) if poly.geom_type == "MultiPolygon" else [poly]
        out = []
        for p in polys:
            xs, ys = zip(*p.exterior.coords)
            rows, cols = rasterio.transform.rowcol(sub_tr, xs, ys)
            rows = np.array(rows) - row0
            cols = np.array(cols) - col0
            if len(cols) > 3:
                out.append(Polygon(zip(cols, rows)))
        return out

    for poly in to_px(r):
        ax.plot(*poly.exterior.xy, color="red", lw=2)
    for poly in to_px(env[name]):
        ax.plot(*poly.exterior.xy, color="orange", lw=2, ls="--")
    c = core.get(name)
    if c is not None and not c.is_empty:
        for poly in to_px(c):
            ax.plot(*poly.exterior.xy, color="cyan", lw=1.5, ls=":")
    ax.set_title(f"{name}: boundaries on S2 L2A true colour "
                 f"({meta['item_id'].split('_')[2]}, 43PGQ, cloud {meta['cloud_cover']:.1f}%)")
    ax.legend(loc="upper right")
    fig.savefig(FIG / f"{name}_boundary_overlay.png", dpi=130, bbox_inches="tight")
    print("saved", FIG / f"{name}_boundary_overlay.png")
