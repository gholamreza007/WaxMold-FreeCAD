"""Tests for independent whole-mesh repair comparison."""
import os, sys, unittest
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from WaxMold.mesh_whole_audit import audit_whole_mesh_repair

class WholeMeshAuditTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {
            1:(0,0,0), 2:(1,0,0), 3:(0,1,0), 4:(0,0,1),
            5:(0,0,-1), 6:(1,1,1),
        }
        self.elements = {10:(1,2,3,4), 11:(1,3,2,5)}
        self.merged_nodes = dict(self.nodes)
        self.merged_elements = {11:self.elements[11], 20:self.elements[10]}

    def audit(self, **kwargs):
        return audit_whole_mesh_repair(
            self.nodes, self.elements, self.merged_nodes, self.merged_elements,
            [10], [20], **kwargs)

    def test_clean_internal_replacement_passes_and_counts_retained(self):
        report = self.audit()
        self.assertTrue(report.passed)
        self.assertEqual(report.retained_element_count, 1)
        self.assertTrue(report.retained_elements_unchanged)
        self.assertTrue(report.global_boundary_unchanged)
        self.assertEqual(report.introduced_inverted_element_tags, ())

    def test_preexisting_inverted_retained_cell_is_reported_not_misclassified(self):
        self.elements[11] = (1,2,3,5)
        self.merged_elements[11] = self.elements[11]
        report = self.audit()
        self.assertIn(11, report.source.inverted_element_tags)
        self.assertIn("pre_existing_inverted_elements", report.warnings)
        self.assertNotIn(11, report.introduced_inverted_element_tags)

    def test_introduced_inverted_cell_fails(self):
        self.merged_elements[20] = (1,3,2,4)
        report = self.audit()
        self.assertFalse(report.passed)
        self.assertEqual(report.introduced_inverted_element_tags, (20,))

    def test_introduced_degenerate_cell_fails(self):
        self.merged_nodes[4] = (0,0,0)
        report = self.audit()
        self.assertFalse(report.passed)
        self.assertEqual(report.introduced_degenerate_element_tags, (20,))

    def test_global_boundary_change_fails(self):
        self.merged_elements[20] = (1,2,3,6)
        report = self.audit()
        self.assertFalse(report.global_boundary_unchanged)
        self.assertIn("global_boundary_changed", report.warnings)

    def test_retained_connectivity_change_is_rejected(self):
        self.merged_elements[11] = (1,2,3,6)
        with self.assertRaisesRegex(ValueError, "connectivity changed"): self.audit()

    def test_retained_coordinate_change_is_rejected(self):
        self.merged_nodes[5] = (0,0,-1.01)
        with self.assertRaisesRegex(ValueError, "coordinate changed"): self.audit()

    def test_aspect_ratio_threshold_applies_to_whole_mesh(self):
        report = self.audit(maximum_aspect_ratio=1.0)
        self.assertFalse(report.passed)
        self.assertIn(20, report.introduced_aspect_ratio_exceedance_tags)

    def test_minimum_volume_threshold_is_explicit(self):
        report = self.audit(minimum_volume=0.2)
        self.assertFalse(report.passed)
        self.assertIn(20, report.introduced_degenerate_element_tags)

    def test_new_isolated_node_fails(self):
        self.merged_nodes[99] = (5,5,5)
        report = self.audit()
        self.assertFalse(report.passed)
        self.assertEqual(report.introduced_isolated_node_tags, (99,))
    def test_rejects_high_order_until_curved_geometry_is_supported(self):
        self.elements[10] = (1,2,3,4,5,6,1,2,3,4)
        with self.assertRaisesRegex(NotImplementedError, "linear tetrahedra"): self.audit()

    def test_rejects_invalid_coordinate_unit(self):
        with self.assertRaises(ValueError): self.audit(coordinate_unit="yard")

if __name__ == "__main__": unittest.main()
