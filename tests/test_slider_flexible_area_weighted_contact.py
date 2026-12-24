import math
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.slider_flexible_joint import analyze_flexible_preloaded_joint


class AreaWeightedContactTests(unittest.TestCase):
    def setUp(self):
        self.common = dict(
            length_x_mm=120.0, length_y_mm=100.0, thickness_mm=8.0,
            elastic_modulus_gpa=200.0, poisson_ratio=0.30,
            total_separating_load_n=1200.0, patch_width_x_mm=25.0,
            patch_width_y_mm=25.0, bolt_positions_mm=[
                (20.0, 20.0), (100.0, 20.0), (100.0, 80.0), (20.0, 80.0)],
            preload_each_n=1000.0, bolt_stiffness_each_n_mm=10000.0,
            member_stiffness_each_n_mm=30000.0, patch_center_x_mm=60.0,
            patch_center_y_mm=50.0, series_terms_x=10, series_terms_y=10,
            evaluation_grid=21)
        self.nodes = [(20.0, 20.0), (60.0, 20.0), (100.0, 20.0),
                      (20.0, 50.0), (60.0, 50.0), (100.0, 50.0),
                      (20.0, 80.0), (60.0, 80.0), (100.0, 80.0)]

    def solve(self, **kwargs):
        args = dict(self.common)
        args.update(kwargs)
        return analyze_flexible_preloaded_joint(**args)

    def test_area_weighted_contact_converts_pressure_and_foundation_stiffness(self):
        result = self.solve(
            contact_positions_mm=self.nodes, contact_tributary_areas_mm2=100.0,
            contact_preload_pressure_mpa=0.5,
            contact_foundation_stiffness_n_mm3=0.02)
        self.assertEqual(result["contact_model"],
                         "area_weighted_distributed_compression_springs")
        self.assertEqual(result["contact_spring_count"], 9)
        for node in result["contact_results"]:
            self.assertAlmostEqual(node["tributary_area_mm2"], 100.0)
            self.assertAlmostEqual(node["initial_preload_pressure_mpa"], 0.5)
            self.assertAlmostEqual(node["initial_preload_n"], 50.0)
            self.assertAlmostEqual(node["foundation_stiffness_n_mm3"], 0.02)
            self.assertTrue(math.isfinite(node["member_clamp_n"]))

    def test_nonuniform_tributary_areas_change_nodal_preload_consistently(self):
        areas = [50.0, 100.0, 150.0, 50.0, 100.0, 150.0, 50.0, 100.0, 150.0]
        result = self.solve(contact_positions_mm=self.nodes,
                            contact_tributary_areas_mm2=areas,
                            contact_preload_pressure_mpa=0.4,
                            contact_foundation_stiffness_n_mm3=0.01)
        expected = [20.0, 40.0, 60.0] * 3
        self.assertEqual([round(x["initial_preload_n"], 8)
                          for x in result["contact_results"]], expected)
        self.assertAlmostEqual(sum(x["initial_preload_n"]
                                   for x in result["contact_results"]), 360.0)

    def test_scalar_area_and_property_values_expand_to_all_nodes(self):
        result = self.solve(contact_positions_mm=self.nodes,
                            contact_tributary_areas_mm2=75.0,
                            contact_preload_pressure_mpa=0.25,
                            contact_foundation_stiffness_n_mm3=0.015)
        self.assertTrue(all(x["initial_preload_n"] == 18.75
                            for x in result["contact_results"]))

    def test_area_mode_rejects_mixed_per_node_force_inputs(self):
        with self.assertRaises(ValueError):
            self.solve(contact_positions_mm=self.nodes,
                       contact_preload_n=100.0, contact_stiffness_n_mm=1000.0,
                       contact_tributary_areas_mm2=100.0,
                       contact_preload_pressure_mpa=0.5,
                       contact_foundation_stiffness_n_mm3=0.02)

    def test_area_mode_requires_all_three_area_properties(self):
        with self.assertRaises(ValueError):
            self.solve(contact_positions_mm=self.nodes,
                       contact_tributary_areas_mm2=100.0,
                       contact_preload_pressure_mpa=0.5)

    def test_area_mode_rejects_wrong_array_lengths_and_nonpositive_area(self):
        with self.assertRaises(ValueError):
            self.solve(contact_positions_mm=self.nodes,
                       contact_tributary_areas_mm2=[100.0],
                       contact_preload_pressure_mpa=0.5,
                       contact_foundation_stiffness_n_mm3=0.02)
        with self.assertRaises(ValueError):
            self.solve(contact_positions_mm=self.nodes,
                       contact_tributary_areas_mm2=0.0,
                       contact_preload_pressure_mpa=0.5,
                       contact_foundation_stiffness_n_mm3=0.02)


if __name__ == "__main__":
    unittest.main()