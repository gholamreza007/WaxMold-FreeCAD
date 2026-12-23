"""Oriented two-half mold blank with independently cut core/cavity halves."""
import FreeCAD as App
import Part
from .pull_direction import normalized, project_bbox_corners
from .parting import split_pattern_by_parting_plane


def split_distance_from_parting_plane(pattern_obj, plane_obj, pull_direction):
    """Validate a plane proposal against its source pattern and pull axis."""
    if plane_obj is None or not hasattr(plane_obj, "DistanceFromProjectionMinimum"):
        raise ValueError("Select a WaxMold parting-plane proposal.")
    if not hasattr(plane_obj, "SourcePattern") or plane_obj.SourcePattern != pattern_obj:
        raise ValueError("The selected parting plane was not created from this pattern.")
    axis = normalized(pull_direction)
    plane_axis = normalized(plane_obj.PullDirection)
    if axis.dot(plane_axis) < 1.0 - 1e-6:
        raise ValueError("Parting-plane pull direction does not match the mold pull direction.")
    rotation = App.Rotation(App.Vector(0, 0, 1), axis)
    local_shape = pattern_obj.Shape.copy()
    local_shape.transformShape(rotation.inverted().toMatrix(), True)
    low, high = local_shape.BoundBox.ZMin, local_shape.BoundBox.ZMax
    distance = float(plane_obj.DistanceFromProjectionMinimum.Value)
    depth = high - low
    if not 0.0 < distance < depth:
        raise ValueError("Parting-plane offset is outside the pattern projection range.")
    expected_offset = low + distance
    if abs(float(plane_obj.PlaneOffset.Value) - expected_offset) > max(1e-5, depth * 1e-7):
        raise ValueError("Parting-plane coordinate is inconsistent with the selected pattern.")
    return distance


def _rotate_shape(shape, rotation):
    result = shape.copy()
    result.transformShape(rotation.toMatrix(), True)
    return result


def create_two_plate_blank(doc, pattern_obj, pull_direction=(0, 0, 1),
                           margin=20.0, plate_extra=20.0,
                           split_fraction=0.5, split_distance=None, parting_plane_obj=None):
    """Create two mold halves cut by their respective pattern intersections.

    split_fraction is measured from the minimum to maximum projected
    coordinate in the local pull frame. If split_distance is supplied, it
    overrides split_fraction and is measured from the local pull-side minimum.
    The planar split is a proposal, not an automatically optimized parting surface.
    """
    if pattern_obj is None or not hasattr(pattern_obj, "Shape"):
        raise ValueError("Select a Part object with a Shape.")
    pattern = pattern_obj.Shape
    if pattern.isNull() or not pattern.isValid():
        raise ValueError("Pattern shape is null or invalid.")
    if len(pattern.Solids) != 1:
        raise ValueError("Prototype requires exactly one solid in the selected pattern.")

    margin, plate_extra = float(margin), float(plate_extra)
    fraction = float(split_fraction)
    if margin <= 0 or plate_extra <= 0:
        raise ValueError("Margin and plate thickness must be greater than zero.")
    if not 0.0 < fraction < 1.0:
        raise ValueError("Split fraction must be strictly between 0 and 1.")

    vector = pull_direction if hasattr(pull_direction, "x") else App.Vector(*pull_direction)
    axis = normalized(vector)
    if parting_plane_obj is not None:
        if split_distance is not None:
            raise ValueError("Provide either a parting-plane object or split_distance, not both.")
        split_distance = split_distance_from_parting_plane(pattern_obj, parting_plane_obj, axis)
    rotation = App.Rotation(App.Vector(0, 0, 1), axis)
    local_pattern = _rotate_shape(pattern, rotation.inverted())
    bb = local_pattern.BoundBox

    x0, x1 = bb.XMin - margin, bb.XMax + margin
    y0, y1 = bb.YMin - margin, bb.YMax + margin
    pattern_depth = bb.ZMax - bb.ZMin
    if pattern_depth <= 1e-9:
        raise ValueError("Pattern has no usable extent along the pull direction.")
    if split_distance is not None:
        distance = float(split_distance)
        if not 0.0 < distance < pattern_depth:
            raise ValueError("Split distance must be inside the pattern depth.")
        fraction = distance / pattern_depth
    else:
        distance = pattern_depth * fraction
    split_z = bb.ZMin + distance
    lower_z, upper_z = bb.ZMin - plate_extra, bb.ZMax + plate_extra

    lower_box = Part.makeBox(x1 - x0, y1 - y0, split_z - lower_z,
                             App.Vector(x0, y0, lower_z))
    upper_box = Part.makeBox(x1 - x0, y1 - y0, upper_z - split_z,
                             App.Vector(x0, y0, split_z))

    # Use the shared topology-checked split service, then return to the local pull frame.
    world_plane_point = rotation.multVec(App.Vector(0.0, 0.0, split_z))
    split_result = split_pattern_by_parting_plane(
        pattern, world_plane_point, axis)
    inverse_rotation = rotation.inverted()
    lower_pattern = _rotate_shape(split_result["lower"], inverse_rotation)
    upper_pattern = _rotate_shape(split_result["upper"], inverse_rotation)
    for label, half in (("lower", lower_pattern), ("upper", upper_pattern)):
        if half.isNull() or not half.isValid() or not half.Solids:
            raise RuntimeError("{} pattern/blank intersection failed.".format(label))

    pattern_volume = float(local_pattern.Volume)
    cavity_volume_sum = float(lower_pattern.Volume + upper_pattern.Volume)
    volume_error = abs(cavity_volume_sum - pattern_volume)
    volume_tolerance = max(1e-5, pattern_volume * 1e-7)
    if volume_error > volume_tolerance:
        raise RuntimeError("Pattern split volume is not conserved; inspect the split plane and Boolean intersections.")

    lower_cut = lower_box.cut(lower_pattern)
    upper_cut = upper_box.cut(upper_pattern)
    for label, result in (("lower", lower_cut), ("upper", upper_cut)):
        if result.isNull() or not result.isValid() or len(result.Solids) != 1:
            raise RuntimeError("{} mold half Boolean cut failed or fragmented.".format(label))

    lower_world = _rotate_shape(lower_cut, rotation)
    upper_world = _rotate_shape(upper_cut, rotation)
    if not lower_world.isValid() or not upper_world.isValid():
        raise RuntimeError("Transformed mold-half geometry is invalid.")

    overlap = lower_world.common(upper_world)
    overlap_volume = float(overlap.Volume) if not overlap.isNull() else 0.0
    if overlap_volume > 1e-6:
        raise RuntimeError("Mold halves overlap volumetrically; inspect the split.")

    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldBlank")
    group.Label = "WaxMold — Two-half mold blank proposal"
    lower = doc.addObject("Part::Feature", "WaxMoldLowerPlate")
    lower.Label = "Negative-pull-side mold half"
    lower.Shape = lower_world
    upper = doc.addObject("Part::Feature", "WaxMoldUpperPlate")
    upper.Label = "Positive-pull-side mold half"
    upper.Shape = upper_world

    for obj in (lower, upper):
        obj.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
        obj.PullDirection = axis
        obj.addProperty("App::PropertyLength", "BlankMargin", "WaxMold")
        obj.BlankMargin = margin
        obj.addProperty("App::PropertyLength", "ExtraThickness", "WaxMold")
        obj.ExtraThickness = plate_extra
        obj.addProperty("App::PropertyFloat", "SplitFraction", "WaxMold")
        obj.SplitFraction = fraction
        obj.addProperty("App::PropertyLength", "SplitDistanceFromMinimum", "WaxMold")
        obj.SplitDistanceFromMinimum = distance
        obj.addProperty("App::PropertyLength", "SplitCoordinateLocal", "WaxMold")
        obj.SplitCoordinateLocal = split_z
        obj.addProperty("App::PropertyString", "GenerationNote", "WaxMold")
        obj.GenerationNote = "Separate half-pattern cuts; planar split requires manual review."

    group.addObject(lower)
    group.addObject(upper)
    group.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
    group.SourcePattern = pattern_obj
    if parting_plane_obj is not None:
        group.addProperty("App::PropertyLink", "SourcePartingPlane", "WaxMold")
        group.SourcePartingPlane = parting_plane_obj
    group.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
    group.PullDirection = axis
    group.addProperty("App::PropertyFloat", "SplitFraction", "WaxMold")
    group.SplitFraction = fraction
    group.addProperty("App::PropertyLength", "SplitDistanceFromMinimum", "WaxMold")
    group.SplitDistanceFromMinimum = distance
    group.addProperty("App::PropertyLength", "PatternDepthAlongPull", "WaxMold")
    group.PatternDepthAlongPull = pattern_depth
    group.addProperty("App::PropertyVolume", "SplitOverlapVolume", "WaxMold")
    group.SplitOverlapVolume = overlap_volume
    group.addProperty("App::PropertyVolume", "LowerPatternCutVolume", "WaxMold")
    group.LowerPatternCutVolume = float(lower_pattern.Volume)
    group.addProperty("App::PropertyVolume", "UpperPatternCutVolume", "WaxMold")
    group.UpperPatternCutVolume = float(upper_pattern.Volume)
    group.addProperty("App::PropertyVolume", "PatternSplitVolumeError", "WaxMold")
    group.PatternSplitVolumeError = volume_error
    group.addProperty("App::PropertyArea", "SharedPartingBoundaryArea", "WaxMold")
    group.SharedPartingBoundaryArea = split_result["report"]["shared_boundary_area"]
    group.addProperty("App::PropertyFloat", "SharedPartingBoundaryAreaError", "WaxMold")
    group.SharedPartingBoundaryAreaError = split_result["report"]["cap_area_error"]
    group.addProperty("App::PropertyString", "SharedPartingBoundaryAreaMethod", "WaxMold")
    group.SharedPartingBoundaryAreaMethod = split_result["report"]["shared_boundary_area_method"]
    group.addProperty("App::PropertyVolume", "HalfOverlapVolume", "WaxMold")
    group.HalfOverlapVolume = split_result["report"]["shared_boundary_volume"]
    interface = split_result["report"]["interface"]
    group.addProperty("App::PropertyLength", "PartingContourLength", "WaxMold")
    group.PartingContourLength = interface["total_section_length"]
    group.addProperty("App::PropertyInteger", "PartingContourEdgeCount", "WaxMold")
    group.PartingContourEdgeCount = interface["edge_count"]
    group.addProperty("App::PropertyInteger", "PartingContourClosedWireCount", "WaxMold")
    group.PartingContourClosedWireCount = interface["closed_wire_count"]
    group.addProperty("App::PropertyInteger", "PartingContourOpenWireCount", "WaxMold")
    group.PartingContourOpenWireCount = interface["open_wire_count"]

    doc.recompute()
    return group, lower, upper
