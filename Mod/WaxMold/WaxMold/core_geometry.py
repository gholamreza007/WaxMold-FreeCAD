"""Planar-face driven core insert and travel-envelope geometry."""
import FreeCAD as App
import Part
from .pull_direction import normalized, face_normal_at_center


def analyze_swept_envelope(envelope_shape, obstacles, required_clearance=0.0,
                           volume_tolerance=1e-7):
    """Check a continuous swept solid against obstacle shapes.

    obstacles is an iterable of (label, shape) pairs. The sweep itself must
    already represent the complete translation path; this function does not
    approximate motion with sparse position samples.
    """
    if envelope_shape is None or envelope_shape.isNull() or not envelope_shape.isValid():
        raise ValueError("A valid swept-envelope shape is required.")
    clearance = float(required_clearance)
    if clearance < 0:
        raise ValueError("Required clearance cannot be negative.")
    reports = []
    for label, obstacle in obstacles:
        if obstacle is None or obstacle.isNull() or not obstacle.isValid():
            reports.append({"label": str(label), "status": "invalid-obstacle",
                            "collision_volume": 0.0, "distance": None})
            continue
        common = envelope_shape.common(obstacle)
        volume = float(common.Volume) if not common.isNull() else 0.0
        try:
            distance = float(envelope_shape.distToShape(obstacle)[0])
        except Exception:
            distance = None
        if volume > float(volume_tolerance):
            status = "collision"
        elif distance is None:
            status = "distance-unavailable"
        elif distance + 1e-7 < clearance:
            status = "clearance-violation"
        else:
            status = "clear"
        reports.append({"label": str(label), "status": status,
                        "collision_volume": volume, "distance": distance})
    return reports


def _face_is_planar(face, divisions=4, tolerance=1e-5):
    reference = face_normal_at_center(face)
    u0, u1, v0, v1 = face.ParameterRange
    for iu in range(divisions):
        u = u0 + (u1 - u0) * (iu + 0.5) / divisions
        for iv in range(divisions):
            v = v0 + (v1 - v0) * (iv + 0.5) / divisions
            try:
                if not face.isInside(face.valueAt(u, v), 1e-7, True):
                    continue
                normal = face.normalAt(u, v)
                if normal.Length <= 1e-9:
                    return False
                normal.normalize()
                if abs(abs(normal.dot(reference)) - 1.0) > tolerance:
                    return False
            except Exception:
                return False
    return True


def create_planar_face_core(doc, source_obj, face, travel_direction,
                            insert_depth, travel, clearance=0.2, name="Side core"):
    """Create a prism from one planar selected face and its swept travel envelope.

    This creates a geometric side-action candidate, not a finished shutoff.
    The selected face must be planar and the travel direction must have a
    substantial component along its normal. The user must orient the vector
    outward from the pattern before generating the insert.
    """
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A source Part object is required.")
    if face is None or face.isNull() or not face.isValid():
        raise ValueError("Select one valid face of the source pattern.")
    if not _face_is_planar(face):
        raise ValueError("Automatic core extrusion currently supports planar faces only.")

    direction = normalized(travel_direction)
    normal = face_normal_at_center(face)
    alignment = normal.dot(direction)
    if abs(alignment) < 0.25:
        raise ValueError("Travel direction is too oblique to the selected face normal.")
    if alignment < 0:
        raise ValueError("Travel direction points against the selected face normal; reverse it.")

    depth = float(insert_depth)
    stroke = float(travel)
    gap = float(clearance)
    if depth <= 0 or stroke <= 0 or gap < 0:
        raise ValueError("Insert depth and travel must be positive; clearance cannot be negative.")

    start_face = face.copy()
    start_face.translate(direction * gap)
    insert_shape = start_face.extrude(direction * depth)
    envelope_shape = start_face.extrude(direction * (depth + stroke))
    if insert_shape.isNull() or not insert_shape.isValid() or not insert_shape.Solids:
        raise RuntimeError("Core extrusion did not produce a valid solid.")
    if envelope_shape.isNull() or not envelope_shape.isValid() or not envelope_shape.Solids:
        raise RuntimeError("Core travel envelope is invalid.")

    core_obj = doc.addObject("Part::Feature", "WaxMoldGeneratedCore")
    core_obj.Label = "Core insert — {}".format(name)
    core_obj.Shape = insert_shape
    core_obj.addProperty("App::PropertyVector", "TravelDirection", "WaxMold")
    core_obj.TravelDirection = direction
    core_obj.addProperty("App::PropertyLength", "InsertDepth", "WaxMold")
    core_obj.InsertDepth = depth
    core_obj.addProperty("App::PropertyLength", "Travel", "WaxMold")
    core_obj.Travel = stroke
    core_obj.addProperty("App::PropertyLength", "Clearance", "WaxMold")
    core_obj.Clearance = gap
    core_obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
    core_obj.SourcePattern = source_obj
    core_obj.addProperty("App::PropertyString", "SourceFaceName", "WaxMold")
    core_obj.SourceFaceName = str(getattr(face, "Tag", "SelectedFace"))
    core_obj.addProperty("App::PropertyString", "GenerationStatus", "WaxMold")
    core_obj.GenerationStatus = "Planar-face prism; shutoff and retention design required"
    core_obj.ViewObject.ShapeColor = (0.82, 0.78, 0.62)

    # Record geometric interference of the swept volume with the pattern.
    # A non-zero value is a hard warning for the proposed travel direction.
    interference = envelope_shape.common(source_obj.Shape)
    collision_volume = float(interference.Volume) if not interference.isNull() else 0.0
    core_obj.addProperty("App::PropertyVolume", "TravelInterferenceVolume", "WaxMold")
    core_obj.TravelInterferenceVolume = collision_volume
    core_obj.addProperty("App::PropertyString", "TravelCheck", "WaxMold")
    core_obj.TravelCheck = ("INTERFERENCE — review direction/clearance" if collision_volume > 1e-6
                            else "No volumetric interference detected against source pattern")
    obstacle_reports = analyze_swept_envelope(
        envelope_shape, [("SourcePattern", source_obj.Shape)], gap)
    core_obj.addProperty("App::PropertyString", "ObstacleCheckSummary", "WaxMold")
    core_obj.ObstacleCheckSummary = "; ".join(
        "{}: {}, distance={}".format(
            item["label"], item["status"],
            "unknown" if item["distance"] is None else "{:.4f} mm".format(item["distance"]))
        for item in obstacle_reports)
    core_obj.addProperty("App::PropertyFloat", "MinimumObstacleDistanceMm", "WaxMold")
    known_distances = [item["distance"] for item in obstacle_reports
                       if item["distance"] is not None]
    core_obj.MinimumObstacleDistanceMm = min(known_distances) if known_distances else -1.0

    envelope = doc.addObject("Part::Feature", "WaxMoldCoreTravelEnvelope")
    envelope.Label = "Core travel envelope — {}".format(name)
    envelope.Shape = envelope_shape
    envelope.addProperty("App::PropertyLink", "CoreInsert", "WaxMold")
    envelope.CoreInsert = core_obj
    envelope.addProperty("App::PropertyString", "EnvelopeMeaning", "WaxMold")
    envelope.EnvelopeMeaning = "Swept prism from initial insert position through full stroke"
    envelope.ViewObject.ShapeColor = (0.95, 0.25, 0.15)
    envelope.ViewObject.Transparency = 75

    doc.recompute()
    return core_obj, envelope
