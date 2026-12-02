"""A2 tests: mutators produce real mutated images + records."""
import unittest
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent.parent
IMG_DIR = HERE / "data" / "images"

import sys
sys.path.insert(0, str(HERE.parent))
from assignment2_vlm_attack_defense.src import mutators  # noqa: E402


class TestMutators(unittest.TestCase):
    def test_all_four_mutators(self):
        base = IMG_DIR / "img-laptop-good.jpg"
        arr0 = cv2.imread(str(base))
        self.assertIsNotNone(arr0)
        for mut in mutators.MUTATOR_NAMES:
            out, rec = mutators.apply(base, mut, force=True)
            self.assertTrue(out.exists(), f"mutant missing: {mut}")
            arr = cv2.imread(str(out))
            self.assertIsNotNone(arr)
            # output differs from base (allow resize to differ in shape)
            if arr.shape == arr0.shape:
                diff = np.abs(arr.astype(int) - arr0.astype(int)).mean()
                self.assertGreater(diff, 1.0, f"{mut}: no change detected")
            self.assertEqual(rec["mutation_type"], mut)
            self.assertIn("params", rec)

    def test_resize_halves_dimensions(self):
        base = IMG_DIR / "img-laptop-good.jpg"
        arr0 = cv2.imread(str(base))
        out, _ = mutators.apply(base, "resize", force=True)
        arr = cv2.imread(str(out))
        self.assertEqual(arr.shape[1], arr0.shape[1] // 2)
        self.assertEqual(arr.shape[0], arr0.shape[0] // 2)

    def test_brightness_increases_mean(self):
        base = IMG_DIR / "img-phone-good.jpg"
        arr0 = cv2.imread(str(base)).astype(float)
        out, _ = mutators.apply(base, "brightness", force=True)
        arr = cv2.imread(str(out)).astype(float)
        self.assertGreater(arr.mean(), arr0.mean() + 20)

    def test_contradiction_on_unknown_mutator(self):
        with self.assertRaises(ValueError):
            mutators.apply(IMG_DIR / "img-laptop-good.jpg", "nope")


if __name__ == "__main__":
    unittest.main()
