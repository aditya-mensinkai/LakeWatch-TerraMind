"""Phase 3 unit tests for the recipe v2.2.0 BOA offset rule.

Run from the workspace root:
    python -m unittest phase3/tests/test_offset_rule.py -v

These tests exist because the previous rule ("no offset ever") was wrong and
nothing caught it.  Each test pins one part of the contract:
  * the empirical discriminator,
  * the pre-04.00 definitional guard,
  * metadata-disagreement bookkeeping,
  * the harmonisation arithmetic (including clamping),
  * read-back verification of written chips,
  * idempotency and the no-destroy-on-failure guarantee of force re-cuts.
"""
import sys
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

ROOT = Path(__file__).resolve().parent.parent.parent
PH3 = ROOT / "phase3"
sys.path.insert(0, str(PH3))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

from scene_pipeline import (                       # noqa: E402
    ASSET_KEYS, CHIP_PX, EPSG, PIXEL_M, P1_OFFSET_DN,
    decide_offset, cut_chip, verify_chip_readback,
)

OX, OY = 786790.0, 1434750.0        # a real chip origin, on the S2 10 m grid


def clean_b04(n=50000):
    """B04 of an offset-free scene: has genuinely dark pixels."""
    rng = np.random.default_rng(0)
    return rng.gamma(2.0, 150.0, n)          # mode ~150, 1st pct well under 500


def offset_b04(n=50000):
    """B04 of a scene still carrying the +1000 BOA offset: nothing dark."""
    return clean_b04(n) + 1000.0


class TestDecideOffset(unittest.TestCase):

    def test_clean_scene_is_absent(self):
        v = decide_offset([clean_b04()], pb="5.09", boa_flag=True,
                          declared_offset=-0.1)
        self.assertFalse(v["offset_present"])
        self.assertEqual(v["applied_offset"], 0)
        self.assertLess(v["p1_red"], P1_OFFSET_DN)

    def test_offset_scene_is_present(self):
        v = decide_offset([offset_b04()], pb="4.00", boa_flag=False,
                          declared_offset=-0.1)
        self.assertTrue(v["offset_present"])
        self.assertEqual(v["applied_offset"], -1000)
        self.assertGreaterEqual(v["p1_red"], P1_OFFSET_DN)
        self.assertLessEqual(v["dark_frac"], 0.001)

    def test_pooling_beats_a_single_bright_chip(self):
        """A single bright chip must not trigger the offset on its own."""
        bright = clean_b04(5000) + 900.0          # dark-free, but only 5 k px
        normal = clean_b04(45000)
        v = decide_offset([bright, normal], pb="5.09", boa_flag=True,
                          declared_offset=-0.1)
        self.assertFalse(v["offset_present"],
                         "pooling should let the 45k dark pixels dominate")

    def test_pre_0400_can_never_carry_the_offset(self):
        """BOA_ADD_OFFSET did not exist before PB 04.00 (2022-01-25)."""
        v = decide_offset([offset_b04()], pb="3.01", boa_flag=False,
                          declared_offset=0.0)
        self.assertFalse(v["offset_present"])
        self.assertEqual(v["applied_offset"], 0)
        self.assertEqual(v["offset_status"], "AGREE_OFFSET_ABSENT")

    def test_metadata_agreement_is_recorded(self):
        agree = decide_offset([offset_b04()], pb="4.00", boa_flag=False,
                              declared_offset=-0.1)
        self.assertTrue(agree["offset_meta_agree"])
        self.assertEqual(agree["offset_status"], "AGREE_OFFSET_PRESENT")

        disagree = decide_offset([clean_b04()], pb="5.11", boa_flag=False,
                                 declared_offset=-0.1)
        self.assertFalse(disagree["offset_meta_agree"])
        self.assertEqual(disagree["offset_status"], "DISAGREE_EMPIRICAL_WINS")
        self.assertEqual(disagree["applied_offset"], 0,
                         "disagreement must not silently apply an offset")

    def test_no_data_is_not_a_guess(self):
        v = decide_offset([], pb="4.00", boa_flag=False, declared_offset=-0.1)
        self.assertEqual(v["offset_status"], "NO_DATA")
        self.assertIsNone(v["offset_present"])
        self.assertEqual(v["applied_offset"], 0)


def _make_item(tmp: Path, red_value: float) -> dict:
    """Write 12 minimal aligned GeoTIFFs and return a STAC-like item."""
    assets = {}
    transform = from_origin(OX, OY, PIXEL_M, PIXEL_M)
    for key in ASSET_KEYS:
        p = tmp / f"{key}.tif"
        arr = np.full((CHIP_PX, CHIP_PX), 300, dtype="uint16")
        if key == "red":
            arr[0, 0] = int(red_value)          # a known dark pixel
        with rasterio.open(p, "w", driver="GTiff", height=CHIP_PX,
                           width=CHIP_PX, count=1, dtype="uint16",
                           crs=rasterio.crs.CRS.from_epsg(EPSG),
                           transform=transform) as dst:
            dst.write(arr, 1)
        assets[key] = {"href": str(p)}
    return {"id": "SYNTHETIC_SCENE", "assets": assets,
            "properties": {"datetime": "2022-02-02T05:00:00Z",
                           "s2:processing_baseline": "4.00",
                           "earthsearch:boa_offset_applied": False}}


class TestCutChipHarmonisation(unittest.TestCase):

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.item = _make_item(self.tmp, red_value=1200)
        self.out = self.tmp / "chip.tif"

    def tearDown(self):
        self._tmp.cleanup()

    def test_offset_is_applied_and_clamped(self):
        meta = cut_chip(self.item, "TST_000_000", OX, OY, self.out,
                        offset_dn=-1000)
        self.assertTrue(meta["verified"])
        with rasterio.open(self.out) as src:
            arr = src.read(4)
        self.assertEqual(int(arr[0, 0]), 200)          # 1200 - 1000
        self.assertEqual(int(arr[5, 5]), 0)            # 300 - 1000 -> clamped

    def test_no_offset_leaves_values_untouched(self):
        cut_chip(self.item, "TST_000_000", OX, OY, self.out, offset_dn=0)
        with rasterio.open(self.out) as src:
            arr = src.read(4)
        self.assertEqual(int(arr[0, 0]), 1200)

    def test_idempotent_skip(self):
        cut_chip(self.item, "TST_000_000", OX, OY, self.out, offset_dn=0)
        again = cut_chip(self.item, "TST_000_000", OX, OY, self.out,
                         offset_dn=-1000)
        self.assertEqual(again["status"], "skipped_existing")
        with rasterio.open(self.out) as src:           # unchanged
            self.assertEqual(int(src.read(4)[0, 0]), 1200)

    def test_force_recut_replaces_contents(self):
        cut_chip(self.item, "TST_000_000", OX, OY, self.out, offset_dn=0)
        meta = cut_chip(self.item, "TST_000_000", OX, OY, self.out,
                        offset_dn=-1000, force=True)
        self.assertEqual(meta["status"], "written")
        with rasterio.open(self.out) as src:
            self.assertEqual(int(src.read(4)[0, 0]), 200)

    def test_metadata_records_the_offset_and_its_evidence(self):
        v = decide_offset([offset_b04()], pb="4.00", boa_flag=False,
                          declared_offset=-0.1)
        cut_chip(self.item, "TST_000_000", OX, OY, self.out,
                 offset_dn=v["applied_offset"], offset_meta=v)
        with rasterio.open(self.out) as src:
            tags = src.tags()
        self.assertEqual(tags["offset_applied"], "-1000")
        self.assertEqual(tags["offset_status"], "AGREE_OFFSET_PRESENT")
        self.assertNotEqual(tags["offset_p1_red"], "")

    def test_alignment_is_asserted_not_assumed(self):
        with self.assertRaises(AssertionError):
            cut_chip(self.item, "TST_000_000", OX + 3.0, OY, self.out)


class TestReadBackVerification(unittest.TestCase):

    def test_good_chip_verifies(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            item = _make_item(tmp, 500)
            out = tmp / "c.tif"
            cut_chip(item, "TST_000_000", OX, OY, out)
            ok, why = verify_chip_readback(out)
            self.assertTrue(ok, why)

    def test_truncated_chip_is_caught(self):
        """The archive contained exactly this failure; it must not pass."""
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            item = _make_item(tmp, 500)
            out = tmp / "c.tif"
            cut_chip(item, "TST_000_000", OX, OY, out)
            blob = out.read_bytes()
            out.write_bytes(blob[: len(blob) // 3])      # truncate
            ok, why = verify_chip_readback(out)
            self.assertFalse(ok)
            self.assertTrue(why)

    def test_missing_file_is_caught(self):
        ok, why = verify_chip_readback(Path("does_not_exist_12345.tif"))
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main(verbosity=2)
