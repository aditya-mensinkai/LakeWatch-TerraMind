"""New, geographically-aware preprocessing for TerraMind S2L2A embeddings.

Version: PREPROCESSING_RECIPE_VERSION = 'v2.2.0'
(see PREPROCESSING_RECIPE.md §3.1 — the Earth Search BOA offset is NOT
uniform and must be decided per scene empirically.)

This module is additive: the legacy pipeline in ``inference_sentinel2.py``
(13-band index-10 drop, /10000 scaling, whole-image resize) is untouched and
remains reproducible. Everything here replaces those fragile steps with:

  1. By-name band selection (never by index).
  2. Resampling of 20 m / 60 m bands onto the 10 m grid.
  3. Fixed geographic 224x224 chips (2.24 km at 10 m; 14x14 tokens of
     160 m x 160 m each), defined by CRS + origin, identical across dates.
  4. Input scaling matching TerraMind 1.0 pre-training: raw DN ->
     optional BOA offset -> per-band (x - mean) / std.

Evidence for band order and normalization (quoted):
  * terratorch source (installed):
      .venv/Lib/site-packages/terratorch/models/backbones/terramind/model/
      terramind_register.py  lines 94-127  PRETRAINED_BANDS[
          "untok_sen2l2a@224"] = ["COASTAL_AEROSOL", "BLUE", "GREEN", "RED",
          "RED_EDGE_1", "RED_EDGE_2", "RED_EDGE_3", "NIR_BROAD",
          "NIR_NARROW", "WATER_VAPOR", "SWIR_1", "SWIR_2"]
      lines 199-254  v1_pretraining_mean / v1_pretraining_std
      ("untok_sen2l2a@224": mean [1390.458, ..., 1857.648],
       std [2106.761, ..., 1334.311])  -- DN units (x10000 reflectance).
  * IBM/terramind official notebook
      notebooks/terramind_v1_small_sen1floods11.ipynb (github.com/IBM/terramind):
      "Define standardization values. We use the pre-training values here"
      with S2L2A means [1390.458, ...] / stds [2106.761, ...].
  * Copernicus Data Space openEO TerraMind example:
      "Standardization is baked into the ONNX graph, so raw S2 L2A DN ...
      go straight in" and S2 band order B01,B02,B03,B04,B05,B06,B07,B08,
      B8A,B09,B11,B12.
  * TerraMindViT.forward applies no internal scaling (terramind_vit.py),
    so the caller must standardize.

Sentinel-2 processing baseline >= 04.00 note (VERIFIED, per scene):
L2A BOA products carry BOA_ADD_OFFSET = -1000 (introduced 2022-01-25),
i.e. stored DN = reflectance x 10000 + 1000. Pass ``boa_offset=-1000``
(and ``boa_scale`` if changed) when the GeoTIFF stores raw baseline>=04.00
DN with the offset still present; pass 0 when the offset is already
applied or the product predates PB 04.00.

For Earth Search (Element84) `sentinel-2-l2a` COGs the convention is NOT
uniform: most scenes are already offset-free, but a minority (4 scenes in
the 2017-2026 Bellandur archive, all Feb 2022) still carry the +1000
offset. Neither ``earthsearch:boa_offset_applied`` nor the declared
``raster:bands.offset`` predicts which. Decide per scene with the
empirical test in PREPROCESSING_RECIPE.md §3.1:

    OFFSET PRESENT iff p1(B04) >= 1000 DN AND frac(B04 < 500 DN) <= 0.001

over the scene's pooled chip pixels. Never infer the convention from the
date or from the flag alone.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import numpy as np
import rasterio
from rasterio import windows
from rasterio.crs import CRS
from rasterio.transform import Affine, from_origin
from rasterio.warp import Resampling, reproject

PREPROCESSING_RECIPE_VERSION = "v2.2.0"

# ---------------------------------------------------------------------------
# Band bookkeeping
# ---------------------------------------------------------------------------

# Ordered 12 bands expected by TerraMind S2L2A (source: terratorch
# PRETRAINED_BANDS["untok_sen2l2a@224"], see module docstring).
S2L2A_BANDS: tuple[str, ...] = (
    "COASTAL_AEROSOL",  # B1  (60 m)
    "BLUE",             # B2  (10 m)
    "GREEN",            # B3  (10 m)
    "RED",              # B4  (10 m)
    "RED_EDGE_1",       # B5  (20 m)
    "RED_EDGE_2",       # B6  (20 m)
    "RED_EDGE_3",       # B7  (20 m)
    "NIR_BROAD",        # B8  (10 m)
    "NIR_NARROW",       # B8A (20 m)
    "WATER_VAPOR",      # B9  (60 m)
    "SWIR_1",           # B11 (20 m)
    "SWIR_2",           # B12 (20 m)
)

# Sentinel-2 native resolution (metres) per canonical band name.
S2L2A_NATIVE_RES_M: dict[str, int] = {
    "COASTAL_AEROSOL": 60,
    "BLUE": 10,
    "GREEN": 10,
    "RED": 10,
    "RED_EDGE_1": 20,
    "RED_EDGE_2": 20,
    "RED_EDGE_3": 20,
    "NIR_BROAD": 10,
    "NIR_NARROW": 20,
    "WATER_VAPOR": 60,
    "SWIR_1": 20,
    "SWIR_2": 20,
}

# Every name a producer might use for each band. Keys are matched
# case-insensitively after stripping separators.
BAND_ALIASES: dict[str, tuple[str, ...]] = {
    "COASTAL_AEROSOL": ("B01", "B1", "COASTAL_AEROSOL", "COASTALAEROSOL"),
    "BLUE": ("B02", "B2", "BLUE"),
    "GREEN": ("B03", "B3", "GREEN"),
    "RED": ("B04", "B4", "RED"),
    "RED_EDGE_1": ("B05", "B5", "RED_EDGE_1", "REDEDGE1"),
    "RED_EDGE_2": ("B06", "B6", "RED_EDGE_2", "REDEDGE2"),
    "RED_EDGE_3": ("B07", "B7", "RED_EDGE_3", "REDEDGE3"),
    "NIR_BROAD": ("B08", "B8", "NIR_BROAD", "NIRBROAD", "NIR"),
    "NIR_NARROW": ("B8A", "B08A", "NIR_NARROW", "NIRNARROW"),
    "WATER_VAPOR": ("B09", "B9", "WATER_VAPOR", "WATERVAPOR"),
    "SWIR_1": ("B11", "SWIR_1", "SWIR1", "SWIR16"),
    "SWIR_2": ("B12", "SWIR_2", "SWIR2", "SWIR22"),
}

# The cirrus band exists in L1C-style 13-band stacks but NOT in L2A 12-band
# products and is not consumed by the model.
EXCLUDED_L1C_BAND = "CIRRUS"


def _canonicalize(name: str) -> str:
    return "".join(ch for ch in str(name).upper() if ch.isalnum())


def _alias_lookup() -> dict[str, str]:
    table: dict[str, str] = {}
    for canon, aliases in BAND_ALIASES.items():
        for a in aliases:
            key = _canonicalize(a)
            if key in table and table[key] != canon:
                raise RuntimeError(f"Ambiguous alias table: {key}")
            table[key] = canon
    # CIRRUS / B10 aliases
    for a in ("B10", "CIRRUS"):
        table[_canonicalize(a)] = EXCLUDED_L1C_BAND
    return table


_ALIAS_TABLE = _alias_lookup()


def resolve_band_name(name: str) -> str:
    """Map any producer spelling (B04, b4, RED, red) to the canonical name.

    Raises KeyError with a helpful message for unknown names.
    """
    key = _canonicalize(name)
    try:
        return _ALIAS_TABLE[key]
    except KeyError:
        raise KeyError(
            f"Unknown band name {name!r}. Known spellings: "
            f"{sorted(BAND_ALIASES) + ['B10/CIRRUS']}"
        ) from None


def select_bands_by_name(
    bands: Mapping[str, object],
    order: Sequence[str] = S2L2A_BANDS,
) -> list[str]:
    """Return input keys in the model's band order, never by position.

    ``bands`` maps any producer band key (``"B04"``, ``"red"``, ``"RED"``)
    to anything (the caller's array, path, rasterio band index...).  The
    return value is the list of keys, ordered to feed the model.

    Raises
    ------
    ValueError
        If a required band is missing, or if two distinct input keys resolve
        to the same canonical band (ambiguous input).
    """
    canon_to_key: dict[str, str] = {}
    for key in bands:
        canon = resolve_band_name(key)
        if canon == EXCLUDED_L1C_BAND:
            continue  # cirrus is silently allowed but unused
        if canon in canon_to_key and canon_to_key[canon] != key:
            raise ValueError(
                f"Ambiguous band input: {canon_to_key[canon]!r} and {key!r} "
                f"both resolve to {canon}."
            )
        canon_to_key[canon] = key

    missing = [b for b in order if b not in canon_to_key]
    if missing:
        raise ValueError(
            f"Missing required S2L2A bands: {missing}. "
            f"Provided: {sorted(bands)}"
        )
    return [canon_to_key[b] for b in order]


# ---------------------------------------------------------------------------
# Scaling
# ---------------------------------------------------------------------------

# TerraMind 1.0 S2L2A pre-training statistics, in DN (x10000 reflectance).
# Source: terratorch terramind_register.py v1_pretraining_mean/std, confirmed
# by the official IBM/terramind sen1floods11 notebook. DO NOT EDIT unless a
# new official release changes them.
TERRAMIND_V1_S2L2A_MEAN = (
    1390.458, 1503.317, 1718.197, 1853.910, 2199.100, 2779.975,
    2987.011, 3083.234, 3132.220, 3162.988, 2424.884, 1857.648,
)
TERRAMIND_V1_S2L2A_STD = (
    2106.761, 2141.107, 2038.973, 2134.138, 2085.321, 1889.926,
    1820.257, 1871.918, 1753.829, 1797.379, 1434.261, 1334.311,
)

# Sentinel-2 L2A quantification (PB < 04.00): DN = reflectance * 10000.
DN_SCALE = 10000.0


class ScalingError(ValueError):
    pass


def dn_to_reflectance(dn: np.ndarray, boa_offset: float = 0.0) -> np.ndarray:
    """DN -> reflectance, applying the optional PB>=04.00 BOA offset first."""
    x = np.asarray(dn, dtype=np.float64) + float(boa_offset)
    return x / DN_SCALE


def standardize_s2l2a(
    dn: np.ndarray,
    boa_offset: float = 0.0,
    mean: Sequence[float] = TERRAMIND_V1_S2L2A_MEAN,
    std: Sequence[float] = TERRAMIND_V1_S2L2A_STD,
    allow_nan: bool = False,
) -> np.ndarray:
    """Standardize a 12-band DN stack with TerraMind pre-training stats.

    ``dn`` has shape (12, H, W) in the S2L2A_BANDS order.  ``boa_offset``
    is added to DN before standardization (use -1000 for baseline>=04.00
    products whose offset was not applied; 0 otherwise).  Output is float32.
    With ``allow_nan=True``, NaN pixels pass through as NaN (for partial
    chips); the finiteness check applies only to finite-masked data.
    """
    a = np.asarray(dn, dtype=np.float64)
    if a.ndim != 3 or a.shape[0] != 12:
        raise ScalingError(f"Expected (12, H, W) stack, got {a.shape}")
    if not allow_nan and not np.isfinite(a).all():
        raise ScalingError("Non-finite DN values; mask/repair before scaling.")
    if allow_nan and not np.isfinite(a[np.isfinite(a)]).all() and np.isinf(a).any():
        raise ScalingError("Inf values are never allowed; use NaN for nodata.")
    m = np.asarray(mean, dtype=np.float64)[:, None, None]
    s = np.asarray(std, dtype=np.float64)[:, None, None]
    out = (a + float(boa_offset) - m) / s
    return out.astype(np.float32)


def declare_input_units(units: str, boa_offset: float = 0.0):
    """Explicit declaration of what the input numbers mean.

    units:
      'dn'          - integer reflectance x 10000 (post-offset, i.e. the
                      value the pre-training stats were computed on).
      'reflectance' - float reflectance in [0, ~1] (already divided and
                      offset-applied). Will be converted back to DN.
    Returns a converter callable array -> DN.
    """
    u = str(units).strip().lower()
    if u == "dn":
        off = float(boa_offset)
        return lambda a: np.asarray(a, dtype=np.float64) + off
    if u == "reflectance":
        if boa_offset != 0.0:
            raise ScalingError("Offset only meaningful for DN input.")
        return lambda a: np.asarray(a, dtype=np.float64) * DN_SCALE
    raise ScalingError(
        f"units must be 'dn' or 'reflectance', got {units!r}. "
        "The legacy max>2.0 heuristic is deliberately not available here: "
        "declare what your data is."
    )


# ---------------------------------------------------------------------------
# Resampling to the 10 m grid
# ---------------------------------------------------------------------------

def reproject_band_to_grid(
    src: rasterio.io.DatasetReader,
    band_idx: int,
    dst_transform: Affine,
    dst_width: int,
    dst_height: int,
    dst_crs: CRS,
    resampling: Resampling = Resampling.bilinear,
    nodata: float | None = None,
) -> np.ndarray:
    """Reproject one band onto a common 10 m grid.

    Bilinear is used for 20 m/60 m reflectance bands because surface
    reflectance is a continuous field; nearest-neighbour would create
    blocky artefacts at 3x/6x upsampling, and cubic can overshoot into
    physically impossible reflectance. Nodata (including NaN) is mapped to
    ``nan`` so later stages can mask partial coverage.
    """
    dst = np.full((dst_height, dst_width), np.nan, dtype=np.float64)
    src_band = src.read(band_idx).astype(np.float64)
    src_nodata = nodata if nodata is not None else src.nodata
    if src_nodata is not None:
        src_band[src.read(band_idx) == src_nodata] = np.nan
    reproject(
        source=src_band,
        destination=dst,
        src_transform=src.transform,
        src_crs=src.crs,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        resampling=resampling,
        src_nodata=np.nan,
        dst_nodata=np.nan,
    )
    return dst


def build_10m_grid(
    origin_x: float,
    origin_y: float,
    width_px: int,
    height_px: int,
    crs: CRS,
    pixel_size: float = 10.0,
) -> Affine:
    """Affine transform of a 10 m grid anchored at (origin_x, origin_y).

    ``origin_y`` is the TOP (north) edge, rasterio convention.
    """
    return from_origin(origin_x, origin_y, pixel_size, pixel_size) * Affine.translation(
        0, 0
    )


# ---------------------------------------------------------------------------
# Fixed-grid chipping
# ---------------------------------------------------------------------------

CHIP_SIZE = 224          # pixels
CHIP_M = 224 * 10         # 2240 m per chip side at 10 m
TOKEN_GRID = 14           # 14 x 14 tokens per chip
TOKEN_M = 160             # ground size of each token


@dataclass(frozen=True)
class ChipWindow:
    """A fixed geographic chip definition, stable across dates."""
    crs: CRS
    origin_x: float        # left edge (map units)
    origin_y: float        # top edge (map units)
    chip_id: tuple[int, int]  # (row, col) in the chip grid
    pixel_size: float = 10.0
    size: int = CHIP_SIZE

    @property
    def transform(self) -> Affine:
        return from_origin(
            self.origin_x, self.origin_y, self.pixel_size, self.pixel_size
        )

    def pixel_bounds(self):
        return (
            self.origin_x,
            self.origin_y - self.size * self.pixel_size,
            self.origin_x + self.size * self.pixel_size,
            self.origin_y,
        )

    def token_footprint(self, token_row: int, token_col: int):
        """Ground footprint (xmin, ymin, xmax, ymax) of one token."""
        if not (0 <= token_row < self.size // 16):
            raise ValueError("token_row out of range")
        if not (0 <= token_col < self.size // 16):
            raise ValueError("token_col out of range")
        t = self.transform
        x0, y0 = t * (token_col * 16, token_row * 16)
        x1, y1 = t * ((token_col + 1) * 16, (token_row + 1) * 16)
        return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def make_chip_grid(
    crs: CRS,
    grid_origin_x: float,
    grid_origin_y: float,
    n_rows: int,
    n_cols: int,
    pixel_size: float = 10.0,
) -> list[ChipWindow]:
    """Enumerate a fixed grid of chips anchored at a geographic origin.

    The origin is the top-left corner of chip (0, 0). Chip (r, c) covers
    grid_origin_x + c*CHIP_M ... (+CHIP_M), grid_origin_y - r*CHIP_M ...
    (-CHIP_M). Anchoring to the lake geometry makes the SAME chip cut the
    SAME ground on every date, at native 10 m resolution.
    """
    out = []
    for r in range(n_rows):
        for c in range(n_cols):
            out.append(
                ChipWindow(
                    crs=crs,
                    origin_x=grid_origin_x + c * CHIP_M,
                    origin_y=grid_origin_y - r * CHIP_M,
                    chip_id=(r, c),
                    pixel_size=pixel_size,
                )
            )
    return out


@dataclass
class ChipData:
    chip: ChipWindow
    stack: np.ndarray        # (12, 224, 224) DN, may contain NaN
    coverage: float           # fraction of pixels with all 12 bands valid
    transform: Affine
    crs: CRS
    notes: list[str] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return self.coverage >= 0.99


def extract_chip(
    band_sources: Mapping[str, object],
    chip: ChipWindow,
    resampling: Resampling = Resampling.bilinear,
) -> ChipData:
    """Cut one fixed chip from a by-name band source mapping.

    ``band_sources`` maps producer band keys to either:
      * an open ``rasterio.io.DatasetReader`` (single-band file), or
      * a ``(path, band_index)`` tuple, or
      * a path to a single-band GeoTIFF.

    Behaviour at the edges (documented, deterministic):
      * Chip outside the scene footprint entirely -> coverage 0.0, stack NaN.
      * Chip partially outside -> pixels outside become NaN, coverage < 1.
      * Nodata pixels -> NaN, coverage reduced.
      * Chips with coverage < 0.99 are returned but flagged unusable;
        the caller decides to skip or record them.
    """
    keys = select_bands_by_name(band_sources)
    notes: list[str] = []

    h = w = chip.size
    stack = np.full((12, h, w), np.nan, dtype=np.float64)

    for model_idx, key in enumerate(keys):
        src_obj = band_sources[key]
        if isinstance(src_obj, tuple):
            path, bidx = src_obj
            ds = rasterio.open(path)
            own = True
        elif isinstance(src_obj, (str, Path)):
            ds = rasterio.open(src_obj)
            bidx = 1
            own = True
        else:
            ds = src_obj
            bidx = 1
            own = False
        try:
            arr = ds.read(bidx).astype(np.float64)
            if ds.nodata is not None:
                arr[arr == float(ds.nodata)] = np.nan
            dst = np.full((h, w), np.nan, dtype=np.float64)
            reproject(
                source=arr,
                destination=dst,
                src_transform=ds.transform,
                src_crs=ds.crs,
                dst_transform=chip.transform,
                dst_crs=chip.crs,
                src_nodata=np.nan,
                dst_nodata=np.nan,
                resampling=resampling,
            )
            stack[model_idx] = dst
        finally:
            if own:
                ds.close()

    valid = np.isfinite(stack).all(axis=0)
    coverage = float(valid.mean())
    if coverage == 0.0:
        notes.append("chip entirely outside scene / no valid data")
    elif coverage < 1.0:
        notes.append(f"partial coverage {coverage:.3f} (nodata or scene edge)")

    return ChipData(
        chip=chip,
        stack=stack,
        coverage=coverage,
        transform=chip.transform,
        crs=chip.crs,
        notes=notes,
    )


def chip_to_model_tensor(
    chip_data: ChipData,
    units: str = "dn",
    boa_offset: float = 0.0,
    fill: float = 0.0,
) -> "tuple[np.ndarray, float]":
    """Standardize a chip into a (1, 12, 224, 224) model input.

    NaN pixels (edges/nodata) are filled with ``fill`` AFTER
    standardization, so they land on a fixed value (0 = the pre-training
    mean) rather than distorting the statistics.  The returned float is
    the coverage fraction, so callers can skip unusable chips.
    """
    converter = declare_input_units(units, boa_offset)
    dn = converter(chip_data.stack)
    dn = np.where(np.isfinite(dn), dn, np.nan)
    with np.errstate(invalid="ignore"):
        std = standardize_s2l2a(dn, boa_offset=0.0, allow_nan=True)
    std = np.where(np.isfinite(std), std, fill).astype(np.float32)
    return std[None, ...], chip_data.coverage


# ---------------------------------------------------------------------------
# Versioned embedding output
# ---------------------------------------------------------------------------

def save_chip_embeddings(
    embeddings: np.ndarray,
    chip: ChipWindow,
    coverage: float,
    out_path: str | Path,
    library_versions: dict[str, str] | None = None,
) -> Path:
    """Save patch embeddings with the full recipe provenance.

    The .npz records: recipe version, model id, band order, mean/std used,
    chip geographic definition, coverage, and library versions, so stale
    embeddings (old recipe) can be identified and regenerated.
    """
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        "recipe_version": PREPROCESSING_RECIPE_VERSION,
        "model": "terramind_v1_base",
        "modality": "S2L2A",
        "band_order": np.array(S2L2A_BANDS),
        "mean": np.asarray(TERRAMIND_V1_S2L2A_MEAN),
        "std": np.asarray(TERRAMIND_V1_S2L2A_STD),
        "chip_id": np.array(chip.chip_id),
        "origin_x": chip.origin_x,
        "origin_y": chip.origin_y,
        "crs": chip.crs.to_string(),
        "pixel_size": chip.pixel_size,
        "coverage": coverage,
        "boa_offset_applied": np.float64(0.0),
    }
    if library_versions:
        for k, v in library_versions.items():
            meta[f"lib_{k}"] = v
    np.savez_compressed(out, embeddings=embeddings, **meta)
    return out
