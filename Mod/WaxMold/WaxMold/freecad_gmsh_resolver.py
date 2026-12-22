"""Strict FreeCAD B-rep to Gmsh entity resolver.

Matching uses geometric signatures (measure, center of mass and bounding box).
Ambiguous or missing matches are rejected; FaceN indices are not assumed to
survive STEP translation as Gmsh tags.
"""
import math

from .mesh_adapter import GeometryEntityKind, RegionRole, physical_region_dimension
from .units import Quantity


class FreeCADGmshEntityResolver:
    def __init__(self, document, match_tolerance, relative_measure_tolerance=1e-7):
        if document is None:
            raise ValueError("A live FreeCAD document is required.")
        if not isinstance(match_tolerance, Quantity) or match_tolerance.dimension != "length":
            raise ValueError("Match tolerance must be an explicit length quantity.")
        if match_tolerance.base_value <= 0:
            raise ValueError("Match tolerance must be positive.")
        if not math.isfinite(float(relative_measure_tolerance)) or relative_measure_tolerance <= 0:
            raise ValueError("Relative measure tolerance must be positive and finite.")
        self.document = document
        self.match_tolerance = match_tolerance
        self.relative_measure_tolerance = float(relative_measure_tolerance)
        self._cache = {}

    @staticmethod
    def _bbox_values(box):
        return (float(box.XMin), float(box.YMin), float(box.ZMin),
                float(box.XMax), float(box.YMax), float(box.ZMax))

    @staticmethod
    def _center_values(center):
        return (float(center.x), float(center.y), float(center.z))

    def _freecad_entity(self, reference):
        obj = self.document.getObject(reference.object_ref)
        if obj is None or not hasattr(obj, "Shape"):
            raise ValueError("FreeCAD object not found or has no Shape: " + reference.object_ref)
        shape = obj.Shape
        if shape.isNull() or not shape.isValid():
            raise ValueError("FreeCAD source shape is null or invalid: " + reference.object_ref)

        if reference.entity_kind == GeometryEntityKind.FACE:
            index = int(reference.subelement_ref[4:]) if reference.subelement_ref.startswith("Face") else 0
            if index < 1 or index > len(shape.Faces):
                raise ValueError("Invalid FreeCAD face reference: " + reference.subelement_ref)
            entity = shape.Faces[index - 1]
            dimension = 2
            measure = float(entity.Area)
        elif reference.entity_kind in (GeometryEntityKind.SOLID, GeometryEntityKind.OBJECT):
            solids = list(shape.Solids)
            if len(solids) != 1:
                raise ValueError(
                    "Solid mapping requires exactly one solid in object " +
                    reference.object_ref + "; split multi-solid objects explicitly."
                )
            entity = solids[0]
            dimension = 3
            measure = float(entity.Volume)
        else:
            raise NotImplementedError("Gmsh volume meshing resolver currently supports Face and Solid references only.")

        if measure <= 0 or not math.isfinite(measure):
            raise ValueError("FreeCAD entity has invalid area/volume.")
        return dimension, measure, self._center_values(entity.CenterOfMass), self._bbox_values(entity.BoundBox)

    def _match(self, gmsh, reference):
        key = (reference.document_ref, reference.object_ref,
               reference.entity_kind.value, reference.subelement_ref)
        if key in self._cache:
            return self._cache[key]
        dimension, measure, center, bbox = self._freecad_entity(reference)
        gmsh.model.occ.synchronize()
        candidates = []
        tolerance = self.match_tolerance.to("mm").value
        for dim, tag in gmsh.model.getEntities(dimension):
            candidate_measure = float(gmsh.model.occ.getMass(dim, tag))
            candidate_center = tuple(float(v) for v in gmsh.model.occ.getCenterOfMass(dim, tag))
            candidate_bbox = tuple(float(v) for v in gmsh.model.getBoundingBox(dim, tag))
            if candidate_measure <= 0:
                continue
            measure_error = abs(candidate_measure - measure) / max(abs(measure), abs(candidate_measure), 1e-30)
            center_error = max(abs(a - b) for a, b in zip(center, candidate_center))
            bbox_error = max(abs(a - b) for a, b in zip(bbox, candidate_bbox))
            if (measure_error <= self.relative_measure_tolerance and
                center_error <= tolerance and bbox_error <= tolerance):
                candidates.append(int(tag))
        if len(candidates) != 1:
            raise ValueError(
                "Geometry reference must match exactly one Gmsh entity; found " +
                str(len(candidates)) + " candidates for " + reference.object_ref +
                (("." + reference.subelement_ref) if reference.subelement_ref else "")
            )
        self._cache[key] = candidates[0]
        return candidates[0]

    def __call__(self, gmsh, request):
        self._cache.clear()
        mapping = {}
        for region in request.regions:
            dimension = physical_region_dimension(region.role)
            tags = []
            for reference in region.entities:
                actual_dimension, _, _, _ = self._freecad_entity(reference)
                if actual_dimension != dimension:
                    raise ValueError(
                        "Geometry entity dimension does not match physical region " +
                        region.name
                    )
                tags.append(self._match(gmsh, reference))
            mapping[region.name] = sorted(set(tags))
        return mapping
