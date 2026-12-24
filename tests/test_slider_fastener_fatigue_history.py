import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.slider_fastener_fatigue import rainflow_count, assess_bolt_fatigue_history


class SliderFastenerFatigueHistoryTests(unittest.TestCase):
    def test_simple_reversal_counts_two_half_cycles(self):
        cycles = rainflow_count([0.0, 100.0, 0.0])
        self.assertEqual(len(cycles), 2)
        self.assertAlmostEqual(sum(row["count"] for row in cycles), 1.0)
        self.assertTrue(all(abs(row["stress_range_mpa"] - 100.0) < 1e-12 for row in cycles))
        self.assertTrue(all(abs(row["mean_stress_mpa"] - 50.0) < 1e-12 for row in cycles))

    def test_flat_samples_are_removed_and_nested_reversals_count(self):
        cycles = rainflow_count([0.0, 0.0, 100.0, 100.0, 0.0, 80.0, 0.0])
        self.assertGreaterEqual(len(cycles), 2)
        self.assertTrue(all(row["count"] in (0.5, 1.0) for row in cycles))

    def test_force_history_builds_local_stress_and_damage(self):
        samples = [
            {"bolt_index": 2, "axial_force_n": 0.0, "shear_u_n": 0.0, "shear_v_n": 0.0},
            {"bolt_index": 2, "axial_force_n": 1000.0, "shear_u_n": 0.0, "shear_v_n": 0.0},
            {"bolt_index": 2, "axial_force_n": 0.0, "shear_u_n": 0.0, "shear_v_n": 0.0},
        ]
        result = assess_bolt_fatigue_history(
            samples, 2, 10.0, 20.0, 0.0, 1.5, 1.0,
            300.0, 1e6, 5.0, 900.0, design_factor=1.0)
        self.assertEqual(result["bolt_index"], 2)
        self.assertAlmostEqual(max(result["stress_history_mpa"]), 150.0)
        self.assertAlmostEqual(sum(c["count"] for c in result["rainflow_cycles"]), 1.0)
        self.assertGreaterEqual(result["fatigue_assessment"]["total_miner_damage"], 0.0)

    def test_sample_preload_variation_changes_stress_history(self):
        samples = [
            {"bolt_index": 1, "preload_n": 100.0, "axial_force_n": 0.0,
             "shear_u_n": 0.0, "shear_v_n": 0.0},
            {"bolt_index": 1, "preload_n": 200.0, "axial_force_n": 0.0,
             "shear_u_n": 0.0, "shear_v_n": 0.0},
        ]
        result = assess_bolt_fatigue_history(
            samples, 1, 10.0, 20.0, 100.0, 1.0, 1.0,
            300.0, 1e6, 5.0, 900.0)
        self.assertAlmostEqual(result["stress_history_mpa"][0], 10.0)
        self.assertAlmostEqual(result["stress_history_mpa"][1], 20.0)

    def test_rejects_mismatched_bolt_and_invalid_factor(self):
        samples = [{"bolt_index": 1, "axial_force_n": 0, "shear_u_n": 0, "shear_v_n": 0},
                   {"bolt_index": 1, "axial_force_n": 10, "shear_u_n": 0, "shear_v_n": 0}]
        with self.assertRaises(ValueError):
            assess_bolt_fatigue_history(samples, 2, 10, 10, 0, 1, 1, 300, 1e6, 5, 900)
        with self.assertRaises(ValueError):
            assess_bolt_fatigue_history(samples, 1, 10, 10, 0, 0, 1, 300, 1e6, 5, 900)


if __name__ == "__main__":
    unittest.main()
