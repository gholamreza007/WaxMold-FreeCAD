"""Conservative remapping of piecewise-constant ElementData densities.

The remapper computes convex tetrahedron intersection volumes, verifies that
both meshes cover exactly the same repair region, and transfers each new
cell's density by overlap-volume weighting. Only linear tetrahedra are
supported; no nodal or element-local interpolation is inferred.
"""
from dataclasses import dataclass
from itertools import combinations
import math

from .tetrahedron_intersection import find_positive_volume_overlap_pairs


def _sub(a, b):
    return tuple(a[i] - b[i] for i in range(3))


def _dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _norm(a):
    return math.sqrt(_dot(a, a))


def tetrahedron_volume(points):
    points = tuple(tuple(float(v) for v in point) for point in points)
    if len(points) != 4 or any(len(p) != 3 or not all(math.isfinite(v) for v in p)
                               for p in points):
        raise ValueError("A tetrahedron requires four finite 3D points.")
    a, b, c = (_sub(points[i], points[0]) for i in (1, 2, 3))
    volume = abs(_dot(a, _cross(b, c))) / 6.0
    if not math.isfinite(volume) or volume <= 0:
        raise ValueError("Degenerate tetrahedron has no positive volume.")
    return volume


def _tetra_planes(points, origin):
    local = tuple(_sub(point, origin) for point in points)
    faces = ((0, 1, 2, 3), (0, 1, 3, 2),
             (0, 2, 3, 1), (1, 2, 3, 0))
    planes = []
    for i, j, k, opposite in faces:
        normal = _cross(_sub(local[j], local[i]), _sub(local[k], local[i]))
        length = _norm(normal)
        if length == 0:
            raise ValueError("Degenerate tetrahedron face.")
        normal = tuple(value / length for value in normal)
        if _dot(normal, _sub(local[opposite], local[i])) > 0:
            normal = tuple(-value for value in normal)
        planes.append((normal, _dot(normal, local[i])))
    return planes


def _solve_three_planes(first, second, third, determinant_tolerance):
    n1, d1 = first
    n2, d2 = second
    n3, d3 = third
    c23 = _cross(n2, n3)
    determinant = _dot(n1, c23)
    if abs(determinant) <= determinant_tolerance:
        return None
    c31 = _cross(n3, n1)
    c12 = _cross(n1, n2)
    return tuple((d1 * c23[i] + d2 * c31[i] + d3 * c12[i]) / determinant
                 for i in range(3))


def tetrahedron_intersection_volume(points_a, points_b, tolerance=0.0):
    """Return convex intersection volume in the input coordinate unit cubed."""
    tolerance = float(tolerance)
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be finite and non-negative.")
    a = tuple(tuple(float(v) for v in p) for p in points_a)
    b = tuple(tuple(float(v) for v in p) for p in points_b)
    if len(a) != 4 or len(b) != 4 or any(
            len(p) != 3 or not all(math.isfinite(v) for v in p) for p in a + b):
        raise ValueError("Each tetrahedron must contain four finite 3D points.")
    tetrahedron_volume(a)
    tetrahedron_volume(b)
    origin = a[0]
    scale = max(_norm(_sub(a[i], a[j])) for i, j in combinations(range(4), 2))
    scale = max(scale, *(_norm(_sub(b[i], b[j])) for i, j in combinations(range(4), 2)))
    epsilon = max(tolerance, scale * 1e-11, 1e-14)
    planes = _tetra_planes(a, origin) + _tetra_planes(b, origin)
    unique_planes = []
    for normal, offset in planes:
        if not any(_norm(_sub(normal, old_normal)) <= 1e-10
                   and abs(offset - old_offset) <= epsilon
                   for old_normal, old_offset in unique_planes):
            unique_planes.append((normal, offset))

    vertices = []
    for triple in combinations(unique_planes, 3):
        point = _solve_three_planes(*triple, 1e-12)
        if point is None or any(_dot(normal, point) > offset + epsilon
                                for normal, offset in unique_planes):
            continue
        if not any(_norm(_sub(point, old)) <= epsilon for old in vertices):
            vertices.append(point)
    if len(vertices) < 4:
        return 0.0

    signed_volume = 0.0
    for normal, offset in unique_planes:
        face_points = [point for point in vertices
                       if abs(_dot(normal, point) - offset) <= 4 * epsilon]
        if len(face_points) < 3:
            continue
        center = tuple(math.fsum(point[i] for point in face_points) / len(face_points)
                       for i in range(3))
        first = max((_sub(point, center) for point in face_points), key=_norm)
        first_length = _norm(first)
        if first_length <= epsilon:
            continue
        u = tuple(value / first_length for value in first)
        v = _cross(normal, u)
        ordered = sorted(
            face_points,
            key=lambda point: math.atan2(_dot(_sub(point, center), v),
                                         _dot(_sub(point, center), u)))
        anchor = ordered[0]
        for index in range(1, len(ordered) - 1):
            signed_volume += _dot(anchor, _cross(ordered[index], ordered[index + 1])) / 6.0
    volume = abs(signed_volume)
    if not math.isfinite(volume):
        raise ValueError("Tetrahedron intersection produced a non-finite volume.")
    return volume


@dataclass(frozen=True)
class ConservativeTetraRemapReport:
    source_element_count: int
    replacement_element_count: int
    positive_intersection_count: int
    source_region_volume: float
    replacement_region_volume: float
    maximum_source_coverage_error: float
    maximum_replacement_coverage_error: float
    component_source_integrals: tuple
    component_replacement_integrals: tuple
    inserted_element_values: dict
    status: str

    def to_dict(self):
        return {
            "source_element_count": self.source_element_count,
            "replacement_element_count": self.replacement_element_count,
            "positive_intersection_count": self.positive_intersection_count,
            "source_region_volume": self.source_region_volume,
            "replacement_region_volume": self.replacement_region_volume,
            "maximum_source_coverage_error": self.maximum_source_coverage_error,
            "maximum_replacement_coverage_error": self.maximum_replacement_coverage_error,
            "component_source_integrals": list(self.component_source_integrals),
            "component_replacement_integrals": list(self.component_replacement_integrals),
            "inserted_element_values": {
                str(tag): list(values) for tag, values in self.inserted_element_values.items()
            },
            "status": self.status,
        }


def conservative_remap_element_density(dataset, source_element_tags,
                                       replacement_element_tags, source_nodes,
                                       source_elements, replacement_nodes,
                                       replacement_elements, coordinate_tolerance=0.0,
                                       coverage_relative_tolerance=1e-8,
                                       coverage_absolute_tolerance=0.0):
    """Transfer piecewise-constant ElementData densities by overlap volume."""
    if getattr(dataset, "section", None) != "ElementData":
        raise ValueError("Conservative density remapping requires ElementData.")
    if not isinstance(source_nodes, dict) or not isinstance(replacement_nodes, dict):
        raise TypeError("Node coordinate maps must be dictionaries.")
    if not isinstance(source_elements, dict) or not isinstance(replacement_elements, dict):
        raise TypeError("Element connectivity maps must be dictionaries.")
    coordinate_tolerance = float(coordinate_tolerance)
    rel_tol, abs_tol = float(coverage_relative_tolerance), float(coverage_absolute_tolerance)
    if not math.isfinite(coordinate_tolerance) or coordinate_tolerance < 0:
        raise ValueError("coordinate_tolerance must be finite and non-negative.")
    if not math.isfinite(rel_tol) or rel_tol < 0 or not math.isfinite(abs_tol) or abs_tol < 0:
        raise ValueError("Coverage tolerances must be finite and non-negative.")
    old_tags = tuple(sorted(int(tag) for tag in source_element_tags))
    new_tags = tuple(sorted(int(tag) for tag in replacement_element_tags))
    if (not old_tags or not new_tags or len(set(old_tags)) != len(old_tags)
            or len(set(new_tags)) != len(new_tags)):
        raise ValueError("Source and replacement element tags must be non-empty and unique.")
    if not set(old_tags).issubset(source_elements) or not set(old_tags).issubset(dataset.values):
        raise ValueError("Source density data or connectivity is missing selected elements.")
    if not set(new_tags).issubset(replacement_elements):
        raise ValueError("Replacement connectivity is missing selected elements.")

    def geometry(tags, elements, nodes):
        result = {}
        for tag in tags:
            cell = tuple(int(node) for node in elements[tag])
            if len(cell) != 4:
                raise NotImplementedError("Conservative remapping supports linear tetrahedra only.")
            try:
                points = tuple(tuple(float(v) for v in nodes[node]) for node in cell)
            except (KeyError, TypeError, ValueError):
                raise ValueError("Tetrahedron references missing or malformed coordinates.")
            tetrahedron_volume(points)
            result[tag] = points
        return result

    old_geometry = geometry(old_tags, source_elements, source_nodes)
    new_geometry = geometry(new_tags, replacement_elements, replacement_nodes)
    old_volumes = {tag: tetrahedron_volume(points) for tag, points in old_geometry.items()}
    new_volumes = {tag: tetrahedron_volume(points) for tag, points in new_geometry.items()}
    if find_positive_volume_overlap_pairs(old_geometry, tolerance=coordinate_tolerance):
        raise ValueError("Source repair region contains overlapping tetrahedra.")
    if find_positive_volume_overlap_pairs(new_geometry, tolerance=coordinate_tolerance):
        raise ValueError("Replacement repair region contains overlapping tetrahedra.")

    candidates = find_positive_volume_overlap_pairs(old_geometry, new_geometry,
                                                     tolerance=coordinate_tolerance)
    overlap_volumes = {}
    source_covered = {tag: 0.0 for tag in old_tags}
    replacement_covered = {tag: 0.0 for tag in new_tags}
    for old_tag, new_tag in candidates:
        volume = tetrahedron_intersection_volume(
            old_geometry[old_tag], new_geometry[new_tag], coordinate_tolerance)
        if volume <= 0:
            continue
        overlap_volumes[(old_tag, new_tag)] = volume
        source_covered[old_tag] += volume
        replacement_covered[new_tag] += volume

    source_errors = {tag: abs(source_covered[tag] - old_volumes[tag]) for tag in old_tags}
    replacement_errors = {tag: abs(replacement_covered[tag] - new_volumes[tag]) for tag in new_tags}
    for tag, error in source_errors.items():
        if error > abs_tol + rel_tol * old_volumes[tag]:
            raise ValueError("Replacement mesh does not fully cover source tetrahedron {}.".format(tag))
    for tag, error in replacement_errors.items():
        if error > abs_tol + rel_tol * new_volumes[tag]:
            raise ValueError("Source mesh does not fully cover replacement tetrahedron {}.".format(tag))

    first_values = tuple(float(v) for v in dataset.values[old_tags[0]])
    component_count = len(first_values)
    if component_count <= 0 or not all(math.isfinite(v) for v in first_values):
        raise ValueError("Source density vector is empty or non-finite.")
    source_values = {}
    for tag in old_tags:
        values = tuple(float(v) for v in dataset.values[tag])
        if len(values) != component_count or not all(math.isfinite(v) for v in values):
            raise ValueError("Source density vectors have inconsistent components or invalid values.")
        source_values[tag] = values

    transferred = {}
    for new_tag in new_tags:
        totals = [0.0] * component_count
        for old_tag in old_tags:
            overlap = overlap_volumes.get((old_tag, new_tag), 0.0)
            for component in range(component_count):
                totals[component] += source_values[old_tag][component] * overlap
        transferred[new_tag] = tuple(value / new_volumes[new_tag] for value in totals)

    source_integrals = tuple(math.fsum(source_values[tag][i] * old_volumes[tag]
                                       for tag in old_tags)
                             for i in range(component_count))
    replacement_integrals = tuple(math.fsum(transferred[tag][i] * new_volumes[tag]
                                            for tag in new_tags)
                                  for i in range(component_count))
    return ConservativeTetraRemapReport(
        len(old_tags), len(new_tags), len(overlap_volumes),
        math.fsum(old_volumes.values()), math.fsum(new_volumes.values()),
        max(source_errors.values()), max(replacement_errors.values()),
        source_integrals, replacement_integrals, transferred,
        "conservative_remap_completed")


def make_conservative_element_density_provider(dataset_keys,
                                               coordinate_tolerance=0.0,
                                               coverage_relative_tolerance=1e-8,
                                               coverage_absolute_tolerance=0.0):
    """Build a field_data_provider callback for selected ElementData datasets.

    This provider intentionally handles only ElementData piecewise-constant
    densities. If the source artifact contains NodeData or ElementNodeData,
    or any unselected dataset, it fails rather than inventing a transfer.
    """
    keys = tuple(dataset_keys)
    if not keys or any(not isinstance(key, str) or not key for key in keys):
        raise ValueError("At least one non-empty field dataset_key is required.")
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate conservative remap dataset_key.")
    coordinate_tolerance = float(coordinate_tolerance)
    coverage_relative_tolerance = float(coverage_relative_tolerance)
    coverage_absolute_tolerance = float(coverage_absolute_tolerance)

    def provider(**kwargs):
        datasets = tuple(kwargs.get("datasets", ()))
        by_key = {dataset.dataset_key: dataset for dataset in datasets}
        if len(by_key) != len(datasets) or set(by_key) != set(keys):
            raise ValueError("Conservative density provider requires exact dataset-key coverage.")
        if any(dataset.section != "ElementData" for dataset in datasets):
            raise NotImplementedError(
                "Built-in conservative density provider supports ElementData only.")
        source_elements = kwargs["source_elements"]
        retained_tags = set(kwargs["retained_element_tags"])
        source_tags = set(source_elements) - retained_tags
        replacement_tags = set(kwargs["inserted_element_tags"])
        inserted_values = {}
        reports = {}
        for key in keys:
            report = conservative_remap_element_density(
                by_key[key], source_tags, replacement_tags,
                kwargs["source_nodes"], source_elements,
                kwargs["merged_nodes"], kwargs["merged_elements"],
                coordinate_tolerance=coordinate_tolerance,
                coverage_relative_tolerance=coverage_relative_tolerance,
                coverage_absolute_tolerance=coverage_absolute_tolerance)
            inserted_values[key] = report.inserted_element_values
            reports[key] = report.to_dict()
        return {
            "inserted_node_values": {},
            "inserted_element_values": inserted_values,
            "inserted_element_node_values": {},
            "conservative_remap_reports": reports,
        }

    return provider
