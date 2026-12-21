"""Pull-direction utilities and per-face normal sampling."""
import math
import FreeCAD as App


def normalized(vector):
    result = App.Vector(vector.x, vector.y, vector.z)
    if result.Length <= 1e-9:
        raise ValueError("Pull direction must be a non-zero vector.")
    result.normalize()
    return result


def face_normal_at_center(face):
    """Get a unit normal near the face centre, with a UV fallback."""
    point = face.CenterOfMass
    try:
        uv = face.Surface.parameter(point)
        normal = face.normalAt(uv[0], uv[1])
    except Exception:
        try:
            bounds = face.ParameterRange
            normal = face.normalAt((bounds[0] + bounds[1]) * 0.5,
                                   (bounds[2] + bounds[3]) * 0.5)
        except Exception:
            # Last fallback: sample the middle of the underlying parameter box.
            u0, u1, v0, v1 = face.Surface.bounds()
            normal = face.normalAt((u0 + u1) * 0.5, (v0 + v1) * 0.5)
    if normal.Length <= 1e-9:
        raise ValueError("Could not obtain a stable normal for a face.")
    normal.normalize()
    return normal


def project_bbox_corners(bbox, direction):
    direction = normalized(direction)
    values = []
    for x in (bbox.XMin, bbox.XMax):
        for y in (bbox.YMin, bbox.YMax):
            for z in (bbox.ZMin, bbox.ZMax):
                values.append(App.Vector(x, y, z).dot(direction))
    return min(values), max(values)
