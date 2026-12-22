"""Immutable, serializable request contract for reproducible cavity mesh geometry audits."""
from dataclasses import dataclass
import hashlib
import json
import math
import os
from .cavity_mesh_geometry_gate import audit_cavity_mesh_geometry

_UNITS={"m","cm","mm","um","in"}
_SCHEMA=1

def _pairs(value,label,numeric=False):
    if isinstance(value,dict): items=tuple(value.items())
    else: items=tuple(value)
    result=[]; seen=set()
    for item in items:
        if not isinstance(item,(tuple,list)) or len(item)!=2:
            raise ValueError(label+" must contain key/value pairs.")
        key,val=item
        if not isinstance(key,str) or not key.strip() or key in seen:
            raise ValueError(label+" keys must be unique non-empty strings.")
        seen.add(key)
        if numeric:
            val=float(val)
            if not math.isfinite(val) or val<=0:
                raise ValueError(label+" values must be finite and positive.")
        elif not isinstance(val,str) or not val.strip():
            raise ValueError(label+" values must be non-empty strings.")
        result.append((key,val))
    if not result: raise ValueError(label+" cannot be empty.")
    return tuple(sorted(result))

@dataclass(frozen=True)
class CavityMeshGeometryAuditRequest:
    request_id: str
    mesh_uri: str
    mesh_checksum_sha256: str
    coordinate_unit: str
    cad_region_volumes_m3: tuple
    physical_volume_to_cad_region: tuple
    physical_surface_to_cad_region: tuple
    cad_region_to_object: tuple
    volume_relative_tolerance: float
    maximum_surface_deviation_m: float
    cad_linear_deflection_mm: float
    volume_absolute_tolerance_m3: float=0.0
    schema_version: int=_SCHEMA
    def __post_init__(self):
        if self.schema_version!=_SCHEMA: raise ValueError("Unsupported cavity geometry audit request schema.")
        if not isinstance(self.request_id,str) or not self.request_id.strip(): raise ValueError("Request ID is required.")
        if not isinstance(self.mesh_uri,str) or not self.mesh_uri.strip(): raise ValueError("Mesh URI is required.")
        checksum=self.mesh_checksum_sha256.lower() if isinstance(self.mesh_checksum_sha256,str) else ""
        if len(checksum)!=64 or any(c not in "0123456789abcdef" for c in checksum): raise ValueError("Mesh checksum must be SHA-256.")
        object.__setattr__(self,"mesh_checksum_sha256",checksum)
        if self.coordinate_unit not in _UNITS: raise ValueError("Unsupported explicit mesh coordinate unit.")
        volumes=_pairs(self.cad_region_volumes_m3,"CAD region volumes",True)
        volume_map=_pairs(self.physical_volume_to_cad_region,"Physical volume mapping")
        surface_map=_pairs(self.physical_surface_to_cad_region,"Physical surface mapping")
        objects=_pairs(self.cad_region_to_object,"CAD object mapping")
        regions={key for key,_ in volumes}
        if set(value for _,value in volume_map)!=regions or set(value for _,value in surface_map)!=regions or set(key for key,_ in objects)!=regions:
            raise ValueError("Volume, surface and CAD object mappings must cover the same region set.")
        object.__setattr__(self,"cad_region_volumes_m3",volumes)
        object.__setattr__(self,"physical_volume_to_cad_region",volume_map)
        object.__setattr__(self,"physical_surface_to_cad_region",surface_map)
        object.__setattr__(self,"cad_region_to_object",objects)
        for name,minimum in (("volume_relative_tolerance",0.0),("volume_absolute_tolerance_m3",0.0),("maximum_surface_deviation_m",0.0),("cad_linear_deflection_mm",0.0)):
            value=float(getattr(self,name))
            if not math.isfinite(value) or value<minimum or (name=="cad_linear_deflection_mm" and value<=0):
                raise ValueError(name+" must be finite and within its valid non-negative range.")
            object.__setattr__(self,name,value)
    def to_dict(self):
        return {"schema_version":self.schema_version,"request_id":self.request_id,
            "mesh_uri":self.mesh_uri,"mesh_checksum_sha256":self.mesh_checksum_sha256,
            "coordinate_unit":self.coordinate_unit,
            "cad_region_volumes_m3":dict(self.cad_region_volumes_m3),
            "physical_volume_to_cad_region":dict(self.physical_volume_to_cad_region),
            "physical_surface_to_cad_region":dict(self.physical_surface_to_cad_region),
            "cad_region_to_object":dict(self.cad_region_to_object),
            "volume_relative_tolerance":self.volume_relative_tolerance,
            "volume_absolute_tolerance_m3":self.volume_absolute_tolerance_m3,
            "maximum_surface_deviation_m":self.maximum_surface_deviation_m,
            "cad_linear_deflection_mm":self.cad_linear_deflection_mm}
    def to_json(self): return json.dumps(self.to_dict(),sort_keys=True,separators=(",",":"),allow_nan=False)
    @property
    def request_sha256(self): return hashlib.sha256(self.to_json().encode("utf-8")).hexdigest()
    @classmethod
    def from_dict(cls,data):
        if data.get("schema_version")!=_SCHEMA: raise ValueError("Unsupported cavity geometry audit request schema.")
        return cls(**data)
    @classmethod
    def from_json(cls,payload): return cls.from_dict(json.loads(payload))

def execute_cavity_mesh_geometry_request(request,document,**adapters):
    if not isinstance(request,CavityMeshGeometryAuditRequest): raise TypeError("A CavityMeshGeometryAuditRequest is required.")
    path=os.path.abspath(os.fspath(request.mesh_uri))
    if not os.path.isfile(path): raise FileNotFoundError(path)
    digest=hashlib.sha256()
    with open(path,"rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""): digest.update(chunk)
    if digest.hexdigest()!=request.mesh_checksum_sha256:
        raise ValueError("Mesh artifact checksum differs from the immutable audit request.")
    result=audit_cavity_mesh_geometry(path,document,dict(request.cad_region_volumes_m3),
        dict(request.physical_volume_to_cad_region),dict(request.physical_surface_to_cad_region),
        dict(request.cad_region_to_object),request.coordinate_unit,
        request.volume_relative_tolerance,request.maximum_surface_deviation_m,
        request.cad_linear_deflection_mm,request.volume_absolute_tolerance_m3,**adapters)
    result["request_id"]=request.request_id
    result["request_sha256"]=request.request_sha256
    return result