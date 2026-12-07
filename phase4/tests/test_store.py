"""Phase 4 unit tests for the embedding store and its stale check.

Run from the workspace root:
    python -m unittest phase4/tests/test_store.py -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "phase4"))
sys.path.insert(0, str(ROOT / "TerraMind-Sentinel2"))

from store import EmbeddingStore, N_TOKENS, EMBED_DIM, SIDES   # noqa: E402

LAYER = 5


def make_meta(n=4):
    rows = []
    for i in range(n):
        rows.append({
            "row": i, "lake_id": "bellandur" if i % 2 == 0 else "varthur",
            "chip_id": "BEL_001_000" if i % 2 == 0 else "VAR_000_001",
            "date": f"2020-0{i+1}-01",
            "datetime": pd.Timestamp(f"2020-0{i+1}-01T05:00:00Z"),
            "scene_id": f"SCENE_{i}", "qc_status": "ACCEPT_BASELINE",
            "season": "baseline", "processing_baseline": "5.09",
            "recipe_version": "v2.2.0", "model_id": "terramind_v1_base",
            "layer_index": str(LAYER), "satellite": "2A",
            "checkpoint_key_hash": "deadbeefcafe0000",
        })
    return pd.DataFrame(rows)


class StoreTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "store"
        self.meta = make_meta(4)
        self.store = EmbeddingStore.create(self.root, len(self.meta), [LAYER], self.meta)
        rng = np.random.default_rng(0)
        tok = {LAYER: rng.normal(size=(4, N_TOKENS, EMBED_DIM)).astype("float32")}
        pooled = {LAYER: tok[LAYER].mean(axis=1)}
        norms = {LAYER: np.linalg.norm(tok[LAYER], axis=-1)}
        self.raw = tok[LAYER]
        self.store.write_rows([0, 1, 2, 3], tok, pooled, norms)

    def tearDown(self):
        self._tmp.cleanup()


class TestRoundTrip(StoreTestBase):
    def test_metadata_round_trip(self):
        s = EmbeddingStore.open(self.root)
        self.assertEqual(len(s.meta), 4)
        self.assertEqual(list(s.meta.columns)[:3], ["row", "lake_id", "chip_id"])

    def test_tokens_read_back_exactly(self):
        s = EmbeddingStore.open(self.root)
        got = s.tokens([0, 1, 2, 3], LAYER, normalize=False)
        np.testing.assert_array_equal(got, self.raw)

    def test_for_chip_is_date_sorted(self):
        s = EmbeddingStore.open(self.root)
        df = s.for_chip("bellandur", "BEL_001_000")
        self.assertEqual(len(df), 2)
        self.assertTrue(df["datetime"].is_monotonic_increasing)

    def test_filter_by_column(self):
        s = EmbeddingStore.open(self.root)
        self.assertEqual(len(s.filter(lake_id="bellandur")), 2)
        self.assertEqual(len(s.filter(qc_status="ACCEPT_BASELINE")), 4)
        self.assertEqual(len(s.filter(lake_id=["bellandur", "varthur"])), 4)

    def test_filter_unknown_column_raises(self):
        s = EmbeddingStore.open(self.root)
        with self.assertRaises(KeyError):
            s.filter(nonexistent=1)


class TestNormalisation(StoreTestBase):
    def test_normalized_tokens_have_unit_norm(self):
        s = EmbeddingStore.open(self.root)
        t = s.tokens([0], LAYER, normalize=True)
        nrm = np.linalg.norm(t, axis=-1)
        np.testing.assert_allclose(nrm, 1.0, atol=1e-5)

    def test_denormalize_round_trip(self):
        s = EmbeddingStore.open(self.root)
        n = s.tokens([2], LAYER, normalize=True)
        back = s.denormalize(n, [2], LAYER)
        np.testing.assert_allclose(back, self.raw[2:3], rtol=1e-4, atol=1e-4)

    def test_stored_norms_equal_computed_norms(self):
        s = EmbeddingStore.open(self.root)
        stored = np.asarray(s.array(f"norms_L{LAYER}"))
        computed = np.linalg.norm(self.raw, axis=-1)
        np.testing.assert_allclose(stored, computed, rtol=1e-5)


class TestProgress(StoreTestBase):
    def test_mark_done_and_resume(self):
        s = EmbeddingStore.open(self.root)
        self.assertEqual(s.progress(), {})
        s.mark_done({"0": {"scene_id": "SCENE_0"}, "1": {"scene_id": "SCENE_1"}})
        s2 = EmbeddingStore.open(self.root)
        self.assertEqual(sorted(s2.progress().keys()), ["0", "1"])

    def test_create_refuses_to_clobber(self):
        with self.assertRaises(FileExistsError):
            EmbeddingStore.create(self.root, 4, [LAYER], self.meta)


class TestStaleCheck(StoreTestBase):
    def test_current_rows_are_not_stale(self):
        s = EmbeddingStore.open(self.root)
        res = s.stale_check()
        # recipe/model match; only the checkpoint hash may differ in a fresh env
        stale = res[res.stale]
        self.assertTrue(all("checkpoint" in r for r in stale.stale_reason),
                        f"unexpected stale reasons: {stale.stale_reason.tolist()}")

    def test_old_recipe_is_flagged(self):
        meta = make_meta(4)
        meta["recipe_version"] = "v2.1.0"
        root = Path(self._tmp.name) / "old"
        st = EmbeddingStore.create(root, 4, [LAYER], meta)
        res = st.stale_check()
        self.assertTrue(res.stale.all())
        self.assertTrue(all("recipe" in r for r in res.stale_reason))

    def test_missing_layer_is_flagged(self):
        meta = make_meta(4)
        meta["layer_index"] = "99"
        root = Path(self._tmp.name) / "badlayer"
        st = EmbeddingStore.create(root, 4, [LAYER], meta)
        res = st.stale_check()
        self.assertTrue(res.stale.all())
        self.assertTrue(all("layer" in r for r in res.stale_reason))

    def test_multi_layer_row_is_not_flagged(self):
        """A row carrying several layers ("5,11") is current if all are present.

        Regression test: an exact string membership test flagged every row of
        the real store, because layer_index is "5,11" and the manifest holds
        ["5", "11"].
        """
        meta = make_meta(4)
        meta["layer_index"] = "5,11"
        root = Path(self._tmp.name) / "multilayer"
        st = EmbeddingStore.create(root, 4, [5, 11], meta)
        res = st.stale_check()
        layer_stale = res[res.stale_reason.str.contains("layer")]
        self.assertEqual(len(layer_stale), 0,
                         f"multi-layer rows wrongly flagged: {layer_stale.stale_reason.tolist()}")

    def test_partially_missing_layer_is_flagged(self):
        meta = make_meta(4)
        meta["layer_index"] = "5,99"
        root = Path(self._tmp.name) / "partial"
        st = EmbeddingStore.create(root, 4, [5], meta)
        res = st.stale_check()
        self.assertTrue(all("99" in r for r in res.stale_reason))


class TestSubzoneQuery(StoreTestBase):
    def test_subzone_selects_the_right_tokens(self):
        s = EmbeddingStore.open(self.root)
        # monkeypatch the registry token map with a controlled one
        fake = pd.DataFrame({
            "lake": ["bellandur", "bellandur"],
            "chip_id": ["BEL_001_000", "BEL_001_000"],
            "tok_row": [0, 13], "tok_col": [0, 13],
            "class": ["INTERIOR", "SHORELINE"],
            "sub_zone": ["MAIN_BASIN", "MARGIN"],
            "is_owned": [True, True],
        })
        s.token_map = lambda: fake
        out = s.tokens_for_subzone("MAIN_BASIN", lake_id="bellandur", layer=LAYER)
        # two bellandur rows, one INTERIOR token each
        self.assertEqual(out["tokens"].shape[0], 2)
        self.assertEqual(out["tokens"].shape[1], 1)
        expected = self.raw[0][[0]]      # tok_row=0,tok_col=0 -> index 0
        np.testing.assert_allclose(
            out["tokens"][0][0], expected[0] / np.linalg.norm(expected[0]), atol=1e-5)

    def test_unknown_subzone_raises(self):
        s = EmbeddingStore.open(self.root)
        s.token_map = lambda: pd.DataFrame({
            "lake": [], "chip_id": [], "tok_row": [], "tok_col": [],
            "class": [], "sub_zone": [], "is_owned": []})
        with self.assertRaises(KeyError):
            s.tokens_for_subzone("NOWHERE")


class TestFormat(StoreTestBase):
    def test_arrays_are_memory_mappable(self):
        arr = np.load(self.root / f"tokens_L{LAYER}.npy", mmap_mode="r")
        self.assertEqual(arr.shape, (4, N_TOKENS, EMBED_DIM))
        self.assertEqual(arr.dtype, np.float32)

    def test_manifest_records_lineage(self):
        m = json.loads((self.root / "manifest.json").read_text())
        self.assertEqual(m["format_version"], "1.0.0")
        self.assertIn("recipe_version", m["lineage"])
        self.assertIn("model_id", m["lineage"])
        self.assertEqual(m["layers"], [LAYER])

    def test_token_index_arithmetic(self):
        # tok_row=3, tok_col=5 must map to index 3*14+5
        self.assertEqual(3 * SIDES + 5, 47)


if __name__ == "__main__":
    unittest.main(verbosity=2)