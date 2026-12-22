"""Tests for sampled bidirectional triangle-surface deviation."""
import os
import sys
import unittest
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from WaxMold.mesh_surface_deviation import measure_symmetric_surface_deviation


class SurfaceDeviationTests(unittest.TestCase):
    def setUp(self):
        self.triangle = ((0, 0, 0), (1, 0, 0), (0, 1, 0))

    def test_identical_surfaces_have_zero_sampled_deviation(self):
        report = measure_symmetric_surface_deviation([self.triangle], [self.triangle], 0.0)
        self.assertEqual(report.symmetric_sampled_maximum, 0.0)
        self.assertTrue(report.passed)
        self.assertEqual(report.source_to_target.sample_count, 7)

    def test_parallel_translated_surface_reports_translation(self):
        target = tuple((x, y, z + 0.25) for x, y, z in self.triangle)
        report = measure_symmetric_surface_deviation([self.triangle], [target], 0.3)
        self.assertAlmostEqual(report.symmetric_sampled_maximum, 0.25)
        self.assertTrue(report.passed)

    def test_exceeding_limit_is_reported(self):
        target = tuple((x, y, z + 0.25) for x, y, z in self.triangle)
        report = measure_symmetric_surface_deviation([self.triangle], [target], 0.1)
        self.assertFalse(report.passed)
        self.assertEqual(report.status, "deviation_exceeded")

    def test_bidirectional_measure_detects_extra_target_extent(self):
        large = ((-1, -1, 0), (2, -1, 0), (-1, 2, 0))
        report = measure_symmetric_surface_deviation([self.triangle], [large], 0.1)
        self.assertEqual(report.source_to_target.maximum, 0.0)
        self.assertGreater(report.target_to_source.maximum, 0.0)

    def test_rejects_degenerate_triangle(self):
        degenerate = ((0, 0, 0), (1, 0, 0), (2, 0, 0))
        with self.assertRaisesRegex(ValueError, "degenerate"):
            measure_symmetric_surface_deviation([degenerate], [self.triangle], 1.0)

    def test_rejects_empty_surface(self):
        with self.assertRaisesRegex(ValueError, "must not be empty"):
            measure_symmetric_surface_deviation([], [self.triangle], 1.0)

    def test_rejects_nonfinite_coordinates(self):
        invalid = ((0, 0, 0), (1, 0, 0), (0, float("nan"), 0))
        with self.assertRaisesRegex(ValueError, "finite 3D"):
            measure_symmetric_surface_deviation([invalid], [self.triangle], 1.0)

    def test_rejects_invalid_tolerance_and_unit(self):
        with self.assertRaises(ValueError):
            measure_symmetric_surface_deviation([self.triangle], [self.triangle], -1)
        with self.assertRaises(ValueError):
            measure_symmetric_surface_deviation([self.triangle], [self.triangle], 1, "yard")


if __name__ == "__main__":
    unittest.main()
