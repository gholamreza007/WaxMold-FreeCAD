"""Parting-plane proposal and preview geometry."""
import FreeCAD as App
import Part
from .pull_direction import normalized, project_bbox_corners


def propose_midplane(shape, pull_direction):
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid non-null shape is required.")
    axis = normalized(pull_direction)
    low, high = project_bbox_corners(shape.BoundBox, axis)
    offset = (low + high) * 0.5
    center = shape.BoundBox.Center
    # Move the bounding-box centre onto the mid projection plane.
    center = center + axis * (offset - center.dot(axis))
    return {"point": center, "normal": axis, "projection_min": low,
            "projection_max": high, "offset": offset}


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


def create_parting_plane(doc, shape, pull_direction, label="Proposed parting plane"):
    proposal = propose_midplane(shape, pull_direction)
    size = max(shape.BoundBox.DiagonalLength * 1.5, 10.0)
    normal = proposal["normal"]
    plane_shape = _rectangular_face(proposal["point"], normal, size)
    obj = doc.addObject("Part::Feature", "WaxMoldPartingPlane")
    obj.Label = label
    obj.Shape = plane_shape
    obj.ViewObject.ShapeColor = (0.95, 0.65, 0.15)
    obj.ViewObject.Transparency = 65
    obj.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
    obj.PullDirection = normal
    obj.addProperty("App::PropertyVector", "PlanePoint", "WaxMold")
    obj.PlanePoint = proposal["point"]
    obj.addProperty("App::PropertyString", "ProposalType", "WaxMold")
    obj.ProposalType = "Bounding-box mid-projection; review required"
    doc.recompute()
    return obj, proposal
