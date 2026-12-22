"""FreeCAD geometry export bridge for the Gmsh meshing pipeline.

Exports only objects explicitly referenced by a MeshGenerationRequest. The
resulting STEP file is the geometry input consumed by GmshMeshGenerator.
"""
from dataclasses import dataclass
import hashlib
import os

from .mesh_adapter import GeometryEntityKind, MeshGenerationRequest


@dataclass(frozen=True)
class GeometryExportReport:
    path: str
    sha256: str
    byte_count: int
    exported_object_names: tuple


def export_mesh_geometry(document, request, output_path, overwrite=False,
                         part_module=None):
    if document is None:
        raise ValueError("A live FreeCAD document is required.")
    if not isinstance(request, MeshGenerationRequest):
        raise TypeError("Expected MeshGenerationRequest.")
    if os.path.exists(output_path) and not overwrite:
        raise FileExistsError(output_path)
    if part_module is None:
        try:
            import Part as part_module
        except ImportError as exc:
            raise RuntimeError("FreeCAD Part module is unavailable.") from exc

    references = [entity for region in request.regions for entity in region.entities]
    if not references:
        raise ValueError("Mesh request contains no geometry references.")
    if any(entity.document_ref != request.geometry_document_ref for entity in references):
        raise ValueError("Geometry references do not belong to the request document.")

    object_names = list(dict.fromkeys(entity.object_ref for entity in references))
    objects = []
    for name in object_names:
        obj = document.getObject(name)
        if obj is None or not hasattr(obj, "Shape"):
            raise ValueError("Referenced FreeCAD object is missing or has no Shape: " + name)
        shape = obj.Shape
        if shape.isNull() or not shape.isValid():
            raise ValueError("Referenced FreeCAD shape is null or invalid: " + name)
        for entity in references:
            if entity.object_ref != name:
                continue
            if entity.entity_kind == GeometryEntityKind.FACE:
                token = entity.subelement_ref
                if not token.startswith("Face") or not token[4:].isdigit():
                    raise ValueError("Invalid Face subelement reference: " + token)
                index = int(token[4:])
                if index < 1 or index > len(shape.Faces):
                    raise ValueError("Referenced face no longer exists: " + name + "." + token)
            elif entity.entity_kind in (GeometryEntityKind.SOLID, GeometryEntityKind.OBJECT):
                if len(shape.Solids) != 1:
                    raise ValueError("Referenced object must contain exactly one solid: " + name)
            else:
                raise NotImplementedError("STEP mesh export currently supports Face and Solid references only.")
        objects.append(obj)

    path = os.path.abspath(output_path)
    part_module.export(objects, path)
    if not os.path.isfile(path) or os.path.getsize(path) <= 0:
        raise RuntimeError("FreeCAD STEP export did not create a non-empty file.")
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    checksum = digest.hexdigest()
    if request.geometry_checksum_sha256 and checksum.lower() != request.geometry_checksum_sha256.lower():
        raise ValueError(
            "Exported STEP checksum differs from the mesh request geometry checksum; "
            "the request may refer to a different geometry revision."
        )
    return GeometryExportReport(path, checksum, os.path.getsize(path),
                                tuple(object_names))
