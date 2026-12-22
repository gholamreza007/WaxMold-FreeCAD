"""Extract a controlled triangle approximation from a FreeCAD B-rep shape."""
import math


def tessellate_freecad_shape(shape, linear_deflection):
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
        "vertex_count": len(points),
        "triangle_count": len(triangles),
        "coordinate_unit": "mm",
        "status": "tessellated_approximation",
    }


def make_freecad_cad_surface_provider(document, linear_deflection):
    """Create a local-remesh CAD provider for all referenced FreeCAD objects.

    FreeCAD internal geometry coordinates are millimetres. This provider
    therefore refuses non-mm mesh requests rather than silently mixing units.
    The returned callback can be passed as cad_surface_provider to
    GmshLocalRemeshBackend.
    """
    if document is None or not callable(getattr(document, "getObject", None)):
        raise ValueError("A live FreeCAD document with getObject() is required.")
    linear = float(linear_deflection)
    if not math.isfinite(linear) or linear <= 0:
        raise ValueError("linear_deflection must be finite and positive.")

    def provider(request, preflight, zone):
        if preflight.coordinate_unit != "mm":
            raise ValueError("FreeCAD CAD surface provider currently supports mm coordinates only.")
        combined = []
        for object_ref in request.source_geometry_refs:
            obj = document.getObject(object_ref)
            if obj is None or not hasattr(obj, "Shape"):
                raise ValueError("FreeCAD geometry object not found: " + object_ref)
            shape = obj.Shape
            if getattr(shape, "isNull", lambda: False)():
                raise ValueError("FreeCAD geometry shape is null: " + object_ref)
            tessellation = tessellate_freecad_shape(shape, linear)
            combined.extend(tessellation["triangles"])
        if not combined:
            raise ValueError("Referenced FreeCAD geometry produced no CAD surface triangles.")
        return {
            "triangles": tuple(combined),
            "coordinate_unit": "mm",
            "linear_deflection": linear,
            "source_geometry_refs": tuple(request.source_geometry_refs),
            "status": "tessellated_approximation",
        }

    return provider