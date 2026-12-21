"""Parting-plane and edge-based silhouette candidate geometry."""
import FreeCAD as App
import Part
from .pull_direction import normalized


def propose_midplane(shape, pull_direction, offset=None):
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid non-null shape is required.")
    axis = normalized(pull_direction)
    rotation = App.Rotation(App.Vector(0, 0, 1), axis)
    local_shape = shape.copy()
    local_shape.transformShape(rotation.inverted().toMatrix(), True)
    low, high = local_shape.BoundBox.ZMin, local_shape.BoundBox.ZMax
    if offset is None:
        offset = (low + high) * 0.5
    else:
        offset = float(offset)
        if not low < offset < high:
            raise ValueError("Parting-plane offset must lie inside the pattern projection range.")
    center = shape.BoundBox.Center
    center = center + axis * (offset - center.dot(axis))
    return {"point": center, "normal": axis, "projection_min": low,
            "projection_max": high, "offset": offset,
            "distance_from_minimum": offset - low}


def _rectangular_face(center, normal, size):
    """Build a centred rectangular face using an explicit in-plane basis."""
    reference = App.Vector(0, 0, 1)
    if abs(normal.dot(reference)) > 0.95:
        reference = App.Vector(1, 0, 0)
    x_axis = normal.cross(reference)
    x_axis.normalize()
    y_axis = normal.cross(x_axis)
    y_axis.normalize()
    half = size * 0.5
    p1 = center - x_axis * half - y_axis * half
    p2 = center + x_axis * half - y_axis * half
    p3 = center + x_axis * half + y_axis * half
    p4 = center - x_axis * half + y_axis * half
    wire = Part.makePolygon([p1, p2, p3, p4, p1])
    return Part.Face(wire)


def create_parting_plane(doc, shape, pull_direction, label="Proposed parting plane",
                         offset=None, source_pattern=None):
    proposal = propose_midplane(shape, pull_direction, offset)
    size = max(shape.BoundBox.DiagonalLength * 1.5, 10.0)
    plane_shape = _rectangular_face(proposal["point"], proposal["normal"], size)
    obj = doc.addObject("Part::Feature", "WaxMoldPartingPlane")
    obj.Label = label
    obj.Shape = plane_shape
    obj.ViewObject.ShapeColor = (0.95, 0.65, 0.15)
    obj.ViewObject.Transparency = 65
    obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
    obj.SourcePattern = source_pattern
    obj.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
    obj.PullDirection = proposal["normal"]
    obj.addProperty("App::PropertyVector", "PlanePoint", "WaxMold")
    obj.PlanePoint = proposal["point"]
    obj.addProperty("App::PropertyLength", "PlaneOffset", "WaxMold")
    obj.PlaneOffset = proposal["offset"]
    obj.addProperty("App::PropertyLength", "DistanceFromProjectionMinimum", "WaxMold")
    obj.DistanceFromProjectionMinimum = proposal["distance_from_minimum"]
    obj.addProperty("App::PropertyString", "ProposalType", "WaxMold")
    obj.ProposalType = "User-positioned plane perpendicular to pull; review required"
    doc.recompute()
    return obj, proposal


def _face_normal_at(face, point):
    """Return an oriented face normal at a point, or None if evaluation fails."""
    try:
        u, v = face.Surface.parameter(point)
        if not face.isInside(point, 1e-6, True):
            return None
        normal = face.normalAt(u, v)
        if normal.Length <= 1e-12:
            return None
        normal.normalize()
        return normal
    except Exception:
        return None


def _same_edge(first, second):
    try:
        return first.isSame(second)
    except Exception:
        return first == second


def find_silhouette_edge_candidates(shape, pull_direction,
                                     normal_tolerance=1e-4):
    """Find B-rep edges separating faces facing opposite pull sides.

    Edges adjacent to a nearly tangent face are retained as boundary candidates.
    This is an edge-based screening method, not a continuous analytic silhouette
    solver; curved-face silhouette curves and optimal parting topology are not
    reconstructed.
    """
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid non-null shape is required.")
    axis = normalized(pull_direction)
    candidates = []
    details = []
    for edge_index, edge in enumerate(shape.Edges, 1):
        point = edge.CenterOfMass
        normals = []
        for face in shape.Faces:
            if any(_same_edge(edge, face_edge) for face_edge in face.Edges):
                normal = _face_normal_at(face, point)
                if normal is not None:
                    normals.append(normal)
        if len(normals) < 2:
            continue
        projections = [normal.dot(axis) for normal in normals]
        has_opposed_sides = min(projections) < -normal_tolerance and max(projections) > normal_tolerance
        has_tangent = any(abs(value) <= normal_tolerance for value in projections)
        has_oriented_face = any(abs(value) > normal_tolerance for value in projections)
        has_tangent_boundary = has_tangent and has_oriented_face
        if has_opposed_sides or has_tangent_boundary:
            candidates.append(edge.copy())
            details.append({
                "edge_index": edge_index,
                "adjacent_face_count": len(normals),
                "normal_pull_dots": projections,
                "classification": ("opposed-face boundary" if has_opposed_sides
                                   else "near-tangent boundary"),
            })
    if not candidates:
        raise ValueError("No silhouette edge candidates were found for this pull direction.")
    return Part.makeCompound(candidates), details


def create_silhouette_candidates(doc, source_obj, pull_direction,
                                 label="Silhouette edge candidates"):
    """Create a reviewable compound of candidate parting/silhouette edges."""
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A source Part object is required.")
    axis = normalized(pull_direction)
    compound, details = find_silhouette_edge_candidates(source_obj.Shape, axis)
    obj = doc.addObject("Part::Feature", "WaxMoldSilhouetteCandidates")
    obj.Label = label
    obj.Shape = compound
    obj.ViewObject.LineColor = (0.95, 0.2, 0.1)
    obj.ViewObject.LineWidth = 3.0
    obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
    obj.SourcePattern = source_obj
    obj.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
    obj.PullDirection = axis
    obj.addProperty("App::PropertyInteger", "CandidateEdgeCount", "WaxMold")
    obj.CandidateEdgeCount = len(details)
    obj.addProperty("App::PropertyString", "Algorithm", "WaxMold")
    obj.Algorithm = "Adjacent-face normal classification; screening only"
    obj.addProperty("App::PropertyString", "ReviewNote", "WaxMold")
    obj.ReviewNote = "Not a continuous curved-surface silhouette or an optimized parting line."
    doc.recompute()
    return obj, details


def create_manual_parting_plane_from_face(doc, source_obj, face,
                                          face_index=None,
                                          label="Manual parting surface"):
    """Create a planar split proposal from a user-selected planar pattern face.

    The selected face defines the plane location and normal. Curved faces are
    rejected rather than silently approximated by a tangent plane.
    """
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A source pattern object is required.")
    if face is None or face.isNull() or not face.isValid():
        raise ValueError("Select one valid face on the pattern.")
    surface = face.Surface
    if not isinstance(surface, Part.Plane):
        raise ValueError(
            "This first manual mode accepts planar faces only. "
            "Curved parting surfaces require a separate surface-trimming workflow."
        )
    point = face.CenterOfMass
    try:
        u, v = surface.parameter(point)
        normal = face.normalAt(u, v)
    except Exception:
        normal = surface.Axis
    if normal.Length <= 1e-9:
        raise ValueError("Could not determine a stable normal for the selected face.")
    normal.normalize()

    size = max(source_obj.Shape.BoundBox.DiagonalLength * 2.0, 20.0)
    plane_shape = _rectangular_face(point, normal, size)
    obj = doc.addObject("Part::Feature", "WaxMoldManualPartingPlane")
    obj.Label = label
    obj.Shape = plane_shape
    obj.ViewObject.ShapeColor = (0.15, 0.75, 0.95)
    obj.ViewObject.Transparency = 65
    obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
    obj.SourcePattern = source_obj
    obj.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
    obj.PullDirection = normal
    obj.addProperty("App::PropertyVector", "PlanePoint", "WaxMold")
    obj.PlanePoint = point
    obj.addProperty("App::PropertyLength", "PlaneOffset", "WaxMold")
    obj.PlaneOffset = point.dot(normal)
    obj.addProperty("App::PropertyLength", "DistanceFromProjectionMinimum", "WaxMold")
    obj.DistanceFromProjectionMinimum = point.dot(normal)
    obj.addProperty("App::PropertyInteger", "SourceFaceIndex", "WaxMold")
    obj.SourceFaceIndex = int(face_index or 0)
    obj.addProperty("App::PropertyString", "ProposalType", "WaxMold")
    obj.ProposalType = "Manual planar face selection; review split topology and mold opening."
    doc.recompute()
    return obj
