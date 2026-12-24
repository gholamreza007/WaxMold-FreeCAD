import math
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.slider_flexible_joint import analyze_flexible_preloaded_joint


class FlexiblePreloadedJointTests(unittest.TestCase):
    def setUp(self):
        self.common = dict(
            length_x_mm=120.0, length_y_mm=100.0, thickness_mm=8.0,
            elastic_modulus_gpa=200.0, poisson_ratio=0.30,
            patch_width_x_mm=30.0, patch_width_y_mm=30.0,
            bolt_positions_mm=[(20.0, 20.0), (100.0, 20.0),
                               (100.0, 80.0), (20.0, 80.0)],
            preload_each_n=1000.0, bolt_stiffness_each_n_mm=10000.0,
            member_stiffness_each_n_mm=30000.0,
            patch_center_x_mm=60.0, patch_center_y_mm=50.0,
            series_terms_x=12, series_terms_y=12, evaluation_grid=31)

    def solve(self, load, **overrides):
        args = dict(self.common)
        args.update(overrides)
        args["total_separating_load_n"] = load
        return analyze_flexible_preloaded_joint(**args)

    def test_zero_load_preserves_preload_and_zero_deflection(self):
        result = self.solve(0.0)
        self.assertEqual(result["status"], "all_member_contacts_engaged")
        self.assertEqual(result["separated_bolt_indices"], [])
        self.assertAlmostEqual(result["maximum_absolute_deflection_mm"], 0.0, places=12)
        for bolt in result["bolt_results"]:
            self.assertAlmostEqual(bolt["bolt_tension_n"], 1000.0, places=9)
            self.assertAlmostEqual(bolt["member_clamp_n"], 1000.0, places=9)

    def test_symmetric_layout_has_symmetric_bolt_response(self):
        result = self.solve(2000.0)
        openings = [item["plate_opening_mm"] for item in result["bolt_results"]]
        tensions = [item["bolt_tension_n"] for item in result["bolt_results"]]
        clamps = [item["member_clamp_n"] for item in result["bolt_results"]]
        for values in (openings, tensions, clamps):
            self.assertLess(max(values) - min(values), 1e-8)

    def test_linear_pre_separation_response_scales_with_load(self):
        low = self.solve(500.0)
        high = self.solve(1000.0)
        self.assertEqual(low["separated_bolt_indices"], [])
        self.assertEqual(high["separated_bolt_indices"], [])
        self.assertGreater(low["maximum_absolute_deflection_mm"], 0.0)
        ratio = (high["maximum_absolute_deflection_mm"] /
                 low["maximum_absolute_deflection_mm"])
        self.assertAlmostEqual(ratio, 2.0, places=5)

    def test_modal_and_grid_refinement_remain_finite(self):
        result = self.solve(5000.0, series_terms_x=18, series_terms_y=18,
                            evaluation_grid=61)
        numeric = [result["maximum_absolute_deflection_mm"],
                   result["maximum_surface_von_mises_mpa"],
                   result["generalized_equilibrium_residual_max"]]
        self.assertTrue(all(math.isfinite(value) for value in numeric))
        self.assertGreaterEqual(numeric[0], 0.0)
        self.assertGreaterEqual(numeric[1], 0.0)
        self.assertLessEqual(numeric[2], 1e-6)

    def test_rejects_load_patch_outside_plate(self):
        with self.assertRaises(ValueError):
            self.solve(1000.0, patch_center_x_mm=5.0)

    def test_rejects_bolt_on_or_outside_plate_boundary(self):
        with self.assertRaises(ValueError):
            self.solve(1000.0, bolt_positions_mm=[(0.0, 20.0), (100.0, 20.0),
                                                   (100.0, 80.0), (20.0, 80.0)])

    def test_rejects_invalid_poisson_ratio(self):
        with self.assertRaises(ValueError):
            self.solve(1000.0, poisson_ratio=0.5)


if __name__ == "__main__":
    unittest.main()