"""Task 1b: overlay OSM boundaries vs JRC occurrence/extent on the S2
true-colour preview, plus disagreement numbers."""
import json
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
import requests
from rasterio.warp import transform as warp_transform
from shapely.geometry import shape, box

PH2 = Path(__file__).resolve().parent.parent
DATA = PH2 / "data"
FIG = PH2 / "figures"
FIG.mkdir(parents=True, exist_ok=True)

geoms = gpd.read_file(DATA / "geometries" / "lake_geometries.geojson")
ref = {r.lake: r.geometry for r in geoms[geoms.kind == "reference"].itertuples()}
env = {r.lake: r.geometry for r in geoms[geoms.kind == "envelope"].itertuples()}

# --- S2 preview (ungeoreferenced thumbnail: assign the item's tile bbox) ---
item_bbox = [76.840544, 12.560414, 77.860749, 13.560937]  # from STAC item 43PGQ
from rasterio.transform import from_bounds as fb_transform
prev = rasterio.open(DATA / "s2" / "preview_43PGQ.jpg")
img = prev.read().transpose(1, 2, 0)
H, W = prev.height, prev.width
from rasterio.crs import CRS
prev_crs = CRS.from_epsg(4326)
prev_transform = fb_transform(*item_bbox, W, H)
print("preview:", prev.shape, "bbox:", item_bbox)

for name in ("bellandur", "varthur"):
    r = ref[name]
    b = r.bounds
    # geographic window of the preview
    inv_x, inv_y = None, None
    from pyproj import Transformer
    tr = Transformer.from_crs(32643, 4326, always_xy=True)
    margin = 1500.0
    w, s = tr.transform(b[0] - margin, b[1] - margin)
    e, n = tr.transform(b[2] + margin, b[3] + margin)
    # manual window on the tile-bbox-georeferenced preview
    def px_of(lon, lat):
        col = (lon - item_bbox[0]) / (item_bbox[2] - item_bbox[0]) * W
        row = (item_bbox[3] - lat) / (item_bbox[3] - item_bbox[1]) * H
        return col, row
    c0, r0 = px_of(w, n)
    c1, r1 = px_of(e, s)
    sub = prev.read(boundless=True, window=rasterio.windows.Window(
        int(np.floor(c0)), int(np.floor(r0)),
        int(np.ceil(c1 - c0)), int(np.ceil(r1 - r0))), fill_value=120)
    sub = sub.transpose(1, 2, 0) if sub.ndim == 3 else sub
    print(f"{name}: preview window {sub.shape}")

    fig, ax = plt.subplots(figsize=(9, 9))
    extent = (0, sub.shape[1], sub.shape[0], 0)
    ax.imshow(sub / 255.0 if sub.max() > 1.5 else sub, extent=extent)
    fwd = Transformer.from_crs(32643, 4326, always_xy=True)

    def to_px(poly):
        g = gpd.GeoSeries([poly], crs=32643).to_crs(4326).iloc[0]
        polys = list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
        from shapely.geometry import Polygon
        out = []
        for p in polys:
            xs, ys = zip(*p.exterior.coords)
            cols, rows = zip(*[px_of(x, y) for x, y in zip(xs, ys)])
            # shift to window coords
            cols = np.array(cols) - int(np.floor(c0))
            rows = np.array(rows) - int(np.floor(r0))
            if len(cols) > 3:
                out.append(Polygon(zip(cols, rows)))
        return out

    ref_px = to_px(r)
    env_px = to_px(env[name])
    ax.plot([], [], color="red", lw=2.5, label="OSM reference (ODbL)")
    ax.plot([], [], color="orange", lw=2, ls="--", label="envelope (OSM+JRC extent)")
    for poly in ref_px:
        ax.plot(*poly.exterior.xy, color="red", lw=2.5)
    for poly in env_px:
        ax.plot(*poly.exterior.xy, color="orange", lw=2, ls="--")
    ax.set_title(f"{name}: OSM reference (red) vs envelope (orange) on S2 true colour 2026-01-27 (43PGQ)")
    ax.legend()
    ax.set_xlim(0, sub.shape[1]); ax.set_ylim(sub.shape[0], 0)
    fig.savefig(FIG / f"{name}_boundary_overlay.png", dpi=130, bbox_inches="tight")
    print("saved", FIG / f"{name}_boundary_overlay.png")

# --- disagreement numbers ---
comp = json.loads((DATA / "boundary_comparison.json").read_text())
print(json.dumps(comp, indent=1))
