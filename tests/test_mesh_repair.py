"""Tests for conservative local tetrahedral repair planning."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.mesh_repair import (
    build_tetrahedral_adjacency, plan_tetrahedral_repair,
)


class MeshRepairPlanningTests(unittest.TestCase):
    def setUp(self):
        # Two tetrahedra share face (1, 2, 3).
        self.cells = {
            10: (1, 2, 3, 4),
            20: (1, 3, 2, 5),
        }

    def test_adjacency_uses_shared_faces(self):
        adjacency, owners, nonmanifold = build_tetrahedral_adjacency(self.cells)
        self.assertEqual(adjacency[10], (20,))
        self.assertEqual(adjacency[20], (10,))
        self.assertEqual(owners[(1, 2, 3)], (10, 20))
        self.assertEqual(nonmanifold, ())

    def test_defect_zone_expands_and_protects_interface(self):
        report = {
            "defects": [{"element_tag": 10, "reasons": ["gmsh_sicn_below_threshold"]}]
        }
        plan = plan_tetrahedral_repair(self.cells, report, neighborhood_rings=0)
        self.assertEqual(plan.status, "review_required")
        self.assertTrue(plan.planning_only)
        zone = plan.zones[0]
        self.assertEqual(zone.defect_element_tags, (10,))
        self.assertEqual(zone.affected_element_tags, (10,))
        self.assertIn((1, 2, 3), zone.protected_interface_faces)
        self.assertEqual(zone.protected_interface_node_tags, (1, 2, 3))
        self.assertIn("local_remesh_candidate", zone.recommended_operations)

    def test_neighborhood_ring_includes_adjacent_cell(self):
        report = {"defects": [
            {"element_tag": 10, "reasons": ["aspect_ratio_exceeded"]}
        ]}
        plan = plan_tetrahedral_repair(self.cells, report, neighborhood_rings=1)
        self.assertEqual(plan.zones[0].affected_element_tags, (10, 20))
        self.assertEqual(plan.zones[0].protected_interface_faces, ())

    def test_disconnected_defects_form_distinct_zones(self):
        cells = {
            10: (1, 2, 3, 4),
            20: (1, 3, 2, 5),
            30: (10, 11, 12, 13),
        }
        report = {"defects": [
            {"element_tag": 10, "reasons": ["inverted_orientation"]},
            {"element_tag": 30, "reasons": ["aspect_ratio_exceeded"]},
        ]}
        plan = plan_tetrahedral_repair(cells, report, neighborhood_rings=0)
        self.assertEqual(plan.zone_count, 2)
        self.assertIn("orientation_repair_candidate",
                      plan.zones[0].recommended_operations)

    def test_no_defects_returns_no_repair_required(self):
        plan = plan_tetrahedral_repair(self.cells, {"defects": []})
        self.assertEqual(plan.status, "no_repair_required")
        self.assertEqual(plan.zone_count, 0)

    def test_nonmanifold_face_is_reported_and_blocks_zone(self):
        cells = {
            10: (1, 2, 3, 4),
            20: (1, 3, 2, 5),
            30: (1, 2, 3, 6),
        }
        report = {"defects": [
            {"element_tag": 10, "reasons": ["gmsh_sicn_below_threshold"]}
        ]}
        plan = plan_tetrahedral_repair(cells, report, neighborhood_rings=0)
        self.assertIn(
            "nonmanifold_topology_in_repair_neighborhood",
            plan.zones[0].blocked_reasons,
        )

    def test_unknown_defect_tag_rejected(self):
        with self.assertRaisesRegex(ValueError, "absent"):
            plan_tetrahedral_repair(
                self.cells, {"defects": [{"element_tag": 999, "reasons": ["bad"]}]})

    def test_invalid_neighborhood_rejected(self):
        with self.assertRaises(ValueError):
            plan_tetrahedral_repair(self.cells, {"defects": []}, -1)

    def test_invalid_connectivity_rejected(self):
        with self.assertRaises(ValueError):
            build_tetrahedral_adjacency({1: (1, 2, 3)})


if __name__ == "__main__":
    unittest.main()
