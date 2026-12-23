"""Tests for FreeCAD-derived, same-solid cavity mesh audit requests."""
import hashlib,os,sys,tempfile,unittest
ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path: sys.path.insert(0,ROOT)
from WaxMold.freecad_cavity_mesh_audit_request import build_cavity_mesh_geometry_audit_request

class Solid:
    def __init__(self,volume,closed=True): self.Volume=volume; self.closed=closed
    def isNull(self): return False
    def isValid(self): return True
    def isClosed(self): return self.closed
class Compound:
    def __init__(self,*solids): self.Solids=solids
    def isNull(self): return False
    def isValid(self): return True
class Obj:
    def __init__(self,shape): self.Shape=shape
class Doc:
    def __init__(self,shape): self.shape=shape
    def getObject(self,name): return Obj(self.shape) if name=="Cavity" else None
class BuilderTests(unittest.TestCase):
    def fixture(self):
        f=tempfile.NamedTemporaryFile(delete=False); f.write(b"mesh artifact"); f.close()
        self.addCleanup(lambda: os.path.exists(f.name) and os.unlink(f.name)); return f.name
    def build(self,doc,refs):
        return build_cavity_mesh_geometry_audit_request(doc,self.fixture(),
            {"VolumeA":"region-a","VolumeB":"region-b"},
            {"SurfaceA":"region-a","SurfaceB":"region-b"},refs,
            "mm",1e-3,1e-4,0.01,request_id="unit-test")
    def test_derives_each_volume_from_its_selected_solid(self):
        doc=Doc(Compound(Solid(1e9),Solid(2e9)))
        request=self.build(doc,{"region-a":"Cavity::Solid1","region-b":"Cavity::Solid2"})
        self.assertAlmostEqual(dict(request.cad_region_volumes_m3)["region-a"],1.0)
        self.assertAlmostEqual(dict(request.cad_region_volumes_m3)["region-b"],2.0)
        self.assertEqual(request.mesh_checksum_sha256,hashlib.sha256(b"mesh artifact").hexdigest())
    def test_rejects_reusing_one_solid_for_two_regions(self):
        doc=Doc(Compound(Solid(1e9),Solid(2e9)))
        with self.assertRaisesRegex(ValueError,"cannot represent multiple independent"):
            self.build(doc,{"region-a":"Cavity::Solid1","region-b":"Cavity::Solid1"})
    def test_rejects_open_solid(self):
        doc=Doc(Compound(Solid(1e9,closed=False),Solid(2e9)))
        with self.assertRaisesRegex(ValueError,"closed solid"):
            self.build(doc,{"region-a":"Cavity::Solid1","region-b":"Cavity::Solid2"})
    def test_rejects_missing_solid_index(self):
        doc=Doc(Compound(Solid(1e9),Solid(2e9)))
        with self.assertRaisesRegex(ValueError,"stale or out of range"):
            self.build(doc,{"region-a":"Cavity::Solid3","region-b":"Cavity::Solid2"})

if __name__=="__main__": unittest.main()
