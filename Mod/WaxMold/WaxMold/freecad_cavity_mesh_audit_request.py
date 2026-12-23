"""Build a cavity mesh audit request from the exact FreeCAD solids it will audit."""
import hashlib
import math
import os
from .cavity_mesh_geometry_request import CavityMeshGeometryAuditRequest
from .cavity_region_surface_audit import _resolve_cad_region_shape

def build_cavity_mesh_geometry_audit_request(document, mesh_uri,
        physical_volume_to_cad_region, physical_surface_to_cad_region,
        cad_region_to_object, coordinate_unit, volume_relative_tolerance,
        maximum_surface_deviation_m, cad_linear_deflection_mm,
        volume_absolute_tolerance_m3=0.0, request_id="freecad-cavity-audit"):
    """Measure B-rep volumes and bind them to the same explicit solids used for surface audit.

    `cad_region_to_object` values use ObjectName::SolidN for multi-solid objects.
    A single-solid object may use its object name or explicit Solid1 reference.
    The generated request records SI volumes and a checksum of the exact MSH file.
    """
    if document is None or not callable(getattr(document, "getObject", None)):
        raise ValueError("A live FreeCAD document with getObject() is required.")
    if not isinstance(cad_region_to_object, dict) or not cad_region_to_object:
        raise ValueError("Explicit CAD region-to-solid mapping is required.")
    regions = set(cad_region_to_object)
    if set(physical_volume_to_cad_region.values()) != regions or set(physical_surface_to_cad_region.values()) != regions:
        raise ValueError("Physical volume, surface and CAD solid mappings must cover the same regions.")
    volumes = {}
    resolved = {}
    for region_id in sorted(regions):
        ref = cad_region_to_object[region_id]
        shape, object_name, solid_index = _resolve_cad_region_shape(document, ref)
        if shape is None or getattr(shape, "isNull", lambda: False)() or not getattr(shape, "isValid", lambda: False)():
            raise ValueError("CAD region solid is null or invalid: " + str(ref))
        if not hasattr(shape, "isClosed") or not shape.isClosed():
            raise ValueError("CAD region must resolve to one closed solid: " + str(ref))
        volume_mm3 = float(getattr(shape, "Volume"))
        if not math.isfinite(volume_mm3) or volume_mm3 <= 0:
            raise ValueError("CAD region solid volume must be finite and positive: " + str(ref))
        identity = (object_name, solid_index)
        if identity in resolved.values():
            raise ValueError("One FreeCAD solid cannot represent multiple independent CAD regions.")
        resolved[region_id] = identity
        volumes[region_id] = volume_mm3 * 1e-9
    path = os.path.abspath(os.fspath(mesh_uri))
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return CavityMeshGeometryAuditRequest(
        request_id=request_id, mesh_uri=path, mesh_checksum_sha256=digest.hexdigest(),
        coordinate_unit=coordinate_unit, cad_region_volumes_m3=volumes,
        physical_volume_to_cad_region=physical_volume_to_cad_region,
        physical_surface_to_cad_region=physical_surface_to_cad_region,
        cad_region_to_object=cad_region_to_object,
        volume_relative_tolerance=volume_relative_tolerance,
        maximum_surface_deviation_m=maximum_surface_deviation_m,
        cad_linear_deflection_mm=cad_linear_deflection_mm,
        volume_absolute_tolerance_m3=volume_absolute_tolerance_m3)
