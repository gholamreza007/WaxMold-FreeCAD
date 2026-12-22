"""Tests for local repair boundary extraction."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.mesh_repair_boundary import extract_repair_boundary


class RepairBoundaryTests(unittest.TestCase):
    def test_extracts_interface_and_external_faces(self):
        cells = {
            10: (1, 2, 3, 4),
            20: (1, 3, 2, 5),
        }
        manifest = extract_repair_boundary(cells, [10])
        self.assertEqual(manifest.status, "boundary_extracted")
        self.assertEqual(manifest.interior_interface_faces,
                         (((1, 2, 3), 10, 20),))
        self.assertEqual(len(manifest.external_boundary_faces), 3)
        self.assertEqual(manifest.boundary_node_tags, (1, 2, 3, 4))

    def test_selecting_both_cells_has_no_interior_interface(self):
        cells = {10: (1, 2, 3, 4), 20: (1, 3, 2, 5)}
        manifest = extract_repair_boundary(cells, [10, 20])
        self.assertEqual(manifest.interior_interface_faces, ())
        self.assertEqual(len(manifest.external_boundary_faces), 6)
        self.assertIn((1, 2, 3), [face for face, owners in manifest.selected_internal_faces])

    def test_disconnected_selected_regions(self):
        cells = {10: (1, 2, 3, 4), 20: (10, 11, 12, 13)}
        manifest = extract_repair_boundary(cells, [10, 20])
        self.assertEqual(len(manifest.external_boundary_faces), 8)

    def test_quadratic_tetra_uses_corner_nodes_for_topology(self):
        cells = {
            10: (1, 2, 3, 4, 5, 6, 7, 8, 9, 10),
            20: (1, 3, 2, 11, 12, 13, 14, 15, 16, 17),
        }
        manifest = extract_repair_boundary(cells, [10])
        self.assertEqual(manifest.interior_interface_faces[0][0], (1, 2, 3))
        self.assertNotIn(5, manifest.boundary_node_tags)

    def test_nonmanifold_region_is_rejected(self):
        cells = {
            10: (1, 2, 3, 4),
            20: (1, 3, 2, 5),
            30: (1, 2, 3, 6),
        }
        with self.assertRaisesRegex(ValueError, "non-manifold"):
            extract_repair_boundary(cells, [10])

    def test_missing_selected_element_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            extract_repair_boundary({10: (1, 2, 3, 4)}, [99])

    def test_empty_selection_rejected(self):
        with self.assertRaises(ValueError):
            extract_repair_boundary({10: (1, 2, 3, 4)}, [])

    def test_invalid_cell_rejected(self):
        with self.assertRaises(ValueError):
            extract_repair_boundary({10: (1, 2, 3)}, [10])


if __name__ == "__main__":
    unittest.main()
