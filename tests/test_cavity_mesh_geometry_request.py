"""Tests for immutable and reproducible cavity mesh geometry audit requests."""
import os,sys,tempfile,unittest
ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path: sys.path.insert(0,ROOT)
from WaxMold.cavity_mesh_geometry_request import CavityMeshGeometryAuditRequest,execute_cavity_mesh_geometry_request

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
class V:
    def __init__(self,*x): self.x=x
    def __getitem__(self,i): return self.x[i]
class S:
    def isNull(self): return False
    def isValid(self): return True
    def tessellate(self,d): return ([V(0,0,0),V(1,0,0),V(0,1,0),V(0,0,1)],[(0,2,1),(0,1,3),(0,3,2),(1,2,3)])
class O:
    Shape=S()
class D:
    def getObject(self,n): return O() if n=="Cavity" else None
class RequestTests(unittest.TestCase):
    def fixture(self):
        f=tempfile.NamedTemporaryFile("w",encoding="ascii",delete=False); f.write(MSH); f.close()
        self.addCleanup(lambda: os.path.exists(f.name) and os.unlink(f.name)); return f.name
    def request(self,path):
        import hashlib
        with open(path,"rb") as stream:
            digest=hashlib.sha256(stream.read()).hexdigest()
        return CavityMeshGeometryAuditRequest("audit-1",path,digest,"mm",
            {"cavity-1":1e-9/6},{"CavityVolume":"cavity-1"},
            {"CavityFaceA":"cavity-1","CavityFaceB":"cavity-1","CavityFaceC":"cavity-1","CavityFaceD":"cavity-1"},
            {"cavity-1":"Cavity"},1e-10,1e-9,0.01)
    def test_round_trip_and_stable_request_digest(self):
        request=self.request(self.fixture())
        restored=CavityMeshGeometryAuditRequest.from_json(request.to_json())
        self.assertEqual(restored.to_dict(),request.to_dict())
        self.assertEqual(restored.request_sha256,request.request_sha256)
    def test_executes_combined_gate_and_records_request_identity(self):
        request=self.request(self.fixture())
        result=execute_cavity_mesh_geometry_request(request,D())
        self.assertTrue(result["passed"])
        self.assertEqual(result["request_id"],"audit-1")
        self.assertEqual(result["request_sha256"],request.request_sha256)
    def test_rejects_mesh_checksum_drift_before_analysis(self):
        path=self.fixture(); request=self.request(path)
        with open(path,"a") as stream: stream.write("# changed\n")
        with self.assertRaisesRegex(ValueError,"checksum"): execute_cavity_mesh_geometry_request(request,D())
    def test_rejects_incomplete_region_mapping(self):
        path=self.fixture(); request=self.request(path).to_dict()
        request["physical_surface_to_cad_region"]={"OnlyOne":"other-region"}
        with self.assertRaisesRegex(ValueError,"cover the same region set"): CavityMeshGeometryAuditRequest.from_dict(request)
    def test_rejects_invalid_tolerances_and_checksum(self):
        path=self.fixture(); data=self.request(path).to_dict()
        data["maximum_surface_deviation_m"]=-1
        with self.assertRaises(ValueError): CavityMeshGeometryAuditRequest.from_dict(data)
        data=self.request(path).to_dict(); data["mesh_checksum_sha256"]="bad"
        with self.assertRaisesRegex(ValueError,"SHA-256"): CavityMeshGeometryAuditRequest.from_dict(data)
if __name__=="__main__": unittest.main()