"""Conservative separating-axis checks for positive-volume tetrahedron overlap."""
from itertools import combinations
from math import sqrt, isfinite


_EDGES = tuple(combinations(range(4), 2))
_FACES = ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))


def _sub(a, b):
    return tuple(a[i] - b[i] for i in range(3))


def _cross(a, b):
    return (a[1]*b[2] - a[2]*b[1],
            a[2]*b[0] - a[0]*b[2],
            a[0]*b[1] - a[1]*b[0])


def _dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def _axes(points_a, points_b):
    axes = []
    edge_a = [_sub(points_a[j], points_a[i]) for i, j in _EDGES]
    edge_b = [_sub(points_b[j], points_b[i]) for i, j in _EDGES]
    for points, edges in ((points_a, edge_a), (points_b, edge_b)):
        for i, j, k in _FACES:
            axes.append(_cross(_sub(points[j], points[i]),
                               _sub(points[k], points[i])))
    for first in edge_a:
        for second in edge_b:
            axes.append(_cross(first, second))
    return axes


def tetrahedra_overlap_positive_volume(points_a, points_b, tolerance=0.0):
    """Return whether two non-degenerate tetrahedra overlap in positive volume.

    Uses the complete convex-polyhedron SAT axis set: both tetrahedra's face
    normals and all cross-products of an edge from each tetrahedron. Touching
    at a face, edge or vertex is not classified as positive-volume overlap.
    Coordinates and tolerance must use the same length unit.
    """
    tolerance = float(tolerance)
    if not isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be finite and non-negative.")
    a = tuple(tuple(float(v) for v in point) for point in points_a)
    b = tuple(tuple(float(v) for v in point) for point in points_b)
    if len(a) != 4 or len(b) != 4 or any(
            len(point) != 3 or any(not isfinite(v) for v in point)
            for point in a + b):
        raise ValueError("Each tetrahedron must contain four finite 3D points.")

    # Use edge lengths, not absolute coordinates, so the test is
    # invariant under translation of a model far from the origin.
    scale = max(
        1e-150,
        *(sqrt(_dot(edge, edge)) for edge in
          [_sub(a[j], a[i]) for i, j in _EDGES] +
          [_sub(b[j], b[i]) for i, j in _EDGES]),
    )
    axis_epsilon = max(scale * scale * 1e-14, 1e-30)
    for axis in _axes(a, b):
        length_squared = _dot(axis, axis)
        if length_squared <= axis_epsilon * axis_epsilon:
            continue
        length = sqrt(length_squared)
        unit = tuple(value / length for value in axis)
        projection_a = [_dot(point, unit) for point in a]
        projection_b = [_dot(point, unit) for point in b]
        overlap = min(max(projection_a), max(projection_b)) - max(
            min(projection_a), min(projection_b))
        if overlap <= tolerance:
            return False
    return True


def tetrahedron_aabb(points):
    points = tuple(tuple(float(v) for v in point) for point in points)
    if len(points) != 4 or any(len(point) != 3 for point in points):
        raise ValueError("A tetrahedron AABB requires four 3D points.")
    return (
        tuple(min(point[i] for point in points) for i in range(3)),
        tuple(max(point[i] for point in points) for i in range(3)),
    )


def aabb_may_overlap(bounds_a, bounds_b, tolerance=0.0):
    tolerance = float(tolerance)
    low_a, high_a = bounds_a
    low_b, high_b = bounds_b
    return all(
        min(high_a[i], high_b[i]) - max(low_a[i], low_b[i]) > tolerance
        for i in range(3)
    )
