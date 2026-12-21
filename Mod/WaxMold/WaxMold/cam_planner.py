"""Generic geometry-driven CAM planning for WaxMold.

All dimensions are user/tool-library supplied. This module creates candidate
surface-finishing paths and geometric stock-removal estimates. It intentionally
does not emit machine-specific NC code or claim cutting-process validation.
"""
import math
import FreeCAD as App
import Part

from .machining_suite import fibonacci_sphere_directions, analyze_comprehensive_machining
from .core_geometry import (
    analyze_cylindrical_machining_features,
    analyze_narrow_machining_gaps,
    analyze_internal_radius_candidates,
    _make_translation_swept_envelope,
)

TOOL_KINDS = (
    "flat-endmill", "ball-endmill", "bullnose-endmill", "drill",
    "reamer", "tap", "chamfer-mill", "lollipop", "dovetail",
    "t-slot", "spot-drill"
)


def _add_property(obj, kind, name, value, group="WaxMold"):
    if not hasattr(obj, name):
        obj.addProperty(kind, name, group)
    setattr(obj, name, value)


def create_tool_definition(doc, label, tool_kind, diameter, cutting_length,
                           overall_reach, shank_diameter, flute_count=0,
                           corner_radius=0.0, holder_diameter=0.0,
                           holder_length=0.0, thread_designation="",
                           tool_number=0, stepover_fraction=0.35,
                           stepdown_fraction=0.5):
    """Create a parametric, user-defined tool record; no vendor data is assumed."""
    kind = str(tool_kind).strip().lower()
    diameter, cutting_length, reach, shank = map(
        float, (diameter, cutting_length, overall_reach, shank_diameter))
    corner, holder_dia, holder_len = map(
        float, (corner_radius, holder_diameter, holder_length))
    stepover, stepdown = map(float, (stepover_fraction, stepdown_fraction))
    if kind not in TOOL_KINDS:
        raise ValueError("Unsupported tool kind: {}".format(kind))
    if (diameter <= 0 or cutting_length <= 0 or reach < cutting_length or
            shank <= 0 or flute_count < 0 or corner < 0 or
            holder_dia < 0 or holder_len < 0 or
            ((holder_dia == 0) != (holder_len == 0)) or
            not 0 < stepover <= 0.9 or not 0 < stepdown <= 0.9):
        raise ValueError("Invalid tool dimensions, holder pair or step fractions.")
    if kind == "bullnose-endmill" and not 0 < corner < diameter * 0.5:
        raise ValueError("Bullnose corner radius must be between zero and cutter radius.")
    if kind != "bullnose-endmill" and corner != 0:
        raise ValueError("Corner radius is only used for bullnose tools.")
    if kind == "tap" and not str(thread_designation).strip():
        raise ValueError("Tap definition requires a thread designation.")
    obj = doc.addObject("App::FeaturePython", "WaxMoldToolDefinition")
    obj.Label = str(label).strip() or kind
    props = (
        ("ToolKind", "App::PropertyEnumeration", kind),
        ("Diameter", "App::PropertyLength", diameter),
        ("CuttingLength", "App::PropertyLength", cutting_length),
        ("OverallReach", "App::PropertyLength", reach),
        ("ShankDiameter", "App::PropertyLength", shank),
        ("FluteCount", "App::PropertyInteger", int(flute_count)),
        ("CornerRadius", "App::PropertyLength", corner),
        ("HolderDiameter", "App::PropertyLength", holder_dia),
        ("HolderLength", "App::PropertyLength", holder_len),
        ("ThreadDesignation", "App::PropertyString", str(thread_designation)),
        ("ToolNumber", "App::PropertyInteger", int(tool_number)),
        ("StepoverFraction", "App::PropertyFloat", stepover),
        ("StepdownFraction", "App::PropertyFloat", stepdown),
        ("GeometrySource", "App::PropertyString",
         "User-defined nominal geometry; not a manufacturer catalogue record."),
    )
    for name, prop_type, value in props:
        if prop_type == "App::PropertyEnumeration":
            if not hasattr(obj, name):
                obj.addProperty(prop_type, name, "WaxMold")
            setattr(obj, name, list(TOOL_KINDS))
            setattr(obj, name, kind)
        else:
            _add_property(obj, prop_type, name, value)
    doc.recompute()
    return obj


def validate_tool_definition(tool):
    required = ("ToolKind", "Diameter", "CuttingLength", "OverallReach",
                "ShankDiameter", "StepoverFraction", "StepdownFraction")
    if tool is None or any(not hasattr(tool, item) for item in required):
        raise ValueError("Select WaxMold tool-definition objects.")
    kind = str(tool.ToolKind)
    if kind not in TOOL_KINDS:
        raise ValueError("Unknown tool kind on {}.".format(tool.Label))
    if (float(tool.Diameter.Value) <= 0 or
            float(tool.CuttingLength.Value) <= 0 or
            float(tool.OverallReach.Value) < float(tool.CuttingLength.Value) or
            float(tool.ShankDiameter.Value) <= 0):
        raise ValueError("Tool {} has invalid dimensions.".format(tool.Label))
    return tool


def _tool_score(tool, feature_kind, feature):
    kind = str(tool.ToolKind)
    diameter = float(tool.Diameter.Value)
    radius = float(tool.CornerRadius.Value) if hasattr(tool, "CornerRadius") else 0.0
    if feature_kind == "planar-face":
        allowed = ("flat-endmill", "ball-endmill", "bullnose-endmill")
        return (100.0 - diameter * 0.001) if kind in allowed else None
    if feature_kind == "curved-face":
        return (100.0 - diameter * 0.001) if kind in (
            "ball-endmill", "bullnose-endmill", "lollipop") else None
    if feature_kind == "bore":
        bore_dia = feature["diameter"]
        if diameter > bore_dia + 1e-7:
            return None
        if feature.get("axial_length", 0.0) > float(tool.CuttingLength.Value) + 1e-7:
            return None
        if kind == "drill":
            return 120.0 - abs(bore_dia - diameter) * 10.0
        if kind == "reamer":
            return 110.0 - abs(bore_dia - diameter) * 10.0
        return None
    if feature_kind == "internal-radius":
        if kind not in ("ball-endmill", "bullnose-endmill", "lollipop"):
            return None
        if kind == "bullnose-endmill" and radius > feature["radius"]:
            return None
        if kind == "ball-endmill" and diameter * 0.5 > feature["radius"]:
            return None
        return 115.0 - diameter * 0.001
    if feature_kind == "slot":
        return 100.0 - diameter * 0.001 if kind == "flat-endmill" else None
    return None


def choose_tool_for_feature(tools, feature_kind, feature):
    candidates = []
    for tool in tools:
        validate_tool_definition(tool)
        score = _tool_score(tool, feature_kind, feature)
        if score is not None:
            candidates.append((score, tool))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1] if candidates else None


def _face_normal(face, u, v):
    normal = face.normalAt(u, v)
    if normal.Length <= 1e-10:
        raise ValueError("Face returned a zero normal.")
    normal.normalize()
    return normal


def _sample_face_rows(face, sample_density, stepover):
    u0, u1, v0, v1 = face.ParameterRange
    nu = max(4, int(sample_density))
    nv = max(4, int(sample_density))
    rows = []
    tolerance = max(1e-5, float(stepover) * 0.05)
    for j in range(nv + 1):
        v = v0 + (v1 - v0) * j / nv
        row = []
        for i in range(nu + 1):
            u = u0 + (u1 - u0) * i / nu
            try:
                point = face.valueAt(u, v)
                if face.isInside(point, tolerance, True):
                    normal = _face_normal(face, u, v)
                    row.append((point, normal, u, v))
                else:
                    row.append(None)
            except Exception:
                row.append(None)
        segments, current = [], []
        previous = None
        for item in row:
            if item is None:
                if len(current) >= 2:
                    segments.append(current)
                current, previous = [], None
                continue
            if previous is not None and (item[0] - previous[0]).Length > max(stepover * 2.5, 1e-5):
                if len(current) >= 2:
                    segments.append(current)
                current = []
            current.append(item)
            previous = item
        if len(current) >= 2:
            segments.append(current)
        for segment in segments:
            if j % 2:
                segment.reverse()
            rows.append(segment)
    return rows


def _is_planar(face):
    return "Plane" in face.Surface.__class__.__name__


def _feature_inventory(source_obj):
    shape = source_obj.Shape
    planar, curved, cylindrical, radii = [], [], [], []
    for index, face in enumerate(shape.Faces, 1):
        if _is_planar(face):
            planar.append((index, face))
        else:
            curved.append((index, face))
        surface = face.Surface
        if all(hasattr(surface, key) for key in ("Radius", "Axis", "Center")):
            try:
                sample = face.valueAt(
                    0.5 * (face.ParameterRange[0] + face.ParameterRange[1]),
                    0.5 * (face.ParameterRange[2] + face.ParameterRange[3]))
                normal = _face_normal(face,
                    0.5 * (face.ParameterRange[0] + face.ParameterRange[1]),
                    0.5 * (face.ParameterRange[2] + face.ParameterRange[3]))
                axis = surface.Axis
                radial = sample - surface.Center
                radial = radial - axis * radial.dot(axis)
                if radial.Length > 1e-8:
                    radial.normalize()
                    u0, u1, v0, v1 = face.ParameterRange
                    angular_span = abs(float(u1) - float(u0))
                    if angular_span > 2.0 * math.pi + 1e-6:
                        angular_span = angular_span % (2.0 * math.pi)
                    is_full_cylinder = angular_span >= 2.0 * math.pi - math.radians(5.0)
                    if normal.dot(radial) < 0 and is_full_cylinder:
                        axial_values = [
                            (vertex.Point - surface.Center).dot(surface.Axis)
                            for vertex in face.Vertexes]
                        if axial_values:
                            cylindrical.append({
                                "face_index": index,
                                "diameter": 2.0 * float(surface.Radius),
                                "radius": float(surface.Radius),
                                "axis": App.Vector(surface.Axis),
                                "origin": App.Vector(surface.Center),
                                "axial_min": min(axial_values),
                                "axial_max": max(axial_values),
                                "axial_length": max(axial_values) - min(axial_values),
                            })
                    elif normal.dot(radial) < 0 and not is_full_cylinder:
                        radii.append({"face_index": index,
                                      "radius": float(surface.Radius),
                                      "angular_span_degrees": math.degrees(angular_span)})
            except Exception:
                pass
    return planar, curved, cylindrical, radii


def _make_path_object(doc, label, points, axes, mode, face_index, tool,
                      operation_type="surface-finish"):
    if len(points) < 2:
        return None
    wire = Part.makePolygon(points)
    if wire.isNull() or not wire.isValid():
        return None
    obj = doc.addObject("Part::Feature", "WaxMoldGeneratedToolpath")
    obj.Label = label
    obj.Shape = wire
    _add_property(obj, "App::PropertyString", "OperationType", operation_type)
    _add_property(obj, "App::PropertyString", "AxisMode", mode)
    _add_property(obj, "App::PropertyInteger", "SourceFaceIndex", int(face_index))
    _add_property(obj, "App::PropertyLink", "ToolDefinition", tool)
    _add_property(obj, "App::PropertyVectorList", "ToolAxisSequence", axes)
    _add_property(obj, "App::PropertyVectorList", "ContactPointSequence", points)
    _add_property(obj, "App::PropertyLength", "NominalStepover",
                  float(tool.Diameter.Value) * float(tool.StepoverFraction))
    obj.ViewObject.LineColor = (0.0, 0.75, 1.0)
    obj.ViewObject.LineWidth = 2.0
    return obj


def generate_surface_finish_paths(doc, source_obj, tool, axis_mode="3-axis",
                                  fixed_axis=None, sample_density=24,
                                  angular_tolerance_degrees=5.0,
                                  max_paths=5000, face_indices=None,
                                  stock_allowance=0.0):
    """Generate sampled face-following finishing paths for planar or 5-axis mode.

    3-axis mode accepts planar faces normal to a fixed axis. 5-axis mode follows
    sampled face normals and is a geometric orientation sequence, not machine
    kinematics or a continuous collision proof.
    """
    validate_tool_definition(tool)
    mode = str(axis_mode).lower()
    if mode not in ("3-axis", "5-axis"):
        raise ValueError("Axis mode must be 3-axis or 5-axis.")
    density = int(sample_density)
    if density < 4 or density > 128:
        raise ValueError("Sample density must be between 4 and 128.")
    angular = float(angular_tolerance_degrees)
    if angular < 0 or angular >= 90:
        raise ValueError("Angular tolerance must be in [0, 90).")
    if mode == "3-axis":
        axis = App.Vector(0, 0, 1) if fixed_axis is None else fixed_axis
        if axis.Length <= 1e-10:
            raise ValueError("Fixed tool axis cannot be zero.")
        axis.normalize()
    else:
        axis = None
    kind = str(tool.ToolKind)
    if mode == "5-axis" and kind not in (
            "ball-endmill", "lollipop"):
        raise ValueError("5-axis surface following requires a ball or lollipop tool.")
    stepover = max(0.05, float(tool.Diameter.Value) *
                   float(tool.StepoverFraction))
    radius = 0.5 * float(tool.Diameter.Value)
    allowance = float(stock_allowance)
    if allowance < 0:
        raise ValueError("Stock allowance cannot be negative.")
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldGeneratedToolpaths")
    group.Label = "{} {} paths — {}".format(
        mode, "semi-finishing" if allowance > 0 else "finishing", source_obj.Label)
    path_count = point_count = skipped_faces = 0
    axis_sequences = []
    selected_face_indices = None if face_indices is None else set(int(item) for item in face_indices)
    for face_index, face in enumerate(source_obj.Shape.Faces, 1):
        if selected_face_indices is not None and face_index not in selected_face_indices:
            continue
        if mode == "3-axis":
            if not _is_planar(face):
                skipped_faces += 1
                continue
            u0, u1, v0, v1 = face.ParameterRange
            normal = _face_normal(face, 0.5 * (u0 + u1), 0.5 * (v0 + v1))
            if normal.dot(axis) < math.cos(math.radians(angular)):
                skipped_faces += 1
                continue
        elif _is_planar(face) and face.Area < 1e-8:
            skipped_faces += 1
            continue
        rows = _sample_face_rows(face, density, stepover)
        for row_index, row in enumerate(rows):
            if path_count >= int(max_paths):
                break
            contact_points, tool_axes = [], []
            for point, normal, u, v in row:
                tool_axis = axis if mode == "3-axis" else normal
                center = (point + tool_axis * (radius + allowance)
                          if kind in ("ball-endmill", "lollipop") else
                          point + tool_axis * allowance)
                contact_points.append(center)
                tool_axes.append(tool_axis)
            path = _make_path_object(
                doc, "{} face {} — pass {}".format(
                    "Semi-finish" if allowance > 0 else "Finish",
                    face_index, row_index + 1),
                contact_points, tool_axes, mode, face_index, tool,
                "semi-finishing" if allowance > 0 else "surface-finishing")
            if path is not None:
                group.addObject(path)
                path_count += 1
                point_count += len(contact_points)
                axis_sequences.extend(tool_axes)
        if path_count >= int(max_paths):
            break
    props = (
        ("SourceObject", "App::PropertyLink", source_obj),
        ("ToolDefinition", "App::PropertyLink", tool),
        ("AxisMode", "App::PropertyString", mode),
        ("PathCount", "App::PropertyInteger", path_count),
        ("PointCount", "App::PropertyInteger", point_count),
        ("SkippedFaceCount", "App::PropertyInteger", skipped_faces),
        ("SampleDensity", "App::PropertyInteger", density),
        ("StockAllowance", "App::PropertyLength", allowance),
        ("AnalysisStatus", "App::PropertyString",
         "paths-generated" if path_count else "no-paths-generated"),
        ("Limitations", "App::PropertyStringList", [
            "Paths are sampled UV-row surface-finishing candidates, not offset-contour, pocket-clearing or adaptive roughing strategies.",
            "3-axis mode is fixed-axis planar-face finishing only.",
            "5-axis mode follows sampled face normals; it does not model machine kinematics, rotary limits or continuous orientation interpolation.",
            "Ball/lollipop tool-centre compensation uses a nominal spherical head; manufacturer flute and neck geometry are not modeled.",
            "No feeds, speeds, engagement, deflection, chatter, thermal or surface-finish model is applied.",
            "Toolpaths must be verified and postprocessed for a real machine before use."
        ]),
    )
    for name, prop_type, value in props:
        _add_property(group, prop_type, name, value)
    doc.recompute()
    return group


def generate_drilling_centerlines(doc, source_obj, bore_features, tools):
    """Create drill then reamer candidate centerlines for recognized bores."""
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldDrillingCandidates")
    group.Label = "Drilling and reaming centerline candidates"
    tool_groups, lines, count = {}, [], 0
    for feature in bore_features:
        for kind in ("drill", "reamer"):
            candidates = [item for item in tools if str(item.ToolKind) == kind]
            tool = choose_tool_for_feature(candidates, "bore", feature)
            if tool is None:
                continue
            axis = App.Vector(feature["axis"])
            axis.normalize()
            start = feature["origin"] + axis * feature["axial_max"]
            end = feature["origin"] + axis * feature["axial_min"]
            if (end - start).Length <= 1e-7:
                lines.append("Face {}: axial span too small for a path.".format(feature["face_index"]))
                continue
            key = (kind, tool.Name)
            if key not in tool_groups:
                tool_group = doc.addObject("App::DocumentObjectGroup", "WaxMoldDrillingToolPaths")
                tool_group.Label = "{} paths — {}".format(kind, tool.Label)
                _add_property(tool_group, "App::PropertyLink", "ToolDefinition", tool)
                tool_groups[key] = tool_group
                group.addObject(tool_group)
            path = _make_path_object(
                doc, "Bore {} — {}".format(feature["face_index"], tool.Label),
                [start, end], [-axis, -axis], "3-axis", feature["face_index"],
                tool, "drilling" if kind == "drill" else "reaming")
            if path is not None:
                tool_groups[key].addObject(path)
                count += 1
                lines.append("Face {}: {} candidate with {} over {:.3f} mm.".format(
                    feature["face_index"], kind, tool.Label, (end - start).Length))
    _add_property(group, "App::PropertyLink", "SourceObject", source_obj)
    _add_property(group, "App::PropertyInteger", "PathCount", count)
    _add_property(group, "App::PropertyStringList", "Report", lines)
    _add_property(group, "App::PropertyString", "Limitation",
                  "Bore-axis centerline candidates only. Entry approach, drill-point geometry, breakthrough, peck cycles, actual reamer allowance, thread pitch, tapping synchronization and holder access are not solved.")
    doc.recompute()
    return group

def create_swept_cutter_volume(doc, path_group, tool, maximum_segment_length=None):
    """Create conservative translational cutter sweeps along generated wires."""
    validate_tool_definition(tool)
    if path_group is None or not hasattr(path_group, "Group"):
        raise ValueError("Select a generated WaxMold toolpath group.")
    radius = 0.5 * float(tool.Diameter.Value)
    length = float(tool.CuttingLength.Value)
    sweep_shapes, segment_count = [], 0
    for path in path_group.Group:
        if not hasattr(path, "Shape") or not hasattr(path, "ToolAxisSequence"):
            continue
        points = list(path.ContactPointSequence)
        axes = list(path.ToolAxisSequence)
        if len(points) < 2 or len(points) != len(axes):
            continue
        for index, (start, end) in enumerate(zip(points, points[1:])):
            delta = end - start
            distance = delta.Length
            if distance <= 1e-8:
                continue
            axis = axes[min(index, len(axes) - 1)]
            if axis.Length <= 1e-10:
                continue
            axis.normalize()
            if str(tool.ToolKind) in ("ball-endmill", "lollipop"):
                first_ball = Part.makeSphere(radius, start)
                last_ball = Part.makeSphere(radius, end)
                bridge_length = max(0.0, distance)
                bridge = Part.makeCylinder(radius, bridge_length, start,
                                           delta / distance)
                try:
                    swept = first_ball.fuse(bridge).fuse(last_ball)
                except Exception:
                    swept = Part.makeCompound([first_ball, bridge, last_ball])
            else:
                cutter = Part.makeCylinder(radius, length, start, axis)
                try:
                    swept = _make_translation_swept_envelope(
                        cutter, delta / distance, 0.0, distance)
                except Exception:
                    swept = None
            if swept is None or swept.isNull() or not swept.isValid() or not swept.Solids:
                raise RuntimeError("Cutter sweep failed on generated path segment {}.".format(
                    segment_count + 1))
            sweep_shapes.extend(swept.Solids)
            segment_count += 1
    if not sweep_shapes:
        raise ValueError("No valid cutter sweep segments were generated.")
    compound = Part.makeCompound(sweep_shapes)
    result = doc.addObject("Part::Feature", "WaxMoldSweptCutterVolume")
    result.Label = "Conservative swept cutter volume — {}".format(tool.Label)
    result.Shape = compound
    _add_property(result, "App::PropertyLink", "ToolpathGroup", path_group)
    _add_property(result, "App::PropertyLink", "ToolDefinition", tool)
    _add_property(result, "App::PropertyInteger", "SegmentCount", segment_count)
    _add_property(result, "App::PropertyString", "EnvelopeMeaning",
                  "Translational sweep of nominal cylindrical cutting envelope; flute geometry and changing-axis interpolation are not modeled.")
    doc.recompute()
    return result


def analyze_remaining_stock(doc, stock_obj, part_obj, swept_cutter_obj,
                            volume_tolerance=1e-7):
    """Subtract final part and generated cutter sweeps from selected stock."""
    if any(obj is None or not hasattr(obj, "Shape")
           for obj in (stock_obj, part_obj, swept_cutter_obj)):
        raise ValueError("Select stock, target part and generated swept cutter volume.")
    for obj in (stock_obj, part_obj, swept_cutter_obj):
        if obj.Shape.isNull() or not obj.Shape.isValid():
            raise ValueError("{} has invalid geometry.".format(obj.Label))
    tolerance = float(volume_tolerance)
    if tolerance < 0:
        raise ValueError("Volume tolerance cannot be negative.")
    stock_shape = stock_obj.Shape
    part_common = stock_shape.common(part_obj.Shape)
    if part_common.isNull() or part_common.Volume + tolerance < part_obj.Shape.Volume:
        raise ValueError("Target part is not fully contained in selected stock.")
    initial_excess = stock_shape.cut(part_obj.Shape)
    remaining = initial_excess.cut(swept_cutter_obj.Shape)
    if remaining.isNull():
        remaining = Part.Shape()
    if not remaining.isNull() and (not remaining.isValid()):
        raise RuntimeError("Remaining-stock Boolean produced invalid geometry.")
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldRemainingStockReport")
    result.Label = "Remaining stock analysis"
    if not remaining.isNull() and remaining.Solids:
        rest_obj = doc.addObject("Part::Feature", "WaxMoldRemainingStock")
        rest_obj.Label = "Unremoved stock after generated toolpaths"
        rest_obj.Shape = remaining
        rest_obj.ViewObject.ShapeColor = (0.95, 0.45, 0.08)
        result.addObject(rest_obj)
    initial_volume = float(initial_excess.Volume)
    remaining_volume = 0.0 if remaining.isNull() else float(remaining.Volume)
    removed_volume = max(0.0, initial_volume - remaining_volume)
    props = (
        ("StockObject", "App::PropertyLink", stock_obj),
        ("TargetPart", "App::PropertyLink", part_obj),
        ("SweptCutterVolume", "App::PropertyLink", swept_cutter_obj),
        ("InitialExcessVolume", "App::PropertyVolume", initial_volume),
        ("RemainingVolume", "App::PropertyVolume", remaining_volume),
        ("RemovedVolume", "App::PropertyVolume", removed_volume),
        ("RemovalFraction", "App::PropertyFloat",
         removed_volume / initial_volume if initial_volume > tolerance else 1.0),
        ("AnalysisStatus", "App::PropertyString",
         "remaining-stock-found" if remaining_volume > tolerance else "no-remaining-stock-detected"),
        ("Limitation", "App::PropertyString",
         "Geometric Boolean estimate only. Depends on the supplied stock and simplified swept cutter solids; does not model cutting engagement, tool flute gaps, chip evacuation, holder collision, tolerances or material behaviour."),
    )
    for name, prop_type, value in props:
        _add_property(result, prop_type, name, value)
    doc.recompute()
    return result


def _interpolate_axis(axis_a, axis_b, fraction):
    a = App.Vector(axis_a)
    b = App.Vector(axis_b)
    a.normalize()
    b.normalize()
    dot = max(-1.0, min(1.0, a.dot(b)))
    angle = math.acos(dot)
    if angle < 1e-8:
        return a
    if abs(math.sin(angle)) < 1e-8:
        reference = App.Vector(1, 0, 0) if abs(a.x) < 0.8 else App.Vector(0, 1, 0)
        perpendicular = a.cross(reference)
        perpendicular.normalize()
        result = App.Rotation(perpendicular, math.degrees(math.pi * fraction)).multVec(a)
        result.normalize()
        return result
    result = (a * (math.sin((1.0 - fraction) * angle) / math.sin(angle)) +
              b * (math.sin(fraction * angle) / math.sin(angle)))
    result.normalize()
    return result


def create_swept_tool_assembly_volume(doc, path_group, tool,
                                      maximum_axis_step_degrees=2.0):
    """Build cutter, shank and holder swept envelopes with bounded axis sampling.

    Axis changes are subdivided and their maximum angular deviation is reported
    as a conservative clearance margin; this is not exact continuous rotation.
    """
    validate_tool_definition(tool)
    maximum_step = float(maximum_axis_step_degrees)
    if maximum_step <= 0 or maximum_step > 15:
        raise ValueError("Maximum tool-axis step must be in (0, 15] degrees.")
    cutter_radius = 0.5 * float(tool.Diameter.Value)
    cutter_length = float(tool.CuttingLength.Value)
    reach = float(tool.OverallReach.Value)
    shank_radius = 0.5 * float(tool.ShankDiameter.Value)
    shank_length = max(0.0, reach - cutter_length)
    holder_radius = 0.5 * float(tool.HolderDiameter.Value)
    holder_length = float(tool.HolderLength.Value)
    collected = {"cutter": [], "shank": [], "holder": []}
    max_angle = 0.0
    segment_count = 0

    path_objects = []
    def walk(obj):
        for child in getattr(obj, "Group", []):
            if hasattr(child, "ToolAxisSequence") and hasattr(child, "ContactPointSequence"):
                path_objects.append(child)
            else:
                walk(child)
    walk(path_group)
    if not path_objects:
        raise ValueError("No generated toolpath objects were found.")
    for path in path_objects:
        points = list(path.ContactPointSequence)
        axes = list(path.ToolAxisSequence)
        if len(points) < 2 or len(points) != len(axes):
            continue
        for index, (p0, p1) in enumerate(zip(points, points[1:])):
            a0, a1 = App.Vector(axes[index]), App.Vector(axes[index + 1])
            if a0.Length <= 1e-10 or a1.Length <= 1e-10:
                raise ValueError("Toolpath contains a zero tool axis.")
            a0.normalize()
            a1.normalize()
            dot = max(-1.0, min(1.0, a0.dot(a1)))
            angle = math.degrees(math.acos(dot))
            max_angle = max(max_angle, angle)
            steps = max(1, int(math.ceil(angle / maximum_step)))
            for step in range(steps):
                t0 = float(step) / steps
                t1 = float(step + 1) / steps
                start = p0 + (p1 - p0) * t0
                end = p0 + (p1 - p0) * t1
                axis = _interpolate_axis(a0, a1, t0)
                delta = end - start
                if delta.Length <= 1e-10:
                    continue
                components = []
                component_kinds = []
                if str(tool.ToolKind) in ("ball-endmill", "lollipop"):
                    components.append(Part.makeSphere(cutter_radius, start))
                    component_kinds.append("cutter")
                    bridge_length = max(0.0, cutter_length - cutter_radius)
                    if bridge_length > 1e-7:
                        components.append(Part.makeCylinder(
                            cutter_radius, bridge_length,
                            start + axis * cutter_radius, axis))
                        component_kinds.append("cutter")
                else:
                    components.append(Part.makeCylinder(cutter_radius, cutter_length, start, axis))
                    component_kinds.append("cutter")
                if shank_length > 1e-7:
                    components.append(Part.makeCylinder(
                        shank_radius, shank_length,
                        start + axis * cutter_length, axis))
                    component_kinds.append("shank")
                if holder_radius > 1e-7 and holder_length > 1e-7:
                    components.append(Part.makeCylinder(
                        holder_radius, holder_length,
                        start + axis * reach, axis))
                    component_kinds.append("holder")
                for component, kind in zip(components, component_kinds):
                    swept = _make_translation_swept_envelope(
                        component, delta / delta.Length, 0.0, delta.Length)
                    collected[kind].extend(swept.Solids)
                segment_count += 1
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldSweptToolAssembly")
    result.Label = "Swept cutter / shank / holder — {}".format(tool.Label)
    for kind, shapes in collected.items():
        if not shapes:
            continue
        component_obj = doc.addObject("Part::Feature", "WaxMoldSweptToolComponent")
        component_obj.Label = "Swept {} — {}".format(kind, tool.Label)
        component_obj.Shape = Part.makeCompound(shapes)
        _add_property(component_obj, "App::PropertyString", "ComponentType", kind)
        _add_property(component_obj, "App::PropertyLink", "ToolDefinition", tool)
        result.addObject(component_obj)
    maximum_extent = reach + holder_length + max(
        cutter_radius, shank_radius, holder_radius)
    bounded_angle = min(max_angle, maximum_step)
    angular_margin = 2.0 * maximum_extent * math.sin(
        math.radians(bounded_angle) * 0.5)
    _add_property(result, "App::PropertyLink", "PathGroup", path_group)
    _add_property(result, "App::PropertyLink", "ToolDefinition", tool)
    _add_property(result, "App::PropertyInteger", "SegmentCount", segment_count)
    _add_property(result, "App::PropertyAngle", "MaximumObservedAxisChange", max_angle)
    _add_property(result, "App::PropertyAngle", "MaximumAxisStep", maximum_step)
    _add_property(result, "App::PropertyLength", "AngularApproximationMargin", angular_margin)
    _add_property(result, "App::PropertyString", "Limitation",
                  "Each translation segment is swept at sampled fixed orientations. The angular deviation is converted to a conservative clearance margin; this is not an exact continuous simultaneous rotary sweep.")
    doc.recompute()
    return result


def analyze_swept_tool_assembly_collisions(doc, swept_assemblies,
                                           source_obj, obstacles=None,
                                           required_clearance=0.0,
                                           volume_tolerance=1e-7):
    """Check swept shank/holder against the part and all tool components against obstacles."""
    clearance, tolerance = float(required_clearance), float(volume_tolerance)
    if clearance < 0 or tolerance < 0:
        raise ValueError("Clearance and volume tolerance cannot be negative.")
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldToolAssemblyCollisionReport")
    result.Label = "Swept tool assembly collision report"
    lines, collision_count, clearance_count, unavailable = [], 0, 0, 0
    minimum = None
    targets = []
    if source_obj is not None:
        targets.append(("Target part", source_obj, True))
    obstacle_objects, seen = [], set()
    def collect_obstacle(obj):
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
                collect_obstacle(child)
            return
        if not hasattr(obj, "Shape"):
            return
        if obj.Shape.isNull():
            return
        if not obj.Shape.isValid() or not obj.Shape.Solids:
            raise ValueError("Obstacle {} must contain valid solids.".format(obj.Label))
        obstacle_objects.append(obj)
    for obstacle in obstacles or []:
        collect_obstacle(obstacle)
    for obstacle in obstacle_objects:
        targets.append((obstacle.Label, obstacle, False))
    for assembly in swept_assemblies:
        margin = float(assembly.AngularApproximationMargin.Value)
        for component in getattr(assembly, "Group", []):
            kind = str(component.ComponentType)
            for label, target, is_part in targets:
                if is_part and kind == "cutter":
                    continue
                try:
                    common = component.Shape.common(target.Shape)
                    overlap = float(common.Volume) if not common.isNull() else 0.0
                    distance = float(component.Shape.distToShape(target.Shape)[0])
                except Exception as exc:
                    unavailable += 1
                    lines.append("{} / {}: check unavailable ({})".format(
                        kind, label, exc))
                    continue
                minimum = distance if minimum is None else min(minimum, distance)
                threshold = clearance + margin
                if overlap > tolerance:
                    collision_count += 1
                    status = "COLLISION"
                elif distance + 1e-7 < threshold:
                    clearance_count += 1
                    status = "POTENTIAL COLLISION / CLEARANCE VIOLATION"
                else:
                    status = "clear"
                lines.append("{} / {}: {}; distance {:.5f} mm; angular margin {:.5f} mm".format(
                    kind, label, status, distance, margin))
    for name, kind, value in (
        ("SweptAssemblyCount", "App::PropertyInteger", len(swept_assemblies)),
        ("TargetObject", "App::PropertyLink", source_obj),
        ("RequiredClearance", "App::PropertyLength", clearance),
        ("CollisionCount", "App::PropertyInteger", collision_count),
        ("ClearanceViolationCount", "App::PropertyInteger", clearance_count),
        ("UnavailableCheckCount", "App::PropertyInteger", unavailable),
        ("MinimumClearance", "App::PropertyLength", minimum if minimum is not None else -1.0),
        ("AnalysisStatus", "App::PropertyString",
         "collision" if collision_count else
         "potential-collision" if clearance_count else
         "incomplete" if unavailable else "clear-for-sampled-tool-assembly-sweeps"),
        ("Report", "App::PropertyStringList", lines),
        ("Limitation", "App::PropertyString",
         "Cutter-to-part engagement is excluded. Shank and holder are checked against the target part. All swept components are checked against selected obstacles. Axis variation is sampled and guarded by an angular clearance margin, not an exact continuous 5-axis proof."),
    ):
        _add_property(result, kind, name, value)
    _add_property(result, "App::PropertyLinkList", "SweptAssemblies",
                  list(swept_assemblies))
    doc.recompute()
    return result


def generate_raster_stock_roughing_paths(doc, stock_obj, part_obj, tool,
                                         fixed_axis=None, maximum_samples=50000):
    """Generate coarse 2.5D raster roughing candidates from stock-minus-part.

    The tool axis remains fixed. Sampling is automatically coarsened to respect
    maximum_samples; the result is a planning path, not a validated CNC cycle.
    """
    validate_tool_definition(tool)
    if str(tool.ToolKind) != "flat-endmill":
        raise ValueError("Raster roughing requires a flat-endmill definition.")
    if stock_obj is None or part_obj is None:
        raise ValueError("Select stock and target part for roughing.")
    stock, part = stock_obj.Shape, part_obj.Shape
    if (stock.isNull() or not stock.isValid() or not stock.Solids or
            part.isNull() or not part.isValid() or not part.Solids):
        raise ValueError("Stock and target must be valid solids.")
    common = stock.common(part)
    if common.isNull() or common.Volume + 1e-6 < part.Volume:
        raise ValueError("Target part must be fully contained in the stock solid.")
    axis = App.Vector(0, 0, 1) if fixed_axis is None else App.Vector(fixed_axis)
    if axis.Length <= 1e-10:
        raise ValueError("Roughing tool axis cannot be zero.")
    axis.normalize()
    reference = App.Vector(0, 0, 1) if abs(axis.z) < 0.9 else App.Vector(1, 0, 0)
    basis_u = axis.cross(reference)
    basis_u.normalize()
    basis_v = axis.cross(basis_u)
    basis_v.normalize()
    box = stock.BoundBox
    corners = [
        App.Vector(x, y, z)
        for x in (box.XMin, box.XMax)
        for y in (box.YMin, box.YMax)
        for z in (box.ZMin, box.ZMax)
    ]
    pu = [point.dot(basis_u) for point in corners]
    pv = [point.dot(basis_v) for point in corners]
    pw = [point.dot(axis) for point in corners]
    u_min, u_max = min(pu), max(pu)
    v_min, v_max = min(pv), max(pv)
    w_min, w_max = min(pw), max(pw)
    pitch = max(0.05, float(tool.Diameter.Value) *
                float(tool.StepoverFraction))
    stepdown = max(0.05, float(tool.CuttingLength.Value) *
                   float(tool.StepdownFraction))
    nu = max(1, int(math.ceil((u_max - u_min) / pitch)))
    nv = max(1, int(math.ceil((v_max - v_min) / pitch)))
    nw = max(1, int(math.ceil((w_max - w_min) / stepdown)))
    sample_count = (nu + 1) * (nv + 1) * (nw + 1)
    limit = max(1000, int(maximum_samples))
    if sample_count > limit:
        scale = (float(sample_count) / limit) ** (1.0 / 3.0)
        pitch *= scale
        stepdown *= scale
        nu = max(1, int(math.ceil((u_max - u_min) / pitch)))
        nv = max(1, int(math.ceil((v_max - v_min) / pitch)))
        nw = max(1, int(math.ceil((w_max - w_min) / stepdown)))
        sample_count = (nu + 1) * (nv + 1) * (nw + 1)
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldRasterRoughingPaths")
    group.Label = "Raster stock-roughing paths — {}".format(tool.Label)
    radius = 0.5 * float(tool.Diameter.Value)
    tolerance = max(1e-5, pitch * 0.02)
    path_count = point_count = accepted_samples = rejected_samples = 0
    max_paths = 5000
    for layer in range(nw + 1):
        w = w_max - (w_max - w_min) * layer / max(1, nw)
        for row in range(nv + 1):
            v = v_min + (v_max - v_min) * row / max(1, nv)
            current = []
            for column in range(nu + 1):
                u = u_min + (u_max - u_min) * column / max(1, nu)
                point = basis_u * u + basis_v * v + axis * w
                try:
                    in_stock = stock.isInside(point, tolerance, True)
                    in_part = part.isInside(point, tolerance, True)
                    clear = False
                    if in_stock and not in_part:
                        distance = Part.Vertex(point).distToShape(part)[0]
                        clear = distance + tolerance >= radius
                except Exception:
                    clear = False
                if clear:
                    current.append(point)
                    accepted_samples += 1
                else:
                    rejected_samples += 1
                    if len(current) >= 2:
                        path = _make_path_object(
                            doc, "Rough layer {} — row {}".format(layer + 1, row + 1),
                            current, [axis] * len(current), "3-axis", 0, tool,
                            "stock-roughing")
                        if path is not None:
                            group.addObject(path)
                            path_count += 1
                            point_count += len(current)
                    current = []
            if len(current) >= 2 and path_count < max_paths:
                path = _make_path_object(
                    doc, "Rough layer {} — row {}".format(layer + 1, row + 1),
                    current, [axis] * len(current), "3-axis", 0, tool,
                    "stock-roughing")
                if path is not None:
                    group.addObject(path)
                    path_count += 1
                    point_count += len(current)
            if path_count >= max_paths:
                break
        if path_count >= max_paths:
            break
    _add_property(group, "App::PropertyLink", "StockObject", stock_obj)
    _add_property(group, "App::PropertyLink", "TargetPart", part_obj)
    _add_property(group, "App::PropertyLink", "ToolDefinition", tool)
    _add_property(group, "App::PropertyVector", "ToolAxis", axis)
    _add_property(group, "App::PropertyLength", "ActualRasterPitch", pitch)
    _add_property(group, "App::PropertyLength", "ActualStepdown", stepdown)
    _add_property(group, "App::PropertyInteger", "EstimatedGridSamples", sample_count)
    _add_property(group, "App::PropertyInteger", "AcceptedSampleCount", accepted_samples)
    _add_property(group, "App::PropertyInteger", "RejectedSampleCount", rejected_samples)
    _add_property(group, "App::PropertyInteger", "PathCount", path_count)
    _add_property(group, "App::PropertyInteger", "PointCount", point_count)
    _add_property(group, "App::PropertyString", "AnalysisStatus",
                  "roughing-candidates-generated" if path_count else "no-roughing-paths-generated")
    _add_property(group, "App::PropertyString", "Limitation",
                  "Coarse 2.5D raster candidates from sampled stock-minus-part occupancy. It has no helical entry, ramping, linking, retract/safe-plane planning, rest-material adaptive offsets, exact flute engagement or continuous machine collision proof. Grid coarsening can leave uncut stock.")
    doc.recompute()
    return group


def build_integrated_cam_plan(doc, source_obj, tools, axis_mode="3-axis",
                              fixed_axis=None, sample_density=24,
                              stock_obj=None, obstacles=None,
                              angular_tolerance_degrees=5.0,
                              semi_finish_allowance=0.0):
    """Run feature recognition, tool selection, operation planning and path generation."""
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("Select one target solid.")
    tool_list = [validate_tool_definition(item) for item in (tools or [])]
    if not tool_list:
        raise ValueError("At least one user-defined WaxMold tool is required.")
    if source_obj.Shape.isNull() or not source_obj.Shape.isValid() or not source_obj.Shape.Solids:
        raise ValueError("Target must be valid solid geometry.")
"""Generic geometry-driven CAM planning for WaxMold.

All dimensions are user/tool-library supplied. This module creates candidate
surface-finishing paths and geometric stock-removal estimates. It intentionally
does not emit machine-specific NC code or claim cutting-process validation.
"""
import math
import FreeCAD as App
import Part

from .machining_suite import fibonacci_sphere_directions, analyze_comprehensive_machining
from .core_geometry import (
    analyze_cylindrical_machining_features,
    analyze_narrow_machining_gaps,
    analyze_internal_radius_candidates,
    _make_translation_swept_envelope,
)

TOOL_KINDS = (
    "flat-endmill", "ball-endmill", "bullnose-endmill", "drill",
    "reamer", "tap", "chamfer-mill", "lollipop", "dovetail",
    "t-slot", "spot-drill"
)


def _add_property(obj, kind, name, value, group="WaxMold"):
    if not hasattr(obj, name):
        obj.addProperty(kind, name, group)
    setattr(obj, name, value)


def create_tool_definition(doc, label, tool_kind, diameter, cutting_length,
                           overall_reach, shank_diameter, flute_count=0,
                           corner_radius=0.0, holder_diameter=0.0,
                           holder_length=0.0, thread_designation="",
                           tool_number=0, stepover_fraction=0.35,
                           stepdown_fraction=0.5):
    """Create a parametric, user-defined tool record; no vendor data is assumed."""
    kind = str(tool_kind).strip().lower()
    diameter, cutting_length, reach, shank = map(
        float, (diameter, cutting_length, overall_reach, shank_diameter))
    corner, holder_dia, holder_len = map(
        float, (corner_radius, holder_diameter, holder_length))
    stepover, stepdown = map(float, (stepover_fraction, stepdown_fraction))
    if kind not in TOOL_KINDS:
        raise ValueError("Unsupported tool kind: {}".format(kind))
    if (diameter <= 0 or cutting_length <= 0 or reach < cutting_length or
            shank <= 0 or flute_count < 0 or corner < 0 or
            holder_dia < 0 or holder_len < 0 or
            ((holder_dia == 0) != (holder_len == 0)) or
            not 0 < stepover <= 0.9 or not 0 < stepdown <= 0.9):
        raise ValueError("Invalid tool dimensions, holder pair or step fractions.")
    if kind == "bullnose-endmill" and not 0 < corner < diameter * 0.5:
        raise ValueError("Bullnose corner radius must be between zero and cutter radius.")
    if kind != "bullnose-endmill" and corner != 0:
        raise ValueError("Corner radius is only used for bullnose tools.")
    if kind == "tap" and not str(thread_designation).strip():
        raise ValueError("Tap definition requires a thread designation.")
    obj = doc.addObject("App::FeaturePython", "WaxMoldToolDefinition")
    obj.Label = str(label).strip() or kind
    props = (
        ("ToolKind", "App::PropertyEnumeration", kind),
        ("Diameter", "App::PropertyLength", diameter),
        ("CuttingLength", "App::PropertyLength", cutting_length),
        ("OverallReach", "App::PropertyLength", reach),
        ("ShankDiameter", "App::PropertyLength", shank),
        ("FluteCount", "App::PropertyInteger", int(flute_count)),
        ("CornerRadius", "App::PropertyLength", corner),
        ("HolderDiameter", "App::PropertyLength", holder_dia),
        ("HolderLength", "App::PropertyLength", holder_len),
        ("ThreadDesignation", "App::PropertyString", str(thread_designation)),
        ("ToolNumber", "App::PropertyInteger", int(tool_number)),
        ("StepoverFraction", "App::PropertyFloat", stepover),
        ("StepdownFraction", "App::PropertyFloat", stepdown),
        ("GeometrySource", "App::PropertyString",
         "User-defined nominal geometry; not a manufacturer catalogue record."),
    )
    for name, prop_type, value in props:
        if prop_type == "App::PropertyEnumeration":
            if not hasattr(obj, name):
                obj.addProperty(prop_type, name, "WaxMold")
            setattr(obj, name, list(TOOL_KINDS))
            setattr(obj, name, kind)
        else:
            _add_property(obj, prop_type, name, value)
    doc.recompute()
    return obj


def validate_tool_definition(tool):
    required = ("ToolKind", "Diameter", "CuttingLength", "OverallReach",
                "ShankDiameter", "StepoverFraction", "StepdownFraction")
    if tool is None or any(not hasattr(tool, item) for item in required):
        raise ValueError("Select WaxMold tool-definition objects.")
    kind = str(tool.ToolKind)
    if kind not in TOOL_KINDS:
        raise ValueError("Unknown tool kind on {}.".format(tool.Label))
    if (float(tool.Diameter.Value) <= 0 or
            float(tool.CuttingLength.Value) <= 0 or
            float(tool.OverallReach.Value) < float(tool.CuttingLength.Value) or
            float(tool.ShankDiameter.Value) <= 0):
        raise ValueError("Tool {} has invalid dimensions.".format(tool.Label))
    return tool


def _tool_score(tool, feature_kind, feature):
    kind = str(tool.ToolKind)
    diameter = float(tool.Diameter.Value)
    radius = float(tool.CornerRadius.Value) if hasattr(tool, "CornerRadius") else 0.0
    if feature_kind == "planar-face":
        allowed = ("flat-endmill", "ball-endmill", "bullnose-endmill")
        return (100.0 - diameter * 0.001) if kind in allowed else None
    if feature_kind == "curved-face":
        return (100.0 - diameter * 0.001) if kind in (
            "ball-endmill", "bullnose-endmill", "lollipop") else None
    if feature_kind == "bore":
        bore_dia = feature["diameter"]
        if diameter > bore_dia + 1e-7:
            return None
        if feature.get("axial_length", 0.0) > float(tool.CuttingLength.Value) + 1e-7:
            return None
        if kind == "drill":
            return 120.0 - abs(bore_dia - diameter) * 10.0
        if kind == "reamer":
            return 110.0 - abs(bore_dia - diameter) * 10.0
        return None
    if feature_kind == "internal-radius":
        if kind not in ("ball-endmill", "bullnose-endmill", "lollipop"):
            return None
        if kind == "bullnose-endmill" and radius > feature["radius"]:
            return None
        if kind == "ball-endmill" and diameter * 0.5 > feature["radius"]:
            return None
        return 115.0 - diameter * 0.001
    if feature_kind == "slot":
        return 100.0 - diameter * 0.001 if kind == "flat-endmill" else None
    return None


def choose_tool_for_feature(tools, feature_kind, feature):
    candidates = []
    for tool in tools:
        validate_tool_definition(tool)
        score = _tool_score(tool, feature_kind, feature)
        if score is not None:
            candidates.append((score, tool))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1] if candidates else None


def _face_normal(face, u, v):
    normal = face.normalAt(u, v)
    if normal.Length <= 1e-10:
        raise ValueError("Face returned a zero normal.")
    normal.normalize()
    return normal


def _sample_face_rows(face, sample_density, stepover):
    u0, u1, v0, v1 = face.ParameterRange
    nu = max(4, int(sample_density))
    nv = max(4, int(sample_density))
    rows = []
    tolerance = max(1e-5, float(stepover) * 0.05)
    for j in range(nv + 1):
        v = v0 + (v1 - v0) * j / nv
        row = []
        for i in range(nu + 1):
            u = u0 + (u1 - u0) * i / nu
            try:
                point = face.valueAt(u, v)
                if face.isInside(point, tolerance, True):
                    normal = _face_normal(face, u, v)
                    row.append((point, normal, u, v))
                else:
                    row.append(None)
            except Exception:
                row.append(None)
        segments, current = [], []
        previous = None
        for item in row:
            if item is None:
                if len(current) >= 2:
                    segments.append(current)
                current, previous = [], None
                continue
            if previous is not None and (item[0] - previous[0]).Length > max(stepover * 2.5, 1e-5):
                if len(current) >= 2:
                    segments.append(current)
                current = []
            current.append(item)
            previous = item
        if len(current) >= 2:
            segments.append(current)
        for segment in segments:
            if j % 2:
                segment.reverse()
            rows.append(segment)
    return rows


def _is_planar(face):
    return "Plane" in face.Surface.__class__.__name__


def _feature_inventory(source_obj):
    shape = source_obj.Shape
    planar, curved, cylindrical, radii = [], [], [], []
    for index, face in enumerate(shape.Faces, 1):
        if _is_planar(face):
            planar.append((index, face))
        else:
            curved.append((index, face))
        surface = face.Surface
        if all(hasattr(surface, key) for key in ("Radius", "Axis", "Center")):
            try:
                sample = face.valueAt(
                    0.5 * (face.ParameterRange[0] + face.ParameterRange[1]),
                    0.5 * (face.ParameterRange[2] + face.ParameterRange[3]))
                normal = _face_normal(face,
                    0.5 * (face.ParameterRange[0] + face.ParameterRange[1]),
                    0.5 * (face.ParameterRange[2] + face.ParameterRange[3]))
                axis = surface.Axis
                radial = sample - surface.Center
                radial = radial - axis * radial.dot(axis)
                if radial.Length > 1e-8:
                    radial.normalize()
                    u0, u1, v0, v1 = face.ParameterRange
                    angular_span = abs(float(u1) - float(u0))
                    if angular_span > 2.0 * math.pi + 1e-6:
                        angular_span = angular_span % (2.0 * math.pi)
                    is_full_cylinder = angular_span >= 2.0 * math.pi - math.radians(5.0)
                    if normal.dot(radial) < 0 and is_full_cylinder:
                        axial_values = [
                            (vertex.Point - surface.Center).dot(surface.Axis)
                            for vertex in face.Vertexes]
                        if axial_values:
                            cylindrical.append({
                                "face_index": index,
                                "diameter": 2.0 * float(surface.Radius),
                                "radius": float(surface.Radius),
                                "axis": App.Vector(surface.Axis),
                                "origin": App.Vector(surface.Center),
                                "axial_min": min(axial_values),
                                "axial_max": max(axial_values),
                                "axial_length": max(axial_values) - min(axial_values),
                            })
                    elif normal.dot(radial) < 0 and not is_full_cylinder:
                        radii.append({"face_index": index,
                                      "radius": float(surface.Radius),
                                      "angular_span_degrees": math.degrees(angular_span)})
            except Exception:
                pass
    return planar, curved, cylindrical, radii


def _make_path_object(doc, label, points, axes, mode, face_index, tool,
                      operation_type="surface-finish"):
    if len(points) < 2:
        return None
    wire = Part.makePolygon(points)
    if wire.isNull() or not wire.isValid():
        return None
    obj = doc.addObject("Part::Feature", "WaxMoldGeneratedToolpath")
    obj.Label = label
    obj.Shape = wire
    _add_property(obj, "App::PropertyString", "OperationType", operation_type)
    _add_property(obj, "App::PropertyString", "AxisMode", mode)
    _add_property(obj, "App::PropertyInteger", "SourceFaceIndex", int(face_index))
    _add_property(obj, "App::PropertyLink", "ToolDefinition", tool)
    _add_property(obj, "App::PropertyVectorList", "ToolAxisSequence", axes)
    _add_property(obj, "App::PropertyVectorList", "ContactPointSequence", points)
    _add_property(obj, "App::PropertyLength", "NominalStepover",
                  float(tool.Diameter.Value) * float(tool.StepoverFraction))
    obj.ViewObject.LineColor = (0.0, 0.75, 1.0)
    obj.ViewObject.LineWidth = 2.0
    return obj


def generate_surface_finish_paths(doc, source_obj, tool, axis_mode="3-axis",
                                  fixed_axis=None, sample_density=24,
                                  angular_tolerance_degrees=5.0,
                                  max_paths=5000, face_indices=None,
                                  stock_allowance=0.0):
    """Generate sampled face-following finishing paths for planar or 5-axis mode.

    3-axis mode accepts planar faces normal to a fixed axis. 5-axis mode follows
    sampled face normals and is a geometric orientation sequence, not machine
    kinematics or a continuous collision proof.
    """
    validate_tool_definition(tool)
    mode = str(axis_mode).lower()
    if mode not in ("3-axis", "5-axis"):
        raise ValueError("Axis mode must be 3-axis or 5-axis.")
    density = int(sample_density)
    if density < 4 or density > 128:
        raise ValueError("Sample density must be between 4 and 128.")
    angular = float(angular_tolerance_degrees)
    if angular < 0 or angular >= 90:
        raise ValueError("Angular tolerance must be in [0, 90).")
    if mode == "3-axis":
        axis = App.Vector(0, 0, 1) if fixed_axis is None else fixed_axis
        if axis.Length <= 1e-10:
            raise ValueError("Fixed tool axis cannot be zero.")
        axis.normalize()
    else:
        axis = None
    kind = str(tool.ToolKind)
    if mode == "5-axis" and kind not in (
            "ball-endmill", "lollipop"):
        raise ValueError("5-axis surface following requires a ball or lollipop tool.")
    stepover = max(0.05, float(tool.Diameter.Value) *
                   float(tool.StepoverFraction))
    radius = 0.5 * float(tool.Diameter.Value)
    allowance = float(stock_allowance)
    if allowance < 0:
        raise ValueError("Stock allowance cannot be negative.")
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldGeneratedToolpaths")
    group.Label = "{} {} paths — {}".format(
        mode, "semi-finishing" if allowance > 0 else "finishing", source_obj.Label)
    path_count = point_count = skipped_faces = 0
    axis_sequences = []
    selected_face_indices = None if face_indices is None else set(int(item) for item in face_indices)
    for face_index, face in enumerate(source_obj.Shape.Faces, 1):
        if selected_face_indices is not None and face_index not in selected_face_indices:
            continue
        if mode == "3-axis":
            if not _is_planar(face):
                skipped_faces += 1
                continue
            u0, u1, v0, v1 = face.ParameterRange
            normal = _face_normal(face, 0.5 * (u0 + u1), 0.5 * (v0 + v1))
            if normal.dot(axis) < math.cos(math.radians(angular)):
                skipped_faces += 1
                continue
        elif _is_planar(face) and face.Area < 1e-8:
            skipped_faces += 1
            continue
        rows = _sample_face_rows(face, density, stepover)
        for row_index, row in enumerate(rows):
            if path_count >= int(max_paths):
                break
            contact_points, tool_axes = [], []
            for point, normal, u, v in row:
                tool_axis = axis if mode == "3-axis" else normal
                center = (point + tool_axis * (radius + allowance)
                          if kind in ("ball-endmill", "lollipop") else
                          point + tool_axis * allowance)
                contact_points.append(center)
                tool_axes.append(tool_axis)
            path = _make_path_object(
                doc, "{} face {} — pass {}".format(
                    "Semi-finish" if allowance > 0 else "Finish",
                    face_index, row_index + 1),
                contact_points, tool_axes, mode, face_index, tool,
                "semi-finishing" if allowance > 0 else "surface-finishing")
            if path is not None:
                group.addObject(path)
                path_count += 1
                point_count += len(contact_points)
                axis_sequences.extend(tool_axes)
        if path_count >= int(max_paths):
            break
    props = (
        ("SourceObject", "App::PropertyLink", source_obj),
        ("ToolDefinition", "App::PropertyLink", tool),
        ("AxisMode", "App::PropertyString", mode),
        ("SemiFinishingAllowance", "App::PropertyLength", semi_allowance),
        ("PathCount", "App::PropertyInteger", path_count),
        ("PointCount", "App::PropertyInteger", point_count),
        ("SkippedFaceCount", "App::PropertyInteger", skipped_faces),
        ("SampleDensity", "App::PropertyInteger", density),
        ("StockAllowance", "App::PropertyLength", allowance),
        ("AnalysisStatus", "App::PropertyString",
         "paths-generated" if path_count else "no-paths-generated"),
        ("Limitations", "App::PropertyStringList", [
            "Paths are sampled UV-row surface-finishing candidates, not offset-contour, pocket-clearing or adaptive roughing strategies.",
            "3-axis mode is fixed-axis planar-face finishing only.",
            "5-axis mode follows sampled face normals; it does not model machine kinematics, rotary limits or continuous orientation interpolation.",
            "Ball/lollipop tool-centre compensation uses a nominal spherical head; manufacturer flute and neck geometry are not modeled.",
            "No feeds, speeds, engagement, deflection, chatter, thermal or surface-finish model is applied.",
            "Toolpaths must be verified and postprocessed for a real machine before use."
        ]),
    )
    for name, prop_type, value in props:
        _add_property(group, prop_type, name, value)
    doc.recompute()
    return group


def generate_drilling_centerlines(doc, source_obj, bore_features, tools):
    """Create drill then reamer candidate centerlines for recognized bores."""
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldDrillingCandidates")
    group.Label = "Drilling and reaming centerline candidates"
    tool_groups, lines, count = {}, [], 0
    for feature in bore_features:
        for kind in ("drill", "reamer"):
            candidates = [item for item in tools if str(item.ToolKind) == kind]
            tool = choose_tool_for_feature(candidates, "bore", feature)
            if tool is None:
                continue
            axis = App.Vector(feature["axis"])
            axis.normalize()
            start = feature["origin"] + axis * feature["axial_max"]
            end = feature["origin"] + axis * feature["axial_min"]
            if (end - start).Length <= 1e-7:
                lines.append("Face {}: axial span too small for a path.".format(feature["face_index"]))
                continue
            key = (kind, tool.Name)
            if key not in tool_groups:
                tool_group = doc.addObject("App::DocumentObjectGroup", "WaxMoldDrillingToolPaths")
                tool_group.Label = "{} paths — {}".format(kind, tool.Label)
                _add_property(tool_group, "App::PropertyLink", "ToolDefinition", tool)
                tool_groups[key] = tool_group
                group.addObject(tool_group)
            path = _make_path_object(
                doc, "Bore {} — {}".format(feature["face_index"], tool.Label),
                [start, end], [-axis, -axis], "3-axis", feature["face_index"],
                tool, "drilling" if kind == "drill" else "reaming")
            if path is not None:
                tool_groups[key].addObject(path)
                count += 1
                lines.append("Face {}: {} candidate with {} over {:.3f} mm.".format(
                    feature["face_index"], kind, tool.Label, (end - start).Length))
    _add_property(group, "App::PropertyLink", "SourceObject", source_obj)
    _add_property(group, "App::PropertyInteger", "PathCount", count)
    _add_property(group, "App::PropertyStringList", "Report", lines)
    _add_property(group, "App::PropertyString", "Limitation",
                  "Bore-axis centerline candidates only. Entry approach, drill-point geometry, breakthrough, peck cycles, actual reamer allowance, thread pitch, tapping synchronization and holder access are not solved.")
    doc.recompute()
    return group

def create_swept_cutter_volume(doc, path_group, tool, maximum_segment_length=None):
    """Create conservative translational cutter sweeps along generated wires."""
    validate_tool_definition(tool)
    if path_group is None or not hasattr(path_group, "Group"):
        raise ValueError("Select a generated WaxMold toolpath group.")
    radius = 0.5 * float(tool.Diameter.Value)
    length = float(tool.CuttingLength.Value)
    sweep_shapes, segment_count = [], 0
    for path in path_group.Group:
        if not hasattr(path, "Shape") or not hasattr(path, "ToolAxisSequence"):
            continue
        points = list(path.ContactPointSequence)
        axes = list(path.ToolAxisSequence)
        if len(points) < 2 or len(points) != len(axes):
            continue
        for index, (start, end) in enumerate(zip(points, points[1:])):
            delta = end - start
            distance = delta.Length
            if distance <= 1e-8:
                continue
            axis = axes[min(index, len(axes) - 1)]
            if axis.Length <= 1e-10:
                continue
            axis.normalize()
            if str(tool.ToolKind) in ("ball-endmill", "lollipop"):
                first_ball = Part.makeSphere(radius, start)
                last_ball = Part.makeSphere(radius, end)
                bridge_length = max(0.0, distance)
                bridge = Part.makeCylinder(radius, bridge_length, start,
                                           delta / distance)
                try:
                    swept = first_ball.fuse(bridge).fuse(last_ball)
                except Exception:
                    swept = Part.makeCompound([first_ball, bridge, last_ball])
            else:
                cutter = Part.makeCylinder(radius, length, start, axis)
                try:
                    swept = _make_translation_swept_envelope(
                        cutter, delta / distance, 0.0, distance)
                except Exception:
                    swept = None
            if swept is None or swept.isNull() or not swept.isValid() or not swept.Solids:
                raise RuntimeError("Cutter sweep failed on generated path segment {}.".format(
                    segment_count + 1))
            sweep_shapes.extend(swept.Solids)
            segment_count += 1
    if not sweep_shapes:
        raise ValueError("No valid cutter sweep segments were generated.")
    compound = Part.makeCompound(sweep_shapes)
    result = doc.addObject("Part::Feature", "WaxMoldSweptCutterVolume")
    result.Label = "Conservative swept cutter volume — {}".format(tool.Label)
    result.Shape = compound
    _add_property(result, "App::PropertyLink", "ToolpathGroup", path_group)
    _add_property(result, "App::PropertyLink", "ToolDefinition", tool)
    _add_property(result, "App::PropertyInteger", "SegmentCount", segment_count)
    _add_property(result, "App::PropertyString", "EnvelopeMeaning",
                  "Translational sweep of nominal cylindrical cutting envelope; flute geometry and changing-axis interpolation are not modeled.")
    doc.recompute()
    return result


def analyze_remaining_stock(doc, stock_obj, part_obj, swept_cutter_obj,
                            volume_tolerance=1e-7):
    """Subtract final part and generated cutter sweeps from selected stock."""
    if any(obj is None or not hasattr(obj, "Shape")
           for obj in (stock_obj, part_obj, swept_cutter_obj)):
        raise ValueError("Select stock, target part and generated swept cutter volume.")
    for obj in (stock_obj, part_obj, swept_cutter_obj):
        if obj.Shape.isNull() or not obj.Shape.isValid():
            raise ValueError("{} has invalid geometry.".format(obj.Label))
    tolerance = float(volume_tolerance)
    if tolerance < 0:
        raise ValueError("Volume tolerance cannot be negative.")
    stock_shape = stock_obj.Shape
    part_common = stock_shape.common(part_obj.Shape)
    if part_common.isNull() or part_common.Volume + tolerance < part_obj.Shape.Volume:
        raise ValueError("Target part is not fully contained in selected stock.")
    initial_excess = stock_shape.cut(part_obj.Shape)
    remaining = initial_excess.cut(swept_cutter_obj.Shape)
    if remaining.isNull():
        remaining = Part.Shape()
    if not remaining.isNull() and (not remaining.isValid()):
        raise RuntimeError("Remaining-stock Boolean produced invalid geometry.")
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldRemainingStockReport")
    result.Label = "Remaining stock analysis"
    if not remaining.isNull() and remaining.Solids:
        rest_obj = doc.addObject("Part::Feature", "WaxMoldRemainingStock")
        rest_obj.Label = "Unremoved stock after generated toolpaths"
        rest_obj.Shape = remaining
        rest_obj.ViewObject.ShapeColor = (0.95, 0.45, 0.08)
        result.addObject(rest_obj)
    initial_volume = float(initial_excess.Volume)
    remaining_volume = 0.0 if remaining.isNull() else float(remaining.Volume)
    removed_volume = max(0.0, initial_volume - remaining_volume)
    props = (
        ("StockObject", "App::PropertyLink", stock_obj),
        ("TargetPart", "App::PropertyLink", part_obj),
        ("SweptCutterVolume", "App::PropertyLink", swept_cutter_obj),
        ("InitialExcessVolume", "App::PropertyVolume", initial_volume),
        ("RemainingVolume", "App::PropertyVolume", remaining_volume),
        ("RemovedVolume", "App::PropertyVolume", removed_volume),
        ("RemovalFraction", "App::PropertyFloat",
         removed_volume / initial_volume if initial_volume > tolerance else 1.0),
        ("AnalysisStatus", "App::PropertyString",
         "remaining-stock-found" if remaining_volume > tolerance else "no-remaining-stock-detected"),
        ("Limitation", "App::PropertyString",
         "Geometric Boolean estimate only. Depends on the supplied stock and simplified swept cutter solids; does not model cutting engagement, tool flute gaps, chip evacuation, holder collision, tolerances or material behaviour."),
    )
    for name, prop_type, value in props:
        _add_property(result, prop_type, name, value)
    doc.recompute()
    return result


def _interpolate_axis(axis_a, axis_b, fraction):
    a = App.Vector(axis_a)
    b = App.Vector(axis_b)
    a.normalize()
    b.normalize()
    dot = max(-1.0, min(1.0, a.dot(b)))
    angle = math.acos(dot)
    if angle < 1e-8:
        return a
    if abs(math.sin(angle)) < 1e-8:
        reference = App.Vector(1, 0, 0) if abs(a.x) < 0.8 else App.Vector(0, 1, 0)
        perpendicular = a.cross(reference)
        perpendicular.normalize()
        result = App.Rotation(perpendicular, math.degrees(math.pi * fraction)).multVec(a)
        result.normalize()
        return result
    result = (a * (math.sin((1.0 - fraction) * angle) / math.sin(angle)) +
              b * (math.sin(fraction * angle) / math.sin(angle)))
    result.normalize()
    return result


def create_swept_tool_assembly_volume(doc, path_group, tool,
                                      maximum_axis_step_degrees=2.0):
    """Build cutter, shank and holder swept envelopes with bounded axis sampling.

    Axis changes are subdivided and their maximum angular deviation is reported
    as a conservative clearance margin; this is not exact continuous rotation.
    """
    validate_tool_definition(tool)
    maximum_step = float(maximum_axis_step_degrees)
    if maximum_step <= 0 or maximum_step > 15:
        raise ValueError("Maximum tool-axis step must be in (0, 15] degrees.")
    cutter_radius = 0.5 * float(tool.Diameter.Value)
    cutter_length = float(tool.CuttingLength.Value)
    reach = float(tool.OverallReach.Value)
    shank_radius = 0.5 * float(tool.ShankDiameter.Value)
    shank_length = max(0.0, reach - cutter_length)
    holder_radius = 0.5 * float(tool.HolderDiameter.Value)
    holder_length = float(tool.HolderLength.Value)
    collected = {"cutter": [], "shank": [], "holder": []}
    max_angle = 0.0
    segment_count = 0

    path_objects = []
    def walk(obj):
        for child in getattr(obj, "Group", []):
            if hasattr(child, "ToolAxisSequence") and hasattr(child, "ContactPointSequence"):
                path_objects.append(child)
            else:
                walk(child)
    walk(path_group)
    if not path_objects:
        raise ValueError("No generated toolpath objects were found.")
    for path in path_objects:
        points = list(path.ContactPointSequence)
        axes = list(path.ToolAxisSequence)
        if len(points) < 2 or len(points) != len(axes):
            continue
        for index, (p0, p1) in enumerate(zip(points, points[1:])):
            a0, a1 = App.Vector(axes[index]), App.Vector(axes[index + 1])
            if a0.Length <= 1e-10 or a1.Length <= 1e-10:
                raise ValueError("Toolpath contains a zero tool axis.")
            a0.normalize()
            a1.normalize()
            dot = max(-1.0, min(1.0, a0.dot(a1)))
            angle = math.degrees(math.acos(dot))
            max_angle = max(max_angle, angle)
            steps = max(1, int(math.ceil(angle / maximum_step)))
            for step in range(steps):
                t0 = float(step) / steps
                t1 = float(step + 1) / steps
                start = p0 + (p1 - p0) * t0
                end = p0 + (p1 - p0) * t1
                axis = _interpolate_axis(a0, a1, t0)
                delta = end - start
                if delta.Length <= 1e-10:
                    continue
                components = []
                component_kinds = []
                if str(tool.ToolKind) in ("ball-endmill", "lollipop"):
                    components.append(Part.makeSphere(cutter_radius, start))
                    component_kinds.append("cutter")
                    bridge_length = max(0.0, cutter_length - cutter_radius)
                    if bridge_length > 1e-7:
                        components.append(Part.makeCylinder(
                            cutter_radius, bridge_length,
                            start + axis * cutter_radius, axis))
                        component_kinds.append("cutter")
                else:
                    components.append(Part.makeCylinder(cutter_radius, cutter_length, start, axis))
                    component_kinds.append("cutter")
                if shank_length > 1e-7:
                    components.append(Part.makeCylinder(
                        shank_radius, shank_length,
                        start + axis * cutter_length, axis))
                    component_kinds.append("shank")
                if holder_radius > 1e-7 and holder_length > 1e-7:
                    components.append(Part.makeCylinder(
                        holder_radius, holder_length,
                        start + axis * reach, axis))
                    component_kinds.append("holder")
                for component, kind in zip(components, component_kinds):
                    swept = _make_translation_swept_envelope(
                        component, delta / delta.Length, 0.0, delta.Length)
                    collected[kind].extend(swept.Solids)
                segment_count += 1
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldSweptToolAssembly")
    result.Label = "Swept cutter / shank / holder — {}".format(tool.Label)
    for kind, shapes in collected.items():
        if not shapes:
            continue
        component_obj = doc.addObject("Part::Feature", "WaxMoldSweptToolComponent")
        component_obj.Label = "Swept {} — {}".format(kind, tool.Label)
        component_obj.Shape = Part.makeCompound(shapes)
        _add_property(component_obj, "App::PropertyString", "ComponentType", kind)
        _add_property(component_obj, "App::PropertyLink", "ToolDefinition", tool)
        result.addObject(component_obj)
    maximum_extent = reach + holder_length + max(
        cutter_radius, shank_radius, holder_radius)
    bounded_angle = min(max_angle, maximum_step)
    angular_margin = 2.0 * maximum_extent * math.sin(
        math.radians(bounded_angle) * 0.5)
    _add_property(result, "App::PropertyLink", "PathGroup", path_group)
    _add_property(result, "App::PropertyLink", "ToolDefinition", tool)
    _add_property(result, "App::PropertyInteger", "SegmentCount", segment_count)
    _add_property(result, "App::PropertyAngle", "MaximumObservedAxisChange", max_angle)
    _add_property(result, "App::PropertyAngle", "MaximumAxisStep", maximum_step)
    _add_property(result, "App::PropertyLength", "AngularApproximationMargin", angular_margin)
    _add_property(result, "App::PropertyString", "Limitation",
                  "Each translation segment is swept at sampled fixed orientations. The angular deviation is converted to a conservative clearance margin; this is not an exact continuous simultaneous rotary sweep.")
    doc.recompute()
    return result


def analyze_swept_tool_assembly_collisions(doc, swept_assemblies,
                                           source_obj, obstacles=None,
                                           required_clearance=0.0,
                                           volume_tolerance=1e-7):
    """Check swept shank/holder against the part and all tool components against obstacles."""
    clearance, tolerance = float(required_clearance), float(volume_tolerance)
    if clearance < 0 or tolerance < 0:
        raise ValueError("Clearance and volume tolerance cannot be negative.")
    result = doc.addObject("App::DocumentObjectGroup", "WaxMoldToolAssemblyCollisionReport")
    result.Label = "Swept tool assembly collision report"
    lines, collision_count, clearance_count, unavailable = [], 0, 0, 0
    minimum = None
    targets = []
    if source_obj is not None:
        targets.append(("Target part", source_obj, True))
    obstacle_objects, seen = [], set()
    def collect_obstacle(obj):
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
                collect_obstacle(child)
            return
        if not hasattr(obj, "Shape"):
            return
        if obj.Shape.isNull():
            return
        if not obj.Shape.isValid() or not obj.Shape.Solids:
            raise ValueError("Obstacle {} must contain valid solids.".format(obj.Label))
        obstacle_objects.append(obj)
    for obstacle in obstacles or []:
        collect_obstacle(obstacle)
    for obstacle in obstacle_objects:
        targets.append((obstacle.Label, obstacle, False))
    for assembly in swept_assemblies:
        margin = float(assembly.AngularApproximationMargin.Value)
        for component in getattr(assembly, "Group", []):
            kind = str(component.ComponentType)
            for label, target, is_part in targets:
                if is_part and kind == "cutter":
                    continue
                try:
                    common = component.Shape.common(target.Shape)
                    overlap = float(common.Volume) if not common.isNull() else 0.0
                    distance = float(component.Shape.distToShape(target.Shape)[0])
                except Exception as exc:
                    unavailable += 1
                    lines.append("{} / {}: check unavailable ({})".format(
                        kind, label, exc))
                    continue
                minimum = distance if minimum is None else min(minimum, distance)
                threshold = clearance + margin
                if overlap > tolerance:
                    collision_count += 1
                    status = "COLLISION"
                elif distance + 1e-7 < threshold:
                    clearance_count += 1
                    status = "POTENTIAL COLLISION / CLEARANCE VIOLATION"
                else:
                    status = "clear"
                lines.append("{} / {}: {}; distance {:.5f} mm; angular margin {:.5f} mm".format(
                    kind, label, status, distance, margin))
    for name, kind, value in (
        ("SweptAssemblyCount", "App::PropertyInteger", len(swept_assemblies)),
        ("TargetObject", "App::PropertyLink", source_obj),
        ("RequiredClearance", "App::PropertyLength", clearance),
        ("CollisionCount", "App::PropertyInteger", collision_count),
        ("ClearanceViolationCount", "App::PropertyInteger", clearance_count),
        ("UnavailableCheckCount", "App::PropertyInteger", unavailable),
        ("MinimumClearance", "App::PropertyLength", minimum if minimum is not None else -1.0),
        ("AnalysisStatus", "App::PropertyString",
         "collision" if collision_count else
         "potential-collision" if clearance_count else
         "incomplete" if unavailable else "clear-for-sampled-tool-assembly-sweeps"),
        ("Report", "App::PropertyStringList", lines),
        ("Limitation", "App::PropertyString",
         "Cutter-to-part engagement is excluded. Shank and holder are checked against the target part. All swept components are checked against selected obstacles. Axis variation is sampled and guarded by an angular clearance margin, not an exact continuous 5-axis proof."),
    ):
        _add_property(result, kind, name, value)
    _add_property(result, "App::PropertyLinkList", "SweptAssemblies",
                  list(swept_assemblies))
    doc.recompute()
    return result


def generate_raster_stock_roughing_paths(doc, stock_obj, part_obj, tool,
                                         fixed_axis=None, maximum_samples=50000):
    """Generate coarse 2.5D raster roughing candidates from stock-minus-part.

    The tool axis remains fixed. Sampling is automatically coarsened to respect
    maximum_samples; the result is a planning path, not a validated CNC cycle.
    """
    validate_tool_definition(tool)
    if str(tool.ToolKind) != "flat-endmill":
        raise ValueError("Raster roughing requires a flat-endmill definition.")
    if stock_obj is None or part_obj is None:
        raise ValueError("Select stock and target part for roughing.")
    stock, part = stock_obj.Shape, part_obj.Shape
    if (stock.isNull() or not stock.isValid() or not stock.Solids or
            part.isNull() or not part.isValid() or not part.Solids):
        raise ValueError("Stock and target must be valid solids.")
    common = stock.common(part)
    if common.isNull() or common.Volume + 1e-6 < part.Volume:
        raise ValueError("Target part must be fully contained in the stock solid.")
    axis = App.Vector(0, 0, 1) if fixed_axis is None else App.Vector(fixed_axis)
    if axis.Length <= 1e-10:
        raise ValueError("Roughing tool axis cannot be zero.")
    axis.normalize()
    reference = App.Vector(0, 0, 1) if abs(axis.z) < 0.9 else App.Vector(1, 0, 0)
    basis_u = axis.cross(reference)
    basis_u.normalize()
    basis_v = axis.cross(basis_u)
    basis_v.normalize()
    box = stock.BoundBox
    corners = [
        App.Vector(x, y, z)
        for x in (box.XMin, box.XMax)
        for y in (box.YMin, box.YMax)
        for z in (box.ZMin, box.ZMax)
    ]
    pu = [point.dot(basis_u) for point in corners]
    pv = [point.dot(basis_v) for point in corners]
    pw = [point.dot(axis) for point in corners]
    u_min, u_max = min(pu), max(pu)
    v_min, v_max = min(pv), max(pv)
    w_min, w_max = min(pw), max(pw)
    pitch = max(0.05, float(tool.Diameter.Value) *
                float(tool.StepoverFraction))
    stepdown = max(0.05, float(tool.CuttingLength.Value) *
                   float(tool.StepdownFraction))
    nu = max(1, int(math.ceil((u_max - u_min) / pitch)))
    nv = max(1, int(math.ceil((v_max - v_min) / pitch)))
    nw = max(1, int(math.ceil((w_max - w_min) / stepdown)))
    sample_count = (nu + 1) * (nv + 1) * (nw + 1)
    limit = max(1000, int(maximum_samples))
    if sample_count > limit:
        scale = (float(sample_count) / limit) ** (1.0 / 3.0)
        pitch *= scale
        stepdown *= scale
        nu = max(1, int(math.ceil((u_max - u_min) / pitch)))
        nv = max(1, int(math.ceil((v_max - v_min) / pitch)))
        nw = max(1, int(math.ceil((w_max - w_min) / stepdown)))
        sample_count = (nu + 1) * (nv + 1) * (nw + 1)
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldRasterRoughingPaths")
    group.Label = "Raster stock-roughing paths — {}".format(tool.Label)
    radius = 0.5 * float(tool.Diameter.Value)
    tolerance = max(1e-5, pitch * 0.02)
    path_count = point_count = accepted_samples = rejected_samples = 0
    max_paths = 5000
    for layer in range(nw + 1):
        w = w_max - (w_max - w_min) * layer / max(1, nw)
        for row in range(nv + 1):
            v = v_min + (v_max - v_min) * row / max(1, nv)
            current = []
            for column in range(nu + 1):
                u = u_min + (u_max - u_min) * column / max(1, nu)
                point = basis_u * u + basis_v * v + axis * w
                try:
                    in_stock = stock.isInside(point, tolerance, True)
                    in_part = part.isInside(point, tolerance, True)
                    clear = False
                    if in_stock and not in_part:
                        distance = Part.Vertex(point).distToShape(part)[0]
                        clear = distance + tolerance >= radius
                except Exception:
                    clear = False
                if clear:
                    current.append(point)
                    accepted_samples += 1
                else:
                    rejected_samples += 1
                    if len(current) >= 2:
                        path = _make_path_object(
                            doc, "Rough layer {} — row {}".format(layer + 1, row + 1),
                            current, [axis] * len(current), "3-axis", 0, tool,
                            "stock-roughing")
                        if path is not None:
                            group.addObject(path)
                            path_count += 1
                            point_count += len(current)
                    current = []
            if len(current) >= 2 and path_count < max_paths:
                path = _make_path_object(
                    doc, "Rough layer {} — row {}".format(layer + 1, row + 1),
                    current, [axis] * len(current), "3-axis", 0, tool,
                    "stock-roughing")
                if path is not None:
                    group.addObject(path)
                    path_count += 1
                    point_count += len(current)
            if path_count >= max_paths:
                break
        if path_count >= max_paths:
            break
    _add_property(group, "App::PropertyLink", "StockObject", stock_obj)
    _add_property(group, "App::PropertyLink", "TargetPart", part_obj)
    _add_property(group, "App::PropertyLink", "ToolDefinition", tool)
    _add_property(group, "App::PropertyVector", "ToolAxis", axis)
    _add_property(group, "App::PropertyLength", "ActualRasterPitch", pitch)
    _add_property(group, "App::PropertyLength", "ActualStepdown", stepdown)
    _add_property(group, "App::PropertyInteger", "EstimatedGridSamples", sample_count)
    _add_property(group, "App::PropertyInteger", "AcceptedSampleCount", accepted_samples)
    _add_property(group, "App::PropertyInteger", "RejectedSampleCount", rejected_samples)
    _add_property(group, "App::PropertyInteger", "PathCount", path_count)
    _add_property(group, "App::PropertyInteger", "PointCount", point_count)
    _add_property(group, "App::PropertyString", "AnalysisStatus",
                  "roughing-candidates-generated" if path_count else "no-roughing-paths-generated")
    _add_property(group, "App::PropertyString", "Limitation",
                  "Coarse 2.5D raster candidates from sampled stock-minus-part occupancy. It has no helical entry, ramping, linking, retract/safe-plane planning, rest-material adaptive offsets, exact flute engagement or continuous machine collision proof. Grid coarsening can leave uncut stock.")
    doc.recompute()
    return group


def build_integrated_cam_plan(doc, source_obj, tools, axis_mode="3-axis",
                              fixed_axis=None, sample_density=24,
                              stock_obj=None, obstacles=None,
                              angular_tolerance_degrees=5.0,
                              semi_finish_allowance=0.0):
    """Run feature recognition, tool selection, operation planning and path generation."""
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("Select one target solid.")
    tool_list = [validate_tool_definition(item) for item in (tools or [])]
    if not tool_list:
        raise ValueError("At least one user-defined WaxMold tool is required.")
    if source_obj.Shape.isNull() or not source_obj.Shape.isValid() or not source_obj.Shape.Solids:
        raise ValueError("Target must be valid solid geometry.")
    mode = str(axis_mode).lower()
    if mode not in ("3-axis", "5-axis"):
        raise ValueError("Axis mode must be 3-axis or 5-axis.")
    semi_allowance = float(semi_finish_allowance)
    if semi_allowance < 0:
        raise ValueError("Semi-finishing allowance cannot be negative.")
    planar, curved, bores, radii = _feature_inventory(source_obj)
    cyl_report = analyze_cylindrical_machining_features(doc, source_obj)
    min_diameter = min(float(item.Diameter.Value) for item in tool_list)
    gap_report = analyze_narrow_machining_gaps(doc, source_obj, min_diameter, 0.0)
    radius_report = analyze_internal_radius_candidates(
        doc, source_obj, min_diameter, tool_profile="ball")

    access_tool = next((item for item in tool_list
                        if str(item.ToolKind) in (
                            "flat-endmill", "ball-endmill", "bullnose-endmill")), None)
    access_report = None
    if access_tool is not None:
        access_kind = str(access_tool.ToolKind)
        access_profile = ("ball" if access_kind == "ball-endmill" else
                          "bullnose" if access_kind == "bullnose-endmill" else "flat")
        access_corner = float(access_tool.CornerRadius.Value)
        access_report = analyze_comprehensive_machining(
            doc, source_obj, float(access_tool.Diameter.Value),
            float(access_tool.OverallReach.Value), 24, obstacles,
            5.0, 0.0, access_profile, access_corner,
            float(access_tool.CuttingLength.Value),
            float(access_tool.ShankDiameter.Value),
            0.0, float(access_tool.HolderDiameter.Value),
            float(access_tool.HolderLength.Value), 0.0)

    plan = doc.addObject("App::DocumentObjectGroup", "WaxMoldIntegratedCAMPlan")
    plan.Label = "Integrated CAM planning — {}".format(source_obj.Label)
    recommendations, face_tool_map = [], {}
    surface_tool_candidates = (
        [item for item in tool_list if str(item.ToolKind) in ("ball-endmill", "lollipop")]
        if mode == "5-axis" else
        [item for item in tool_list if str(item.ToolKind) in (
            "flat-endmill", "ball-endmill", "bullnose-endmill")])
    for index, face in planar:
        tool = choose_tool_for_feature(surface_tool_candidates, "planar-face", {"face_index": index})
        if tool is not None:
            face_tool_map[index] = tool
            recommendations.append("Face {}: planar finishing candidate with {}.".format(index, tool.Label))
        else:
            recommendations.append("Face {}: no compatible planar-finishing tool.".format(index))
    if mode == "5-axis":
        for index, face in curved:
            tool = choose_tool_for_feature(surface_tool_candidates, "curved-face", {"face_index": index})
            if tool is not None:
                face_tool_map[index] = tool
                recommendations.append("Face {}: curved finishing candidate with {}.".format(index, tool.Label))
            else:
                recommendations.append("Face {}: no compatible 5-axis surface tool.".format(index))
    else:
        recommendations.extend(
            "Face {}: curved surface excluded from fixed-axis 3-axis finishing.".format(index)
            for index, face in curved)
    for feature in bores:
        tool = choose_tool_for_feature(tool_list, "bore", feature)
        recommendations.append("Face {}: bore Ø{:.3f} mm — {}.".format(
            feature["face_index"], feature["diameter"],
            "candidate {}".format(tool.Label) if tool else "no compatible drill/reamer/tap definition"))
    for feature in radii:
        tool = choose_tool_for_feature(tool_list, "internal-radius", feature)
        recommendations.append("Face {}: internal radius {:.3f} mm — {}.".format(
            feature["face_index"], feature["radius"],
            "candidate {}".format(tool.Label) if tool else "no compatible corner tool"))

    path_group = doc.addObject("App::DocumentObjectGroup", "WaxMoldCAMToolpathSet")
    path_group.Label = "Generated CAM surface-finish paths"
    sweep_group = doc.addObject("App::DocumentObjectGroup", "WaxMoldCAMCutterSweeps")
    sweep_group.Label = "Generated cutter swept volumes"
    unique_tools = []
    for tool in face_tool_map.values():
        if tool.Name not in [item.Name for item in unique_tools]:
            unique_tools.append(tool)
    sweep_shapes = []
    toolpath_tool_pairs = []
    total_paths = total_points = total_segments = 0
    roughing_group = None
    if stock_obj is not None and mode == "3-axis":
        rough_tool = next((item for item in tool_list
                           if str(item.ToolKind) == "flat-endmill"), None)
        if rough_tool is not None:
            roughing_group = generate_raster_stock_roughing_paths(
                doc, stock_obj, source_obj, rough_tool, fixed_axis)
            if roughing_group.PathCount:
                path_group.addObject(roughing_group)
                rough_sweep = create_swept_cutter_volume(
                    doc, roughing_group, rough_tool)
                sweep_group.addObject(rough_sweep)
                sweep_shapes.extend(rough_sweep.Shape.Solids)
                toolpath_tool_pairs.append((roughing_group, rough_tool))
                total_paths += int(roughing_group.PathCount)
                total_points += int(roughing_group.PointCount)
                total_segments += int(rough_sweep.SegmentCount)
                recommendations.append(
                    "Stock roughing: {} raster paths with {}; pitch {:.3f} mm, stepdown {:.3f} mm.".format(
                        roughing_group.PathCount, rough_tool.Label,
                        roughing_group.ActualRasterPitch.Value,
                        roughing_group.ActualStepdown.Value))
    drilling_group = generate_drilling_centerlines(doc, source_obj, bores, tool_list)
    if drilling_group.PathCount:
        path_group.addObject(drilling_group)
        for drill_tool_group in drilling_group.Group:
            drill_tool = drill_tool_group.ToolDefinition
            drill_sweep = create_swept_cutter_volume(doc, drill_tool_group, drill_tool)
            sweep_group.addObject(drill_sweep)
            sweep_shapes.extend(drill_sweep.Shape.Solids)
            toolpath_tool_pairs.append((drill_tool_group, drill_tool))
            total_segments += int(drill_sweep.SegmentCount)
        total_paths += int(drilling_group.PathCount)
        total_points += 2 * int(drilling_group.PathCount)
        recommendations.extend(list(drilling_group.Report))
    for tool in unique_tools:
        face_ids = [index for index, selected in face_tool_map.items()
                    if selected.Name == tool.Name]
        if semi_allowance > 0:
            semi_paths = generate_surface_finish_paths(
                doc, source_obj, tool, mode, fixed_axis, sample_density,
                angular_tolerance_degrees, 5000, face_ids, semi_allowance)
            path_group.addObject(semi_paths)
            total_paths += int(semi_paths.PathCount)
            total_points += int(semi_paths.PointCount)
            if semi_paths.PathCount:
                semi_sweep = create_swept_cutter_volume(doc, semi_paths, tool)
                sweep_group.addObject(semi_sweep)
                sweep_shapes.extend(semi_sweep.Shape.Solids)
                toolpath_tool_pairs.append((semi_paths, tool))
                total_segments += int(semi_sweep.SegmentCount)
        tool_paths = generate_surface_finish_paths(
            doc, source_obj, tool, mode, fixed_axis, sample_density,
            angular_tolerance_degrees, 5000, face_ids, 0.0)
        path_group.addObject(tool_paths)
        total_paths += int(tool_paths.PathCount)
        total_points += int(tool_paths.PointCount)
        if tool_paths.PathCount:
            tool_sweep = create_swept_cutter_volume(doc, tool_paths, tool)
            sweep_group.addObject(tool_sweep)
            sweep_shapes.extend(tool_sweep.Shape.Solids)
            toolpath_tool_pairs.append((tool_paths, tool))
            total_segments += int(tool_sweep.SegmentCount)
    if not total_paths:
        raise ValueError("No surface-finishing paths could be generated for this mode and tool library.")
    combined_sweep = doc.addObject("Part::Feature", "WaxMoldCombinedCutterSweep")
    combined_sweep.Label = "Combined cutter sweep — all generated paths"
    combined_sweep.Shape = Part.makeCompound(sweep_shapes)
    _add_property(combined_sweep, "App::PropertyLink", "ToolpathGroup", path_group)
    _add_property(combined_sweep, "App::PropertyInteger", "SegmentCount", total_segments)
    sweep_group.addObject(combined_sweep)
    plan.addObject(path_group)
    plan.addObject(sweep_group)

    assembly_group = doc.addObject("App::DocumentObjectGroup", "WaxMoldCAMToolAssemblySweeps")
    assembly_group.Label = "Swept cutter / shank / holder envelopes"
    assembly_sweeps = []
    for toolpath_item, tool_item in toolpath_tool_pairs:
        assembly_sweep = create_swept_tool_assembly_volume(
            doc, toolpath_item, tool_item, 2.0)
        assembly_group.addObject(assembly_sweep)
        assembly_sweeps.append(assembly_sweep)
    plan.addObject(assembly_group)
    assembly_collision_report = analyze_swept_tool_assembly_collisions(
        doc, assembly_sweeps, source_obj, obstacles, 0.0, 1e-7)
    plan.addObject(assembly_collision_report)

    rest_report = None
    if stock_obj is not None:
        rest_report = analyze_remaining_stock(doc, stock_obj, source_obj, combined_sweep)
        plan.addObject(rest_report)
    plan.addObject(cyl_report)
    plan.addObject(gap_report)
    plan.addObject(radius_report)
    if access_report is not None:
        plan.addObject(access_report)

    collision_lines, collision_count, unavailable = [], 0, 0
    for obstacle in obstacles or []:
        if obstacle in (source_obj, stock_obj, plan):
            continue
        if not hasattr(obstacle, "Shape") or obstacle.Shape.isNull():
            continue
        try:
            common = combined_sweep.Shape.common(obstacle.Shape)
            overlap = float(common.Volume) if not common.isNull() else 0.0
            distance = float(combined_sweep.Shape.distToShape(obstacle.Shape)[0])
            if overlap > 1e-7:
                collision_count += 1
                collision_lines.append("{}: collision, overlap {:.6g} mm^3".format(obstacle.Label, overlap))
            else:
                collision_lines.append("{}: no cutter-envelope intersection; distance {:.6g} mm".format(
                    obstacle.Label, distance))
        except Exception as exc:
            unavailable += 1
            collision_lines.append("{}: check unavailable ({})".format(obstacle.Label, exc))
    collision_report = doc.addObject("App::DocumentObjectGroup", "WaxMoldCAMCollisionReport")
    collision_report.Label = "CAM selected-obstacle screening"
    for name, kind, value in (
        ("SweptCutterVolume", "App::PropertyLink", combined_sweep),
        ("CollisionCount", "App::PropertyInteger", collision_count),
        ("UnavailableCheckCount", "App::PropertyInteger", unavailable),
        ("AnalysisStatus", "App::PropertyString",
         "collision" if collision_count else "incomplete" if unavailable else "clear-for-selected-obstacles"),
        ("Report", "App::PropertyStringList", collision_lines),
        ("Limitation", "App::PropertyString",
         "Only the generated nominal cutter sweep is checked against selected obstacle solids. The holder, spindle, and changing-axis interpolation are not included."),
    ):
        _add_property(collision_report, kind, name, value)
    plan.addObject(collision_report)

    selected_tool_objects = list(unique_tools)
    if roughing_group is not None and roughing_group.PathCount:
        rough_tool_obj = roughing_group.ToolDefinition
        if rough_tool_obj.Name not in [item.Name for item in selected_tool_objects]:
            selected_tool_objects.append(rough_tool_obj)
    for drill_tool_group in drilling_group.Group:
        drill_tool_obj = drill_tool_group.ToolDefinition
        if drill_tool_obj.Name not in [item.Name for item in selected_tool_objects]:
            selected_tool_objects.append(drill_tool_obj)
    primary_tool_obj = selected_tool_objects[0] if selected_tool_objects else None
    operation_count = len(unique_tools) * (2 if semi_allowance > 0 else 1) + len(drilling_group.Group)
    if roughing_group is not None and roughing_group.PathCount:
        operation_count += 1

    props = (
        ("SourceObject", "App::PropertyLink", source_obj),
        ("StockObject", "App::PropertyLink", stock_obj),
        ("AxisMode", "App::PropertyString", mode),
        ("PrimaryTool", "App::PropertyLink", primary_tool_obj),
        ("ToolpathGroup", "App::PropertyLink", path_group),
        ("SweptCutterGroup", "App::PropertyLink", sweep_group),
        ("CollisionReport", "App::PropertyLink", collision_report),
        ("ToolAssemblyCollisionReport", "App::PropertyLink", assembly_collision_report),
        ("OperationCount", "App::PropertyInteger", operation_count),
        ("PlanarFaceCount", "App::PropertyInteger", len(planar)),
        ("CurvedFaceCount", "App::PropertyInteger", len(curved)),
        ("BoreCandidateCount", "App::PropertyInteger", len(bores)),
        ("SelectedToolCount", "App::PropertyInteger", len(selected_tool_objects)),
        ("GeneratedPathCount", "App::PropertyInteger", total_paths),
        ("DrillingPathCount", "App::PropertyInteger", drilling_group.PathCount),
        ("GeneratedPointCount", "App::PropertyInteger", total_points),
        ("CutterSweepSegmentCount", "App::PropertyInteger", total_segments),
        ("RemainingStockReport", "App::PropertyLink", rest_report),
        ("ComprehensiveAccessReport", "App::PropertyLink", access_report),
        ("InaccessibleFaceCount", "App::PropertyInteger",
         int(access_report.InaccessibleFaceCountAllSampledDirections) if access_report else -1),
        ("UnclassifiedFaceCount", "App::PropertyInteger",
         int(access_report.UnclassifiedFaceCount) if access_report else -1),
        ("OperationRecommendations", "App::PropertyStringList", recommendations),
        ("OperationSequence", "App::PropertyStringList", [
            "1. Coarse 2.5D stock raster roughing when a stock solid and flat-endmill are supplied.",
            "2. Geometric remaining-stock estimation from all generated cutter sweeps (not adaptive rest roughing).",
            "3. Bore drilling / reaming candidates where recognized.",
            "4. Semi-finishing paths with user-specified stock allowance when enabled, followed by final surface finishing paths.",
            "5. Tapping, chamfering and special-form operations are catalogued but require explicit feature assignment and are not auto-generated."
        ]),
        ("AnalysisStatus", "App::PropertyString", "cam-candidate-plan-generated"),
        ("ScopeLimitations", "App::PropertyStringList", [
            "Stock roughing is a coarse 2.5D sampled raster when a stock solid is supplied; pocket/adaptive offset strategies, linking moves, ramping and rest-material adaptive clearing are not generated.",
            "The integrated plan also includes full-sphere sampled planar access screening and best-direction face coverage; curved-face access remains dependent on the generated 5-axis surface path and is not fully proven.",
            "5-axis tool assembly sweeps subdivide axis changes and apply a conservative angular clearance margin; they are not an exact continuous simultaneous-axis proof or machine kinematic solution.",
            "Cutter sweeps use nominal cylindrical cutting envelopes; actual flute geometry, tool runout and cutting-edge engagement are not modeled.",
            "Remaining stock is a Boolean estimate based on supplied stock, target and generated raster/finish/drill sweeps; it is not a full rest-machining optimizer.",
            "No feeds/speeds, cutting forces, deflection, chatter, thermal, tolerance, tool-life or surface-quality optimization is performed.",
            "No machine-specific NC/G-code or postprocessor output is generated."
        ]),
    )
    for name, prop_type, value in props:
        _add_property(plan, prop_type, name, value)
    doc.recompute()
    return plan

