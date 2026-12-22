"""Piecewise-linear interpolation of continuous MSH NodeData onto new mesh nodes.

This is an interpolation operator, not a conservative projection. It supports
linear tetrahedra and arbitrary component vectors (including vector/tensor
components stored as a flat MSH vector). Ambiguous discontinuous values at
shared interfaces are rejected.
"""
from dataclasses import dataclass
import math


def _sub(a, b):
    return tuple(a[i] - b[i] for i in range(3))


def _dot(a, b):
    return math.fsum(a[i] * b[i] for i in range(3))


def _det3(a, b, c):
    return _dot(a, (
        b[1] * c[2] - b[2] * c[1],
        b[2] * c[0] - b[0] * c[2],
        b[0] * c[1] - b[1] * c[0],
    ))


def tetrahedron_barycentric_coordinates(point, tetrahedron, determinant_tolerance=1e-14):
    """Return four barycentric coordinates for a point in a linear tetrahedron."""
    point = tuple(float(v) for v in point)
    tetrahedron = tuple(tuple(float(v) for v in p) for p in tetrahedron)
    determinant_tolerance = float(determinant_tolerance)
    if (len(point) != 3 or len(tetrahedron) != 4
            or any(len(p) != 3 for p in tetrahedron)
            or not all(math.isfinite(v) for v in point)
            or not all(math.isfinite(v) for p in tetrahedron for v in p)
            or not math.isfinite(determinant_tolerance) or determinant_tolerance < 0):
        raise ValueError("Invalid point, tetrahedron or determinant tolerance.")
    p0, p1, p2, p3 = tetrahedron
    a, b, c = _sub(p1, p0), _sub(p2, p0), _sub(p3, p0)
    determinant = _det3(a, b, c)
    scale = max(math.sqrt(_dot(v, v)) for v in (a, b, c))
    if abs(determinant) <= determinant_tolerance * max(scale ** 3, 1e-300):
        raise ValueError("Degenerate or numerically singular tetrahedron.")
    rhs = _sub(point, p0)
    l1 = _det3(rhs, b, c) / determinant
    l2 = _det3(a, rhs, c) / determinant
    l3 = _det3(a, b, rhs) / determinant
    return (1.0 - l1 - l2 - l3, l1, l2, l3)


@dataclass(frozen=True)
class LinearNodalRemapReport:
    source_element_count: int
    inserted_node_count: int
    maximum_barycentric_violation: float
    maximum_interface_value_disagreement: float
    component_count: int
    status: str

    def to_dict(self):
        return {
            "source_element_count": self.source_element_count,
            "inserted_node_count": self.inserted_node_count,
            "maximum_barycentric_violation": self.maximum_barycentric_violation,
            "maximum_interface_value_disagreement": self.maximum_interface_value_disagreement,
            "component_count": self.component_count,
            "status": self.status,
            "evidence_level": "piecewise_linear_nodal_interpolation_not_conservative",
        }


def interpolate_nodal_dataset(dataset, inserted_node_tags, source_nodes,
                              source_elements, target_nodes,
                              barycentric_tolerance=1e-10,
                              value_tolerance=1e-10,
                              determinant_tolerance=1e-14):
    """Interpolate continuous piecewise-linear NodeData to inserted mesh nodes."""
    if getattr(dataset, "section", None) != "NodeData":
        raise ValueError("Linear nodal interpolation requires a NodeData dataset.")
    for name, mapping in (("source_nodes", source_nodes),
                          ("source_elements", source_elements),
                          ("target_nodes", target_nodes)):
        if not isinstance(mapping, dict):
            raise TypeError(name + " must be a dictionary.")
    barycentric_tolerance = float(barycentric_tolerance)
    value_tolerance = float(value_tolerance)
    if (not math.isfinite(barycentric_tolerance) or barycentric_tolerance < 0
            or not math.isfinite(value_tolerance) or value_tolerance < 0):
        raise ValueError("Interpolation tolerances must be finite and non-negative.")
    selected = tuple(sorted(set(int(tag) for tag in inserted_node_tags)))
    if not selected or any(tag <= 0 or tag not in target_nodes for tag in selected):
        raise ValueError("Inserted node tags must be non-empty, positive and present in target coordinates.")
    if not source_elements:
        raise ValueError("At least one source tetrahedron is required.")

    cells = []
    for element_tag, raw_cell in sorted(source_elements.items()):
        cell = tuple(int(node) for node in raw_cell)
        if len(cell) != 4:
            raise NotImplementedError("Linear nodal interpolation supports four-node tetrahedra only.")
        if any(node not in source_nodes for node in cell):
            raise ValueError("Source tetrahedron references missing node coordinates.")
        if any(node not in dataset.values for node in cell):
            continue
        points = tuple(tuple(float(v) for v in source_nodes[node]) for node in cell)
        if any(len(p) != 3 or not all(math.isfinite(v) for v in p) for p in points):
            raise ValueError("Source tetrahedron contains invalid coordinates.")
        vectors = tuple(tuple(float(v) for v in dataset.values[node]) for node in cell)
        if not vectors or any(len(v) != dataset.component_count
                              or not all(math.isfinite(x) for x in v) for v in vectors):
            raise ValueError("Source nodal field contains invalid component vectors.")
        cells.append((int(element_tag), cell, points, vectors))
    if not cells:
        raise ValueError("No source tetrahedra have complete nodal field values.")

    output = {}
    max_violation = 0.0
    max_disagreement = 0.0
    for node_tag in selected:
        point = tuple(float(v) for v in target_nodes[node_tag])
        if len(point) != 3 or not all(math.isfinite(v) for v in point):
            raise ValueError("Inserted node has invalid coordinates.")
        candidates = []
        for element_tag, cell, points, vectors in cells:
            weights = tetrahedron_barycentric_coordinates(
                point, points, determinant_tolerance=determinant_tolerance)
            violation = max(0.0, -min(weights), max(weights) - 1.0)
            if violation <= barycentric_tolerance:
                interpolated = tuple(
                    math.fsum(weights[i] * vectors[i][component] for i in range(4))
                    for component in range(dataset.component_count))
                candidates.append((element_tag, interpolated, violation))
        if not candidates:
            raise ValueError("Inserted node {} lies outside the source NodeData coverage.".format(node_tag))
        reference = candidates[0][1]
        for _, candidate, _ in candidates[1:]:
            disagreement = max(abs(a - b) for a, b in zip(reference, candidate))
            max_disagreement = max(max_disagreement, disagreement)
            if disagreement > value_tolerance:
                raise ValueError(
                    "NodeData is discontinuous or ambiguous at inserted node {}.".format(node_tag))
        max_violation = max(max_violation, max(item[2] for item in candidates))
        output[node_tag] = reference

    report = LinearNodalRemapReport(
        len(cells), len(selected), max_violation, max_disagreement,
        dataset.component_count, "linear_nodal_interpolation_completed")
    return output, report


def make_linear_nodal_field_provider(dataset_keys, barycentric_tolerance=1e-10,
                                     value_tolerance=1e-10,
                                     determinant_tolerance=1e-14):
    """Create a native-stitch provider for explicitly selected NodeData datasets.

    This provider handles NodeData only. Mixed associations require a composite
    solver-aware provider; this factory refuses to guess transfers for them.
    """
    keys = tuple(dataset_keys)
    if not keys or any(not isinstance(key, str) or not key for key in keys):
        raise ValueError("At least one non-empty dataset_key is required.")
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate NodeData dataset_key.")

    def provider(**kwargs):
        datasets = tuple(kwargs.get("datasets", ()))
        by_key = {dataset.dataset_key: dataset for dataset in datasets}
        if len(by_key) != len(datasets) or set(by_key) != set(keys):
            raise ValueError("Nodal provider requires exact dataset-key coverage.")
        if any(dataset.section != "NodeData" for dataset in datasets):
            raise NotImplementedError("Built-in linear nodal provider supports NodeData only.")
        source_elements = kwargs["source_elements"]
        retained_nodes = set(kwargs["retained_node_tags"])
        inserted_nodes = set(kwargs["inserted_node_tags"])
        output = {}
        reports = {}
        for key in keys:
            values, report = interpolate_nodal_dataset(
                by_key[key], inserted_nodes, kwargs["source_nodes"],
                source_elements, kwargs["merged_nodes"],
                barycentric_tolerance=barycentric_tolerance,
                value_tolerance=value_tolerance,
                determinant_tolerance=determinant_tolerance)
            output[key] = values
            reports[key] = report.to_dict()
        return {
            "inserted_node_values": output,
            "inserted_element_values": {},
            "inserted_element_node_values": {},
            "nodal_interpolation_reports": reports,
        }

    return provider
