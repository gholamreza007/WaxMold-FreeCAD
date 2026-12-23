"""Parting-plane and edge-based silhouette candidate geometry."""
import FreeCAD as App
import Part
import math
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




def analyze_planar_parting_interface(shape, plane_point, pull_direction,
                                     relative_tolerance=1e-8):
    """Measure the pattern/plane intersection contour for engineering review.

    This is a planar-section diagnostic, not a generated shutoff surface or
    proof that the part can be demolded.
    """
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid non-null pattern shape is required.")
    axis = normalized(pull_direction)
    point = App.Vector(plane_point.x, plane_point.y, plane_point.z)
    tol = float(relative_tolerance)
    if not math.isfinite(tol) or tol <= 0.0 or tol >= 1e-2:
        raise ValueError("Relative section tolerance must be positive and below 0.01.")
    bounds = shape.BoundBox
    scale = max(float(bounds.DiagonalLength), 1.0)
    center = bounds.Center
    center = center + axis * (point.dot(axis) - center.dot(axis))
    plane_face = _rectangular_face(center, axis, max(scale * 4.0, 40.0))
    try:
        section = shape.section(plane_face)
    except Exception as exc:
        raise RuntimeError("OpenCascade could not calculate the parting section: {}".format(exc))
    if section.isNull() or not section.Edges:
        raise ValueError("The proposed plane does not produce a measurable section contour.")
    edges = list(section.Edges)
    wires = list(section.Wires)
    lengths = [float(edge.Length) for edge in edges]
    if any(not math.isfinite(value) or value <= scale * tol for value in lengths):
        raise RuntimeError("The parting section contains a degenerate or near-zero edge.")
    closed_count = sum(1 for wire in wires if wire.isClosed())
    open_count = len(wires) - closed_count
    vertices = list(section.Vertexes)
    return {
        "status": "section_measured",
        "edge_count": len(edges),
        "wire_count": len(wires),
        "closed_wire_count": closed_count,
        "open_wire_count": open_count,
        "vertex_count": len(vertices),
        "total_section_length": sum(lengths),
        "minimum_edge_length": min(lengths),
        "maximum_edge_length": max(lengths),
        "section_bounds": (
            float(section.BoundBox.XMin), float(section.BoundBox.XMax),
            float(section.BoundBox.YMin), float(section.BoundBox.YMax),
            float(section.BoundBox.ZMin), float(section.BoundBox.ZMax)),
        "review_flags": (
            ["Open section wires require explicit boundary/shutoff review."]
            if open_count else []),
        "limitations": [
            "Planar section contour only; no curved parting surface reconstruction.",
            "No automatic shutoff, vent, slide, lifter, or demolding validation.",
            "Wire closure is a topological diagnostic, not a mold-seal guarantee.",
        ],
    }


def create_parting_interface_preview(doc, source_obj, plane_point, pull_direction,
                                    label="Parting interface contour"):
    """Create a persistent FreeCAD preview of the measured planar section."""
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A source pattern Part object is required.")
    metrics = analyze_planar_parting_interface(
        source_obj.Shape, plane_point, pull_direction)
    axis = normalized(pull_direction)
    center = source_obj.Shape.BoundBox.Center
    point = App.Vector(plane_point.x, plane_point.y, plane_point.z)
    center = center + axis * (point.dot(axis) - center.dot(axis))
    size = max(float(source_obj.Shape.BoundBox.DiagonalLength) * 4.0, 40.0)
    face = _rectangular_face(center, axis, size)
    contour = source_obj.Shape.section(face)
    if contour.isNull() or not contour.Edges:
        raise RuntimeError("The parting contour disappeared during preview creation.")
    obj = doc.addObject("Part::Feature", "WaxMoldPartingContour")
    obj.Label = label
    obj.Shape = contour
    obj.ViewObject.LineColor = (0.95, 0.15, 0.12)
    obj.ViewObject.LineWidth = 3.0
    obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
    obj.SourcePattern = source_obj
    obj.addProperty("App::PropertyVector", "PlanePoint", "WaxMold")
    obj.PlanePoint = point
    obj.addProperty("App::PropertyVector", "PlaneNormal", "WaxMold")
    obj.PlaneNormal = axis
    obj.addProperty("App::PropertyFloat", "ContourLength", "WaxMold")
    obj.ContourLength = metrics["total_section_length"]
    obj.addProperty("App::PropertyInteger", "ContourEdgeCount", "WaxMold")
    obj.ContourEdgeCount = metrics["edge_count"]
    obj.addProperty("App::PropertyInteger", "ClosedWireCount", "WaxMold")
    obj.ClosedWireCount = metrics["closed_wire_count"]
    obj.addProperty("App::PropertyInteger", "OpenWireCount", "WaxMold")
    obj.OpenWireCount = metrics["open_wire_count"]
    obj.addProperty("App::PropertyString", "ReviewStatus", "WaxMold")
    obj.ReviewStatus = "Contour preview only; shutoff and sealing review required."
    doc.recompute()
    return obj, metrics

def _planar_cap_area(region, plane_z, tolerance):
    """Sum planar faces belonging to a region's cap on the split plane."""
    area = 0.0
    for face in region.Faces:
        vertices = list(face.Vertexes)
        if not vertices:
            continue
        if all(abs(float(vertex.Point.z) - plane_z) <= tolerance
               for vertex in vertices):
            try:
                if isinstance(face.Surface, Part.Plane):
                    area += float(face.Area)
            except Exception:
                continue
    return area

def split_pattern_by_parting_plane(shape, plane_point, pull_direction,
                                   relative_volume_tolerance=1e-7):
    """Split one pattern solid by an infinite plane perpendicular to pull.

    Returns the two world-coordinate B-rep regions and a conservation report.
    This is a geometric split only: it does not design shutoffs, draft,
    parting extensions, sliders, vents, or manufacturable mold blocks.
    """
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid non-null pattern shape is required.")
    if len(shape.Solids) != 1:
        raise ValueError("Pattern must contain exactly one solid.")
    axis = normalized(pull_direction)
    point = App.Vector(plane_point.x, plane_point.y, plane_point.z)
    if not all(math.isfinite(float(value)) for value in
               (point.x, point.y, point.z)):
        raise ValueError("Parting-plane point must be finite.")
    tolerance = float(relative_volume_tolerance)
    if not math.isfinite(tolerance) or tolerance <= 0 or tolerance >= 1:
        raise ValueError("Relative volume tolerance must be between zero and one.")

    rotation = App.Rotation(App.Vector(0, 0, 1), axis)
    local_shape = shape.copy()
    local_shape.transformShape(rotation.inverted().toMatrix(), True)
    offset = point.dot(axis)
    bb = local_shape.BoundBox
    scale = max(float(bb.DiagonalLength), 1.0)
    margin = max(scale, 10.0)
    z_low = float(bb.ZMin) - margin
    z_high = float(bb.ZMax) + margin
    plane_tolerance = max(scale * 1e-9, 1e-8)
    if offset <= bb.ZMin + plane_tolerance or offset >= bb.ZMax - plane_tolerance:
        raise ValueError("Parting plane must pass through the pattern interior, away from its extreme faces.")
    interface = analyze_planar_parting_interface(
        shape, point, axis, relative_tolerance=max(tolerance * 0.1, 1e-10))
    x0, x1 = float(bb.XMin) - margin, float(bb.XMax) + margin
    y0, y1 = float(bb.YMin) - margin, float(bb.YMax) + margin

    lower_tool = Part.makeBox(x1 - x0, y1 - y0, offset - z_low,
                              App.Vector(x0, y0, z_low))
    upper_tool = Part.makeBox(x1 - x0, y1 - y0, z_high - offset,
                              App.Vector(x0, y0, offset))
    try:
        lower_local = local_shape.common(lower_tool)
        upper_local = local_shape.common(upper_tool)
    except Exception as exc:
        raise RuntimeError("OpenCascade failed to split the pattern: {}".format(exc))

    for label, region in (("lower", lower_local), ("upper", upper_local)):
        if region.isNull() or not region.isValid() or not region.Solids:
            raise RuntimeError("Parting plane produced an invalid {} region.".format(label))
        if float(region.Volume) <= 0:
            raise RuntimeError("Parting plane produced a zero-volume {} region.".format(label))

    original_volume = float(local_shape.Volume)
    lower_volume = float(lower_local.Volume)
    upper_volume = float(upper_local.Volume)
    volume_error = abs((lower_volume + upper_volume) - original_volume)
    allowed_error = max(original_volume * tolerance, scale ** 3 * 1e-12)
    if volume_error > allowed_error:
        raise RuntimeError(
            "Split volume conservation failed: error {:.9g} exceeds {:.9g}."
            .format(volume_error, allowed_error))
    shared_boundary = lower_local.common(upper_local)
    shared_boundary_volume = (float(shared_boundary.Volume)
                              if not shared_boundary.isNull() else 0.0)
    if shared_boundary_volume > allowed_error:
        raise RuntimeError("Split halves overlap volumetrically by {:.9g} mm³.".format(shared_boundary_volume))
    # A zero-thickness common() can be empty in OCC even when the halves
    # share a real planar cap. Measure that cap independently on both regions.
    cap_tolerance = max(scale * 1e-8, 1e-7)
    lower_cap_area = _planar_cap_area(lower_local, offset, cap_tolerance)
    upper_cap_area = _planar_cap_area(upper_local, offset, cap_tolerance)
    area_scale = max(lower_cap_area, upper_cap_area, 1.0)
    area_error = abs(lower_cap_area - upper_cap_area)
    allowed_area_error = max(area_scale * 1e-6, scale * scale * 1e-10)
    if area_error > allowed_area_error:
        raise RuntimeError(
            "Split cap areas disagree: lower {:.9g} mm², upper {:.9g} mm²."
            .format(lower_cap_area, upper_cap_area))
    shared_boundary_area = 0.5 * (lower_cap_area + upper_cap_area)
    if shared_boundary_area <= 0.0:
        raise RuntimeError("Could not identify a planar shared cap on both split regions.")

    lower_world = lower_local.copy()
    upper_world = upper_local.copy()
    matrix = rotation.toMatrix()
    lower_world.transformShape(matrix, True)
    upper_world.transformShape(matrix, True)
    if not lower_world.isValid() or not upper_world.isValid():
        raise RuntimeError("Transforming split regions back to world coordinates failed.")

    return {
        "lower": lower_world,
        "upper": upper_world,
        "report": {
            "status": "geometric_split_passed",
            "method": "oriented_halfspace_box_intersection",
            "plane_point": (float(point.x), float(point.y), float(point.z)),
            "plane_normal": (float(axis.x), float(axis.y), float(axis.z)),
            "plane_offset": offset,
            "original_volume": original_volume,
            "lower_volume": lower_volume,
            "upper_volume": upper_volume,
            "volume_error": volume_error,
            "allowed_volume_error": allowed_error,
            "shared_boundary_volume": shared_boundary_volume,
            "shared_boundary_area": shared_boundary_area,
            "lower_cap_area": lower_cap_area,
            "upper_cap_area": upper_cap_area,
            "cap_area_error": area_error,
            "shared_boundary_area_method": "matched_planar_cap_faces",
            "lower_solid_count": len(lower_world.Solids),
            "upper_solid_count": len(upper_world.Solids),
            "lower_face_count": len(lower_world.Faces),
            "upper_face_count": len(upper_world.Faces),
            "interface": interface,
            "disconnected_region_warning": (
                len(lower_world.Solids) != 1 or len(upper_world.Solids) != 1),
            "limitations": [
                "Geometric half-space split only; no shutoff or parting-surface design.",
                "No draft, demolding kinematics, slider/lifter design, or mold manufacturability assessment.",
                "Multiple disconnected solids on either side are reported, not automatically redesigned.",
            ],
        },
    }


def create_pattern_split_objects(doc, source_obj, plane_point, pull_direction,
                                 label_prefix="Pattern split"):
    """Create linked, reviewable FreeCAD objects for both split regions."""
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A source pattern Part object is required.")
    result = split_pattern_by_parting_plane(
        source_obj.Shape, plane_point, pull_direction)
    created = []
    try:
        for key, suffix, color in (
                ("lower", "A-side", (0.25, 0.55, 0.9)),
                ("upper", "B-side", (0.9, 0.55, 0.2))):
            obj = doc.addObject("Part::Feature", "WaxMoldPatternSplit")
            obj.Label = "{} — {}".format(label_prefix, suffix)
            obj.Shape = result[key]
            obj.ViewObject.ShapeColor = color
            obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
            obj.SourcePattern = source_obj
            obj.addProperty("App::PropertyVector", "PartingPlanePoint", "WaxMold")
            obj.PartingPlanePoint = App.Vector(*result["report"]["plane_point"])
            obj.addProperty("App::PropertyVector", "PartingPlaneNormal", "WaxMold")
            obj.PartingPlaneNormal = App.Vector(*result["report"]["plane_normal"])
            obj.addProperty("App::PropertyFloat", "SourceVolume", "WaxMold")
            obj.SourceVolume = result["report"]["original_volume"]
            obj.addProperty("App::PropertyArea", "SharedBoundaryArea", "WaxMold")
            obj.SharedBoundaryArea = result["report"]["shared_boundary_area"]
            obj.addProperty("App::PropertyFloat", "SharedBoundaryAreaError", "WaxMold")
            obj.SharedBoundaryAreaError = result["report"]["cap_area_error"]
            obj.addProperty("App::PropertyString", "SharedBoundaryAreaMethod", "WaxMold")
            obj.SharedBoundaryAreaMethod = result["report"]["shared_boundary_area_method"]
            obj.addProperty("App::PropertyVolume", "HalfOverlapVolume", "WaxMold")
            obj.HalfOverlapVolume = result["report"]["shared_boundary_volume"]
            obj.addProperty("App::PropertyFloat", "SplitVolumeError", "WaxMold")
            obj.SplitVolumeError = result["report"]["volume_error"]
            interface = result["report"]["interface"]
            obj.addProperty("App::PropertyFloat", "PartingContourLength", "WaxMold")
            obj.PartingContourLength = interface["total_section_length"]
            obj.addProperty("App::PropertyInteger", "PartingContourEdgeCount", "WaxMold")
            obj.PartingContourEdgeCount = interface["edge_count"]
            obj.addProperty("App::PropertyInteger", "PartingContourClosedWireCount", "WaxMold")
            obj.PartingContourClosedWireCount = interface["closed_wire_count"]
            obj.addProperty("App::PropertyInteger", "PartingContourOpenWireCount", "WaxMold")
            obj.PartingContourOpenWireCount = interface["open_wire_count"]
            obj.addProperty("App::PropertyString", "GeometryStatus", "WaxMold")
            obj.GeometryStatus = "Geometric split only — engineering review required"
            created.append(obj)
        doc.recompute()
    except Exception:
        for obj in created:
            doc.removeObject(obj.Name)
        raise
    return created, result["report"]
