import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.slider_fastener_strength import assess_bolt_fatigue_miner


class SliderBoltFatigueTests(unittest.TestCase):
    def test_goodman_and_miner_damage(self):
        result = assess_bolt_fatigue_miner(
            [{"stress_range_mpa": 100.0, "mean_stress_mpa": 100.0, "count": 100000}],
            fatigue_strength_ref_mpa=300.0, reference_cycles=1e6,
            basquin_exponent=5.0, ultimate_strength_mpa=900.0, design_factor=1.0)
        row = result["cycle_results"][0]
        self.assertAlmostEqual(row["alternating_stress_mpa"], 50.0)
        self.assertAlmostEqual(row["goodman_corrected_amplitude_mpa"], 50.0 / (1.0 - 100.0 / 900.0))
        self.assertGreater(result["total_miner_damage"], 0.0)

    def test_endurance_limit_sets_zero_damage(self):
        result = assess_bolt_fatigue_miner(
            [{"stress_range_mpa": 20.0, "mean_stress_mpa": 0.0, "count": 1e9}],
            300.0, 1e6, 5.0, 900.0, design_factor=1.0, endurance_limit_mpa=15.0)
        self.assertEqual(result["total_miner_damage"], 0.0)
        self.assertEqual(result["status"], "preliminary_pass")

    def test_rejects_mean_stress_at_ultimate(self):
        with self.assertRaises(ValueError):
            assess_bolt_fatigue_miner(
                [{"stress_range_mpa": 20.0, "mean_stress_mpa": 900.0, "count": 10}],
                300.0, 1e6, 5.0, 900.0)


if __name__ == "__main__":
    unittest.main()
