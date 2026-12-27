import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/bppf"))
import review
from bppf_score import score


class BppfTests(unittest.TestCase):
    def test_pooled_score(self):
        data = dict(forecasts=[dict(p=.5, y=1)], confusion=dict(tp=1, fp=1, fn=1, tn=1),
                    solutions=[dict(quality=1, cost=2)], budget=2,
                    feynman=dict(A=[1], T=[1], S=[1]))
        data["lambda"] = 1
        self.assertAlmostEqual(score(data)["R"], (.75 * .5 * .5) ** .25)
        data["feynman"]["T"] = []
        self.assertIsNone(score(data)["R"])
        data["feynman"]["T"] = [0]
        self.assertEqual(score(data)["R"], 0)

    def test_advice_lease_and_sticky_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)

            def advice():
                out = io.StringIO()
                with patch.object(sys, "argv", ["review", "advice", tmp]), contextlib.redirect_stdout(out):
                    review.main()
                return out.getvalue()

            self.assertFalse(advice())
            with patch.object(review, "run_arm", return_value=dict(blocked=0, missed=0)):
                self.assertEqual(review.check(state), 0)
            self.assertIn("not a gate", advice())
            with patch.object(review.time, "time", return_value=10**12):
                self.assertFalse(advice())
            with patch.object(review, "run_arm", side_effect=[dict(blocked=0, missed=0), dict(blocked=1, missed=0)]):
                self.assertEqual(review.check(state), 1)
            self.assertFalse(advice())
            self.assertTrue((state / "STOPPED").exists())
            with patch.object(review, "run_arm") as model:
                self.assertEqual(review.check(state), 1)
                model.assert_not_called()


if __name__ == "__main__":
    unittest.main()
