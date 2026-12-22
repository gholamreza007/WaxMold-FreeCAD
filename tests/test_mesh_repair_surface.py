"""Tests for oriented repair-region boundary surfaces."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.mesh_repair_surface import build_repair_surface


class RepairSurfaceTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {
            1: (0.0, 0.0, 0.0),
            2: (1.0, 0.0, 0.0),
            3: (0.0, 1.0, 0.0),
            4: (0.0, 0.0, 1.0),
            5: (0.0, 0.0, -1.0),
        }
        self.cells = {
            10: (1, 2, 3, 4),
            20: (1, 3, 2, 5),
        }

    def test_single_tetra_generates_closed_positive_surface(self):
        surface = build_repair_surface(self.cells, self.nodes, [10])
        self.assertEqual(surface.status, "closed_oriented_surface")
        self.assertEqual(len(surface.triangles), 4)
        self.assertAlmostEqual(surface.signed_volume, 1.0 / 6.0)
        self.assertEqual(surface.connected_components, ((0, 1, 2, 3),))
        self.assertEqual(surface.boundary_kind.count("external"), 3)
        self.assertEqual(surface.boundary_kind.count("interface"), 1)

    def test_adjacent_pair_generates_outer_boundary_only(self):
        surface = build_repair_surface(self.cells, self.nodes, [10, 20])
        self.assertEqual(len(surface.triangles), 6)
        self.assertAlmostEqual(surface.signed_volume, 1.0 / 3.0)
        self.assertEqual(set(surface.boundary_kind), {"external"})

    def test_single_cell_interface_surface_is_closed(self):
        surface = build_repair_surface(self.cells, self.nodes, [10])
        self.assertEqual(surface.edge_count, 6)
        self.assertEqual(surface.boundary_kind.count("external"), 3)
        self.assertEqual(surface.boundary_kind.count("interface"), 1)

    def test_reversed_tetra_connectivity_still_orients_outward(self):
        cells = {10: (1, 3, 2, 4)}
        surface = build_repair_surface(cells, self.nodes, [10])
        self.assertAlmostEqual(surface.signed_volume, 1.0 / 6.0)

    def test_quadratic_tetra_is_explicitly_unsupported(self):
        cell = {10: (1, 2, 3, 4, 5, 6, 7, 8, 9, 10)}
        nodes = dict(self.nodes)
        for tag in range(6, 11):
            nodes[tag] = (float(tag), 0.0, 0.0)
        with self.assertRaisesRegex(NotImplementedError, "Quadratic"):
            build_repair_surface(cell, nodes, [10])

    def test_nonmanifold_face_rejected(self):
        cells = {
            10: (1, 2, 3, 4),
            20: (1, 3, 2, 5),
            30: (1, 2, 3, 6),
        }
        nodes = dict(self.nodes)
        nodes[6] = (0.0, 0.0, 2.0)
        with self.assertRaisesRegex(ValueError, "non-manifold"):
            build_repair_surface(cells, nodes, [10])

    def test_missing_node_coordinate_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            build_repair_surface({10: (1, 2, 3, 4)}, {1: (0, 0, 0)}, [10])

    def test_empty_selection_rejected(self):
        with self.assertRaises(ValueError):
            build_repair_surface(self.cells, self.nodes, [])

    def test_degenerate_tetra_rejected(self):
        nodes = dict(self.nodes)
        nodes[4] = (0.5, 0.5, 0.0)
        with self.assertRaisesRegex(ValueError, "Degenerate"):
            build_repair_surface({10: (1, 2, 3, 4)}, nodes, [10])


if __name__ == "__main__":
    unittest.main()
