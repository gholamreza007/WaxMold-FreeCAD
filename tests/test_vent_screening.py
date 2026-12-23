"""Tests for geometric high-point vent-location screening."""
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Mod" / "WaxMold"))
from WaxMold.vent_screening import rank_air_trap_samples


class VentScreeningTests(unittest.TestCase):
    def test_ranks_high_upward_faces_and_suppresses_near_duplicates(self):
        samples = [
            {"face_index": 1, "point": (0,0,0), "normal": (0,0,1), "area": 4.0},
            {"face_index": 2, "point": (0,0,10), "normal": (0,0,1), "area": 4.0},
            {"face_index": 3, "point": (0.2,0,9.8), "normal": (0,0,1), "area": 3.0},
            {"face_index": 4, "point": (5,0,10), "normal": (0,0,-1), "area": 8.0},
        ]
        result = rank_air_trap_samples(samples, maximum_candidates=10,
            minimum_alignment=0.5, minimum_height_fraction=0.75, separation=1.0)
        self.assertEqual([item["face_index"] for item in result], [2])
        self.assertEqual(result[0]["status"], "geometric_screening_candidate")

    def test_respects_air_rise_direction(self):
        samples = [
            {"face_index": 1, "point": (0,0,10), "normal": (1,0,0), "area": 1.0},
            {"face_index": 2, "point": (0,0,0), "normal": (0,1,0), "area": 1.0},
            {"face_index": 3, "point": (0,10,0), "normal": (0,1,0), "area": 1.0},
        ]
        result = rank_air_trap_samples(samples, air_rise_direction=(0,1,0),
            minimum_alignment=0.5, minimum_height_fraction=0.5)
        self.assertEqual([item["face_index"] for item in result], [3])

    def test_candidate_limit_is_bounded_to_200(self):
        with self.assertRaises(ValueError):
            rank_air_trap_samples([], maximum_candidates=201)

    def test_zero_direction_and_invalid_samples_are_rejected(self):
        with self.assertRaises(ValueError):
            rank_air_trap_samples([], air_rise_direction=(0,0,0))
        with self.assertRaises(ValueError):
            rank_air_trap_samples([{"face_index": 1, "point": (0,0,0), "normal": (0,0,0), "area": 1}])


if __name__ == "__main__":
    unittest.main()
