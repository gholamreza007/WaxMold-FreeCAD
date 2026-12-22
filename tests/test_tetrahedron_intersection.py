"""Tests for tetrahedron positive-volume intersection checks."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.tetrahedron_intersection import (
    tetrahedra_overlap_positive_volume, tetrahedron_aabb, aabb_may_overlap,
    find_positive_volume_overlap_pairs,
)


class TetrahedronIntersectionTests(unittest.TestCase):
    def setUp(self):
        self.base = ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1))

    def test_contained_tetrahedron_overlaps(self):
        inner = ((0.1, 0.1, 0.1), (0.2, 0.1, 0.1),
                 (0.1, 0.2, 0.1), (0.1, 0.1, 0.2))
        self.assertTrue(tetrahedra_overlap_positive_volume(self.base, inner))

    def test_disjoint_tetrahedron_does_not_overlap(self):
        other = tuple((x + 2, y, z) for x, y, z in self.base)
        self.assertFalse(tetrahedra_overlap_positive_volume(self.base, other))

    def test_shared_face_is_not_positive_volume_overlap(self):
        other = ((0, 0, 0), (0, 1, 0), (1, 0, 0), (0, 0, -1))
        self.assertFalse(tetrahedra_overlap_positive_volume(self.base, other))

    def test_shared_vertex_is_not_positive_volume_overlap(self):
        other = ((0, 0, 0), (-1, 0, 0), (0, -1, 0), (0, 0, -1))
        self.assertFalse(tetrahedra_overlap_positive_volume(self.base, other))

    def test_near_touching_gap_respects_tolerance(self):
        other = tuple((x, y, z + 1.00001) for x, y, z in self.base)
        self.assertFalse(tetrahedra_overlap_positive_volume(
            self.base, other, tolerance=2e-5))

    def test_invalid_tolerance_rejected(self):
        with self.assertRaises(ValueError):
            tetrahedra_overlap_positive_volume(self.base, self.base, -1)

    def test_translation_far_from_origin_does_not_change_overlap(self):
        shift = 1e9
        first = tuple((x + shift, y + shift, z + shift) for x, y, z in self.base)
        inner = ((0.1, 0.1, 0.1), (0.2, 0.1, 0.1),
                 (0.1, 0.2, 0.1), (0.1, 0.1, 0.2))
        inner = tuple((x + shift, y + shift, z + shift) for x, y, z in inner)
        self.assertTrue(tetrahedra_overlap_positive_volume(first, inner))

    def test_sweep_line_finds_cross_set_overlap(self):
        inner = ((0.1, 0.1, 0.1), (0.2, 0.1, 0.1),
                 (0.1, 0.2, 0.1), (0.1, 0.1, 0.2))
        far = tuple((x + 3, y, z) for x, y, z in self.base)
        pairs = find_positive_volume_overlap_pairs(
            {10: self.base}, {20: inner, 21: far})
        self.assertEqual(pairs, ((10, 20),))

    def test_sweep_line_self_scan_returns_unique_pairs(self):
        inner = ((0.1, 0.1, 0.1), (0.2, 0.1, 0.1),
                 (0.1, 0.2, 0.1), (0.1, 0.1, 0.2))
        far = tuple((x + 3, y, z) for x, y, z in self.base)
        pairs = find_positive_volume_overlap_pairs(
            {30: self.base, 10: inner, 50: far})
        self.assertEqual(pairs, ((10, 30),))

    def test_aabb_pruning(self):
        first = tetrahedron_aabb(self.base)
        other = tuple((x + 2, y, z) for x, y, z in self.base)
        second = tetrahedron_aabb(other)
        self.assertFalse(aabb_may_overlap(first, second))
        self.assertTrue(aabb_may_overlap(first, first))


if __name__ == "__main__":
    unittest.main()
