"""End-to-end tests for MSH-driven CAD cavity volume audit."""
import os, sys, tempfile, unittest
ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path: sys.path.insert(0,ROOT)
from WaxMold.cavity_msh_audit import audit_cavity_regions_from_msh
from WaxMold.gmsh_msh_node_coordinates import GmshMshNodeCoordinateReader

MESH2="""$MeshFormat
2.2 0 8
$EndMeshFormat
$PhysicalNames
1
3 7 "CavityA"
$EndPhysicalNames
$Nodes
5
1 0 0 0
2 1000 0 0
3 0 1000 0
4 0 0 1000
5 2000 2000 2000
$EndNodes
$Elements
2
1 4 2 7 12 1 2 3 4
2 2 2 9 20 1 2 5
$EndElements
"""

class CavityMshAuditTests(unittest.TestCase):
    def write_mesh(self, content=MESH2):
        handle=tempfile.NamedTemporaryFile(mode="w",encoding="ascii",delete=False)
        handle.write(content); handle.close(); self.addCleanup(lambda: os.path.exists(handle.name) and os.unlink(handle.name))
        return handle.name

    def test_msh2_end_to_end_physical_region_and_unit_conversion(self):
        path=self.write_mesh()
        result=audit_cavity_regions_from_msh({"CavityA":1e-9/6},path,{"CavityA":"CavityA"},"mm",1e-12)
        self.assertEqual(result.status,"all_regions_within_tolerance")
        self.assertAlmostEqual(result.total_mesh_volume_m3,1e-9/6)
        self.assertEqual(result.regions[0].element_count,1)

    def test_missing_physical_mapping_rejected(self):
        path=self.write_mesh()
        with self.assertRaisesRegex(ValueError,"mapping is required"):
            audit_cavity_regions_from_msh({"CavityA":1e-9/6},path,{},"mm",1e-3)

    def test_multiple_or_unmapped_physical_names_rejected(self):
        path=self.write_mesh(MESH2.replace("3 7 \"CavityA\"","3 7 \"Other\""))
        with self.assertRaisesRegex(ValueError,"Unmapped"):
            audit_cavity_regions_from_msh({"CavityA":1e-9/6},path,{"CavityA":"CavityA"},"mm",1e-3)

    def test_node_reader_rejects_missing_file_and_unknown_unit(self):
        with self.assertRaises(ValueError): GmshMshNodeCoordinateReader("yard")
        with self.assertRaises(FileNotFoundError): GmshMshNodeCoordinateReader("mm")("missing.msh")

    def test_msh4_node_coordinate_reader(self):
        content="""$MeshFormat
4.1 0 8
$EndMeshFormat
$Nodes
1 4 1 4
3 1 0 4
1 2 3 4
0 0 0 1000 0 0 0 1000 0 0 0 1000
$EndNodes
"""
        path=self.write_mesh(content)
        nodes=GmshMshNodeCoordinateReader("mm")(path)
        self.assertEqual(nodes[4],(0.0,0.0,1.0))

if __name__=="__main__": unittest.main()