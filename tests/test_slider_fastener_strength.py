import math
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.slider_fastener_strength import assess_elastic_bolt_group_strength


class SliderFastenerStrengthTests(unittest.TestCase):
    def test_combined_tension_and_shear(self):
        source = {"bolt_reactions": [
            {"bolt_index": 1, "axial_n": 1000.0, "shear_u_n": 300.0, "shear_v_n": 400.0},
            {"bolt_index": 2, "axial_n": -100.0, "shear_u_n": 0.0, "shear_v_n": 0.0},
        ]}
        result = assess_elastic_bolt_group_strength(
            source, 20.0, 30.0, 800.0, yield_strength_mpa=640.0,
            preload_each_n=500.0, design_factor=2.0)
        first = result["bolt_results"][0]
        self.assertAlmostEqual(first["design_tensile_force_n"], 1500.0)
        self.assertAlmostEqual(first["shear_resultant_n"], 500.0)
        self.assertAlmostEqual(first["tensile_stress_mpa"], 75.0)
        self.assertAlmostEqual(first["shear_stress_mpa"], 500.0 / 30.0)
        self.assertAlmostEqual(first["von_mises_equivalent_stress_mpa"],
                               math.sqrt(75.0 ** 2 + 3.0 * (500.0 / 30.0) ** 2))
        self.assertAlmostEqual(result["bolt_results"][1]["design_tensile_force_n"], 500.0)

    def test_overload_fails(self):
        result = assess_elastic_bolt_group_strength(
            {"bolt_reactions": [{"axial_n": 10000.0, "shear_u_n": 0.0, "shear_v_n": 0.0}]},
            10.0, 10.0, 400.0, design_factor=2.0)
        self.assertEqual(result["status"], "preliminary_fail")

    def test_rejects_missing_reactions_and_invalid_inputs(self):
        with self.assertRaises(ValueError):
            assess_elastic_bolt_group_strength({}, 20.0, 20.0, 800.0)
        with self.assertRaises(ValueError):
            assess_elastic_bolt_group_strength({"bolt_reactions": [{}]}, 0.0, 20.0, 800.0)
        with self.assertRaises(ValueError):
            assess_elastic_bolt_group_strength({"bolt_reactions": [{"axial_n": float("nan")}]},
                                               20.0, 20.0, 800.0)


if __name__ == "__main__":
    unittest.main()
