"""Oriented two-plate mold blank prototype.

The selected pull vector is mapped to the local Z axis. The pattern is
transformed into that local frame, split at the midpoint of its projected
extent, cut from two plate blanks, and transformed back to world coordinates.
"""
import FreeCAD as App
import Part
from .pull_direction import normalized


def _rotate_shape(shape, rotation):
    """Return a transformed copy; the source shape is never modified."""
    result = shape.copy()
    result.transformShape(rotation.toMatrix(), True)
    return result


def create_two_plate_blank(doc, pattern_obj, pull_direction=(0, 0, 1),
                           margin=20.0, plate_extra=20.0):
    """Create two reviewable plates split normal to the pull direction.

    The split is the midpoint of the pattern bounding-box projection in the
    local pull frame. This is a geometric prototype, not an inferred optimal
    parting surface; it does not handle shutoffs, side actions or tooling rules.
    """
    if pattern_obj is None or not hasattr(pattern_obj, "Shape"):
        raise ValueError("Select a Part object with a Shape.")
    pattern = pattern_obj.Shape
    if pattern.isNull() or not pattern.isValid():
        raise ValueError("Pattern shape is null or invalid.")
    if len(pattern.Solids) != 1:
        raise ValueError("Prototype requires exactly one solid in the selected pattern.")

    margin = float(margin)
    plate_extra = float(plate_extra)
    if margin <= 0 or plate_extra <= 0:
        raise ValueError("Margin and plate thickness must be greater than zero.")

    if hasattr(pull_direction, "x"):
        axis = normalized(pull_direction)
    else:
        axis = normalized(App.Vector(*pull_direction))
    rotation = App.Rotation(App.Vector(0, 0, 1), axis)
    local_pattern = _rotate_shape(pattern, rotation.inverted())
    bb = local_pattern.BoundBox

    x0, x1 = bb.XMin - margin, bb.XMax + margin
    y0, y1 = bb.YMin - margin, bb.YMax + margin
    split_z = (bb.ZMin + bb.ZMax) * 0.5
    lower_z, upper_z = bb.ZMin - plate_extra, bb.ZMax + plate_extra

    lower_box = Part.makeBox(x1 - x0, y1 - y0, split_z - lower_z,
                             App.Vector(x0, y0, lower_z))
    upper_box = Part.makeBox(x1 - x0, y1 - y0, upper_z - split_z,
                             App.Vector(x0, y0, split_z))

    lower_cut = lower_box.cut(local_pattern)
    upper_cut = upper_box.cut(local_pattern)
    if lower_cut.isNull() or upper_cut.isNull():
        raise RuntimeError("Boolean cut returned a null shape.")
    if not lower_cut.isValid() or not upper_cut.isValid():
        raise RuntimeError("Boolean result is invalid; inspect pattern geometry.")

    lower_world = _rotate_shape(lower_cut, rotation)
    upper_world = _rotate_shape(upper_cut, rotation)
    if not lower_world.isValid() or not upper_world.isValid():
        raise RuntimeError("Transformed plate geometry is invalid.")

    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldBlank")
    group.Label = "WaxMold — Experimental oriented two-plate blank"
    lower = doc.addObject("Part::Feature", "WaxMoldLowerPlate")
    lower.Label = "Lower mold plate (pull-frame prototype)"
    lower.Shape = lower_world
    upper = doc.addObject("Part::Feature", "WaxMoldUpperPlate")
    upper.Label = "Upper mold plate (pull-frame prototype)"
    upper.Shape = upper_world

    for obj in (lower, upper):
        obj.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
        obj.PullDirection = axis
        obj.addProperty("App::PropertyFloat", "BlankMargin", "WaxMold")
        obj.BlankMargin = margin
        obj.addProperty("App::PropertyFloat", "ExtraThickness", "WaxMold")
        obj.ExtraThickness = plate_extra
        obj.addProperty("App::PropertyFloat", "SplitOffsetLocal", "WaxMold")
        obj.SplitOffsetLocal = split_z
        obj.addProperty("App::PropertyString", "GenerationNote", "WaxMold")
        obj.GenerationNote = "Mid-projection split in local pull frame; manual review required."

    group.addObject(lower)
    group.addObject(upper)
    doc.recompute()
    return group, lower, upper
