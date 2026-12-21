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


def create_parting_plane(doc, shape, pull_direction, label="Proposed parting plane"):
    proposal = propose_midplane(shape, pull_direction)
    bb = shape.BoundBox
    size = max(bb.DiagonalLength * 1.5, 10.0)
    normal = proposal["normal"]
    corner = proposal["point"] - App.Vector(size / 2.0, size / 2.0, size / 2.0)
    # Part.makePlane expects a point on the plane; its local orientation is
    # selected by OpenCascade from the supplied normal.
    plane_shape = Part.makePlane(size, size, proposal["point"], normal)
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
