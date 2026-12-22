"""Integration tests for the combined cavity geometry screening gate."""
import os,sys,tempfile,unittest
ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path: sys.path.insert(0,ROOT)
from WaxMold.cavity_mesh_geometry_gate import audit_cavity_mesh_geometry

MSH="""$MeshFormat
2.2 0 8
$EndMeshFormat
$PhysicalNames
5
3 21 "CavityVolume"
2 11 "CavityFaceA"
2 12 "CavityFaceB"
2 13 "CavityFaceC"
2 14 "CavityFaceD"
$EndPhysicalNames
$Nodes
4
1 0 0 0
2 1 0 0
3 0 1 0
4 0 0 1
$EndNodes
$Elements
5
1 4 2 21 31 1 2 3 4
101 2 2 11 41 1 3 2
102 2 2 12 42 1 2 4
103 2 2 13 43 1 4 3
104 2 2 14 44 2 3 4
$EndElements
"""
class Vector:
    def __init__(self,*v): self.v=v
    def __getitem__(self,i): return self.v[i]
class Shape:
    def __init__(self,shift=0): self.shift=shift
    def isNull(self): return False
    def isValid(self): return True
    def tessellate(self,deflection):
        return ([Vector(0,0,self.shift),Vector(1,0,self.shift),Vector(0,1,self.shift),Vector(0,0,1+self.shift)],
                [(0,2,1),(0,1,3),(0,3,2),(1,2,3)])
class Obj:
    def __init__(self,shape): self.Shape=shape
class Doc:
    def __init__(self,shape): self.obj=Obj(shape)
    def getObject(self,name): return self.obj if name=="Cavity" else None
class CombinedCavityGeometryGateTests(unittest.TestCase):
    def fixture(self):
        f=tempfile.NamedTemporaryFile("w",encoding="ascii",delete=False); f.write(MSH); f.close()
        self.addCleanup(lambda: os.path.exists(f.name) and os.unlink(f.name)); return f.name
    def run_gate(self,path,doc=None,volume=1e-9/6,surface_limit=1e-9):
        return audit_cavity_mesh_geometry(path,doc or Doc(Shape()),{"cavity-1":volume},
            {"CavityVolume":"cavity-1"},
            {"CavityFaceA":"cavity-1","CavityFaceB":"cavity-1","CavityFaceC":"cavity-1","CavityFaceD":"cavity-1"},
            {"cavity-1":"Cavity"},"mm",1e-10,surface_limit,0.01)
    def test_volume_and_all_boundary_patches_pass_together(self):
        result=self.run_gate(self.fixture())
        self.assertTrue(result["passed"])
        self.assertEqual(result["status"],"geometry_screening_passed")
        self.assertEqual(len(result["surface_audit"]["regions"]),1)
        self.assertEqual(result["surface_audit"]["regions"][0]["mesh_triangle_count"],4)
        self.assertEqual(len(result["mesh_checksum_sha256"]),64)
    def test_volume_mismatch_fails_closed(self):
        with self.assertRaisesRegex(ValueError,"Mesh volume mismatch"):
            self.run_gate(self.fixture(),volume=2e-9/6)
    def test_surface_mismatch_is_reported_as_gate_failure(self):
        result=self.run_gate(self.fixture(),Doc(Shape(10)),surface_limit=1e-4)
        self.assertFalse(result["passed"])
        self.assertEqual(result["status"],"geometry_screening_failed")
    def test_mappings_must_cover_same_region_set(self):
        with self.assertRaisesRegex(ValueError,"surface mapping"):
            audit_cavity_mesh_geometry(self.fixture(),Doc(Shape()),{"cavity-1":1e-9/6},
                {"CavityVolume":"cavity-1"},{"CavityFaceA":"other"},
                {"cavity-1":"Cavity"},"mm",1e-3,1e-3,0.01)
if __name__=="__main__": unittest.main()