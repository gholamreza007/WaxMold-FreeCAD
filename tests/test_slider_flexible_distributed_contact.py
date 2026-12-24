import math
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.slider_flexible_joint import analyze_flexible_preloaded_joint


class DistributedFlexibleContactTests(unittest.TestCase):
    def setUp(self):
        self.common = dict(
            length_x_mm=120.0, length_y_mm=100.0, thickness_mm=8.0,
            elastic_modulus_gpa=200.0, poisson_ratio=0.30,
            patch_width_x_mm=25.0, patch_width_y_mm=25.0,
            bolt_positions_mm=[(20.0, 20.0), (100.0, 20.0),
                               (100.0, 80.0), (20.0, 80.0)],
            preload_each_n=1000.0, bolt_stiffness_each_n_mm=10000.0,
            member_stiffness_each_n_mm=30000.0,
            patch_center_x_mm=65.0, patch_center_y_mm=55.0,
            series_terms_x=12, series_terms_y=12, evaluation_grid=31)

    def solve(self, load, **overrides):
        args = dict(self.common)
        args.update(overrides)
        args["total_separating_load_n"] = load
        return analyze_flexible_preloaded_joint(**args)

    def test_distributed_contact_nodes_are_independent_of_bolt_nodes(self):
        nodes = [(10.0, 10.0), (60.0, 10.0), (110.0, 10.0),
                 (10.0, 50.0), (60.0, 50.0), (110.0, 50.0),
                 (10.0, 90.0), (60.0, 90.0), (110.0, 90.0)]
        result = self.solve(1500.0, contact_positions_mm=nodes,
                            contact_preload_n=1000.0*4.0/9.0,
                            contact_stiffness_n_mm=30000.0)
        self.assertEqual(result["contact_model"],
                         "independent_distributed_compression_springs")
        self.assertEqual(result["contact_spring_count"], 9)
        self.assertEqual(len(result["bolt_results"]), 4)
        self.assertEqual(len(result["contact_results"]), 9)
        self.assertEqual(result["contact_results"][0]["position_mm"], [10.0, 10.0])
        self.assertTrue(all(math.isfinite(item["member_clamp_n"])
                            for item in result["contact_results"]))

    def test_distributed_contact_reports_nonuniform_reaction_under_eccentric_patch(self):
        nodes = [(10.0, 10.0), (60.0, 10.0), (110.0, 10.0),
                 (10.0, 50.0), (60.0, 50.0), (110.0, 50.0),
                 (10.0, 90.0), (60.0, 90.0), (110.0, 90.0)]
        result = self.solve(3500.0, contact_positions_mm=nodes,
                            contact_preload_n=1000.0*4.0/9.0,
                            contact_stiffness_n_mm=30000.0)
        clamps = [item["member_clamp_n"] for item in result["contact_results"]]
        self.assertGreater(max(clamps) - min(clamps), 1e-6)
        self.assertTrue(math.isfinite(result["generalized_equilibrium_residual_max"]))

    def test_distributed_contact_rejects_mismatched_property_arrays(self):
        nodes = [(20.0, 20.0), (60.0, 50.0)]
        with self.assertRaises(ValueError):
            self.solve(1000.0, contact_positions_mm=nodes,
                       contact_preload_n=[100.0],
                       contact_stiffness_n_mm=30000.0)

    def test_distributed_contact_requires_preload_and_stiffness(self):
        with self.assertRaises(ValueError):
            self.solve(1000.0, contact_positions_mm=[(60.0, 50.0)])

    def test_distributed_contact_rejects_outside_coordinates(self):
        with self.assertRaises(ValueError):
            self.solve(1000.0, contact_positions_mm=[(0.0, 50.0)],
                       contact_preload_n=1000.0,
                       contact_stiffness_n_mm=30000.0)


if __name__ == "__main__":
    unittest.main()