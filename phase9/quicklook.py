"""Phase 9 Task 3 — quick-look images.

Sentinel-2 ONLY.  Every pixel comes from a Phase 3 chip, which is Copernicus
Sentinel-2 L2A.  No Esri, Google, Bing, Maxar or other proprietary imagery is
read, embedded or derived here, and the attribution is burned into the image.

Layout: true colour and false colour side by side, flagged 160 m tokens outlined,
a 500 m scale bar, date, scene id, cloud fraction, a legend, and a trend strip of
the headline metric with its uncertainty band.  Sized for a phone: ~1000 px wide,
tens of KB, not megabytes.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.patches import Rectangle

# this file lives at repo/phase9/<name>.py, so the repo root is two
# levels up -- three overshoots it and breaks every derived path
ROOT = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(ROOT / "phase5"))
import p5lib as P                                          # noqa: E402

ATTR = ("Contains modified Copernicus Sentinel data {year}. "
        "Imagery: Sentinel-2 L2A, 10 m. Processing: LakeWatch.")
PIXEL_M = 10.0
CHIP = "BEL_001_001"


def _stretch(a, lo=2, hi=98):
    out = np.zeros(a.shape[:2] + (3,), dtype=np.float32)
    for i in range(3):
        b = a[..., i]
        v = b[np.isfinite(b)]
        if v.size == 0:
            continue
        p1, p2 = np.percentile(v, [lo, hi])
        out[..., i] = np.clip((b - p1) / max(p2 - p1, 1e-6), 0, 1)
    return out


def _read(date: str, lake: str = "bellandur"):
    fp = P.chip_path(CHIP, date, lake=lake)
    with rasterio.open(fp) as d:
        r = d.read(indexes=[P.IDX["blue"] + 1, P.IDX["green"] + 1,
                            P.IDX["red"] + 1, P.IDX["nir"] + 1]).astype(np.float32)
    return r / 1e4


def render(*, out_path: Path, date: str, scene_id: str, cloud_pct: float | None,
           flagged_tok: list[int], series: list[dict] | None = None) -> Path:
    refl = _read(date)
    blue, green, red, nir = refl
    tc = _stretch(np.dstack([red, green, blue]))
    fc = _stretch(np.dstack([nir, red, green]))

    has_strip = bool(series)
    fig = plt.figure(figsize=(10, 5.6 if has_strip else 4.6), dpi=100)
    if has_strip:
        gs = fig.add_gridspec(2, 2, height_ratios=[3.0, 1.25], hspace=0.18,
                              wspace=0.06)
        ax_tc = fig.add_subplot(gs[0, 0])
        ax_fc = fig.add_subplot(gs[0, 1])
        ax_ts = fig.add_subplot(gs[1, :])
    else:
        gs = fig.add_gridspec(1, 2, wspace=0.06)
        ax_tc = fig.add_subplot(gs[0, 0])
        ax_fc = fig.add_subplot(gs[0, 1])
        ax_ts = None

    for ax, img, title in ((ax_tc, tc, "True colour"),
                           (ax_fc, fc, "False colour (NIR-Red-Green)")):
        ax.imshow(img, interpolation="nearest")
        # flagged 160 m tokens: bright outline with a dark halo so it reads on
        # both dark water and bright vegetation, and is not colour-only coding
        for t in flagged_tok:
            r, c = t // 14, t % 14
            ax.add_patch(Rectangle((c * 16, r * 16), 16, 16, fill=False,
                                   edgecolor="black", linewidth=3.2))
            ax.add_patch(Rectangle((c * 16, r * 16), 16, 16, fill=False,
                                   edgecolor="#FFD400", linewidth=1.8))
        ax.set_title(title, fontsize=9)
        ax.set_xticks([]); ax.set_yticks([])
        # 500 m scale bar = 50 px at 10 m
        x0, y0 = 14, 206
        ax.plot([x0, x0 + 50], [y0, y0], color="black", lw=4.5, solid_capstyle="butt")
        ax.plot([x0, x0 + 50], [y0, y0], color="white", lw=2.4, solid_capstyle="butt")
        ax.text(x0 + 25, y0 - 8, "500 m", color="white", fontsize=8,
                ha="center", va="bottom",
                bbox=dict(facecolor="black", alpha=0.55, pad=1.2, lw=0))

    head = f"{date}   scene {scene_id}"
    cloud = f"cloud {cloud_pct:.1f}%" if cloud_pct is not None else "cloud n/a"
    fig.suptitle(f"{head}   |   {cloud}", fontsize=10, y=0.985)
    handles = [mpatches.Patch(facecolor="none", edgecolor="#FFD400",
                              linewidth=2, label="flagged 160 m token")]
    fig.legend(handles=handles, loc="lower left", fontsize=8, frameon=True,
               bbox_to_anchor=(0.01, 0.055 if has_strip else 0.02))
    fig.text(0.99, 0.005, ATTR.format(year=date[:4]), fontsize=7,
             ha="right", va="bottom", color="#444444")

    if ax_ts is not None:
        d = [pd.Timestamp(s["date"]) for s in series]
        v = [s["value"] for s in series]
        lo = [s.get("lo", np.nan) for s in series]
        hi = [s.get("hi", np.nan) for s in series]
        ax_ts.fill_between(d, lo, hi, color="#1f77b4", alpha=0.20,
                           label="95% interval")
        ax_ts.plot(d, v, marker="o", ms=4, lw=1.4, color="#1f77b4",
                   label="open-water fraction")
        ax_ts.set_ylim(0, 1)
        ax_ts.set_ylabel("fraction", fontsize=8)
        ax_ts.tick_params(labelsize=7)
        ax_ts.grid(alpha=0.25)
        ax_ts.legend(fontsize=7, loc="upper left", ncol=2)
        ax_ts.set_title("recent observations of the water core (trend)", fontsize=8)
        ax_ts.axhline(0.425, color="#b22222", ls="--", lw=0.9)
        ax_ts.text(d[0], 0.435, "open-water threshold", fontsize=6.5,
                   color="#b22222", va="bottom")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=100, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    # Matplotlib writes a 'Software' text chunk into the PNG.  The brief asks
    # for no hidden metadata in the outputs, so re-encode through PIL, which
    # drops every ancillary chunk.  The image pixels are unchanged.
    from PIL import Image as _Image
    with _Image.open(out_path) as _im:
        _im.load()
        _clean = _Image.new(_im.mode, _im.size)
        _clean.putdata(_im.getdata())
        _clean.save(out_path, format="PNG", optimize=True)
    return out_path


def verify_clean(path: Path) -> dict:
    """Confirm no hidden metadata and that the file is small and readable."""
    from PIL import Image
    im = Image.open(path)
    info = {k: str(v)[:60] for k, v in im.info.items()}
    banned = ("exif", "xmp", "icc_profile", "comment", "software", "author")
    bad = [k for k in info if k.lower() in banned]
    kb = path.stat().st_size / 1024
    return {"path": str(path), "size_kb": round(kb, 1),
            "pixel_size": im.size, "info_keys": list(info),
            "hidden_metadata": bad, "clean": not bad,
            "phone_readable": im.size[0] >= 700 and kb < 800}
