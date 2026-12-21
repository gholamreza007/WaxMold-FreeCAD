"""Experimental two-plate mold blank generation."""
import FreeCAD as App
import Part


def create_two_plate_blank(doc, pattern_obj, margin=20.0, plate_extra=20.0):
    """Create two plates split at the pattern's global Z mid-plane.

    This is intentionally a simple geometric prototype. It does not infer a
    suitable parting surface or account for draft, side actions or shutoffs.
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

    bb = pattern.BoundBox
    x0, x1 = bb.XMin - margin, bb.XMax + margin
    y0, y1 = bb.YMin - margin, bb.YMax + margin
    split_z = (bb.ZMin + bb.ZMax) / 2.0
    lower_z = bb.ZMin - plate_extra
    upper_z = bb.ZMax + plate_extra

    lower_box = Part.makeBox(x1 - x0, y1 - y0, split_z - lower_z,
                             App.Vector(x0, y0, lower_z))
    upper_box = Part.makeBox(x1 - x0, y1 - y0, upper_z - split_z,
                             App.Vector(x0, y0, split_z))

    lower_cut = lower_box.cut(pattern)
    upper_cut = upper_box.cut(pattern)
    if lower_cut.isNull() or upper_cut.isNull():
        raise RuntimeError("Boolean cut returned a null shape.")
    if not lower_cut.isValid() or not upper_cut.isValid():
        raise RuntimeError("Boolean result is invalid; inspect pattern orientation and geometry.")

    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldBlank")
    group.Label = "WaxMold — Experimental two-plate blank"

    lower = doc.addObject("Part::Feature", "WaxMoldLowerPlate")
    lower.Label = "Lower mold plate (prototype)"
    lower.Shape = lower_cut
    upper = doc.addObject("Part::Feature", "WaxMoldUpperPlate")
    upper.Label = "Upper mold plate (prototype)"
    upper.Shape = upper_cut

    group.addObject(lower)
    group.addObject(upper)
    doc.recompute()
    return group, lower, upper
