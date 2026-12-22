"""Tests for exact topological tetra-boundary conformity."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.mesh_boundary_conformity import validate_tetrahedral_boundary


TETRA = {100: (1, 2, 3, 4)}
SHELL = [
    (1, 3, 2),
    (1, 2, 4),
    (2, 3, 4),
    (3, 1, 4),
]


class MeshBoundaryConformityTests(unittest.TestCase):
    def test_exact_single_tetra_shell_passes(self):
        report = validate_tetrahedral_boundary(TETRA, SHELL)
        self.assertTrue(report.passed)
        self.assertEqual(report.expected_face_count, 4)
        self.assertEqual(report.actual_boundary_face_count, 4)

    def test_face_order_and_orientation_do_not_change_topological_match(self):
        reversed_shell = [tuple(reversed(face)) for face in reversed(SHELL)]
        report = validate_tetrahedral_boundary(TETRA, reversed_shell)
        self.assertTrue(report.passed)

    def test_missing_expected_boundary_face_fails(self):
        report = validate_tetrahedral_boundary(TETRA, SHELL[:-1])
        self.assertFalse(report.passed)
        self.assertEqual(len(report.unexpected_faces), 1)

    def test_unexpected_boundary_face_fails(self):
        altered = SHELL[:-1] + [(1, 2, 5)]
        report = validate_tetrahedral_boundary(TETRA, altered)
        self.assertFalse(report.passed)
        self.assertEqual(len(report.missing_faces), 1)
        self.assertEqual(len(report.unexpected_faces), 1)

    def test_internal_shared_face_is_not_reported_as_boundary(self):
        cells = {
            100: (1, 2, 3, 4),
            101: (1, 3, 2, 5),
        }
        shell = [
            (1, 2, 4), (2, 3, 4), (3, 1, 4),
            (1, 3, 5), (3, 2, 5), (2, 1, 5),
        ]
        report = validate_tetrahedral_boundary(cells, shell)
        self.assertTrue(report.passed)
        self.assertEqual(report.actual_boundary_face_count, 6)

    def test_nonmanifold_face_fails(self):
        cells = {
            100: (1, 2, 3, 4),
            101: (1, 3, 2, 5),
            102: (1, 2, 3, 6),
        }
        report = validate_tetrahedral_boundary(cells, SHELL)
        self.assertFalse(report.passed)
        self.assertIn((1, 2, 3), report.nonmanifold_faces)

    def test_quadratic_tetra_uses_corner_nodes(self):
        cells = {100: (1, 2, 3, 4, 5, 6, 7, 8, 9, 10)}
        report = validate_tetrahedral_boundary(cells, SHELL)
        self.assertTrue(report.passed)

    def test_duplicate_cell_rejected(self):
        cells = {100: (1, 2, 3, 4), 101: (4, 3, 2, 1)}
        with self.assertRaisesRegex(ValueError, "Duplicate tetrahedron"):
            validate_tetrahedral_boundary(cells, SHELL)

    def test_duplicate_expected_face_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate triangles"):
            validate_tetrahedral_boundary(TETRA, SHELL + [SHELL[0]])

    def test_invalid_cell_rejected(self):
        with self.assertRaisesRegex(ValueError, "Only positively"):
            validate_tetrahedral_boundary({0: (1, 2, 3)}, SHELL)


if __name__ == "__main__":
    unittest.main()
