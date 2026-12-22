"""Residual-based spatial screening for P1 tetrahedral heat conduction.

The indicator uses jumps in normal conductive heat flux across interior faces.
It is an estimator for the represented discrete field under piecewise-constant,
isotropic conductivity; it is not a certified bound on continuum error.
"""
from collections import defaultdict
from dataclasses import dataclass
import math

from .units import Quantity


_LENGTH_TO_M = {"m": 1.0, "cm": 1e-2, "mm": 1e-3, "um": 1e-6, "in": 0.0254}


def _dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _det(a, b, c):
    return _dot(a, _cross(b, c))


def _tetra_volume(nodes, cell):
    p = [nodes[n] for n in cell]
    a = tuple(p[1][i]-p[0][i] for i in range(3))
    b = tuple(p[2][i]-p[0][i] for i in range(3))
    c = tuple(p[3][i]-p[0][i] for i in range(3))
    return abs(_det(a, b, c)) / 6.0


def _gradient(points, values):
    a = tuple(points[1][i]-points[0][i] for i in range(3))
    b = tuple(points[2][i]-points[0][i] for i in range(3))
    c = tuple(points[3][i]-points[0][i] for i in range(3))
    det = _det(a, b, c)
    edge_scale = max(math.sqrt(_dot(edge, edge)) for edge in (a, b, c))
    if (not math.isfinite(det) or not math.isfinite(edge_scale)
            or edge_scale == 0.0 or abs(det) <= 1e-14 * edge_scale**3):
        raise ValueError("Spatial estimator encountered a degenerate or numerically singular tetrahedron.")
    # Solve J^T grad(T) = [T1-T0, T2-T0, T3-T0].
    m = ((a[0], a[1], a[2]), (b[0], b[1], b[2]), (c[0], c[1], c[2]))
    inv = (
        ((m[1][1]*m[2][2]-m[1][2]*m[2][1])/det, (m[0][2]*m[2][1]-m[0][1]*m[2][2])/det, (m[0][1]*m[1][2]-m[0][2]*m[1][1])/det),
        ((m[1][2]*m[2][0]-m[1][0]*m[2][2])/det, (m[0][0]*m[2][2]-m[0][2]*m[2][0])/det, (m[0][2]*m[1][0]-m[0][0]*m[1][2])/det),
        ((m[1][0]*m[2][1]-m[1][1]*m[2][0])/det, (m[0][1]*m[2][0]-m[0][0]*m[2][1])/det, (m[0][0]*m[1][1]-m[0][1]*m[1][0])/det),
    )
    delta = (values[1]-values[0], values[2]-values[0], values[3]-values[0])
    return tuple(_dot(row, delta) for row in inv)


@dataclass(frozen=True)
class ThermalSpatialErrorReport:
    element_indicators: dict
    marked_element_tags: tuple
    total_estimator: float
    face_count: int
    interior_face_count: int
    boundary_face_count: int
    marking_fraction: float
    status: str
    warnings: tuple

    def to_dict(self):
        return {
            "element_indicators": dict(self.element_indicators),
            "marked_element_tags": list(self.marked_element_tags),
            "total_estimator": self.total_estimator,
            "face_count": self.face_count,
            "interior_face_count": self.interior_face_count,
            "boundary_face_count": self.boundary_face_count,
            "marking_fraction": self.marking_fraction,
            "status": self.status,
            "warnings": list(self.warnings),
            "evidence_level": "residual_based_spatial_screening_not_certified_error_bound",
        }


def estimate_thermal_spatial_error(coordinates, tetrahedra, temperatures,
                                   element_conductivity, coordinate_unit,
                                   marking_fraction=0.5,
                                   include_adiabatic_boundary_residual=True):
    """Compute flux-jump indicators and Dörfler-mark elements.

    Conductivity is scalar W/(m K) per tetrahedron. Temperature values are K.
    Element indicator squared accumulates h_F * A_F * jump(q.n)^2 / k_face,
    with half of each interior-face contribution assigned to each owner.
    """
    if coordinate_unit not in _LENGTH_TO_M:
        raise ValueError("Unsupported coordinate unit.")
    fraction = float(marking_fraction)
    if not math.isfinite(fraction) or not 0.0 < fraction <= 1.0:
        raise ValueError("marking_fraction must be in (0, 1].")
    def normalize_tag_map(mapping, label):
        if not hasattr(mapping, "items"):
            raise TypeError("{} must be a tag-to-value mapping.".format(label))
        result = {}
        for raw_tag, value in mapping.items():
            if isinstance(raw_tag, bool):
                raise ValueError("{} tags must be positive integers.".format(label))
            try:
                tag = int(raw_tag)
            except (TypeError, ValueError, OverflowError):
                raise ValueError("{} tags must be positive integers.".format(label))
            if tag <= 0 or str(tag) != str(raw_tag).strip():
                raise ValueError("{} tags must be canonical positive integers.".format(label))
            if tag in result:
                raise ValueError("{} contains duplicate tags after normalization.".format(label))
            result[tag] = value
        return result

    raw_nodes = normalize_tag_map(coordinates, "Coordinate")
    raw_cells = normalize_tag_map(tetrahedra, "Tetrahedron")
    raw_temperatures = normalize_tag_map(temperatures, "Temperature")
    raw_conductivity = normalize_tag_map(element_conductivity, "Conductivity")
    if not raw_cells or set(raw_temperatures) != set(raw_nodes) or set(raw_conductivity) != set(raw_cells):
        raise ValueError("Coordinates, nodal temperatures, cells and conductivity maps must have exact coverage.")
    nodes = {}
    for tag, xyz in raw_nodes.items():
        try:
            point = tuple(float(x) * _LENGTH_TO_M[coordinate_unit] for x in xyz)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("Each coordinate must contain three finite numeric values.")
        if len(point) != 3 or not all(math.isfinite(x) for x in point):
            raise ValueError("Each coordinate must contain three finite numeric values.")
        nodes[tag] = point
    cells = {}
    for tag, cell in raw_cells.items():
        try:
            if any(isinstance(n, bool) for n in cell):
                raise ValueError()
            normalized = tuple(int(n) for n in cell)
            if any(str(n) != str(raw).strip() or n <= 0
                   for n, raw in zip(normalized, cell)):
                raise ValueError()
        except (TypeError, ValueError, OverflowError):
            raise ValueError("Each tetrahedron must reference four positive integer node tags.")
        if len(normalized) != 4 or len(set(normalized)) != 4:
            raise ValueError("Only valid 4-node tetrahedra are supported.")
        cells[tag] = normalized
    temp = {tag: float(value) for tag, value in raw_temperatures.items()}
    conductivity = {tag: float(value) for tag, value in raw_conductivity.items()}
    used_nodes = {node for cell in cells.values() for node in cell}
    if used_nodes != set(nodes):
        raise ValueError("Coordinate map contains unused nodes or tetrahedra reference missing nodes.")
    canonical_cells = [tuple(sorted(cell)) for cell in cells.values()]
    if len(set(canonical_cells)) != len(canonical_cells):
        raise ValueError("Duplicate tetrahedral cell connectivity detected.")
    if any(not math.isfinite(v) or v <= 0.0 for v in conductivity.values()):
        raise ValueError("Element conductivity must be finite and positive in W/(m K).")
    if any(not math.isfinite(v) or v <= 0.0 for v in temp.values()):
        raise ValueError("Nodal absolute temperatures must be finite and positive.")
    face_owners = defaultdict(list)
    gradients = {}
    fluxes = {}
    for tag, cell in cells.items():
        if len(cell) != 4 or len(set(cell)) != 4 or any(n not in nodes for n in cell):
            raise ValueError("Only valid 4-node tetrahedra are supported.")
        points = [nodes[n] for n in cell]
        grad = _gradient(points, [temp[n] for n in cell])
        gradients[tag] = grad
        fluxes[tag] = tuple(-conductivity[tag]*v for v in grad)
        for face in ((cell[1],cell[2],cell[3]),(cell[0],cell[3],cell[2]),
                     (cell[0],cell[1],cell[3]),(cell[0],cell[2],cell[1])):
            face_owners[tuple(sorted(face))].append(tag)
    if any(len(owners) > 2 for owners in face_owners.values()):
        raise ValueError("Non-manifold tetrahedral face detected.")
    contributions = {tag: 0.0 for tag in cells}
    interior_count = boundary_count = 0
    for face, owners in face_owners.items():
        p = [nodes[n] for n in face]
        cross = _cross(tuple(p[1][i]-p[0][i] for i in range(3)),
                       tuple(p[2][i]-p[0][i] for i in range(3)))
        twice_area = math.sqrt(_dot(cross, cross))
        area = 0.5*twice_area
        face_edge_scale = max(math.sqrt(_dot(
            tuple(p[i][j]-p[k][j] for j in range(3)),
            tuple(p[i][j]-p[k][j] for j in range(3))))
            for i, k in ((0, 1), (1, 2), (2, 0)))
        if (not math.isfinite(area) or face_edge_scale == 0.0
                or area <= 1e-14 * face_edge_scale**2):
            raise ValueError("Degenerate or numerically singular tetrahedral face encountered.")
        if len(owners) == 2:
            interior_count += 1
            a, b = owners
            # Face normal is arbitrary; the jump magnitude is orientation independent.
            normal = tuple(v/twice_area for v in cross)
            jump = _dot(tuple(fluxes[a][i]-fluxes[b][i] for i in range(3)), normal)
            h_face = 2.0*min(_tetra_volume(nodes, cells[a]),
                                 _tetra_volume(nodes, cells[b])) / area
            k_face = 2.0*conductivity[a]*conductivity[b]/(conductivity[a]+conductivity[b])
            contribution = h_face*area*jump*jump/k_face
            contributions[a] += 0.5*contribution
            contributions[b] += 0.5*contribution
        else:
            boundary_count += 1
            if include_adiabatic_boundary_residual:
                owner = owners[0]
                # Boundary normal points outward from the owning tetrahedron.
                cell = cells[owner]
                opposite = next(n for n in cell if n not in face)
                centroid_face = tuple(math.fsum(nodes[n][i] for n in face)/3.0 for i in range(3))
                inward = tuple(nodes[opposite][i]-centroid_face[i] for i in range(3))
                normal = tuple(v/twice_area for v in cross)
                if _dot(normal, inward) > 0.0:
                    normal = tuple(-v for v in normal)
                normal_flux = _dot(fluxes[owner], normal)
                volume = _tetra_volume(nodes, cell)
                h_face = 3.0*volume/area
                contribution = h_face*area*normal_flux*normal_flux/conductivity[owner]
                contributions[owner] += contribution
    indicators = {tag: math.sqrt(max(0.0, value)) for tag, value in contributions.items()}
    total_sq = math.fsum(contributions.values())
    total = math.sqrt(max(0.0, total_sq))
    ranked = sorted(indicators, key=lambda tag: (-contributions[tag], tag))
    target = fraction*total_sq
    selected = []
    accumulated = 0.0
    for tag in ranked:
        if accumulated >= target and selected:
            break
        selected.append(tag)
        accumulated += contributions[tag]
    if total_sq == 0.0:
        selected = []
    warnings = []
    if include_adiabatic_boundary_residual:
        warnings.append("All external faces are screened as zero-flux boundaries; pass false when prescribed boundary fluxes are present.")
    warnings.append("This P1 flux-jump indicator omits source-term residuals, nonlinear linearization error, and exact boundary residuals for convection, radiation and prescribed flux.")
    return ThermalSpatialErrorReport(indicators, tuple(selected), total,
        len(face_owners), interior_count, boundary_count, fraction,
        "screening_estimate", tuple(warnings))



def estimate_thermal_spatial_error_from_solver(solver, solver_result,
                                               marking_fraction=0.5,
                                               include_adiabatic_boundary_residual=False):
    """Adapt a completed TransientThermalSolver result to the spatial estimator.

    Conductivity is evaluated per element at the arithmetic mean of its four
    final nodal temperatures. This is an explicit piecewise-constant
    conductivity approximation for the estimator, not a new thermal solve.
    Boundary residual screening is disabled by default because fixed-
    temperature, flux, convection, radiation and contact faces need their own
    residual formulations.
    """
    required_solver = ("coordinates", "tetrahedra", "coordinate_unit",
                       "element_materials", "boundaries", "contact_interfaces")
    if any(not hasattr(solver, name) for name in required_solver):
        raise TypeError("solver does not expose the required TransientThermalSolver interface.")
    if not isinstance(solver_result, dict) or "final_temperatures_K" not in solver_result:
        raise TypeError("solver_result must contain final_temperatures_K.")
    if include_adiabatic_boundary_residual:
        non_adiabatic = [
            condition for _, _, condition in solver.boundaries
            if getattr(getattr(condition, "kind", None), "value", None) != "adiabatic"
        ]
        if non_adiabatic or solver.contact_interfaces:
            raise ValueError(
                "Adiabatic boundary residual screening is incompatible with non-adiabatic or contact interfaces."
            )
    temperatures = solver_result["final_temperatures_K"]
    if not isinstance(temperatures, dict):
        raise TypeError("final_temperatures_K must be a node-tag mapping.")
    if set(int(tag) for tag in temperatures) != set(solver.coordinates):
        raise ValueError("Final solver temperatures must cover every solver node exactly.")
    element_conductivity = {}
    for element_tag, cell in solver.tetrahedra.items():
        material = solver.element_materials.get(element_tag)
        if not isinstance(material, dict) or "conductivity_model" not in material:
            raise ValueError("Element {} has no assigned conductivity model.".format(element_tag))
        mean_temperature = math.fsum(float(temperatures[node]) for node in cell) / 4.0
        value = material["conductivity_model"].conductivity_at(
            Quantity(mean_temperature, "K"))
        if not isinstance(value, Quantity) or value.dimension != "thermal_conductivity":
            raise ValueError("Element conductivity model must return W/(m.K) Quantity values.")
        element_conductivity[element_tag] = value.to("W/(m.K)").base_value

    report = estimate_thermal_spatial_error(
        solver.coordinates, solver.tetrahedra, temperatures,
        element_conductivity, solver.coordinate_unit,
        marking_fraction=marking_fraction,
        include_adiabatic_boundary_residual=include_adiabatic_boundary_residual,
    )
    extra = [
        "Conductivity for each element was evaluated at the arithmetic mean of its final nodal temperatures.",
        "The estimator uses the final snapshot only; transient space-time error is not estimated.",
    ]
    if solver.contact_interfaces:
        extra.append("Duplicated-node thermal contact interfaces are not included in the face-jump estimator.")
    return ThermalSpatialErrorReport(
        report.element_indicators, report.marked_element_tags,
        report.total_estimator, report.face_count,
        report.interior_face_count, report.boundary_face_count,
        report.marking_fraction, report.status,
        tuple(report.warnings) + tuple(extra),
    )
