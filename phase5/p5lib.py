"""Phase 5 shared library — baseline selection, indices, drift scoring.

Nothing here computes alerts or thresholds at import time; every threshold is
derived in the calibration scripts and frozen into a versioned artifact.

Conventions
-----------
* Pilot lake: Bellandur. Chips BEL_000_000, BEL_001_000, BEL_001_001.
* Season: summer Mar-May, baseline Oct-Feb, monsoon Jun-Sep (Phase 2).
* Embeddings come from phase4/store; layer 5 is primary and layer 11 is
  carried through every comparison because Phase 4 could not decide which is
  better for change detection.
* Token index = tok_row * 14 + tok_col.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

STORE = ROOT / "phase4" / "store"
REGISTRY = ROOT / "phase2" / "registry" / "lakewatch.gpkg"
DATA = ROOT / "phase5" / "data"
FIGS = ROOT / "phase5" / "figures"
DATA.mkdir(parents=True, exist_ok=True)
FIGS.mkdir(parents=True, exist_ok=True)

LAKE = "bellandur"
LAYERS = [5, 11]
SIDES = 14
N_TOKENS = 196

# --- time split: fixed BEFORE any drift score is computed -------------------
BASELINE_START = "2017-10-01"
BASELINE_END = "2024-02-29"       # end of winter 2023-24
HOLDOUT_START = "2024-10-01"      # next winter onwards
HOLDOUT_END = "2026-11-30"
# the gap Mar-Sep 2024 is summer+monsoon and is scored by neither

# --- dated Phase 0 events (never allowed into the baseline) ----------------
EVENTS = [
    ("2015-05-01", "froth/fire"),
    ("2017-02-01", "fire"),
    ("2017-08-17", "froth"),
    ("2018-06-20", "hyacinth 60%"),
    ("2018-09-26", "froth"),
    ("2023-10-17", "fish_kill"),
]
EVENT_BUFFER_DAYS = 30

# --- band bookkeeping ------------------------------------------------------
# Chips store bands in this order (S2L2A_BANDS).
IDX = {"coastal": 0, "blue": 1, "green": 2, "red": 3, "re1": 4, "re2": 5,
       "re3": 6, "nir": 7, "nir08": 8, "wv": 9, "swir1": 10, "swir2": 11}
# centre wavelengths in nm, same order
WL = np.array([443, 490, 560, 665, 704, 740, 783, 842, 865, 945, 1610, 2190])


def chip_path(chip_id: str, date: str, lake: str = LAKE) -> Path:
    return ROOT / "phase3" / "chips" / lake / chip_id / f"{chip_id}_{date.replace('-', '')}.tif"


# ---------------------------------------------------------------------------
# metadata / selection
# ---------------------------------------------------------------------------

def load_rows() -> pd.DataFrame:
    """Store metadata for Bellandur, with a datetime column."""
    from store import EmbeddingStore
    s = EmbeddingStore.open(STORE)
    m = s.meta[s.meta.lake_id == LAKE].copy()
    m["dt"] = pd.to_datetime(m["datetime"], utc=True).dt.tz_localize(None)
    return m.sort_values(["chip_id", "dt"]).reset_index(drop=True)


def baseline_candidates(rows: pd.DataFrame) -> pd.DataFrame:
    """ACCEPT_BASELINE, baseline season, inside the baseline-fitting window."""
    m = rows[(rows.qc_status == "ACCEPT_BASELINE") & (rows.season == "baseline")].copy()
    m = m[(m.dt >= pd.Timestamp(BASELINE_START)) & (m.dt <= pd.Timestamp(BASELINE_END))]
    return m.sort_values("dt").reset_index(drop=True)


def holdout_candidates(rows: pd.DataFrame) -> pd.DataFrame:
    """Non-summer, later than the baseline-fitting window."""
    m = rows[(rows.qc_status.isin(["ACCEPT_BASELINE", "ACCEPT_ALERT"])) &
             (rows.season != "summer")].copy()
    m = m[(m.dt >= pd.Timestamp(HOLDOUT_START)) & (m.dt <= pd.Timestamp(HOLDOUT_END))]
    return m.sort_values("dt").reset_index(drop=True)


def event_contamination(scenes: pd.DataFrame, buffer_days: int = EVENT_BUFFER_DAYS):
    """Scenes within `buffer_days` of a dated event, with the event that hit."""
    out = []
    for _, r in scenes.iterrows():
        for d, name in EVENTS:
            if abs((r["dt"] - pd.Timestamp(d)).days) <= buffer_days:
                out.append({"scene_id": r["scene_id"], "date": r["date"],
                            "event": f"{d} {name}",
                            "delta_days": int((r["dt"] - pd.Timestamp(d)).days)})
    return pd.DataFrame(out).drop_duplicates("scene_id") if out else pd.DataFrame(
        columns=["scene_id", "date", "event", "delta_days"])


# ---------------------------------------------------------------------------
# token grid / registry
# ---------------------------------------------------------------------------

def token_map() -> pd.DataFrame:
    import geopandas as gpd
    t = gpd.read_file(str(REGISTRY), layer="tokens")
    t = pd.DataFrame(t.drop(columns="geometry"))
    t["tok_index"] = t.tok_row.astype(int) * SIDES + t.tok_col.astype(int)
    return t[t.lake == LAKE].reset_index(drop=True)


# ---------------------------------------------------------------------------
# absolute indices per token
# ---------------------------------------------------------------------------

def token_reflectance(chip_dn: np.ndarray) -> np.ndarray:
    """(12,224,224) DN -> (12,196) token-mean reflectance."""
    a = np.asarray(chip_dn, dtype=np.float32) / 1e4
    t = a.reshape(12, SIDES, 16, SIDES, 16).mean(axis=(2, 4))   # (12,14,14)
    return t.reshape(12, N_TOKENS)


def indices_from_chip(chip_dn: np.ndarray) -> dict[str, np.ndarray]:
    """MNDWI, NDVI and FAI per token (196,), from raw DN in S2L2A band order.

    MNDWI = (B03 - B11) / (B03 + B11)
    NDVI  = (B08 - B04) / (B08 + B04)
    FAI   = B08 - [ B04 + (B11 - B04) * (lambda8 - lambda4)/(lambda11 - lambda4) ]
            (Hu 2009 floating-algae index; >0 indicates a floating mat)
    """
    R = token_reflectance(chip_dn)
    g, r, n, s1 = R[IDX["green"]], R[IDX["red"]], R[IDX["nir"]], R[IDX["swir1"]]
    mndwi = (g - s1) / (g + s1 + 1e-6)
    ndvi = (n - r) / (n + r + 1e-6)
    l4, l8, l11 = WL[IDX["red"]], WL[IDX["nir"]], WL[IDX["swir1"]]
    baseline_line = r + (s1 - r) * (l8 - l4) / (l11 - l4)
    fai = n - baseline_line
    return {"mndwi": mndwi, "ndvi": ndvi, "fai": fai}


def load_indices(scenes: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Per-scene, per-token indices for every chip of the given scenes."""
    import embed as E
    import rasterio
    out = {}
    for _, r in scenes.iterrows():
        p = chip_path(r["chip_id"], r["date"])
        with rasterio.open(p) as src:
            dn = src.read()
        idx = indices_from_chip(dn)
        out[(r["chip_id"], r["date"])] = idx
    return out


# ---------------------------------------------------------------------------
# drift scoring
# ---------------------------------------------------------------------------

def chip_tensor(store, chip_id: str, dates: list[str], layer: int) -> np.ndarray:
    """(n_scenes, 196, 768) L2-normalized token embeddings for one chip."""
    rows = []
    m = store.meta
    for d in dates:
        s = m[(m.lake_id == LAKE) & (m.chip_id == chip_id) & (m.date == d)]
        rows.append(int(s["row"].iloc[0]))
    t = store.tokens(rows, layer, normalize=True)
    return t.astype(np.float32)


def pairwise_cos(X: np.ndarray) -> np.ndarray:
    """(n,n,196) cosine similarity between token embeddings of the same chip."""
    # X: (n,196,768) unit norm
    return np.einsum("itd,jtd->ijt", X, X, optimize=True)


def drift_to_bank(S: np.ndarray, bank_mask: np.ndarray, k: int | None) -> np.ndarray:
    """Cosine distance from each scene's token to its baseline bank.

    S: (n,n,196) similarity. bank_mask: (n,n) bool, True where j is in i's bank.
    k=None -> distance to the bank centroid (mean similarity over the bank).
    k=k    -> 1 - mean of the k highest similarities among the bank.
    Returns (n,196) cosine distance.
    """
    n, _, T = S.shape
    out = np.full((n, T), np.nan, dtype=np.float32)
    for i in range(n):
        js = np.where(bank_mask[i])[0]
        if len(js) == 0:
            continue
        vals = S[i, js, :]                     # (n_bank, T)
        if k is None:
            out[i] = 1.0 - vals.mean(axis=0)
        else:
            kk = min(k, len(js))
            top = -np.sort(-vals, axis=0)[:kk] if False else np.sort(vals, axis=0)[-kk:]
            out[i] = 1.0 - top.mean(axis=0)
    return out


def blocked_bank_mask(dates: pd.Series, block_days: int = 15) -> np.ndarray:
    """Leave out every scene within +-block_days (a blocked validation scheme).

    Prevents the near-duplicate leakage that plain leave-one-out suffers from:
    with LOO a scene scored on a date can still use the scene two days earlier,
    which is nearly the same image.
    """
    d = pd.to_datetime(dates).to_numpy()
    n = len(d)
    mask = np.zeros((n, n), dtype=bool)
    for i in range(n):
        for j in range(n):
            if i != j and abs((d[i] - d[j]).astype("timedelta64[D]").astype(int)) > block_days:
                mask[i, j] = True
    return mask


def loo_bank_mask(dates: pd.Series) -> np.ndarray:
    n = len(dates)
    mask = ~np.eye(n, dtype=bool)
    return mask