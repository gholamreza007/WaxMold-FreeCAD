"""Tests for independent cavity CAD/mesh volume validation."""
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.cavity_mesh_validation import audit_cavity_mesh_volume


NODES = {
    1: (0.0, 0.0, 0.0),
    2: (1.0, 0.0, 0.0),
    3: (0.0, 1.0, 0.0),
    4: (0.0, 0.0, 1.0),
}


class CavityMeshValidationTests(unittest.TestCase):
    def test_single_tetra_volume_and_closed_boundary(self):
        result = audit_cavity_mesh_volume(
            1.0 / 6.0, NODES, {10: (1, 2, 3, 4)},
            relative_tolerance=1e-12)
        self.assertAlmostEqual(result.mesh_volume_m3, 1.0 / 6.0)
        self.assertEqual(result.boundary_face_count, 4)
        self.assertEqual(result.connected_component_count, 1)
        self.assertEqual(result.inverted_tetrahedron_count, 0)
        self.assertEqual(result.status, "volume_within_tolerance")

    def test_orientation_is_reported_but_volume_uses_absolute_measure(self):
        result = audit_cavity_mesh_volume(
            1.0 / 6.0, NODES, {10: (1, 3, 2, 4)})
        self.assertEqual(result.inverted_tetrahedron_count, 1)
        self.assertAlmostEqual(result.mesh_volume_m3, 1.0 / 6.0)

    def test_volume_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "volume mismatch"):
            audit_cavity_mesh_volume(
                0.2, NODES, {10: (1, 2, 3, 4)},
                relative_tolerance=1e-4)

    def test_duplicate_tetrahedra_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate tetrahedron"):
            audit_cavity_mesh_volume(
                1.0 / 3.0, NODES,
                {10: (1, 2, 3, 4), 11: (4, 3, 2, 1)})

    def test_unused_nodes_are_rejected(self):
        nodes = dict(NODES)
        nodes[5] = (2.0, 2.0, 2.0)
        with self.assertRaisesRegex(ValueError, "unused nodes"):
            audit_cavity_mesh_volume(
                1.0 / 6.0, nodes, {10: (1, 2, 3, 4)})

    def test_missing_node_reference_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing node"):
            audit_cavity_mesh_volume(
                1.0 / 6.0, NODES, {10: (1, 2, 3, 99)})

    def test_degenerate_tetrahedron_is_rejected(self):
        nodes = dict(NODES)
        nodes[4] = (0.2, 0.2, 0.0)
        with self.assertRaisesRegex(ValueError, "Degenerate"):
            audit_cavity_mesh_volume(
                1.0 / 6.0, nodes, {10: (1, 2, 3, 4)})

    def test_open_boundary_is_rejected(self):
        # Two tetrahedra sharing only an edge create a non-closed boundary.
        nodes = dict(NODES)
        nodes[5] = (0.0, 0.0, -1.0)
        nodes[6] = (0.0, -1.0, 0.0)
        cells = {10: (1, 2, 3, 4), 11: (1, 2, 5, 6)}
        with self.assertRaisesRegex(ValueError, "boundary is open"):
            audit_cavity_mesh_volume(
                1.0 / 3.0, nodes, cells)

    def test_nonmanifold_face_is_rejected(self):
        nodes = dict(NODES)
        nodes[5] = (0.0, 0.0, -1.0)
        nodes[6] = (0.0, 0.0, 2.0)
        cells = {
            10: (1, 2, 3, 4),
            11: (1, 3, 2, 5),
            12: (1, 2, 3, 6),
        }
        with self.assertRaisesRegex(ValueError, "Non-manifold"):
            audit_cavity_mesh_volume(
                0.5, nodes, cells)

    def test_non_integer_node_element_and_connectivity_tags_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Node tag"):
            audit_cavity_mesh_volume(1.0 / 6.0, {1.5: NODES[1], 2: NODES[2], 3: NODES[3], 4: NODES[4]}, {10: (1, 2, 3, 4)})
        with self.assertRaisesRegex(ValueError, "Element tag"):
            audit_cavity_mesh_volume(1.0 / 6.0, NODES, {10.5: (1, 2, 3, 4)})
        with self.assertRaisesRegex(ValueError, "node tag"):
            audit_cavity_mesh_volume(1.0 / 6.0, NODES, {10: (1, 2, 3, 4.5)})

    def test_tolerances_and_volume_must_be_valid(self):
        for volume in (0.0, -1.0, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                audit_cavity_mesh_volume(
                    volume, NODES, {10: (1, 2, 3, 4)})
        with self.assertRaises(ValueError):
            audit_cavity_mesh_volume(
                1.0 / 6.0, NODES, {10: (1, 2, 3, 4)},
                relative_tolerance=-1.0)


if __name__ == "__main__":
    unittest.main()
