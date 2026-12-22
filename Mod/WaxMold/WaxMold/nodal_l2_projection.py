"""Consistent L2 projection of continuous P1 NodeData onto linear tetra meshes.

Exact element integration is performed over convex intersections between
source and target tetrahedra. Target cells may cross source-element interiors;
intersection geometry is decomposed into tetrahedra for exact P1-product quadrature.
Boundary/retained target nodes are Dirichlet-constrained to source interpolation.
"""
from dataclasses import dataclass
import math

from .linear_nodal_remap import tetrahedron_barycentric_coordinates
from .conservative_tetra_remap import tetrahedron_volume, tetrahedron_intersection_volume
from .tetrahedron_intersection import (tetrahedron_intersection_tetrahedra,
                                       find_positive_volume_overlap_pairs)


def _sub(a, b):
    return tuple(a[i] - b[i] for i in range(3))


def _dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b))


def _det(a, b, c):
    return _dot(a, (b[1]*c[2]-b[2]*c[1],
                     b[2]*c[0]-b[0]*c[2],
                     b[0]*c[1]-b[1]*c[0]))


def _solve_cg(matrix, rhs, tolerance, maximum_iterations):
    """Jacobi-preconditioned conjugate gradient on sparse row dictionaries."""
    n = len(rhs)
    if n == 0:
        return [], 0.0, 0
    diagonal = [matrix[i].get(i, 0.0) for i in range(n)]
    if any(not math.isfinite(v) or v <= 0 for v in diagonal):
        raise ValueError("L2 mass matrix has a non-positive diagonal.")
    x = [0.0] * n
    r = list(rhs)
    z = [r[i] / diagonal[i] for i in range(n)]
    p = list(z)
    rz = _dot(r, z)
    rhs_norm = math.sqrt(_dot(rhs, rhs))
    threshold = tolerance * rhs_norm
    residual = math.sqrt(_dot(r, r))
    if residual <= threshold:
        return x, residual, 0
    for iteration in range(1, maximum_iterations + 1):
        ap = [math.fsum(value * p[j] for j, value in row.items())
              for row in matrix]
        denominator = _dot(p, ap)
        if not math.isfinite(denominator) or denominator <= 0:
            raise ValueError("L2 mass matrix is not numerically positive definite.")
        alpha = rz / denominator
        x = [x[i] + alpha * p[i] for i in range(n)]
        r = [r[i] - alpha * ap[i] for i in range(n)]
        residual = math.sqrt(_dot(r, r))
        if residual <= threshold:
            return x, residual, iteration
        z = [r[i] / diagonal[i] for i in range(n)]
        next_rz = _dot(r, z)
        beta = next_rz / rz
        p = [z[i] + beta * p[i] for i in range(n)]
        rz = next_rz
    raise ValueError("L2 projection CG solver did not converge; residual={}.".format(residual))


@dataclass(frozen=True)
class NodalL2ProjectionReport:
    source_element_count: int
    target_element_count: int
    projected_node_count: int
    constrained_node_count: int
    component_count: int
    maximum_intersection_volume_relative_error: float
    intersection_pair_count: int
    relative_linear_residual: float
    iteration_count: int
    relative_l2_error_by_component: tuple
    maximum_nodal_projection_error: float
    maximum_constrained_boundary_error: float
    source_component_minimum: tuple
    source_component_maximum: tuple
    target_component_minimum: tuple
    target_component_maximum: tuple
    overshoot_node_count: int
    warnings: tuple
    status: str

    def to_dict(self):
        return {
            "source_element_count": self.source_element_count,
            "target_element_count": self.target_element_count,
            "projected_node_count": self.projected_node_count,
            "constrained_node_count": self.constrained_node_count,
            "component_count": self.component_count,
            "maximum_intersection_volume_relative_error": self.maximum_intersection_volume_relative_error,
            "intersection_pair_count": self.intersection_pair_count,
            "relative_linear_residual": self.relative_linear_residual,
            "iteration_count": self.iteration_count,
            "relative_l2_error_by_component": list(self.relative_l2_error_by_component),
            "maximum_nodal_projection_error": self.maximum_nodal_projection_error,
            "maximum_constrained_boundary_error": self.maximum_constrained_boundary_error,
            "source_component_minimum": list(self.source_component_minimum),
            "source_component_maximum": list(self.source_component_maximum),
            "target_component_minimum": list(self.target_component_minimum),
            "target_component_maximum": list(self.target_component_maximum),
            "overshoot_node_count": self.overshoot_node_count,
            "warnings": list(self.warnings),
            "status": self.status,
            "evidence_level": "consistent_l2_projection_exact_on_linear_tetrahedron_intersection_subdomains",
        }


def project_nodal_l2(dataset, target_node_tags, source_nodes, source_elements,
                     target_nodes, target_elements, constrained_node_tags=(),
                     containment_tolerance=1e-10, value_tolerance=1e-10,
                     determinant_tolerance=1e-14, solver_tolerance=1e-11,
                     coverage_relative_tolerance=1e-8, coverage_absolute_tolerance=0.0,
                     intersection_volume_relative_tolerance=1e-8,
                     intersection_volume_absolute_tolerance=0.0,
                     maximum_iterations=10000):
    """Project a continuous source P1 field onto target P1 nodes by consistent L2.

    The four-point symmetric tetrahedral quadrature exactly integrates N_i*u
    on each tetrahedralized convex source/target intersection.
    """
    if getattr(dataset, "section", None) != "NodeData":
        raise ValueError("L2 projection requires a NodeData dataset.")
    for name, mapping in (("source_nodes", source_nodes), ("source_elements", source_elements),
                          ("target_nodes", target_nodes), ("target_elements", target_elements)):
        if not isinstance(mapping, dict):
            raise TypeError(name + " must be a dictionary.")
    tolerances = (containment_tolerance, value_tolerance, determinant_tolerance, solver_tolerance,
                  coverage_relative_tolerance, coverage_absolute_tolerance,
                  intersection_volume_relative_tolerance, intersection_volume_absolute_tolerance)
    tolerances = tuple(float(v) for v in tolerances)
    if any(not math.isfinite(v) or v < 0 for v in tolerances) or solver_tolerance == 0:
        raise ValueError("Projection tolerances must be finite and non-negative; solver tolerance must be positive.")
    (containment_tolerance, value_tolerance, determinant_tolerance, solver_tolerance,
     coverage_relative_tolerance, coverage_absolute_tolerance,
     intersection_volume_relative_tolerance, intersection_volume_absolute_tolerance) = tolerances
    max_iter = int(maximum_iterations)
    if max_iter <= 0:
        raise ValueError("maximum_iterations must be positive.")
    selected = tuple(sorted(set(int(tag) for tag in target_node_tags)))
    cells = tuple(sorted((int(tag), tuple(int(n) for n in cell))
                         for tag, cell in target_elements.items()))
    if not selected or not cells or any(len(cell) != 4 for _, cell in cells):
        raise ValueError("L2 projection requires selected nodes and linear four-node target tetrahedra.")
    if any(tag not in target_nodes for tag in selected):
        raise ValueError("A projected target node has no coordinates.")
    all_target_nodes = set(n for _, cell in cells for n in cell)
    if not set(selected).issubset(all_target_nodes):
        raise ValueError("Projected nodes must belong to the target element region.")
    constrained = set(int(tag) for tag in constrained_node_tags)
    if not constrained.issubset(all_target_nodes) or constrained.intersection(selected):
        raise ValueError("Constrained nodes must be target-region nodes and cannot be projected nodes.")
    if not all_target_nodes.issubset(target_nodes):
        raise ValueError("Target element references missing coordinates.")

    source_cells = []
    for tag, raw in sorted(source_elements.items()):
        cell = tuple(int(n) for n in raw)
        if len(cell) != 4:
            raise NotImplementedError("L2 projection currently supports linear source tetrahedra only.")
        if any(n not in source_nodes or n not in dataset.values for n in cell):
            raise ValueError("Source NodeData or coordinates are incomplete.")
        points = tuple(tuple(float(v) for v in source_nodes[n]) for n in cell)
        tetrahedron_volume(points)
        vectors = tuple(tuple(float(v) for v in dataset.values[n]) for n in cell)
        if any(len(v) != dataset.component_count or not all(math.isfinite(x) for x in v)
               for v in vectors):
            raise ValueError("Source NodeData contains invalid component vectors.")
        source_cells.append((tag, cell, points, vectors))
    if not source_cells:
        raise ValueError("No source tetrahedra supplied.")

    source_geometry = {tag: points for tag, _, points, _ in source_cells}
    if find_positive_volume_overlap_pairs(source_geometry):
        raise ValueError("Source repair region contains positive-volume overlapping tetrahedra.")
    target_geometry = {}
    for tag, cell in cells:
        points = tuple(tuple(float(v) for v in target_nodes[n]) for n in cell)
        tetrahedron_volume(points)
        target_geometry[tag] = points
    if find_positive_volume_overlap_pairs(target_geometry):
        raise ValueError("Target repair region contains positive-volume overlapping tetrahedra.")
    def locate(point):
        candidates = []
        for tag, cell, points, vectors in source_cells:
            weights = tetrahedron_barycentric_coordinates(
                point, points, determinant_tolerance=determinant_tolerance)
            violation = max(0.0, -min(weights), max(weights) - 1.0)
            if violation <= containment_tolerance:
                value = tuple(math.fsum(weights[k] * vectors[k][c] for k in range(4))
                              for c in range(dataset.component_count))
                candidates.append((tag, weights, vectors, value, violation))
        if not candidates:
            raise ValueError("Target geometry is outside source NodeData coverage.")
        reference = candidates[0][3]
        for item in candidates[1:]:
            if max(abs(a-b) for a, b in zip(reference, item[3])) > value_tolerance:
                raise ValueError("Source NodeData is discontinuous at a target interface.")
        return candidates

    # Build exact convex overlap sub-tetrahedra and audit target-cell coverage.
    cell_intersections = {}
    source_covered = {item[0]: 0.0 for item in source_cells}
    maximum_intersection_relative_error = 0.0
    intersection_pair_count = 0
    for tag, cell in cells:
        target_points = tuple(tuple(float(v) for v in target_nodes[n]) for n in cell)
        target_volume = tetrahedron_volume(target_points)
        intersections = []
        covered = 0.0
        for source_tag, source_cell, source_points, source_values in source_cells:
            pieces = tetrahedron_intersection_tetrahedra(
                target_points, source_points, tolerance=0.0,
                determinant_tolerance=determinant_tolerance)
            if not pieces:
                continue
            piece_volume = math.fsum(tetrahedron_volume(piece) for piece in pieces)
            if piece_volume <= 0:
                continue
            # Independent scalar-volume cross-check in a local coordinate frame.
            local_origin = target_points[0]
            local_target = tuple(tuple(point[i] - local_origin[i] for i in range(3)) for point in target_points)
            local_source = tuple(tuple(point[i] - local_origin[i] for i in range(3)) for point in source_points)
            scalar_volume = tetrahedron_intersection_volume(local_target, local_source)
            absolute_error = abs(piece_volume - scalar_volume)
            relative_error = absolute_error / max(piece_volume, scalar_volume, 1e-300)
            maximum_intersection_relative_error = max(maximum_intersection_relative_error, relative_error)
            intersection_pair_count += 1
            if absolute_error > intersection_volume_absolute_tolerance + intersection_volume_relative_tolerance * max(piece_volume, scalar_volume):
                raise ValueError("Intersection decomposition volume audit failed for source {} and target {} (relative error {}).".format(source_tag, tag, relative_error))
            intersections.append((source_tag, source_points, source_values, pieces))
            covered += piece_volume
            source_covered[source_tag] += piece_volume
        if abs(covered - target_volume) > coverage_absolute_tolerance + coverage_relative_tolerance * target_volume:
            raise ValueError("Source mesh does not fully cover target tetrahedron {}.".format(tag))
        cell_intersections[tag] = intersections
    for source_tag, _, _, _ in source_cells:
        source_volume = tetrahedron_volume(next(item[2] for item in source_cells if item[0] == source_tag))
        if abs(source_covered[source_tag] - source_volume) > coverage_absolute_tolerance + coverage_relative_tolerance * source_volume:
            raise ValueError("Target mesh does not fully cover source tetrahedron {}.".format(source_tag))

    constrained.update(all_target_nodes - set(selected))
    output = {}
    for node in sorted(constrained):
        candidates = locate(tuple(float(v) for v in target_nodes[node]))
        output[node] = candidates[0][3]

    free_nodes = tuple(sorted(set(selected)))
    index = {tag: i for i, tag in enumerate(free_nodes)}
    matrix = [dict() for _ in free_nodes]
    rhs = [[0.0] * dataset.component_count for _ in free_nodes]
    # Four-point degree-two exact tetrahedron rule: a=0.5854101966249685,
    # b=0.1381966011250105; each normalized weight is 1/4.
    a, b = 0.5854101966249685, 0.1381966011250105
    quadrature = ((a,b,b,b),(b,a,b,b),(b,b,a,b),(b,b,b,a))
    for tag, cell in cells:
        points = tuple(tuple(float(v) for v in target_nodes[n]) for n in cell)
        volume = tetrahedron_volume(points)
        local_mass = [[volume * (2.0 if i == j else 1.0) / 20.0
                       for j in range(4)] for i in range(4)]
        for source_tag, source_points, source_values, pieces in cell_intersections[tag]:
            for piece in pieces:
                piece_volume = tetrahedron_volume(piece)
                for q in quadrature:
                    xyz = tuple(math.fsum(q[k] * piece[k][axis] for k in range(4))
                                for axis in range(3))
                    target_weights = tetrahedron_barycentric_coordinates(
                        xyz, points, determinant_tolerance=determinant_tolerance)
                    source_weights = tetrahedron_barycentric_coordinates(
                        xyz, source_points, determinant_tolerance=determinant_tolerance)
                    field = tuple(math.fsum(source_weights[k] * source_values[k][component]
                                            for k in range(4))
                                  for component in range(dataset.component_count))
                    for i, node_i in enumerate(cell):
                        if node_i in index:
                            row = index[node_i]
                            for component in range(dataset.component_count):
                                rhs[row][component] += piece_volume * 0.25 * target_weights[i] * field[component]
        for i, node_i in enumerate(cell):
            if node_i not in index:
                continue
            row = index[node_i]
            for j, node_j in enumerate(cell):
                if node_j in index:
                    col = index[node_j]
                    matrix[row][col] = matrix[row].get(col, 0.0) + local_mass[i][j]
                else:
                    for c in range(dataset.component_count):
                        rhs[row][c] -= local_mass[i][j] * output[node_j][c]

    projected = {}
    max_residual = 0.0
    max_iterations = 0
    for component in range(dataset.component_count):
        solution, residual, iterations = _solve_cg(
            matrix, [row[component] for row in rhs], solver_tolerance, max_iter)
        rhs_norm = math.sqrt(math.fsum(row[component] ** 2 for row in rhs))
        max_residual = max(max_residual, residual / rhs_norm if rhs_norm > 0 else residual)
        max_iterations = max(max_iterations, iterations)
        for node, value in zip(free_nodes, solution):
            projected.setdefault(node, [0.0] * dataset.component_count)[component] = value
    result = {tag: tuple(values) for tag, values in projected.items()}
    target_field = dict(output)
    target_field.update(result)

    # A posteriori transfer error: integrate |u_target - u_source|^2 and
    # |u_source|^2 over the same source/target intersection partition.
    # Both fields are P1 on each intersection piece, so the degree-two
    # symmetric tetra rule is exact for these quadratic integrands.
    error_terms = [[] for _ in range(dataset.component_count)]
    source_norm_terms = [[] for _ in range(dataset.component_count)]
    for tag, cell in cells:
        target_points = tuple(tuple(float(v) for v in target_nodes[n]) for n in cell)
        for source_tag, source_points, source_values, pieces in cell_intersections[tag]:
            for piece in pieces:
                piece_volume = tetrahedron_volume(piece)
                for q in quadrature:
                    xyz = tuple(math.fsum(q[k] * piece[k][axis] for k in range(4))
                                for axis in range(3))
                    tw = tetrahedron_barycentric_coordinates(
                        xyz, target_points, determinant_tolerance=determinant_tolerance)
                    sw = tetrahedron_barycentric_coordinates(
                        xyz, source_points, determinant_tolerance=determinant_tolerance)
                    source_value = tuple(math.fsum(sw[k] * source_values[k][c] for k in range(4))
                                         for c in range(dataset.component_count))
                    target_value = tuple(math.fsum(tw[k] * target_field[cell[k]][c] for k in range(4))
                                         for c in range(dataset.component_count))
                    for c in range(dataset.component_count):
                        error_terms[c].append(piece_volume * 0.25 *
                                               (target_value[c] - source_value[c]) ** 2)
                        source_norm_terms[c].append(piece_volume * 0.25 * source_value[c] ** 2)

    relative_l2 = []
    for c in range(dataset.component_count):
        error_norm = math.fsum(error_terms[c])
        source_norm = math.fsum(source_norm_terms[c])
        relative_l2.append(math.sqrt(error_norm / source_norm) if source_norm > 0
                           else (0.0 if error_norm == 0 else math.inf))

    maximum_nodal_error = 0.0
    maximum_boundary_error = 0.0
    for node in sorted(all_target_nodes):
        source_value = locate(tuple(float(v) for v in target_nodes[node]))[0][3]
        target_value = target_field[node]
        maximum_nodal_error = max(
            maximum_nodal_error,
            max(abs(a - b) for a, b in zip(target_value, source_value)))
        if node in constrained and node in dataset.values:
            boundary_error = max(abs(a - b) for a, b in zip(target_value, dataset.values[node]))
            maximum_boundary_error = max(maximum_boundary_error, boundary_error)
            if boundary_error > value_tolerance:
                raise ValueError("Constrained repair-boundary field continuity audit failed at node {}.".format(node))

    source_min = tuple(min(dataset.values[n][c] for _, cell, _, _ in source_cells for n in cell)
                       for c in range(dataset.component_count))
    source_max = tuple(max(dataset.values[n][c] for _, cell, _, _ in source_cells for n in cell)
                       for c in range(dataset.component_count))
    target_min = tuple(min(target_field[n][c] for n in all_target_nodes)
                       for c in range(dataset.component_count))
    target_max = tuple(max(target_field[n][c] for n in all_target_nodes)
                       for c in range(dataset.component_count))
    overshoot_nodes = set()
    for node in all_target_nodes:
        if any(target_field[node][c] < source_min[c] - value_tolerance or
               target_field[node][c] > source_max[c] + value_tolerance
               for c in range(dataset.component_count)):
            overshoot_nodes.add(node)
    warnings = []
    if overshoot_nodes:
        warnings.append("Projected nodal values exceed the global source nodal range; values were not clamped.")
    if any(not math.isfinite(value) for value in relative_l2):
        raise ValueError("L2 transfer error estimator is non-finite.")
    report = NodalL2ProjectionReport(
        len(source_cells), len(cells), len(result), len(constrained),
        dataset.component_count, maximum_intersection_relative_error,
        intersection_pair_count, max_residual, max_iterations,
        tuple(relative_l2), maximum_nodal_error, maximum_boundary_error,
        source_min, source_max, target_min, target_max, len(overshoot_nodes),
        tuple(warnings), "consistent_l2_projection_completed")
    return result, report


def make_nodal_l2_projection_provider(dataset_keys, **projection_options):
    keys = tuple(dataset_keys)
    if not keys or len(set(keys)) != len(keys) or any(not isinstance(k, str) or not k for k in keys):
        raise ValueError("Unique non-empty NodeData dataset keys are required.")
    def provider(**kwargs):
        datasets = tuple(kwargs.get("datasets", ()))
        by_key = {item.dataset_key: item for item in datasets}
        if len(by_key) != len(datasets) or set(by_key) != set(keys):
            raise ValueError("L2 provider requires exact dataset-key coverage.")
        values, reports = {}, {}
        for key in keys:
            projected, report = project_nodal_l2(
                by_key[key], kwargs["inserted_node_tags"], kwargs["source_nodes"],
                kwargs["source_elements"], kwargs["merged_nodes"],
                kwargs["merged_elements"], constrained_node_tags=kwargs["retained_node_tags"],
                **projection_options)
            values[key] = projected
            reports[key] = report.to_dict()
        return {
            "inserted_node_values": values, "inserted_element_values": {},
            "inserted_element_node_values": {}, "nodal_l2_projection_reports": reports,
        }
    return provider
