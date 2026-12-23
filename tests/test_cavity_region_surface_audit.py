"""Tests for end-to-end regional CAD/MSH surface deviation audit."""
import os,sys,tempfile,unittest
ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path: sys.path.insert(0,ROOT)
from WaxMold.cavity_region_surface_audit import audit_cavity_region_surfaces_from_msh

MSH="""$MeshFormat
2.2 0 8
$EndMeshFormat
$PhysicalNames
2
2 11 "Cavity Boundary"
3 21 "Cavity Volume"
$EndPhysicalNames
$Nodes
4
1 0 0 0
2 1 0 0
3 0 1 0
4 0 0 1
$EndNodes
$Elements
2
101 2 2 11 31 1 2 3
201 4 2 21 41 1 2 3 4
$EndElements
"""
class Vector:
    def __init__(self,*v): self.v=v
    def __getitem__(self,i): return self.v[i]
class Shape:
    def __init__(self,shift=0): self.shift=shift
    def isNull(self): return False
    def isValid(self): return True
    def isClosed(self): return True
    def tessellate(self,deflection):
        return ([Vector(0,0,self.shift),Vector(1,0,self.shift),Vector(0,1,self.shift)],[(0,1,2)])
class Obj:
    def __init__(self,shape): self.Shape=shape
class Doc:
    def __init__(self,shape): self.obj=Obj(shape)
    def getObject(self,name): return self.obj if name=="Cavity" else None
class RegionalSurfaceAuditTests(unittest.TestCase):
    def fixture(self,payload=MSH):
        f=tempfile.NamedTemporaryFile("w",encoding="ascii",delete=False); f.write(payload); f.close()
        self.addCleanup(lambda: os.path.exists(f.name) and os.unlink(f.name)); return f.name
    def run_audit(self,path,doc=None,limit=1e-9,checksum=None,mapping=None):
        return audit_cavity_region_surfaces_from_msh(path,doc or Doc(Shape()),
            ({"Cavity Boundary":"cavity-1"} if mapping is None else mapping),{"cavity-1":"Cavity"},
            "mm",limit,0.01,{"Cavity Volume":"cavity-1"},expected_mesh_checksum_sha256=checksum)
    def test_exact_surface_match_and_mm_to_m_conversion(self):
        result=self.run_audit(self.fixture())
        self.assertEqual(result["status"],"all_regions_within_sampled_surface_deviation")
        self.assertEqual(result["regions"][0]["mesh_triangle_count"],1)
        self.assertAlmostEqual(result["regions"][0]["sampled_maximum_deviation_m"],0.0)
    def test_detects_surface_offset(self):
        result=self.run_audit(self.fixture(),Doc(Shape(10.0)),limit=1e-4)
        self.assertEqual(result["status"],"surface_deviation_exceeded")
        self.assertAlmostEqual(result["regions"][0]["sampled_maximum_deviation_m"],0.01)
    def test_requires_named_surface_mapping_and_group(self):
        with self.assertRaisesRegex(ValueError,"mapping is required"):
            self.run_audit(self.fixture(),mapping={})
        with self.assertRaisesRegex(ValueError,"group is missing"):
            self.run_audit(self.fixture(),mapping={"Missing":"cavity-1"})
    def test_rejects_geometrically_coincident_but_detached_surface_triangle(self):
        payload=MSH.replace("$Nodes\n4\n","$Nodes\n5\n").replace("4 0 0 1\n$EndNodes","4 0 0 1\n5 0 1 0\n$EndNodes").replace("101 2 2 11 31 1 2 3","101 2 2 11 31 1 2 5")
        with self.assertRaisesRegex(ValueError,"external face of exactly one tetrahedron"):
            self.run_audit(self.fixture(payload))
    def test_rejects_surface_owned_by_wrong_physical_volume_region(self):
        with self.assertRaisesRegex(ValueError,"Volume mapping must cover exactly"):
            audit_cavity_region_surfaces_from_msh(self.fixture(),Doc(Shape()),
                {"Cavity Boundary":"cavity-1"},{"cavity-1":"Cavity"},"mm",1e-9,0.01,
                {"Cavity Volume":"other-region"})
    def test_checks_mesh_checksum(self):
        with self.assertRaisesRegex(ValueError,"checksum"): self.run_audit(self.fixture(),checksum="0"*64)
    def test_rejects_missing_cad_object(self):
        class Empty:
            def getObject(self,name): return None
        with self.assertRaisesRegex(ValueError,"not found"): self.run_audit(self.fixture(),Empty())
    def test_rejects_invalid_tessellation_tolerance(self):
        with self.assertRaises(ValueError): self.run_audit(self.fixture(),limit=-1)

    def test_selects_only_the_explicit_solid_from_a_multi_solid_compound(self):
        class CompoundShape:
            def __init__(self):
                self.Solids=(Shape(0.0),Shape(10.0))
                self.isNull=lambda:False
                self.isValid=lambda:True
        class CompoundDoc:
            def getObject(self,name):
                return Obj(CompoundShape()) if name=="Cavity" else None
        result=audit_cavity_region_surfaces_from_msh(self.fixture(),CompoundDoc(),
            {"Cavity Boundary":"cavity-1"},{"cavity-1":"Cavity::Solid1"},
            "mm",1e-9,0.01,{"Cavity Volume":"cavity-1"})
        self.assertTrue(result["regions"][0]["passed"])
        self.assertEqual(result["regions"][0]["solid_index"],0)
        self.assertEqual(result["regions"][0]["object_name"],"Cavity")
    def test_explicit_solid_reference_does_not_compare_the_whole_compound(self):
        class CompoundShape:
            def __init__(self):
                self.Solids=(Shape(0.0),Shape(10.0))
                self.isNull=lambda:False
                self.isValid=lambda:True
        class CompoundDoc:
            def getObject(self,name):
                return Obj(CompoundShape()) if name=="Cavity" else None
        result=audit_cavity_region_surfaces_from_msh(self.fixture(),CompoundDoc(),
            {"Cavity Boundary":"cavity-1"},{"cavity-1":"Cavity::Solid2"},
            "mm",1e-4,0.01,{"Cavity Volume":"cavity-1"})
        self.assertFalse(result["regions"][0]["passed"])
        self.assertAlmostEqual(result["regions"][0]["sampled_maximum_deviation_m"],0.01)
        self.assertEqual(result["regions"][0]["solid_index"],1)
    def test_rejects_stale_solid_reference(self):
        class CompoundShape:
            Solids=(Shape(),)
            def isNull(self): return False
            def isValid(self): return True
        class CompoundDoc:
            def getObject(self,name): return Obj(CompoundShape()) if name=="Cavity" else None
        with self.assertRaisesRegex(ValueError,"stale or out of range"):
            audit_cavity_region_surfaces_from_msh(self.fixture(),CompoundDoc(),
                {"Cavity Boundary":"cavity-1"},{"cavity-1":"Cavity::Solid2"},
                "mm",1e-9,0.01,{"Cavity Volume":"cavity-1"})
    def test_requires_explicit_solid_index_for_multi_solid_object(self):
        class CompoundShape:
            Solids=(Shape(),Shape())
            def isNull(self): return False
            def isValid(self): return True
        class CompoundDoc:
            def getObject(self,name): return Obj(CompoundShape()) if name=="Cavity" else None
        with self.assertRaisesRegex(ValueError,"explicit ObjectName::SolidN"):
            audit_cavity_region_surfaces_from_msh(self.fixture(),CompoundDoc(),
                {"Cavity Boundary":"cavity-1"},{"cavity-1":"Cavity"},
                "mm",1e-9,0.01,{"Cavity Volume":"cavity-1"})

if __name__=="__main__": unittest.main()