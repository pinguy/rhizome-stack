"""Unit tests for the visual_memory Store SQLite sidecar.

The Store under test lives in components/visual_memory/store.py, a sibling of
this tests/ directory once promoted. The frame contract is reproduced locally
as a synthetic dataclass so tests never import encoder.py (which pulls in
torch/torchvision/PIL).
"""
import importlib.util
import shutil
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Locate the component relative to this test file: tests/ -> project root.
_STORE_PY = (
    Path(__file__).resolve().parents[1]
    / "components"
    / "visual_memory"
    / "store.py"
)

if not _STORE_PY.is_file():
    raise SystemExit(f"store.py not found at expected path: {_STORE_PY}")

_spec = importlib.util.spec_from_file_location("visual_memory_store", _STORE_PY)
store = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(store)


@dataclass
class Frame:
    """Synthetic stand-in for encoder.Frame; Store only reads these fields."""

    id: str
    space: str
    observed: str
    inferred: str
    vector: np.ndarray


def make_frame(fid, vector, observed="obs", inferred="inf", space="clip"):
    return Frame(id=fid, space=space, observed=observed, inferred=inferred,
                 vector=np.asarray(vector, dtype=np.float64))


class StoreTest(unittest.TestCase):
    def setUp(self):
        # tempfile.mkdtemp guarantees mode 0700, which Store requires.
        self.root = Path(tempfile.mkdtemp(prefix="visual-store-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.store = store.Store(self.root)

    def rows(self, sql):
        with self.store.connect() as db:
            return [dict(r) for r in db.execute(sql)]

    # -- remember / replacement / duplicate IDs ------------------------------

    def test_model_replacement_after_restart(self):
        self.store.remember(make_frame("a", [1, 0], space="old"), "o")
        self.store.correct("a", "workshop")
        reopened = store.Store(self.root)
        new = make_frame("b", [1, 0, 0], space="new")
        self.assertFalse(reopened.search(frame=new, mode="visual"))
        self.assertEqual(reopened.search(text="workshop")[0]["id"], "a")
        reopened.remember(make_frame("a", [1, 0, 0], space="new"), "o")
        self.assertEqual(reopened.search(frame=new, mode="visual")[0]["id"], "a")
        reopened.reject("b", "a")
        self.assertFalse(store.Store(self.root).search(frame=new))
        self.assertEqual(len(reopened.inspect()), 2)

    def test_duplicate_ids_do_not_create_duplicate_image_rows(self):
        self.store.remember(make_frame("a", [1.0, 1.0], observed="first"), "o1")
        self.store.remember(make_frame("a", [0.0, 1.0], observed="second"), "o2")
        images = self.rows("SELECT id, observed, origin FROM images")
        self.assertEqual(len(images), 1)
        # INSERT OR IGNORE keeps the first observed text; only encoding updates.
        self.assertEqual(images[0]["id"], "a")
        self.assertEqual(images[0]["observed"], "first")

    # -- correct -----------------------------------------------------------

    def test_correct_updates_cue_uri_and_timestamp(self):
        self.store.remember(make_frame("a", [1.0, 0.0]), "o1")
        self.store.correct("a", "a human cue", "rhizome://doc/1")
        row = self.store.inspect()[0]
        self.assertEqual(row["cue"], "a human cue")
        self.assertEqual(row["uri"], "rhizome://doc/1")
        self.assertTrue(row["corrected"])

    def test_correct_rejects_unknown_key_bad_uri_and_long_cue(self):
        with self.assertRaises(KeyError):
            self.store.correct("missing", "cue")
        with self.assertRaises(ValueError):
            self.store.correct("missing", "cue", "not-a-rhizome-uri")
        self.store.remember(make_frame("a", [1.0, 0.0]), "o1")
        with self.assertRaises(ValueError):
            self.store.correct("a", "x" * 513)

    # -- forget ----------------------------------------------------------------

    def test_forget_removes_image_and_cascades_encoding(self):
        self.store.remember(make_frame("a", [1.0, 0.0]), "o1")
        self.assertTrue(self.store.forget("a"))
        self.assertFalse(self.store.forget("a"))
        self.assertEqual(self.rows("SELECT COUNT(*) AS n FROM images")[0]["n"], 0)
        # foreign_keys=ON plus ON DELETE CASCADE must remove the encoding too.
        self.assertEqual(self.rows("SELECT COUNT(*) AS n FROM encodings")[0]["n"], 0)
        self.assertEqual(self.store.search(text="inf"), [])

    # -- search: scores, budget, validation ---------------------------------------

    def test_search_exact_frame_scores_one_and_sorts_first(self):
        for i in range(4):
            self.store.remember(make_frame(f"f{i}", [1.0, 0.0]), "o")
        hits = self.store.search(frame=make_frame("f2", [1.0, 0.0]), budget=3)
        self.assertLessEqual(len(hits), 3)
        exact = [h for h in hits if h["relation"] == "same_file"]
        self.assertEqual(len(exact), 1)
        self.assertEqual(exact[0]["score"], 1.0)
        scores = [h["score"] for h in hits]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_search_budget_caps_results(self):
        for i in range(6):
            self.store.remember(make_frame(f"f{i}", [1.0, 0.0]), "o")
        hits = self.store.search(frame=make_frame("f0", [1.0, 0.0]), budget=2)
        self.assertEqual(len(hits), 2)

    def test_search_rejects_bad_budget_threshold_mode_and_argument_combos(self):
        self.store.remember(make_frame("a", [1.0, 0.0]), "o")
        frame = make_frame("a", [1.0, 0.0])
        with self.assertRaises(ValueError):
            self.store.search(frame=frame, budget=0)
        with self.assertRaises(ValueError):
            self.store.search(frame=frame, budget=11)
        with self.assertRaises(ValueError):
            self.store.search(frame=frame, threshold=0)
        with self.assertRaises(ValueError):
            self.store.search(frame=frame, threshold=1.5)
        with self.assertRaises(ValueError):
            self.store.search(frame=frame, mode="bogus")
        # exactly one of frame/text is required
        with self.assertRaises(ValueError):
            self.store.search(frame=frame, text="inf")
        with self.assertRaises(ValueError):
            self.store.search(frame=None, text="   ")

    def test_search_caption_mode_uses_lexical_overlap(self):
        self.store.remember(make_frame("a", [1.0, 0.0], inferred="red apple on table"), "o")
        self.store.remember(make_frame("b", [0.0, 1.0], inferred="blue car on road"), "o")
        hits = self.store.search(text="red apple", mode="caption", threshold=0.5)
        self.assertEqual([h["id"] for h in hits], ["a"])

    def test_search_visual_mode_uses_vector_similarity(self):
        self.store.remember(make_frame("a", [1.0, 0.0]), "o")
        self.store.remember(make_frame("b", [0.0, 1.0]), "o")
        hits = self.store.search(frame=make_frame("q", [1.0, 0.0], space="clip"),
                                  mode="visual", threshold=0.5)
        # a is parallel to the query (score 1.0); b is orthogonal (score 0.0),
        # Neither key equals the query file digest.
        self.assertEqual(hits[0]["id"], "a")
        self.assertEqual(hits[0]["score"], 1.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
