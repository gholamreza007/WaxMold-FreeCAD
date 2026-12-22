"""Tests for independent replacement-region boundary validation."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.mesh_repair_validation import validate_replacement_region_boundary


class ReplacementBoundaryValidationTests(unittest.TestCase):
    def setUp(self):
        self.cells = {1: (1, 2, 3, 4)}
        self.protected = [(1, 2, 3)]
        self.allowed = [
            (1, 2, 3), (1, 2, 4), (1, 3, 4), (2, 3, 4)
        ]

    def test_accepts_exact_preserved_interface_and_allowed_boundary(self):
        report = validate_replacement_region_boundary(
            self.cells, self.protected, self.allowed)
        self.assertTrue(report.passed)
        self.assertEqual(report.preserved_interface_count, 1)
        self.assertEqual(report.boundary_face_count, 4)

    def test_rejects_missing_protected_interface(self):
        report = validate_replacement_region_boundary(
            self.cells, [(10, 11, 12)], self.allowed + [(10, 11, 12)])
        self.assertFalse(report.passed)
        self.assertEqual(report.missing_interface_faces, ((10, 11, 12),))

    def test_rejects_protected_face_that_is_not_on_replacement_boundary(self):
        cells = {
            1: (1, 2, 3, 4),
            2: (1, 3, 2, 5),
        }
        report = validate_replacement_region_boundary(
            cells, [(1, 2, 3)])
        self.assertFalse(report.passed)
        self.assertEqual(report.duplicate_interface_faces, ((1, 2, 3),))

    def test_rejects_unexpected_open_boundary(self):
        report = validate_replacement_region_boundary(
            self.cells, self.protected, self.protected)
        self.assertFalse(report.passed)
        self.assertEqual(len(report.unexpected_boundary_faces), 3)

    def test_rejects_nonmanifold_face(self):
        cells = {
            1: (1, 2, 3, 4),
            2: (1, 3, 2, 5),
            3: (1, 2, 3, 6),
        }
        report = validate_replacement_region_boundary(cells, self.protected)
        self.assertFalse(report.passed)
        self.assertEqual(report.nonmanifold_faces, ((1, 2, 3),))

    def test_rejects_duplicate_tetrahedra(self):
        cells = {1: (1, 2, 3, 4), 2: (4, 3, 2, 1)}
        report = validate_replacement_region_boundary(cells, self.protected)
        self.assertFalse(report.passed)
        self.assertEqual(report.duplicate_elements, ((1, 2, 3, 4),))

    def test_supports_quadratic_tetra_corner_topology(self):
        cells = {1: (1, 2, 3, 4, 5, 6, 7, 8, 9, 10)}
        report = validate_replacement_region_boundary(
            cells, self.protected, self.allowed)
        self.assertTrue(report.passed)

    def test_rejects_duplicate_protected_face_declaration(self):
        with self.assertRaisesRegex(ValueError, "contains duplicates"):
            validate_replacement_region_boundary(
                self.cells, self.protected + self.protected)

    def test_rejects_invalid_tetra_connectivity(self):
        with self.assertRaisesRegex(ValueError, "invalid node tags"):
            validate_replacement_region_boundary(
                {1: (1, 2, 2, 4)}, self.protected)


if __name__ == "__main__":
    unittest.main()
