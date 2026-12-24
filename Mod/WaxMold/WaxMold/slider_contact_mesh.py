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
        minimum_triangle_area_mm2=1e-8, reference_surface_area_mm2=None,
        area_relative_tolerance=0.02):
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
    area_tol = float(area_relative_tolerance)
    reference_area = (None if reference_surface_area_mm2 is None
                      else float(reference_surface_area_mm2))
    if not all(math.isfinite(x) and x > 0.0 for x in (lx, ly, plane_tol, min_area)):
        raise ValueError("Plate dimensions, coplanarity tolerance and minimum area must be positive.")
    if not math.isfinite(area_tol) or area_tol < 0.0:
        raise ValueError("Area relative tolerance must be finite and non-negative.")
    if reference_area is not None and (
            not math.isfinite(reference_area) or reference_area <= 0.0):
        raise ValueError("Reference surface area must be finite and positive.")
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
    canonical_facets = set()
    edge_uses = {}
    facet_edges = []
    facet_aspect_ratios = []
    for index, tri in enumerate(triangles):
        if len(tri) != 3:
            raise ValueError("Triangle {} must contain exactly three vertex indices.".format(index))
        raw_ids = tuple(tri)
        ids = []
        for raw in raw_ids:
            if isinstance(raw, bool):
                raise ValueError("Triangle {} contains a non-integer vertex index.".format(index))
            try:
                converted = int(raw)
            except (TypeError, ValueError, OverflowError):
                raise ValueError("Triangle {} contains a non-integer vertex index.".format(index))
            if converted != raw:
                raise ValueError("Triangle {} contains a non-integer vertex index.".format(index))
            ids.append(converted)
        ids = tuple(ids)
        if len(set(ids)) != 3 or any(i < 0 or i >= len(vertices) for i in ids):
            raise ValueError("Triangle {} contains repeated or invalid vertex indices.".format(index))
        canonical = tuple(sorted(ids))
        if canonical in canonical_facets:
            raise ValueError("Triangle {} duplicates an existing facet.".format(index))
        canonical_facets.add(canonical)
        p0, p1, p2 = (vertices[i] for i in ids)
        edge_lengths = (_norm(_sub(p1, p0)), _norm(_sub(p2, p1)),
                        _norm(_sub(p0, p2)))
        area = 0.5*_norm(_cross(_sub(p1, p0), _sub(p2, p0)))
        if not math.isfinite(area) or area < min_area:
            raise ValueError("Triangle {} is degenerate or below the minimum area.".format(index))
        aspect = math.sqrt(3.0)*max(length*length for length in edge_lengths) / (
            4.0*area)
        facet_aspect_ratios.append(aspect)
        x = sum(projected[i][0] for i in ids)/3.0
        y = sum(projected[i][1] for i in ids)/3.0
        result_positions.append((min(lx, max(0.0, x)), min(ly, max(0.0, y))))
        result_areas.append(area)
        edges = []
        for a_id, b_id in ((ids[0], ids[1]), (ids[1], ids[2]), (ids[2], ids[0])):
            edge = tuple(sorted((a_id, b_id)))
            edge_uses[edge] = edge_uses.get(edge, 0) + 1
            edges.append(edge)
        facet_edges.append(edges)
    nonmanifold_edges = [edge for edge, uses in edge_uses.items() if uses > 2]
    if nonmanifold_edges:
        raise ValueError("Contact mesh has non-manifold edges shared by more than two triangles.")
    facet_adjacency = [set() for _ in triangles]
    edge_owners = {}
    for facet_index, edges in enumerate(facet_edges):
        for edge in edges:
            if edge in edge_owners:
                other = edge_owners[edge]
                facet_adjacency[facet_index].add(other)
                facet_adjacency[other].add(facet_index)
            else:
                edge_owners[edge] = facet_index
    remaining = set(range(len(triangles)))
    component_count = 0
    while remaining:
        component_count += 1
        pending = [remaining.pop()]
        while pending:
            current = pending.pop()
            for neighbour in facet_adjacency[current]:
                if neighbour in remaining:
                    remaining.remove(neighbour)
                    pending.append(neighbour)
    boundary_edge_count = sum(1 for uses in edge_uses.values() if uses == 1)
    total_area = sum(result_areas)
    area_error_percent = (None if reference_area is None else
                          100.0*(total_area-reference_area)/reference_area)
    if (reference_area is not None and
            abs(area_error_percent) > area_tol*100.0):
        raise ValueError(
            "Triangulated contact area differs from the CAD face area by {:.4f}%; "
            "allowed tolerance is {:.4f}%.".format(area_error_percent, area_tol*100.0))
    if boundary_edge_count == 0:
        mesh_boundary_status = "closed"
    else:
        mesh_boundary_status = "open_boundary_edges_present"
    return {
        "contact_positions_mm": result_positions,
        "contact_tributary_areas_mm2": result_areas,
        "triangle_count": len(result_positions),
        "total_contact_area_mm2": total_area,
        "reference_surface_area_mm2": reference_area,
        "area_error_percent": area_error_percent,
        "boundary_edge_count": boundary_edge_count,
        "boundary_status": mesh_boundary_status,
        "connected_component_count": component_count,
        "minimum_triangle_area_mm2": min(result_areas),
        "maximum_triangle_area_mm2": max(result_areas),
        "maximum_triangle_aspect_ratio": max(facet_aspect_ratios),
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
        coplanarity_tolerance_mm=0.05, minimum_triangle_area_mm2=1e-8,
        reference_surface_area_mm2=None, area_relative_tolerance=0.02):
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
        minimum_triangle_area_mm2, reference_surface_area_mm2,
        area_relative_tolerance)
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
        "reference_surface_area_mm2": mesh["reference_surface_area_mm2"],
        "area_error_percent": mesh["area_error_percent"],
        "boundary_edge_count": mesh["boundary_edge_count"],
        "boundary_status": mesh["boundary_status"],
        "connected_component_count": mesh["connected_component_count"],
        "minimum_triangle_area_mm2": mesh["minimum_triangle_area_mm2"],
        "maximum_triangle_area_mm2": mesh["maximum_triangle_area_mm2"],
        "maximum_triangle_aspect_ratio": mesh["maximum_triangle_aspect_ratio"],
        "area_method": mesh["area_method"],
        "limitations": mesh["limitations"]
    }
    result["limitations"] += " Mesh adapter: " + mesh["limitations"]
    return result
