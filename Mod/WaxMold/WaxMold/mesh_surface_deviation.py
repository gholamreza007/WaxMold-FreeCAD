"""Sampled, bidirectional deviation between two triangulated surfaces.

This is a geometric screening metric, not a certified Hausdorff bound.
Both surfaces are sampled at triangle vertices, edge midpoints and centroids;
the target triangle lookup uses a bounding-volume hierarchy.
"""
from dataclasses import dataclass
from math import sqrt, isfinite


@dataclass(frozen=True)
class DirectedDeviation:
    sample_count: int
    maximum: float
    mean: float
    rms: float

    def to_dict(self):
        return {"sample_count": self.sample_count, "maximum": self.maximum,
                "mean": self.mean, "rms": self.rms}


@dataclass(frozen=True)
class SurfaceDeviationReport:
    source_to_target: DirectedDeviation
    target_to_source: DirectedDeviation
    symmetric_sampled_maximum: float
    maximum_allowed: float
    passed: bool
    coordinate_unit: str
    source_triangle_count: int
    target_triangle_count: int
    sampling_rule: str
    status: str

    def to_dict(self):
        return {
            "source_to_target": self.source_to_target.to_dict(),
            "target_to_source": self.target_to_source.to_dict(),
            "symmetric_sampled_maximum": self.symmetric_sampled_maximum,
            "maximum_allowed": self.maximum_allowed, "passed": self.passed,
            "coordinate_unit": self.coordinate_unit,
            "source_triangle_count": self.source_triangle_count,
            "target_triangle_count": self.target_triangle_count,
            "sampling_rule": self.sampling_rule, "status": self.status,
        }


def _vector(point):
    result = tuple(float(value) for value in point)
    if len(result) != 3 or not all(isfinite(v) for v in result):
        raise ValueError("Surface coordinates must be finite 3D points.")
    return result


def _normalize_triangles(triangles, label):
    result = []
    for raw in triangles:
        if len(raw) != 3:
            raise ValueError(label + " must contain triangles with three vertices.")
        tri = tuple(_vector(point) for point in raw)
        if len(set(tri)) != 3:
            raise ValueError(label + " contains a repeated triangle vertex.")
        ab = tuple(tri[1][i] - tri[0][i] for i in range(3))
        ac = tuple(tri[2][i] - tri[0][i] for i in range(3))
        cross = (ab[1]*ac[2]-ab[2]*ac[1],
                 ab[2]*ac[0]-ab[0]*ac[2],
                 ab[0]*ac[1]-ab[1]*ac[0])
        if sum(v*v for v in cross) <= 1e-30:
            raise ValueError(label + " contains a degenerate triangle.")
        result.append(tri)
    if not result:
        raise ValueError(label + " must not be empty.")
    return tuple(result)


def _samples(triangles):
    for a, b, c in triangles:
        yield a
        yield b
        yield c
        yield tuple((a[i] + b[i]) * 0.5 for i in range(3))
        yield tuple((b[i] + c[i]) * 0.5 for i in range(3))
        yield tuple((c[i] + a[i]) * 0.5 for i in range(3))
        yield tuple((a[i] + b[i] + c[i]) / 3.0 for i in range(3))


def _point_triangle_distance_squared(p, tri):
    a, b, c = tri
    ab = tuple(b[i] - a[i] for i in range(3))
    ac = tuple(c[i] - a[i] for i in range(3))
    ap = tuple(p[i] - a[i] for i in range(3))
    dot = lambda x, y: sum(x[i] * y[i] for i in range(3))
    d1, d2 = dot(ab, ap), dot(ac, ap)
    if d1 <= 0 and d2 <= 0:
        return dot(ap, ap)
    bp = tuple(p[i] - b[i] for i in range(3))
    d3, d4 = dot(ab, bp), dot(ac, bp)
    if d3 >= 0 and d4 <= d3:
        return dot(bp, bp)
    vc = d1*d4 - d3*d2
    if vc <= 0 and d1 >= 0 and d3 <= 0:
        v = d1 / (d1 - d3)
        q = tuple(a[i] + v*ab[i] for i in range(3))
        return dot(tuple(p[i]-q[i] for i in range(3)),
                   tuple(p[i]-q[i] for i in range(3)))
    cp = tuple(p[i] - c[i] for i in range(3))
    d5, d6 = dot(ab, cp), dot(ac, cp)
    if d6 >= 0 and d5 <= d6:
        return dot(cp, cp)
    vb = d5*d2 - d1*d6
    if vb <= 0 and d2 >= 0 and d6 <= 0:
        w = d2 / (d2 - d6)
        q = tuple(a[i] + w*ac[i] for i in range(3))
        delta = tuple(p[i]-q[i] for i in range(3))
        return dot(delta, delta)
    va = d3*d6 - d5*d4
    if va <= 0 and (d4-d3) >= 0 and (d5-d6) >= 0:
        w = (d4-d3) / ((d4-d3) + (d5-d6))
        q = tuple(b[i] + w*(c[i]-b[i]) for i in range(3))
        delta = tuple(p[i]-q[i] for i in range(3))
        return dot(delta, delta)
    denominator = 1.0 / (va + vb + vc)
    v, w = vb*denominator, vc*denominator
    q = tuple(a[i] + ab[i]*v + ac[i]*w for i in range(3))
    delta = tuple(p[i]-q[i] for i in range(3))
    return dot(delta, delta)


class _BVH:
    def __init__(self, triangles, leaf_size=8):
        self.triangles = triangles
        self.root = self._build(tuple(range(len(triangles))), leaf_size)

    def _build(self, indices, leaf_size):
        points = [p for index in indices for p in self.triangles[index]]
        lower = tuple(min(p[i] for p in points) for i in range(3))
        upper = tuple(max(p[i] for p in points) for i in range(3))
        if len(indices) <= leaf_size:
            return (lower, upper, None, None, indices)
        axis = max(range(3), key=lambda i: upper[i] - lower[i])
        ordered = sorted(indices, key=lambda index: sum(
            p[axis] for p in self.triangles[index]) / 3.0)
        middle = len(ordered) // 2
        return (lower, upper, self._build(tuple(ordered[:middle]), leaf_size),
                self._build(tuple(ordered[middle:]), leaf_size), None)

    @staticmethod
    def _box_distance_squared(point, lower, upper):
        total = 0.0
        for i in range(3):
            delta = lower[i] - point[i] if point[i] < lower[i] else (
                point[i] - upper[i] if point[i] > upper[i] else 0.0)
            total += delta * delta
        return total

    def nearest_squared(self, point):
        best = float("inf")
        stack = [self.root]
        while stack:
            node = stack.pop()
            lower, upper, left, right, indices = node
            if self._box_distance_squared(point, lower, upper) >= best:
                continue
            if indices is not None:
                for index in indices:
                    best = min(best, _point_triangle_distance_squared(
                        point, self.triangles[index]))
            else:
                children = (left, right)
                children = sorted(children, key=lambda child:
                    self._box_distance_squared(point, child[0], child[1]),
                    reverse=True)
                stack.extend(children)
        return best


def _directed_deviation(source, target):
    bvh = _BVH(target)
    target_points = [point for triangle in target for point in triangle]
    scale = max(1.0, max(
        max(point[axis] for point in target_points) -
        min(point[axis] for point in target_points)
        for axis in range(3)))
    zero_squared = (1e-14 * scale) ** 2
    distances = []
    for point in _samples(source):
        distance_squared = bvh.nearest_squared(point)
        distances.append(0.0 if distance_squared <= zero_squared else sqrt(distance_squared))
    return DirectedDeviation(
        len(distances), max(distances), sum(distances) / len(distances),
        sqrt(sum(value*value for value in distances) / len(distances)))


def measure_symmetric_surface_deviation(source_triangles, target_triangles,
                                        maximum_allowed, coordinate_unit="mm"):
    """Measure sampled bidirectional surface deviation in a shared unit."""
    allowed = float(maximum_allowed)
    if not isfinite(allowed) or allowed < 0:
        raise ValueError("maximum_allowed must be finite and non-negative.")
    if coordinate_unit not in ("m", "cm", "mm", "um", "in"):
        raise ValueError("Unsupported coordinate length unit.")
    source = _normalize_triangles(source_triangles, "source_triangles")
    target = _normalize_triangles(target_triangles, "target_triangles")
    forward = _directed_deviation(source, target)
    reverse = _directed_deviation(target, source)
    maximum = max(forward.maximum, reverse.maximum)
    return SurfaceDeviationReport(
        forward, reverse, maximum, allowed, maximum <= allowed,
        coordinate_unit, len(source), len(target),
        "triangle vertices, edge midpoints and centroids in both directions",
        "passed" if maximum <= allowed else "deviation_exceeded")

