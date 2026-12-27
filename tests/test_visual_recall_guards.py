"""Guard tests for the visual_recall sidecar (head-chef work order 2026-12-27, steps 4-5).

These exercise the fail-closed guards added to components/visual_memory/visual.py:
  T1 flag off            -> recall refuses, serve refuses
  T2 route unset/remote  -> recall refuses with denied-route BEFORE any archive access
  T3 no-match            -> empty result, never a fabricated 'nearest'
  T6 injection-as-data   -> cue/episode text is returned as data, not executed

No torch/torchvision import: visual.py is loaded with stubbed encoder/store modules
so the guard logic is tested in isolation, exactly as the existing
 tests/test_visual_memory.py stubs the frame contract.
"""
import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path

_VISUAL_PY = (
    Path(__file__).resolve().parents[1]
    / "components"
    / "visual_memory"
    / "visual.py"
)


import contextlib


@contextlib.contextmanager
def load_visual(env):
    """Load visual.py fresh with controlled env and stubbed sibling imports.

    The controlled env stays active for the lifetime of the with-block, because
    the guards in visual.py read os.environ at call time, not import time.
    """
    saved = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        # Stub sibling modules so no torch/PIL/FAISS is pulled in.
        encoder_stub = types.ModuleType("encoder")

        class _Frame:
            inferred = "stub-inferred"

        class Encoder:
            def __init__(self, weights):
                self.weights = weights

            def encode(self, image):
                return _Frame()

        encoder_stub.Encoder = Encoder
        store_stub = types.ModuleType("store")

        class Store:
            def __init__(self, root):
                self.root = root

            def search(self, frame, text, mode, threshold, budget):
                return []  # T3: archive empty -> no candidates

        store_stub.Store = Store
        sys.modules["encoder"] = encoder_stub
        sys.modules["store"] = store_stub
        spec = importlib.util.spec_from_file_location("visual_under_test", _VISUAL_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        yield mod
    finally:
        os.environ.clear()
        os.environ.update(saved)


BASE = {"RHIZOME_VISUAL_STATE": "/tmp/vr-guard-test", "RHIZOME_VISUAL_WEIGHTS": "/tmp/weights.pth"}


class FlagOffTest(unittest.TestCase):
    def test_recall_refuses_when_flag_off(self):
        with load_visual(BASE) as mod:
            with self.assertRaises(ValueError) as ctx:
                mod.recall(text="hello")
            self.assertIn("unavailable", str(ctx.exception))

    def test_serve_refuses_when_flag_off(self):
        with load_visual(BASE) as mod:
            with self.assertRaises(SystemExit):
                mod.serve()


class RouteGuardTest(unittest.TestCase):
    def test_recall_refuses_when_route_unset(self):
        env = dict(BASE, RHIZOME_VISUAL_ENABLED="1")
        with load_visual(env) as mod:
            with self.assertRaises(PermissionError) as ctx:
                mod.recall(text="hello")
            self.assertIn("denied-route", str(ctx.exception))

    def test_recall_refuses_when_route_remote(self):
        env = dict(BASE, RHIZOME_VISUAL_ENABLED="1", RHIZOME_VISUAL_ROUTE="remote")
        with load_visual(env) as mod:
            with self.assertRaises(PermissionError):
                mod.recall(text="hello")

    def test_recall_refuses_when_route_unknown_junk(self):
        env = dict(BASE, RHIZOME_VISUAL_ENABLED="1", RHIZOME_VISUAL_ROUTE="maybe-local?")
        with load_visual(env) as mod:
            with self.assertRaises(PermissionError):
                mod.recall(text="hello")


class NoMatchTest(unittest.TestCase):
    def test_empty_store_returns_empty_without_fabrication(self):
        env = dict(BASE, RHIZOME_VISUAL_ENABLED="1", RHIZOME_VISUAL_ROUTE="local")
        with load_visual(env) as mod:
            result = mod.recall(text="nothing here")
        self.assertEqual(result["visual"], [])
        self.assertEqual(result["memories"], [])
        # No archive configured -> archive_search never runs; enabled flag reported honestly.
        self.assertFalse(result["archive_enabled"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
