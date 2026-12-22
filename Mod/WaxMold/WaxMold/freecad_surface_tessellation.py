"""Extract a controlled triangle approximation from a FreeCAD B-rep shape."""
import math


def tessellate_freecad_shape(shape, linear_deflection, angular_deflection=None):
    """Return world-coordinate triangles and the requested tessellation settings.

    FreeCAD Part.Shape.tessellate returns vertices and triangular facets. The
    returned deflection is a requested approximation setting, not a certified
    global Hausdorff error bound for every CAD kernel/surface type.
    """
    if shape is None or not hasattr(shape, "tessellate"):
        raise TypeError("A FreeCAD-like shape with tessellate() is required.")
    linear = float(linear_deflection)
    if not math.isfinite(linear) or linear <= 0:
        raise ValueError("linear_deflection must be finite and positive.")
    if angular_deflection is not None:
        angular = float(angular_deflection)
        if not math.isfinite(angular) or angular <= 0:
            raise ValueError("angular_deflection must be finite and positive.")
    vertices, facets = shape.tessellate(linear)
    points = []
    for vertex in vertices:
        point = tuple(float(vertex[i]) for i in range(3))
        if len(point) != 3 or not all(math.isfinite(v) for v in point):
            raise ValueError("FreeCAD tessellation contains invalid coordinates.")
        points.append(point)
    triangles = []
    for facet in facets:
        indices = tuple(int(index) for index in facet)
        if len(indices) != 3 or any(index < 0 or index >= len(points) for index in indices):
            raise ValueError("FreeCAD tessellation contains an invalid triangular facet.")
        triangles.append(tuple(points[index] for index in indices))
    if not triangles:
        raise ValueError("FreeCAD shape tessellation returned no triangles.")
    return {
        "triangles": tuple(triangles),
        "linear_deflection": linear,
        "angular_deflection": (float(angular_deflection)
                               if angular_deflection is not None else None),
        "vertex_count": len(points),
        "triangle_count": len(triangles),
        "coordinate_unit": "mm",
        "status": "tessellated_approximation",
    }
