"""Phase 2 unit tests: alignment, ownership, classification, lookup API.

Run from workspace root:
  python -m unittest phase2/tests/test_registry.py -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from shapely.geometry import box
from pyproj import CRS

from lakewatch_registry import (
    _snap_to_s2_grid,
    build_chip_grid,
    build_token_map,
    assign_subzones,
    LakeRegistry,
    S2_ORIGIN_X, S2_ORIGIN_Y, PIXEL_M, CHIP_M, TOKEN_M,
    TOK_PER_ROW, INTERIOR_FRAC, SHORELINE_MIN, GPKG, EPSG,
)
from shapely.geometry import Point, Polygon


class TestS2Alignment(unittest.TestCase):
    def test_snap_to_grid_on_integer_pixel(self):
        """Points already on the grid snap to themselves."""
        x = S2_ORIGIN_X + 500 * PIXEL_M
        y = S2_ORIGIN_Y - 300 * PIXEL_M
        sx, sy = _snap_to_s2_grid(x, y)
        self.assertAlmostEqual(sx, x, places=4)
        self.assertAlmostEqual(sy, y, places=4)

    def test_snap_fractional_offset(self):
        """A point 4.3 m from a grid line snaps to nearest grid edge."""
        x = S2_ORIGIN_X + 100 * PIXEL_M + 4.3
        y = S2_ORIGIN_Y - 50  * PIXEL_M - 2.7
        sx, sy = _snap_to_s2_grid(x, y)
        # result must be on PIXEL_M grid
        dx = (sx - S2_ORIGIN_X) % PIXEL_M
        dy = (S2_ORIGIN_Y - sy) % PIXEL_M
        self.assertLess(dx, 1e-6)
        self.assertLess(dy, 1e-6)

    def test_all_chips_grid_aligned(self):
        """Every chip in a small test grid has its origin on the S2 pixel grid."""
        envelope = box(
            S2_ORIGIN_X + 100, S2_ORIGIN_Y - 2500,
            S2_ORIGIN_X + 2600, S2_ORIGIN_Y - 100
        )
        grid = build_chip_grid("tst", envelope, overlap=False)
        for _, row in grid.iterrows():
            dx = (row.origin_x - S2_ORIGIN_X) % PIXEL_M
            dy = (S2_ORIGIN_Y - row.origin_y) % PIXEL_M
            self.assertLess(dx, 1e-6, f"chip {row.chip_id} not x-aligned")
            self.assertLess(dy, 1e-6, f"chip {row.chip_id} not y-aligned")


class TestChipIdDeterminism(unittest.TestCase):
    def test_chip_ids_stable_across_calls(self):
        envelope = box(
            S2_ORIGIN_X, S2_ORIGIN_Y - CHIP_M * 2,
            S2_ORIGIN_X + CHIP_M * 2, S2_ORIGIN_Y
        )
        g1 = build_chip_grid("xyz", envelope)
        g2 = build_chip_grid("xyz", envelope)
        self.assertEqual(list(g1["chip_id"]), list(g2["chip_id"]))

    def test_chip_id_format(self):
        envelope = box(S2_ORIGIN_X, S2_ORIGIN_Y - CHIP_M,
                       S2_ORIGIN_X + CHIP_M, S2_ORIGIN_Y)
        grid = build_chip_grid("abc", envelope)
        for cid in grid["chip_id"]:
            parts = cid.split("_")
            self.assertEqual(len(parts), 3, cid)
            self.assertEqual(len(parts[0]), 3)
            self.assertTrue(parts[1].isdigit())
            self.assertTrue(parts[2].isdigit())


class TestTokenClassification(unittest.TestCase):
    def _make_grid_and_tokens(self, ref):
        envelope = ref.buffer(200)
        grid = build_chip_grid("tst", envelope)
        tdf = build_token_map(grid, ref, None, envelope)
        return tdf

    def test_fully_interior_token(self):
        """A reference polygon filling one token cell to >95% → INTERIOR."""
        # Build a grid, find a chip, place ref exactly inside token (3,5)
        env = box(S2_ORIGIN_X + 50, S2_ORIGIN_Y - 2500,
                  S2_ORIGIN_X + 2500, S2_ORIGIN_Y - 50)
        grid = build_chip_grid("tst", env)
        chip = grid.iloc[0]
        ox, oy = chip.origin_x, chip.origin_y
        tx0 = ox + 5 * TOKEN_M
        ty1 = oy - 3 * TOKEN_M
        ty0 = ty1 - TOKEN_M
        # ref = 1 m inside the token cell → ref_overlap ≈ 0.975 → INTERIOR
        ref = box(tx0 + 1, ty0 + 1, tx0 + TOKEN_M - 1, ty1 - 1)
        tdf = build_token_map(grid, ref, None, env)
        interior = tdf[tdf["class"] == "INTERIOR"]
        self.assertGreater(len(interior), 0,
                           "Expected INTERIOR token for a 97%-filled cell")

    def test_outside_token(self):
        """Tokens far from the reference are OUTSIDE."""
        ref = box(S2_ORIGIN_X + 1000, S2_ORIGIN_Y - 1000,
                  S2_ORIGIN_X + 1200, S2_ORIGIN_Y - 800)
        envelope = ref.buffer(400)
        grid = build_chip_grid("tst", envelope)
        tdf = build_token_map(grid, ref, None, envelope)
        outside = tdf[tdf["class"] == "OUTSIDE"]
        self.assertGreater(len(outside), 0)

    def test_classification_exhaustive(self):
        """Every token is exactly one of INTERIOR/SHORELINE/OUTSIDE."""
        ref = box(S2_ORIGIN_X + 50, S2_ORIGIN_Y - 2000,
                  S2_ORIGIN_X + 2000, S2_ORIGIN_Y - 50)
        tdf = self._make_grid_and_tokens(ref)
        self.assertEqual(len(tdf[~tdf["class"].isin(["INTERIOR","SHORELINE","OUTSIDE"])]), 0)


class TestOwnershipRule(unittest.TestCase):
    def test_no_overlap_all_tokens_uniquely_owned(self):
        """No-overlap grid: every token's centroid is inside exactly one chip."""
        ref = box(S2_ORIGIN_X + 100, S2_ORIGIN_Y - 2300,
                  S2_ORIGIN_X + 2200, S2_ORIGIN_Y - 100)
        grid = build_chip_grid("tst", ref.buffer(100), overlap=False)
        tdf = build_token_map(grid, ref, None, ref.buffer(100))
        # each owned token must map back to its chip
        owned = tdf[tdf["is_owned"]]
        for _, row in owned.iterrows():
            self.assertEqual(row["chip_id"], row["owner_chip"])

    def test_duplicate_tokens_in_overlap_grid_resolved(self):
        """With 50% overlap, all tokens have exactly one owner."""
        ref = box(S2_ORIGIN_X + 100, S2_ORIGIN_Y - 2300,
                  S2_ORIGIN_X + 2200, S2_ORIGIN_Y - 100)
        grid = build_chip_grid("tst", ref.buffer(100), overlap=True)
        tdf = build_token_map(grid, ref, None, ref.buffer(100))
        # unique token_ids
        owned = tdf[tdf["is_owned"]]
        ids = owned["token_id"].tolist()
        self.assertEqual(len(ids), len(set(ids)),
                         "Duplicate token_ids in owned set")


class TestFootprintRoundTrip(unittest.TestCase):
    def test_centroid_roundtrip(self):
        """Centroid of token (chip_id, r, c) → recompute from chip origin
        → matches stored centroid_x, centroid_y."""
        ref = box(S2_ORIGIN_X + 50, S2_ORIGIN_Y - 2500,
                  S2_ORIGIN_X + 2500, S2_ORIGIN_Y - 50)
        grid = build_chip_grid("tst", ref.buffer(100))
        tdf = build_token_map(grid, ref, None, ref.buffer(100))
        interior = tdf[(tdf["class"] == "INTERIOR") & tdf["is_owned"]]
        import numpy as np
        for _, row in interior.head(5).iterrows():
            chip_row = grid[grid["chip_id"] == row["chip_id"]].iloc[0]
            expected_x = chip_row.origin_x + row["tok_col"] * TOKEN_M + TOKEN_M / 2
            expected_y = chip_row.origin_y - row["tok_row"] * TOKEN_M - TOKEN_M / 2
            self.assertAlmostEqual(row["centroid_x"], expected_x, places=1)
            self.assertAlmostEqual(row["centroid_y"], expected_y, places=1)


class TestRegistryAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not GPKG.exists():
            raise unittest.SkipTest("Registry GPKG not built yet")
        cls.reg = LakeRegistry(GPKG)

    def test_query_token_returns_dict(self):
        """query_token returns a dict with required keys."""
        tok = self.reg.tokens[self.reg.tokens["lake"].isin(["bellandur","varthur"])].iloc[0]
        result = self.reg.query_token(tok["chip_id"], tok["tok_row"], tok["tok_col"])
        for key in ("token_id","lake","chip_id","tok_row","tok_col","class",
                    "owner_chip","is_owned","sub_zone","ref_overlap","footprint"):
            self.assertIn(key, result, f"Missing key: {key}")

    def test_query_token_missing_raises(self):
        with self.assertRaises(KeyError):
            self.reg.query_token("NONEXISTENT_000_000", 99, 99)

    def test_query_subzone_returns_list(self):
        result = self.reg.query_subzone("bellandur", "MAIN_BASIN")
        self.assertIsInstance(result, list)
        self.assertGreater(len(result), 0)

    def test_query_subzone_all_owned(self):
        """Every token returned from query_subzone is owned."""
        for lake in ("bellandur", "varthur"):
            for zone in ("MAIN_BASIN", "MARGIN"):
                toks = self.reg.query_subzone(lake, zone)
                for t in toks:
                    self.assertTrue(t["is_owned"], f"{t['token_id']} not owned")

    def test_hussain_sagar_placeholder(self):
        """Hussain Sagar exists as a placeholder row."""
        lakes = self.reg.lakes
        hs = lakes[lakes["lake_id"] == "hussain_sagar"]
        self.assertEqual(len(hs), 1)
        self.assertIn("PLACEHOLDER", str(hs.iloc[0]["osm_rel"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
