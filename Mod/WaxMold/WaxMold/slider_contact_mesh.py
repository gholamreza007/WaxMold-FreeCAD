"""Mesh-derived discrete support-contact nodes for flexible-joint screening.

This module is pure Python. It converts a triangulated planar CAD contact face
into one lumped compression spring per triangle, located at its area centroid.
It does not solve continuous surface contact or recover local pressure peaks.
"""
import math


def _vec3(value, name):
    if len(value) != 3:
        raise ValueError("{} must be a 3D coordinate.".format(name))
    result = tuple(float(x) for x in value)
    if not all(math.isfinite(x) for x in result):
        raise ValueError("{} must contain finite coordinates.".format(name))
    return result


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _sub(a, b):
    return tuple(x-y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1],
            a[2]*b[0]-a[0]*b[2],
            a[0]*b[1]-a[1]*b[0])


def _norm(a):
    return math.sqrt(_dot(a, a))


def build_contact_springs_from_triangles(
        vertices_world_mm, triangles, origin_world_mm, axis_u, axis_v, normal,
        plate_length_x_mm, plate_length_y_mm, coplanarity_tolerance_mm=0.05,
        minimum_triangle_area_mm2=1e-8):
    """Return local XY centroids and true 3D triangle tributary areas.

    ``axis_u``, ``axis_v`` and ``normal`` must form a right-handed orthonormal
    frame. ``origin_world_mm`` is the local (0, 0) plate corner. All vertices
    must lie in the plate plane within the supplied absolute tolerance.
    Triangles use zero-based indices into ``vertices_world_mm``.
    """
    vertices = [_vec3(v, "Mesh vertex") for v in vertices_world_mm]
    origin = _vec3(origin_world_mm, "Frame origin")
    u, v, n = (_vec3(axis_u, "Axis U"), _vec3(axis_v, "Axis V"),
               _vec3(normal, "Normal"))
    lx, ly = float(plate_length_x_mm), float(plate_length_y_mm)
    plane_tol = float(coplanarity_tolerance_mm)
    min_area = float(minimum_triangle_area_mm2)
    if not all(math.isfinite(x) and x > 0.0 for x in (lx, ly, plane_tol, min_area)):
        raise ValueError("Plate dimensions, coplanarity tolerance and minimum area must be positive.")
    for axis, label in ((u, "Axis U"), (v, "Axis V"), (n, "Normal")):
        if abs(_norm(axis)-1.0) > 1e-6:
            raise ValueError("{} must be unit length.".format(label))
    if (abs(_dot(u, v)) > 1e-6 or abs(_dot(u, n)) > 1e-6 or
            abs(_dot(v, n)) > 1e-6 or _dot(_cross(u, v), n) < 1.0-1e-6):
        raise ValueError("Contact coordinate frame must be right-handed and orthonormal.")
    if not vertices or not triangles:
        raise ValueError("A non-empty triangulated contact face is required.")
    projected = []
    for point in vertices:
        rel = _sub(point, origin)
        x, y, z = _dot(rel, u), _dot(rel, v), _dot(rel, n)
        if abs(z) > plane_tol:
            raise ValueError("Contact mesh is not planar within the selected tolerance.")
        edge_tol = max(plane_tol, 1e-8)
        if (x < -edge_tol or x > lx+edge_tol or
                y < -edge_tol or y > ly+edge_tol):
            raise ValueError("Contact mesh vertex lies outside the plate coordinate bounds.")
        projected.append((x, y))
    result_positions, result_areas = [], []
    for index, tri in enumerate(triangles):
        if len(tri) != 3:
            raise ValueError("Triangle {} must contain exactly three vertex indices.".format(index))
        ids = tuple(int(i) for i in tri)
        if len(set(ids)) != 3 or any(i < 0 or i >= len(vertices) for i in ids):
            raise ValueError("Triangle {} contains repeated or invalid vertex indices.".format(index))
        p0, p1, p2 = (vertices[i] for i in ids)
        area = 0.5*_norm(_cross(_sub(p1, p0), _sub(p2, p0)))
        if not math.isfinite(area) or area < min_area:
            raise ValueError("Triangle {} is degenerate or below the minimum area.".format(index))
        x = sum(projected[i][0] for i in ids)/3.0
        y = sum(projected[i][1] for i in ids)/3.0
        result_positions.append((min(lx, max(0.0, x)), min(ly, max(0.0, y))))
        result_areas.append(area)
    return {
        "contact_positions_mm": result_positions,
        "contact_tributary_areas_mm2": result_areas,
        "triangle_count": len(result_positions),
        "total_contact_area_mm2": sum(result_areas),
        "area_method": "3d_triangle_area_lumped_at_projected_triangle_centroid",
        "limitations": (
            "One discrete spring per surface triangle. Triangle areas are true 3D areas, "
            "but contact forces are lumped at projected centroids; no continuous pressure "
            "field, surface integration of nonlinear constitutive response, edge clipping, "
            "friction, or local contact stress is solved. Mesh convergence and surface-pair "
            "validation are required.")
    }

def analyze_flexible_joint_with_contact_mesh(
        vertices_world_mm, triangles, origin_world_mm, axis_u, axis_v, normal,
        plate_length_x_mm, plate_length_y_mm, contact_preload_pressure_mpa,
        contact_foundation_stiffness_n_mm3, solver_parameters,
        coplanarity_tolerance_mm=0.05, minimum_triangle_area_mm2=1e-8):
    """Build mesh-lumped contact springs and pass them into the plate solver.

    ``solver_parameters`` contains regular solver keyword arguments except
    contact positions and contact constitutive properties, supplied here.
    """
    if not isinstance(solver_parameters, dict):
        raise ValueError("Solver parameters must be supplied as a dictionary.")
    forbidden = {
        "contact_positions_mm", "contact_preload_n", "contact_stiffness_n_mm",
        "contact_tributary_areas_mm2", "contact_preload_pressure_mpa",
        "contact_foundation_stiffness_n_mm3"
    }
    if forbidden.intersection(solver_parameters):
        raise ValueError("Do not override contact mesh properties in solver_parameters.")
    mesh = build_contact_springs_from_triangles(
        vertices_world_mm, triangles, origin_world_mm, axis_u, axis_v, normal,
        plate_length_x_mm, plate_length_y_mm, coplanarity_tolerance_mm,
        minimum_triangle_area_mm2)
    from .slider_flexible_joint import analyze_flexible_preloaded_joint
    result = analyze_flexible_preloaded_joint(
        **solver_parameters,
        contact_positions_mm=mesh["contact_positions_mm"],
        contact_tributary_areas_mm2=mesh["contact_tributary_areas_mm2"],
        contact_preload_pressure_mpa=contact_preload_pressure_mpa,
        contact_foundation_stiffness_n_mm3=contact_foundation_stiffness_n_mm3)
    result["contact_mesh"] = {
        "triangle_count": mesh["triangle_count"],
        "total_contact_area_mm2": mesh["total_contact_area_mm2"],
        "area_method": mesh["area_method"],
        "limitations": mesh["limitations"]
    }
    result["limitations"] += " Mesh adapter: " + mesh["limitations"]
    return result
