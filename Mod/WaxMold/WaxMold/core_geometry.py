"""Planar-face driven core insert and travel-envelope geometry."""
import FreeCAD as App
import Part
import math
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



def create_slider_guide_rods(doc, core_obj, guide_diameter=6.0,
                             lateral_margin=2.0, engagement_length=15.0):
    """Create two parallel guide-rod envelope solids beside a generated core.

    Rods are layout placeholders, not finished guide hardware: no bushings,
    bores, fasteners, support plates or strength checks are generated.
    """
    if core_obj is None or not hasattr(core_obj, "Shape"):
        raise ValueError("A generated core object is required.")
    shape = core_obj.Shape
    if shape.isNull() or not shape.isValid() or not shape.Solids:
        raise ValueError("The selected core must contain valid solid geometry.")
    if not hasattr(core_obj, "TravelDirection") or not hasattr(core_obj, "Travel"):
        raise ValueError("The selected object is not a WaxMold generated core.")
    diameter = float(guide_diameter)
    margin = float(lateral_margin)
    engagement = float(engagement_length)
    if diameter <= 0 or margin <= 0 or engagement <= 0:
        raise ValueError("Guide diameter, lateral margin and engagement must be positive.")

    axis = normalized(core_obj.TravelDirection)
    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0),
                     App.Vector(0, 0, 1)),
                    key=lambda item: abs(item.dot(axis)))
    lateral_u = axis.cross(reference)
    lateral_u.normalize()
    lateral_v = axis.cross(lateral_u)
    lateral_v.normalize()

    points = [vertex.Point for vertex in shape.Vertexes]
    if not points:
        raise ValueError("Core shape has no vertices for guide layout.")
    u_values = [point.dot(lateral_u) for point in points]
    v_values = [point.dot(lateral_v) for point in points]
    a_values = [point.dot(axis) for point in points]
    u_min, u_max = min(u_values), max(u_values)
    v_mid = 0.5 * (min(v_values) + max(v_values))
    a_min, a_max = min(a_values), max(a_values)
    radius = 0.5 * diameter
    guide_length = (a_max - a_min) + float(core_obj.Travel.Value) + 2.0 * engagement
    start_axis = a_min - engagement

    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderGuideSet")
    group.Label = "Slider guide-rod layout — {}".format(core_obj.Label)
    group.addProperty("App::PropertyLink", "CoreInsert", "WaxMold")
    group.CoreInsert = core_obj
    group.addProperty("App::PropertyLength", "GuideDiameter", "WaxMold")
    group.GuideDiameter = diameter
    group.addProperty("App::PropertyLength", "LateralMargin", "WaxMold")
    group.LateralMargin = margin
    group.addProperty("App::PropertyLength", "EngagementLength", "WaxMold")
    group.EngagementLength = engagement
    group.addProperty("App::PropertyLength", "GuideLength", "WaxMold")
    group.GuideLength = guide_length
    group.addProperty("App::PropertyVector", "GuideAxis", "WaxMold")
    group.GuideAxis = axis
    guide_spacing = (u_max - u_min) + diameter + 2.0 * margin
    group.addProperty("App::PropertyLength", "GuideCenterlineSpacing", "WaxMold")
    group.GuideCenterlineSpacing = guide_spacing
    group.addProperty("App::PropertyString", "GuideStatus", "WaxMold")
    group.GuideStatus = ("Conceptual solid guide-rod envelopes only; mating bores, "
                         "bushings, supports and fasteners are not generated.")

    rods = []
    for index, u_position in enumerate(
            (u_min - radius - margin, u_max + radius + margin), 1):
        base = (lateral_u * u_position + lateral_v * v_mid +
                axis * start_axis)
        rod_shape = Part.makeCylinder(radius, guide_length, base, axis)
        if rod_shape.isNull() or not rod_shape.isValid() or not rod_shape.Solids:
            doc.removeObject(group.Name)
            raise RuntimeError("Could not create valid slider guide rod {}.".format(index))
        separation = float(shape.distToShape(rod_shape)[0])
        if separation + 1e-7 < margin:
            doc.removeObject(group.Name)
            raise RuntimeError("Guide rod {} violates the requested lateral margin.".format(index))
        rod = doc.addObject("Part::Feature", "WaxMoldSliderGuideRod")
        rod.Label = "Slider guide rod {}".format(index)
        rod.Shape = rod_shape
        rod.ViewObject.ShapeColor = (0.35, 0.55, 0.78)
        rod.addProperty("App::PropertyLink", "CoreInsert", "WaxMold")
        rod.CoreInsert = core_obj
        rod.addProperty("App::PropertyLink", "GuideLayout", "WaxMold")
        rod.GuideLayout = group
        rod.addProperty("App::PropertyString", "ComponentRole", "WaxMold")
        rod.ComponentRole = "guide-rod"
        rod.addProperty("App::PropertyLength", "GuideDiameter", "WaxMold")
        rod.GuideDiameter = diameter
        rod.addProperty("App::PropertyVector", "GuideAxis", "WaxMold")
        rod.GuideAxis = axis
        rod.addProperty("App::PropertyVector", "CenterlinePoint", "WaxMold")
        rod.CenterlinePoint = base
        rod.addProperty("App::PropertyLength", "GuideLength", "WaxMold")
        rod.GuideLength = guide_length
        rod.addProperty("App::PropertyLength", "CoreSeparation", "WaxMold")
        rod.CoreSeparation = separation
        group.addObject(rod)
        rods.append(rod)

    doc.recompute()
    return group, rods



def create_slider_rear_retainer_plate(doc, guide_group, thickness=10.0,
                                      side_margin=5.0, vertical_margin=5.0):
    """Create a rear cross-plate joining the two guide-rod end planes.

    The plate is a conceptual layout solid. It is not a rated pressure plate,
    and its thickness/margins must be engineered for the actual mold loads.
    """
    if guide_group is None or not hasattr(guide_group, "GuideAxis"):
        raise ValueError("Select a WaxMold slider guide-rod layout group.")
    core_obj = getattr(guide_group, "CoreInsert", None)
    if core_obj is None or not hasattr(core_obj, "Shape"):
        raise ValueError("Guide layout has no linked core insert.")
    thickness = float(thickness)
    side_margin = float(side_margin)
    vertical_margin = float(vertical_margin)
    if thickness <= 0 or side_margin <= 0 or vertical_margin <= 0:
        raise ValueError("Plate thickness and both margins must be positive.")
    shape = core_obj.Shape
    if shape.isNull() or not shape.isValid() or not shape.Vertexes:
        raise ValueError("Linked core must contain a valid solid with vertices.")

    axis = normalized(guide_group.GuideAxis)
    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0),
                     App.Vector(0, 0, 1)),
                    key=lambda item: abs(item.dot(axis)))
    lateral_u = axis.cross(reference)
    lateral_u.normalize()
    lateral_v = axis.cross(lateral_u)
    lateral_v.normalize()

    points = [vertex.Point for vertex in shape.Vertexes]
    u_values = [point.dot(lateral_u) for point in points]
    v_values = [point.dot(lateral_v) for point in points]
    a_values = [point.dot(axis) for point in points]
    radius = 0.5 * float(guide_group.GuideDiameter.Value)
    rod_offset = radius + float(guide_group.LateralMargin.Value)
    u_min, u_max = min(u_values), max(u_values)
    v_min, v_max = min(v_values), max(v_values)
    rear_axis = min(a_values) - float(guide_group.EngagementLength.Value) - thickness

    u0 = u_min - rod_offset - side_margin
    u1 = u_max + rod_offset + side_margin
    v0 = v_min - vertical_margin
    v1 = v_max + vertical_margin
    corners = [
        lateral_u * u0 + lateral_v * v0 + axis * rear_axis,
        lateral_u * u1 + lateral_v * v0 + axis * rear_axis,
        lateral_u * u1 + lateral_v * v1 + axis * rear_axis,
        lateral_u * u0 + lateral_v * v1 + axis * rear_axis,
    ]
    wire = Part.makePolygon(corners + [corners[0]])
    face = Part.Face(Part.Wire(wire.Edges))
    plate_shape = face.extrude(axis * thickness)
    if plate_shape.isNull() or not plate_shape.isValid() or len(plate_shape.Solids) != 1:
        raise RuntimeError("Rear retainer plate did not produce one valid solid.")

    plate = doc.addObject("Part::Feature", "WaxMoldSliderRearRetainer")
    plate.Label = "Slider rear retainer plate — {}".format(core_obj.Label)
    plate.Shape = plate_shape
    plate.ViewObject.ShapeColor = (0.68, 0.70, 0.74)
    plate.addProperty("App::PropertyLink", "GuideLayout", "WaxMold")
    plate.GuideLayout = guide_group
    plate.addProperty("App::PropertyLink", "CoreInsert", "WaxMold")
    plate.CoreInsert = core_obj
    plate.addProperty("App::PropertyLength", "PlateThickness", "WaxMold")
    plate.PlateThickness = thickness
    plate.addProperty("App::PropertyLength", "SideMargin", "WaxMold")
    plate.SideMargin = side_margin
    plate.addProperty("App::PropertyLength", "VerticalMargin", "WaxMold")
    plate.VerticalMargin = vertical_margin
    plate.addProperty("App::PropertyLength", "PlateWidth", "WaxMold")
    plate.PlateWidth = u1 - u0
    plate.addProperty("App::PropertyLength", "PlateHeight", "WaxMold")
    plate.PlateHeight = v1 - v0
    plate.addProperty("App::PropertyString", "DesignStatus", "WaxMold")
    plate.DesignStatus = ("Conceptual rear cross-plate; no stress, deflection, "
                          "bolt pattern, or mold-load verification.")
    doc.recompute()
    return plate


def create_slider_carriage_plate(doc, guide_group, plate_thickness=12.0,
                                 bore_clearance=0.1, side_margin=5.0,
                                 vertical_margin=5.0, axial_offset=0.0):
    """Create a conceptual two-bore carriage cross-plate around guide rods."""
    if guide_group is None or not hasattr(guide_group, "GuideAxis"):
        raise ValueError("Select a WaxMold slider guide-rod layout group.")
    core_obj = getattr(guide_group, "CoreInsert", None)
    if core_obj is None or not hasattr(core_obj, "Shape"):
        raise ValueError("Guide layout has no linked core insert.")
    thickness, clearance = float(plate_thickness), float(bore_clearance)
    side, vertical, offset = float(side_margin), float(vertical_margin), float(axial_offset)
    if thickness <= 0 or clearance < 0 or side <= 0 or vertical <= 0 or offset < 0:
        raise ValueError("Thickness and margins must be positive; clearances and offset cannot be negative.")
    shape = core_obj.Shape
    if shape.isNull() or not shape.isValid() or not shape.Solids or not shape.Vertexes:
        raise ValueError("Linked core must be a valid solid with vertices.")

    axis = normalized(guide_group.GuideAxis)
    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)),
                    key=lambda item: abs(item.dot(axis)))
    u_axis = axis.cross(reference)
    u_axis.normalize()
    v_axis = axis.cross(u_axis)
    v_axis.normalize()
    points = [vertex.Point for vertex in shape.Vertexes]
    u_values = [point.dot(u_axis) for point in points]
    v_values = [point.dot(v_axis) for point in points]
    a_values = [point.dot(axis) for point in points]
    u_min, u_max = min(u_values), max(u_values)
    v_min, v_max = min(v_values), max(v_values)
    v_mid = 0.5 * (v_min + v_max)
    rod_radius = 0.5 * float(guide_group.GuideDiameter.Value)
    rod_offset = rod_radius + float(guide_group.LateralMargin.Value)
    centres = (u_min - rod_offset, u_max + rod_offset)
    bore_radius = rod_radius + clearance
    u0, u1 = centres[0] - bore_radius - side, centres[1] + bore_radius + side
    v0, v1 = v_min - vertical, v_max + vertical
    axial_start = max(a_values) + offset
    corners = [u_axis*u0 + v_axis*v0 + axis*axial_start,
               u_axis*u1 + v_axis*v0 + axis*axial_start,
               u_axis*u1 + v_axis*v1 + axis*axial_start,
               u_axis*u0 + v_axis*v1 + axis*axial_start]
    wire = Part.makePolygon(corners + [corners[0]])
    result = Part.Face(Part.Wire(wire.Edges)).extrude(axis * thickness)
    for centre in centres:
        base = u_axis*centre + v_axis*v_mid + axis*(axial_start - 1e-3)
        bore = Part.makeCylinder(bore_radius, thickness + 2e-3, base, axis)
        result = result.cut(bore)
    result = result.removeSplitter()
    if result.isNull() or not result.isValid() or len(result.Solids) != 1:
        raise RuntimeError("Slider carriage plate did not produce one valid solid.")

    obj = doc.addObject("Part::Feature", "WaxMoldSliderCarriage")
    obj.Label = "Slider carriage plate — {}".format(core_obj.Label)
    obj.Shape = result
    obj.ViewObject.ShapeColor = (0.58, 0.68, 0.78)
    obj.addProperty("App::PropertyString", "ComponentRole", "WaxMold")
    obj.ComponentRole = "slider-carriage"
    obj.addProperty("App::PropertyLength", "GuideBoreRadialClearance", "WaxMold")
    obj.GuideBoreRadialClearance = clearance
    for prop, typ, value in (
        ("GuideLayout", "App::PropertyLink", guide_group),
        ("CoreInsert", "App::PropertyLink", core_obj),
        ("PlateThickness", "App::PropertyLength", thickness),
        ("BoreClearance", "App::PropertyLength", clearance),
        ("BoreDiameter", "App::PropertyLength", 2.0*bore_radius),
        ("SideMargin", "App::PropertyLength", side),
        ("VerticalMargin", "App::PropertyLength", vertical),
        ("AxialOffset", "App::PropertyLength", offset),
        ("GuideBoreCount", "App::PropertyInteger", 2),
        ("DesignStatus", "App::PropertyString",
         "Conceptual perforated carriage; no core fasteners, bushings or structural verification."),
    ):
        obj.addProperty(typ, prop, "WaxMold")
        setattr(obj, prop, value)
    doc.recompute()
    return obj


def create_slider_guide_bushings(doc, carriage_obj, inner_radial_clearance=0.05,
                                 outer_radial_clearance=0.05, axial_extension=0.0):
    """Create two conceptual plain bushings fitted into the carriage guide bores.

    Clearances are radial. The bushing outer diameter is smaller than the
    carriage bore by twice outer_radial_clearance; the inner diameter is
    larger than the guide rod by twice inner_radial_clearance.
    """
    if carriage_obj is None or not hasattr(carriage_obj, "GuideLayout"):
        raise ValueError("Select a WaxMold slider carriage plate.")
    layout = carriage_obj.GuideLayout
    core_obj = getattr(layout, "CoreInsert", None)
    if layout is None or core_obj is None:
        raise ValueError("Carriage plate has no valid guide layout/core links.")
    inner_clearance = float(inner_radial_clearance)
    outer_clearance = float(outer_radial_clearance)
    extension = float(axial_extension)
    if inner_clearance < 0 or outer_clearance < 0 or extension < 0:
        raise ValueError("Radial clearances and axial extension cannot be negative.")
    if not carriage_obj.Shape.isValid() or not carriage_obj.Shape.Solids:
        raise ValueError("Carriage plate must be a valid solid.")
    rod_radius = 0.5 * float(layout.GuideDiameter.Value)
    bore_radius = 0.5 * float(carriage_obj.BoreDiameter.Value)
    inner_radius = rod_radius + inner_clearance
    outer_radius = bore_radius - outer_clearance
    if outer_radius <= inner_radius:
        raise ValueError("Bushing wall thickness is zero or negative; revise bore and clearance values.")

    axis = normalized(layout.GuideAxis)
    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)),
                    key=lambda item: abs(item.dot(axis)))
    u_axis = axis.cross(reference)
    u_axis.normalize()
    v_axis = axis.cross(u_axis)
    v_axis.normalize()
    points = [vertex.Point for vertex in core_obj.Shape.Vertexes]
    if not points:
        raise ValueError("Linked core has no vertices.")
    u_values = [point.dot(u_axis) for point in points]
    v_values = [point.dot(v_axis) for point in points]
    a_values = [point.dot(axis) for point in points]
    u_min, u_max = min(u_values), max(u_values)
    v_mid = 0.5 * (min(v_values) + max(v_values))
    rod_offset = rod_radius + float(layout.LateralMargin.Value)
    centres = (u_min - rod_offset, u_max + rod_offset)
    axial_start = max(a_values) + float(carriage_obj.AxialOffset.Value) - extension
    length = float(carriage_obj.PlateThickness.Value) + 2.0 * extension

    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderBushingSet")
    group.Label = "Slider guide bushings — {}".format(core_obj.Label)
    for prop, typ, value in (
        ("CarriagePlate", "App::PropertyLink", carriage_obj),
        ("GuideLayout", "App::PropertyLink", layout),
        ("InnerRadialClearance", "App::PropertyLength", inner_clearance),
        ("OuterRadialClearance", "App::PropertyLength", outer_clearance),
        ("BushingInnerDiameter", "App::PropertyLength", 2.0 * inner_radius),
        ("BushingOuterDiameter", "App::PropertyLength", 2.0 * outer_radius),
        ("BushingLength", "App::PropertyLength", length),
        ("AxialExtension", "App::PropertyLength", extension),
        ("DesignStatus", "App::PropertyString",
         "Conceptual plain bushings only; material, lubrication, retention, wear and fit standards are not specified."),
    ):
        group.addProperty(typ, prop, "WaxMold")
        setattr(group, prop, value)

    bushings = []
    for index, centre in enumerate(centres, 1):
        base = u_axis * centre + v_axis * v_mid + axis * axial_start
        outer = Part.makeCylinder(outer_radius, length, base, axis)
        inner = Part.makeCylinder(inner_radius, length + 2e-3,
                                  base - axis * 1e-3, axis)
        ring = outer.cut(inner).removeSplitter()
        if ring.isNull() or not ring.isValid() or len(ring.Solids) != 1:
            doc.removeObject(group.Name)
            raise RuntimeError("Could not create valid guide bushing {}.".format(index))
        obj = doc.addObject("Part::Feature", "WaxMoldSliderGuideBushing")
        obj.Label = "Slider guide bushing {}".format(index)
        obj.Shape = ring
        obj.ViewObject.ShapeColor = (0.78, 0.62, 0.32)
        obj.addProperty("App::PropertyLink", "CarriagePlate", "WaxMold")
        obj.CarriagePlate = carriage_obj
        obj.addProperty("App::PropertyString", "ComponentRole", "WaxMold")
        obj.ComponentRole = "guide-bushing"
        obj.addProperty("App::PropertyLength", "InnerRadialClearance", "WaxMold")
        obj.InnerRadialClearance = inner_clearance
        obj.addProperty("App::PropertyLength", "OuterRadialClearance", "WaxMold")
        obj.OuterRadialClearance = outer_clearance
        obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold")
        obj.GuideLayout = layout
        obj.addProperty("App::PropertyLength", "InnerDiameter", "WaxMold")
        obj.InnerDiameter = 2.0 * inner_radius
        obj.addProperty("App::PropertyLength", "OuterDiameter", "WaxMold")
        obj.OuterDiameter = 2.0 * outer_radius
        obj.addProperty("App::PropertyLength", "Length", "WaxMold")
        obj.Length = length
        group.addObject(obj)
        bushings.append(obj)
    doc.recompute()
    return group, bushings


def create_slider_guide_assembly(doc, core_obj, guide_diameter=6.0,
                                lateral_margin=2.0, engagement_length=15.0,
                                carriage_thickness=12.0, bore_clearance=0.1,
                                carriage_side_margin=5.0,
                                carriage_vertical_margin=5.0,
                                carriage_axial_offset=0.0,
                                bushing_inner_clearance=0.05,
                                bushing_outer_clearance=0.05,
                                bushing_extension=0.0,
                                retainer_thickness=10.0,
                                retainer_side_margin=5.0,
                                retainer_vertical_margin=5.0):
    """Build a linked conceptual slider guide assembly in one operation.

    The assembly contains two guide-rod envelopes, a perforated carriage,
    two plain bushings and a rear retainer plate. Geometry is a packaging
    layout only: it is not a rated mechanism or proof of continuous motion.
    All created objects are rolled back if any sub-operation fails.
    """
    if doc is None or core_obj is None or not hasattr(core_obj, "Shape"):
        raise ValueError("A document and generated slider insert are required.")
    if core_obj not in doc.Objects:
        raise ValueError("Slider insert must belong to the target document.")
    if core_obj.Shape.isNull() or not core_obj.Shape.isValid() or not core_obj.Shape.Solids:
        raise ValueError("Slider insert must contain valid solid geometry.")
    dimensions = (guide_diameter, lateral_margin, engagement_length,
                  carriage_thickness, bore_clearance, carriage_side_margin,
                  carriage_vertical_margin, carriage_axial_offset,
                  bushing_inner_clearance, bushing_outer_clearance,
                  bushing_extension, retainer_thickness,
                  retainer_side_margin, retainer_vertical_margin)
    values = [float(value) for value in dimensions]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("All guide assembly dimensions must be finite.")
    if any(value <= 0.0 for value in (values[0], values[1], values[2],
                                      values[3], values[5], values[6],
                                      values[11], values[12], values[13])):
        raise ValueError("Guide diameter, margins, engagement and plate dimensions must be positive.")
    if any(value < 0.0 for value in (values[4], values[7], values[8],
                                     values[9], values[10])):
        raise ValueError("Clearances and carriage offset cannot be negative.")
    before = set(obj.Name for obj in doc.Objects)
    assembly = None
    try:
        guide_group, rods = create_slider_guide_rods(
            doc, core_obj, values[0], values[1], values[2])
        carriage = create_slider_carriage_plate(
            doc, guide_group, values[3], values[4], values[5],
            values[6], values[7])
        bushing_group, bushings = create_slider_guide_bushings(
            doc, carriage, values[8], values[9], values[10])
        retainer = create_slider_rear_retainer_plate(
            doc, guide_group, values[11], values[12], values[13])
        alignment_report = analyze_slider_guide_alignment(doc, guide_group)
        bushing_fit_report = analyze_slider_guide_bushing_fit(
            doc, carriage, bushing_group)
        moving_group = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderMovingAssembly")
        moving_group.Label = "Slider moving assembly — {}".format(core_obj.Label)
        moving_group.addProperty("App::PropertyLink", "CoreInsert", "WaxMold")
        moving_group.CoreInsert = core_obj
        moving_group.addProperty("App::PropertyString", "MotionRole", "WaxMold")
        moving_group.MotionRole = "moving-core-carriage-bushings"
        for child in (core_obj, carriage, bushing_group):
            moving_group.addObject(child)
        fixed_group = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderFixedFrame")
        fixed_group.Label = "Slider fixed guide frame — {}".format(core_obj.Label)
        fixed_group.addProperty("App::PropertyLink", "CoreInsert", "WaxMold")
        fixed_group.CoreInsert = core_obj
        fixed_group.addProperty("App::PropertyString", "MotionRole", "WaxMold")
        fixed_group.MotionRole = "fixed-guide-rods-and-rear-retainer"
        for child in tuple(rods) + (retainer,):
            fixed_group.addObject(child)
        motion_report = analyze_slider_assembly_motion(
            doc, moving_group, fixed_group, sample_count=24,
            required_clearance=0.0, check_fixed_fixed=True)
        assembly = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderGuideAssembly")
        assembly.Label = "Slider guide assembly — {}".format(core_obj.Label)
        for prop, typ, value in (
            ("CoreInsert", "App::PropertyLink", core_obj),
            ("GuideLayout", "App::PropertyLink", guide_group),
            ("CarriagePlate", "App::PropertyLink", carriage),
            ("BushingSet", "App::PropertyLink", bushing_group),
            ("RearRetainer", "App::PropertyLink", retainer),
            ("GuideAlignmentReport", "App::PropertyLink", alignment_report),
            ("BushingFitReport", "App::PropertyLink", bushing_fit_report),
            ("MovingAssembly", "App::PropertyLink", moving_group),
            ("FixedFrame", "App::PropertyLink", fixed_group),
            ("MotionAnalysisReport", "App::PropertyLink", motion_report),
            ("MotionAnalysisStatus", "App::PropertyString", motion_report.AnalysisStatus),
            ("BushingFitStatus", "App::PropertyString", bushing_fit_report.AnalysisStatus),
            ("GuideAlignmentStatus", "App::PropertyString", alignment_report.AnalysisStatus),
            ("GuideRodCount", "App::PropertyInteger", len(rods)),
            ("BushingCount", "App::PropertyInteger", len(bushings)),
            ("AssemblyStatus", "App::PropertyString",
             "Conceptual geometry assembled; no load rating, fit certification, lubrication, fastener design or full-stroke clearance proof."),
        ):
            assembly.addProperty(typ, prop, "WaxMold")
            setattr(assembly, prop, value)
        for child in (guide_group, carriage, bushing_group, retainer,
                      alignment_report, bushing_fit_report, moving_group,
                      fixed_group, motion_report):
            assembly.addObject(child)
        integrity_report = analyze_slider_guide_assembly_integrity(doc, assembly)
        assembly.addProperty("App::PropertyLink", "IntegrityReport", "WaxMold")
        assembly.IntegrityReport = integrity_report
        assembly.addProperty("App::PropertyString", "IntegrityStatus", "WaxMold")
        assembly.IntegrityStatus = integrity_report.AnalysisStatus
        doc.recompute()
        return assembly, {"guide_layout": guide_group, "guide_rods": rods,
                          "carriage": carriage, "bushing_set": bushing_group,
                          "bushings": bushings, "rear_retainer": retainer,
                          "alignment_report": alignment_report,
                          "bushing_fit_report": bushing_fit_report,
                          "moving_group": moving_group, "fixed_group": fixed_group,
                          "motion_report": motion_report,
                          "integrity_report": integrity_report}
    except Exception:
        for obj in list(doc.Objects):
            if obj.Name not in before:
                try:
                    doc.removeObject(obj.Name)
                except Exception:
                    pass
        doc.recompute()
        raise



def analyze_slider_guide_assembly_integrity(doc, assembly_obj):
    """Audit slider links, solid geometry and known mechanical interfaces.

    The audit distinguishes valid CAD packaging from a mechanically complete
    design. Group membership does not prove fastening, support or retention.
    """
    if doc is None or assembly_obj is None:
        raise ValueError("A document and generated slider guide assembly are required.")
    required = ("CoreInsert", "GuideLayout", "CarriagePlate", "BushingSet",
                "RearRetainer", "MovingAssembly", "FixedFrame",
                "GuideAlignmentReport", "BushingFitReport", "MotionAnalysisReport")
    missing = [name for name in required if getattr(assembly_obj, name, None) is None]
    if missing:
        raise ValueError("Slider assembly is missing required links: {}".format(", ".join(missing)))
    core, guide = assembly_obj.CoreInsert, assembly_obj.GuideLayout
    carriage, bushing_set = assembly_obj.CarriagePlate, assembly_obj.BushingSet
    retainer = assembly_obj.RearRetainer
    moving, fixed = assembly_obj.MovingAssembly, assembly_obj.FixedFrame
    rods = [obj for obj in getattr(guide, "Group", []) if getattr(obj, "ComponentRole", "") == "guide-rod"]
    bushings = [obj for obj in getattr(bushing_set, "Group", []) if getattr(obj, "ComponentRole", "") == "guide-bushing"]
    checks, errors, unresolved = [], [], []
    def geometry_check(label, obj):
        if obj is None or not hasattr(obj, "Shape"):
            errors.append("{}: missing shape-bearing object".format(label)); return
        shape = obj.Shape
        if shape.isNull() or not shape.isValid() or not shape.Solids:
            errors.append("{}: null, invalid or non-solid B-rep".format(label)); return
        checks.append("{}: valid B-rep, {} solid(s)".format(label, len(shape.Solids)))
    for label, obj in (("core insert", core), ("carriage plate", carriage), ("rear retainer", retainer)):
        geometry_check(label, obj)
    if len(rods) != 2: errors.append("Expected two guide rods; found {}".format(len(rods)))
    if len(bushings) != 2: errors.append("Expected two guide bushings; found {}".format(len(bushings)))
    for index, obj in enumerate(rods, 1):
        geometry_check("guide rod {}".format(index), obj)
        if getattr(obj, "CoreInsert", None) != core or getattr(obj, "GuideLayout", None) != guide:
            errors.append("Guide rod {} has inconsistent source/layout links".format(index))
    for index, obj in enumerate(bushings, 1):
        geometry_check("guide bushing {}".format(index), obj)
        if getattr(obj, "CarriagePlate", None) != carriage or getattr(obj, "GuideLayout", None) != guide:
            errors.append("Guide bushing {} has inconsistent carriage/layout links".format(index))
    if getattr(guide, "CoreInsert", None) != core: errors.append("Guide layout does not reference assembly core")
    if getattr(carriage, "CoreInsert", None) != core or getattr(carriage, "GuideLayout", None) != guide:
        errors.append("Carriage source/layout links are inconsistent")
    if getattr(bushing_set, "CarriagePlate", None) != carriage: errors.append("Bushing set does not reference carriage")
    if getattr(retainer, "CoreInsert", None) != core or getattr(retainer, "GuideLayout", None) != guide:
        errors.append("Rear retainer source/layout links are inconsistent")
    moving_shapes, fixed_shapes = _flatten_group_shapes(moving), _flatten_group_shapes(fixed)
    moving_names, fixed_names = {o.Name for o in moving_shapes}, {o.Name for o in fixed_shapes}
    expected_moving = {core.Name, carriage.Name} | {o.Name for o in bushings}
    expected_fixed = {o.Name for o in rods} | {retainer.Name}
    if not expected_moving.issubset(moving_names): errors.append("Moving group misses core/carriage/bushing solids")
    if not expected_fixed.issubset(fixed_names): errors.append("Fixed group misses guide rods/retainer solids")
    if moving_names.intersection(fixed_names): errors.append("A solid is assigned to both moving and fixed groups")
    checks.append("Moving group: {} leaf solids; fixed group: {} leaf solids".format(len(moving_shapes), len(fixed_shapes)))
    for label, report, expected in (
        ("guide alignment", assembly_obj.GuideAlignmentReport, "aligned-within-configured-tolerances"),
        ("bushing fit", assembly_obj.BushingFitReport, "fit-within-configured-tolerances")):
        status = getattr(report, "AnalysisStatus", "")
        if status != expected: errors.append("{} report status is {}".format(label, status or "missing"))
        else: checks.append("{} report: {}".format(label, status))
    motion_status = getattr(assembly_obj.MotionAnalysisReport, "AnalysisStatus", "")
    if motion_status != "clear-over-linear-swept-path":
        unresolved.append("Full-stroke motion report is {}; review required".format(motion_status or "missing"))
    else: checks.append("Full-stroke motion: clear-over-linear-swept-path")
    if getattr(carriage, "CoreAttachment", None) is None:
        unresolved.append("Core insert-to-carriage attachment is not designed or modeled")
    if not any(getattr(obj, "MountingInterface", None) is not None for obj in rods):
        unresolved.append("Guide-rod end supports and positive frame attachment are not modeled")
    if not any(getattr(obj, "AxialRetention", None) is not None for obj in bushings):
        unresolved.append("Bushing axial retention is not modeled")
    if getattr(retainer, "FastenerPattern", None) is None:
        unresolved.append("Rear retainer fastening pattern is not designed or modeled")
    status = ("invalid-assembly-links-or-geometry" if errors else
              "geometry-links-valid-mechanical-design-incomplete" if unresolved else
              "geometry-and-interface-audit-passed-with-limitations")
    report = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderIntegrityAudit")
    report.Label = "Slider assembly integrity audit — {}".format(assembly_obj.Label)
    for prop, typ, value in (
        ("Assembly", "App::PropertyLink", assembly_obj),
        ("AnalysisStatus", "App::PropertyString", status),
        ("GeometryCheckCount", "App::PropertyInteger", len(checks)),
        ("GeometryErrorCount", "App::PropertyInteger", len(errors)),
        ("UnresolvedInterfaceCount", "App::PropertyInteger", len(unresolved)),
        ("GuideRodCount", "App::PropertyInteger", len(rods)),
        ("BushingCount", "App::PropertyInteger", len(bushings)),
        ("MovingSolidCount", "App::PropertyInteger", len(moving_shapes)),
        ("FixedSolidCount", "App::PropertyInteger", len(fixed_shapes)),
        ("GeometryChecks", "App::PropertyStringList", checks),
        ("GeometryErrors", "App::PropertyStringList", errors),
        ("UnresolvedInterfaces", "App::PropertyStringList", unresolved),
        ("AuditLimitation", "App::PropertyString",
         "CAD link/shape audit only; no proof of attachment strength, fatigue, thermal fit, lubrication or machine safety."),
    ):
        report.addProperty(typ, prop, "WaxMold"); setattr(report, prop, value)
    doc.recompute()
    return report

def create_slider_stop_collars(doc, guide_group, collar_width=8.0,
                               radial_wall=3.0, rod_clearance=0.05,
                               axial_position=0.0):
    """Create a pair of adjustable annular stop-collar layout solids on guide rods.

    axial_position is measured from the maximum core projection plus the
    configured core travel, along the guide axis. Collars are not clamped:
    set-screw geometry, split-clamp design and load capacity are not included.
    """
    if guide_group is None or not hasattr(guide_group, "GuideAxis"):
        raise ValueError("Select a WaxMold slider guide-rod layout group.")
    core_obj = getattr(guide_group, "CoreInsert", None)
    if core_obj is None or not hasattr(core_obj, "Shape"):
        raise ValueError("Guide layout has no linked core insert.")
    width, wall, clearance, offset = map(
        float, (collar_width, radial_wall, rod_clearance, axial_position))
    if width <= 0 or wall <= 0 or clearance < 0 or offset < 0:
        raise ValueError("Collar width and wall must be positive; clearance and position cannot be negative.")
    if not core_obj.Shape.isValid() or not core_obj.Shape.Solids or not core_obj.Shape.Vertexes:
        raise ValueError("Linked core must be a valid solid.")
    rod_radius = 0.5 * float(guide_group.GuideDiameter.Value)
    inner_radius = rod_radius + clearance
    outer_radius = inner_radius + wall
    axis = normalized(guide_group.GuideAxis)
    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)),
                    key=lambda item: abs(item.dot(axis)))
    u_axis = axis.cross(reference)
    u_axis.normalize()
    v_axis = axis.cross(u_axis)
    v_axis.normalize()
    points = [vertex.Point for vertex in core_obj.Shape.Vertexes]
    u_values = [point.dot(u_axis) for point in points]
    v_values = [point.dot(v_axis) for point in points]
    a_values = [point.dot(axis) for point in points]
    centres = (min(u_values) - rod_radius - float(guide_group.LateralMargin.Value),
               max(u_values) + rod_radius + float(guide_group.LateralMargin.Value))
    base_axis = max(a_values) + float(core_obj.Travel.Value) + offset
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderStopCollars")
    group.Label = "Slider adjustable stop collars — {}".format(core_obj.Label)
    for prop, typ, value in (
        ("GuideLayout", "App::PropertyLink", guide_group),
        ("CoreInsert", "App::PropertyLink", core_obj),
        ("CollarWidth", "App::PropertyLength", width),
        ("RadialWall", "App::PropertyLength", wall),
        ("RodClearance", "App::PropertyLength", clearance),
        ("InnerDiameter", "App::PropertyLength", 2.0 * inner_radius),
        ("OuterDiameter", "App::PropertyLength", 2.0 * outer_radius),
        ("AxialPositionAfterStroke", "App::PropertyLength", offset),
        ("DesignStatus", "App::PropertyString",
         "Adjustable stop-collar layout only; no clamp/set-screw, retention or impact-load validation."),
    ):
        group.addProperty(typ, prop, "WaxMold")
        setattr(group, prop, value)
    collars = []
    for index, u_centre in enumerate(centres, 1):
        base = u_axis*u_centre + v_axis*(0.5*(min(v_values)+max(v_values))) + axis*base_axis
        outer = Part.makeCylinder(outer_radius, width, base, axis)
        inner = Part.makeCylinder(inner_radius, width + 2e-3, base-axis*1e-3, axis)
        ring = outer.cut(inner).removeSplitter()
        if ring.isNull() or not ring.isValid() or len(ring.Solids) != 1:
            doc.removeObject(group.Name)
            raise RuntimeError("Could not create valid stop collar {}.".format(index))
        obj = doc.addObject("Part::Feature", "WaxMoldSliderStopCollar")
        obj.Label = "Slider stop collar {}".format(index)
        obj.Shape = ring
        obj.ViewObject.ShapeColor = (0.78, 0.42, 0.28)
        obj.addProperty("App::PropertyLink", "StopCollarSet", "WaxMold")
        obj.StopCollarSet = group
        obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold")
        obj.GuideLayout = guide_group
        obj.addProperty("App::PropertyString", "ComponentRole", "WaxMold")
        obj.ComponentRole = "stop-collar"
        obj.addProperty("App::PropertyLength", "RodRadialClearance", "WaxMold")
        obj.RodRadialClearance = clearance
        obj.addProperty("App::PropertyLength", "CollarWidth", "WaxMold")
        obj.CollarWidth = width
        obj.addProperty("App::PropertyLength", "InnerDiameter", "WaxMold")
        obj.InnerDiameter = 2.0*inner_radius
        group.addObject(obj)
        collars.append(obj)
    doc.recompute()
    return group, collars


def create_split_slider_stop_collars(doc, guide_group, collar_width=8.0,
                                     radial_wall=3.0, rod_clearance=0.05,
                                     axial_position=0.0, slit_width=1.0,
                                     lug_thickness=6.0, lug_projection=8.0,
                                     bolt_diameter=4.0, bolt_clearance=0.2):
    """Create split-clamp stop collars with paired ears and a modeled clamp bolt.

    Geometry is a concept only: threads, preload, material strength, fatigue,
    tightening access and impact-load capacity are not calculated.
    """
    if guide_group is None or not hasattr(guide_group, "GuideAxis"):
        raise ValueError("Select a WaxMold slider guide-rod layout group.")
    core_obj = getattr(guide_group, "CoreInsert", None)
    if core_obj is None or not hasattr(core_obj, "Shape"):
        raise ValueError("Guide layout has no linked core insert.")
    width, wall, clearance, offset, slit, lug, projection, bolt, bolt_gap = map(
        float, (collar_width, radial_wall, rod_clearance, axial_position,
                slit_width, lug_thickness, lug_projection, bolt_diameter,
                bolt_clearance))
    if min(width, wall, lug, projection, bolt) <= 0 or min(clearance, offset, bolt_gap) < 0 or slit <= 0:
        raise ValueError("Positive dimensions are required; clearances and offset cannot be negative.")
    if slit >= 2.0 * lug or bolt + 2.0 * bolt_gap >= lug:
        raise ValueError("Slit or bolt clearance is too large for the clamp-lug dimensions.")
    shape = core_obj.Shape
    if shape.isNull() or not shape.isValid() or not shape.Solids or not shape.Vertexes:
        raise ValueError("Linked core must be a valid solid.")
    rod_radius = 0.5 * float(guide_group.GuideDiameter.Value)
    inner_radius = rod_radius + clearance
    outer_radius = inner_radius + wall
    axis = normalized(guide_group.GuideAxis)
    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)),
                    key=lambda item: abs(item.dot(axis)))
    u_axis = axis.cross(reference)
    u_axis.normalize()
    v_axis = axis.cross(u_axis)
    v_axis.normalize()
    points = [vertex.Point for vertex in shape.Vertexes]
    us = [p.dot(u_axis) for p in points]
    vs = [p.dot(v_axis) for p in points]
    aa = [p.dot(axis) for p in points]
    v_mid = 0.5 * (min(vs) + max(vs))
    centres = (min(us) - rod_radius - float(guide_group.LateralMargin.Value),
               max(us) + rod_radius + float(guide_group.LateralMargin.Value))
    start_axis = max(aa) + float(core_obj.Travel.Value) + offset
    rotation = App.Rotation(u_axis, v_axis, axis, "ZXY")
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldSplitStopCollars")
    group.Label = "Split-clamp slider stop collars — {}".format(core_obj.Label)
    props = (
        ("GuideLayout", "App::PropertyLink", guide_group),
        ("CoreInsert", "App::PropertyLink", core_obj),
        ("CollarWidth", "App::PropertyLength", width),
        ("RadialWall", "App::PropertyLength", wall),
        ("RodClearance", "App::PropertyLength", clearance),
        ("SlitWidth", "App::PropertyLength", slit),
        ("LugThickness", "App::PropertyLength", lug),
        ("LugProjection", "App::PropertyLength", projection),
        ("ClampBoltDiameter", "App::PropertyLength", bolt),
        ("BoltClearance", "App::PropertyLength", bolt_gap),
        ("InnerDiameter", "App::PropertyLength", 2.0*inner_radius),
        ("OuterDiameter", "App::PropertyLength", 2.0*outer_radius),
        ("AxialPositionAfterStroke", "App::PropertyLength", offset),
        ("DesignStatus", "App::PropertyString",
         "Split-clamp layout with schematic bolt; no thread, preload, strength or impact validation."),
    )
    for prop, typ, value in props:
        group.addProperty(typ, prop, "WaxMold")
        setattr(group, prop, value)
    collars, bolts = [], []
    for index, u_centre in enumerate(centres, 1):
        centre = u_axis*u_centre + v_axis*v_mid + axis*start_axis
        ring_base = centre - axis*(width/2.0)
        ring = Part.makeCylinder(outer_radius, width, ring_base, axis).cut(
            Part.makeCylinder(inner_radius, width+2e-3, ring_base-axis*1e-3, axis))
        # Local X is radial-outward, local Y is tangential, local Z is the rod axis.
        slit_box = Part.makeBox(outer_radius + projection + 2.0, slit, width+2e-3,
                                App.Vector(0, -slit/2.0, -width/2.0-1e-3))
        lug_a = Part.makeBox(projection+1.0, lug, width,
                             App.Vector(outer_radius-0.5, -slit/2.0-lug, -width/2.0))
        lug_b = Part.makeBox(projection+1.0, lug, width,
                             App.Vector(outer_radius-0.5, slit/2.0, -width/2.0))
        local_parts = [ring, slit_box, lug_a, lug_b]
        transformed = []
        for part in local_parts:
            part = part.copy()
            part.transformShape(rotation.toMatrix(), True)
            part.translate(centre)
            transformed.append(part)
        body = transformed[0].fuse(transformed[2]).fuse(transformed[3])
        body = body.cut(transformed[1])
        hole_radius = 0.5*bolt + bolt_gap
        hole_start = centre + u_axis*(outer_radius+projection/2.0) - v_axis*(lug+slit/2.0+1.0)
        hole = Part.makeCylinder(hole_radius, 2.0*lug+slit+2.0, hole_start, v_axis)
        body = body.cut(hole).removeSplitter()
        if body.isNull() or not body.isValid() or len(body.Solids) != 1:
            doc.removeObject(group.Name)
            raise RuntimeError("Split stop collar {} did not produce one valid solid.".format(index))
        collar_obj = doc.addObject("Part::Feature", "WaxMoldSplitStopCollar")
        collar_obj.Label = "Split stop collar {}".format(index)
        collar_obj.Shape = body
        collar_obj.ViewObject.ShapeColor = (0.78, 0.42, 0.28)
        collar_obj.addProperty("App::PropertyLink", "StopCollarSet", "WaxMold")
        collar_obj.StopCollarSet = group
        collar_obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold")
        collar_obj.GuideLayout = guide_group
        collar_obj.addProperty("App::PropertyString", "ComponentRole", "WaxMold")
        collar_obj.ComponentRole = "split-stop-collar"
        collar_obj.addProperty("App::PropertyLength", "RodRadialClearance", "WaxMold")
        collar_obj.RodRadialClearance = clearance
        group.addObject(collar_obj)
        collars.append(collar_obj)

        # Schematic clamp fastener: shank, head and nut represented as coaxial cylinders.
        bolt_axis = v_axis
        bolt_centre = centre + u_axis*(outer_radius+projection/2.0)
        shaft_length = 2.0*lug + slit + 2.0
        shaft_start = bolt_centre - bolt_axis*(lug+slit/2.0+1.0)
        shaft = Part.makeCylinder(max(0.1, bolt*0.48), shaft_length, shaft_start, bolt_axis)
        head = Part.makeCylinder(bolt*0.9, bolt*0.6,
                                 shaft_start-bolt_axis*(bolt*0.6), bolt_axis)
        nut = Part.makeCylinder(bolt*0.85, bolt*0.65,
                                shaft_start+bolt_axis*(shaft_length), bolt_axis)
        fastener_shape = shaft.fuse(head).fuse(nut).removeSplitter()
        if fastener_shape.isNull() or not fastener_shape.isValid():
            doc.removeObject(group.Name)
            raise RuntimeError("Clamp fastener {} is invalid.".format(index))
        fastener = doc.addObject("Part::Feature", "WaxMoldStopClampBolt")
        fastener.Label = "Stop collar clamp fastener {}".format(index)
        fastener.Shape = fastener_shape
        fastener.ViewObject.ShapeColor = (0.72, 0.72, 0.76)
        fastener.addProperty("App::PropertyLink", "StopCollar", "WaxMold")
        fastener.StopCollar = collar_obj
        group.addObject(fastener)
        bolts.append(fastener)
    doc.recompute()
    return group, collars, bolts


def create_core_mount_carriage(doc, carriage_obj, bolt_diameter=5.0,
                               radial_clearance=0.2, edge_offset=3.0,
                               minimum_edge_distance=2.0):
    """Create a derivative carriage plate with a four-hole core-mount pattern.

    Hole centres are placed just outside the projected core bounding rectangle.
    This is a bolt-pattern preparation feature; it does not create or validate
    the mating core flange, bolts, threads, preload or structural capacity.
    """
    if carriage_obj is None or not hasattr(carriage_obj, "GuideLayout"):
        raise ValueError("Select a WaxMold slider carriage plate.")
    layout = carriage_obj.GuideLayout
    core_obj = getattr(layout, "CoreInsert", None) if layout else None
    if core_obj is None or not hasattr(core_obj, "Shape"):
        raise ValueError("Carriage has no linked guide layout and core.")
    diameter, clearance, offset, edge = map(
        float, (bolt_diameter, radial_clearance, edge_offset, minimum_edge_distance))
    if diameter <= 0 or clearance < 0 or offset <= 0 or edge <= 0:
        raise ValueError("Bolt diameter, pattern offset and edge distance must be positive; clearance cannot be negative.")
    plate_shape = carriage_obj.Shape
    core_shape = core_obj.Shape
    if (plate_shape.isNull() or not plate_shape.isValid() or len(plate_shape.Solids) != 1 or
            core_shape.isNull() or not core_shape.isValid() or not core_shape.Vertexes):
        raise ValueError("Carriage and linked core must be valid single-solid geometry.")
    axis = normalized(layout.GuideAxis)
    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)),
                    key=lambda item: abs(item.dot(axis)))
    u_axis = axis.cross(reference)
    u_axis.normalize()
    v_axis = axis.cross(u_axis)
    v_axis.normalize()
    core_points = [vertex.Point for vertex in core_shape.Vertexes]
    u_values = [point.dot(u_axis) for point in core_points]
    v_values = [point.dot(v_axis) for point in core_points]
    u_min, u_max = min(u_values), max(u_values)
    v_min, v_max = min(v_values), max(v_values)
    hole_radius = 0.5*diameter + clearance
    if offset < hole_radius + edge:
        raise ValueError("Pattern offset is too small for the requested hole radius and edge distance.")
    centres = [
        u_axis*u + v_axis*v + axis*(max(point.dot(axis) for point in core_points) +
            float(carriage_obj.BaseCarriage.AxialOffset.Value) +
            0.5*float(carriage_obj.BaseCarriage.PlateThickness.Value))
        for u, v in ((u_min-offset, v_min-offset), (u_min-offset, v_max+offset),
                     (u_max+offset, v_min-offset), (u_max+offset, v_max+offset))
    ]
    plate_vertices = [vertex.Point for vertex in plate_shape.Vertexes]
    pu = [point.dot(u_axis) for point in plate_vertices]
    pv = [point.dot(v_axis) for point in plate_vertices]
    if (min(u_values)-offset-hole_radius < min(pu)+edge-1e-7 or
            max(u_values)+offset+hole_radius > max(pu)-edge+1e-7 or
            min(v_values)-offset-hole_radius < min(pv)+edge-1e-7 or
            max(v_values)+offset+hole_radius > max(pv)-edge+1e-7):
        raise ValueError("Core-mount bolt pattern violates carriage plate edge distance; increase carriage margins.")
    rod_radius = 0.5*float(layout.GuideDiameter.Value)
    rod_offset = rod_radius + float(layout.LateralMargin.Value)
    guide_centres = (u_min-rod_offset, u_max+rod_offset)
    guide_v = 0.5*(v_min+v_max)
    for centre in centres:
        cu, cv = centre.dot(u_axis), centre.dot(v_axis)
        for gu in guide_centres:
            separation = ((cu-gu)**2 + (cv-guide_v)**2)**0.5
            if separation <= hole_radius + 0.5*float(carriage_obj.BoreDiameter.Value) + edge:
                raise ValueError("Core-mount bolt hole is too close to a guide-rod bore; revise the margins or pattern.")
    result = plate_shape.copy()
    for centre in centres:
        cutter = Part.makeCylinder(
            hole_radius, float(carriage_obj.PlateThickness.Value)+2e-3,
            centre-axis*(0.5*float(carriage_obj.PlateThickness.Value)+1e-3), axis)
        result = result.cut(cutter)
    result = result.removeSplitter()
    if result.isNull() or not result.isValid() or len(result.Solids) != 1:
        raise RuntimeError("Core-mount bolt pattern did not produce one valid carriage solid.")
    obj = doc.addObject("Part::Feature", "WaxMoldCoreMountCarriage")
    obj.Label = "Carriage plate with core-mount pattern — {}".format(core_obj.Label)
    obj.Shape = result
    obj.ViewObject.ShapeColor = (0.48, 0.64, 0.76)
    obj.addProperty("App::PropertyString", "ComponentRole", "WaxMold")
    obj.ComponentRole = "core-mount-carriage"
    for prop, typ, value in (
        ("BaseCarriage", "App::PropertyLink", carriage_obj),
        ("GuideLayout", "App::PropertyLink", layout),
        ("CoreInsert", "App::PropertyLink", core_obj),
        ("BoltDiameter", "App::PropertyLength", diameter),
        ("BoltHoleDiameter", "App::PropertyLength", 2.0*hole_radius),
        ("BoltHoleCount", "App::PropertyInteger", 4),
        ("PatternOffset", "App::PropertyLength", offset),
        ("MinimumEdgeDistance", "App::PropertyLength", edge),
        ("BoltHoleCenters", "App::PropertyVectorList", centres),
        ("DesignStatus", "App::PropertyString",
         "Four-hole core-mount pattern only; mating flange, fasteners and structural validation are not included."),
    ):
        obj.addProperty(typ, prop, "WaxMold")
        setattr(obj, prop, value)
    doc.recompute()
    return obj



def create_core_mount_flange(doc, mount_carriage_obj, flange_thickness=8.0,
                             aperture_clearance=0.5, outer_edge_margin=5.0,
                             minimum_web=3.0):
    """Create a matching frame flange that abuts the carriage plate.

    The flange is separate from the core. It reuses the carriage bolt pattern;
    strength, fastener preload and fit are not evaluated.
    """
    if mount_carriage_obj is None or not hasattr(mount_carriage_obj, "BoltHoleCenters"):
        raise ValueError("Select a WaxMold carriage with a core-mount bolt pattern.")
    base = getattr(mount_carriage_obj, "BaseCarriage", None)
    layout = getattr(mount_carriage_obj, "GuideLayout", None)
    core_obj = getattr(mount_carriage_obj, "CoreInsert", None)
    if base is None or layout is None or core_obj is None:
        raise ValueError("Core-mount carriage is missing source links.")
    thickness, aperture, edge, web = map(
        float, (flange_thickness, aperture_clearance, outer_edge_margin, minimum_web))
    if thickness <= 0 or aperture < 0 or edge <= 0 or web <= 0:
        raise ValueError("Flange thickness, edge margin and web must be positive; aperture clearance cannot be negative.")
    shape = core_obj.Shape
    if shape.isNull() or not shape.isValid() or not shape.Vertexes:
        raise ValueError("Linked core must be valid geometry with vertices.")
    axis = normalized(layout.GuideAxis)
    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)),
                    key=lambda item: abs(item.dot(axis)))
    u_axis = axis.cross(reference)
    u_axis.normalize()
    v_axis = axis.cross(u_axis)
    v_axis.normalize()
    points = [vertex.Point for vertex in shape.Vertexes]
    us = [p.dot(u_axis) for p in points]
    vs = [p.dot(v_axis) for p in points]
    aa = [p.dot(axis) for p in points]
    u_min, u_max, v_min, v_max = min(us), max(us), min(vs), max(vs)
    pattern_offset = float(mount_carriage_obj.PatternOffset.Value)
    hole_radius = 0.5 * float(mount_carriage_obj.BoltHoleDiameter.Value)
    if pattern_offset - aperture - hole_radius < web:
        raise ValueError("Insufficient material web between core aperture and bolt holes.")
    if edge < hole_radius + web:
        raise ValueError("Outer edge margin is too small for the bolt-hole radius and required web.")
    outer_u0, outer_u1 = u_min-pattern_offset-edge, u_max+pattern_offset+edge
    outer_v0, outer_v1 = v_min-pattern_offset-edge, v_max+pattern_offset+edge
    inner_u0, inner_u1 = u_min-aperture, u_max+aperture
    inner_v0, inner_v1 = v_min-aperture, v_max+aperture
    contact_a = max(aa) + float(base.AxialOffset.Value)
    start_a = contact_a - thickness
    corners = [u_axis*outer_u0+v_axis*outer_v0+axis*start_a,
               u_axis*outer_u1+v_axis*outer_v0+axis*start_a,
               u_axis*outer_u1+v_axis*outer_v1+axis*start_a,
               u_axis*outer_u0+v_axis*outer_v1+axis*start_a]
    wire = Part.makePolygon(corners+[corners[0]])
    result = Part.Face(Part.Wire(wire.Edges)).extrude(axis*thickness)
    aperture_corners = [
        u_axis*inner_u0+v_axis*inner_v0+axis*(start_a-1e-3),
        u_axis*inner_u1+v_axis*inner_v0+axis*(start_a-1e-3),
        u_axis*inner_u1+v_axis*inner_v1+axis*(start_a-1e-3),
        u_axis*inner_u0+v_axis*inner_v1+axis*(start_a-1e-3)]
    aperture_wire = Part.makePolygon(aperture_corners+[aperture_corners[0]])
    aperture_tool = Part.Face(Part.Wire(aperture_wire.Edges)).extrude(axis*(thickness+2e-3))
    result = result.cut(aperture_tool)
    for centre in mount_carriage_obj.BoltHoleCenters:
        hole_centre = (u_axis*centre.dot(u_axis) +
                       v_axis*centre.dot(v_axis) +
                       axis*(start_a+0.5*thickness))
        cutter = Part.makeCylinder(hole_radius, thickness+2e-3,
                                   hole_centre-axis*(0.5*thickness+1e-3), axis)
        result = result.cut(cutter)
    result = result.removeSplitter()
    if result.isNull() or not result.isValid() or len(result.Solids) != 1:
        raise RuntimeError("Core-mount flange did not produce one valid solid.")
    obj = doc.addObject("Part::Feature", "WaxMoldCoreMountFlange")
    obj.Label = "Core-mount flange — {}".format(core_obj.Label)
    obj.Shape = result
    obj.ViewObject.ShapeColor = (0.72, 0.62, 0.42)
    obj.addProperty("App::PropertyString", "ComponentRole", "WaxMold")
    obj.ComponentRole = "core-mount-flange"
    for prop, typ, value in (
        ("MountCarriage", "App::PropertyLink", mount_carriage_obj),
        ("BaseCarriage", "App::PropertyLink", base),
        ("GuideLayout", "App::PropertyLink", layout),
        ("CoreInsert", "App::PropertyLink", core_obj),
        ("FlangeThickness", "App::PropertyLength", thickness),
        ("ApertureClearance", "App::PropertyLength", aperture),
        ("BoltHoleDiameter", "App::PropertyLength", 2.0*hole_radius),
        ("BoltHoleCount", "App::PropertyInteger", 4),
        ("OuterEdgeMargin", "App::PropertyLength", edge),
        ("MinimumWeb", "App::PropertyLength", web),
        ("ContactPlaneCoordinate", "App::PropertyLength", contact_a),
        ("DesignStatus", "App::PropertyString",
         "Separate frame flange aligned to carriage holes; no core fusion, fastener, fit or structural validation."),
    ):
        obj.addProperty(typ, prop, "WaxMold")
        setattr(obj, prop, value)
    doc.recompute()
    return obj




def create_core_mount_fasteners(doc, mount_carriage_obj, flange_obj,
                                head_height=3.5, head_across_flats=8.0,
                                nut_height=4.0, nut_across_flats=8.0,
                                nut_clearance=0.2, protrusion=1.5):
    """Create four schematic hex-head bolts and nuts through flange + carriage.

    Bolt shanks are sized from the carriage's nominal bolt diameter. The bolt
    and nut solids are independent parts. Threads, washers, preload, torque,
    material strength and locking method are intentionally not modelled.
    """
    if mount_carriage_obj is None or flange_obj is None:
        raise ValueError("A core-mount carriage and its matching flange are required.")
    if getattr(flange_obj, "MountCarriage", None) != mount_carriage_obj:
        raise ValueError("Selected flange is not linked to the selected carriage.")
    base = getattr(mount_carriage_obj, "BaseCarriage", None)
    layout = getattr(mount_carriage_obj, "GuideLayout", None)
    if base is None or layout is None:
        raise ValueError("Core-mount carriage is missing its base plate or guide layout.")
    nominal = float(mount_carriage_obj.BoltDiameter.Value)
    flange_thickness = float(flange_obj.FlangeThickness.Value)
    plate_thickness = float(base.PlateThickness.Value)
    head_h, head_af, nut_h, nut_af, nut_gap, extra = map(
        float, (head_height, head_across_flats, nut_height,
                nut_across_flats, nut_clearance, protrusion))
    if (nominal <= 0 or min(head_h, head_af, nut_h, nut_af) <= 0 or
            nut_gap < 0 or extra < 0):
        raise ValueError("Fastener dimensions must be positive; clearances and protrusion cannot be negative.")
    if head_af <= nominal or nut_af <= nominal:
        raise ValueError("Hex head and nut across-flats dimensions must exceed bolt diameter.")
    axis = normalized(layout.GuideAxis)
    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)),
                    key=lambda item: abs(item.dot(axis)))
    u_axis = axis.cross(reference)
    u_axis.normalize()
    v_axis = axis.cross(u_axis)
    v_axis.normalize()
    contact_a = float(flange_obj.ContactPlaneCoordinate.Value)
    flange_start = contact_a - flange_thickness
    plate_end = contact_a + plate_thickness
    nut_start = plate_end + nut_gap
    bolt_end = nut_start + nut_h + extra
    hole_radius = 0.5 * float(mount_carriage_obj.BoltHoleDiameter.Value)
    bolt_radius = 0.5 * nominal
    if bolt_radius >= hole_radius:
        raise ValueError("Nominal bolt diameter does not fit the carriage/flange hole diameter.")
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldCoreMountFasteners")
    group.Label = "Core-mount fasteners — {}".format(
        getattr(mount_carriage_obj.CoreInsert, "Label", "core"))
    for prop, typ, value in (
        ("MountCarriage", "App::PropertyLink", mount_carriage_obj),
        ("MountFlange", "App::PropertyLink", flange_obj),
        ("BoltCount", "App::PropertyInteger", 4),
        ("NominalBoltDiameter", "App::PropertyLength", nominal),
        ("BoltShankLength", "App::PropertyLength", bolt_end-flange_start),
        ("HeadHeight", "App::PropertyLength", head_h),
        ("HeadAcrossFlats", "App::PropertyLength", head_af),
        ("NutHeight", "App::PropertyLength", nut_h),
        ("NutAcrossFlats", "App::PropertyLength", nut_af),
        ("NutClearance", "App::PropertyLength", nut_gap),
        ("EndProtrusion", "App::PropertyLength", extra),
        ("GuideAxis", "App::PropertyVector", axis),
        ("HeadInnerCoordinate", "App::PropertyFloat", flange_start),
        ("HeadOuterCoordinate", "App::PropertyFloat", flange_start-head_h),
        ("NutStartCoordinate", "App::PropertyFloat", nut_start),
        ("NutOuterCoordinate", "App::PropertyFloat", nut_start+nut_h),
        ("FlangeThickness", "App::PropertyLength", flange_thickness),
        ("CarriagePlateThickness", "App::PropertyLength", plate_thickness),
        ("DesignStatus", "App::PropertyString",
         "Schematic four-bolt set only; no threads, washers, preload, torque, locking or structural verification."),
    ):
        group.addProperty(typ, prop, "WaxMold")
        setattr(group, prop, value)

    def hex_prism(centre, start, height, across_flats):
        circumradius = across_flats / (3.0 ** 0.5)
        vertices = []
        for index in range(6):
            angle = index * 3.141592653589793 / 3.0
            vertices.append(centre + u_axis*(circumradius*math.cos(angle)) +
                            v_axis*(circumradius*math.sin(angle)) +
                            axis*start)
        wire = Part.makePolygon(vertices + [vertices[0]])
        return Part.Face(Part.Wire(wire.Edges)).extrude(axis*height)

    bolts, nuts = [], []
    for index, centre in enumerate(mount_carriage_obj.BoltHoleCenters, 1):
        cu = centre.dot(u_axis)
        cv = centre.dot(v_axis)
        projected_centre = u_axis*cu + v_axis*cv
        shank_start = flange_start
        shank = Part.makeCylinder(bolt_radius, bolt_end-shank_start,
                                  projected_centre+axis*shank_start, axis)
        head = hex_prism(projected_centre, flange_start-head_h,
                         head_h, head_af)
        bolt_shape = shank.fuse(head).removeSplitter()
        if bolt_shape.isNull() or not bolt_shape.isValid() or len(bolt_shape.Solids) != 1:
            doc.removeObject(group.Name)
            raise RuntimeError("Could not create valid core-mount bolt {}.".format(index))
        nut_outer = hex_prism(projected_centre, nut_start, nut_h, nut_af)
        nut_hole = Part.makeCylinder(bolt_radius+nut_gap, nut_h+2e-3,
                                     projected_centre+axis*(nut_start-1e-3), axis)
        nut_shape = nut_outer.cut(nut_hole).removeSplitter()
        if nut_shape.isNull() or not nut_shape.isValid() or len(nut_shape.Solids) != 1:
            doc.removeObject(group.Name)
            raise RuntimeError("Could not create valid core-mount nut {}.".format(index))
        bolt = doc.addObject("Part::Feature", "WaxMoldCoreMountBolt")
        bolt.Label = "Core-mount hex bolt {}".format(index)
        bolt.Shape = bolt_shape
        bolt.ViewObject.ShapeColor = (0.68, 0.70, 0.73)
        nut = doc.addObject("Part::Feature", "WaxMoldCoreMountNut")
        nut.Label = "Core-mount hex nut {}".format(index)
        nut.Shape = nut_shape
        nut.ViewObject.ShapeColor = (0.76, 0.68, 0.48)
        for item in (bolt, nut):
            item.addProperty("App::PropertyLink", "MountCarriage", "WaxMold")
            item.MountCarriage = mount_carriage_obj
            item.addProperty("App::PropertyLink", "MountFlange", "WaxMold")
            item.MountFlange = flange_obj
            item.addProperty("App::PropertyInteger", "FastenerIndex", "WaxMold")
            item.FastenerIndex = index
            item.addProperty("App::PropertyVector", "FastenerCenter", "WaxMold")
            item.FastenerCenter = projected_centre
        bolt.addProperty("App::PropertyString", "ComponentRole", "WaxMold")
        bolt.ComponentRole = "core-mount-bolt"
        bolt.addProperty("App::PropertyLength", "ShankDiameter", "WaxMold")
        bolt.ShankDiameter = nominal
        nut.addProperty("App::PropertyString", "ComponentRole", "WaxMold")
        nut.ComponentRole = "core-mount-nut"
        nut.addProperty("App::PropertyLength", "NutBoreDiameter", "WaxMold")
        nut.NutBoreDiameter = 2.0 * (bolt_radius + nut_gap)
        group.addObject(bolt)
        group.addObject(nut)
        bolts.append(bolt)
        nuts.append(nut)
    doc.recompute()
    return group, bolts, nuts




def _flatten_group_shapes(group_obj):
    """Return unique leaf document objects in a group that expose a Shape."""
    found = []
    seen = set()
    def visit(obj):
        if obj is None or getattr(obj, "Name", None) in seen:
            return
        name = getattr(obj, "Name", None)
        if name:
            seen.add(name)
        children = getattr(obj, "Group", None)
        if children is not None:
            for child in children:
                visit(child)
        elif hasattr(obj, "Shape"):
            shape = obj.Shape
            if shape is not None and not shape.isNull():
                found.append(obj)
    for child in getattr(group_obj, "Group", []):
        visit(child)
    return found




def analyze_core_mount_fastener_fit(doc, mount_carriage_obj, flange_obj,
                                    fastener_group,
                                    angular_tolerance_degrees=0.1,
                                    radial_tolerance=0.05):
    """Check generated bolt/hole and nut/bore dimensions and coaxial geometry."""
    if (mount_carriage_obj is None or flange_obj is None or fastener_group is None or
            getattr(flange_obj, "MountCarriage", None) != mount_carriage_obj or
            getattr(fastener_group, "MountCarriage", None) != mount_carriage_obj or
            getattr(fastener_group, "MountFlange", None) != flange_obj):
        raise ValueError("Select the matching core-mount carriage, flange and fastener group.")
    angular_tol = float(angular_tolerance_degrees)
    radial_tol = float(radial_tolerance)
    if angular_tol < 0 or radial_tol < 0:
        raise ValueError("Fastener fit tolerances cannot be negative.")
    nominal = float(fastener_group.NominalBoltDiameter.Value)
    hole_diameter = float(mount_carriage_obj.BoltHoleDiameter.Value)
    nut_bore = float(fastener_group.NutAcrossFlats.Value)  # replaced below from actual nut metadata
    nuts = [item for item in fastener_group.Group
            if getattr(item, "ComponentRole", "") == "core-mount-nut"]
    bolts = [item for item in fastener_group.Group
             if getattr(item, "ComponentRole", "") == "core-mount-bolt"]
    report = []
    failures = 0
    if len(bolts) != 4 or len(nuts) != 4:
        failures += 1
        report.append("Expected four bolts and four nuts; found {} and {}.".format(
            len(bolts), len(nuts)))
    radial_gap = 0.5 * (hole_diameter - nominal)
    expected_radial_gap = 0.5 * (
        hole_diameter - float(mount_carriage_obj.BoltDiameter.Value))
    layout = mount_carriage_obj.GuideLayout
    layout_axis = normalized(layout.GuideAxis)
    def cylindrical_holes(shape, expected_radius):
        found = []
        for face in shape.Faces:
            surface = face.Surface
            if (hasattr(surface, "Radius") and hasattr(surface, "Axis") and
                    hasattr(surface, "Center") and
                    abs(float(surface.Radius) - expected_radius) <= 1e-5):
                found.append(surface)
        return found
    carriage_holes = cylindrical_holes(
        mount_carriage_obj.Shape, 0.5*hole_diameter)
    flange_holes = cylindrical_holes(flange_obj.Shape, 0.5*hole_diameter)
    if len(carriage_holes) < 4 or len(flange_holes) < 4:
        failures += 1
        report.append("Could not identify all four cylindrical bolt-hole faces in both plates.")
    for plate_name, surfaces in (("carriage", carriage_holes),
                                 ("flange", flange_holes)):
        for index, centre in enumerate(mount_carriage_obj.BoltHoleCenters, 1):
            matches = []
            for surface in surfaces:
                hole_axis = normalized(surface.Axis)
                angle = math.degrees(math.acos(max(-1.0, min(
                    1.0, abs(hole_axis.dot(layout_axis))))))
                offset = ((centre - surface.Center).cross(hole_axis)).Length
                matches.append((offset, angle))
            if not matches or min(matches, key=lambda item: item[0])[0] > radial_tol:
                failures += 1
                report.append("{} hole {} is not coaxial with its bolt pattern center.".format(
                    plate_name, index))
            elif min(matches, key=lambda item: item[0])[1] > angular_tol:
                failures += 1
                report.append("{} hole {} axis is not parallel to the guide axis.".format(
                    plate_name, index))
    if radial_gap <= 0:
        failures += 1
        report.append("Bolt shank does not fit the nominal mounting-hole diameter.")
    elif abs(radial_gap - expected_radial_gap) > radial_tol:
        failures += 1
        report.append("Bolt-to-hole radial gap differs from the designed value.")
    else:
        report.append("Bolt-to-hole radial gap: {:.6f} mm.".format(radial_gap))
    expected_nut_gap = float(fastener_group.NutClearance.Value)
    for index in range(1, 5):
        bolt = next((item for item in bolts if item.FastenerIndex == index), None)
        nut = next((item for item in nuts if item.FastenerIndex == index), None)
        if bolt is None or nut is None:
            failures += 1
            report.append("Fastener position {} is missing a bolt or nut.".format(index))
            continue
        if (not bolt.Shape.isValid() or len(bolt.Shape.Solids) != 1 or
                not nut.Shape.isValid() or len(nut.Shape.Solids) != 1):
            failures += 1
            report.append("Fastener position {} has invalid solid geometry.".format(index))
            continue
        bolt_cylinders = [face.Surface for face in bolt.Shape.Faces
                          if hasattr(face.Surface, "Radius") and
                          hasattr(face.Surface, "Axis")]
        nut_cylinders = [face.Surface for face in nut.Shape.Faces
                         if hasattr(face.Surface, "Radius") and
                         hasattr(face.Surface, "Axis")]
        bolt_matches = [surface for surface in bolt_cylinders
                        if abs(float(surface.Radius) - 0.5*nominal) <= 1e-5]
        nut_matches = [surface for surface in nut_cylinders
                       if abs(float(surface.Radius) -
                              0.5*float(nut.NutBoreDiameter.Value)) <= 1e-5]
        if not bolt_matches or not nut_matches:
            failures += 1
            report.append("Fastener position {} is missing expected cylindrical shank/bore surfaces.".format(index))
            continue
        bolt_axis = normalized(bolt_matches[0].Axis)
        nut_axis = normalized(nut_matches[0].Axis)
        axis_dot = max(-1.0, min(1.0, abs(bolt_axis.dot(nut_axis))))
        axis_angle = math.degrees(math.acos(axis_dot))
        bolt_center = bolt.FastenerCenter
        nut_center = nut.FastenerCenter
        bolt_surface_offset = ((bolt_center - bolt_matches[0].Center).cross(
            bolt_axis)).Length
        nut_surface_offset = ((nut_center - nut_matches[0].Center).cross(
            nut_axis)).Length
        coaxial_error = max(bolt_surface_offset, nut_surface_offset)
        actual_nut_gap = 0.5 * (
            float(nut.NutBoreDiameter.Value) - float(bolt.ShankDiameter.Value))
        if axis_angle > angular_tol or coaxial_error > radial_tol:
            failures += 1
            report.append("Fastener {} axis/center mismatch: {:.6f} deg, {:.6f} mm.".format(
                index, axis_angle, coaxial_error))
        if abs(actual_nut_gap - expected_nut_gap) > 1e-5:
            failures += 1
            report.append("Fastener {} nut-bore radial gap does not match its design value.".format(index))
        else:
            report.append("Fastener {}: nut-bore radial gap {:.6f} mm; axis angle {:.6f} deg; centerline offset {:.6f} mm.".format(
                index, actual_nut_gap, axis_angle, coaxial_error))
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldCoreMountFastenerFit")
    result.Label = "Core-mount fastener fit report"
    status = "fit-check-passed" if failures == 0 else "fit-check-failed"
    for prop, typ, value in (
        ("MountCarriage", "App::PropertyLink", mount_carriage_obj),
        ("MountFlange", "App::PropertyLink", flange_obj),
        ("FastenerGroup", "App::PropertyLink", fastener_group),
        ("BoltCount", "App::PropertyInteger", len(bolts)),
        ("NutCount", "App::PropertyInteger", len(nuts)),
        ("DesignedBoltHoleRadialGap", "App::PropertyLength", radial_gap),
        ("DesignedNutBoreRadialGap", "App::PropertyLength", expected_nut_gap),
        ("AngularToleranceDegrees", "App::PropertyFloat", angular_tol),
        ("RadialTolerance", "App::PropertyLength", radial_tol),
        ("FailureCount", "App::PropertyInteger", failures),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "Checks nominal cylindrical geometry and coaxial placement metadata only. It does not validate thread engagement, thread class, wrench access, tightening torque, preload, fatigue, strength or real-world hole-position tolerances."),
    ):
        result.addProperty(typ, prop, "WaxMold")
        setattr(result, prop, value)
    doc.recompute()
    return result






def analyze_assembly_service_sequence(doc, ordered_components,
                                     approach_direction,
                                     approach_distance=50.0,
                                     engagement_zone=2.0,
                                     volume_tolerance=1e-7):
    """Screen a user-ordered, single-axis assembly/removal sequence.

    Components are supplied in installation order. Each component's approach
    corridor is swept from its final pose outward, and checked only against
    components installed earlier in that order. Disassembly is the reverse
    order along the same corridor. The engagement zone excludes the final
    seating region where designed contacts/fits may occur.
    """
    components = list(ordered_components or [])
    if len(components) < 2:
        raise ValueError("Select at least two components in installation order.")
    direction = normalized(approach_direction)
    distance = float(approach_distance)
    engagement = float(engagement_zone)
    tolerance = float(volume_tolerance)
    if distance <= 0 or engagement < 0 or engagement >= distance or tolerance < 0:
        raise ValueError("Approach distance must be positive; engagement zone must be >= 0 and shorter than approach distance.")
    unique, seen = [], set()
    for obj in components:
        if obj is None or getattr(obj, "Name", None) in seen:
            continue
        name = getattr(obj, "Name", None)
        if name:
            seen.add(name)
        if not hasattr(obj, "Shape"):
            raise ValueError("Every sequence item must be a Part object with a Shape.")
        shape = obj.Shape
        if shape is None or shape.isNull() or not shape.isValid() or not shape.Solids:
            raise ValueError("Sequence component {} must contain valid solid geometry.".format(
                getattr(obj, "Label", getattr(obj, "Name", "unknown"))))
        unique.append(obj)
    if len(unique) < 2:
        raise ValueError("At least two distinct valid solid components are required.")
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldAssemblySequenceReport")
    result.Label = "Assembly / service sequence analysis"
    report, marker_shapes = [], []
    blocked_count, unavailable_count, envelope_count = 0, 0, 0
    sequence_rows = []
    for index, component in enumerate(unique):
        obstacles = unique[:index]
        try:
            swept_solids = []
            for solid in component.Shape.Solids:
                start_shape = solid.copy()
                start_shape.translate(direction * engagement)
                swept = start_shape.extrude(direction * (distance - engagement))
                if swept.isNull() or not swept.isValid() or not swept.Solids:
                    raise RuntimeError("Invalid swept solid")
                swept_solids.append(swept)
            envelope = Part.makeCompound(swept_solids)
            if envelope.isNull() or not envelope.isValid():
                raise RuntimeError("Invalid compound approach envelope")
        except Exception as exc:
            unavailable_count += 1
            report.append("Step {} — {}: approach envelope unavailable: {}".format(
                index + 1, component.Label, exc))
            sequence_rows.append((component, "incomplete", None))
            continue
        env_obj = doc.addObject("Part::Feature", "WaxMoldAssemblyApproachEnvelope")
        env_obj.Label = "Assembly approach envelope — {:02d} {}".format(
            index + 1, component.Label)
        env_obj.Shape = envelope
        env_obj.ViewObject.ShapeColor = (0.95, 0.62, 0.12)
        env_obj.ViewObject.Transparency = 82
        env_obj.addProperty("App::PropertyLink", "SequenceComponent", "WaxMold")
        env_obj.SequenceComponent = component
        env_obj.addProperty("App::PropertyInteger", "InstallationOrder", "WaxMold")
        env_obj.InstallationOrder = index + 1
        env_obj.addProperty("App::PropertyVector", "ApproachDirection", "WaxMold")
        env_obj.ApproachDirection = direction
        env_obj.addProperty("App::PropertyLength", "ApproachDistance", "WaxMold")
        env_obj.ApproachDistance = distance
        env_obj.addProperty("App::PropertyLength", "EngagementZone", "WaxMold")
        env_obj.EngagementZone = engagement
        result.addObject(env_obj)
        envelope_count += 1
        hits, pair_failures = [], 0
        for obstacle in obstacles:
            try:
                common = envelope.common(obstacle.Shape)
                overlap = float(common.Volume) if not common.isNull() else 0.0
            except Exception as exc:
                pair_failures += 1
                unavailable_count += 1
                report.append("Step {} — {} vs {}: Boolean check failed: {}".format(
                    index + 1, component.Label, obstacle.Label, exc))
                continue
            if overlap > tolerance:
                hits.append(obstacle.Label)
                marker_shapes.append(common)
        if hits:
            blocked_count += 1
            status = "blocked"
            report.append("Step {} — {}: INSERTION BLOCKED by earlier component(s): {}.".format(
                index + 1, component.Label, ", ".join(hits)))
        elif pair_failures:
            status = "incomplete"
            report.append("Step {} — {}: INCOMPLETE; one or more Boolean checks failed.".format(
                index + 1, component.Label))
        else:
            status = "clear"
            report.append("Step {} — {}: insertion corridor clear against {} earlier component(s).".format(
                index + 1, component.Label, len(obstacles)))
        sequence_rows.append((component, status, env_obj))
    if marker_shapes:
        marker = doc.addObject("Part::Feature", "WaxMoldAssemblySequenceBlockers")
        marker.Label = "Assembly sequence obstruction markers"
        marker.Shape = Part.makeCompound(marker_shapes)
        marker.ViewObject.ShapeColor = (1.0, 0.0, 0.0)
        marker.ViewObject.Transparency = 30
        result.addObject(marker)
    if blocked_count:
        status = "sequence-blocked"
    elif unavailable_count:
        status = "incomplete"
    else:
        status = "sequence-clear-for-selected-axis"
    for prop, typ, value in (
        ("ComponentCount", "App::PropertyInteger", len(unique)),
        ("ApproachDirection", "App::PropertyVector", direction),
        ("ApproachDistance", "App::PropertyLength", distance),
        ("EngagementZone", "App::PropertyLength", engagement),
        ("EnvelopeCount", "App::PropertyInteger", envelope_count),
        ("BlockedStepCount", "App::PropertyInteger", blocked_count),
        ("UnavailableCheckCount", "App::PropertyInteger", unavailable_count),
        ("InstallationOrder", "App::PropertyLinkList", unique),
        ("DisassemblyOrder", "App::PropertyLinkList", list(reversed(unique))),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "Single straight-line translation only. Assumes selected order is installation order and checks each part against earlier-installed parts. Disassembly is assumed to be the reverse sequence. Does not solve multi-axis/rotational insertion, flexible parts, fastener threading, tool access, lifting/handling, temporary fixtures, or alternative assembly orders."),
    ):
        result.addProperty(typ, prop, "WaxMold")
        setattr(result, prop, value)
    doc.recompute()
    return result




def analyze_core_mount_socket_access(doc, mount_carriage_obj, flange_obj,
                                     fastener_group, additional_obstacles=None,
                                     approach_depth=15.0,
                                     radial_clearance=1.5,
                                     socket_wall_thickness=2.5,
                                     volume_tolerance=1e-7):
    """Check axial socket access around generated bolt heads and nuts.

    The annular envelopes represent the socket wall and its axial approach
    corridor. This is a conservative geometric screen, not a wrench-swing,
    handle-clearance, ergonomic or tool-standard validation.
    """
    if (mount_carriage_obj is None or flange_obj is None or fastener_group is None or
            getattr(flange_obj, "MountCarriage", None) != mount_carriage_obj or
            getattr(fastener_group, "MountCarriage", None) != mount_carriage_obj or
            getattr(fastener_group, "MountFlange", None) != flange_obj):
        raise ValueError("Select the matching core-mount carriage, flange and fastener group.")
    depth, radial, wall, tolerance = map(
        float, (approach_depth, radial_clearance,
                socket_wall_thickness, volume_tolerance))
    if depth <= 0 or radial < 0 or wall <= 0 or tolerance < 0:
        raise ValueError("Approach depth and socket wall must be positive; clearances cannot be negative.")
    bolts = [item for item in fastener_group.Group
             if getattr(item, "ComponentRole", "") == "core-mount-bolt"]
    nuts = [item for item in fastener_group.Group
            if getattr(item, "ComponentRole", "") == "core-mount-nut"]
    if len(bolts) != 4 or len(nuts) != 4:
        raise ValueError("Socket access analysis requires four generated bolts and four nuts.")
    axis = normalized(fastener_group.GuideAxis)
    flange_start = float(fastener_group.HeadInnerCoordinate)
    nut_start = float(fastener_group.NutStartCoordinate)
    head_height = float(fastener_group.HeadHeight.Value)
    nut_height = float(fastener_group.NutHeight.Value)
    head_circumradius = float(fastener_group.HeadAcrossFlats.Value) / math.sqrt(3.0)
    nut_circumradius = float(fastener_group.NutAcrossFlats.Value) / math.sqrt(3.0)
    specs = [
        ("head", head_circumradius + radial, flange_start, -axis,
         head_height + depth),
        ("nut", nut_circumradius + radial, nut_start, axis,
         nut_height + depth),
    ]
    obstacles, seen = [], set()
    def collect_obstacle(obj):
        if obj is None or obj in (mount_carriage_obj, flange_obj, fastener_group):
            return
        name = getattr(obj, "Name", None)
        if name and name in seen:
            return
        if name:
            seen.add(name)
        children = getattr(obj, "Group", None)
        if children is not None:
            for child in children:
                collect_obstacle(child)
            return
        if not hasattr(obj, "Shape"):
            return
        shape = obj.Shape
        if shape is None or shape.isNull():
            return
        if not shape.isValid() or not shape.Solids:
            raise ValueError("Obstacle {} has invalid or non-solid geometry.".format(
                getattr(obj, "Label", getattr(obj, "Name", "unknown"))))
        obstacles.append(obj)
    collect_obstacle(mount_carriage_obj)
    collect_obstacle(flange_obj)
    for item in additional_obstacles or []:
        collect_obstacle(item)
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldSocketAccessReport")
    result.Label = "Core-mount socket access report"
    report, collision_shapes = [], []
    blocked, unavailable = 0, 0
    envelope_count = 0
    for index in range(1, 5):
        bolt = next((item for item in bolts if item.FastenerIndex == index), None)
        nut = next((item for item in nuts if item.FastenerIndex == index), None)
        if bolt is None or nut is None:
            unavailable += 2
            report.append("Fastener {}: bolt or nut missing.".format(index))
            continue
        centre = bolt.FastenerCenter
        for side, inner_radius, start_coordinate, direction, length in specs:
            outer_radius = inner_radius + wall
            base_coordinate = start_coordinate
            if side == "head":
                base_coordinate = start_coordinate
            base = centre + axis * base_coordinate
            outer = Part.makeCylinder(outer_radius, length, base, direction)
            inner = Part.makeCylinder(inner_radius, length + 2e-3,
                                      base - direction*1e-3, direction)
            envelope = outer.cut(inner).removeSplitter()
            if envelope.isNull() or not envelope.isValid() or not envelope.Solids:
                unavailable += 1
                report.append("Fastener {} {}: socket envelope creation failed.".format(
                    index, side))
                continue
            env_obj = doc.addObject("Part::Feature", "WaxMoldSocketAccessEnvelope")
            env_obj.Label = "Socket access envelope — {} {}".format(side, index)
            env_obj.Shape = envelope
            env_obj.ViewObject.ShapeColor = (0.95, 0.62, 0.12)
            env_obj.ViewObject.Transparency = 78
            env_obj.addProperty("App::PropertyString", "ComponentRole", "WaxMold")
            env_obj.ComponentRole = "socket-access-envelope"
            env_obj.addProperty("App::PropertyInteger", "FastenerIndex", "WaxMold")
            env_obj.FastenerIndex = index
            env_obj.addProperty("App::PropertyString", "ToolSide", "WaxMold")
            env_obj.ToolSide = side
            env_obj.addProperty("App::PropertyLength", "InnerRadius", "WaxMold")
            env_obj.InnerRadius = inner_radius
            env_obj.addProperty("App::PropertyLength", "OuterRadius", "WaxMold")
            env_obj.OuterRadius = outer_radius
            env_obj.addProperty("App::PropertyLength", "ApproachDepth", "WaxMold")
            env_obj.ApproachDepth = depth
            result.addObject(env_obj)
            envelope_count += 1
            side_hits = []
            for obstacle in obstacles:
                try:
                    common = envelope.common(obstacle.Shape)
                    overlap = float(common.Volume) if not common.isNull() else 0.0
                except Exception as exc:
                    unavailable += 1
                    report.append("Fastener {} {} vs {}: Boolean check failed: {}".format(
                        index, side, obstacle.Label, exc))
                    continue
                if overlap > tolerance:
                    blocked += 1
                    side_hits.append(obstacle.Label)
                    if not common.isNull():
                        collision_shapes.append(common)
            if side_hits:
                report.append("Fastener {} {} access BLOCKED by: {}.".format(
                    index, side, ", ".join(side_hits)))
            else:
                report.append("Fastener {} {} access clear against {} obstacle(s).".format(
                    index, side, len(obstacles)))
    if blocked:
        status = "socket-access-blocked"
    elif unavailable:
        status = "incomplete"
    else:
        status = "socket-access-clear"
    if collision_shapes:
        marker = doc.addObject("Part::Feature", "WaxMoldSocketAccessBlockers")
        marker.Label = "Socket access obstruction markers"
        marker.Shape = Part.makeCompound(collision_shapes)
        marker.ViewObject.ShapeColor = (1.0, 0.0, 0.0)
        marker.ViewObject.Transparency = 30
        result.addObject(marker)
    for prop, typ, value in (
        ("MountCarriage", "App::PropertyLink", mount_carriage_obj),
        ("MountFlange", "App::PropertyLink", flange_obj),
        ("FastenerGroup", "App::PropertyLink", fastener_group),
        ("ApproachDepth", "App::PropertyLength", depth),
        ("RadialClearance", "App::PropertyLength", radial),
        ("SocketWallThickness", "App::PropertyLength", wall),
        ("ObstacleCount", "App::PropertyInteger", len(obstacles)),
        ("EnvelopeCount", "App::PropertyInteger", envelope_count),
        ("BlockedAccessCount", "App::PropertyInteger", blocked),
        ("UnavailableCheckCount", "App::PropertyInteger", unavailable),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "Annular socket-wall and axial approach envelopes only. Does not model socket drive, handle sweep, open-end wrench entry, hand clearance, tool standards, torque, or assembly sequence."),
    ):
        result.addProperty(typ, prop, "WaxMold")
        setattr(result, prop, value)
    doc.recompute()
    return result





def analyze_slider_guide_alignment(doc, guide_group,
                                   angular_tolerance_degrees=0.1,
                                   spacing_tolerance=0.05):
    """Validate the two generated guide rods against their common layout datum."""
    if guide_group is None or not hasattr(guide_group, "GuideAxis"):
        raise ValueError("Select a WaxMold slider guide layout.")
    rods = [item for item in getattr(guide_group, "Group", [])
            if getattr(item, "ComponentRole", "") == "guide-rod"]
    if len(rods) != 2:
        raise ValueError("Guide layout must contain exactly two tagged guide rods.")
    angular_tol = float(angular_tolerance_degrees)
    spacing_tol = float(spacing_tolerance)
    if angular_tol < 0 or spacing_tol < 0:
        raise ValueError("Alignment tolerances cannot be negative.")
    layout_axis = normalized(guide_group.GuideAxis)
    axes, axis_points, measured_radii = [], [], []
    geometry_errors = []
    for rod in rods:
        shape = rod.Shape
        if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
            geometry_errors.append("{}: invalid or non-single-solid geometry".format(rod.Label))
            axes.append(normalized(rod.GuideAxis))
            axis_points.append(shape.CenterOfMass if not shape.isNull() else rod.CenterlinePoint)
            measured_radii.append(float(rod.GuideDiameter.Value) * 0.5)
            continue
        cylinders = []
        for face in shape.Faces:
            surface = face.Surface
            if hasattr(surface, "Radius") and hasattr(surface, "Axis"):
                cylinders.append((float(face.Area), surface))
        if not cylinders:
            geometry_errors.append("{}: no cylindrical guide surface found".format(rod.Label))
            axes.append(normalized(rod.GuideAxis))
            axis_points.append(shape.CenterOfMass)
            measured_radii.append(float(rod.GuideDiameter.Value) * 0.5)
        else:
            surface = max(cylinders, key=lambda item: item[0])[1]
            axes.append(normalized(surface.Axis))
            axis_points.append(getattr(surface, "Center", shape.CenterOfMass))
            measured_radii.append(float(surface.Radius))
        axis = axes[-1]
        projections = [vertex.Point.dot(axis) for vertex in shape.Vertexes]
        measured_length = max(projections) - min(projections)
        if abs(measured_length - float(rod.GuideLength.Value)) > 1e-4:
            geometry_errors.append("{}: geometry length differs from stored guide length".format(rod.Label))
        if abs(measured_radii[-1] - 0.5 * float(rod.GuideDiameter.Value)) > 1e-5:
            geometry_errors.append("{}: cylindrical radius differs from stored guide diameter".format(rod.Label))
        expected_volume = (3.141592653589793 *
                           (0.5 * float(rod.GuideDiameter.Value)) ** 2 *
                           float(rod.GuideLength.Value))
        if abs(shape.Volume - expected_volume) > max(1e-5, expected_volume * 1e-6):
            geometry_errors.append("{}: geometry volume differs from nominal cylinder".format(rod.Label))
    axis_deviations = []
    for axis in axes:
        dot = max(-1.0, min(1.0, abs(axis.dot(layout_axis))))
        axis_deviations.append(math.degrees(math.acos(dot)))
    rod_dot = max(-1.0, min(1.0, abs(axes[0].dot(axes[1]))))
    mutual_angle = math.degrees(math.acos(rod_dot))
    cross_axis = axes[0].cross(axes[1])
    delta = axis_points[1] - axis_points[0]
    if cross_axis.Length <= 1e-9:
        measured_spacing = delta.cross(axes[0]).Length
    else:
        measured_spacing = abs(delta.dot(cross_axis)) / cross_axis.Length
    expected_spacing = float(guide_group.GuideCenterlineSpacing.Value)
    spacing_error = abs(measured_spacing - expected_spacing)
    if max(axis_deviations + [mutual_angle]) > angular_tol:
        status = "angular-misalignment"
    elif spacing_error > spacing_tol:
        status = "centerline-spacing-mismatch"
    elif geometry_errors:
        status = "geometry-metadata-mismatch"
    else:
        status = "aligned-within-configured-tolerances"
    report = [
        "Mutual rod angle: {:.6f} deg".format(mutual_angle),
        "Maximum deviation from layout axis: {:.6f} deg".format(max(axis_deviations)),
        "Measured centerline spacing: {:.6f} mm".format(measured_spacing),
        "Expected centerline spacing: {:.6f} mm".format(expected_spacing),
        "Centerline spacing error: {:.6f} mm".format(spacing_error),
    ] + geometry_errors
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldGuideAlignmentReport")
    result.Label = "Slider guide alignment report"
    for prop, typ, value in (
        ("GuideLayout", "App::PropertyLink", guide_group),
        ("RodCount", "App::PropertyInteger", len(rods)),
        ("AngularToleranceDegrees", "App::PropertyFloat", angular_tol),
        ("SpacingTolerance", "App::PropertyLength", spacing_tol),
        ("MutualRodAngleDegrees", "App::PropertyFloat", mutual_angle),
        ("MaximumAxisDeviationDegrees", "App::PropertyFloat", max(axis_deviations)),
        ("MeasuredCenterlineSpacing", "App::PropertyLength", measured_spacing),
        ("ExpectedCenterlineSpacing", "App::PropertyLength", expected_spacing),
        ("CenterlineSpacingError", "App::PropertyLength", spacing_error),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "Checks generated guide-rod metadata and nominal cylindrical geometry only; it does not inspect installed mounting distortion, bearing alignment, thermal movement or loaded deflection."),
    ):
        result.addProperty(typ, prop, "WaxMold")
        setattr(result, prop, value)
    doc.recompute()
    return result





def analyze_slider_guide_bushing_fit(doc, carriage_obj, bushing_group,
                                     angular_tolerance_degrees=0.1,
                                     concentricity_tolerance=0.05,
                                     dimension_tolerance=1e-4):
    """Measure bushing-to-rod and bushing-to-carriage fits from B-rep cylinders.

    This is a geometric fit-consistency check, not a tribology, load, thermal
    or operating-clearance qualification.
    """
    if carriage_obj is None or not hasattr(carriage_obj, "GuideLayout"):
        raise ValueError("A generated slider carriage plate is required.")
    if bushing_group is None or getattr(bushing_group, "CarriagePlate", None) != carriage_obj:
        raise ValueError("Select the bushing set linked to the supplied carriage plate.")
    layout = carriage_obj.GuideLayout
    if layout is None or getattr(bushing_group, "GuideLayout", None) != layout:
        raise ValueError("Carriage and bushing set must share one guide layout.")
    rods = [obj for obj in getattr(layout, "Group", [])
            if getattr(obj, "ComponentRole", "") == "guide-rod"]
    bushings = [obj for obj in getattr(bushing_group, "Group", [])
                if getattr(obj, "ComponentRole", "") == "guide-bushing"]
    if len(rods) != 2 or len(bushings) != 2:
        raise ValueError("Exactly two guide rods and two guide bushings are required.")
    angular_tol, concentricity_tol, dimension_tol = map(float,
        (angular_tolerance_degrees, concentricity_tolerance, dimension_tolerance))
    if not all(math.isfinite(value) and value >= 0.0 for value in
               (angular_tol, concentricity_tol, dimension_tol)):
        raise ValueError("Fit-analysis tolerances must be finite and non-negative.")
    def cylinders(shape, expected_radius=None, radius_tolerance=None):
        found = []
        for face in shape.Faces:
            surface = face.Surface
            if not (hasattr(surface, "Radius") and hasattr(surface, "Axis") and
                    hasattr(surface, "Center")):
                continue
            radius = float(surface.Radius)
            if expected_radius is not None and abs(radius - expected_radius) > radius_tolerance:
                continue
            found.append({"radius": radius, "axis": normalized(surface.Axis),
                          "point": surface.Center, "area": float(face.Area)})
        return found
    def line_distance(first, second):
        cross = first["axis"].cross(second["axis"])
        delta = second["point"] - first["point"]
        if cross.Length <= 1e-9:
            return delta.cross(first["axis"]).Length
        return abs(delta.dot(cross)) / cross.Length
    def angle(first, second):
        dot = max(-1.0, min(1.0, abs(first["axis"].dot(second["axis"]))))
        return math.degrees(math.acos(dot))
    rod_cylinders = []
    for rod in rods:
        expected = 0.5 * float(rod.GuideDiameter.Value)
        found = cylinders(rod.Shape, expected, max(dimension_tol, 1e-6))
        if not found:
            raise ValueError("{} has no measurable cylindrical guide surface.".format(rod.Label))
        rod_cylinders.append(max(found, key=lambda item: item["area"]))
    bore_radius = 0.5 * float(carriage_obj.BoreDiameter.Value)
    bore_cylinders = cylinders(carriage_obj.Shape, bore_radius, max(dimension_tol, 1e-6))
    if len(bore_cylinders) < 2:
        raise ValueError("Carriage B-rep does not expose both nominal cylindrical guide bores.")
    bore_cylinders = sorted(bore_cylinders, key=lambda item: item["area"], reverse=True)[:2]
    report, errors = [], []
    used_rods, used_bores = set(), set()
    max_angle = 0.0
    max_concentricity = 0.0
    measured_inner, measured_outer = [], []
    for index, bushing in enumerate(bushings, 1):
        surfaces = cylinders(bushing.Shape)
        if len(surfaces) < 2:
            errors.append("{}: inner/outer cylindrical surfaces could not both be measured".format(bushing.Label))
            continue
        inner = min(surfaces, key=lambda item: item["radius"])
        outer = max(surfaces, key=lambda item: item["radius"])
        rod_options = [(line_distance(inner, rod), i, rod)
                       for i, rod in enumerate(rod_cylinders) if i not in used_rods]
        bore_options = [(line_distance(outer, bore), i, bore)
                        for i, bore in enumerate(bore_cylinders) if i not in used_bores]
        if not rod_options or not bore_options:
            errors.append("{}: no unique matching rod/bore remains".format(bushing.Label))
            continue
        rod_error, rod_index, rod = min(rod_options, key=lambda item: item[0])
        bore_error, bore_index, bore = min(bore_options, key=lambda item: item[0])
        used_rods.add(rod_index)
        used_bores.add(bore_index)
        rod_angle = angle(inner, rod)
        bore_angle = angle(outer, bore)
        inner_clearance = inner["radius"] - rod["radius"]
        outer_clearance = bore["radius"] - outer["radius"]
        max_angle = max(max_angle, rod_angle, bore_angle)
        max_concentricity = max(max_concentricity, rod_error, bore_error)
        measured_inner.append(inner_clearance)
        measured_outer.append(outer_clearance)
        if rod_angle > angular_tol or bore_angle > angular_tol:
            errors.append("{}: axis angular mismatch (rod {:.6f} deg, bore {:.6f} deg)".format(
                bushing.Label, rod_angle, bore_angle))
        if rod_error > concentricity_tol or bore_error > concentricity_tol:
            errors.append("{}: concentricity mismatch (rod {:.6f} mm, bore {:.6f} mm)".format(
                bushing.Label, rod_error, bore_error))
        if abs(inner_clearance - float(bushing_group.InnerRadialClearance.Value)) > dimension_tol:
            errors.append("{}: measured inner radial clearance differs from stored design value".format(bushing.Label))
        if abs(outer_clearance - float(bushing_group.OuterRadialClearance.Value)) > dimension_tol:
            errors.append("{}: measured outer radial clearance differs from stored design value".format(bushing.Label))
        if inner_clearance < -dimension_tol or outer_clearance < -dimension_tol:
            errors.append("{}: negative radial clearance indicates geometric interference".format(bushing.Label))
        report.append(
            "{}: rod axis error={:.6f} deg, rod concentricity={:.6f} mm, "
            "inner clearance={:.6f} mm; bore axis error={:.6f} deg, "
            "bore concentricity={:.6f} mm, outer clearance={:.6f} mm".format(
                bushing.Label, rod_angle, rod_error, inner_clearance,
                bore_angle, bore_error, outer_clearance))
    if len(used_rods) != 2 or len(used_bores) != 2:
        errors.append("Not all rods and carriage bores were uniquely paired with bushings.")
    status = "fit-within-configured-tolerances" if not errors else "fit-geometry-mismatch"
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldBushingFitReport")
    result.Label = "Slider guide bushing fit report"
    report.extend(errors)
    for prop, typ, value in (
        ("CarriagePlate", "App::PropertyLink", carriage_obj),
        ("BushingSet", "App::PropertyLink", bushing_group),
        ("GuideLayout", "App::PropertyLink", layout),
        ("AngularToleranceDegrees", "App::PropertyFloat", angular_tol),
        ("ConcentricityTolerance", "App::PropertyLength", concentricity_tol),
        ("DimensionTolerance", "App::PropertyLength", dimension_tol),
        ("MaximumAxisErrorDegrees", "App::PropertyFloat", max_angle),
        ("MaximumConcentricityError", "App::PropertyLength", max_concentricity),
        ("MinimumMeasuredInnerClearance", "App::PropertyLength", min(measured_inner) if measured_inner else -1.0),
        ("MinimumMeasuredOuterClearance", "App::PropertyLength", min(measured_outer) if measured_outer else -1.0),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "B-rep cylinder fit check only; no tolerance stack, thermal growth, lubrication film, surface finish, wear, load, elastic deflection or running-condition validation."),
    ):
        result.addProperty(typ, prop, "WaxMold")
        setattr(result, prop, value)
    doc.recompute()
    return result


def analyze_slider_hardware_interference(doc, component_groups,
                                         required_clearance=0.0,
                                         volume_tolerance=1e-7):
    """Check all unique solid components in selected groups for pair interference.

    Nested groups are expanded and duplicate document objects are checked once.
    The routine reports geometric overlap and minimum pair separation only; it
    does not infer intended fits, preload, material behavior or load capacity.
    """
    if component_groups is None:
        raise ValueError("Select at least two slider hardware groups or components.")
    if not isinstance(component_groups, (list, tuple)):
        component_groups = [component_groups]
    clearance = float(required_clearance)
    tolerance = float(volume_tolerance)
    if clearance < 0 or tolerance < 0:
        raise ValueError("Clearance and volume tolerance cannot be negative.")

    components, seen = [], set()
    def collect(obj):
        if obj is None:
            return
        name = getattr(obj, "Name", None)
        if name and name in seen:
            return
        if name:
            seen.add(name)
        children = getattr(obj, "Group", None)
        if children is not None:
            for child in children:
                collect(child)
            return
        if not hasattr(obj, "Shape"):
            return
        shape = obj.Shape
        if shape is None or shape.isNull():
            return
        if not shape.isValid() or not shape.Solids:
            raise ValueError("Selected component {} has invalid or non-solid geometry.".format(
                getattr(obj, "Label", getattr(obj, "Name", "unknown"))))
        components.append(obj)

    for item in component_groups:
        collect(item)
    if len(components) < 2:
        raise ValueError("At least two unique solid components are required.")

    report = []
    collision_shapes = []
    minimum_separation = None
    collision_count = 0
    clearance_count = 0
    unavailable_count = 0
    for index, first in enumerate(components):
        for second in components[index + 1:]:
            label = "{} / {}".format(first.Label, second.Label)
            pair_clearance = clearance
            clearance_basis = "global-default"
            first_role = getattr(first, "ComponentRole", "")
            second_role = getattr(second, "ComponentRole", "")
            roles = {str(first_role), str(second_role)}
            if roles == {"guide-rod", "guide-bushing"}:
                rod = first if first_role == "guide-rod" else second
                bushing = first if first_role == "guide-bushing" else second
                if (getattr(rod, "GuideLayout", None) == getattr(bushing, "GuideLayout", None)
                        and getattr(rod, "GuideLayout", None) is not None):
                    pair_clearance = float(bushing.InnerRadialClearance.Value)
                    clearance_basis = "designed-rod-to-bushing-inner-fit"
            elif roles == {"guide-bushing", "slider-carriage"}:
                bushing = first if first_role == "guide-bushing" else second
                carriage = first if first_role == "slider-carriage" else second
                if getattr(bushing, "CarriagePlate", None) == carriage:
                    pair_clearance = float(bushing.OuterRadialClearance.Value)
                    clearance_basis = "designed-bushing-to-carriage-outer-fit"
            elif roles == {"guide-rod", "slider-carriage"}:
                rod = first if first_role == "guide-rod" else second
                carriage = first if first_role == "slider-carriage" else second
                if (getattr(rod, "GuideLayout", None) == getattr(carriage, "GuideLayout", None)
                        and getattr(rod, "GuideLayout", None) is not None):
                    pair_clearance = float(carriage.GuideBoreRadialClearance.Value)
                    clearance_basis = "designed-rod-to-carriage-bore-fit"
            elif roles in ({"guide-rod", "stop-collar"},
                           {"guide-rod", "split-stop-collar"}):
                rod = first if first_role == "guide-rod" else second
                collar = first if first_role in ("stop-collar", "split-stop-collar") else second
                if (getattr(rod, "GuideLayout", None) == getattr(collar, "GuideLayout", None)
                        and getattr(rod, "GuideLayout", None) is not None):
                    pair_clearance = float(collar.RodRadialClearance.Value)
                    clearance_basis = "designed-guide-rod-to-stop-collar-fit"
            elif roles == {"core-mount-flange", "core-mount-carriage"}:
                flange = first if first_role == "core-mount-flange" else second
                carriage = first if first_role == "core-mount-carriage" else second
                if getattr(flange, "MountCarriage", None) == carriage:
                    pair_clearance = 0.0
                    clearance_basis = "designed-flange-to-carriage-contact"
            boolean_ok = True
            try:
                common = first.Shape.common(second.Shape)
                overlap = float(common.Volume) if not common.isNull() else 0.0
            except Exception as exc:
                common, overlap = None, 0.0
                boolean_ok = False
                report.append("{}: Boolean common failed: {}".format(label, exc))
            try:
                distance = float(first.Shape.distToShape(second.Shape)[0])
            except Exception:
                distance = None
            if distance is not None:
                if minimum_separation is None or distance < minimum_separation:
                    minimum_separation = distance
            if overlap > tolerance:
                status = "collision"
                collision_count += 1
                if common is not None and not common.isNull():
                    collision_shapes.append(common)
            elif distance is None or not boolean_ok:
                status = "incomplete"
                unavailable_count += 1
            elif distance + 1e-7 < pair_clearance:
                status = "clearance-violation"
                clearance_count += 1
            else:
                status = "clear"
            report.append("{}: {}; overlap={:.9g} mm^3; separation={}; required={:.6f} mm ({})".format(
                label, status, overlap,
                "unavailable" if distance is None else "{:.6f} mm".format(distance),
                pair_clearance, clearance_basis))

    if collision_count:
        status = "collision"
    elif clearance_count:
        status = "clearance-violation"
    elif unavailable_count:
        status = "incomplete"
    else:
        status = "no-geometric-interference-detected"

    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldHardwareInterference")
    result.Label = "Slider hardware interference report"
    properties = (
        ("ComponentCount", "App::PropertyInteger", len(components)),
        ("PairCount", "App::PropertyInteger", len(components) * (len(components) - 1) // 2),
        ("RequiredClearance", "App::PropertyLength", clearance),
        ("VolumeTolerance", "App::PropertyFloat", tolerance),
        ("CollisionPairCount", "App::PropertyInteger", collision_count),
        ("ClearanceViolationPairCount", "App::PropertyInteger", clearance_count),
        ("UnavailablePairCount", "App::PropertyInteger", unavailable_count),
        ("MinimumPairSeparation", "App::PropertyLength",
         -1.0 if minimum_separation is None else minimum_separation),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "Geometric pair screening only; intended contact/fit classification, tolerances, preload, materials, strength, deflection, wear and operating loads are not evaluated."),
    )
    for prop, typ, value in properties:
        result.addProperty(typ, prop, "WaxMold")
        setattr(result, prop, value)
    if collision_shapes:
        marker = doc.addObject("Part::Feature", "WaxMoldHardwareCollisionMarkers")
        marker.Label = "Slider hardware collision markers"
        marker.Shape = Part.makeCompound(collision_shapes)
        marker.ViewObject.ShapeColor = (1.0, 0.0, 0.0)
        marker.ViewObject.Transparency = 35
        result.addObject(marker)
    doc.recompute()
    return result

def create_slider_motion_setup(doc, core_obj, home_position=0.0,
                               working_position=None, mechanical_minimum=0.0,
                               mechanical_maximum=None):
    """Create a validated motion-range configuration without moving geometry."""
    if core_obj is None or not hasattr(core_obj, "TravelDirection") or not hasattr(core_obj, "Travel"):
        raise ValueError("Select a generated WaxMold core with travel metadata.")
    stroke = float(core_obj.Travel.Value)
    home = float(home_position)
    working = stroke if working_position is None else float(working_position)
    lower = float(mechanical_minimum)
    upper = stroke if mechanical_maximum is None else float(mechanical_maximum)
    if stroke <= 0 or lower < 0 or upper > stroke or lower >= upper:
        raise ValueError("Mechanical limits must satisfy 0 <= minimum < maximum <= core travel.")
    if not (lower <= home <= upper and lower <= working <= upper):
        raise ValueError("Home and working positions must lie inside mechanical limits.")
    if home == working:
        raise ValueError("Home and working positions must be different.")
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderMotionSetup")
    group.Label = "Slider motion setup — {}".format(core_obj.Label)
    properties = (
        ("CoreInsert", "App::PropertyLink", core_obj),
        ("TravelDirection", "App::PropertyVector", normalized(core_obj.TravelDirection)),
        ("AvailableStroke", "App::PropertyLength", stroke),
        ("MechanicalMinimum", "App::PropertyLength", lower),
        ("MechanicalMaximum", "App::PropertyLength", upper),
        ("HomePosition", "App::PropertyLength", home),
        ("WorkingPosition", "App::PropertyLength", working),
        ("OperatingTravel", "App::PropertyLength", abs(working-home)),
        ("MotionStatus", "App::PropertyString",
         "Position configuration only; physical stops, sensors, actuator and force limits are not modelled."),
    )
    for prop, typ, value in properties:
        group.addProperty(typ, prop, "WaxMold")
        setattr(group, prop, value)
    doc.recompute()
    return group


def _make_translation_swept_envelope(shape, direction, start_position, end_position):
    """Build the exact linear-translation sweep of every solid in shape."""
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid source shape is required for a translation sweep.")
    solids = list(shape.Solids)
    if not solids:
        raise ValueError("Translation sweep requires at least one solid.")
    delta = direction * (float(end_position) - float(start_position))
    swept_solids = []
    for solid in solids:
        moved = solid.copy()
        moved.translate(direction * float(start_position))
        swept = moved.extrude(delta)
        if swept.isNull() or not swept.isValid() or not swept.Solids:
            raise RuntimeError("OpenCascade did not produce a valid swept solid.")
        swept_solids.extend(swept.Solids)
    envelope = Part.makeCompound(swept_solids)
    if envelope.isNull() or not envelope.isValid() or not envelope.Solids:
        raise RuntimeError("Translation swept envelope is invalid.")
    return envelope


def analyze_slider_assembly_motion(doc, moving_group, fixed_group,
                                   sample_count=21, required_clearance=0.0,
                                   volume_tolerance=1e-7, motion_setup=None,
                                   check_fixed_fixed=False):
    """Analyze a slider translated linearly along one fixed direction.

    Moving/fixed interference is checked against exact linear swept solids,
    not sparse position samples. Moving/moving and fixed/fixed relationships
    are invariant under the common rigid translation and are checked once.
    The first issue location is refined by binary search on the swept prefix.
    """
    if moving_group is None or fixed_group is None or moving_group == fixed_group:
        raise ValueError("Two distinct moving-assembly and fixed-frame groups are required.")

    def unique_shapes(group_obj):
        result, seen = [], set()
        for obj in _flatten_group_shapes(group_obj):
            if obj.Name not in seen:
                seen.add(obj.Name)
                result.append(obj)
        return result

    moving = unique_shapes(moving_group)
    fixed = unique_shapes(fixed_group)
    if not moving or not fixed:
        raise ValueError("Both groups must contain at least one valid shape object.")
    core = getattr(moving_group, "CoreInsert", None)
    if core is None:
        core = next((obj for obj in moving
                     if hasattr(obj, "TravelDirection") and hasattr(obj, "Travel")), None)
    if core is None:
        raise ValueError("Moving group must link to or contain a generated WaxMold core.")
    direction = normalized(core.TravelDirection)
    stroke = float(core.Travel.Value)
    start_position, end_position = 0.0, stroke
    if motion_setup is not None:
        if getattr(motion_setup, "CoreInsert", None) != core:
            raise ValueError("Motion setup belongs to a different core insert.")
        start_position = float(motion_setup.HomePosition.Value)
        end_position = float(motion_setup.WorkingPosition.Value)
        lower = float(motion_setup.MechanicalMinimum.Value)
        upper = float(motion_setup.MechanicalMaximum.Value)
        if not all(math.isfinite(value) for value in
                   (lower, upper, start_position, end_position)):
            raise ValueError("Motion setup positions and mechanical limits must be finite.")
        if lower > upper:
            raise ValueError("Motion setup mechanical minimum exceeds its maximum.")
        if not (lower <= start_position <= upper and lower <= end_position <= upper):
            raise ValueError("Motion setup positions exceed its mechanical limits.")

    refinement_iterations = int(sample_count)
    clearance = float(required_clearance)
    tolerance = float(volume_tolerance)
    if not all(math.isfinite(value) for value in
               (stroke, start_position, end_position, clearance, tolerance)):
        raise ValueError("Stroke, motion positions and tolerances must be finite.")
    if (stroke <= 0 or refinement_iterations < 1 or clearance < 0 or
            tolerance < 0 or start_position == end_position):
        raise ValueError("Stroke must be positive, refinement iterations at least 1, and tolerances non-negative.")
    if set(obj.Name for obj in moving).intersection(obj.Name for obj in fixed):
        raise ValueError("An object cannot belong to both moving and fixed groups.")

    minimum_distances = {
        "moving-fixed": None,
        "moving-moving": None,
        "fixed-fixed": None,
    }
    counts = {
        "moving-fixed": {"collision": 0, "clearance": 0, "unavailable": 0},
        "moving-moving": {"collision": 0, "clearance": 0, "unavailable": 0},
        "fixed-fixed": {"collision": 0, "clearance": 0, "unavailable": 0},
    }
    tested_pairs = 0
    first_issue_position = None
    first_issue_category = ""
    worst_pair = ""
    report_lines = []
    collision_shapes = []

    def inspect_pair(shape_a, shape_b, label, position, category, record_marker=True):
        nonlocal tested_pairs, first_issue_position, first_issue_category, worst_pair
        tested_pairs += 1
        boolean_ok = True
        try:
            common = shape_a.common(shape_b)
            overlap = float(common.Volume) if not common.isNull() else 0.0
        except Exception as exc:
            boolean_ok = False
            common, overlap = None, 0.0
            report_lines.append("Boolean common failed for {} at {:.4f} mm: {}".format(
                label, position, exc))
        try:
            distance = float(shape_a.distToShape(shape_b)[0])
        except Exception:
            distance = None
        if distance is not None:
            current_minimum = minimum_distances[category]
            if current_minimum is None or distance < current_minimum:
                minimum_distances[category] = distance
        if overlap > tolerance:
            counts[category]["collision"] += 1
            if first_issue_position is None:
                first_issue_position, first_issue_category, worst_pair = position, category, label
            if record_marker and common is not None and not common.isNull():
                collision_shapes.append(common)
            return "collision"
        if distance is None or not boolean_ok:
            counts[category]["unavailable"] += 1
            report_lines.append("Incomplete geometry check at {:.4f} mm: {}".format(position, label))
            return "distance-unavailable"
        if distance + 1e-7 < clearance:
            counts[category]["clearance"] += 1
            if first_issue_position is None:
                first_issue_position, first_issue_category, worst_pair = position, category, label
            return "clearance-violation"
        return "clear"

    def earliest_issue(shape, obstacle, category):
        """Return earliest prefix position at which collision/clearance occurs."""
        def issue_at(position):
            if abs(position - start_position) <= 1e-12:
                candidate = shape.copy()
                candidate.translate(direction * start_position)
            else:
                candidate = _make_translation_swept_envelope(
                    shape, direction, start_position, position)
            try:
                common = candidate.common(obstacle)
                volume = float(common.Volume) if not common.isNull() else 0.0
            except Exception:
                return None
            if volume > tolerance:
                return True
            try:
                distance = float(candidate.distToShape(obstacle)[0])
            except Exception:
                return None
            return distance + 1e-7 < clearance

        initial = issue_at(start_position)
        if initial is None:
            return None
        if initial:
            return start_position
        low, high = start_position, end_position
        for unused in range(refinement_iterations):
            middle = (low + high) * 0.5
            result = issue_at(middle)
            if result is None:
                return None
            if result:
                high = middle
            else:
                low = middle
        return high

    # Shared translation leaves moving/moving relative positions unchanged.
    for index, first in enumerate(moving):
        for second in moving[index + 1:]:
            inspect_pair(first.Shape, second.Shape,
                         "{} / {}".format(first.Label, second.Label),
                         start_position, "moving-moving")

    if check_fixed_fixed:
        for index, first in enumerate(fixed):
            for second in fixed[index + 1:]:
                inspect_pair(first.Shape, second.Shape,
                             "{} / {}".format(first.Label, second.Label),
                             start_position, "fixed-fixed")

    swept_envelopes = []
    for moving_obj in moving:
        try:
            envelope = _make_translation_swept_envelope(
                moving_obj.Shape, direction, start_position, end_position)
            swept_envelopes.append((moving_obj, envelope))
        except Exception as exc:
            counts["moving-fixed"]["unavailable"] += len(fixed)
            report_lines.append("Could not build swept envelope for {}: {}".format(
                moving_obj.Label, exc))
            continue
        for fixed_obj in fixed:
            label = "{} / {}".format(moving_obj.Label, fixed_obj.Label)
            outcome = inspect_pair(
                envelope, fixed_obj.Shape, label, end_position, "moving-fixed")
            if outcome in ("collision", "clearance-violation"):
                position = earliest_issue(
                    moving_obj.Shape, fixed_obj.Shape, "moving-fixed")
                if position is None:
                    report_lines.append(
                        "First issue position could not be refined for {}".format(label))
                elif position is not None:
                    candidate_fraction = ((position - start_position) /
                                           (end_position - start_position))
                    current_fraction = (
                        (first_issue_position - start_position) /
                        (end_position - start_position)
                        if first_issue_position is not None else None)
                    if (current_fraction is None or
                            (first_issue_category == "moving-fixed" and
                             candidate_fraction < current_fraction)):
                        first_issue_position = position
                        first_issue_category = "moving-fixed"
                        worst_pair = label
                report_lines.append(
                    "Swept-path issue: {} at approximately {:.6f} mm".format(
                        label, position if position is not None else end_position))

    collision_count = sum(counts[key]["collision"] for key in counts)
    clearance_count = sum(counts[key]["clearance"] for key in counts)
    unavailable_count = sum(counts[key]["unavailable"] for key in counts)
    if collision_count:
        status = "collision"
    elif clearance_count:
        status = "clearance-violation"
    elif unavailable_count:
        status = "incomplete-swept-check"
    else:
        status = "clear-over-linear-swept-path"

    report_lines.insert(0, "Motion analysis status: {}".format(status))
    report_lines.insert(1, "Available stroke: {:.4f} mm; analyzed range: {:.4f} to {:.4f} mm".format(
        stroke, start_position, end_position))
    report_lines.insert(2, "Moving shapes: {}; fixed shapes: {}".format(len(moving), len(fixed)))
    report_lines.insert(3, "Moving/fixed exact linear sweeps: {} pairs, {} collisions, {} clearance violations, {} unavailable".format(
        len(moving) * len(fixed), counts["moving-fixed"]["collision"],
        counts["moving-fixed"]["clearance"], counts["moving-fixed"]["unavailable"]))
    report_lines.insert(4, "Moving/moving: {} checks, {} collisions, {} clearance violations, {} unavailable".format(
        len(moving) * (len(moving) - 1) // 2, counts["moving-moving"]["collision"],
        counts["moving-moving"]["clearance"], counts["moving-moving"]["unavailable"]))
    report_lines.insert(5, "Fixed/fixed enabled: {}; {} checks, {} collisions, {} clearance violations, {} unavailable".format(
        bool(check_fixed_fixed),
        len(fixed) * (len(fixed) - 1) // 2 if check_fixed_fixed else 0,
        counts["fixed-fixed"]["collision"], counts["fixed-fixed"]["clearance"],
        counts["fixed-fixed"]["unavailable"]))
    report_lines.insert(6, "Total geometry checks: {}; collisions: {}; clearance violations: {}; unavailable: {}".format(
        tested_pairs, collision_count, clearance_count, unavailable_count))
    report_lines.insert(7, "Minimum moving/fixed swept-path separation: {}".format(
        "unavailable" if minimum_distances["moving-fixed"] is None else
        "{:.6f} mm".format(minimum_distances["moving-fixed"])))
    report_lines.insert(8, "Minimum moving/moving separation: {}".format(
        "unavailable" if minimum_distances["moving-moving"] is None else
        "{:.6f} mm".format(minimum_distances["moving-moving"])))
    report_lines.insert(9, "Minimum fixed/fixed separation: {}".format(
        "not checked" if not check_fixed_fixed else
        ("unavailable" if minimum_distances["fixed-fixed"] is None else
         "{:.6f} mm".format(minimum_distances["fixed-fixed"]))))
    report_lines.insert(10, "First issue: {}".format(
        "none" if first_issue_position is None else
        "{:.6f} mm - {} - {}".format(
            first_issue_position, first_issue_category, worst_pair)))
    report_lines.append(
        "Moving/fixed path uses exact OpenCascade linear extrusion of source solids; no rotation or deformation is modeled.")
    report_lines.append(
        "First issue position is binary-refined; its accuracy depends on the configured refinement iteration count.")

    result_group = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderMotionAnalysis")
    result_group.Label = "Slider motion analysis - {}".format(moving_group.Label)
    properties = (
        ("MovingAssembly", "App::PropertyLink", moving_group),
        ("FixedFrame", "App::PropertyLink", fixed_group),
        ("CoreInsert", "App::PropertyLink", core),
        ("TravelDirection", "App::PropertyVector", direction),
        ("StrokeLength", "App::PropertyLength", stroke),
        ("StartPosition", "App::PropertyLength", start_position),
        ("EndPosition", "App::PropertyLength", end_position),
        ("MotionSetup", "App::PropertyLink", motion_setup),
        ("PositionRefinementIterations", "App::PropertyInteger", refinement_iterations),
        ("RequiredClearance", "App::PropertyLength", clearance),
        ("MovingShapeCount", "App::PropertyInteger", len(moving)),
        ("FixedShapeCount", "App::PropertyInteger", len(fixed)),
        ("PairCheckCount", "App::PropertyInteger", tested_pairs),
        ("MovingFixedCollisionCount", "App::PropertyInteger", counts["moving-fixed"]["collision"]),
        ("MovingMovingPairCount", "App::PropertyInteger", len(moving) * (len(moving) - 1) // 2),
        ("MovingMovingCollisionCount", "App::PropertyInteger", counts["moving-moving"]["collision"]),
        ("MovingMovingClearanceViolationCount", "App::PropertyInteger", counts["moving-moving"]["clearance"]),
        ("FixedFixedCheckEnabled", "App::PropertyBool", bool(check_fixed_fixed)),
        ("FixedFixedCollisionCount", "App::PropertyInteger", counts["fixed-fixed"]["collision"]),
        ("CollisionEventCount", "App::PropertyInteger", collision_count),
        ("ClearanceViolationCount", "App::PropertyInteger", clearance_count),
        ("DistanceUnavailableCount", "App::PropertyInteger", unavailable_count),
        ("MinimumSweptPathClearance", "App::PropertyLength",
         -1.0 if minimum_distances["moving-fixed"] is None else minimum_distances["moving-fixed"]),
        ("MinimumMovingMovingSeparation", "App::PropertyLength",
         -1.0 if minimum_distances["moving-moving"] is None else minimum_distances["moving-moving"]),
        ("MinimumFixedFixedSeparation", "App::PropertyLength",
         -1.0 if minimum_distances["fixed-fixed"] is None else minimum_distances["fixed-fixed"]),
        ("MinimumOverallSeparation", "App::PropertyLength",
         -1.0 if all(value is None for value in minimum_distances.values()) else
         min(value for value in minimum_distances.values() if value is not None)),
        ("FirstIssuePosition", "App::PropertyLength",
         -1.0 if first_issue_position is None else first_issue_position),
        ("FirstIssueCategory", "App::PropertyString", first_issue_category),
        ("WorstPair", "App::PropertyString", worst_pair),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", report_lines),
        ("AnalysisLimitation", "App::PropertyString",
         "Moving/fixed checks use exact linear translation sweeps of rigid solids; no rotation, deformation, dynamics, continuous multi-axis kinematics or contact mechanics are modeled."),
    )
    for prop, typ, value in properties:
        result_group.addProperty(typ, prop, "WaxMold")
        setattr(result_group, prop, value)
    if collision_shapes:
        marker = doc.addObject("Part::Feature", "WaxMoldSliderCollisionMarkers")
        marker.Label = "Slider collision markers"
        marker.Shape = Part.makeCompound(collision_shapes)
        marker.ViewObject.ShapeColor = (1.0, 0.05, 0.05)
        marker.ViewObject.Transparency = 35
        result_group.addObject(marker)
    doc.recompute()
    return result_group

def create_slider_assembly_snapshot(doc, component_objects, mode="assembled",
                                    explode_distance=20.0):
    """Create non-associative display copies of selected slider components.

    Source document objects are never moved or modified. The resulting group is
    a visual snapshot, not a constraint-based or kinematic assembly.
    """
    components = list(component_objects or [])
    if len(components) < 2:
        raise ValueError("Select at least two slider components.")
    if mode not in ("assembled", "exploded"):
        raise ValueError("Snapshot mode must be 'assembled' or 'exploded'.")
    distance = float(explode_distance)
    if distance < 0 or (mode == "exploded" and distance <= 0):
        raise ValueError("Explode distance must be positive for an exploded snapshot.")
    unique = []
    names = set()
    for obj in components:
        if obj is None or getattr(obj, "Name", None) in names:
            continue
        if not hasattr(obj, "Shape") or obj.Shape.isNull() or not obj.Shape.isValid():
            raise ValueError("Every selected component must have a valid Shape.")
        if not obj.Shape.Solids:
            raise ValueError("Every selected component must contain at least one solid.")
        names.add(obj.Name)
        unique.append(obj)
    if len(unique) < 2:
        raise ValueError("Select at least two distinct valid components.")

    centers = [obj.Shape.BoundBox.Center for obj in unique]
    assembly_center = App.Vector(
        sum(point.x for point in centers) / len(centers),
        sum(point.y for point in centers) / len(centers),
        sum(point.z for point in centers) / len(centers))
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderSnapshot")
    group.Label = "Slider {} snapshot".format(mode)
    for prop, typ, value in (
        ("SnapshotMode", "App::PropertyEnumeration", mode),
        ("ComponentCount", "App::PropertyInteger", len(unique)),
        ("ExplodeDistance", "App::PropertyLength", distance if mode == "exploded" else 0.0),
        ("Associative", "App::PropertyBool", False),
        ("SnapshotStatus", "App::PropertyString",
         "Display-only shape copies. Source objects are unchanged; no assembly constraints or kinematics."),
    ):
        group.addProperty(typ, prop, "WaxMold")
        if prop == "SnapshotMode":
            setattr(group, prop, ["assembled", "exploded"])
            group.SnapshotMode = mode
        else:
            setattr(group, prop, value)

    for index, source in enumerate(unique):
        shape = source.Shape.copy()
        offset = App.Vector(0, 0, 0)
        if mode == "exploded":
            radial = centers[index] - assembly_center
            if radial.Length < 1e-7:
                radial = App.Vector(0, 0, 1 if index % 2 == 0 else -1)
            radial.normalize()
            offset = radial * distance
            shape.translate(offset)
        copy_obj = doc.addObject("Part::Feature", "WaxMoldSnapshotPart")
        copy_obj.Label = "{} [{}]".format(source.Label, mode)
        copy_obj.Shape = shape
        copy_obj.addProperty("App::PropertyLink", "SourceComponent", "WaxMold")
        copy_obj.SourceComponent = source
        copy_obj.addProperty("App::PropertyVector", "VisualOffset", "WaxMold")
        copy_obj.VisualOffset = offset
        copy_obj.addProperty("App::PropertyString", "SnapshotRole", "WaxMold")
        copy_obj.SnapshotRole = "display-copy"
        try:
            copy_obj.ViewObject.ShapeColor = source.ViewObject.ShapeColor
        except Exception:
            pass
        group.addObject(copy_obj)
    doc.recompute()
    return group


def create_slider_motion_state_snapshots(doc, moving_group, fixed_group,
                                         core_obj, motion_setup=None):
    """Create independent closed/open display states for a slider mechanism.

    All moving leaf shapes are translated together along the core travel axis;
    fixed leaf shapes remain at their source coordinates. Source objects are
    never modified. The two states are static shape snapshots, not animation.
    """
    if moving_group is None or fixed_group is None or moving_group == fixed_group:
        raise ValueError("Distinct moving and fixed groups are required.")
    if core_obj is None or not hasattr(core_obj, "TravelDirection") or not hasattr(core_obj, "Travel"):
        raise ValueError("A generated WaxMold core is required.")
    moving = _flatten_group_shapes(moving_group)
    fixed = _flatten_group_shapes(fixed_group)
    if not moving or not fixed:
        raise ValueError("Both moving and fixed groups must contain valid shape objects.")
    if core_obj not in moving and getattr(moving_group, "CoreInsert", None) != core_obj:
        raise ValueError("The selected core must belong to the moving assembly.")
    direction = normalized(core_obj.TravelDirection)
    stroke = float(core_obj.Travel.Value)
    home, working = 0.0, stroke
    if motion_setup is not None:
        if getattr(motion_setup, "CoreInsert", None) != core_obj:
            raise ValueError("Motion setup belongs to a different core.")
        home = float(motion_setup.HomePosition.Value)
        working = float(motion_setup.WorkingPosition.Value)
        lower = float(motion_setup.MechanicalMinimum.Value)
        upper = float(motion_setup.MechanicalMaximum.Value)
        if not (lower <= home <= upper and lower <= working <= upper):
            raise ValueError("Configured state positions exceed mechanical limits.")
    if stroke <= 0 or home == working or min(home, working) < 0 or max(home, working) > stroke:
        raise ValueError("Home and working positions must be distinct and within available travel.")

    root = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderMotionStates")
    root.Label = "Slider motion states — {}".format(core_obj.Label)
    for prop, typ, value in (
        ("MovingAssembly", "App::PropertyLink", moving_group),
        ("FixedFrame", "App::PropertyLink", fixed_group),
        ("CoreInsert", "App::PropertyLink", core_obj),
        ("MotionSetup", "App::PropertyLink", motion_setup),
        ("TravelDirection", "App::PropertyVector", direction),
        ("HomePosition", "App::PropertyLength", home),
        ("WorkingPosition", "App::PropertyLength", working),
        ("StateStatus", "App::PropertyString",
         "Static geometry snapshots only; no time-based animation, constraints, actuator or dynamics."),
    ):
        root.addProperty(typ, prop, "WaxMold")
        setattr(root, prop, value)

    def make_state(state_name, displacement):
        state = doc.addObject("App::DocumentObjectGroup", "WaxMoldSlider" + state_name)
        state.Label = "Slider — " + state_name
        state.addProperty("App::PropertyLength", "Displacement", "WaxMold")
        state.Displacement = displacement
        state.addProperty("App::PropertyString", "StateRole", "WaxMold")
        state.StateRole = state_name.lower()
        translation = direction * displacement
        for source, is_moving in [(obj, True) for obj in moving] + [(obj, False) for obj in fixed]:
            shape = source.Shape.copy()
            if is_moving and abs(displacement) > 1e-12:
                shape.translate(translation)
            part = doc.addObject("Part::Feature", "WaxMoldMotionStatePart")
            part.Label = "{} — {}".format(source.Label, state_name)
            part.Shape = shape
            part.addProperty("App::PropertyLink", "SourceComponent", "WaxMold")
            part.SourceComponent = source
            part.addProperty("App::PropertyBool", "MovesWithSlider", "WaxMold")
            part.MovesWithSlider = is_moving
            part.addProperty("App::PropertyLength", "AppliedDisplacement", "WaxMold")
            part.AppliedDisplacement = displacement if is_moving else 0.0
            try:
                part.ViewObject.ShapeColor = source.ViewObject.ShapeColor
            except Exception:
                pass
            state.addObject(part)
        root.addObject(state)
        return state

    home_state = make_state("HomeClosed", home)
    working_state = make_state("WorkingOpen", working)
    root.addProperty("App::PropertyLink", "HomeState", "WaxMold")
    root.HomeState = home_state
    root.addProperty("App::PropertyLink", "WorkingState", "WaxMold")
    root.WorkingState = working_state
    doc.recompute()
    return root



def create_slider_motion_preview(doc, moving_group, fixed_group, core_obj,
                                 motion_setup=None):
    """Create live-preview display copies without altering source components.

    The GUI owns animation timing and updates only these display-copy Shapes.
    This is visualization, not a solver, actuator model or collision interlock.
    """
    if moving_group is None or fixed_group is None or moving_group == fixed_group:
        raise ValueError("Distinct moving and fixed groups are required.")
    if core_obj is None or not hasattr(core_obj, "TravelDirection") or not hasattr(core_obj, "Travel"):
        raise ValueError("Select a generated WaxMold core.")
    moving = _flatten_group_shapes(moving_group)
    fixed = _flatten_group_shapes(fixed_group)
    if not moving or not fixed:
        raise ValueError("Moving and fixed groups must both contain solid components.")
    if core_obj not in moving and getattr(moving_group, "CoreInsert", None) != core_obj:
        raise ValueError("The core must belong to the moving assembly.")
    direction = normalized(core_obj.TravelDirection)
    stroke = float(core_obj.Travel.Value)
    home, working = 0.0, stroke
    if motion_setup is not None:
        if getattr(motion_setup, "CoreInsert", None) != core_obj:
            raise ValueError("Motion setup belongs to a different core.")
        home = float(motion_setup.HomePosition.Value)
        working = float(motion_setup.WorkingPosition.Value)
        lower = float(motion_setup.MechanicalMinimum.Value)
        upper = float(motion_setup.MechanicalMaximum.Value)
        if not (lower <= home <= upper and lower <= working <= upper):
            raise ValueError("Configured positions exceed mechanical limits.")
    if stroke <= 0 or home == working or min(home, working) < 0 or max(home, working) > stroke:
        raise ValueError("Home and working positions must be distinct and within core travel.")

    preview = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderLivePreview")
    preview.Label = "Slider live motion preview"
    metadata = (
        ("MovingAssembly", "App::PropertyLink", moving_group),
        ("FixedFrame", "App::PropertyLink", fixed_group),
        ("CoreInsert", "App::PropertyLink", core_obj),
        ("MotionSetup", "App::PropertyLink", motion_setup),
        ("TravelDirection", "App::PropertyVector", direction),
        ("HomePosition", "App::PropertyLength", home),
        ("WorkingPosition", "App::PropertyLength", working),
        ("CurrentPosition", "App::PropertyLength", home),
        ("PreviewStatus", "App::PropertyString",
         "Display copies only. No continuous collision detection, dynamics or safety interlock."),
    )
    for prop, typ, value in metadata:
        preview.addProperty(typ, prop, "WaxMold")
        setattr(preview, prop, value)

    for source, is_moving in ([(obj, True) for obj in moving] +
                              [(obj, False) for obj in fixed]):
        display = doc.addObject("Part::Feature", "WaxMoldLivePreviewPart")
        display.Label = "{} [motion preview]".format(source.Label)
        display.Shape = source.Shape.copy()
        display.addProperty("App::PropertyLink", "SourceComponent", "WaxMold")
        display.SourceComponent = source
        display.addProperty("App::PropertyBool", "MovesWithSlider", "WaxMold")
        display.MovesWithSlider = is_moving
        try:
            display.ViewObject.ShapeColor = source.ViewObject.ShapeColor
            display.ViewObject.LineColor = source.ViewObject.LineColor
        except Exception:
            pass
        preview.addObject(display)
    doc.recompute()
    return preview



def analyze_core_removal_serviceability(doc, core_obj, removal_direction,
                                        removal_distance, obstacles=None,
                                        fastener_group=None,
                                        engagement_zone=1.0,
                                        volume_tolerance=1e-7):
    """Screen whether a core can be translated out after its mount fasteners are removed.

    The core's complete solid geometry is swept along one straight removal
    vector. The initial engagement zone is excluded to avoid counting the
    nominal seated/mating region as an obstruction. All supplied obstacle
    geometry is treated as remaining in place.
    """
    if core_obj is None or not hasattr(core_obj, "Shape"):
        raise ValueError("Select a solid core insert.")
    shape = core_obj.Shape
    if shape is None or shape.isNull() or not shape.isValid() or not shape.Solids:
        raise ValueError("Core insert must contain valid solid geometry.")
    direction = normalized(removal_direction)
    distance = float(removal_distance)
    engagement = float(engagement_zone)
    tolerance = float(volume_tolerance)
    if distance <= 0 or engagement < 0 or engagement >= distance or tolerance < 0:
        raise ValueError("Removal distance must be positive; engagement must be non-negative and shorter than the distance.")
    fasteners = []
    if fastener_group is not None:
        group_items = list(getattr(fastener_group, "Group", []))
        bolts = [item for item in group_items
                 if getattr(item, "ComponentRole", "") == "core-mount-bolt"]
        nuts = [item for item in group_items
                if getattr(item, "ComponentRole", "") == "core-mount-nut"]
        if len(bolts) != 4 or len(nuts) != 4:
            raise ValueError("Optional fastener group must contain four core-mount bolts and four nuts.")
        fasteners = bolts + nuts
        if any(item.Shape.isNull() or not item.Shape.isValid() or
               not item.Shape.Solids for item in fasteners):
            raise ValueError("Every core-mount fastener must have valid solid geometry.")

    swept_solids = []
    for solid in shape.Solids:
        start = solid.copy()
        start.translate(direction * engagement)
        swept = start.extrude(direction * (distance - engagement))
        if swept.isNull() or not swept.isValid() or not swept.Solids:
            raise RuntimeError("Core removal swept envelope is invalid.")
        swept_solids.append(swept)
    envelope = Part.makeCompound(swept_solids)
    if envelope.isNull() or not envelope.isValid():
        raise RuntimeError("Core removal envelope compound is invalid.")

    obstacle_objects, seen = [], set()
    def collect(obj):
        if obj is None or obj == core_obj or obj == fastener_group:
            return
        name = getattr(obj, "Name", None)
        if name and name in seen:
            return
        if name:
            seen.add(name)
        children = getattr(obj, "Group", None)
        if children is not None:
            for child in children:
                collect(child)
            return
        if not hasattr(obj, "Shape"):
            return
        obstacle_shape = obj.Shape
        if obstacle_shape is None or obstacle_shape.isNull():
            return
        if not obstacle_shape.isValid() or not obstacle_shape.Solids:
            raise ValueError("Obstacle {} must contain valid solid geometry.".format(
                getattr(obj, "Label", getattr(obj, "Name", "unknown"))))
        obstacle_objects.append(obj)
    for item in obstacles or []:
        collect(item)

    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldCoreRemovalServiceReport")
    result.Label = "Core removal / serviceability analysis"
    envelope_obj = doc.addObject("Part::Feature", "WaxMoldCoreRemovalEnvelope")
    envelope_obj.Label = "Core removal swept envelope"
    envelope_obj.Shape = envelope
    envelope_obj.ViewObject.ShapeColor = (0.95, 0.62, 0.12)
    envelope_obj.ViewObject.Transparency = 82
    envelope_obj.addProperty("App::PropertyLink", "CoreInsert", "WaxMold")
    envelope_obj.CoreInsert = core_obj
    envelope_obj.addProperty("App::PropertyVector", "RemovalDirection", "WaxMold")
    envelope_obj.RemovalDirection = direction
    envelope_obj.addProperty("App::PropertyLength", "RemovalDistance", "WaxMold")
    envelope_obj.RemovalDistance = distance
    result.addObject(envelope_obj)

    report, markers = [], []
    blocked, unavailable = 0, 0
    for obstacle in obstacle_objects:
        try:
            common = envelope.common(obstacle.Shape)
            overlap = float(common.Volume) if not common.isNull() else 0.0
        except Exception as exc:
            unavailable += 1
            report.append("{}: Boolean check unavailable: {}".format(obstacle.Label, exc))
            continue
        if overlap > tolerance:
            blocked += 1
            report.append("{}: REMOVAL PATH BLOCKED (overlap {:.6f} mm^3).".format(
                obstacle.Label, overlap))
            if not common.isNull():
                markers.append(common)
        else:
            report.append("{}: no volumetric obstruction detected.".format(obstacle.Label))
    if markers:
        marker = doc.addObject("Part::Feature", "WaxMoldCoreRemovalBlockers")
        marker.Label = "Core removal obstruction markers"
        marker.Shape = Part.makeCompound(markers)
        marker.ViewObject.ShapeColor = (1.0, 0.0, 0.0)
        marker.ViewObject.Transparency = 25
        result.addObject(marker)
    if blocked:
        status = "core-removal-blocked"
    elif unavailable:
        status = "incomplete"
    else:
        status = "core-removal-clear"
    if fastener_group is not None:
        report.insert(0, "Precondition: all four mount bolts and four nuts are assumed removed; their extraction is not simulated.")
    else:
        report.insert(0, "Precondition: remove all core-mount fasteners before attempting extraction.")
    report.append("Only the supplied obstacle objects were checked.")
    for prop, typ, value in (
        ("CoreInsert", "App::PropertyLink", core_obj),
        ("FastenerGroup", "App::PropertyLink", fastener_group),
        ("RemovalDirection", "App::PropertyVector", direction),
        ("RemovalDistance", "App::PropertyLength", distance),
        ("EngagementZone", "App::PropertyLength", engagement),
        ("ObstacleCount", "App::PropertyInteger", len(obstacle_objects)),
        ("BlockedObstacleCount", "App::PropertyInteger", blocked),
        ("UnavailableCheckCount", "App::PropertyInteger", unavailable),
        ("FastenerCountAssumedRemoved", "App::PropertyInteger", len(fasteners)),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "Rigid straight-line translation only. Assumes mounting fasteners have already been removed. Does not simulate loosening, tool access, lifting, rotation, multi-axis extraction, flexible parts, temporary supports, operator handling or alternative service sequences."),
    ):
        result.addProperty(typ, prop, "WaxMold")
        setattr(result, prop, value)
    doc.recompute()
    return result




def _make_cutter_access_envelope(direction, tip_point, reach, radius,
                                 profile="flat", corner_radius=0.0):
    """Build a simplified final-position cutter body for access screening."""
    profile = str(profile).strip().lower().replace("_", "-")
    if profile not in ("flat", "ball", "bullnose"):
        raise ValueError("Cutter profile must be flat, ball or bullnose.")
    reach, radius, corner_radius = map(float, (reach, radius, corner_radius))
    if reach <= 0 or radius <= 0:
        raise ValueError("Cutter reach and radius must be positive.")
    start = tip_point - direction * reach
    if profile == "flat":
        return Part.makeCylinder(radius, reach, start, direction)
    if profile == "ball":
        if reach < radius:
            raise ValueError("Reach must be at least the ball radius.")
        ball_center = tip_point - direction * radius
        shaft_length = reach - radius
        parts = []
        if shaft_length > 1e-7:
            parts.append(Part.makeCylinder(radius, shaft_length, start, direction))
        parts.append(Part.makeSphere(radius, ball_center))
        cutter = parts[0] if len(parts) == 1 else parts[0].fuse(parts[1])
    else:
        if corner_radius <= 0 or corner_radius >= radius:
            raise ValueError("Bullnose corner radius must be greater than zero and smaller than cutter radius.")
        shaft_radius = radius - corner_radius
        shaft = Part.makeCylinder(shaft_radius, reach, start, direction)
        torus_center = tip_point - direction * corner_radius
        nose = Part.makeTorus(shaft_radius, corner_radius,
                              torus_center, direction)
        cutter = shaft.fuse(nose)
    if cutter.isNull() or not cutter.isValid():
        raise ValueError("Cutter profile envelope is invalid.")
    return cutter


def create_helical_flute_centerline_preview(
        doc, machining_report, flute_count=2, helix_pitch=20.0,
        centerline_radius=None):
    """Create visual helical flute centerlines for a machining-access report.

    These are reference curves only, not swept flute grooves or cutting solids.
    The machining-access analysis continues to use its conservative cutter
    envelope and never treats the spaces between flute curves as free space.
    """
    if (machining_report is None or
            not hasattr(machining_report, "PreviewTipPoint") or
            not hasattr(machining_report, "PreviewSampleAvailable") or
            not machining_report.PreviewSampleAvailable):
        raise ValueError("Select a machining-access report with a valid preview sample.")
    count = int(flute_count)
    pitch = float(helix_pitch)
    length = float(machining_report.FluteLength.Value)
    diameter = float(machining_report.ToolDiameter.Value)
    axis = normalized(machining_report.PreviewDirection)
    start = machining_report.PreviewTipPoint - axis * length
    radius = (0.38 * diameter if centerline_radius is None
              else float(centerline_radius))
    if count < 1 or count > 8 or pitch <= 0 or length <= 0 or radius <= 0:
        raise ValueError("Flute count must be 1..8; pitch, length and radius must be positive.")
    if radius >= 0.5 * diameter:
        raise ValueError("Flute centerline radius must be smaller than cutter radius.")
    z_axis = App.Vector(0, 0, 1)
    rotation = App.Rotation(z_axis, axis)
    curves = []
    for index in range(count):
        curve = Part.makeHelix(pitch, length, radius)
        curve.rotate(App.Vector(0, 0, 0), z_axis,
                     360.0 * float(index) / count)
        if rotation.Angle > 1e-10:
            curve.rotate(App.Vector(0, 0, 0), rotation.Axis,
                         math.degrees(rotation.Angle))
        curve.translate(start)
        if curve.isNull() or not curve.isValid():
            raise ValueError("A helical flute reference curve could not be created.")
        curves.append(curve)
    preview = doc.addObject("Part::Feature", "WaxMoldHelicalFlutePreview")
    preview.Label = "Helical flute centerline preview — {}".format(
        machining_report.Label)
    preview.Shape = Part.makeCompound(curves)
    preview.addProperty("App::PropertyLink", "MachiningReport", "WaxMold")
    preview.MachiningReport = machining_report
    preview.addProperty("App::PropertyInteger", "FluteCount", "WaxMold")
    preview.FluteCount = count
    preview.addProperty("App::PropertyLength", "HelixPitch", "WaxMold")
    preview.HelixPitch = pitch
    preview.addProperty("App::PropertyLength", "CenterlineRadius", "WaxMold")
    preview.CenterlineRadius = radius
    preview.addProperty("App::PropertyLength", "FluteLength", "WaxMold")
    preview.FluteLength = length
    preview.addProperty("App::PropertyVector", "ToolAxis", "WaxMold")
    preview.ToolAxis = axis
    preview.addProperty("App::PropertyString", "GeometryMeaning", "WaxMold")
    preview.GeometryMeaning = (
        "Helical reference curves only; no flute groove solid is subtracted. "
        "Machining access remains based on the conservative full cutter envelope.")
    preview.ViewObject.LineColor = (0.95, 0.65, 0.12)
    preview.ViewObject.LineWidth = 2.0
    doc.recompute()
    return preview


def create_helical_fluted_cutter(
        doc, machining_report, flute_count=2, helix_pitch=20.0,
        groove_radius=0.35, groove_depth=0.45):
    """Create an approximate cylindrical cutter with swept helical grooves.

    The resulting B-rep is a geometric concept, not a manufacturer-accurate
    end mill: it has no rake/relief faces, cutting-edge honing or flute runout.
    The conservative collision envelope remains separate and unchanged.
    """
    if (machining_report is None or
            not hasattr(machining_report, "PreviewTipPoint") or
            not hasattr(machining_report, "PreviewSampleAvailable") or
            not machining_report.PreviewSampleAvailable):
        raise ValueError("Select a machining-access report with a valid preview sample.")
    profile_name = str(machining_report.ToolProfile).strip().lower()
    if profile_name != "flat":
        raise ValueError("The first helical-groove B-rep builder currently supports flat-end cylindrical tools only.")
    count = int(flute_count)
    pitch, groove_r, depth = map(float, (helix_pitch, groove_radius, groove_depth))
    length = float(machining_report.FluteLength.Value)
    diameter = float(machining_report.ToolDiameter.Value)
    cutter_radius = 0.5 * diameter
    axis = normalized(machining_report.PreviewDirection)
    if (count < 1 or count > 8 or pitch <= 0 or length <= 0 or
            groove_r <= 0 or depth <= 0 or depth >= diameter or
            groove_r >= cutter_radius or pitch <= 2.0 * groove_r):
        raise ValueError(
            "Invalid flute setup: count 1..8; positive pitch/length/radius/depth; "
            "groove radius below cutter radius; depth below diameter; pitch > 2x groove radius.")
    path_radius = cutter_radius - depth + groove_r
    if path_radius <= 0:
        raise ValueError("Groove path radius must be positive.")
    local_axis = App.Vector(0, 0, 1)
    world_rotation = App.Rotation(local_axis, axis)
    start = machining_report.PreviewTipPoint - axis * length
    blank = Part.makeCylinder(cutter_radius, length, App.Vector(0, 0, 0), local_axis)
    groove_solids = []
    for index in range(count):
        helix = Part.makeHelix(pitch, length, path_radius)
        if helix.isNull() or not helix.isValid() or not helix.Edges:
            raise ValueError("FreeCAD could not create a valid helical spine.")
        edge = helix.Edges[0]
        first_parameter = edge.FirstParameter
        tangent = edge.tangentAt(first_parameter)
        tangent.normalize()
        start_point = edge.valueAt(first_parameter)
        profile_edge = Part.makeCircle(groove_r, start_point, tangent)
        profile = Part.Wire([profile_edge])
        spine = Part.Wire(helix.Edges)
        swept = spine.makePipeShell([profile], True, True)
        if swept.isNull() or not swept.isValid() or not swept.Solids:
            raise ValueError(
                "Helical groove sweep failed; no approximate cutter was created.")
        if index:
            swept.rotate(App.Vector(0, 0, 0), local_axis,
                         360.0 * float(index) / count)
        swept.rotate(App.Vector(0, 0, 0), world_rotation.Axis,
                     math.degrees(world_rotation.Angle))
        swept.translate(start)
        groove_solids.append(swept)
    cutter = Part.makeCylinder(cutter_radius, length, start, axis)
    for groove in groove_solids:
        cutter = cutter.cut(groove)
        if cutter.isNull() or not cutter.isValid() or not cutter.Solids:
            raise ValueError("Helical groove subtraction produced an invalid cutter B-rep.")
    if len(cutter.Solids) != 1:
        raise ValueError("Helical flute result is not a single connected cutter solid.")
    result = doc.addObject("Part::Feature", "WaxMoldHelicalFlutedCutter")
    result.Label = "Approximate helical-fluted cutter"
    result.Shape = cutter
    properties = (
        ("MachiningReport", "App::PropertyLink", machining_report),
        ("FluteCount", "App::PropertyInteger", count),
        ("HelixPitch", "App::PropertyLength", pitch),
        ("GrooveRadius", "App::PropertyLength", groove_r),
        ("GrooveDepth", "App::PropertyLength", depth),
        ("CutterDiameter", "App::PropertyLength", diameter),
        ("FluteLength", "App::PropertyLength", length),
        ("ToolAxis", "App::PropertyVector", axis),
        ("GeometryMeaning", "App::PropertyString",
         "Approximate cylindrical body with swept circular helical grooves. "
         "Not a production end-mill model: rake/relief faces, edge honing, "
         "runout, material, cutting loads and toolmaker geometry are absent."),
    )
    for name, kind, value in properties:
        result.addProperty(kind, name, "WaxMold")
        setattr(result, name, value)
    result.ViewObject.ShapeColor = (0.72, 0.74, 0.78)
    doc.recompute()
    return result



def analyze_helical_fluted_cutter(doc, cutter_obj, volume_tolerance=1e-7):
    """Create a geometric integrity/volume report for an approximate fluted cutter.

    This is a B-rep and material-removal sanity check only. It does not assess
    cutting-edge quality, minimum web strength, runout, balance or suitability.
    """
    if cutter_obj is None or not hasattr(cutter_obj, "Shape"):
        raise ValueError("Select an approximate helical-fluted cutter.")
    required = ("CutterDiameter", "FluteLength", "ToolAxis",
                "MachiningReport", "FluteCount", "GrooveDepth")
    if any(not hasattr(cutter_obj, name) for name in required):
        raise ValueError("Selected object is not a WaxMold helical-fluted cutter.")
    shape = cutter_obj.Shape
    if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
        raise ValueError("Cutter must be one valid B-rep solid before analysis.")
    diameter = float(cutter_obj.CutterDiameter.Value)
    length = float(cutter_obj.FluteLength.Value)
    tolerance = float(volume_tolerance)
    if diameter <= 0 or length <= 0 or tolerance < 0:
        raise ValueError("Cutter dimensions must be positive and tolerance nonnegative.")
    blank_volume = math.pi * (0.5 * diameter) ** 2 * length
    actual_volume = float(shape.Volume)
    removed_volume = blank_volume - actual_volume
    if actual_volume <= 0 or removed_volume < -max(tolerance, blank_volume * 1e-9):
        raise ValueError("Cutter volume is inconsistent with its cylindrical blank.")
    removed_volume = max(0.0, removed_volume)
    fraction = removed_volume / blank_volume
    axis = normalized(cutter_obj.ToolAxis)
    report = doc.addObject("App::DocumentObjectGroup", "WaxMoldFlutedCutterAnalysis")
    report.Label = "Helical-fluted cutter integrity report — {}".format(cutter_obj.Label)
    report.addProperty("App::PropertyLink", "Cutter", "WaxMold")
    report.Cutter = cutter_obj
    report.addProperty("App::PropertyInteger", "SolidCount", "WaxMold")
    report.SolidCount = len(shape.Solids)
    report.addProperty("App::PropertyBool", "BRepValid", "WaxMold")
    report.BRepValid = bool(shape.isValid())
    for name, value in (("BlankVolume", blank_volume),
                        ("ActualVolume", actual_volume),
                        ("RemovedVolume", removed_volume)):
        report.addProperty("App::PropertyVolume", name, "WaxMold")
        setattr(report, name, value)
    report.addProperty("App::PropertyFloat", "RemovedVolumeFraction", "WaxMold")
    report.RemovedVolumeFraction = fraction
    report.addProperty("App::PropertyLength", "AxialVertexSpan", "WaxMold")
    projections = [(vertex.Point - cutter_obj.MachiningReport.PreviewTipPoint).dot(axis)
                   for vertex in shape.Vertexes]
    report.AxialVertexSpan = max(projections) - min(projections) if projections else 0.0
    report.addProperty("App::PropertyLength", "BoundingBoxX", "WaxMold")
    report.BoundingBoxX = shape.BoundBox.XLength
    report.addProperty("App::PropertyLength", "BoundingBoxY", "WaxMold")
    report.BoundingBoxY = shape.BoundBox.YLength
    report.addProperty("App::PropertyLength", "BoundingBoxZ", "WaxMold")
    report.BoundingBoxZ = shape.BoundBox.ZLength
    report.addProperty("App::PropertyString", "AnalysisStatus", "WaxMold")
    report.AnalysisStatus = "geometric-integrity-passed"
    report.addProperty("App::PropertyStringList", "Findings", "WaxMold")
    report.Findings = [
        "One valid B-rep solid was found.",
        "Removed volume is estimated against an ideal cylindrical blank.",
        "Axial span is based on B-rep vertices and is not a cutting-length certification.",
        "No cutting-edge, minimum-web, strength, balance, runout or manufacturing checks are performed.",
    ]
    report.addProperty("App::PropertyString", "AnalysisLimitation", "WaxMold")
    report.AnalysisLimitation = (
        "Geometric sanity report only. The cylindrical blank is a volume reference; "
        "no minimum web thickness, flute cross-section, cutting lip, rake/relief, "
        "tool strength, balance, runout or toolmaker conformity is evaluated.")
    doc.recompute()
    return report


def create_conservative_tool_collision_envelope(doc, machining_report):
    """Create a separate conservative cutter envelope for collision screening.

    This deliberately ignores flute valleys and uses the full nominal cutter
    radius plus the report's radial clearance. It is a final-position envelope
    for the selected preview sample, not a complete swept toolpath/holder model.
    """
    required = ("PreviewSampleAvailable", "PreviewTipPoint",
                "PreviewDirection", "ToolDiameter", "ToolReach",
                "ToolProfile", "RadialClearance")
    if machining_report is None or any(
            not hasattr(machining_report, name) for name in required):
        raise ValueError("Select a planar machining-access report.")
    if not machining_report.PreviewSampleAvailable:
        raise ValueError("The machining report has no valid preview sample.")
    diameter = float(machining_report.ToolDiameter.Value)
    reach = float(machining_report.ToolReach.Value)
    clearance = float(machining_report.RadialClearance.Value)
    profile = str(machining_report.ToolProfile).strip().lower().replace("_", "-")
    corner = (float(machining_report.CornerRadius.Value)
              if hasattr(machining_report, "CornerRadius") else 0.0)
    if diameter <= 0 or reach <= 0 or clearance < 0:
        raise ValueError("Tool diameter/reach must be positive and radial clearance nonnegative.")
    direction = normalized(machining_report.PreviewDirection)
    effective_radius = 0.5 * diameter + clearance
    envelope = _make_cutter_access_envelope(
        direction, machining_report.PreviewTipPoint, reach,
        effective_radius, profile, corner)
    if envelope.isNull() or not envelope.isValid() or not envelope.Solids:
        raise ValueError("Conservative tool collision envelope is invalid.")
    result = doc.addObject("Part::Feature", "WaxMoldConservativeToolEnvelope")
    result.Label = "Conservative tool collision envelope — {}".format(
        machining_report.Label)
    result.Shape = envelope
    props = (
        ("MachiningReport", "App::PropertyLink", machining_report),
        ("ToolProfile", "App::PropertyString", profile),
        ("NominalToolDiameter", "App::PropertyLength", diameter),
        ("RadialClearance", "App::PropertyLength", clearance),
        ("EnvelopeRadius", "App::PropertyLength", effective_radius),
        ("ToolReach", "App::PropertyLength", reach),
        ("ToolAxis", "App::PropertyVector", direction),
        ("PreviewTipPoint", "App::PropertyVector", machining_report.PreviewTipPoint),
        ("GeometryMeaning", "App::PropertyString",
         "Conservative final-position collision envelope. Full cutter radius plus radial clearance; flute valleys are ignored. Does not include shank transition, neck, holder, spindle or a swept toolpath."),
    )
    for name, kind, value in props:
        result.addProperty(kind, name, "WaxMold")
        setattr(result, name, value)
    result.ViewObject.ShapeColor = (0.95, 0.25, 0.12)
    result.ViewObject.Transparency = 78
    doc.recompute()
    return result


def create_conservative_tool_assembly_envelope(doc, machining_report):
    """Build a conservative axial envelope for the modeled cutter, shank, neck and holder.

    Flute valleys and neck reliefs are intentionally filled. The result is a
    compound of coaxial solids at the selected preview sample; it is not a
    swept toolpath and does not include an unmodeled spindle or machine head.
    """
    required = ("PreviewSampleAvailable", "PreviewTipPoint",
                "PreviewDirection", "ToolDiameter", "ToolReach",
                "ToolProfile", "RadialClearance", "FluteLength",
                "ShankDiameter", "ShankLength", "ShankTransitionLength",
                "ShankRadialClearance", "NeckDiameter", "NeckLength",
                "NeckRadialClearance", "HolderDiameter", "HolderLength",
                "HolderRadialClearance")
    if machining_report is None or any(
            not hasattr(machining_report, name) for name in required):
        raise ValueError("Select a complete WaxMold planar machining-access report.")
    if not machining_report.PreviewSampleAvailable:
        raise ValueError("The machining report has no valid preview sample.")

    direction = normalized(machining_report.PreviewDirection)
    tip = machining_report.PreviewTipPoint
    diameter = float(machining_report.ToolDiameter.Value)
    reach = float(machining_report.ToolReach.Value)
    flute_length = float(machining_report.FluteLength.Value)
    cutter_clearance = float(machining_report.RadialClearance.Value)
    shank_diameter = float(machining_report.ShankDiameter.Value)
    shank_length = float(machining_report.ShankLength.Value)
    transition_length = float(machining_report.ShankTransitionLength.Value)
    shank_clearance = float(machining_report.ShankRadialClearance.Value)
    neck_diameter = float(machining_report.NeckDiameter.Value)
    neck_length = float(machining_report.NeckLength.Value)
    neck_clearance = float(machining_report.NeckRadialClearance.Value)
    holder_diameter = float(machining_report.HolderDiameter.Value)
    holder_length = float(machining_report.HolderLength.Value)
    holder_clearance = float(machining_report.HolderRadialClearance.Value)
    values = (diameter, reach, flute_length, cutter_clearance, shank_diameter,
              shank_length, transition_length, shank_clearance, neck_diameter,
              neck_length, neck_clearance, holder_diameter, holder_length,
              holder_clearance)
    if (any(value < -1e-7 for value in values) or diameter <= 0 or
            reach <= 0 or flute_length <= 0 or flute_length > reach + 1e-7 or
            shank_length + flute_length + transition_length > reach + 1e-5 or
            ((shank_length > 1e-7 or transition_length > 1e-7) and
             shank_diameter <= 0) or
            ((neck_diameter <= 1e-7) != (neck_length <= 1e-7)) or
            ((holder_diameter <= 1e-7) != (holder_length <= 1e-7))):
        raise ValueError("Machining report contains inconsistent axial tool dimensions.")

    parts = []
    cutter = _make_cutter_access_envelope(
        direction, tip, flute_length,
        0.5 * diameter + cutter_clearance,
        str(machining_report.ToolProfile).strip().lower().replace("_", "-"),
        float(machining_report.CornerRadius.Value)
        if hasattr(machining_report, "CornerRadius") else 0.0)
    if cutter.isNull() or not cutter.isValid() or not cutter.Solids:
        raise ValueError("Conservative cutter envelope is invalid.")
    parts.append(cutter)

    flute_start = tip - direction * flute_length
    shank_radius = (0.5 * shank_diameter + shank_clearance
                    if shank_diameter > 0 else
                    0.5 * diameter + cutter_clearance)
    if transition_length > 1e-7:
        transition = Part.makeCone(
            0.5 * diameter + cutter_clearance, shank_radius,
            transition_length, flute_start, -direction)
        if transition.isNull() or not transition.isValid() or not transition.Solids:
            raise ValueError("Conservative cutter-to-shank transition is invalid.")
        parts.append(transition)

    if shank_length > 1e-7:
        shank_start = tip - direction * reach
        shank = Part.makeCylinder(
            shank_radius, shank_length, shank_start, direction)
        if shank.isNull() or not shank.isValid() or not shank.Solids:
            raise ValueError("Conservative shank envelope is invalid.")
        parts.append(shank)

    if neck_length > 1e-7:
        neck_radius = 0.5 * neck_diameter + neck_clearance
        neck_start = tip - direction * (reach + neck_length)
        # Fill any modeled relief/taper reductions to avoid optimistic clearance.
        neck = Part.makeCylinder(neck_radius, neck_length, neck_start, direction)
        if neck.isNull() or not neck.isValid() or not neck.Solids:
            raise ValueError("Conservative full-diameter neck envelope is invalid.")
        parts.append(neck)

    if holder_length > 1e-7:
        rear_offset = reach + neck_length
        holder_start = tip - direction * (rear_offset + holder_length)
        holder = Part.makeCylinder(
            0.5 * holder_diameter + holder_clearance,
            holder_length, holder_start, direction)
        if holder.isNull() or not holder.isValid() or not holder.Solids:
            raise ValueError("Conservative holder envelope is invalid.")
        parts.append(holder)

    compound = Part.makeCompound(parts)
    if compound.isNull() or not compound.isValid() or not compound.Solids:
        raise ValueError("Composite conservative tool assembly envelope is invalid.")
    result = doc.addObject("Part::Feature", "WaxMoldConservativeToolAssemblyEnvelope")
    result.Label = "Conservative tool assembly envelope — {}".format(
        machining_report.Label)
    result.Shape = compound
    properties = (
        ("MachiningReport", "App::PropertyLink", machining_report),
        ("ComponentEnvelopeCount", "App::PropertyInteger", len(parts)),
        ("ComponentEnvelopeTypes", "App::PropertyStringList",
         ["cutter"] +
         (["shank-transition"] if transition_length > 1e-7 else []) +
         (["shank"] if shank_length > 1e-7 else []) +
         (["neck"] if neck_length > 1e-7 else []) +
         (["holder"] if holder_length > 1e-7 else [])),
        ("CutterDiameter", "App::PropertyLength", diameter),
        ("FluteLength", "App::PropertyLength", flute_length),
        ("ShankLength", "App::PropertyLength", shank_length),
        ("ShankTransitionLength", "App::PropertyLength", transition_length),
        ("NeckDiameter", "App::PropertyLength", neck_diameter),
        ("NeckLength", "App::PropertyLength", neck_length),
        ("HolderDiameter", "App::PropertyLength", holder_diameter),
        ("HolderLength", "App::PropertyLength", holder_length),
        ("ToolAxis", "App::PropertyVector", direction),
        ("PreviewTipPoint", "App::PropertyVector", tip),
        ("GeometryMeaning", "App::PropertyString",
         "Conservative coaxial final-position compound: cutter, optional shank transition, shank, full-diameter neck and holder. Flute valleys and neck relief/tapers are filled. No spindle, machine head, rotary motion or swept toolpath is included."),
    )
    for name, kind, value in properties:
        result.addProperty(kind, name, "WaxMold")
        setattr(result, name, value)
    result.ViewObject.ShapeColor = (0.95, 0.42, 0.12)
    result.ViewObject.Transparency = 78
    doc.recompute()
    return result





def analyze_tool_assembly_rotary_sweep(doc, assembly_envelope, pivot, axis,
                                       angle_degrees, obstacles=None,
                                       required_clearance=0.0,
                                       volume_tolerance=1e-7):
    """Build exact B-rep rotational sweeps for a rigid tool assembly.

    Every component is revolved about one fixed world-space axis and pivot.
    This covers the continuous angular sweep for that single rotary move;
    simultaneous translation, changing rotary axes and machine kinematics
    are deliberately outside this function.
    """
    if (assembly_envelope is None or
            not hasattr(assembly_envelope, "MachiningReport") or
            not hasattr(assembly_envelope, "ComponentEnvelopeTypes")):
        raise ValueError("Select a generated conservative tool assembly envelope.")
    report = assembly_envelope.MachiningReport
    source = getattr(report, "SourceObject", None)
    if source is None or not hasattr(source, "Shape"):
        raise ValueError("The machining report has no linked source part.")
    angle = float(angle_degrees)
    clearance, tolerance = float(required_clearance), float(volume_tolerance)
    if abs(angle) <= 1e-9 or abs(angle) > 360.0:
        raise ValueError("Rotary sweep angle must be non-zero and within ±360 degrees.")
    if clearance < 0 or tolerance < 0:
        raise ValueError("Clearance and volume tolerance cannot be negative.")
    if not isinstance(pivot, App.Vector) or not isinstance(axis, App.Vector):
        raise ValueError("Pivot and rotary axis must be FreeCAD vectors.")
    axis = normalized(axis)
    solids = list(assembly_envelope.Shape.Solids)
    kinds = list(assembly_envelope.ComponentEnvelopeTypes)
    if not solids or len(solids) != len(kinds):
        raise ValueError("Assembly component metadata does not match its solids.")

    obstacle_objects, seen = [], {source.Name}
    def collect(obj):
        if obj is None:
            return
        name = getattr(obj, "Name", None)
        if name and name in seen:
            return
        if name:
            seen.add(name)
        children = getattr(obj, "Group", None)
        if children is not None:
            for child in children:
                collect(child)
            return
        if not hasattr(obj, "Shape") or obj.Shape.isNull():
            return
        if not obj.Shape.isValid() or not obj.Shape.Solids:
            raise ValueError("Obstacle {} must contain valid solids.".format(obj.Label))
        obstacle_objects.append(obj)
    collect(source)
    for item in obstacles or []:
        collect(item)

    swept_shapes, lines, marker_shapes = [], [], []
    collisions = clearances = unavailable = tested = 0
    minimum = None
    for solid, kind in zip(solids, kinds):
        try:
            swept = solid.revolve(pivot, axis, angle)
            if swept.isNull() or not swept.isValid() or not swept.Solids:
                raise ValueError("rotational B-rep is null, invalid or has no solids")
            swept_shapes.append(swept)
        except Exception as exc:
            unavailable += 1
            lines.append("{}: rotational sweep unavailable ({})".format(kind, exc))
            continue
        targets = [("SourcePart", source.Shape, True)]
        targets.extend((obj.Label, obj.Shape, False) for obj in obstacle_objects)
        for target_label, target_shape, is_source in targets:
            if is_source and kind == "cutter":
                lines.append("{} / SourcePart: cutting engagement excluded".format(kind))
                continue
            tested += 1
            try:
                common = swept.common(target_shape)
                overlap = float(common.Volume) if not common.isNull() else 0.0
                distance = float(swept.distToShape(target_shape)[0])
            except Exception as exc:
                unavailable += 1
                lines.append("{} / {}: CHECK UNAVAILABLE ({})".format(kind, target_label, exc))
                continue
            minimum = distance if minimum is None else min(minimum, distance)
            if overlap > tolerance:
                collisions += 1
                if not common.isNull() and common.Solids:
                    marker_shapes.extend(common.Solids)
                state = "COLLISION"
            elif distance + 1e-7 < clearance:
                clearances += 1
                state = "CLEARANCE VIOLATION"
            else:
                state = "clear"
            lines.append("{} / {}: {} (distance {:.4f} mm)".format(
                kind, target_label, state, distance))

    status = ("collision" if collisions else
              "clearance-violation" if clearances else
              "incomplete" if unavailable else "clear-over-continuous-rotary-sweep")
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldRotarySweepReport")
    result.Label = "Tool assembly continuous rotary sweep"
    props = (
        ("ToolAssemblyEnvelope", "App::PropertyLink", assembly_envelope),
        ("RotaryPivot", "App::PropertyVector", pivot),
        ("RotaryAxis", "App::PropertyVector", axis),
        ("RotaryAngleDegrees", "App::PropertyAngle", angle),
        ("RequiredClearance", "App::PropertyLength", clearance),
        ("VolumeTolerance", "App::PropertyFloat", tolerance),
        ("SweptComponentCount", "App::PropertyInteger", len(swept_shapes)),
        ("ObstacleCount", "App::PropertyInteger", 1 + len(obstacle_objects)),
        ("TestedPairCount", "App::PropertyInteger", tested),
        ("CollisionCount", "App::PropertyInteger", collisions),
        ("ClearanceViolationCount", "App::PropertyInteger", clearances),
        ("UnavailableCheckCount", "App::PropertyInteger", unavailable),
        ("MinimumRotarySweepClearance", "App::PropertyLength",
         minimum if minimum is not None else -1.0),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", lines),
        ("AnalysisLimitation", "App::PropertyString",
         "Continuous B-rep rotational sweep about one fixed pivot and axis only. No simultaneous translation, changing rotary axis, rotary limits, machine head/spindle, dynamics or full machine kinematics. Cutter-to-source overlap is excluded as intentional engagement; other components are checked against the source."),
    )
    for name, typ, value in props:
        result.addProperty(typ, name, "WaxMold")
        setattr(result, name, value)
    for index, swept in enumerate(swept_shapes, 1):
        feature = doc.addObject("Part::Feature", "WaxMoldRotarySweptComponent")
        feature.Label = "Rotary swept component {}".format(index)
        feature.Shape = swept
        feature.ViewObject.ShapeColor = (0.95, 0.55, 0.12)
        feature.ViewObject.Transparency = 78
        result.addObject(feature)
    if marker_shapes:
        marker = doc.addObject("Part::Feature", "WaxMoldRotaryCollisionMarkers")
        marker.Label = "Rotary sweep collision markers"
        marker.Shape = Part.makeCompound(marker_shapes)
        marker.ViewObject.ShapeColor = (1.0, 0.0, 0.0)
        marker.ViewObject.Transparency = 20
        result.addObject(marker)
    doc.recompute()
    return result


def analyze_tool_assembly_pose_sequence(doc, assembly_envelope, poses,
                                        obstacles=None, required_clearance=0.0,
                                        volume_tolerance=1e-7):
    """Check discrete rigid tool poses with changing orientation and position.

    Each pose is (translation_offset_from_preview_tip, tool_axis, angle_degrees).
    This checks the supplied poses only; it does not claim continuous 5-axis
    swept-volume coverage between poses.
    """
    if (assembly_envelope is None or
            not hasattr(assembly_envelope, "MachiningReport") or
            not hasattr(assembly_envelope, "ComponentEnvelopeTypes")):
        raise ValueError("Select a generated conservative tool assembly envelope.")
    report = assembly_envelope.MachiningReport
    source = getattr(report, "SourceObject", None)
    if source is None or not hasattr(source, "Shape"):
        raise ValueError("The machining report has no linked source part.")
    clearance, tolerance = float(required_clearance), float(volume_tolerance)
    if clearance < 0 or tolerance < 0:
        raise ValueError("Clearance and volume tolerance cannot be negative.")
    pose_list = list(poses or [])
    if not pose_list:
        raise ValueError("At least one tool pose is required.")
    if len(pose_list) > 500:
        raise ValueError("Pose sequence is limited to 500 poses.")
    solids = list(assembly_envelope.Shape.Solids)
    kinds = list(assembly_envelope.ComponentEnvelopeTypes)
    if not solids or len(solids) != len(kinds):
        raise ValueError("Tool assembly component metadata does not match its solids.")

    obstacle_objects = []
    seen = {source.Name}
    for obj in obstacles or []:
        if obj is None or not hasattr(obj, "Shape") or obj.Name in seen:
            continue
        seen.add(obj.Name)
        if obj.Shape.isNull() or not obj.Shape.isValid() or not obj.Shape.Solids:
            raise ValueError("Obstacle {} must be a valid solid.".format(obj.Label))
        obstacle_objects.append(obj)

    tip = assembly_envelope.PreviewTipPoint
    base_axis = normalized(assembly_envelope.ToolAxis)
    results, marker_shapes, lines = [], [], []
    collisions = clearances = unavailable = tested = 0
    minimum = None
    for pose_index, pose in enumerate(pose_list, 1):
        if len(pose) != 3:
            raise ValueError("Each pose must contain offset vector, tool axis and angle.")
        offset, axis_value, angle = pose
        axis = normalized(axis_value)
        angle = float(angle)
        if abs(angle) > 3600:
            raise ValueError("Pose rotation angle must be within ±3600 degrees.")
        rotation = App.Rotation(base_axis, axis)
        rotation = App.Rotation(App.Vector(0, 0, 1), 0) * rotation
        if abs(angle) > 1e-9:
            rotation = App.Rotation(axis, angle) * rotation
        pivot = tip + offset
        for component_index, (solid, kind) in enumerate(zip(solids, kinds), 1):
            moved = solid.copy()
            moved.translate(-tip)
            if rotation.Angle > 1e-9:
                moved.rotate(App.Vector(0, 0, 0), rotation.Axis, rotation.Angle * 180.0 / math.pi)
            moved.translate(pivot)
            if moved.isNull() or not moved.isValid() or not moved.Solids:
                unavailable += 1
                lines.append("Pose {} / {}: transformed geometry unavailable".format(
                    pose_index, kind))
                continue
            targets = [("SourcePart", source.Shape, True)]
            targets.extend((obj.Label, obj.Shape, False) for obj in obstacle_objects)
            for target_label, target_shape, is_source in targets:
                if is_source and kind == "cutter":
                    lines.append("Pose {} / {} / SourcePart: cutting engagement excluded".format(
                        pose_index, kind))
                    continue
                tested += 1
                try:
                    common = moved.common(target_shape)
                    overlap = float(common.Volume) if not common.isNull() else 0.0
                    distance = float(moved.distToShape(target_shape)[0])
                except Exception as exc:
                    unavailable += 1
                    lines.append("Pose {} / {} / {}: CHECK UNAVAILABLE ({})".format(
                        pose_index, kind, target_label, exc))
                    continue
                minimum = distance if minimum is None else min(minimum, distance)
                if overlap > tolerance:
                    collisions += 1
                    if not common.isNull() and common.Solids:
                        marker_shapes.extend(common.Solids)
                    status = "COLLISION"
                elif distance + 1e-7 < clearance:
                    clearances += 1
                    status = "CLEARANCE VIOLATION"
                else:
                    status = "clear"
                lines.append("Pose {} / {} / {}: {} (distance {:.4f} mm)".format(
                    pose_index, kind, target_label, status, distance))

    status = ("collision" if collisions else
              "clearance-violation" if clearances else
              "incomplete" if unavailable else "clear-at-supplied-poses")
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldToolPoseSequenceReport")
    result.Label = "Tool assembly pose-sequence analysis"
    properties = (
        ("ToolAssemblyEnvelope", "App::PropertyLink", assembly_envelope),
        ("PoseCount", "App::PropertyInteger", len(pose_list)),
        ("ObstacleCount", "App::PropertyInteger", 1 + len(obstacle_objects)),
        ("RequiredClearance", "App::PropertyLength", clearance),
        ("VolumeTolerance", "App::PropertyFloat", tolerance),
        ("TestedPairCount", "App::PropertyInteger", tested),
        ("CollisionCount", "App::PropertyInteger", collisions),
        ("ClearanceViolationCount", "App::PropertyInteger", clearances),
        ("UnavailableCheckCount", "App::PropertyInteger", unavailable),
        ("MinimumPoseClearance", "App::PropertyLength", minimum if minimum is not None else -1.0),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", lines),
        ("AnalysisLimitation", "App::PropertyString",
         "Discrete rigid poses only. No continuous swept volume between poses, rotary-axis limits, machine head/spindle, dynamics, interpolation error or full machine kinematics. Cutter-to-source overlap is treated as intentional engagement; other tool components are checked against the source."),
    )
    for name, kind, value in properties:
        result.addProperty(kind, name, "WaxMold")
        setattr(result, name, value)
    if marker_shapes:
        markers = doc.addObject("Part::Feature", "WaxMoldToolPoseCollisionMarkers")
        markers.Label = "Tool pose collision markers"
        markers.Shape = Part.makeCompound(marker_shapes)
        markers.ViewObject.ShapeColor = (1.0, 0.05, 0.05)
        markers.ViewObject.Transparency = 25
        result.addObject(markers)
    doc.recompute()
    return result


def analyze_tool_assembly_approach_sweep(doc, assembly_envelope, obstacles=None,
                                         retract_distance=25.0,
                                         required_clearance=0.0,
                                         volume_tolerance=1e-7):
    """Check a conservative tool assembly along a straight retract-to-contact path."""
    if (assembly_envelope is None or
            not hasattr(assembly_envelope, "MachiningReport") or
            not hasattr(assembly_envelope, "ToolAxis") or
            not hasattr(assembly_envelope, "ComponentEnvelopeTypes")):
        raise ValueError("Select a generated conservative tool assembly envelope.")
    report = assembly_envelope.MachiningReport
    source = getattr(report, "SourceObject", None)
    if source is None or not hasattr(source, "Shape"):
        raise ValueError("The machining report has no linked source part.")
    retract, clearance, tolerance = map(float,
        (retract_distance, required_clearance, volume_tolerance))
    if retract <= 0 or clearance < 0 or tolerance < 0:
        raise ValueError("Retract must be positive; clearance and tolerance non-negative.")
    direction = normalized(assembly_envelope.ToolAxis)
    solids = list(assembly_envelope.Shape.Solids)
    kinds = list(assembly_envelope.ComponentEnvelopeTypes)
    if (not solids or len(solids) != len(kinds) or
            len(solids) != int(assembly_envelope.ComponentEnvelopeCount)):
        raise ValueError("Assembly component metadata does not match its B-rep solids.")
    obstacle_objects, seen = [], set()
    def collect(obj):
        if obj is None or obj == assembly_envelope or obj == report:
            return
        name = getattr(obj, "Name", None)
        if name and name in seen:
            return
        if name:
            seen.add(name)
        children = getattr(obj, "Group", None)
        if children is not None:
            for child in children:
                collect(child)
            return
        if not hasattr(obj, "Shape"):
            return
        shape = obj.Shape
        if shape is None or shape.isNull():
            return
        if not shape.isValid() or not shape.Solids:
            raise ValueError("Obstacle {} must contain valid solid geometry.".format(obj.Label))
        obstacle_objects.append(obj)
    collect(source)
    for item in obstacles or []:
        if item != source:
            collect(item)
    if not obstacle_objects:
        raise ValueError("No valid source-part or external obstacles were found.")
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldToolApproachSweepReport")
    result.Label = "Tool assembly approach sweep — {}".format(assembly_envelope.Label)
    for prop, typ, value in (
            ("ToolAssemblyEnvelope", "App::PropertyLink", assembly_envelope),
            ("RetractDistance", "App::PropertyLength", retract),
            ("RequiredClearance", "App::PropertyLength", clearance),
            ("VolumeTolerance", "App::PropertyFloat", tolerance),
            ("ComponentCount", "App::PropertyInteger", len(solids)),
            ("ObstacleCount", "App::PropertyInteger", len(obstacle_objects))):
        result.addProperty(typ, prop, "WaxMold")
        setattr(result, prop, value)
    for prop, typ in (("CollisionCount", "App::PropertyInteger"),
                      ("ClearanceViolationCount", "App::PropertyInteger"),
                      ("UnavailableCheckCount", "App::PropertyInteger"),
                      ("MinimumSweptClearance", "App::PropertyLength"),
                      ("AnalysisStatus", "App::PropertyString"),
                      ("Report", "App::PropertyStringList"),
                      ("AnalysisLimitation", "App::PropertyString")):
        result.addProperty(typ, prop, "WaxMold")
    result.AnalysisLimitation = (
        "Straight axial translation from retracted position to final preview position. "
        "Source part and selected obstacles are checked. No lateral cutting feed, rotation, "
        "spindle/machine head, unselected fixtures or multi-axis motion is modeled.")
    lines, markers = [], []
    collisions = clearance_violations = unavailable = 0
    minimum_distance = None
    for solid, kind in zip(solids, kinds):
        try:
            swept = _make_translation_swept_envelope(solid, direction, -retract, 0.0)
            if swept.isNull() or not swept.isValid() or not swept.Solids:
                raise ValueError("invalid swept component envelope")
        except Exception as exc:
            unavailable += len(obstacle_objects)
            lines.append("{}: swept envelope unavailable: {}".format(kind, exc))
            continue
        swept_obj = doc.addObject("Part::Feature", "WaxMoldSweptToolComponent")
        swept_obj.Label = "Swept {} — {}".format(kind, assembly_envelope.Label)
        swept_obj.Shape = swept
        swept_obj.addProperty("App::PropertyString", "ComponentType", "WaxMold")
        swept_obj.ComponentType = kind
        swept_obj.addProperty("App::PropertyLink", "ToolAssemblyEnvelope", "WaxMold")
        swept_obj.ToolAssemblyEnvelope = assembly_envelope
        result.addObject(swept_obj)
        for obstacle in obstacle_objects:
            label = "{} / {}".format(kind, obstacle.Label)
            boolean_ok, common, overlap = True, None, 0.0
            try:
                common = swept.common(obstacle.Shape)
                overlap = float(common.Volume) if not common.isNull() else 0.0
            except Exception as exc:
                boolean_ok = False
                lines.append("{}: Boolean common failed: {}".format(label, exc))
            try:
                distance = float(swept.distToShape(obstacle.Shape)[0])
            except Exception:
                distance = None
            if distance is not None and (minimum_distance is None or distance < minimum_distance):
                minimum_distance = distance
            if overlap > tolerance:
                collisions += 1
                lines.append("{}: COLLISION (overlap {:.6g} mm^3)".format(label, overlap))
                if common is not None and not common.isNull() and common.Solids:
                    markers.append(common)
            elif distance is None or not boolean_ok:
                unavailable += 1
                lines.append("{}: CHECK INCOMPLETE".format(label))
            elif distance + 1e-7 < clearance:
                clearance_violations += 1
                lines.append("{}: CLEARANCE VIOLATION ({:.6g} mm < {:.6g} mm)".format(
                    label, distance, clearance))
            else:
                lines.append("{}: clear (minimum {:.6g} mm)".format(label, distance))
    if markers:
        marker = doc.addObject("Part::Feature", "WaxMoldToolApproachCollisionMarkers")
        marker.Label = "Tool approach collision regions"
        marker.Shape = Part.makeCompound(markers)
        marker.ViewObject.ShapeColor = (1.0, 0.0, 0.0)
        marker.ViewObject.Transparency = 30
        result.addObject(marker)
    result.CollisionCount = collisions
    result.ClearanceViolationCount = clearance_violations
    result.UnavailableCheckCount = unavailable
    if minimum_distance is not None:
        result.MinimumSweptClearance = minimum_distance
    result.AnalysisStatus = (
        "collision" if collisions else
        "clearance-violation" if clearance_violations else
        "incomplete" if unavailable else
        "clear-over-linear-approach-sweep")
    result.Report = lines
    doc.recompute()
    return result




def analyze_tool_assembly_polyline_sweep(doc, assembly_envelope, path_obj,
                                         obstacles=None,
                                         required_clearance=0.0,
                                         volume_tolerance=1e-7,
                                         connection_tolerance=1e-4,
                                         curve_deflection=0.25):
    """Sweep tool components along a connected wire, tessellating curved edges."""
    if (assembly_envelope is None or
            not hasattr(assembly_envelope, "MachiningReport") or
            not hasattr(assembly_envelope, "ComponentEnvelopeTypes") or
            not hasattr(assembly_envelope, "PreviewTipPoint")):
        raise ValueError("Select a generated conservative tool assembly envelope.")
    if path_obj is None or not hasattr(path_obj, "Shape"):
        raise ValueError("Select one Part wire containing the tool-tip feed path.")
    report = assembly_envelope.MachiningReport
    source = getattr(report, "SourceObject", None)
    if source is None or not hasattr(source, "Shape"):
        raise ValueError("The machining report has no linked source part.")
    clearance, tolerance, connection_tol = map(float, (
        required_clearance, volume_tolerance, connection_tolerance))
    deflection = float(curve_deflection)
    if clearance < 0 or tolerance < 0 or connection_tol <= 0 or deflection <= 0:
        raise ValueError("Clearance/tolerance must be non-negative; connection tolerance and curve deflection must be positive.")

    path_shape = path_obj.Shape
    if path_shape.isNull() or not path_shape.isValid() or len(path_shape.Wires) != 1:
        raise ValueError("Feed path must contain exactly one valid wire.")
    wire = path_shape.Wires[0]
    if wire.isClosed():
        raise ValueError("Feed path must be open; a closed loop is not accepted for this approach/feed check.")
    ordered_edges = list(wire.OrderedEdges)
    if not ordered_edges:
        raise ValueError("Feed path wire contains no edges.")
    points = []
    curved_edge_count = 0
    for index, edge in enumerate(ordered_edges):
        if len(edge.Vertexes) != 2:
            raise ValueError("Feed path edge {} must have exactly two endpoints.".format(index + 1))
        if edge.Curve.__class__.__name__ not in ("Line", "LineSegment"):
            curved_edge_count += 1
        try:
            edge_points = list(edge.discretize(Deflection=deflection))
        except Exception as exc:
            raise ValueError(
                "Could not discretize feed path edge {} at the requested chord deflection: {}".format(
                    index + 1, exc))
        if len(edge_points) < 2:
            raise ValueError("Feed path edge {} produced fewer than two discretization points.".format(index + 1))
        first_vertex = edge.Vertexes[0].Point
        last_vertex = edge.Vertexes[-1].Point
        if (edge_points[0] - last_vertex).Length < (edge_points[0] - first_vertex).Length:
            edge_points.reverse()
        if ((edge_points[0] - first_vertex).Length > connection_tol or
                (edge_points[-1] - last_vertex).Length > connection_tol):
            raise ValueError("Discretized edge {} endpoints do not match its B-rep vertices.".format(index + 1))
        if not points:
            points.extend(edge_points)
        else:
            if (points[-1] - edge_points[0]).Length > connection_tol:
                raise ValueError("Feed path edges are not connected in wire order.")
            points.extend(edge_points[1:])
        if len(points) > 10000:
            raise ValueError("Discretized feed path exceeds 10000 points; increase curve deflection.")
    if len(points) < 2:
        raise ValueError("Feed path requires at least two distinct points.")
    for first, second in zip(points, points[1:]):
        if (second - first).Length <= connection_tol:
            raise ValueError("Feed path contains a zero-length or duplicate segment.")

    base_tip = assembly_envelope.PreviewTipPoint
    if (points[0] - base_tip).Length > connection_tol:
        raise ValueError(
            "The first feed-path vertex must match the machining report preview tip (within {:.6g} mm).".format(
                connection_tol))
    approximation_margin = deflection if curved_edge_count else 0.0
    effective_clearance = clearance + approximation_margin
    solids = list(assembly_envelope.Shape.Solids)
    kinds = list(assembly_envelope.ComponentEnvelopeTypes)
    if (not solids or len(solids) != len(kinds) or
            len(solids) != int(assembly_envelope.ComponentEnvelopeCount)):
        raise ValueError("Tool component metadata does not match the assembly B-rep.")

    obstacle_objects, seen = [], set()
    def collect(obj):
        if obj is None or obj in (assembly_envelope, report, path_obj):
            return
        name = getattr(obj, "Name", None)
        if name and name in seen:
            return
        if name:
            seen.add(name)
        children = getattr(obj, "Group", None)
        if children is not None:
            for child in children:
                collect(child)
            return
        if not hasattr(obj, "Shape"):
            return
        shape = obj.Shape
        if shape is None or shape.isNull():
            return
        if not shape.isValid() or not shape.Solids:
            raise ValueError("Obstacle {} must contain valid solid geometry.".format(obj.Label))
        obstacle_objects.append(obj)
    collect(source)
    for item in obstacles or []:
        collect(item)
    if not obstacle_objects:
        raise ValueError("No source-part or external solid obstacles were found.")

    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldToolFeedSweepReport")
    result.Label = "Tool assembly feed sweep — {}".format(assembly_envelope.Label)
    metadata = (
        ("ToolAssemblyEnvelope", "App::PropertyLink", assembly_envelope),
        ("PathObject", "App::PropertyLink", path_obj),
        ("SegmentCount", "App::PropertyInteger", len(points) - 1),
        ("PathLength", "App::PropertyLength",
         sum((b - a).Length for a, b in zip(points, points[1:]))),
        ("RequiredClearance", "App::PropertyLength", clearance),
        ("VolumeTolerance", "App::PropertyFloat", tolerance),
        ("ConnectionTolerance", "App::PropertyLength", connection_tol),
        ("CurveDeflection", "App::PropertyLength", deflection),
        ("CurvedEdgeCount", "App::PropertyInteger", curved_edge_count),
        ("CurveApproximationMargin", "App::PropertyLength", approximation_margin),
        ("EffectiveClearanceThreshold", "App::PropertyLength", effective_clearance),
        ("DiscretizedPointCount", "App::PropertyInteger", len(points)),
        ("ComponentCount", "App::PropertyInteger", len(solids)),
        ("ObstacleCount", "App::PropertyInteger", len(obstacle_objects)),
    )
    for name, kind, value in metadata:
        result.addProperty(kind, name, "WaxMold")
        setattr(result, name, value)
    for name, kind in (
            ("CollisionCount", "App::PropertyInteger"),
            ("ClearanceViolationCount", "App::PropertyInteger"),
            ("UnavailableCheckCount", "App::PropertyInteger"),
            ("MinimumSweptClearance", "App::PropertyLength"),
            ("AnalysisStatus", "App::PropertyString"),
            ("Report", "App::PropertyStringList"),
            ("AnalysisLimitation", "App::PropertyString")):
        result.addProperty(kind, name, "WaxMold")
    result.AnalysisLimitation = (
        "Rigid translation along a connected open wire; curved B-rep edges are approximated by chords "
        "within the requested discretization deflection; this deflection is added to the clearance threshold "
        "as a conservative approximation margin. Tool axis remains fixed. No rotary motion, "
        "lateral cutting engagement model, spindle/machine head, "
        "unselected fixtures or machine kinematics are included.")
    lines, markers = [], []
    collisions = clearance_violations = unavailable = 0
    minimum_distance = None
    for solid, kind in zip(solids, kinds):
        segment_sweeps = []
        try:
            for start, end in zip(points, points[1:]):
                delta = end - start
                length = delta.Length
                moved = solid.copy()
                moved.translate(start - base_tip)
                swept = _make_translation_swept_envelope(
                    moved, delta / length, 0.0, length)
                if swept.isNull() or not swept.isValid() or not swept.Solids:
                    raise RuntimeError("invalid segment sweep")
                segment_sweeps.extend(swept.Solids)
            component_sweep = Part.makeCompound(segment_sweeps)
            if component_sweep.isNull() or not component_sweep.isValid() or not component_sweep.Solids:
                raise RuntimeError("invalid combined component sweep")
        except Exception as exc:
            unavailable += len(obstacle_objects)
            lines.append("{}: feed sweep unavailable: {}".format(kind, exc))
            continue
        swept_obj = doc.addObject("Part::Feature", "WaxMoldSweptFeedComponent")
        swept_obj.Label = "Feed-swept {} — {}".format(kind, assembly_envelope.Label)
        swept_obj.Shape = component_sweep
        swept_obj.addProperty("App::PropertyString", "ComponentType", "WaxMold")
        swept_obj.ComponentType = kind
        swept_obj.addProperty("App::PropertyLink", "PathObject", "WaxMold")
        swept_obj.PathObject = path_obj
        result.addObject(swept_obj)
        for obstacle in obstacle_objects:
            label = "{} / {}".format(kind, obstacle.Label)
            boolean_ok, common, overlap = True, None, 0.0
            try:
                common = component_sweep.common(obstacle.Shape)
                overlap = float(common.Volume) if not common.isNull() else 0.0
            except Exception as exc:
                boolean_ok = False
                lines.append("{}: Boolean common failed: {}".format(label, exc))
            try:
                distance = float(component_sweep.distToShape(obstacle.Shape)[0])
            except Exception:
                distance = None
            if distance is not None and (
                    minimum_distance is None or distance < minimum_distance):
                minimum_distance = distance
            if overlap > tolerance:
                collisions += 1
                lines.append("{}: COLLISION (overlap {:.6g} mm^3)".format(label, overlap))
                if common is not None and not common.isNull() and common.Solids:
                    markers.append(common)
            elif distance is None or not boolean_ok:
                unavailable += 1
                lines.append("{}: CHECK INCOMPLETE".format(label))
            elif distance + 1e-7 < effective_clearance:
                clearance_violations += 1
                lines.append("{}: CLEARANCE VIOLATION ({:.6g} mm < {:.6g} mm effective threshold; requested {:.6g} mm)".format(
                    label, distance, effective_clearance, clearance))
            else:
                lines.append("{}: clear (minimum {:.6g} mm)".format(label, distance))
    if markers:
        marker = doc.addObject("Part::Feature", "WaxMoldToolFeedCollisionMarkers")
        marker.Label = "Tool feed collision regions"
        marker.Shape = Part.makeCompound(markers)
        marker.ViewObject.ShapeColor = (1.0, 0.0, 0.0)
        marker.ViewObject.Transparency = 30
        result.addObject(marker)
    result.CollisionCount = collisions
    result.ClearanceViolationCount = clearance_violations
    result.UnavailableCheckCount = unavailable
    if minimum_distance is not None:
        result.MinimumSweptClearance = minimum_distance
    result.Report = lines
    result.AnalysisStatus = (
        "collision" if collisions else
        "clearance-violation" if clearance_violations else
        "incomplete" if unavailable else
        "clear-over-polyline-feed-sweep")
    doc.recompute()
    return result



def analyze_planar_machining_access(doc, source_obj, approach_direction,
                                    tool_diameter, tool_reach,
                                    obstacles=None, angular_tolerance=5.0,
                                    radial_clearance=0.5,
                                    volume_tolerance=1e-7,
                                    holder_diameter=0.0,
                                    holder_length=0.0,
                                    holder_radial_clearance=0.5,
                                    tool_profile="flat",
                                    corner_radius=0.0,
                                    neck_diameter=0.0,
                                    neck_length=0.0,
                                    neck_radial_clearance=0.5,
                                    flute_length=None,
                                    shank_diameter=0.0,
                                    shank_radial_clearance=0.5,
                                    shank_transition_length=0.0,
                                    neck_transition_length=0.0,
                                    neck_relief_diameter=0.0,
                                    neck_relief_length=0.0,
                                    neck_relief_blend_radius=0.0,
                                    neck_relief_offset=None):
    """Screen planar face centres for straight axial cutter access.

    This is a preliminary 3-axis-style accessibility screen, not CAM
    toolpath generation or a complete machinability assessment.
    """
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("Select one source solid.")
    shape = source_obj.Shape
    if shape is None or shape.isNull() or not shape.isValid() or not shape.Solids:
        raise ValueError("Source must contain valid solid geometry.")
    direction = normalized(approach_direction)
    diameter, reach, angle, clearance, tolerance, holder_dia, holder_len, holder_clearance = map(
        float, (tool_diameter, tool_reach, angular_tolerance,
                radial_clearance, volume_tolerance, holder_diameter,
                holder_length, holder_radial_clearance))
    profile = str(tool_profile).strip().lower().replace("_", "-")
    corner = float(corner_radius)
    neck_dia, neck_len, neck_clearance = map(
        float, (neck_diameter, neck_length, neck_radial_clearance))
    flute_len = reach if flute_length is None else float(flute_length)
    shank_dia, shank_clearance = map(float, (shank_diameter, shank_radial_clearance))
    transition_len = float(shank_transition_length)
    neck_transition_len = float(neck_transition_length)
    neck_relief_dia, neck_relief_len, neck_relief_blend = map(
        float, (neck_relief_diameter, neck_relief_length,
                neck_relief_blend_radius))
    neck_relief_offset_value = (max(0.0, neck_len - neck_transition_len - neck_relief_len)
                                if neck_relief_offset is None else float(neck_relief_offset))
    shank_len = reach - flute_len - transition_len
    neck_main_len_validation = neck_len - neck_transition_len - neck_relief_len
    relief_before_validation = neck_relief_offset_value
    relief_after_validation = neck_len - neck_transition_len - neck_relief_offset_value - neck_relief_len
    blend_adjacent_lengths = [v for v in (relief_before_validation, relief_after_validation, neck_transition_len) if v > 1e-7]
    blend_adjacent_limit = min(blend_adjacent_lengths) if blend_adjacent_lengths else 0.0
    if profile not in ("flat", "ball", "bullnose"):
        raise ValueError("Cutter profile must be flat, ball or bullnose.")
    if (diameter <= 0 or reach <= 0 or angle < 0 or angle >= 90 or
            clearance < 0 or tolerance < 0 or holder_dia < 0 or corner < 0 or
            holder_len < 0 or holder_clearance < 0 or
            neck_dia < 0 or neck_len < 0 or neck_clearance < 0 or
            neck_transition_len < 0 or neck_transition_len > neck_len or
            neck_relief_dia < 0 or neck_relief_len < 0 or
            neck_relief_offset_value < 0 or
            (neck_relief_blend > 1e-7 and neck_relief_len <= 1e-7) or
            (neck_relief_len > 1e-7 and
             (neck_dia <= 0 or neck_relief_dia <= 0 or
              neck_relief_dia >= neck_dia or
              neck_relief_len > neck_len - neck_transition_len or
              neck_relief_offset_value < 0 or
              neck_relief_offset_value + neck_relief_len > neck_len - neck_transition_len + 1e-7 or
              (neck_relief_blend > 1e-7 and
               neck_relief_blend >= min(
                   0.5 * (neck_dia - neck_relief_dia),
                   0.5 * neck_relief_len,
                   blend_adjacent_limit)))) or
            ((neck_relief_dia <= 1e-7) != (neck_relief_len <= 1e-7)) or
            (neck_transition_len > 1e-7 and neck_dia <= 0) or
            flute_len <= 0 or flute_len > reach or
            shank_dia < 0 or shank_clearance < 0 or transition_len < 0 or
            (shank_len > 1e-7 and shank_dia <= 0) or
            (transition_len > 1e-7 and (shank_dia <= 0 or shank_len < -1e-7)) or
            ((neck_dia == 0) != (neck_len == 0)) or
            ((holder_dia == 0) != (holder_len == 0)) or
            (profile == "ball" and flute_len < 0.5 * diameter) or
            (profile == "bullnose" and not (0 < corner < 0.5 * diameter)) or
            (profile != "bullnose" and corner != 0)):
        raise ValueError("Tool diameter/reach must be positive; holder diameter and length must both be zero or both positive; clearances cannot be negative.")
    obstacles_list, seen = [], set()
    def collect(obj):
        if obj is None or obj == source_obj:
            return
        name = getattr(obj, "Name", None)
        if name and name in seen:
            return
        if name:
            seen.add(name)
        children = getattr(obj, "Group", None)
        if children is not None:
            for child in children:
                collect(child)
            return
        if not hasattr(obj, "Shape"):
            return
        other = obj.Shape
        if other is None or other.isNull():
            return
        if not other.isValid() or not other.Solids:
            raise ValueError("Obstacle {} must contain valid solid geometry.".format(obj.Label))
        obstacles_list.append(obj)
    for item in obstacles or []:
        collect(item)

    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldMachiningAccessReport")
    result.Label = "Planar machining access screening"
    report, accessible, blocked, partial, skipped, markers, cutters = [], 0, 0, 0, 0, [], []
    preview_tip_point = None
    holder_markers, holder_envelopes = [], []
    neck_markers, neck_envelopes = [], []
    shank_markers, shank_envelopes = [], []
    transition_markers, transition_envelopes = [], []
    holder_blocked = neck_blocked = shank_blocked = transition_blocked = 0
    neck_blocked_samples = shank_blocked_samples = transition_blocked_samples = 0
    neck_blend_applied_samples = neck_blend_failed_samples = 0
    tested_samples = accessible_samples = blocked_samples = holder_blocked_samples = 0
    radius = 0.5 * diameter + clearance
    holder_radius = 0.5 * holder_dia + holder_clearance if holder_dia > 0 else 0.0
    neck_radius = 0.5 * neck_dia + neck_clearance if neck_dia > 0 else 0.0
    shank_radius = (0.5 * shank_dia + shank_clearance
                    if shank_dia > 0 else radius)
    sample_divisions = 3
    for index, face in enumerate(shape.Faces, 1):
        surface = face.Surface
        if not hasattr(surface, "Axis"):
            skipped += 1
            continue
        try:
            normal = normalized(surface.Axis)
            alignment = -normal.dot(direction)
            deviation = math.degrees(math.acos(max(-1.0, min(1.0, alignment))))
        except Exception:
            skipped += 1
            continue
        if deviation > angle:
            skipped += 1
            continue
        try:
            u0, u1, v0, v1 = face.ParameterRange
            points = []
            for iu in range(sample_divisions):
                u = u0 + (u1 - u0) * (iu + 0.5) / sample_divisions
                for iv in range(sample_divisions):
                    v = v0 + (v1 - v0) * (iv + 0.5) / sample_divisions
                    point = face.valueAt(u, v)
                    if face.isInside(point, 1e-7, True):
                        points.append(point)
        except Exception:
            points = []
        if not points:
            try:
                points = [face.CenterOfMass]
            except Exception:
                skipped += 1
                continue
        face_clear = face_blocked = face_holder_blocked = face_neck_blocked = face_shank_blocked = face_transition_blocked = 0
        face_reasons = set()
        for sample_index, point in enumerate(points, 1):
            tested_samples += 1
            start = point - direction * reach
            try:
                cutter = _make_cutter_access_envelope(
                    direction, point, flute_len, radius, profile, corner)
                if cutter.isNull() or not cutter.isValid():
                    raise ValueError("invalid cutter envelope")
                cutters.append(cutter)
                if preview_tip_point is None:
                    preview_tip_point = point
            except Exception as exc:
                blocked_samples += 1
                face_blocked += 1
                face_reasons.add("cutter-envelope-unavailable: {}".format(exc))
                continue
            transition_envelope = None
            sample_transition_blocked = False
            if transition_len > 1e-7:
                try:
                    transition_start = point - direction * flute_len
                    transition_envelope = Part.makeCone(
                        radius, 0.5 * shank_dia + shank_clearance,
                        transition_len, transition_start, -direction)
                    if transition_envelope.isNull() or not transition_envelope.isValid():
                        raise ValueError("invalid shank transition envelope")
                    transition_envelopes.append(transition_envelope)
                except Exception as exc:
                    sample_transition_blocked = True
                    face_reasons.add("shank-transition-envelope-unavailable: {}".format(exc))
            shank_envelope = None
            sample_shank_blocked = False
            if shank_len > 1e-7:
                try:
                    shank_start = point - direction * reach
                    shank_envelope = Part.makeCylinder(
                        0.5 * shank_dia + shank_clearance,
                        shank_len, shank_start, direction)
                    if shank_envelope.isNull() or not shank_envelope.isValid():
                        raise ValueError("invalid shank envelope")
                    shank_envelopes.append(shank_envelope)
                except Exception as exc:
                    sample_shank_blocked = True
                    face_reasons.add("shank-envelope-unavailable: {}".format(exc))
            neck_envelope = None
            sample_neck_blocked = False
            if neck_dia > 0 and neck_len > 0:
                try:
                    neck_start = start - direction * neck_len
                    neck_cyl_len = neck_len - neck_transition_len
                    neck_parts = []
                    relief_before_len = neck_relief_offset_value
                    relief_after_len = max(0.0, neck_cyl_len - relief_before_len - neck_relief_len)
                    if relief_before_len > 1e-7:
                        neck_parts.append(Part.makeCylinder(
                            neck_radius, relief_before_len, neck_start, direction))
                    if neck_relief_len > 1e-7:
                        relief_start = neck_start + direction * relief_before_len
                        neck_parts.append(Part.makeCylinder(
                            0.5 * neck_relief_dia + neck_clearance,
                            neck_relief_len, relief_start, direction))
                    if relief_after_len > 1e-7:
                        after_start = neck_start + direction * (relief_before_len + neck_relief_len)
                        neck_parts.append(Part.makeCylinder(
                            neck_radius, relief_after_len, after_start, direction))
                    if neck_transition_len > 1e-7:
                        taper_start = neck_start + direction * neck_cyl_len
                        neck_parts.append(Part.makeCone(
                            neck_radius, shank_radius, neck_transition_len,
                            taper_start, direction))
                    if neck_relief_blend > 1e-7:
                        neck_envelope = neck_parts[0]
                        for neck_part in neck_parts[1:]:
                            neck_envelope = neck_envelope.fuse(neck_part)
                        neck_envelope = neck_envelope.removeSplitter()
                        relief_radius = 0.5 * neck_relief_dia + neck_clearance
                        shoulder_positions = []
                        if relief_before_len > 1e-7:
                            shoulder_positions.append(relief_before_len)
                        if relief_after_len > 1e-7:
                            shoulder_positions.append(relief_before_len + neck_relief_len)
                        blend_edges = []
                        for edge in neck_envelope.Edges:
                            curve = getattr(edge, "Curve", None)
                            if not hasattr(curve, "Radius"):
                                continue
                            if abs(float(curve.Radius) - relief_radius) > 1e-5:
                                continue
                            axial = (edge.CenterOfMass - neck_start).dot(direction)
                            if any(abs(axial - position) < 1e-5
                                   for position in shoulder_positions):
                                blend_edges.append(edge)
                        if not blend_edges:
                            raise ValueError("relief blend shoulder edges were not found")
                        neck_envelope = neck_envelope.makeFillet(
                            neck_relief_blend, blend_edges)
                        neck_blend_applied_samples += 1
                    else:
                        neck_envelope = (Part.makeCompound(neck_parts)
                                         if len(neck_parts) > 1 else neck_parts[0])
                    if (neck_envelope.isNull() or not neck_envelope.isValid() or
                            not neck_envelope.Solids):
                        raise ValueError("invalid neck envelope")
                    neck_envelopes.append(neck_envelope)
                except Exception as exc:
                    if neck_relief_blend > 1e-7:
                        neck_blend_failed_samples += 1
                    sample_neck_blocked = True
                    face_reasons.add("neck-envelope-unavailable: {}".format(exc))
            holder_envelope = None
            sample_holder_blocked = False
            if holder_dia > 0 and holder_len > 0:
                try:
                    holder_start = (start - direction * neck_len
                                    if neck_envelope is not None else start)
                    holder_start = holder_start - direction * holder_len
                    holder_envelope = Part.makeCylinder(
                        holder_radius, holder_len, holder_start, direction)
                    if holder_envelope.isNull() or not holder_envelope.isValid():
                        raise ValueError("invalid holder envelope")
                    holder_envelopes.append(holder_envelope)
                except Exception as exc:
                    sample_holder_blocked = True
                    face_reasons.add("holder-envelope-unavailable: {}".format(exc))
            sample_blocked = False
            for obstacle in obstacles_list:
                try:
                    common = cutter.common(obstacle.Shape)
                    overlap = float(common.Volume) if not common.isNull() else 0.0
                    if overlap > tolerance:
                        sample_blocked = True
                        face_reasons.add(obstacle.Label)
                        if not common.isNull():
                            markers.append(common)
                except Exception as exc:
                    sample_blocked = True
                    face_reasons.add("{} (cutter check unavailable: {})".format(
                        obstacle.Label, exc))
                if transition_envelope is not None:
                    try:
                        transition_common = transition_envelope.common(obstacle.Shape)
                        transition_overlap = (float(transition_common.Volume)
                                              if not transition_common.isNull() else 0.0)
                        if transition_overlap > tolerance:
                            sample_transition_blocked = True
                            face_reasons.add("{} (shank transition)".format(obstacle.Label))
                            if not transition_common.isNull():
                                transition_markers.append(transition_common)
                    except Exception as exc:
                        sample_transition_blocked = True
                        face_reasons.add("{} (shank transition check unavailable: {})".format(
                            obstacle.Label, exc))
                if shank_envelope is not None:
                    try:
                        shank_common = shank_envelope.common(obstacle.Shape)
                        shank_overlap = (float(shank_common.Volume)
                                         if not shank_common.isNull() else 0.0)
                        if shank_overlap > tolerance:
                            sample_shank_blocked = True
                            face_reasons.add("{} (shank)".format(obstacle.Label))
                            if not shank_common.isNull():
                                shank_markers.append(shank_common)
                    except Exception as exc:
                        sample_shank_blocked = True
                        face_reasons.add("{} (shank check unavailable: {})".format(
                            obstacle.Label, exc))
                if neck_envelope is not None:
                    try:
                        neck_common = neck_envelope.common(obstacle.Shape)
                        neck_overlap = (float(neck_common.Volume)
                                        if not neck_common.isNull() else 0.0)
                        if neck_overlap > tolerance:
                            sample_neck_blocked = True
                            face_reasons.add("{} (neck)".format(obstacle.Label))
                            if not neck_common.isNull():
                                neck_markers.append(neck_common)
                    except Exception as exc:
                        sample_neck_blocked = True
                        face_reasons.add("{} (neck check unavailable: {})".format(
                            obstacle.Label, exc))
                if holder_envelope is not None:
                    try:
                        holder_common = holder_envelope.common(obstacle.Shape)
                        holder_overlap = (float(holder_common.Volume)
                                          if not holder_common.isNull() else 0.0)
                        if holder_overlap > tolerance:
                            sample_holder_blocked = True
                            face_reasons.add("{} (holder)".format(obstacle.Label))
                            if not holder_common.isNull():
                                holder_markers.append(holder_common)
                    except Exception as exc:
                        sample_holder_blocked = True
                        face_reasons.add("{} (holder check unavailable: {})".format(
                            obstacle.Label, exc))
            # The source part is intentionally excluded from cutter checks:
            # cutter/stock intersection is expected during material removal.
            # Neck and holder, however, must clear the finished part geometry.
            if transition_envelope is not None:
                try:
                    source_transition_common = transition_envelope.common(shape)
                    source_transition_overlap = (float(source_transition_common.Volume)
                                                  if not source_transition_common.isNull() else 0.0)
                    if source_transition_overlap > tolerance:
                        sample_transition_blocked = True
                        face_reasons.add("source part (shank transition interference)")
                        if not source_transition_common.isNull():
                            transition_markers.append(source_transition_common)
                except Exception as exc:
                    sample_transition_blocked = True
                    face_reasons.add("source part (shank transition check unavailable: {})".format(exc))
            if shank_envelope is not None:
                try:
                    source_shank_common = shank_envelope.common(shape)
                    source_shank_overlap = (float(source_shank_common.Volume)
                                             if not source_shank_common.isNull() else 0.0)
                    if source_shank_overlap > tolerance:
                        sample_shank_blocked = True
                        face_reasons.add("source part (shank interference)")
                        if not source_shank_common.isNull():
                            shank_markers.append(source_shank_common)
                except Exception as exc:
                    sample_shank_blocked = True
                    face_reasons.add("source part (shank check unavailable: {})".format(exc))
            if neck_envelope is not None:
                try:
                    source_neck_common = neck_envelope.common(shape)
                    source_neck_overlap = (float(source_neck_common.Volume)
                                           if not source_neck_common.isNull() else 0.0)
                    if source_neck_overlap > tolerance:
                        sample_neck_blocked = True
                        face_reasons.add("source part (neck interference)")
                        if not source_neck_common.isNull():
                            neck_markers.append(source_neck_common)
                except Exception as exc:
                    sample_neck_blocked = True
                    face_reasons.add("source part (neck check unavailable: {})".format(exc))
            if holder_envelope is not None:
                try:
                    source_holder_common = holder_envelope.common(shape)
                    source_holder_overlap = (float(source_holder_common.Volume)
                                             if not source_holder_common.isNull() else 0.0)
                    if source_holder_overlap > tolerance:
                        sample_holder_blocked = True
                        face_reasons.add("source part (holder interference)")
                        if not source_holder_common.isNull():
                            holder_markers.append(source_holder_common)
                except Exception as exc:
                    sample_holder_blocked = True
                    face_reasons.add("source part (holder check unavailable: {})".format(exc))
            if sample_transition_blocked:
                transition_blocked_samples += 1
                face_transition_blocked += 1
            if sample_shank_blocked:
                shank_blocked_samples += 1
                face_shank_blocked += 1
            if sample_neck_blocked:
                neck_blocked_samples += 1
                face_neck_blocked += 1
            if sample_holder_blocked:
                holder_blocked_samples += 1
                face_holder_blocked += 1
            if (sample_blocked or sample_transition_blocked or sample_shank_blocked or
                    sample_neck_blocked or sample_holder_blocked):
                blocked_samples += 1
                face_blocked += 1
            else:
                accessible_samples += 1
                face_clear += 1
        if face_holder_blocked:
            holder_blocked += 1
        if face_neck_blocked:
            neck_blocked += 1
        if face_shank_blocked:
            shank_blocked += 1
        if face_transition_blocked:
            transition_blocked += 1
        if face_blocked == 0:
            accessible += 1
            report.append("Face {}: all {} sampled tool/holder corridors clear.".format(
                index, len(points)))
        elif face_clear > 0:
            partial += 1
            report.append("Face {}: partially accessible; {}/{} samples clear. {}".format(
                index, face_clear, len(points), ", ".join(sorted(face_reasons))))
        else:
            blocked += 1
            report.append("Face {}: blocked at all {} samples. {}".format(
                index, len(points), ", ".join(sorted(face_reasons))))
    if cutters:
        cutter_obj = doc.addObject("Part::Feature", "WaxMoldMachiningToolEnvelopes")
        cutter_obj.Label = "Machining tool access envelopes"
        cutter_obj.Shape = Part.makeCompound(cutters)
        cutter_obj.ViewObject.ShapeColor = (0.2, 0.65, 0.95)
        cutter_obj.ViewObject.Transparency = 88
        result.addObject(cutter_obj)
    if transition_envelopes:
        transition_obj = doc.addObject("Part::Feature", "WaxMoldShankTransitionEnvelopes")
        transition_obj.Label = "Tool shank transition envelopes"
        transition_obj.Shape = Part.makeCompound(transition_envelopes)
        transition_obj.ViewObject.ShapeColor = (0.95, 0.62, 0.18)
        transition_obj.ViewObject.Transparency = 84
        result.addObject(transition_obj)
    if shank_envelopes:
        shank_obj = doc.addObject("Part::Feature", "WaxMoldShankEnvelopes")
        shank_obj.Label = "Tool shank clearance envelopes"
        shank_obj.Shape = Part.makeCompound(shank_envelopes)
        shank_obj.ViewObject.ShapeColor = (0.25, 0.8, 0.55)
        shank_obj.ViewObject.Transparency = 84
        result.addObject(shank_obj)
    if neck_envelopes:
        neck_obj = doc.addObject("Part::Feature", "WaxMoldNeckEnvelopes")
        neck_obj.Label = "Tool neck clearance envelopes"
        neck_obj.Shape = Part.makeCompound(neck_envelopes)
        neck_obj.ViewObject.ShapeColor = (0.75, 0.45, 0.95)
        neck_obj.ViewObject.Transparency = 84
        result.addObject(neck_obj)
    if holder_envelopes:
        holder_obj = doc.addObject("Part::Feature", "WaxMoldHolderEnvelopes")
        holder_obj.Label = "Tool holder clearance envelopes"
        holder_obj.Shape = Part.makeCompound(holder_envelopes)
        holder_obj.ViewObject.ShapeColor = (0.95, 0.65, 0.15)
        holder_obj.ViewObject.Transparency = 82
        result.addObject(holder_obj)
    if markers:
        marker = doc.addObject("Part::Feature", "WaxMoldMachiningAccessBlockers")
        marker.Label = "Machining access obstruction markers"
        marker.Shape = Part.makeCompound(markers)
        marker.ViewObject.ShapeColor = (1.0, 0.0, 0.0)
        result.addObject(marker)
    if transition_markers:
        transition_marker = doc.addObject("Part::Feature", "WaxMoldShankTransitionCollisionMarkers")
        transition_marker.Label = "Tool shank transition collision markers"
        transition_marker.Shape = Part.makeCompound(transition_markers)
        transition_marker.ViewObject.ShapeColor = (1.0, 0.35, 0.05)
        result.addObject(transition_marker)
    if shank_markers:
        shank_marker = doc.addObject("Part::Feature", "WaxMoldShankCollisionMarkers")
        shank_marker.Label = "Tool shank collision markers"
        shank_marker.Shape = Part.makeCompound(shank_markers)
        shank_marker.ViewObject.ShapeColor = (0.1, 0.75, 0.45)
        result.addObject(shank_marker)
    if neck_markers:
        neck_marker = doc.addObject("Part::Feature", "WaxMoldNeckCollisionMarkers")
        neck_marker.Label = "Tool neck collision markers"
        neck_marker.Shape = Part.makeCompound(neck_markers)
        neck_marker.ViewObject.ShapeColor = (0.8, 0.1, 0.8)
        result.addObject(neck_marker)
    if holder_markers:
        holder_marker = doc.addObject("Part::Feature", "WaxMoldHolderCollisionMarkers")
        holder_marker.Label = "Tool holder collision markers"
        holder_marker.Shape = Part.makeCompound(holder_markers)
        holder_marker.ViewObject.ShapeColor = (1.0, 0.25, 0.05)
        result.addObject(holder_marker)
    status = ("machining-access-blocked" if blocked_samples else
              "machining-access-clear" if accessible_samples else
              "no-qualifying-planar-faces")
    values = (
        ("SourceObject", "App::PropertyLink", source_obj),
        ("ApproachDirection", "App::PropertyVector", direction),
        ("ToolDiameter", "App::PropertyLength", diameter),
        ("ToolReach", "App::PropertyLength", reach),
        ("EffectiveCuttingLength", "App::PropertyLength", flute_len),
        ("FluteLength", "App::PropertyLength", flute_len),
        ("ShankDiameter", "App::PropertyLength", shank_dia),
        ("ShankLength", "App::PropertyLength", max(0.0, shank_len)),
        ("ShankTransitionLength", "App::PropertyLength", transition_len),
        ("ShankTransitionBlockedFaceCount", "App::PropertyInteger", transition_blocked),
        ("ShankTransitionBlockedSampleCount", "App::PropertyInteger", transition_blocked_samples),
        ("ShankRadialClearance", "App::PropertyLength", shank_clearance),
        ("ShankBlockedFaceCount", "App::PropertyInteger", shank_blocked),
        ("ShankBlockedSampleCount", "App::PropertyInteger", shank_blocked_samples),
        ("ToolReachMeaning", "App::PropertyString",
         "Total modeled exposed axial tool length from the contact point to the neck/holder transition. FluteLength is the cutting-edge portion; this is not a measured cavity depth or manufacturer tool specification."),
        ("ToolProfile", "App::PropertyEnumeration", profile),
        ("CornerRadius", "App::PropertyLength", corner),
        ("AngularTolerance", "App::PropertyAngle", angle),
        ("RadialClearance", "App::PropertyLength", clearance),
        ("HolderDiameter", "App::PropertyLength", holder_dia),
        ("HolderLength", "App::PropertyLength", holder_len),
        ("HolderRadialClearance", "App::PropertyLength", holder_clearance),
        ("NeckDiameter", "App::PropertyLength", neck_dia),
        ("NeckLength", "App::PropertyLength", neck_len),
        ("NeckTransitionLength", "App::PropertyLength", neck_transition_len),
        ("NeckCylindricalLength", "App::PropertyLength",
         max(0.0, neck_len - neck_transition_len - neck_relief_len)),
        ("NeckReliefDiameter", "App::PropertyLength", neck_relief_dia),
        ("NeckReliefLength", "App::PropertyLength", neck_relief_len),
        ("NeckReliefOffset", "App::PropertyLength", neck_relief_offset_value),
        ("NeckReliefBlendRadius", "App::PropertyLength", neck_relief_blend),
        ("NeckReliefBlendAppliedSampleCount", "App::PropertyInteger",
         neck_blend_applied_samples),
        ("NeckReliefBlendFailedSampleCount", "App::PropertyInteger",
         neck_blend_failed_samples),
        ("NeckReliefRadialClearance", "App::PropertyLength", neck_clearance),
        ("NeckRadialClearance", "App::PropertyLength", neck_clearance),
        ("NeckBlockedFaceCount", "App::PropertyInteger", neck_blocked),
        ("NeckBlockedSampleCount", "App::PropertyInteger", neck_blocked_samples),
        ("HolderBlockedFaceCount", "App::PropertyInteger", holder_blocked),
        ("AccessibleFaceCount", "App::PropertyInteger", accessible),
        ("PartiallyAccessibleFaceCount", "App::PropertyInteger", partial),
        ("BlockedFaceCount", "App::PropertyInteger", blocked),
        ("TestedSampleCount", "App::PropertyInteger", tested_samples),
        ("AccessibleSampleCount", "App::PropertyInteger", accessible_samples),
        ("BlockedSampleCount", "App::PropertyInteger", blocked_samples),
        ("HolderBlockedSampleCount", "App::PropertyInteger", holder_blocked_samples),
        ("SamplesPerFaceAxis", "App::PropertyInteger", sample_divisions),
        ("SkippedFaceCount", "App::PropertyInteger", skipped),
        ("PreviewTipPoint", "App::PropertyVector", preview_tip_point if preview_tip_point is not None else App.Vector(0, 0, 0)),
        ("PreviewSampleAvailable", "App::PropertyBool", preview_tip_point is not None),
        ("PreviewDirection", "App::PropertyVector", direction),
        ("ToolDiameter", "App::PropertyLength", diameter),
        ("FluteLength", "App::PropertyLength", flute_len),
        ("ObstacleCount", "App::PropertyInteger", len(obstacles_list)),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "Each qualifying planar face is screened at a 3x3 UV grid of points inside its trimmed boundary. This is sampled coverage, not continuous full-face proof. Cutter envelopes are checked against supplied obstacles; the source part is excluded from cutter checks because stock intersection is expected. Neck and holder envelopes are checked against both supplied obstacles and the source part to detect interference with finished-part walls. Neck geometry is a simplified compound of coaxial cylinders, an optional reduced-diameter relief section and an optional conical transition; it is not a manufacturer-specific ground tool profile. No spindle nose, collet, flute geometry, pockets/slots, cutting forces, fixturing, rotary axes or actual CAM feasibility."),
    )
    for name, typ, value in values:
        result.addProperty(typ, name, "WaxMold")
        setattr(result, name, value)
    doc.recompute()
    return result




def analyze_planar_machining_directions(
        doc, source_obj, directions, tool_diameter, tool_reach,
        obstacles=None, angular_tolerance=5.0, radial_clearance=0.5,
        holder_diameter=0.0, holder_length=0.0,
        holder_radial_clearance=0.5, volume_tolerance=1e-7,
        tool_profile="flat", corner_radius=0.0,
        neck_diameter=0.0, neck_length=0.0, neck_radial_clearance=0.5,
        flute_length=None, shank_diameter=0.0, shank_radial_clearance=0.5,
        shank_transition_length=0.0, neck_transition_length=0.0,
        neck_relief_diameter=0.0, neck_relief_length=0.0,
        neck_relief_blend_radius=0.0, neck_relief_offset=None):
    """Screen planar-face access from multiple independent tool directions.

    Each direction gets a full cutter/optional-holder corridor report. This
    compares discrete candidate axes; it does not optimize arbitrary 5-axis
    orientations or prove complete toolpath accessibility.
    """
    if directions is None:
        raise ValueError("Provide at least one candidate approach direction.")
    candidates = list(directions)
    if not candidates:
        raise ValueError("Provide at least one candidate approach direction.")
    parent = doc.addObject("App::DocumentObjectGroup",
                           "WaxMoldMultiDirectionMachiningReport")
    parent.Label = "Multi-direction machining access screening"
    reports, summary = [], []
    accessible_total = blocked_total = holder_blocked_total = 0
    neck_blocked_total = shank_blocked_total = shank_blocked_samples_total = 0
    transition_blocked_samples_total = 0
    failed = 0
    seen = set()
    for index, vector in enumerate(candidates, 1):
        try:
            direction = normalized(vector)
            key = (round(direction.x, 8), round(direction.y, 8),
                   round(direction.z, 8))
            if key in seen:
                summary.append("Direction {}: duplicate axis skipped.".format(index))
                continue
            seen.add(key)
            child = analyze_planar_machining_access(
                doc, source_obj, direction, tool_diameter, tool_reach,
                obstacles, angular_tolerance, radial_clearance,
                volume_tolerance, holder_diameter, holder_length,
                holder_radial_clearance, tool_profile, corner_radius,
                neck_diameter, neck_length, neck_radial_clearance,
                flute_length, shank_diameter, shank_radial_clearance,
                shank_transition_length, neck_transition_length,
                neck_relief_diameter, neck_relief_length,
                neck_relief_blend_radius, neck_relief_offset)
            child.Label = "Machining access — direction {} ({:.3f}, {:.3f}, {:.3f})".format(
                index, direction.x, direction.y, direction.z)
            parent.addObject(child)
            reports.append(child)
            accessible_total += int(child.AccessibleFaceCount)
            blocked_total += int(child.BlockedFaceCount)
            holder_blocked_total += int(child.HolderBlockedFaceCount)
            neck_blocked_total += int(child.NeckBlockedFaceCount)
            shank_blocked_total += int(child.ShankBlockedFaceCount)
            shank_blocked_samples_total += int(child.ShankBlockedSampleCount)
            transition_blocked_samples_total += int(child.ShankTransitionBlockedSampleCount)
            summary.append(
                "Direction {} [{:.3f}, {:.3f}, {:.3f}]: {}; accessible={}, blocked={}, transition-blocked={}, shank-blocked={}, neck-blocked={}, holder-blocked={}.".format(
                    index, direction.x, direction.y, direction.z,
                    child.AnalysisStatus, child.AccessibleFaceCount,
                    child.BlockedFaceCount, child.ShankTransitionBlockedFaceCount,
                    child.ShankBlockedFaceCount,
                    child.NeckBlockedFaceCount, child.HolderBlockedFaceCount))
        except Exception as exc:
            failed += 1
            summary.append("Direction {}: analysis unavailable ({}).".format(
                index, exc))
    status = ("multi-direction-analysis-incomplete" if failed else
              "multi-direction-access-found" if accessible_total else
              "no-accessible-candidate-direction")
    values = (
        ("SourceObject", "App::PropertyLink", source_obj),
        ("DirectionReports", "App::PropertyLinkList", reports),
        ("CandidateDirectionCount", "App::PropertyInteger", len(seen)),
        ("FailedDirectionCount", "App::PropertyInteger", failed),
        ("AccessibleFaceCountTotal", "App::PropertyInteger", accessible_total),
        ("BlockedFaceCountTotal", "App::PropertyInteger", blocked_total),
        ("HolderBlockedFaceCountTotal", "App::PropertyInteger", holder_blocked_total),
        ("NeckBlockedFaceCountTotal", "App::PropertyInteger", neck_blocked_total),
        ("ShankBlockedFaceCountTotal", "App::PropertyInteger", shank_blocked_total),
        ("ShankBlockedSampleCountTotal", "App::PropertyInteger", shank_blocked_samples_total),
        ("ShankTransitionLength", "App::PropertyLength", float(shank_transition_length)),
        ("NeckTransitionLength", "App::PropertyLength", float(neck_transition_length)),
        ("NeckCylindricalLength", "App::PropertyLength",
         max(0.0, float(neck_length) - float(neck_transition_length) -
             float(neck_relief_length))),
        ("NeckReliefDiameter", "App::PropertyLength", float(neck_relief_diameter)),
        ("NeckReliefLength", "App::PropertyLength", float(neck_relief_length)),
        ("NeckReliefOffset", "App::PropertyLength",
         float(max(0.0, float(neck_length) - float(neck_transition_length) - float(neck_relief_length)) if neck_relief_offset is None else neck_relief_offset)),
        ("NeckReliefBlendRadius", "App::PropertyLength",
         float(neck_relief_blend_radius)),
        ("NeckReliefBlendAppliedSampleCountTotal", "App::PropertyInteger",
         sum(int(item.NeckReliefBlendAppliedSampleCount) for item in reports)),
        ("NeckReliefBlendFailedSampleCountTotal", "App::PropertyInteger",
         sum(int(item.NeckReliefBlendFailedSampleCount) for item in reports)),
        ("NeckReliefRadialClearance", "App::PropertyLength",
         float(neck_radial_clearance)),
        ("ShankTransitionBlockedFaceCountTotal", "App::PropertyInteger",
         sum(int(item.ShankTransitionBlockedFaceCount) for item in reports)),
        ("ShankTransitionBlockedSampleCountTotal", "App::PropertyInteger",
         transition_blocked_samples_total),
        ("ToolReach", "App::PropertyLength", float(tool_reach)),
        ("EffectiveCuttingLength", "App::PropertyLength",
         float(tool_reach if flute_length is None else flute_length)),
        ("FluteLength", "App::PropertyLength",
         float(tool_reach if flute_length is None else flute_length)),
        ("ShankDiameter", "App::PropertyLength", float(shank_diameter)),
        ("ShankLength", "App::PropertyLength",
         max(0.0, float(tool_reach) -
             float(tool_reach if flute_length is None else flute_length) -
             float(shank_transition_length))),
        ("ShankRadialClearance", "App::PropertyLength", float(shank_radial_clearance)),
        ("ToolReachMeaning", "App::PropertyString",
         "Total modeled exposed axial tool length from the contact point to the neck/holder transition. FluteLength is the cutting-edge portion; this is not a measured cavity depth or manufacturer tool specification."),
        ("NeckDiameter", "App::PropertyLength", float(neck_diameter)),
        ("NeckLength", "App::PropertyLength", float(neck_length)),
        ("NeckRadialClearance", "App::PropertyLength", float(neck_radial_clearance)),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", summary),
        ("AnalysisLimitation", "App::PropertyString",
         "Discrete candidate-axis screening only. Counts are summed across directions and are not unique-face totals. No arbitrary orientation optimization, full surface coverage, continuous collision proof, machine travel/rotary limits, fixture setup, spindle geometry or CAM toolpath validation. Neck is a simplified compound envelope with optional reduced-diameter relief, native B-rep shoulder fillets and conical transition; it is not a manufacturer-ground tool profile."),
    )
    for name, typ, value in values:
        parent.addProperty(typ, name, "WaxMold")
        setattr(parent, name, value)
    doc.recompute()
    return parent


def analyze_cylindrical_machining_features(doc, source_obj,
                                           minimum_depth_diameter_ratio=1.0,
                                           angular_tolerance_degrees=5.0,
                                           cutter_diameter=None,
                                           radial_clearance=0.0):
    """Screen cylindrical B-rep faces for bore topology and tool fit.

    Blind/through classification is conservative and based on adjacent planar
    end faces. Complex intersections and counterbores may remain ambiguous.
    """
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("Select one source solid.")
    shape = source_obj.Shape
    if shape is None or shape.isNull() or not shape.isValid() or not shape.Solids:
        raise ValueError("Source must contain valid solid geometry.")
    ratio_limit = float(minimum_depth_diameter_ratio)
    angular = float(angular_tolerance_degrees)
    clearance = float(radial_clearance)
    tool_dia = None if cutter_diameter is None else float(cutter_diameter)
    if (ratio_limit < 0 or angular < 0 or angular >= 90 or clearance < 0 or
            (tool_dia is not None and tool_dia <= 0)):
        raise ValueError("Invalid L/D threshold, angular tolerance, cutter diameter or radial clearance.")

    def edge_matches(face_a, face_b):
        for edge_a in face_a.Edges:
            for edge_b in face_b.Edges:
                try:
                    if edge_a.isSame(edge_b):
                        yield edge_a
                except Exception:
                    pass

    def cap_at_end(cyl_face, axis, origin, axial_value, radius):
        disk_area = math.pi * radius * radius
        tolerance = max(1e-5, radius * 1e-4)
        for neighbor_index, neighbor in enumerate(shape.Faces, 1):
            if neighbor.isSame(cyl_face):
                continue
            shared = list(edge_matches(cyl_face, neighbor))
            if not shared:
                continue
            end_edges = []
            for edge in shared:
                values = [(vertex.Point - origin).dot(axis)
                          for vertex in edge.Vertexes]
                if values and max(abs(value - axial_value)
                                  for value in values) <= tolerance:
                    end_edges.append(edge)
            if not end_edges:
                continue
            surface = neighbor.Surface
            if hasattr(surface, "Radius"):
                continue
            try:
                u0, u1, v0, v1 = neighbor.ParameterRange
                point = neighbor.valueAt(0.5 * (u0 + u1),
                                         0.5 * (v0 + v1))
                normal = neighbor.normalAt(0.5 * (u0 + u1),
                                           0.5 * (v0 + v1))
                normal.normalize()
                center_delta = neighbor.CenterOfMass - origin
                radial_offset = center_delta - axis * center_delta.dot(axis)
                plane_alignment = abs(normal.dot(axis))
                area_ratio = float(neighbor.Area) / disk_area
                if (plane_alignment >= math.cos(math.radians(angular)) and
                        radial_offset.Length <= max(radius * 0.05, 0.02) and
                        0.80 <= area_ratio <= 1.20):
                    return True
            except Exception:
                continue
        return False

    features, report = [], []
    skipped = 0
    for index, face in enumerate(shape.Faces, 1):
        surface = face.Surface
        if not all(hasattr(surface, attr)
                   for attr in ("Radius", "Axis", "Center")):
            continue
        try:
            radius = float(surface.Radius)
            axis = normalized(surface.Axis)
            origin = surface.Center
            u0, u1, v0, v1 = face.ParameterRange
            sample = face.valueAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
            normal = face.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
            radial = sample - origin
            radial = radial - axis * radial.dot(axis)
            if radial.Length <= 1e-8 or radius <= 1e-8:
                skipped += 1
                continue
            radial.normalize()
            normal.normalize()
            alignment = normal.dot(radial)
            deviation = math.degrees(math.acos(
                max(-1.0, min(1.0, abs(alignment)))))
            if deviation > angular:
                skipped += 1
                continue
            axial = [(vertex.Point - origin).dot(axis)
                     for vertex in face.Vertexes]
            if not axial:
                skipped += 1
                continue
            low, high = min(axial), max(axial)
            span = high - low
            diameter = 2.0 * radius
            ratio = span / diameter if diameter > 1e-9 else 0.0
            kind = ("probable-internal-bore" if alignment < 0
                    else "external-cylinder")
            topology = "not-applicable"
            if kind == "probable-internal-bore":
                low_cap = cap_at_end(face, axis, origin, low, radius)
                high_cap = cap_at_end(face, axis, origin, high, radius)
                if low_cap != high_cap:
                    topology = "probable-blind-hole"
                elif not low_cap and not high_cap:
                    topology = "probable-through-hole"
                else:
                    topology = "ambiguous-cylindrical-cavity"
            depth_class = ("deep-bore-candidate"
                           if kind == "probable-internal-bore" and
                           ratio >= ratio_limit
                           else "shallow-or-unclassified")
            tool_status = "not-checked"
            if tool_dia is not None and kind == "probable-internal-bore":
                available = diameter - 2.0 * clearance
                tool_status = ("tool-diameter-fits-bore"
                               if tool_dia <= available + 1e-9
                               else "tool-too-large-for-bore")
            item = {
                "face_index": index, "kind": kind,
                "topology": topology, "depth_class": depth_class,
                "tool_status": tool_status, "radius": radius,
                "diameter": diameter, "axial_length": span,
                "depth_diameter_ratio": ratio,
            }
            features.append(item)
            report.append(
                "Face {}: {}; {}; diameter {:.3f} mm; axial span {:.3f} mm; "
                "L/D {:.3f}; {}; {}".format(
                    index, kind, topology, diameter, span, ratio,
                    depth_class, tool_status))
        except Exception as exc:
            skipped += 1
            report.append("Face {}: cylindrical feature check skipped ({})".format(
                index, exc))

    result = doc.addObject("App::DocumentObjectGroup",
                           "WaxMoldCylindricalFeatureReport")
    result.Label = "Cylindrical machining feature report"
    values = (
        ("SourceObject", "App::PropertyLink", source_obj),
        ("MinimumDepthDiameterRatio", "App::PropertyFloat", ratio_limit),
        ("AngularTolerance", "App::PropertyAngle", angular),
        ("CutterDiameter", "App::PropertyLength", tool_dia or 0.0),
        ("RadialClearance", "App::PropertyLength", clearance),
        ("CylindricalFaceCount", "App::PropertyInteger", len(features)),
        ("ProbableBoreCount", "App::PropertyInteger",
         sum(1 for item in features if item["kind"] == "probable-internal-bore")),
        ("ProbableBlindHoleCount", "App::PropertyInteger",
         sum(1 for item in features if item["topology"] == "probable-blind-hole")),
        ("ProbableThroughHoleCount", "App::PropertyInteger",
         sum(1 for item in features if item["topology"] == "probable-through-hole")),
        ("AmbiguousBoreCount", "App::PropertyInteger",
         sum(1 for item in features if item["topology"] == "ambiguous-cylindrical-cavity")),
        ("DeepBoreCandidateCount", "App::PropertyInteger",
         sum(1 for item in features if item["depth_class"] == "deep-bore-candidate")),
        ("ToolTooLargeBoreCount", "App::PropertyInteger",
         sum(1 for item in features if item["tool_status"] == "tool-too-large-for-bore")),
        ("SkippedFaceCount", "App::PropertyInteger", skipped),
        ("AnalysisStatus", "App::PropertyString",
         "features-found" if features else "no-cylindrical-features-found"),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "Topology classification is conservative and depends on planar end-face adjacency and approximate disk area. Counterbores, intersecting passages, partial cylinders, fillets and complex cavities may be ambiguous. Does not establish actual drilling strategy, holder access, cutting conditions or CAM feasibility."),
    )
    for name, typ, value in values:
        result.addProperty(typ, name, "WaxMold")
        setattr(result, name, value)
    doc.recompute()
    return result




def analyze_narrow_machining_gaps(doc, source_obj, cutter_diameter,
                                  radial_clearance=0.0,
                                  angular_tolerance_degrees=3.0,
                                  alignment_tolerance=0.25,
                                  distance_tolerance=1e-7):
    """Find opposing planar-face gaps narrower than a selected cutter.

    Results are narrow-gap candidates, not definitive slot recognition:
    thin walls, grooves and other opposed planar geometry can also qualify.
    """
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("Select one source solid.")
    shape = source_obj.Shape
    if shape is None or shape.isNull() or not shape.isValid() or not shape.Solids:
        raise ValueError("Source must contain valid solid geometry.")
    cutter = float(cutter_diameter)
    clearance = float(radial_clearance)
    angular = float(angular_tolerance_degrees)
    alignment = float(alignment_tolerance)
    tolerance = float(distance_tolerance)
    if (cutter <= 0 or clearance < 0 or angular < 0 or angular >= 90 or
            alignment < 0 or alignment >= 1 or tolerance < 0):
        raise ValueError("Invalid cutter diameter, clearance or angular/alignment tolerance.")
    planar = []
    for index, face in enumerate(shape.Faces, 1):
        surface = face.Surface
        try:
            surface_type = type(surface).__name__.lower()
            is_plane = isinstance(surface, Part.Plane) or surface_type == "plane"
        except Exception:
            is_plane = type(surface).__name__.lower() == "plane"
        if is_plane:
            try:
                u0, u1, v0, v1 = face.ParameterRange
                normal = face.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
                normal.normalize()
                planar.append((index, face, normal, face.CenterOfMass))
            except Exception:
                continue
    candidate_pairs = []
    target_gap = cutter + 2.0 * clearance
    cos_limit = math.cos(math.radians(angular))
    for i in range(len(planar)):
        index_a, face_a, normal_a, center_a = planar[i]
        for j in range(i + 1, len(planar)):
            index_b, face_b, normal_b, center_b = planar[j]
            if normal_a.dot(normal_b) > -cos_limit:
                continue
            delta = center_b - center_a
            projected = abs(delta.dot(normal_a))
            if projected <= tolerance:
                continue
            lateral = delta - normal_a * delta.dot(normal_a)
            if lateral.Length > max(projected * alignment, 0.05):
                continue
            try:
                distance, points, details = face_a.distToShape(face_b)
                distance = float(distance)
            except Exception:
                continue
            if distance <= tolerance or distance >= target_gap:
                continue
            candidate_pairs.append({
                "face_a": index_a, "face_b": index_b,
                "gap": distance, "projected_gap": projected,
                "lateral_offset": lateral.Length,
                "cutter_diameter": cutter,
                "required_gap": target_gap,
            })
    report = [
        "Faces {} / {}: opposing planar gap {:.3f} mm; projected {:.3f} mm; "
        "selected cutter + clearance envelope {:.3f} mm — narrow-gap candidate".format(
            item["face_a"], item["face_b"], item["gap"],
            item["projected_gap"], item["required_gap"])
        for item in candidate_pairs
    ]
    result = doc.addObject("App::DocumentObjectGroup",
                           "WaxMoldNarrowGapReport")
    result.Label = "Narrow machining gap report"
    values = (
        ("SourceObject", "App::PropertyLink", source_obj),
        ("CutterDiameter", "App::PropertyLength", cutter),
        ("RadialClearance", "App::PropertyLength", clearance),
        ("RequiredGap", "App::PropertyLength", target_gap),
        ("AngularTolerance", "App::PropertyAngle", angular),
        ("AlignmentTolerance", "App::PropertyFloat", alignment),
        ("CandidatePairCount", "App::PropertyInteger", len(candidate_pairs)),
        ("AnalysisStatus", "App::PropertyString",
         "narrow-gap-candidates-found" if candidate_pairs else "no-narrow-gap-candidates"),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "Opposing planar-face proximity screening only. Candidates can include thin walls or non-slot geometry; it does not prove a slot, determine tool approach/access, check holder collision, corner radius, tool deflection, or generate CAM paths."),
    )
    for name, typ, value in values:
        result.addProperty(typ, name, "WaxMold")
        setattr(result, name, value)
    doc.recompute()
    return result



def analyze_internal_radius_candidates(doc, source_obj, cutter_diameter,
                                        radial_clearance=0.0,
                                        full_cylinder_tolerance_degrees=5.0,
                                        angular_tolerance_degrees=5.0,
                                        tool_profile="flat", corner_radius=0.0):
    """Screen concave partial cylindrical faces as internal-radius candidates.

    Full cylindrical bores are deliberately excluded. Partial concave
    cylindrical faces can represent internal corner fillets, but may also be
    grooves or other curved cavities; topology is not proven to be a fillet.
    """
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("Select one source solid.")
    shape = source_obj.Shape
    if shape is None or shape.isNull() or not shape.isValid() or not shape.Solids:
        raise ValueError("Source must contain valid solid geometry.")
    cutter = float(cutter_diameter)
    clearance = float(radial_clearance)
    full_tol = float(full_cylinder_tolerance_degrees)
    angular = float(angular_tolerance_degrees)
    if (cutter <= 0 or clearance < 0 or full_tol < 0 or full_tol >= 90 or
            angular < 0 or angular >= 90):
        raise ValueError("Invalid cutter diameter, clearance or angular tolerance.")
    profile = str(tool_profile).strip().lower().replace("_", "-")
    corner = float(corner_radius)
    if profile not in ("flat", "ball", "bullnose"):
        raise ValueError("Tool profile must be flat, ball or bullnose.")
    if ((profile == "bullnose" and not (0 < corner < cutter * 0.5)) or
            (profile != "bullnose" and corner != 0)):
        raise ValueError("Bullnose requires a positive corner radius smaller than cutter radius; other profiles require zero corner radius.")
    tool_radius = cutter * 0.5 + clearance
    # Compare the local corner-contact radius, not the full shank radius.
    contact_radius = (0.0 if profile == "flat" else
                      tool_radius if profile == "ball" else corner + clearance)
    candidates, report = [], []
    skipped = 0
    for index, face in enumerate(shape.Faces, 1):
        surface = face.Surface
        if not all(hasattr(surface, attr)
                   for attr in ("Radius", "Axis", "Center")):
            continue
        try:
            radius = float(surface.Radius)
            if radius <= 1e-8:
                skipped += 1
                continue
            u0, u1, v0, v1 = face.ParameterRange
            angular_span = abs(float(u1) - float(u0))
            if angular_span > 2.0 * math.pi + 1e-6:
                angular_span = angular_span % (2.0 * math.pi)
            span_degrees = math.degrees(angular_span)
            if span_degrees >= 360.0 - full_tol:
                continue
            sample = face.valueAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
            normal = face.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
            axis = normalized(surface.Axis)
            radial = sample - surface.Center
            radial = radial - axis * radial.dot(axis)
            if radial.Length <= 1e-8:
                skipped += 1
                continue
            radial.normalize()
            normal.normalize()
            alignment = normal.dot(radial)
            deviation = math.degrees(math.acos(
                max(-1.0, min(1.0, abs(alignment)))))
            if deviation > angular:
                skipped += 1
                continue
            if alignment >= 0:
                continue
            fit_status = ("corner-contact-fits-candidate"
                          if contact_radius <= radius + 1e-9
                          else "corner-contact-radius-too-large")
            item = {
                "face_index": index, "radius": radius,
                "angular_span_degrees": span_degrees,
                "tool_radius": tool_radius,
                "corner_contact_radius": contact_radius,
                "fit_status": fit_status,
            }
            candidates.append(item)
            report.append(
                "Face {}: concave partial-cylinder radius {:.3f} mm; "
                "span {:.1f}°; profile {}; corner-contact radius {:.3f} mm; "
                "{}; shank/neck clearance not proven.".format(
                    index, radius, span_degrees, profile,
                    contact_radius, fit_status))
        except Exception:
            skipped += 1
    result = doc.addObject("App::DocumentObjectGroup",
                           "WaxMoldInternalRadiusReport")
    result.Label = "Internal radius machining report"
    values = (
        ("SourceObject", "App::PropertyLink", source_obj),
        ("CutterDiameter", "App::PropertyLength", cutter),
        ("RadialClearance", "App::PropertyLength", clearance),
        ("EffectiveToolRadius", "App::PropertyLength", tool_radius),
        ("ToolProfile", "App::PropertyString", profile),
        ("CornerContactRadius", "App::PropertyLength", contact_radius),
        ("CandidateCount", "App::PropertyInteger", len(candidates)),
        ("CornerFitCount", "App::PropertyInteger",
         sum(1 for item in candidates
             if item["fit_status"] == "corner-contact-fits-candidate")),
        ("ToolTooLargeCount", "App::PropertyInteger",
         sum(1 for item in candidates
             if item["fit_status"] == "corner-contact-radius-too-large")),
        ("SkippedFaceCount", "App::PropertyInteger", skipped),
        ("AnalysisStatus", "App::PropertyString",
         "internal-radius-candidates-found" if candidates
         else "no-internal-radius-candidates"),
        ("Report", "App::PropertyStringList", report),
        ("AnalysisLimitation", "App::PropertyString",
         "Only concave partial cylindrical faces are screened. They may be fillets, grooves or other curved cavities; full bores are excluded. The comparison uses profile corner-contact radius (flat=0, ball=effective cutter radius, bullnose=corner radius plus radial clearance). Shank/neck interference, holder clearance, topology, cutter deflection and CAM feasibility are not proven."),
    )
    for name, typ, value in values:
        result.addProperty(typ, name, "WaxMold")
        setattr(result, name, value)
    doc.recompute()
    return result
