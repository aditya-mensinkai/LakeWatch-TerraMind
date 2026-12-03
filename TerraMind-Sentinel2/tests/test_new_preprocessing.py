"""Unit tests for tm_preprocess (recipe v2).

Covers: by-name band selection, missing-band error, ambiguity error,
resampling alignment, scaling (standardization + explicit units),
chip-window determinism, token-to-footprint geometry.

Run:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tm_preprocess as tp

CRS_UTM = CRS.from_epsg(32633)


def write_band(path, data, transform, crs=CRS_UTM, dtype="uint16"):
    with rasterio.open(path, "w", driver="GTiff", height=data.shape[0],
                       width=data.shape[1], count=1, dtype=dtype, crs=crs,
                       transform=transform) as dst:
        dst.write(data.astype(dtype), 1)


class TestBandSelection(unittest.TestCase):
    def test_by_name_order(self):
        assets = {"B8A": 1, "B01": 1, "BLUE": 1, "RED": 1, "GREEN": 1, "B05": 1,
                  "B06": 1, "B07": 1, "B08": 1, "B09": 1, "B11": 1, "B12": 1}
        keys = tp.select_bands_by_name(assets)
        self.assertEqual(len(keys), 12)
        # model order: B1,B2,B3,B4,B5,B6,B7,B8,B8A,B9,B11,B12
        self.assertEqual(
            keys, ["B01", "BLUE", "GREEN", "RED", "B05", "B06", "B07",
                   "B08", "B8A", "B09", "B11", "B12"]
        )

    def test_mixed_spellings(self):
        assets = {"b1": 1, "b02": 1, "green": 1, "B04": 1, "B5": 1, "B06": 1,
                  "B07": 1, "b8": 1, "b8a": 1, "B9": 1, "B11": 1, "B12": 1}
        keys = tp.select_bands_by_name(assets)
        self.assertEqual(keys, ["b1", "b02", "green", "B04", "B5", "B06",
                                "B07", "b8", "b8a", "B9", "B11", "B12"])

    def test_missing_band_raises(self):
        with self.assertRaises(ValueError):
            tp.select_bands_by_name({"B01": 1, "B02": 1})

    def test_ambiguity_raises(self):
        assets = {"B04": 1, "red": 1, "B01": 1, "B02": 1, "B03": 1, "B05": 1,
                  "B06": 1, "B07": 1, "B08": 1, "B8A": 1, "B09": 1,
                  "B11": 1, "B12": 1}
        with self.assertRaises(ValueError):
            tp.select_bands_by_name(assets)

    def test_cirrus_tolerated_but_ignored(self):
        assets = {"B10": 1, "B01": 1, "B02": 1, "B03": 1, "B04": 1, "B05": 1,
                  "B06": 1, "B07": 1, "B08": 1, "B8A": 1, "B09": 1,
                  "B11": 1, "B12": 1}
        keys = tp.select_bands_by_name(assets)
        self.assertNotIn("B10", keys)
        self.assertEqual(len(keys), 12)


class TestResampling(unittest.TestCase):
    def test_20m_to_10m_alignment(self):
        grid = from_origin(0, 200, 10, 10)  # 10 m target, 20x20
        src20 = from_origin(0, 200, 20, 20)  # 20 m source, 10x10
        arr = np.full((10, 10), 1000.0)
        dst = np.full((20, 20), np.nan)
        reproject(source=arr, destination=dst, src_transform=src20,
                  src_crs=CRS_UTM, dst_transform=grid, dst_crs=CRS_UTM,
                  src_nodata=np.nan, dst_nodata=np.nan,
                  resampling=Resampling.bilinear)
        self.assertEqual(dst.shape, (20, 20))
        self.assertTrue(np.isfinite(dst).all())

    def test_resample_preserves_constant(self):
        grid = from_origin(0, 200, 10, 10)
        src60 = from_origin(0, 200, 60, 60)  # 60 m band
        arr = np.full((60, 60), 7.0)  # degenerate: 60px at 60m = 3600 m, mismatch ok
        dst = np.full((20, 20), np.nan)
        reproject(source=arr, destination=dst, src_transform=src60,
                  src_crs=CRS_UTM, dst_transform=grid, dst_crs=CRS_UTM,
                  src_nodata=np.nan, dst_nodata=np.nan,
                  resampling=Resampling.bilinear)
        self.assertTrue(np.allclose(dst, 7.0))


class TestScaling(unittest.TestCase):
    def test_standardize_values(self):
        dn = np.zeros((12, 4, 4))
        for i in range(12):
            dn[i] = tp.TERRAMIND_V1_S2L2A_MEAN[i]
        out = tp.standardize_s2l2a(dn)
        self.assertEqual(out.shape, (12, 4, 4))
        self.assertTrue(np.allclose(out, 0.0, atol=1e-5))

    def test_standardize_boa_offset(self):
        dn = np.zeros((12, 4, 4))
        for i in range(12):
            dn[i] = tp.TERRAMIND_V1_S2L2A_MEAN[i] + 1000  # raw PB04 DN
        out = tp.standardize_s2l2a(dn, boa_offset=-1000.0)
        self.assertTrue(np.allclose(out, 0.0, atol=1e-4))

    def test_nonfinite_raises(self):
        dn = np.zeros((12, 4, 4)); dn[0, 0, 0] = np.nan
        with self.assertRaises(ValueError):
            tp.standardize_s2l2a(dn, allow_nan=False)

    def test_units_declaration(self):
        conv = tp.declare_input_units("reflectance")
        self.assertTrue(np.allclose(conv(np.full((2, 2), 0.1)), 1000.0))
        with self.assertRaises(ValueError):
            tp.declare_input_units("surprise")

    def test_dn_units_with_offset(self):
        conv = tp.declare_input_units("dn", boa_offset=-1000.0)
        self.assertTrue(np.allclose(conv(np.full((2, 2), 3000.0)), 2000.0))


class TestChipping(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmpdir = Path(self._tmp.name)
        self.crs = CRS.from_epsg(32643)
        self.tr = from_origin(0.0, 10000.0, 10.0, 10.0)
        names = ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08",
                 "B8A", "B09", "B11", "B12"]
        self.sources = {}
        for i, bn in enumerate(names):
            p = self.tmpdir / f"{bn}.tif"
            write_band(p, np.full((256, 256), (i + 1) * 1000), self.tr,
                       crs=self.crs)
            self.sources[bn] = str(p)

    def tearDown(self):
        self._tmp.cleanup()

    def test_chip_window_deterministic(self):
        g1 = tp.make_chip_grid(self.crs, 0.0, 10000.0, 2, 2)
        g2 = tp.make_chip_grid(self.crs, 0.0, 10000.0, 2, 2)
        for a, b in zip(g1, g2):
            self.assertEqual(a.transform, b.transform)
            self.assertEqual(a.chip_id, b.chip_id)

    def test_chip_bounds(self):
        chips = tp.make_chip_grid(self.crs, 0.0, 10000.0, 1, 2)
        self.assertEqual(chips[0].pixel_bounds(), (0.0, 7760.0, 2240.0, 10000.0))
        self.assertEqual(chips[1].pixel_bounds(), (2240.0, 7760.0, 4480.0, 10000.0))

    def test_token_footprint_geometry(self):
        chip = tp.make_chip_grid(self.crs, 1000.0, 5000.0, 1, 1)[0]
        fp = chip.token_footprint(0, 0)
        self.assertEqual(fp, (1000.0, 4840.0, 1160.0, 5000.0))
        fp_last = chip.token_footprint(13, 13)
        # top edge of token row 13: y = 5000 - 13*160 = 2920; bottom 2760
        self.assertEqual(fp_last, (1000 + 13 * 160, 5000 - 14 * 160,
                                  1000 + 14 * 160, 5000 - 13 * 160))
        with self.assertRaises(ValueError):
            chip.token_footprint(14, 0)

    def test_extract_chip_by_name(self):
        chip = tp.make_chip_grid(self.crs, 0.0, 10000.0, 1, 1)[0]
        cd = tp.extract_chip(self.sources, chip)
        self.assertEqual(cd.coverage, 1.0)
        self.assertEqual(cd.stack.shape, (12, 224, 224))
        # B8A file holds 9000 and must land at model index 8 (NIR_NARROW)
        self.assertEqual(np.nanmax(cd.stack[8]), 9000.0)
        # B4 holds 4000 at model index 3 (RED)
        self.assertEqual(np.nanmax(cd.stack[3]), 4000.0)

    def test_extract_chip_edge_partial(self):
        edge = tp.ChipWindow(crs=self.crs, origin_x=1200.0,
                             origin_y=10000.0, chip_id=(0, 0))
        cd = tp.extract_chip(self.sources, edge)
        self.assertGreater(cd.coverage, 0.0)
        self.assertLess(cd.coverage, 1.0)
        self.assertFalse(cd.usable)

    def test_extract_chip_off_scene(self):
        far = tp.ChipWindow(crs=self.crs, origin_x=50000.0,
                            origin_y=10000.0, chip_id=(0, 0))
        cd = tp.extract_chip(self.sources, far)
        self.assertEqual(cd.coverage, 0.0)

    def test_chip_to_model_tensor(self):
        chip = tp.make_chip_grid(self.crs, 0.0, 10000.0, 1, 1)[0]
        cd = tp.extract_chip(self.sources, chip)
        t, cov = tp.chip_to_model_tensor(cd)
        self.assertEqual(t.shape, (1, 12, 224, 224))
        self.assertEqual(t.dtype, np.float32)
        self.assertEqual(cov, 1.0)
        z = (4000.0 - tp.TERRAMIND_V1_S2L2A_MEAN[3]) / tp.TERRAMIND_V1_S2L2A_STD[3]
        self.assertAlmostEqual(float(t[0, 3, 0, 0]), z, places=4)


class TestLegacyUnchanged(unittest.TestCase):
    """The legacy entry point must keep working (constraint: no silent
    behaviour changes)."""

    def test_legacy_preprocess_signature(self):
        import inference_sentinel2 as inf
        self.assertEqual(inf.DEFAULT_DROP_BAND_INDEX, 10)
        self.assertEqual(inf.REFLECTANCE_SCALE, 10000.0)
        self.assertEqual(inf.EXPECTED_BANDS, 12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
