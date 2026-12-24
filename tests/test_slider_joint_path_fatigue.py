import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.slider_fastener_fatigue import (
    build_bolt_force_histories_from_joint_path, assess_bolt_fatigue_history)


class JointPathFatigueBridgeTests(unittest.TestCase):
    def setUp(self):
        self.positions = [(-20.0, -20.0), (20.0, -20.0),
                          (20.0, 20.0), (-20.0, 20.0)]
        self.preload = 1000.0
        self.kb = 10000.0
        self.km = 30000.0

    def test_nonlinear_joint_path_produces_per_bolt_fatigue_inputs(self):
        steps = [
            {"label": "unloaded", "separating_force_n": 0.0},
            {"label": "peak", "separating_force_n": 1200.0,
             "separating_moment_n_mm": [0.0, 12000.0]},
            {"label": "return", "separating_force_n": 0.0},
        ]
        shear = [
            [[0.0, 0.0]] * 4,
            [[100.0, 0.0], [0.0, 100.0], [-100.0, 0.0], [0.0, -100.0]],
            [[0.0, 0.0]] * 4,
        ]
        result = build_bolt_force_histories_from_joint_path(
            self.positions, self.preload, self.kb, self.km, steps, shear)
        self.assertEqual(result["bolt_count"], 4)
        self.assertEqual(result["load_step_count"], 3)
        self.assertEqual(len(result["bolt_histories"]), 4)
        for index, history in enumerate(result["bolt_histories"], 1):
            self.assertEqual(len(history), 3)
            self.assertTrue(all(sample["bolt_index"] == index for sample in history))
            self.assertAlmostEqual(history[0]["axial_force_n"], 0.0)
            fatigue = assess_bolt_fatigue_history(
                history, index, 10.0, 20.0, self.preload, 1.5, 1.2,
                300.0, 1e6, 5.0, 900.0)
            self.assertEqual(fatigue["bolt_index"], index)
            self.assertGreaterEqual(fatigue["fatigue_assessment"]["total_miner_damage"], 0.0)

    def test_contact_separation_is_carried_into_history_metadata(self):
        steps = [
            {"separating_force_n": 0.0},
            {"separating_force_n": 100000.0},
        ]
        result = build_bolt_force_histories_from_joint_path(
            self.positions, self.preload, self.kb, self.km, steps)
        self.assertTrue(any(state["separated_bolt_indices"] for state in result["joint_states"]))
        self.assertTrue(any(sample["contact_separated"]
                            for history in result["bolt_histories"] for sample in history))

    def test_rejects_incomplete_shear_history(self):
        with self.assertRaises(ValueError):
            build_bolt_force_histories_from_joint_path(
                self.positions, self.preload, self.kb, self.km,
                [{"separating_force_n": 0.0}, {"separating_force_n": 10.0}],
                [[[0.0, 0.0]] * 4])


if __name__ == "__main__":
    unittest.main()
