"""Per-region sampled CAD-to-MSH boundary surface deviation audit."""
import hashlib
import math
import os
from .gmsh_msh_surface_regions import GmshMshSurfaceRegionReader
from .gmsh_msh_node_coordinates import GmshMshNodeCoordinateReader
from .freecad_surface_tessellation import tessellate_freecad_shape
from .mesh_surface_deviation import measure_symmetric_surface_deviation
from .gmsh_msh_regions import GmshMshRegionReader
from .gmsh_msh_reader import GmshMshConnectivityReader

_TO_M = {"m":1.0,"cm":1e-2,"mm":1e-3,"um":1e-6,"in":0.0254}

def _resolve_cad_region_shape(document, object_ref):
    """Resolve ObjectName or ObjectName::SolidN to one explicit B-rep shape.

    Solid indices in references are one-based, matching the human-readable
    region IDs emitted by freecad_cavity_geometry. Legacy object-only refs
    remain supported for single-solid shapes and existing simple test doubles.
    """
    if "::Solid" in object_ref:
        object_name, suffix = object_ref.rsplit("::Solid", 1)
        if not object_name or not suffix.isdigit() or int(suffix) < 1:
            raise ValueError("Invalid explicit CAD solid reference: " + object_ref)
        obj = document.getObject(object_name) if callable(getattr(document, "getObject", None)) else None
        if obj is None or not hasattr(obj, "Shape"):
            raise ValueError("FreeCAD CAD region object not found: " + object_name)
        parent_shape = obj.Shape
        if parent_shape is None or getattr(parent_shape, "isNull", lambda: False)():
            raise ValueError("FreeCAD CAD region shape is null: " + object_name)
        solids = tuple(getattr(parent_shape, "Solids", ()))
        index = int(suffix) - 1
        if index >= len(solids):
            raise ValueError("CAD solid reference is stale or out of range: " + object_ref)
        shape = solids[index]
        if len(solids) > 1 and not hasattr(shape, "isClosed"):
            raise ValueError("Selected CAD solid does not expose closed-solid validation.")
        if hasattr(shape, "isClosed") and not shape.isClosed():
            raise ValueError("Selected CAD region is not a closed solid: " + object_ref)
        return shape, object_name, index
    obj = document.getObject(object_ref) if callable(getattr(document, "getObject", None)) else None
    if obj is None or not hasattr(obj, "Shape"):
        raise ValueError("FreeCAD CAD region object not found: " + str(object_ref))
    shape = obj.Shape
    solids = tuple(getattr(shape, "Solids", ())) if shape is not None else ()
    if len(solids) > 1:
        raise ValueError("Multi-solid CAD objects require an explicit ObjectName::SolidN reference.")
    if len(solids) == 1:
        shape = solids[0]
    return shape, object_ref, (0 if len(solids) == 1 else None)


def audit_cavity_region_surfaces_from_msh(msh_path, document,
        physical_surface_to_cad_region, cad_region_to_object, coordinate_unit,
        maximum_deviation_m, linear_deflection_mm, physical_volume_to_cad_region,
        expected_mesh_checksum_sha256=None, surface_reader=None, node_reader=None,
        region_reader=None, connectivity_reader=None):
    """Compare named MSH boundary surfaces with explicitly linked FreeCAD B-reps.

    Physical surface names and CAD region IDs are never inferred. Multiple
    named patches may map to one CAD region; their triangles are aggregated.
    Results are sampled geometric screening, not certified Hausdorff bounds.
    """
    if coordinate_unit not in _TO_M:
        raise ValueError("Unsupported explicit MSH coordinate unit.")
    limit = float(maximum_deviation_m)
    if not math.isfinite(limit) or limit < 0:
        raise ValueError("Maximum deviation must be finite and non-negative.")
    deflection = float(linear_deflection_mm)
    if not math.isfinite(deflection) or deflection <= 0:
        raise ValueError("CAD tessellation deflection must be finite and positive.")
    if not isinstance(physical_surface_to_cad_region, dict) or not physical_surface_to_cad_region:
        raise ValueError("Explicit physical-surface to CAD-region mapping is required.")
    if not isinstance(cad_region_to_object, dict) or not cad_region_to_object:
        raise ValueError("Explicit CAD-region to FreeCAD-object mapping is required.")
    if not isinstance(physical_volume_to_cad_region, dict) or not physical_volume_to_cad_region:
        raise ValueError("Explicit physical-volume to CAD-region mapping is required for surface ownership validation.")
    for mapping, label in ((physical_surface_to_cad_region, "surface"),
                          (physical_volume_to_cad_region, "volume")):
        if any(not isinstance(name, str) or not name.strip() for name in mapping):
            raise ValueError(label + " physical names must be non-empty strings.")
        if any(not isinstance(region, str) or not region.strip() for region in mapping.values()):
            raise ValueError(label + " CAD region IDs must be non-empty strings.")
    if any(not isinstance(region, str) or not region.strip() for region in cad_region_to_object):
        raise ValueError("CAD region IDs must be non-empty strings.")
    if any(not isinstance(ref, str) or not ref.strip() for ref in cad_region_to_object.values()):
        raise ValueError("FreeCAD object references must be non-empty strings.")
    if set(physical_surface_to_cad_region.values()) != set(cad_region_to_object):
        raise ValueError("Surface mapping must cover exactly the supplied CAD regions.")
    if set(physical_volume_to_cad_region.values()) != set(cad_region_to_object):
        raise ValueError("Volume mapping must cover exactly the supplied CAD regions.")
    if any(not isinstance(k,str) or not k.strip() for k in physical_surface_to_cad_region):
        raise ValueError("Physical surface names must be non-empty strings.")
    if any(not isinstance(v,str) or not v.strip() for v in physical_surface_to_cad_region.values()):
        raise ValueError("CAD region identifiers must be non-empty strings.")
    path = os.path.abspath(os.fspath(msh_path))
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    digest = hashlib.sha256()
    with open(path,"rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""): digest.update(chunk)
    checksum = digest.hexdigest()
    if expected_mesh_checksum_sha256 is not None:
        expected = str(expected_mesh_checksum_sha256).lower()
        if len(expected)!=64 or any(c not in "0123456789abcdef" for c in expected) or checksum!=expected:
            raise ValueError("MSH artifact checksum does not match the expected checksum.")
    data = (surface_reader or GmshMshSurfaceRegionReader())(path)
    coordinates = (node_reader or GmshMshNodeCoordinateReader(coordinate_unit))(path)
    groups = data.get("groups") if isinstance(data,dict) else None
    if not isinstance(groups,dict) or not groups:
        raise ValueError("MSH reader returned no named surface groups.")
    connectivity = (connectivity_reader or GmshMshConnectivityReader())(path)
    region_metadata = (region_reader or GmshMshRegionReader())(path)
    if set(connectivity) != set(region_metadata):
        raise ValueError("MSH tetrahedron connectivity and volume-region metadata disagree.")
    face_owners = {}
    for element_tag, cell in connectivity.items():
        if len(cell) != 4:
            raise NotImplementedError("Surface ownership validation currently requires linear tetrahedra.")
        names = tuple(region_metadata[element_tag].get("physical_names", ()))
        mapped = {physical_volume_to_cad_region[name] for name in names if name in physical_volume_to_cad_region}
        if len(mapped) != 1:
            raise ValueError("Every tetrahedron must map to exactly one declared CAD volume region.")
        region_id = next(iter(mapped))
        for face_index in range(4):
            face = tuple(sorted(cell[index] for index in range(4) if index != face_index))
            face_owners.setdefault(face, []).append((element_tag, region_id))
    mesh_triangles = {region:[] for region in cad_region_to_object}
    used_element_tags = {}
    for physical_name, region_id in physical_surface_to_cad_region.items():
        if physical_name not in groups or not groups[physical_name]:
            raise ValueError("Required MSH physical surface group is missing or empty: "+physical_name)
        for item in groups[physical_name]:
            tag = item.get("element_tag")
            if isinstance(tag,bool) or not isinstance(tag,int) or tag<=0:
                raise ValueError("Surface triangle has an invalid element tag.")
            previous = used_element_tags.get(tag)
            if previous is not None and previous != region_id:
                raise ValueError("One MSH surface element is assigned to multiple CAD regions.")
            if previous is not None:
                raise ValueError("Duplicate MSH surface element assignment within a CAD region.")
            used_element_tags[tag] = region_id
            nodes = tuple(item.get("nodes",()))
            if len(nodes)!=3 or len(set(nodes))!=3 or any(n not in coordinates for n in nodes):
                raise ValueError("MSH surface triangle has invalid or missing node references.")
            owners = face_owners.get(tuple(sorted(nodes)), ())
            if len(owners) != 1 or owners[0][1] != region_id:
                raise ValueError("Named cavity surface triangle must be an external face of exactly one tetrahedron in its mapped CAD region.")
            mesh_triangles[region_id].append(tuple(tuple(float(v) for v in coordinates[n]) for n in nodes))
    reports=[]
    if document is None or not callable(getattr(document, "getObject", None)):
        raise ValueError("A live FreeCAD document with getObject() is required.")
    for region_id in sorted(cad_region_to_object):
        obj_ref = cad_region_to_object[region_id]
        shape, object_name, solid_index = _resolve_cad_region_shape(document, obj_ref)
        if shape is None or getattr(shape,"isNull",lambda:False)() or not getattr(shape,"isValid",lambda:False)():
            raise ValueError("FreeCAD CAD region shape is null or invalid: "+str(obj_ref))
        cad = tessellate_freecad_shape(shape,deflection)
        cad_triangles = tuple(tuple(tuple(float(v)*1e-3 for v in point) for point in tri) for tri in cad["triangles"])
        report = measure_symmetric_surface_deviation(mesh_triangles[region_id],cad_triangles,limit,"m")
        reports.append({"region_id":region_id,"object_ref":obj_ref,"object_name":object_name,"solid_index":solid_index,
            "physical_surface_names":tuple(sorted(name for name,value in physical_surface_to_cad_region.items() if value==region_id)),
            "mesh_triangle_count":report.source_triangle_count,"cad_triangle_count":report.target_triangle_count,
            "sampled_maximum_deviation_m":report.symmetric_sampled_maximum,
            "maximum_allowed_deviation_m":limit,"passed":report.passed,
            "deviation_report":report.to_dict(),"cad_linear_deflection_mm":deflection,
            "cad_tessellation_status":cad["status"]})
    return {"status":"all_regions_within_sampled_surface_deviation" if all(x["passed"] for x in reports) else "surface_deviation_exceeded",
        "mesh_uri":path,"mesh_checksum_sha256":checksum,"coordinate_unit":"m",
        "maximum_deviation_m":limit,"regions":reports,
        "evidence":"bidirectional_sampled_triangle_surface_deviation_not_certified_hausdorff_or_CAD_kernel_validation"}