"""Tests for per-physical-region CAD/mesh volume auditing."""
import os, sys, unittest
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from WaxMold.cavity_region_volume_audit import audit_cavity_region_volumes

NODES = {1:(0.,0.,0.), 2:(1.,0.,0.), 3:(0.,1.,0.), 4:(0.,0.,1.), 5:(0.,0.,-1.)}
CELLS = {101:(1,2,3,4), 102:(1,3,2,5)}
REGIONS = {101:"cavity_A", 102:"cavity_B"}

class CavityRegionVolumeAuditTests(unittest.TestCase):
    def test_independent_region_volumes_allow_shared_interfaces(self):
        result = audit_cavity_region_volumes({"cavity_A":1/6,"cavity_B":1/6}, NODES, CELLS, REGIONS, 1e-12)
        self.assertEqual(result.status, "all_regions_within_tolerance")
        self.assertEqual(len(result.regions), 2)
        self.assertAlmostEqual(result.total_mesh_volume_m3, 1/3)
        self.assertEqual([r.element_count for r in result.regions], [1,1])
    def test_region_mismatch_is_identified(self):
        with self.assertRaisesRegex(ValueError, "cavity_B"):
            audit_cavity_region_volumes({"cavity_A":1/6,"cavity_B":0.2}, NODES, CELLS, REGIONS, 1e-5)
    def test_missing_or_extra_element_region_mapping_rejected(self):
        with self.assertRaisesRegex(ValueError, "exactly cover"):
            audit_cavity_region_volumes({"cavity_A":1/6,"cavity_B":1/6}, NODES, CELLS, {101:"cavity_A"}, 1e-5)
    def test_unknown_region_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown CAD region"):
            audit_cavity_region_volumes({"cavity_A":1/6}, NODES, CELLS, {101:"cavity_A",102:"other"}, 1e-5)
    def test_duplicate_cells_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate tetrahedron"):
            audit_cavity_region_volumes({"cavity_A":1/3}, NODES, {101:CELLS[101],102:CELLS[101]}, {101:"cavity_A",102:"cavity_A"}, 1e-5)
    def test_non_integer_tags_rejected(self):
        with self.assertRaisesRegex(ValueError, "Node tags"):
            audit_cavity_region_volumes({"cavity_A":1/6}, {1.5:NODES[1],2:NODES[2],3:NODES[3],4:NODES[4]}, {101:CELLS[101]}, {101:"cavity_A"}, 1e-5)
    def test_unused_nodes_rejected(self):
        nodes=dict(NODES); nodes[6]=(3.,3.,3.)
        with self.assertRaisesRegex(ValueError, "unused nodes"):
            audit_cavity_region_volumes({"cavity_A":1/6,"cavity_B":1/6}, nodes, CELLS, REGIONS, 1e-5)
    def test_nonfinite_coordinate_rejected(self):
        nodes=dict(NODES); nodes[4]=(0.,0.,float("nan"))
        with self.assertRaisesRegex(ValueError, "finite 3D"):
            audit_cavity_region_volumes({"cavity_A":1/6,"cavity_B":1/6}, nodes, CELLS, REGIONS, 1e-5)
    def test_inverted_orientation_reported(self):
        result=audit_cavity_region_volumes({"cavity_A":1/6,"cavity_B":1/6}, NODES, {101:(1,3,2,4),102:CELLS[102]}, REGIONS, 1e-12)
        self.assertEqual(result.regions[0].inverted_element_count, 1)
    def test_tolerance_validation(self):
        with self.assertRaises(ValueError):
            audit_cavity_region_volumes({"cavity_A":1/6,"cavity_B":1/6}, NODES, CELLS, REGIONS, -1)

if __name__ == "__main__": unittest.main()