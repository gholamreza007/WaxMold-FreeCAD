"""Tests for tetrahedral mesh connectivity validation."""
import os, sys, unittest
MODULE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path: sys.path.insert(0, MODULE_DIR)
from WaxMold.mesh_validation import MeshValidationCriteria, validate_tetrahedral_connectivity

class MeshValidationTests(unittest.TestCase):
    def test_valid_single_tetrahedron(self):
        r = validate_tetrahedral_connectivity([1,2,3,4], [(1,2,3,4)], [0.7])
        self.assertTrue(r.passed); self.assertEqual(r.boundary_face_count, 4)
    def test_shared_face_is_internal(self):
        r = validate_tetrahedral_connectivity([1,2,3,4,5], [(1,2,3,4),(1,2,3,5)], [0.7,0.6])
        self.assertEqual(r.boundary_face_count, 6)
    def test_nonmanifold_face(self):
        r = validate_tetrahedral_connectivity([1,2,3,4,5,6], [(1,2,3,4),(1,2,3,5),(1,2,3,6)], [0.7]*3)
        self.assertEqual(r.nonmanifold_face_count, 1); self.assertFalse(r.passed)
    def test_duplicates_and_isolated_nodes(self):
        r = validate_tetrahedral_connectivity([1,2,3,4,5,6], [(1,2,3,4),(4,3,2,1)], [0.7,0.7])
        self.assertEqual(r.duplicate_element_count, 1); self.assertEqual(r.isolated_node_count, 2)
    def test_degenerate_connectivity(self):
        r = validate_tetrahedral_connectivity([1,2,3], [(1,2,2,3)], [0.7])
        self.assertEqual(r.degenerate_element_count, 1); self.assertFalse(r.passed)
    def test_low_sicn_fails(self):
        r = validate_tetrahedral_connectivity([1,2,3,4], [(1,2,3,4)], [0.01], MeshValidationCriteria(0.05))
        self.assertFalse(r.passed); self.assertIn("minimum_sicn_below_threshold", r.warnings)
    def test_bad_input_rejected(self):
        with self.assertRaises(ValueError): validate_tetrahedral_connectivity([1,2,3], [(1,2,3)], [0.5])
        with self.assertRaises(ValueError): validate_tetrahedral_connectivity([1,2,3,4], [(1,2,3,4)], [2.0])

if __name__ == "__main__": unittest.main()