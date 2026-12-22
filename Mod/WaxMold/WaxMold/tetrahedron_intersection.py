"""Conservative separating-axis checks for positive-volume tetrahedron overlap."""
from itertools import combinations
import math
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


def find_positive_volume_overlap_pairs(first, second=None, tolerance=0.0):
    """Sweep-line broad phase plus SAT narrow phase for tetrahedron mappings.

    Inputs map stable element IDs to four 3D corner coordinates. With second
    omitted, unique self-intersection pairs are returned. The sweep line avoids
    the unconditional O(N*M) pair scan for spatially localized tetrahedra.
    """
    import heapq

    tolerance = float(tolerance)
    if not isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be finite and non-negative.")
    self_compare = second is None
    if second is None:
        second = first

    def records(mapping):
        result = []
        for tag, points in mapping.items():
            points = tuple(tuple(float(v) for v in point) for point in points)
            if len(points) != 4 or any(
                    len(point) != 3 or any(not isfinite(v) for v in point)
                    for point in points):
                raise ValueError("Each tetrahedron must contain four finite 3D points.")
            bounds = tetrahedron_aabb(points)
            result.append((bounds[0][0], bounds[1][0], int(tag), bounds, points))
        return sorted(result, key=lambda item: (item[0], item[1], item[2]))

    first_records = records(first)
    second_records = first_records if self_compare else records(second)
    active = {}
    expiry = []
    cursor = 0
    overlaps = []
    for low_x, high_x, tag_a, bounds_a, points_a in first_records:
        while expiry and expiry[0][0] < low_x - tolerance:
            _, expired_tag = heapq.heappop(expiry)
            active.pop(expired_tag, None)

        if self_compare:
            candidates = tuple(active.values())
        else:
            while cursor < len(second_records) and second_records[cursor][0] <= high_x + tolerance:
                record = second_records[cursor]
                active[record[2]] = record
                heapq.heappush(expiry, (record[1], record[2]))
                cursor += 1
            # Remove candidates that cannot overlap the current first interval.
            while expiry and expiry[0][0] < low_x - tolerance:
                _, expired_tag = heapq.heappop(expiry)
                active.pop(expired_tag, None)
            candidates = tuple(active.values())

        for record in candidates:
            _, _, tag_b, bounds_b, points_b = record
            if self_compare and tag_a == tag_b:
                continue
            if not aabb_may_overlap(bounds_a, bounds_b, tolerance):
                continue
            if tetrahedra_overlap_positive_volume(points_a, points_b, tolerance):
                pair = (tag_a, tag_b)
                overlaps.append(tuple(sorted(pair)))

        if self_compare:
            active[tag_a] = (low_x, high_x, tag_a, bounds_a, points_a)
            heapq.heappush(expiry, (high_x, tag_a))

    return tuple(sorted(set(overlaps)))


def tetrahedron_intersection_tetrahedra(points_a, points_b, tolerance=0.0,
                                       determinant_tolerance=1e-12):
    """Decompose the convex intersection into centroid-fan tetrahedra.

    Returned tetrahedra are non-overlapping interiors and cover the convex
    intersection up to floating-point clipping tolerances. Coordinates stay
    in the input frame and volume units are coordinate-unit cubed. This is
    floating-point geometry, not an exact-predicate computational geometry
    kernel; callers must audit the summed volume against an independent value.
    """
    from itertools import combinations
    tolerance = float(tolerance)
    determinant_tolerance = float(determinant_tolerance)
    if (not isfinite(tolerance) or tolerance < 0 or
            not isfinite(determinant_tolerance) or determinant_tolerance <= 0):
        raise ValueError("Intersection tolerances must be finite and valid.")
    a = tuple(tuple(float(v) for v in p) for p in points_a)
    b = tuple(tuple(float(v) for v in p) for p in points_b)
    if len(a) != 4 or len(b) != 4 or any(
            len(p) != 3 or any(not isfinite(v) for v in p) for p in a + b):
        raise ValueError("Each tetrahedron must contain four finite 3D points.")
    from .conservative_tetra_remap import tetrahedron_volume
    tetrahedron_volume(a)
    tetrahedron_volume(b)
    origin = a[0]
    scale = max(
        *(sqrt(_dot(_sub(a[i], a[j]), _sub(a[i], a[j])))
          for i, j in combinations(range(4), 2)),
        *(sqrt(_dot(_sub(b[i], b[j]), _sub(b[i], b[j])))
          for i, j in combinations(range(4), 2)))
    epsilon = max(tolerance, scale * 1e-11, 1e-14)
    planes = _tetra_planes(a, origin) + _tetra_planes(b, origin)
    unique_planes = []
    for normal, offset in planes:
        if not any(sqrt(_dot(_sub(normal, old_normal), _sub(normal, old_normal))) <= 1e-10
                   and abs(offset - old_offset) <= epsilon
                   for old_normal, old_offset in unique_planes):
            unique_planes.append((normal, offset))
    vertices = []
    for triple in combinations(unique_planes, 3):
        point = _solve_three_planes(*triple, determinant_tolerance)
        if point is None or any(_dot(normal, point) > offset + epsilon
                                for normal, offset in unique_planes):
            continue
        if not any(sqrt(_dot(_sub(point, old), _sub(point, old))) <= epsilon
                   for old in vertices):
            vertices.append(point)
    if len(vertices) < 4:
        return ()
    center = tuple(math.fsum(point[i] for point in vertices) / len(vertices)
                   for i in range(3))
    pieces = []
    for normal, offset in unique_planes:
        face = [point for point in vertices
                if abs(_dot(normal, point) - offset) <= 4 * epsilon]
        if len(face) < 3:
            continue
        face_center = tuple(math.fsum(point[i] for point in face) / len(face)
                            for i in range(3))
        first = max((_sub(point, face_center) for point in face),
                    key=lambda edge: sqrt(_dot(edge, edge)))
        length = sqrt(_dot(first, first))
        if length <= epsilon:
            continue
        u = tuple(value / length for value in first)
        v = _cross(normal, u)
        ordered = sorted(face, key=lambda point: __import__('math').atan2(
            _dot(_sub(point, face_center), v), _dot(_sub(point, face_center), u)))
        anchor = ordered[0]
        for index in range(1, len(ordered) - 1):
            local_piece = (center, anchor, ordered[index], ordered[index + 1])
            piece = tuple(tuple(point[axis] + origin[axis] for axis in range(3))
                          for point in local_piece)
            try:
                volume = tetrahedron_volume(piece)
            except ValueError:
                continue
            if volume > epsilon ** 3:
                pieces.append(piece)
    return tuple(pieces)


def _tetra_planes(points, origin):
    local = tuple(_sub(point, origin) for point in points)
    faces = ((0,1,2,3),(0,1,3,2),(0,2,3,1),(1,2,3,0))
    planes = []
    for i,j,k,opposite in faces:
        normal = _cross(_sub(local[j],local[i]),_sub(local[k],local[i]))
        length = sqrt(_dot(normal,normal))
        if length == 0:
            raise ValueError("Degenerate tetrahedron face.")
        normal = tuple(value/length for value in normal)
        if _dot(normal,_sub(local[opposite],local[i])) > 0:
            normal = tuple(-value for value in normal)
        planes.append((normal,_dot(normal,local[i])))
    return planes


def _solve_three_planes(first, second, third, determinant_tolerance):
    n1,d1=first; n2,d2=second; n3,d3=third
    c23=_cross(n2,n3)
    determinant=_dot(n1,c23)
    if abs(determinant) <= determinant_tolerance:
        return None
    c31=_cross(n3,n1); c12=_cross(n1,n2)
    return tuple((d1*c23[i]+d2*c31[i]+d3*c12[i])/determinant for i in range(3))
