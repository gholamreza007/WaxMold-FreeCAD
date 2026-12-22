"""Coordinate-based tetrahedral geometry quality tests."""
import os, sys, unittest
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from WaxMold.mesh_geometry_quality import validate_tetrahedral_geometry

class TetraGeometryQualityTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {1:(0,0,0), 2:(1,0,0), 3:(0,1,0), 4:(0,0,1)}
    def test_regular_tetra_has_positive_volume_and_finite_aspect_ratio(self):
        r = validate_tetrahedral_geometry(self.nodes, [(1,2,3,4)])
        self.assertEqual(r.inverted_element_count, 0)
        self.assertEqual(r.degenerate_element_count, 0)
        self.assertAlmostEqual(r.minimum_volume, 1.0/6.0)
        self.assertGreaterEqual(r.maximum_aspect_ratio, 1.0)
    def test_inverted_orientation_is_detected(self):
        r = validate_tetrahedral_geometry(self.nodes, [(1,3,2,4)])
        self.assertEqual(r.inverted_element_count, 1)
        self.assertIn("inverted_elements", r.warnings)
    def test_volume_threshold_marks_thin_cell_degenerate(self):
        thin = dict(self.nodes); thin[4] = (0,0,1e-5)
        r = validate_tetrahedral_geometry(thin, [(1,2,3,4)], minimum_volume=2e-6)
        self.assertEqual(r.degenerate_element_count, 1)
    def test_aspect_ratio_limit_is_optional_and_explicit(self):
        elongated = {1:(0,0,0),2:(10,0,0),3:(0,1,0),4:(0,0,1)}
        r = validate_tetrahedral_geometry(elongated, [(1,2,3,4)], maximum_aspect_ratio=5)
        self.assertIn("maximum_aspect_ratio_exceeded", r.warnings)
    def test_repeated_node_tetra_is_reported_without_crashing(self):
        r = validate_tetrahedral_geometry(self.nodes, [(1,2,2,4)])
        self.assertEqual(r.degenerate_element_count, 1)
        self.assertIsNone(r.maximum_aspect_ratio)
    def test_missing_coordinates_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_tetrahedral_geometry({1:(0,0,0)}, [(1,2,3,4)])

if __name__ == "__main__": unittest.main()