"""Tests for tetrahedron intersection decomposition."""
import os, sys, unittest, math
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from WaxMold.tetrahedron_intersection import tetrahedron_intersection_tetrahedra
from WaxMold.conservative_tetra_remap import tetrahedron_intersection_volume
from WaxMold.conservative_tetra_remap import tetrahedron_volume

class IntersectionDecompositionTests(unittest.TestCase):
    def setUp(self):
        self.a=((0,0,0),(1,0,0),(0,1,0),(0,0,1))
    def test_identical_tetra_decomposition_matches_intersection_volume(self):
        pieces=tetrahedron_intersection_tetrahedra(self.a,self.a)
        total=math.fsum(tetrahedron_volume(p) for p in pieces)
        self.assertAlmostEqual(total,tetrahedron_volume(self.a),places=10)
        self.assertAlmostEqual(total,tetrahedron_intersection_volume(self.a,self.a),places=10)
    def test_disjoint_tetra_has_no_pieces(self):
        b=tuple((x+3,y,z) for x,y,z in self.a)
        self.assertEqual(tetrahedron_intersection_tetrahedra(self.a,b),())
    def test_partial_intersection_decomposition_matches_volume(self):
        b=tuple((x+0.2,y,z) for x,y,z in self.a)
        pieces=tetrahedron_intersection_tetrahedra(self.a,b)
        self.assertTrue(pieces)
        total=math.fsum(tetrahedron_volume(p) for p in pieces)
        expected=tetrahedron_intersection_volume(self.a,b)
        self.assertAlmostEqual(total,expected,places=9)
    def test_rejects_invalid_tolerance(self):
        with self.assertRaises(ValueError): tetrahedron_intersection_tetrahedra(self.a,self.a,determinant_tolerance=0)

if __name__=="__main__": unittest.main()
