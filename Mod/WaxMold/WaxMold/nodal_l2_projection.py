"""Consistent L2 projection of continuous P1 NodeData onto linear tetra meshes.

Exact element integration is used when each target tetrahedron is wholly
contained in one source tetrahedron. Target cells crossing source-element
interiors are rejected rather than approximated with an unverified quadrature.
Boundary/retained target nodes are Dirichlet-constrained to source interpolation.
"""
from dataclasses import dataclass
import math

from .linear_nodal_remap import tetrahedron_barycentric_coordinates
from .conservative_tetra_remap import tetrahedron_volume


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
    threshold = tolerance * max(rhs_norm, 1.0)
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
    maximum_source_cell_ambiguity: float
    relative_linear_residual: float
    iteration_count: int
    status: str

    def to_dict(self):
        return {
            "source_element_count": self.source_element_count,
            "target_element_count": self.target_element_count,
            "projected_node_count": self.projected_node_count,
            "constrained_node_count": self.constrained_node_count,
            "component_count": self.component_count,
            "maximum_source_cell_ambiguity": self.maximum_source_cell_ambiguity,
            "relative_linear_residual": self.relative_linear_residual,
            "iteration_count": self.iteration_count,
            "status": self.status,
            "evidence_level": "consistent_l2_projection_exact_on_target_cells_contained_in_one_source_tetrahedron",
        }


def project_nodal_l2(dataset, target_node_tags, source_nodes, source_elements,
                     target_nodes, target_elements, constrained_node_tags=(),
                     containment_tolerance=1e-10, value_tolerance=1e-10,
                     determinant_tolerance=1e-14, solver_tolerance=1e-11,
                     maximum_iterations=10000):
    """Project a continuous source P1 field onto target P1 nodes by consistent L2.

    The four-point symmetric tetrahedral quadrature exactly integrates the
    quadratic products N_i*u when the target cell lies inside one source cell.
    Cells crossing source-cell boundaries are conservatively rejected.
    """
    if getattr(dataset, "section", None) != "NodeData":
        raise ValueError("L2 projection requires a NodeData dataset.")
    for name, mapping in (("source_nodes", source_nodes), ("source_elements", source_elements),
                          ("target_nodes", target_nodes), ("target_elements", target_elements)):
        if not isinstance(mapping, dict):
            raise TypeError(name + " must be a dictionary.")
    tolerances = (containment_tolerance, value_tolerance, determinant_tolerance, solver_tolerance)
    tolerances = tuple(float(v) for v in tolerances)
    if any(not math.isfinite(v) or v < 0 for v in tolerances) or solver_tolerance == 0:
        raise ValueError("Projection tolerances must be finite and non-negative; solver tolerance must be positive.")
    containment_tolerance, value_tolerance, determinant_tolerance, solver_tolerance = tolerances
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

    # Determine target-cell containment and constrain patch-boundary nodes.
    cell_sources = {}
    for tag, cell in cells:
        points = tuple(tuple(float(v) for v in target_nodes[n]) for n in cell)
        tetrahedron_volume(points)
        candidates_per_vertex = [locate(point) for point in points]
        common = set(item[0] for item in candidates_per_vertex[0])
        for candidates in candidates_per_vertex[1:]:
            common.intersection_update(item[0] for item in candidates)
        if len(common) != 1:
            raise NotImplementedError("Exact L2 quadrature currently requires each target tetrahedron to be contained in exactly one source tetrahedron.")
        cell_sources[tag] = next(iter(common))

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
        source_tag = cell_sources[tag]
        _, source_cell, source_points, source_values = next(
            item for item in source_cells if item[0] == source_tag)
        local_mass = [[volume * (2.0 if i == j else 1.0) / 20.0
                       for j in range(4)] for i in range(4)]
        for q in quadrature:
            xyz = tuple(math.fsum(q[k] * points[k][axis] for k in range(4))
                        for axis in range(3))
            source_weights = tetrahedron_barycentric_coordinates(
                xyz, source_points, determinant_tolerance=determinant_tolerance)
            field = tuple(math.fsum(source_weights[k] * source_values[k][c] for k in range(4))
                          for c in range(dataset.component_count))
            for i, node_i in enumerate(cell):
                if node_i in index:
                    row = index[node_i]
                    for c in range(dataset.component_count):
                        rhs[row][c] += volume * 0.25 * q[i] * field[c]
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
        max_residual = max(max_residual, residual / max(rhs_norm, 1.0))
        max_iterations = max(max_iterations, iterations)
        for node, value in zip(free_nodes, solution):
            projected.setdefault(node, [0.0] * dataset.component_count)[component] = value
    result = {tag: tuple(values) for tag, values in projected.items()}
    report = NodalL2ProjectionReport(
        len(source_cells), len(cells), len(result), len(constrained),
        dataset.component_count, 0.0, max_residual, max_iterations,
        "consistent_l2_projection_completed")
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
