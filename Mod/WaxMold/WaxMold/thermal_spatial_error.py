"""Residual-based spatial screening for P1 tetrahedral heat conduction.

The indicator uses jumps in normal conductive heat flux across interior faces.
It is an estimator for the represented discrete field under piecewise-constant,
isotropic conductivity; it is not a certified bound on continuum error.
"""
from collections import defaultdict
from dataclasses import dataclass
import math


_LENGTH_TO_M = {"m": 1.0, "cm": 1e-2, "mm": 1e-3, "um": 1e-6, "in": 0.0254}


def _dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _det(a, b, c):
    return _dot(a, _cross(b, c))


def _gradient(points, values):
    a = tuple(points[1][i]-points[0][i] for i in range(3))
    b = tuple(points[2][i]-points[0][i] for i in range(3))
    c = tuple(points[3][i]-points[0][i] for i in range(3))
    det = _det(a, b, c)
    if not math.isfinite(det) or abs(det) <= 1e-30:
        raise ValueError("Spatial estimator encountered a degenerate tetrahedron.")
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
    nodes = {int(tag): tuple(float(x)*_LENGTH_TO_M[coordinate_unit] for x in xyz)
             for tag, xyz in coordinates.items()}
    cells = {int(tag): tuple(int(n) for n in cell) for tag, cell in tetrahedra.items()}
    if not cells or set(temperatures) != set(nodes) or set(element_conductivity) != set(cells):
        raise ValueError("Coordinates, nodal temperatures, cells and conductivity maps must have exact coverage.")
    temp = {int(k): float(v) for k, v in temperatures.items()}
    conductivity = {int(k): float(v) for k, v in element_conductivity.items()}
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
        if area <= 1e-24:
            raise ValueError("Degenerate tetrahedral face encountered.")
        if len(owners) == 2:
            interior_count += 1
            a, b = owners
            # Face normal is arbitrary; the jump magnitude is orientation independent.
            normal = tuple(v/twice_area for v in cross)
            jump = _dot(tuple(fluxes[a][i]-fluxes[b][i] for i in range(3)), normal)
            h_face = 2.0*min(
                abs(_det(tuple(nodes[cells[a][j]][i]-nodes[cells[a][0]][i] for i in range(3)),
                         tuple(nodes[cells[a][2]][i]-nodes[cells[a][0]][i] for i in range(3)),
                         tuple(nodes[cells[a][3]][i]-nodes[cells[a][0]][i] for i in range(3))))/6.0,
                abs(_det(tuple(nodes[cells[b][j]][i]-nodes[cells[b][0]][i] for i in range(3)),
                         tuple(nodes[cells[b][2]][i]-nodes[cells[b][0]][i] for i in range(3)),
                         tuple(nodes[cells[b][3]][i]-nodes[cells[b][0]][i] for i in range(3))))/6.0
            ) / area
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
                volume = abs(_det(
                    tuple(nodes[cell[1]][i]-nodes[cell[0]][i] for i in range(3)),
                    tuple(nodes[cell[2]][i]-nodes[cell[0]][i] for i in range(3)),
                    tuple(nodes[cell[3]][i]-nodes[cell[0]][i] for i in range(3))) / 6.0)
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
