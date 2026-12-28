"""Mesh-derived discrete support-contact nodes for flexible-joint screening.

This module is pure Python. It converts a triangulated planar CAD contact face
into one lumped compression spring per triangle, located at its area centroid.
It does not solve continuous surface contact or recover local pressure peaks.
"""
import math
import csv
import io
import json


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


def _cross2(a, b, c):
    return ((b[0]-a[0])*(c[1]-a[1]) -
            (b[1]-a[1])*(c[0]-a[0]))


def _polygon_area_2d(points):
    if len(points) < 3:
        return 0.0
    return abs(sum(points[i][0]*points[(i+1) % len(points)][1] -
                   points[(i+1) % len(points)][0]*points[i][1]
                   for i in range(len(points)))) * 0.5


def _triangle_intersection_area(first, second, tolerance):
    """Return positive-area overlap of two convex 2D triangles."""
    clip = list(second)
    signed = sum(clip[i][0]*clip[(i+1) % 3][1] -
                 clip[(i+1) % 3][0]*clip[i][1] for i in range(3))
    orientation = 1.0 if signed >= 0.0 else -1.0
    subject = list(first)
    for edge_index in range(3):
        a, b = clip[edge_index], clip[(edge_index+1) % 3]
        output = []
        if not subject:
            break
        previous = subject[-1]
        previous_distance = orientation*_cross2(a, b, previous)
        for current in subject:
            current_distance = orientation*_cross2(a, b, current)
            previous_inside = previous_distance >= -tolerance
            current_inside = current_distance >= -tolerance
            if previous_inside != current_inside:
                denominator = previous_distance-current_distance
                if abs(denominator) > 1e-30:
                    fraction = previous_distance/denominator
                    output.append((
                        previous[0]+fraction*(current[0]-previous[0]),
                        previous[1]+fraction*(current[1]-previous[1])))
            if current_inside:
                output.append(current)
            previous, previous_distance = current, current_distance
        subject = output
    return _polygon_area_2d(subject)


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
    projected_triangles = []
    triangle_bounds = []
    canonical_facets = set()
    edge_uses = {}
    facet_edges = []
    facet_aspect_ratios = []
    winding_sign = None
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
        projected_triangle = tuple(projected[i] for i in ids)
        signed_projected_area = _cross2(*projected_triangle)
        if abs(signed_projected_area) <= 2.0*min_area:
            raise ValueError(
                "Triangle {} is degenerate in the plate contact plane.".format(index))
        current_winding = 1 if signed_projected_area > 0.0 else -1
        if winding_sign is None:
            winding_sign = current_winding
        elif current_winding != winding_sign:
            raise ValueError(
                "Contact mesh has inconsistent triangle winding; "
                "all facets must use one orientation.")
        projected_triangles.append(projected_triangle)
        triangle_bounds.append((
            min(point[0] for point in projected_triangle),
            max(point[0] for point in projected_triangle),
            min(point[1] for point in projected_triangle),
            max(point[1] for point in projected_triangle)))
        edges = []
        for a_id, b_id in ((ids[0], ids[1]), (ids[1], ids[2]), (ids[2], ids[0])):
            edge = tuple(sorted((a_id, b_id)))
            edge_uses[edge] = edge_uses.get(edge, 0) + 1
            edges.append(edge)
        facet_edges.append(edges)
    nonmanifold_edges = [edge for edge, uses in edge_uses.items() if uses > 2]
    if nonmanifold_edges:
        raise ValueError("Contact mesh has non-manifold edges shared by more than two triangles.")
    # Sweep in projected X to avoid an unconditional all-pairs overlap check.
    # Shared edges/vertices are permitted; positive-area interior overlap is not.
    sweep_order = sorted(range(len(triangle_bounds)),
                         key=lambda i: triangle_bounds[i][0])
    active_bounds = []
    overlap_tolerance = max(1e-12, max(lx, ly)**2*1e-12)
    overlap_pair_count = 0
    for current_index in sweep_order:
        current_bounds = triangle_bounds[current_index]
        active_bounds = [entry for entry in active_bounds
                         if entry[2] >= current_bounds[0] - 1e-12]
        for other_index, min_x, max_x, min_y, max_y in active_bounds:
            if (max_y < current_bounds[2] - 1e-12 or
                    current_bounds[3] < min_y - 1e-12):
                continue
            overlap_area = _triangle_intersection_area(
                projected_triangles[current_index],
                projected_triangles[other_index], 1e-12)
            if overlap_area > overlap_tolerance:
                raise ValueError(
                    "Contact mesh triangles {} and {} overlap by {:.9g} mm².".format(
                        other_index, current_index, overlap_area))
            overlap_pair_count += 1
        active_bounds.append((current_index, current_bounds[0],
                              current_bounds[1], current_bounds[2],
                              current_bounds[3]))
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
    boundary_edges = [edge for edge, uses in edge_uses.items() if uses == 1]
    boundary_edge_count = len(boundary_edges)
    boundary_segments_world_mm = [
        [list(vertices[a]), list(vertices[b])] for a, b in boundary_edges]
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
        "boundary_segments_world_mm": boundary_segments_world_mm,
        "overlap_candidate_pairs_checked": overlap_pair_count,
        "boundary_status": mesh_boundary_status,
        "connected_component_count": component_count,
        "minimum_triangle_area_mm2": min(result_areas),
        "maximum_triangle_area_mm2": max(result_areas),
        "maximum_triangle_aspect_ratio": max(facet_aspect_ratios),
        "triangle_winding": "positive" if winding_sign > 0 else "negative",
        "triangle_winding_consistent": True,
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
        "overlap_candidate_pairs_checked": mesh["overlap_candidate_pairs_checked"],
        "boundary_status": mesh["boundary_status"],
        "connected_component_count": mesh["connected_component_count"],
        "minimum_triangle_area_mm2": mesh["minimum_triangle_area_mm2"],
        "maximum_triangle_area_mm2": mesh["maximum_triangle_area_mm2"],
        "maximum_triangle_aspect_ratio": mesh["maximum_triangle_aspect_ratio"],
        "triangle_winding": mesh["triangle_winding"],
        "triangle_winding_consistent": mesh["triangle_winding_consistent"],
        "area_method": mesh["area_method"],
        "limitations": mesh["limitations"]
    }
    result["limitations"] += " Mesh adapter: " + mesh["limitations"]
    return result



def _closest_point_on_triangle(point, a, b, c):
    """Return the closest point on a non-degenerate 3D triangle."""
    ab, ac, ap = _sub(b, a), _sub(c, a), _sub(point, a)
    d1, d2 = _dot(ab, ap), _dot(ac, ap)
    if d1 <= 0.0 and d2 <= 0.0:
        return a
    bp = _sub(point, b)
    d3, d4 = _dot(ab, bp), _dot(ac, bp)
    if d3 >= 0.0 and d4 <= d3:
        return b
    vc = d1*d4-d3*d2
    if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
        fraction = d1/(d1-d3)
        return tuple(a[i]+fraction*ab[i] for i in range(3))
    cp = _sub(point, c)
    d5, d6 = _dot(ab, cp), _dot(ac, cp)
    if d6 >= 0.0 and d5 <= d6:
        return c
    vb = d5*d2-d1*d6
    if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
        fraction = d2/(d2-d6)
        return tuple(a[i]+fraction*ac[i] for i in range(3))
    va = d3*d6-d5*d4
    if va <= 0.0 and (d4-d3) >= 0.0 and (d5-d6) >= 0.0:
        fraction = (d4-d3)/((d4-d3)+(d5-d6))
        return tuple(b[i]+fraction*(c[i]-b[i]) for i in range(3))
    denominator = va+vb+vc
    if abs(denominator) <= 1e-30:
        raise ValueError("Cannot compute distance to a degenerate triangle.")
    inverse = 1.0/denominator
    v_fraction, w_fraction = vb*inverse, vc*inverse
    return tuple(a[i]+ab[i]*v_fraction+ac[i]*w_fraction for i in range(3))


def _validated_mesh_triangles(vertices_world_mm, triangles, label):
    vertices = [_vec3(point, label + " vertex") for point in vertices_world_mm]
    if not vertices or not triangles:
        raise ValueError(label + " mesh must contain vertices and triangles.")
    result = []
    for index, triangle in enumerate(triangles):
        if len(triangle) != 3:
            raise ValueError("{} triangle {} must have three indices.".format(label, index))
        ids = []
        for raw in triangle:
            if isinstance(raw, bool):
                raise ValueError("{} triangle {} has an invalid index.".format(label, index))
            try:
                converted = int(raw)
            except (TypeError, ValueError, OverflowError):
                raise ValueError("{} triangle {} has an invalid index.".format(label, index))
            if converted != raw or converted < 0 or converted >= len(vertices):
                raise ValueError("{} triangle {} has an invalid index.".format(label, index))
            ids.append(converted)
        if len(set(ids)) != 3:
            raise ValueError("{} triangle {} repeats a vertex.".format(label, index))
        points = tuple(vertices[item] for item in ids)
        if _norm(_cross(_sub(points[1], points[0]), _sub(points[2], points[0]))) <= 1e-12:
            raise ValueError("{} triangle {} is degenerate.".format(label, index))
        result.append(points)
    return result


def _bbox_distance_squared(point, bounds):
    total = 0.0
    for axis in range(3):
        if point[axis] < bounds[axis]:
            delta = bounds[axis]-point[axis]
        elif point[axis] > bounds[axis+3]:
            delta = point[axis]-bounds[axis+3]
        else:
            delta = 0.0
        total += delta*delta
    return total

def _build_triangle_bvh(triangles, leaf_size=8):
    records = []
    for index, triangle in enumerate(triangles):
        bounds = tuple(min(p[axis] for p in triangle) for axis in range(3)) + tuple(max(p[axis] for p in triangle) for axis in range(3))
        centroid = tuple(sum(p[axis] for p in triangle)/3.0 for axis in range(3))
        records.append((index, triangle, bounds, centroid))
    def build(items):
        bounds = tuple(min(item[2][axis] for item in items) for axis in range(3)) + tuple(max(item[2][axis+3] for item in items) for axis in range(3))
        if len(items) <= leaf_size:
            return (bounds, None, None, tuple(items))
        spans = [max(item[3][axis] for item in items)-min(item[3][axis] for item in items) for axis in range(3)]
        split_axis = max(range(3), key=lambda axis: spans[axis])
        ordered = sorted(items, key=lambda item: item[3][split_axis])
        middle = len(ordered)//2
        return (bounds, build(ordered[:middle]), build(ordered[middle:]), None)
    return build(records)

def _ray_box_intersects(origin, direction, bounds, maximum_parameter):
    """Conservative slab test for a forward ray and an AABB."""
    lower, upper = 0.0, maximum_parameter
    for axis in range(3):
        if abs(direction[axis]) <= 1e-15:
            if origin[axis] < bounds[axis]-1e-12 or origin[axis] > bounds[axis+3]+1e-12:
                return False
            continue
        first = (bounds[axis]-origin[axis])/direction[axis]
        second = (bounds[axis+3]-origin[axis])/direction[axis]
        if first > second:
            first, second = second, first
        lower = max(lower, first)
        upper = min(upper, second)
        if lower > upper:
            return False
    return upper >= 0.0


def _ray_triangle_parameter(origin, direction, triangle, tolerance=1e-10):
    """Moller-Trumbore forward-ray intersection; return ray parameter or None."""
    a, b, c = triangle
    edge1, edge2 = _sub(b, a), _sub(c, a)
    pvec = _cross(direction, edge2)
    determinant = _dot(edge1, pvec)
    if abs(determinant) <= tolerance:
        return None
    inverse = 1.0/determinant
    tvec = _sub(origin, a)
    u = _dot(tvec, pvec)*inverse
    if u < -tolerance or u > 1.0+tolerance:
        return None
    qvec = _cross(tvec, edge1)
    v = _dot(direction, qvec)*inverse
    if v < -tolerance or u+v > 1.0+tolerance:
        return None
    parameter = _dot(edge2, qvec)*inverse
    if parameter < -tolerance:
        return None
    return max(0.0, parameter)


def _ray_triangle_bvh(origin, direction, tree, maximum_parameter=float("inf")):
    """Return nearest forward ray hit and BVH work counters."""
    best_parameter = maximum_parameter
    best_point = None
    stack = [tree]
    visited_nodes = 0
    tested_triangles = 0
    while stack:
        node = stack.pop()
        if not _ray_box_intersects(origin, direction, node[0], best_parameter):
            continue
        visited_nodes += 1
        if node[3] is not None:
            for _, triangle, _, _ in node[3]:
                tested_triangles += 1
                parameter = _ray_triangle_parameter(origin, direction, triangle)
                if parameter is not None and parameter < best_parameter:
                    best_parameter = parameter
                    best_point = tuple(origin[i]+parameter*direction[i] for i in range(3))
        else:
            stack.extend((node[1], node[2]))
    if best_point is None:
        return None, None, visited_nodes, tested_triangles
    return best_point, best_parameter, visited_nodes, tested_triangles


def _normal_ray_hits(point, normal, tree, parameter_tolerance=1e-8):
    """Return all distinct intersections along both reference-normal rays.

    Coincident hits on shared triangle edges are merged by ray parameter and
    retain all contributing triangle indices.
    """
    hits = []
    visited = tested = 0
    for sign in (1.0, -1.0):
        direction = tuple(sign*component for component in normal)
        stack = [tree]
        while stack:
            node = stack.pop()
            if not _ray_box_intersects(point, direction, node[0], float("inf")):
                continue
            visited += 1
            if node[3] is not None:
                for triangle_index, triangle, _, _ in node[3]:
                    tested += 1
                    parameter = _ray_triangle_parameter(point, direction, triangle)
                    if parameter is None:
                        continue
                    signed = sign*parameter
                    hit_point = tuple(point[i]+parameter*direction[i]
                                      for i in range(3))
                    existing = next((item for item in hits
                                     if abs(item["signed_gap_reference_mm"]-signed)
                                     <= parameter_tolerance), None)
                    if existing is None:
                        hits.append({
                            "signed_gap_reference_mm": signed,
                            "point_world_mm": list(hit_point),
                            "triangle_indices": [triangle_index]
                        })
                    elif triangle_index not in existing["triangle_indices"]:
                        existing["triangle_indices"].append(triangle_index)
            else:
                stack.extend((node[1], node[2]))
    hits.sort(key=lambda item: abs(item["signed_gap_reference_mm"]))
    return hits, visited, tested


def _nearest_normal_ray_hit(point, normal, tree):
    """Cast both normal directions and return the closest signed normal hit."""
    hits, visited, tested = _normal_ray_hits(point, normal, tree)
    if not hits:
        return None, None, visited, tested
    first = hits[0]
    return first["point_world_mm"], first["signed_gap_reference_mm"], visited, tested


def _nearest_triangle_bvh(point, tree):
    best_point = None
    best_distance_sq = float("inf")
    stack = [tree]
    visited_nodes = 0
    tested_triangles = 0
    while stack:
        node = stack.pop()
        if _bbox_distance_squared(point, node[0]) > best_distance_sq:
            continue
        visited_nodes += 1
        if node[3] is not None:
            for _, triangle, _, _ in node[3]:
                candidate = _closest_point_on_triangle(point, *triangle)
                delta = _sub(point, candidate)
                distance_sq = _dot(delta, delta)
                tested_triangles += 1
                if distance_sq < best_distance_sq:
                    best_distance_sq = distance_sq
                    best_point = candidate
        else:
            children = sorted((node[1], node[2]), key=lambda child: _bbox_distance_squared(point, child[0]), reverse=True)
            stack.extend(children)
    return best_point, math.sqrt(best_distance_sq), visited_nodes, tested_triangles

def classify_contact_gap_samples(gap_samples, maximum_absolute_gap_mm,
                                 maximum_lateral_offset_mm):
    """Group sampled gap records using the analysis tolerances."""
    max_gap = float(maximum_absolute_gap_mm)
    max_lateral = float(maximum_lateral_offset_mm)
    if not math.isfinite(max_gap) or max_gap < 0.0:
        raise ValueError("Maximum absolute gap must be finite and non-negative.")
    if not math.isfinite(max_lateral) or max_lateral < 0.0:
        raise ValueError("Maximum lateral offset must be finite and non-negative.")
    groups = {"interference": [], "within_tolerance": [],
              "excessive_gap": [], "lateral_mismatch": []}
    for index, sample in enumerate(gap_samples):
        try:
            gap = float(sample["signed_gap_mm"])
            lateral = float(sample["lateral_offset_mm"])
            point = _vec3(sample["source_point_world_mm"], "Gap sample point")
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Gap sample {} is malformed: {}".format(index, exc))
        if not math.isfinite(gap) or not math.isfinite(lateral) or lateral < 0.0:
            raise ValueError("Gap sample {} contains invalid distances.".format(index))
        if lateral > max_lateral:
            category = "lateral_mismatch"
        elif gap < -max_gap:
            category = "interference"
        elif gap > max_gap:
            category = "excessive_gap"
        else:
            category = "within_tolerance"
        groups[category].append(point)
    return groups

def summarize_contact_gap_area(gap_samples, maximum_absolute_gap_mm,
                               maximum_lateral_offset_mm):
    """Return sample-count and triangle-area-weighted gap classifications.

    Each of the seven samples on a source triangle represents one seventh of
    that triangle's area. Both directions are included, so the reported area
    is the sum of the two sampled face areas, not a unique interface area.
    """
    groups = classify_contact_gap_samples(
        gap_samples, maximum_absolute_gap_mm, maximum_lateral_offset_mm)
    category_names = tuple(groups)
    areas = {name: 0.0 for name in category_names}
    counts = {name: 0 for name in category_names}
    weighted_signed_gap = 0.0
    weighted_absolute_gap = 0.0
    total_area = 0.0
    for index, sample in enumerate(gap_samples):
        try:
            area = float(sample["source_triangle_area_mm2"])
            gap = float(sample["signed_gap_mm"])
            lateral = float(sample["lateral_offset_mm"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Gap sample {} lacks valid area data: {}".format(index, exc))
        if not math.isfinite(area) or area <= 0.0:
            raise ValueError("Gap sample {} has a non-positive triangle area.".format(index))
        weight = area / 7.0
        if lateral > float(maximum_lateral_offset_mm):
            category = "lateral_mismatch"
        elif gap < -float(maximum_absolute_gap_mm):
            category = "interference"
        elif gap > float(maximum_absolute_gap_mm):
            category = "excessive_gap"
        else:
            category = "within_tolerance"
        areas[category] += weight
        counts[category] += 1
        total_area += weight
        weighted_signed_gap += gap * weight
        weighted_absolute_gap += abs(gap) * weight
    if total_area <= 0.0:
        raise ValueError("At least one valid gap sample is required for area statistics.")
    return {
        "classification_sample_counts": counts,
        "classification_sampled_area_mm2": areas,
        "classification_sampled_area_percent": {
            key: 100.0 * value / total_area for key, value in areas.items()},
        "total_sampled_face_area_mm2": total_area,
        "area_weighted_mean_signed_gap_mm": weighted_signed_gap / total_area,
        "area_weighted_mean_absolute_gap_mm": weighted_absolute_gap / total_area,
        "area_weighting_method": "source_triangle_area_divided_equally_among_seven_samples",
        "area_statistics_are_continuous_surface_proof": False,
        "area_statistics_scope": "sum_of_both_face_areas_not_unique_interface_area"
    }



def _clip_scalar_polygon(polygon, threshold, keep_less):
    """Clip a barycentric 2D polygon by a linearly interpolated scalar bound."""
    if not polygon:
        return []
    result = []
    previous = polygon[-1]
    previous_inside = previous[2] <= threshold if keep_less else previous[2] >= threshold
    for current in polygon:
        current_inside = current[2] <= threshold if keep_less else current[2] >= threshold
        if current_inside != previous_inside:
            denominator = current[2]-previous[2]
            if abs(denominator) > 1e-30:
                fraction = (threshold-previous[2])/denominator
                result.append((
                    previous[0]+fraction*(current[0]-previous[0]),
                    previous[1]+fraction*(current[1]-previous[1]),
                    threshold))
        if current_inside:
            result.append(current)
        previous = current
        previous_inside = current_inside
    return result


def _barycentric_polygon_fraction(polygon):
    if len(polygon) < 3:
        return 0.0
    area_twice = 0.0
    for index, point in enumerate(polygon):
        following = polygon[(index+1) % len(polygon)]
        area_twice += point[0]*following[1]-following[0]*point[1]
    return min(1.0, max(0.0, abs(area_twice)))


def summarize_contact_gap_interpolated_area(
        gap_samples, maximum_absolute_gap_mm, maximum_lateral_offset_mm):
    """Estimate category areas by clipping a piecewise-linear field per triangle.

    Three vertex samples define linear gap and lateral-offset fields on each
    source triangle. Mid-edge and centroid samples are deliberately excluded
    from fitting; callers should inspect contact_gap_field_vtk residual checks.
    Category boundaries are clipped exactly for this chosen linear model, not
    for the underlying CAD B-rep surfaces.
    """
    max_gap = float(maximum_absolute_gap_mm)
    max_lateral = float(maximum_lateral_offset_mm)
    if not math.isfinite(max_gap) or max_gap < 0.0:
        raise ValueError("Maximum absolute gap must be finite and non-negative.")
    if not math.isfinite(max_lateral) or max_lateral < 0.0:
        raise ValueError("Maximum lateral offset must be finite and non-negative.")
    grouped = {}
    for row_index, sample in enumerate(gap_samples):
        try:
            face = str(sample["source_face"])
            raw_triangle_index = sample["source_triangle_index"]
            raw_local_index = sample["sample_index"]
            triangle_index = int(raw_triangle_index)
            local_index = int(raw_local_index)
            if face not in ("first", "second"):
                raise ValueError("Source face must be 'first' or 'second'.")
            if (isinstance(raw_triangle_index, bool) or
                    triangle_index != raw_triangle_index or triangle_index < 0):
                raise ValueError("Source triangle index must be a non-negative integer.")
            if isinstance(raw_local_index, bool) or local_index != raw_local_index:
                raise ValueError("Local sample index must be an integer.")
            key = (face, triangle_index)
            gap = float(sample["signed_gap_mm"])
            lateral = float(sample["lateral_offset_mm"])
            area = float(sample["source_triangle_area_mm2"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Gap sample {} is invalid: {}".format(row_index, exc))
        if local_index not in range(7):
            raise ValueError("Gap sample {} has an invalid local sample index.".format(row_index))
        if not all(math.isfinite(value) for value in (gap, lateral, area)):
            raise ValueError("Gap sample {} contains non-finite values.".format(row_index))
        if lateral < 0.0 or area <= 0.0:
            raise ValueError("Gap sample {} has invalid lateral offset or area.".format(row_index))
        records = grouped.setdefault(key, {})
        if local_index in records:
            raise ValueError("Duplicate sample index for triangle {}.".format(key))
        records[local_index] = (gap, lateral, area)
    if not grouped:
        raise ValueError("At least one complete seven-sample triangle is required.")
    categories = ("interference", "excessive_gap", "within_tolerance", "lateral_mismatch")
    category_areas = dict((name, 0.0) for name in categories)
    triangle_diagnostics = []
    total_area = 0.0
    for key in sorted(grouped):
        records = grouped[key]
        if set(records) != set(range(7)):
            raise ValueError("Triangle {} is missing one or more of its seven samples.".format(key))
        triangle_area = records[0][2]
        if any(abs(row[2]-triangle_area) > max(1e-12, triangle_area*1e-9)
               for row in records.values()):
            raise ValueError("Triangle {} has inconsistent source areas.".format(key))
        # Barycentric reference triangle has vertices (0,0), (1,0), (0,1).
        base = [
            (0.0, 0.0, records[0][0], records[0][1]),
            (1.0, 0.0, records[1][0], records[1][1]),
            (0.0, 1.0, records[2][0], records[2][1])]
        lateral_polygon = [(row[0], row[1], row[3]) for row in base]
        non_lateral = _clip_scalar_polygon(lateral_polygon, max_lateral, True)
        lateral_fraction = 1.0-_barycentric_polygon_fraction(non_lateral)
        # Apply lateral acceptance to each gap-classified region. Both fields
        # are affine, so each category is a convex polygon after half-plane cuts.
        def clipped_category(gap_lower=None, gap_upper=None):
            polygon = [(row[0], row[1], row[2]) for row in base]
            if gap_lower is not None:
                polygon = _clip_scalar_polygon(polygon, gap_lower, False)
            if gap_upper is not None:
                polygon = _clip_scalar_polygon(polygon, gap_upper, True)
            # Carry lateral values through clipping by evaluating the affine
            # lateral field at each resulting barycentric coordinate.
            lateral_vertices = [row[3] for row in base]
            def lateral_at(point):
                return (lateral_vertices[0]*(1.0-point[0]-point[1])+
                        lateral_vertices[1]*point[0]+lateral_vertices[2]*point[1])
            tagged = [(p[0], p[1], lateral_at(p)) for p in polygon]
            tagged = _clip_scalar_polygon(tagged, max_lateral, True)
            return _barycentric_polygon_fraction(tagged)
        fractions = {
            "interference": clipped_category(gap_upper=-max_gap),
            "excessive_gap": clipped_category(gap_lower=max_gap),
            "within_tolerance": clipped_category(gap_lower=-max_gap, gap_upper=max_gap),
            "lateral_mismatch": lateral_fraction
        }
        fraction_sum = sum(fractions.values())
        if abs(fraction_sum-1.0) > 1e-7:
            raise ValueError(
                "Interpolated category partition failed for triangle {} (area fraction {}).".format(
                    key, fraction_sum))
        for name, fraction in fractions.items():
            category_areas[name] += triangle_area*fraction
        total_area += triangle_area
        # Residual checks at edge midpoints and centroid against the linear field.
        expected_gap = (
            0.5*(records[0][0]+records[1][0]),
            0.5*(records[1][0]+records[2][0]),
            0.5*(records[2][0]+records[0][0]),
            (records[0][0]+records[1][0]+records[2][0])/3.0)
        expected_lateral = (
            0.5*(records[0][1]+records[1][1]),
            0.5*(records[1][1]+records[2][1]),
            0.5*(records[2][1]+records[0][1]),
            (records[0][1]+records[1][1]+records[2][1])/3.0)
        gap_residual = max(abs(records[index+3][0]-expected_gap[index])
                           for index in range(4))
        lateral_residual = max(abs(records[index+3][1]-expected_lateral[index])
                               for index in range(4))
        triangle_diagnostics.append({
            "source_face": key[0], "source_triangle_index": key[1],
            "source_triangle_area_mm2": triangle_area,
            "category_area_fractions": fractions,
            "maximum_gap_interpolation_residual_mm": gap_residual,
            "maximum_lateral_interpolation_residual_mm": lateral_residual})
    return {
        "classification_interpolated_area_mm2": category_areas,
        "classification_interpolated_area_percent": {
            name: 100.0*area/total_area for name, area in category_areas.items()},
        "total_interpolated_face_area_mm2": total_area,
        "triangle_count": len(grouped),
        "triangle_diagnostics": triangle_diagnostics,
        "maximum_gap_interpolation_residual_mm": max(
            row["maximum_gap_interpolation_residual_mm"] for row in triangle_diagnostics),
        "maximum_lateral_interpolation_residual_mm": max(
            row["maximum_lateral_interpolation_residual_mm"] for row in triangle_diagnostics),
        "area_partition_method": "piecewise_linear_barycentric_half_plane_clipping",
        "lateral_mismatch_precedence": True,
        "uses_vertex_samples_only_for_field_fit": True,
        "midpoint_centroid_samples_used_for_fit": False,
        "classification_is_exact_for_piecewise_linear_model": True,
        "classification_is_exact_for_underlying_cad_surfaces": False,
        "scope": "sum_of_both_directional_face_areas_not_unique_interface_area"
    }


def contact_gap_samples_csv(gap_samples, maximum_absolute_gap_mm,
                            maximum_lateral_offset_mm):
    """Serialize sampled opposing-face gap data as portable UTF-8 CSV text."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow([
        "source_face", "source_triangle_index", "sample_index",
        "source_triangle_area_mm2", "sample_area_attribution_mm2",
        "source_x_mm", "source_y_mm", "source_z_mm",
        "nearest_x_mm", "nearest_y_mm", "nearest_z_mm",
        "signed_gap_mm", "nearest_distance_mm", "lateral_offset_mm",
        "classification"])
    max_gap = float(maximum_absolute_gap_mm)
    max_lateral = float(maximum_lateral_offset_mm)
    if not math.isfinite(max_gap) or max_gap < 0.0:
        raise ValueError("Maximum absolute gap must be finite and non-negative.")
    if not math.isfinite(max_lateral) or max_lateral < 0.0:
        raise ValueError("Maximum lateral offset must be finite and non-negative.")
    for index, sample in enumerate(gap_samples):
        try:
            face = str(sample["source_face"])
            triangle_index = int(sample["source_triangle_index"])
            sample_index = int(sample["sample_index"])
            triangle_area = float(sample["source_triangle_area_mm2"])
            point = _vec3(sample["source_point_world_mm"], "Source sample point")
            nearest = _vec3(sample["nearest_point_world_mm"], "Nearest point")
            gap = float(sample["signed_gap_mm"])
            distance = float(sample["nearest_distance_mm"])
            lateral = float(sample["lateral_offset_mm"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Gap sample {} cannot be exported: {}".format(index, exc))
        values = (triangle_area, gap, distance, lateral)
        if (not all(math.isfinite(value) for value in values) or
                triangle_area <= 0.0 or distance < 0.0 or lateral < 0.0):
            raise ValueError("Gap sample {} contains invalid numeric data.".format(index))
        if lateral > max_lateral:
            category = "lateral_mismatch"
        elif gap < -max_gap:
            category = "interference"
        elif gap > max_gap:
            category = "excessive_gap"
        else:
            category = "within_tolerance"
        writer.writerow([
            face, triangle_index, sample_index, "{:.12g}".format(triangle_area),
            "{:.12g}".format(triangle_area / 7.0),
            *["{:.12g}".format(value) for value in point],
            *["{:.12g}".format(value) for value in nearest],
            "{:.12g}".format(gap), "{:.12g}".format(distance),
            "{:.12g}".format(lateral), category])
    return output.getvalue()



def contact_gap_field_vtk(gap_samples):
    """Build a VTK POLYDATA triangular field with vertex values and residuals.

    Vertex values are linearly interpolated over each source triangle.
    Edge-midpoint and centroid samples are retained only as interpolation
    residual checks; they are not used to fit a higher-order field.
    """
    grouped = {}
    for row_index, sample in enumerate(gap_samples):
        try:
            face = str(sample["source_face"])
            raw_triangle_index = sample["source_triangle_index"]
            raw_sample_index = sample["sample_index"]
            triangle_index = int(raw_triangle_index)
            sample_index = int(raw_sample_index)
            if face not in ("first", "second"):
                raise ValueError("Source face must be 'first' or 'second'.")
            if (isinstance(raw_triangle_index, bool) or
                    triangle_index != raw_triangle_index or triangle_index < 0):
                raise ValueError("Source triangle index must be a non-negative integer.")
            if isinstance(raw_sample_index, bool) or sample_index != raw_sample_index:
                raise ValueError("Local sample index must be an integer.")
            point = _vec3(sample["source_point_world_mm"], "Source sample point")
            gap = float(sample["signed_gap_mm"])
            lateral = float(sample["lateral_offset_mm"])
            distance = float(sample["nearest_distance_mm"])
            area = float(sample["source_triangle_area_mm2"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Gap sample {} cannot form a field: {}".format(row_index, exc))
        if sample_index not in range(7):
            raise ValueError("Gap sample {} has an invalid local sample index.".format(row_index))
        if not all(math.isfinite(value) for value in (gap, lateral, distance, area)):
            raise ValueError("Gap sample {} contains non-finite field values.".format(row_index))
        if lateral < 0.0 or distance < 0.0 or area <= 0.0:
            raise ValueError("Gap sample {} contains invalid distance or area.".format(row_index))
        key = (face, triangle_index)
        if key not in grouped:
            grouped[key] = {}
        if sample_index in grouped[key]:
            raise ValueError("Duplicate sample index for face/triangle {}.".format(key))
        grouped[key][sample_index] = {
            "point": point, "gap": gap, "lateral": lateral,
            "distance": distance, "area": area}
    if not grouped:
        raise ValueError("At least one complete seven-sample triangle is required.")
    points = []
    gap_values, lateral_values, distance_values = [], [], []
    cells = []
    gap_residuals, lateral_residuals = [], []
    cell_faces, cell_triangles, cell_areas = [], [], []
    for key in sorted(grouped):
        records = grouped[key]
        if set(records) != set(range(7)):
            raise ValueError("Triangle {} is missing one or more of its seven samples.".format(key))
        vertex_records = [records[index] for index in range(3)]
        area = vertex_records[0]["area"]
        if any(abs(item["area"]-area) > max(1e-12, area*1e-9)
               for item in records.values()):
            raise ValueError("Triangle {} has inconsistent source area values.".format(key))
        start = len(points)
        for item in vertex_records:
            points.append(item["point"])
            gap_values.append(item["gap"])
            lateral_values.append(item["lateral"])
            distance_values.append(item["distance"])
        cells.append((start, start+1, start+2))
        expected_gap = (
            0.5*(vertex_records[0]["gap"]+vertex_records[1]["gap"]),
            0.5*(vertex_records[1]["gap"]+vertex_records[2]["gap"]),
            0.5*(vertex_records[2]["gap"]+vertex_records[0]["gap"]),
            sum(item["gap"] for item in vertex_records)/3.0)
        expected_lateral = (
            0.5*(vertex_records[0]["lateral"]+vertex_records[1]["lateral"]),
            0.5*(vertex_records[1]["lateral"]+vertex_records[2]["lateral"]),
            0.5*(vertex_records[2]["lateral"]+vertex_records[0]["lateral"]),
            sum(item["lateral"] for item in vertex_records)/3.0)
        gap_residuals.append(max(abs(records[index]["gap"]-expected_gap[index-3])
                                 for index in range(3, 7)))
        lateral_residuals.append(max(abs(records[index]["lateral"]-expected_lateral[index-3])
                                     for index in range(3, 7)))
        cell_faces.append(key[0])
        cell_triangles.append(key[1])
        cell_areas.append(area)
    def fmt(value):
        return "{:.12g}".format(value)
    output = [
        "# vtk DataFile Version 3.0",
        "WaxMold sampled piecewise-linear contact gap field",
        "ASCII",
        "DATASET POLYDATA",
        "POINTS {} double".format(len(points))]
    output.extend(" ".join(fmt(value) for value in point) for point in points)
    output.append("POLYGONS {} {}".format(len(cells), len(cells)*4))
    output.extend("3 {} {} {}".format(*cell) for cell in cells)
    output.append("POINT_DATA {}".format(len(points)))
    for name, values, description in (
            ("signed_gap_mm", gap_values, "Signed normal gap in mm"),
            ("lateral_offset_mm", lateral_values, "Lateral nearest-point offset in mm"),
            ("nearest_distance_mm", distance_values, "Euclidean nearest-point distance in mm")):
        output.extend(["SCALARS {} double 1".format(name),
                       "LOOKUP_TABLE default"])
        output.extend(fmt(value) for value in values)
    output.append("CELL_DATA {}".format(len(cells)))
    for name, values in (
            ("gap_midpoint_centroid_max_abs_residual_mm", gap_residuals),
            ("lateral_midpoint_centroid_max_abs_residual_mm", lateral_residuals),
            ("source_triangle_area_mm2", cell_areas),
            ("source_face_code", [0.0 if face == "first" else 1.0 for face in cell_faces]),
            ("source_triangle_index", [float(index) for index in cell_triangles])):
        output.extend(["SCALARS {} double 1".format(name),
                       "LOOKUP_TABLE default"])
        output.extend(fmt(value) for value in values)
    return {
        "vtk_text": "\n".join(output)+"\n",
        "point_count": len(points),
        "triangle_count": len(cells),
        "maximum_gap_interpolation_residual_mm": max(gap_residuals),
        "maximum_lateral_interpolation_residual_mm": max(lateral_residuals),
        "interpolation_method": "piecewise_linear_from_vertex_nearest_triangle_samples",
        "residual_check": "three_edge_midpoints_and_centroid_per_triangle",
        "field_is_exact_contact_solution": False
    }



def plan_contact_gap_mesh_refinement(
        gap_samples, maximum_absolute_gap_mm, maximum_lateral_offset_mm,
        maximum_gap_interpolation_residual_mm,
        maximum_lateral_interpolation_residual_mm,
        maximum_refinement_levels=3, maximum_flagged_triangles=5000):
    """Rank source triangles for CAD re-tessellation using seven-point residuals.

    This produces a refinement *plan*, not refined geometry. It flags triangles
    whose midpoint/centroid samples depart from the vertex-linear field or whose
    sampled classifications cross a configured acceptance boundary. The caller
    must re-tessellate the original CAD faces at a smaller deflection and rerun
    the full surface-pair checks; subdividing the existing planar facets alone
    cannot recover omitted CAD curvature.
    """
    gap_limit = float(maximum_absolute_gap_mm)
    lateral_limit = float(maximum_lateral_offset_mm)
    gap_tol = float(maximum_gap_interpolation_residual_mm)
    lateral_tol = float(maximum_lateral_interpolation_residual_mm)
    if (not math.isfinite(gap_limit) or gap_limit < 0.0 or
            not math.isfinite(lateral_limit) or lateral_limit < 0.0):
        raise ValueError("Contact gap and lateral acceptance limits must be finite and non-negative.")
    if (not math.isfinite(gap_tol) or gap_tol < 0.0 or
            not math.isfinite(lateral_tol) or lateral_tol < 0.0):
        raise ValueError("Interpolation residual tolerances must be finite and non-negative.")
    levels = int(maximum_refinement_levels)
    limit = int(maximum_flagged_triangles)
    if (isinstance(maximum_refinement_levels, bool) or levels != maximum_refinement_levels or
            levels < 1 or levels > 8):
        raise ValueError("Maximum refinement levels must be an integer from 1 to 8.")
    if (isinstance(maximum_flagged_triangles, bool) or limit != maximum_flagged_triangles or
            limit < 1):
        raise ValueError("Maximum flagged triangles must be a positive integer.")

    grouped = {}
    for sample in gap_samples:
        face = sample.get("source_face")
        index = sample.get("source_triangle_index")
        local = sample.get("sample_index")
        if face not in ("first", "second"):
            raise ValueError("Refinement sample has an invalid source face.")
        if isinstance(index, bool) or int(index) != index or int(index) < 0:
            raise ValueError("Refinement sample has an invalid triangle index.")
        if isinstance(local, bool) or int(local) != local or int(local) not in range(7):
            raise ValueError("Refinement sample has an invalid local sample index.")
        key = (face, int(index))
        if key not in grouped:
            grouped[key] = {}
        if int(local) in grouped[key]:
            raise ValueError("Refinement samples contain a duplicate local sample.")
        gap = float(sample["signed_gap_mm"])
        lateral = float(sample["lateral_offset_mm"])
        if not math.isfinite(gap) or not math.isfinite(lateral) or lateral < 0.0:
            raise ValueError("Refinement sample fields must be finite and lateral offset non-negative.")
        grouped[key][int(local)] = (gap, lateral)

    recommendations = []
    for (face, triangle_index), values in sorted(grouped.items()):
        if set(values) != set(range(7)):
            raise ValueError("Each refinement triangle requires all seven samples.")
        # Samples 0..2 are vertices; 3..5 are edge midpoints; 6 is centroid.
        residuals = []
        for field_index in (0, 1):
            vertex_values = [values[i][field_index] for i in range(3)]
            expected = [
                0.5*(vertex_values[0]+vertex_values[1]),
                0.5*(vertex_values[1]+vertex_values[2]),
                0.5*(vertex_values[2]+vertex_values[0]),
                sum(vertex_values)/3.0
            ]
            residuals.append(max(abs(values[i+3][field_index]-expected[i])
                                 for i in range(4)))
        categories = set()
        for gap, lateral in values.values():
            if lateral > lateral_limit:
                categories.add("lateral_mismatch")
            elif gap < -gap_limit:
                categories.add("interference")
            elif gap > gap_limit:
                categories.add("excessive_gap")
            else:
                categories.add("within_tolerance")
        reasons = []
        if residuals[0] > gap_tol:
            reasons.append("gap_nonlinearity")
        if residuals[1] > lateral_tol:
            reasons.append("lateral_nonlinearity")
        if len(categories) > 1:
            reasons.append("classification_boundary_crossing")
        if reasons:
            gap_score = residuals[0]/max(gap_tol, 1e-15)
            lateral_score = residuals[1]/max(lateral_tol, 1e-15)
            score = max(gap_score, lateral_score, 1.0 if len(categories) > 1 else 0.0)
            recommended_level = min(levels, max(1, int(math.ceil(math.log(max(score, 1.0), 2))) + 1))
            recommendations.append({
                "source_face": face,
                "source_triangle_index": triangle_index,
                "maximum_gap_residual_mm": residuals[0],
                "maximum_lateral_residual_mm": residuals[1],
                "priority_score": score,
                "recommended_refinement_levels": recommended_level,
                "reasons": reasons
            })
    recommendations.sort(key=lambda item: (-item["priority_score"],
                                             item["source_face"],
                                             item["source_triangle_index"]))
    if len(recommendations) > limit:
        raise ValueError(
            "Refinement plan flags {} triangles, exceeding the configured limit {}.".format(
                len(recommendations), limit))
    return {
        "status": "refinement_recommended" if recommendations else "no_refinement_flagged",
        "flagged_triangle_count": len(recommendations),
        "triangle_count_analyzed": len(grouped),
        "maximum_refinement_levels": levels,
        "maximum_flagged_triangles": limit,
        "maximum_absolute_gap_mm": gap_limit,
        "maximum_lateral_offset_mm": lateral_limit,
        "gap_residual_tolerance_mm": gap_tol,
        "lateral_residual_tolerance_mm": lateral_tol,
        "recommendations": recommendations,
        "method": "seven_point_midpoint_centroid_residual_ranking",
        "is_geometry_refined": False,
        "cad_curvature_recovered": False,
        "limitations": "Recommendations only. Re-tessellate original CAD faces at smaller deflection and rerun opposing-face checks. Existing-mesh subdivision cannot recover curvature absent from the input tessellation; residuals are indicators, not guaranteed error bounds."
    }


def contact_gap_refinement_plan_csv(refinement_plan):
    """Serialize a validated refinement plan for CAD re-tessellation tracking."""
    if not isinstance(refinement_plan, dict):
        raise ValueError("A refinement plan dictionary is required.")
    recommendations = refinement_plan.get("recommendations")
    if not isinstance(recommendations, list):
        raise ValueError("Refinement plan recommendations must be a list.")
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow([
        "source_face", "source_triangle_index",
        "maximum_gap_residual_mm", "maximum_lateral_residual_mm",
        "priority_score", "recommended_refinement_levels", "reasons"
    ])
    seen = set()
    for item in recommendations:
        if not isinstance(item, dict) or item.get("source_face") not in ("first", "second"):
            raise ValueError("Refinement recommendation has an invalid source face.")
        index = item.get("source_triangle_index")
        if isinstance(index, bool) or int(index) != index or int(index) < 0:
            raise ValueError("Refinement recommendation has an invalid triangle index.")
        key = (item["source_face"], int(index))
        if key in seen:
            raise ValueError("Refinement plan contains duplicate triangle recommendations.")
        seen.add(key)
        gap = float(item.get("maximum_gap_residual_mm"))
        lateral = float(item.get("maximum_lateral_residual_mm"))
        score = float(item.get("priority_score"))
        levels = item.get("recommended_refinement_levels")
        reasons = item.get("reasons")
        if (not all(math.isfinite(value) and value >= 0.0
                    for value in (gap, lateral, score)) or
                isinstance(levels, bool) or int(levels) != levels or int(levels) < 1 or
                not isinstance(reasons, list) or not reasons or
                any(not isinstance(reason, str) or not reason for reason in reasons)):
            raise ValueError("Refinement recommendation contains invalid metrics or reasons.")
        writer.writerow([
            item["source_face"], int(index), format(gap, ".12g"),
            format(lateral, ".12g"), format(score, ".12g"),
            int(levels), ";".join(reasons)
        ])
    return output.getvalue()

def _triangle_aabb(triangle):
    return (tuple(min(point[axis] for point in triangle) for axis in range(3)) +
            tuple(max(point[axis] for point in triangle) for axis in range(3)))


def _aabb_overlap(first, second, tolerance):
    return all(first[axis] <= second[axis+3]+tolerance and
               second[axis] <= first[axis+3]+tolerance
               for axis in range(3))


def _triangle_triangles_overlap_sat(first, second, tolerance=1e-9):
    """Conservative triangle-triangle intersection test using 3D SAT axes."""
    first_edges = [_sub(first[(i+1) % 3], first[i]) for i in range(3)]
    second_edges = [_sub(second[(i+1) % 3], second[i]) for i in range(3)]
    first_normal = _cross(first_edges[0], _sub(first[2], first[0]))
    second_normal = _cross(second_edges[0], _sub(second[2], second[0]))
    axes = [first_normal, second_normal]
    for edge_a in first_edges:
        axes.append(_cross(edge_a, first_normal))
        for edge_b in second_edges:
            axes.append(_cross(edge_a, edge_b))
    for edge_b in second_edges:
        axes.append(_cross(edge_b, second_normal))
    scale = max(
        1.0,
        *(_norm(_sub(point, first[0])) for point in first),
        *(_norm(_sub(point, second[0])) for point in second))
    axis_epsilon = 1e-14*scale*scale
    for axis in axes:
        axis_length = _norm(axis)
        if axis_length <= axis_epsilon:
            continue
        unit = tuple(component/axis_length for component in axis)
        first_projection = [_dot(point, unit) for point in first]
        second_projection = [_dot(point, unit) for point in second]
        if (max(first_projection) < min(second_projection)-tolerance or
                max(second_projection) < min(first_projection)-tolerance):
            return False
    return True


def analyze_triangle_mesh_boundaries(vertices_world_mm, triangles,
                                      planarity_tolerance_mm=0.05):
    """Extract indexed boundary loops/chains and quantify their geometry."""
    mesh = _validated_mesh_triangles(
        vertices_world_mm, triangles, "Boundary")
    vertices = [_vec3(point, "Boundary vertex") for point in vertices_world_mm]
    tolerance = float(planarity_tolerance_mm)
    if not math.isfinite(tolerance) or tolerance < 0.0:
        raise ValueError("Boundary planarity tolerance must be finite and non-negative.")
    edge_uses = {}
    for ids in triangles:
        checked = []
        for raw in ids:
            if isinstance(raw, bool):
                raise ValueError("Boundary mesh contains a non-integer index.")
            try:
                value = int(raw)
            except (TypeError, ValueError, OverflowError):
                raise ValueError("Boundary mesh contains a non-integer index.")
            if value != raw or value < 0 or value >= len(vertices):
                raise ValueError("Boundary mesh contains an invalid vertex index.")
            checked.append(value)
        if len(set(checked)) != 3:
            raise ValueError("Boundary mesh triangle repeats a vertex.")
        for a, b in ((checked[0], checked[1]), (checked[1], checked[2]),
                     (checked[2], checked[0])):
            edge = tuple(sorted((a, b)))
            edge_uses[edge] = edge_uses.get(edge, 0)+1
    nonmanifold_edges = [list(edge) for edge, count in edge_uses.items()
                         if count > 2]
    boundary_edges = {edge for edge, count in edge_uses.items() if count == 1}
    adjacency = {}
    for a, b in boundary_edges:
        adjacency.setdefault(a, set()).add(b)
        adjacency.setdefault(b, set()).add(a)
    branch_vertices = sorted(vertex for vertex, neighbours in adjacency.items()
                              if len(neighbours) > 2)
    open_end_vertices = sorted(vertex for vertex, neighbours in adjacency.items()
                               if len(neighbours) == 1)
    unused = set(boundary_edges)
    loops, chains = [], []
    while unused:
        first_edge = min(unused)
        start, current = first_edge
        path = [start, current]
        unused.remove(first_edge)
        previous = start
        closed = False
        while True:
            if current == start:
                closed = True
                break
            options = [neighbour for neighbour in adjacency.get(current, ())
                       if tuple(sorted((current, neighbour))) in unused
                       and neighbour != previous]
            if not options:
                break
            following = min(options)
            unused.remove(tuple(sorted((current, following))))
            path.append(following)
            previous, current = current, following
            if len(path) > len(boundary_edges)+2:
                break
        if closed:
            path = path[:-1]
        points = [vertices[index] for index in path]
        perimeter = sum(_norm(_sub(points[(i+1) % len(points)], points[i]))
                        for i in range(len(points))) if closed and len(points) > 1 else sum(
                            _norm(_sub(points[i+1], points[i]))
                            for i in range(len(points)-1))
        record = {
            "vertex_indices": path,
            "points_world_mm": [list(point) for point in points],
            "edge_count": len(path) if closed else max(0, len(path)-1),
            "perimeter_mm": perimeter,
            "closed": closed
        }
        if closed and len(points) >= 3:
            centroid = tuple(sum(point[axis] for point in points)/len(points)
                             for axis in range(3))
            area_vector = (0.0, 0.0, 0.0)
            for index, point in enumerate(points):
                area_vector = tuple(
                    area_vector[axis] +
                    _cross(_sub(point, centroid),
                           _sub(points[(index+1) % len(points)], centroid))[axis]
                    for axis in range(3))
            area_vector = tuple(component*0.5 for component in area_vector)
            area = _norm(area_vector)
            normal = (None if area <= 1e-15 else
                      tuple(component/(_norm(area_vector)) for component in area_vector))
            max_deviation = (None if normal is None else max(
                abs(_dot(_sub(point, centroid), normal)) for point in points))
            record.update({
                "enclosed_polygon_area_mm2": area,
                "best_fit_plane_centroid_world_mm": list(centroid),
                "polygon_normal_world": (None if normal is None else list(normal)),
                "maximum_planarity_deviation_mm": max_deviation,
                "planarity_within_tolerance": (
                    None if max_deviation is None else max_deviation <= tolerance)
            })
            loops.append(record)
        else:
            chains.append(record)
    status = ("nonmanifold_edges_or_boundary_branches" if nonmanifold_edges or branch_vertices
              else "open_or_incomplete_boundary" if open_end_vertices or chains
              else "closed_boundary_loops" if loops or not boundary_edges
              else "no_boundary_edges")
    return {
        "triangle_count": len(mesh),
        "boundary_edge_count": len(boundary_edges),
        "closed_loop_count": len(loops),
        "open_chain_count": len(chains),
        "closed_loops": loops,
        "open_chains": chains,
        "branch_vertex_indices": branch_vertices,
        "open_end_vertex_indices": open_end_vertices,
        "nonmanifold_edges": nonmanifold_edges,
        "total_closed_loop_perimeter_mm": sum(loop["perimeter_mm"] for loop in loops),
        "planarity_tolerance_mm": tolerance,
        "status": status,
        "method": "indexed_boundary_edge_graph_and_newell_polygon_area",
        "is_exact_brep_boundary_proof": False,
        "limitations": (
            "Boundary loops are extracted from indexed triangle edges. Coincident "
            "geometric vertices with different indices are not welded; loop nesting, "
            "hole orientation, exact CAD wire topology, local edge deviation and "
            "sub-tessellation defects are not proven. Polygon area is a 3D vector-area "
            "measure and planarity is checked against its resulting normal.")
    }


def _closest_point_on_segment(point, first, second):
    direction = _sub(second, first)
    length_squared = _dot(direction, direction)
    if length_squared <= 1e-30:
        return first, 0.0
    fraction = max(0.0, min(1.0, _dot(_sub(point, first), direction)/length_squared))
    return tuple(first[i]+fraction*direction[i] for i in range(3)), fraction


def _loop_sample_points(loop):
    points = [_vec3(point, "Boundary loop point")
              for point in loop.get("points_world_mm", [])]
    if len(points) < 3 or not loop.get("closed"):
        raise ValueError("Boundary loop matching requires closed loops with at least three points.")
    samples = []
    for index, first in enumerate(points):
        second = points[(index+1) % len(points)]
        for fraction in (0.0, 0.25, 0.5, 0.75):
            samples.append(tuple(first[axis]+fraction*(second[axis]-first[axis])
                                 for axis in range(3)))
    return points, samples


def _directed_loop_pair_deviation(source_samples, target_points, normal):
    maximum_lateral = 0.0
    maximum_normal = 0.0
    lateral_sum = 0.0
    normal_sum = 0.0
    for point in source_samples:
        best = None
        for index, first in enumerate(target_points):
            second = target_points[(index+1) % len(target_points)]
            projected_first = _sub(first, tuple(_dot(first, normal)*v for v in normal))
            projected_second = _sub(second, tuple(_dot(second, normal)*v for v in normal))
            projected_point = _sub(point, tuple(_dot(point, normal)*v for v in normal))
            closest_projected, fraction = _closest_point_on_segment(
                projected_point, projected_first, projected_second)
            lateral_delta = _sub(projected_point, closest_projected)
            lateral_distance = _norm(lateral_delta)
            if best is None or lateral_distance < best[0]:
                closest_world = tuple(first[axis]+fraction*(second[axis]-first[axis])
                                      for axis in range(3))
                signed_normal = _dot(_sub(point, closest_world), normal)
                best = (lateral_distance, abs(signed_normal))
        maximum_lateral = max(maximum_lateral, best[0])
        maximum_normal = max(maximum_normal, best[1])
        lateral_sum += best[0]
        normal_sum += best[1]
    count = max(1, len(source_samples))
    return {
        "maximum_lateral_deviation_mm": maximum_lateral,
        "mean_lateral_deviation_mm": lateral_sum/count,
        "maximum_absolute_normal_gap_mm": maximum_normal,
        "mean_absolute_normal_gap_mm": normal_sum/count,
        "sample_count": len(source_samples)
    }


def _minimum_cost_rectangular_assignment(cost_matrix):
    """Return a deterministic minimum-cost one-to-one assignment.

    Assigns every item on the smaller side. The rectangular Hungarian
    algorithm runs in O(min(rows, cols)^2 * max(rows, cols)) time.
    """
    if not cost_matrix:
        return []
    rows = len(cost_matrix)
    columns = len(cost_matrix[0])
    if columns == 0 or any(len(row) != columns for row in cost_matrix):
        raise ValueError("Assignment cost matrix must be non-empty and rectangular.")
    matrix = []
    for row in cost_matrix:
        values = [float(value) for value in row]
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Assignment costs must be finite.")
        matrix.append(values)
    transposed = rows > columns
    if transposed:
        matrix = [list(row) for row in zip(*matrix)]
    n, m = len(matrix), len(matrix[0])
    u = [0.0]*(n+1)
    v = [0.0]*(m+1)
    matched_row = [0]*(m+1)
    predecessor = [0]*(m+1)
    for i in range(1, n+1):
        matched_row[0] = i
        minimum = [float("inf")]*(m+1)
        used = [False]*(m+1)
        column0 = 0
        while True:
            used[column0] = True
            row0 = matched_row[column0]
            delta = float("inf")
            column1 = 0
            for j in range(1, m+1):
                if not used[j]:
                    reduced = matrix[row0-1][j-1]-u[row0]-v[j]
                    if reduced < minimum[j]:
                        minimum[j] = reduced
                        predecessor[j] = column0
                    if minimum[j] < delta:
                        delta, column1 = minimum[j], j
            if not math.isfinite(delta):
                raise ValueError("No finite assignment solution exists.")
            for j in range(m+1):
                if used[j]:
                    u[matched_row[j]] += delta
                    v[j] -= delta
                else:
                    minimum[j] -= delta
            column0 = column1
            if matched_row[column0] == 0:
                break
        while True:
            column1 = predecessor[column0]
            matched_row[column0] = matched_row[column1]
            column0 = column1
            if column0 == 0:
                break
    pairs = []
    for j in range(1, m+1):
        if matched_row[j]:
            row, column = matched_row[j]-1, j-1
            pairs.append((column, row) if transposed else (row, column))
    return sorted(pairs)


def match_shutoff_boundary_loops(first_boundary_analysis, second_boundary_analysis,
                                 reference_normal, maximum_lateral_deviation_mm=0.1,
                                 maximum_normal_gap_mm=0.1):
    """Pair boundary loops by global minimum-cost projected contour deviation."""
    normal = _vec3(reference_normal, "Boundary matching normal")
    length = _norm(normal)
    if abs(length-1.0) > 1e-6:
        raise ValueError("Boundary matching normal must be a unit vector.")
    lateral_limit = float(maximum_lateral_deviation_mm)
    normal_limit = float(maximum_normal_gap_mm)
    if (not math.isfinite(lateral_limit) or lateral_limit < 0.0 or
            not math.isfinite(normal_limit) or normal_limit < 0.0):
        raise ValueError("Boundary matching tolerances must be finite and non-negative.")
    first_loops = first_boundary_analysis.get("closed_loops")
    second_loops = second_boundary_analysis.get("closed_loops")
    if not isinstance(first_loops, list) or not isinstance(second_loops, list):
        raise ValueError("Both boundary analyses must contain closed_loops lists.")
    first_data = [_loop_sample_points(loop) for loop in first_loops]
    second_data = [_loop_sample_points(loop) for loop in second_loops]
    candidates = []
    for first_index, (first_points, first_samples) in enumerate(first_data):
        for second_index, (second_points, second_samples) in enumerate(second_data):
            forward = _directed_loop_pair_deviation(first_samples, second_points, normal)
            reverse = _directed_loop_pair_deviation(second_samples, first_points, normal)
            maximum_lateral = max(
                forward["maximum_lateral_deviation_mm"],
                reverse["maximum_lateral_deviation_mm"])
            maximum_normal = max(
                forward["maximum_absolute_normal_gap_mm"],
                reverse["maximum_absolute_normal_gap_mm"])
            candidates.append({
                "first_loop_index": first_index,
                "second_loop_index": second_index,
                "maximum_lateral_deviation_mm": maximum_lateral,
                "mean_lateral_deviation_mm": 0.5*(
                    forward["mean_lateral_deviation_mm"]+
                    reverse["mean_lateral_deviation_mm"]),
                "maximum_absolute_normal_gap_mm": maximum_normal,
                "mean_absolute_normal_gap_mm": 0.5*(
                    forward["mean_absolute_normal_gap_mm"]+
                    reverse["mean_absolute_normal_gap_mm"]),
                "first_to_second": forward,
                "second_to_first": reverse,
                "perimeter_difference_mm": abs(
                    first_loops[first_index]["perimeter_mm"]-
                    second_loops[second_index]["perimeter_mm"])
            })
    # A greedy edge choice can consume a loop needed by a much better
    # global pairing. Normalize each metric, then solve the complete rectangular
    # assignment. Lateral deviation has highest priority, followed by normal
    # separation and perimeter difference.
    max_lateral_value = max(
        [item["maximum_lateral_deviation_mm"] for item in candidates] or [1.0])
    max_normal_value = max(
        [item["maximum_absolute_normal_gap_mm"] for item in candidates] or [1.0])
    max_perimeter_value = max(
        [item["perimeter_difference_mm"] for item in candidates] or [1.0])
    lateral_scale = max(max_lateral_value, 1e-12)
    normal_scale = max(max_normal_value, 1e-12)
    perimeter_scale = max(max_perimeter_value, 1e-12)
    candidate_lookup = {}
    cost_matrix = []
    for candidate in candidates:
        key = (candidate["first_loop_index"], candidate["second_loop_index"])
        candidate_lookup[key] = candidate
    for first_index in range(len(first_loops)):
        row = []
        for second_index in range(len(second_loops)):
            candidate = candidate_lookup[(first_index, second_index)]
            cost = (
                candidate["maximum_lateral_deviation_mm"]/lateral_scale +
                1e-3*candidate["maximum_absolute_normal_gap_mm"]/normal_scale +
                1e-6*candidate["perimeter_difference_mm"]/perimeter_scale)
            row.append(cost)
        cost_matrix.append(row)
    assignments = (_minimum_cost_rectangular_assignment(cost_matrix)
                   if first_loops and second_loops else [])
    used_first, used_second, matches = set(), set(), []
    for first_index, second_index in assignments:
        candidate = candidate_lookup[(first_index, second_index)]
        used_first.add(first_index)
        used_second.add(second_index)
        lateral_ok = candidate["maximum_lateral_deviation_mm"] <= lateral_limit
        normal_ok = candidate["maximum_absolute_normal_gap_mm"] <= normal_limit
        candidate["status"] = ("within_tolerance" if lateral_ok and normal_ok
                               else "boundary_mismatch")
        candidate["lateral_tolerance_passed"] = lateral_ok
        candidate["normal_gap_tolerance_passed"] = normal_ok
        candidate["assignment_cost"] = cost_matrix[first_index][second_index]
        matches.append(candidate)
    unmatched_first = sorted(set(range(len(first_loops)))-used_first)
    unmatched_second = sorted(set(range(len(second_loops)))-used_second)
    mismatch_count = sum(1 for item in matches if item["status"] != "within_tolerance")
    return {
        "status": ("no_closed_boundary_loops" if not first_loops and not second_loops
                   else "unmatched_boundary_loops" if unmatched_first or unmatched_second
                   else "boundary_mismatch" if mismatch_count
                   else "all_boundary_loops_matched_within_tolerance"),
        "matches": matches,
        "unmatched_first_loop_indices": unmatched_first,
        "unmatched_second_loop_indices": unmatched_second,
        "matched_loop_count": len(matches),
        "boundary_mismatch_count": mismatch_count,
        "maximum_lateral_deviation_tolerance_mm": lateral_limit,
        "maximum_normal_gap_tolerance_mm": normal_limit,
        "method": "hungarian_global_minimum_cost_one_to_one_symmetric_projected_polyline_sampling",
        "assignment_objective": "normalized_weighted_sum_lateral_1_normal_1e-3_perimeter_1e-6",
        "is_exact_brep_wire_correspondence_proof": False,
        "limitations": (
            "Matching is a global minimum-cost one-to-one assignment based on sampled polyline "
            "deviation in the plane normal to the reference direction. It does not "
            "prove exact B-rep wire correspondence, loop nesting/orientation, or "
            "continuous Hausdorff distance between unsampled CAD curves.")
    }


def analyze_triangle_mesh_self_intersections(
        vertices_world_mm, triangles, tolerance_mm=1e-8,
        maximum_candidate_pairs=200000, include_topological_neighbors=False):
    """Screen a triangle mesh for non-neighbour triangle intersections.

    A sweep over triangle AABBs prunes distant pairs before a 3D separating-axis
    test. Pairs sharing indexed vertices are classified as topological neighbours
    and excluded by default because their common edge/vertex is expected.
    """
    mesh = _validated_mesh_triangles(
        vertices_world_mm, triangles, "Self-intersection")
    tolerance = float(tolerance_mm)
    if not math.isfinite(tolerance) or tolerance < 0.0:
        raise ValueError("Intersection tolerance must be finite and non-negative.")
    if (isinstance(maximum_candidate_pairs, bool) or
            int(maximum_candidate_pairs) != maximum_candidate_pairs or
            int(maximum_candidate_pairs) < 1):
        raise ValueError("Maximum candidate-pair budget must be a positive integer.")
    budget = int(maximum_candidate_pairs)
    if not isinstance(include_topological_neighbors, bool):
        raise ValueError("include_topological_neighbors must be boolean.")
    ids_by_triangle = []
    for index, triangle in enumerate(triangles):
        ids = []
        for raw in triangle:
            if isinstance(raw, bool):
                raise ValueError("Triangle {} has a non-integer vertex index.".format(index))
            try:
                value = int(raw)
            except (TypeError, ValueError, OverflowError):
                raise ValueError("Triangle {} has a non-integer vertex index.".format(index))
            if value != raw or value < 0 or value >= len(vertices_world_mm):
                raise ValueError("Triangle {} has an invalid vertex index.".format(index))
            ids.append(value)
        if len(set(ids)) != 3:
            raise ValueError("Triangle {} repeats a vertex index.".format(index))
        ids_by_triangle.append(tuple(ids))
    bounds = [_triangle_aabb(triangle) for triangle in mesh]
    order = sorted(range(len(mesh)), key=lambda index: bounds[index][0])
    active = []
    candidate_count = 0
    tested_count = 0
    intersections = []
    neighbour_contacts = []
    for current in order:
        current_bounds = bounds[current]
        active = [other for other in active
                  if bounds[other][3] >= current_bounds[0]-tolerance]
        for other in active:
            if not _aabb_overlap(current_bounds, bounds[other], tolerance):
                continue
            candidate_count += 1
            if candidate_count > budget:
                raise ValueError(
                    "Self-intersection candidate-pair budget exceeded ({}). "
                    "Use a coarser mesh or explicitly raise the reviewed budget.".format(
                        budget))
            shared = sorted(set(ids_by_triangle[current]).intersection(
                ids_by_triangle[other]))
            if shared and not include_topological_neighbors:
                continue
            tested_count += 1
            if _triangle_triangles_overlap_sat(
                    mesh[current], mesh[other], tolerance):
                record = {
                    "triangle_indices": [min(other, current), max(other, current)],
                    "shared_vertex_indices": shared,
                    "topologically_adjacent": bool(shared),
                    "classification": ("topological_neighbour_contact" if shared
                                       else "non_adjacent_triangle_intersection")
                }
                if shared:
                    neighbour_contacts.append(record)
                else:
                    intersections.append(record)
        active.append(current)
    return {
        "triangle_count": len(mesh),
        "candidate_pair_count": candidate_count,
        "tested_pair_count": tested_count,
        "intersection_count": len(intersections),
        "intersections": intersections,
        "topological_neighbour_contact_count": len(neighbour_contacts),
        "topological_neighbour_contacts": neighbour_contacts,
        "status": "self_intersections_detected" if intersections else "no_non_adjacent_intersections_detected",
        "method": "sweep_aabb_broad_phase_3d_triangle_sat",
        "tolerance_mm": tolerance,
        "topological_neighbours_included_in_intersection_test": include_topological_neighbors,
        "is_exact_brep_proof": False,
        "limitations": (
            "This is a triangulated-mesh intersection screen. Indexed topological "
            "neighbours are excluded by default, so folded overlap between adjacent "
            "facets may be missed; duplicated geometric vertices with different indices "
            "are not treated as neighbours. Tolerance and tessellation affect results. "
            "No exact OpenCascade B-rep self-intersection proof is provided.")
    }


def analyze_opposing_contact_meshes(
        first_vertices_world_mm, first_triangles, second_vertices_world_mm,
        second_triangles, reference_normal, maximum_gap_mm=0.1,
        maximum_lateral_offset_mm=0.1, maximum_triangles_per_face=2000):
    """Screen two triangulated contact faces using symmetric nearest-triangle samples.

    Reports signed normal gap and tangential nearest-point offset in both
    directions. This is a sampled proximity screen, not continuous contact FEA
    or proof that the surfaces are globally paired without unsampled defects.
    """
    normal = _vec3(reference_normal, "Reference normal")
    normal_length = _norm(normal)
    if abs(normal_length-1.0) > 1e-6:
        raise ValueError("Reference normal must be a unit vector.")
    max_gap = float(maximum_gap_mm)
    max_lateral = float(maximum_lateral_offset_mm)
    if not math.isfinite(max_gap) or max_gap < 0.0:
        raise ValueError("Maximum gap must be finite and non-negative.")
    if not math.isfinite(max_lateral) or max_lateral < 0.0:
        raise ValueError("Maximum lateral offset must be finite and non-negative.")
    triangle_limit = int(maximum_triangles_per_face)
    if isinstance(maximum_triangles_per_face, bool) or triangle_limit != maximum_triangles_per_face or triangle_limit < 1:
        raise ValueError("Maximum triangles per face must be a positive integer.")
    if len(first_triangles) > triangle_limit or len(second_triangles) > triangle_limit:
        raise ValueError(
            "Opposing-face mesh exceeds the {}-triangle-per-face screening limit; "
            "increase tessellation deflection or call the API with an explicitly reviewed limit.".format(
                triangle_limit))
    first = _validated_mesh_triangles(first_vertices_world_mm, first_triangles, "First")
    second = _validated_mesh_triangles(second_vertices_world_mm, second_triangles, "Second")
    samples_per_triangle = 7

    def triangle_samples(triangle):
        a, b, c = triangle
        return [a, b, c,
                tuple((a[i]+b[i])*0.5 for i in range(3)),
                tuple((b[i]+c[i])*0.5 for i in range(3)),
                tuple((c[i]+a[i])*0.5 for i in range(3)),
                tuple((a[i]+b[i]+c[i])/3.0 for i in range(3))]

    def directed(source, target, source_is_first):
        signed_gaps, distances, lateral_offsets, samples = [], [], [], []
        tree = _build_triangle_bvh(target)
        visited_total = 0
        tested_total = 0
        for triangle_index, triangle in enumerate(source):
            triangle_area = 0.5 * _norm(_cross(
                _sub(triangle[1], triangle[0]),
                _sub(triangle[2], triangle[0])))
            for sample_index, point in enumerate(triangle_samples(triangle)):
                closest, distance, visited, tested = _nearest_triangle_bvh(point, tree)
                visited_total += visited
                tested_total += tested
                delta = _sub(closest, point)
                nearest_projection = _dot(delta, normal)
                nearest_signed = nearest_projection if source_is_first else -nearest_projection
                nearest_lateral = _norm(_sub(
                    delta, tuple(nearest_projection*normal[i] for i in range(3))))
                ray_hits, ray_nodes, ray_tests = _normal_ray_hits(point, normal, tree)
                visited_total += ray_nodes
                tested_total += ray_tests
                ray_hit = (None if not ray_hits else ray_hits[0]["point_world_mm"])
                ray_signed_reference = (None if not ray_hits else
                                        ray_hits[0]["signed_gap_reference_mm"])
                if ray_hits:
                    signed = ray_signed_reference if source_is_first else -ray_signed_reference
                    lateral = 0.0
                    gap_method = "bidirectional_normal_ray_intersection"
                else:
                    signed = nearest_signed
                    lateral = nearest_lateral
                    gap_method = "nearest_point_projection_fallback_no_normal_ray_hit"
                signed_ray_intersections = [{
                    "signed_gap_mm": (
                        item["signed_gap_reference_mm"] if source_is_first
                        else -item["signed_gap_reference_mm"]),
                    "point_world_mm": item["point_world_mm"],
                    "opposing_triangle_indices": item["triangle_indices"]
                } for item in ray_hits]
                signed_gaps.append(signed)
                distances.append(distance)
                lateral_offsets.append(lateral)
                samples.append({
                    "source_face": "first" if source_is_first else "second",
                    "source_triangle_index": triangle_index,
                    "source_triangle_area_mm2": triangle_area,
                    "sample_index": sample_index,
                    "source_point_world_mm": list(point),
                    "nearest_point_world_mm": list(closest),
                    "signed_gap_mm": signed,
                    "nearest_distance_mm": distance,
                    "lateral_offset_mm": lateral,
                    "reference_normal_world_mm": list(normal),
                    "normal_ray_hit": ray_hit is not None,
                    "normal_ray_hit_point_world_mm": (None if ray_hit is None else list(ray_hit)),
                    "normal_ray_signed_gap_mm": (
                        None if ray_hit is None else
                        (ray_signed_reference if source_is_first else -ray_signed_reference)),
                    "normal_ray_intersection_count": len(ray_hits),
                    "normal_ray_multiple_hits": len(ray_hits) > 1,
                    "normal_ray_intersections": signed_ray_intersections,
                    "nearest_point_projection_signed_gap_mm": nearest_signed,
                    "nearest_point_lateral_offset_mm": nearest_lateral,
                    "gap_measurement_method": gap_method
                })
        return signed_gaps, distances, lateral_offsets, samples, visited_total, tested_total

    first_to_second = directed(first, second, True)
    second_to_first = directed(second, first, False)
    gaps = first_to_second[0] + second_to_first[0]
    distances = first_to_second[1] + second_to_first[1]
    lateral = first_to_second[2] + second_to_first[2]
    sample_records = first_to_second[3] + second_to_first[3]
    minimum_gap, maximum_gap = min(gaps), max(gaps)
    max_distance, max_lateral_found = max(distances), max(lateral)
    gap_spread = maximum_gap-minimum_gap
    sorted_abs_gaps = sorted(abs(value) for value in gaps)
    percentile_index = 0.95*(len(sorted_abs_gaps)-1)
    lower_index = int(math.floor(percentile_index))
    upper_index = int(math.ceil(percentile_index))
    fraction = percentile_index-lower_index
    p95_abs_gap = sorted_abs_gaps[lower_index]*(1.0-fraction) + sorted_abs_gaps[upper_index]*fraction
    minimum_sample = sample_records[gaps.index(minimum_gap)]
    maximum_sample = sample_records[gaps.index(maximum_gap)]
    signed_consistent = minimum_gap >= -max_gap
    gap_ok = minimum_gap >= -max_gap and maximum_gap <= max_gap
    lateral_ok = max_lateral_found <= max_lateral
    area_statistics = summarize_contact_gap_area(
        sample_records, max_gap, max_lateral)
    interpolated_area_statistics = summarize_contact_gap_interpolated_area(
        sample_records, max_gap, max_lateral)
    return {
        "surface_pair_status": "within_tolerance" if gap_ok and lateral_ok else "mismatch_or_interference",
        "surface_pair_passed": gap_ok and lateral_ok,
        "sample_count": len(gaps),
        "samples_per_triangle": samples_per_triangle,
        "gap_samples": sample_records,
        "area_statistics": area_statistics,
        "interpolated_area_statistics": interpolated_area_statistics,
        "bvh_node_visits": first_to_second[4]+second_to_first[4],
        "bvh_triangle_tests": first_to_second[5]+second_to_first[5],
        "nearest_search_method": "median_split_aabb_bvh",
        "normal_ray_search_method": "bidirectional_moller_trumbore_bvh",
        "normal_ray_hit_count": sum(1 for sample in sample_records if sample["normal_ray_hit"]),
        "normal_ray_fallback_count": sum(1 for sample in sample_records if not sample["normal_ray_hit"]),
        "normal_ray_multiple_hit_sample_count": sum(
            1 for sample in sample_records if sample["normal_ray_multiple_hits"]),
        "normal_ray_intersection_total_count": sum(
            sample["normal_ray_intersection_count"] for sample in sample_records),
        "maximum_triangles_per_face": triangle_limit,
        "minimum_signed_gap_mm": minimum_gap,
        "maximum_signed_gap_mm": maximum_gap,
        "mean_signed_gap_mm": sum(gaps)/len(gaps),
        "signed_gap_spread_mm": gap_spread,
        "p95_absolute_gap_mm": p95_abs_gap,
        "minimum_gap_sample": minimum_sample,
        "maximum_gap_sample": maximum_sample,
        "maximum_nearest_surface_distance_mm": max_distance,
        "maximum_lateral_offset_mm": max_lateral_found,
        "maximum_allowed_absolute_gap_mm": max_gap,
        "maximum_allowed_lateral_offset_mm": max_lateral,
        "signed_gap_consistent_with_reference_normal": signed_consistent,
        "surface_pair_method": "symmetric_vertex_edge_midpoint_centroid_normal_ray_with_nearest_projection_fallback",
        "surface_pair_is_exact_proof": False,
        "limitations": "Bidirectional normal rays are intersected against triangulated opposing faces; when neither ray hits, nearest-point projection is used and explicitly tagged. This is still a sampled tessellated-mesh screen, not exact B-rep intersection, continuous gap proof, pressure, friction, or contact mechanics. Results depend on mesh density and can miss unsampled local defects."
    }



def refine_contact_gap_samples_locally(
        gap_samples, refinement_plan, maximum_generated_triangles=20000,
        maximum_level=4, maximum_absolute_gap_mm=0.1,
        maximum_lateral_offset_mm=0.1):
    """Subdivide flagged source facets and resample against the opposite mesh.

    This is local *mesh diagnostic sampling* only. It refines the piecewise
    planar input triangles and nearest-point sampling; it cannot recover CAD
    curvature missing from the original tessellation.
    """
    if not isinstance(refinement_plan, dict):
        raise ValueError("A refinement-plan dictionary is required.")
    budget = int(maximum_generated_triangles)
    levels = int(maximum_level)
    gap_limit = float(maximum_absolute_gap_mm)
    lateral_limit = float(maximum_lateral_offset_mm)
    if not math.isfinite(gap_limit) or gap_limit < 0.0:
        raise ValueError("Local refinement gap limit must be finite and non-negative.")
    if not math.isfinite(lateral_limit) or lateral_limit < 0.0:
        raise ValueError("Local refinement lateral limit must be finite and non-negative.")
    if (isinstance(maximum_generated_triangles, bool) or
            budget != maximum_generated_triangles or budget < 1):
        raise ValueError("Generated triangle budget must be a positive integer.")
    if (isinstance(maximum_level, bool) or levels != maximum_level or
            levels < 1 or levels > 8):
        raise ValueError("Maximum local refinement level must be from 1 to 8.")

    grouped = {}
    normals = {}
    for sample in gap_samples:
        face = sample.get("source_face")
        index = sample.get("source_triangle_index")
        local = sample.get("sample_index")
        if face not in ("first", "second"):
            raise ValueError("Local refinement sample has an invalid source face.")
        if isinstance(index, bool) or int(index) != index or int(index) < 0:
            raise ValueError("Local refinement sample has an invalid triangle index.")
        if isinstance(local, bool) or int(local) != local or int(local) not in range(7):
            raise ValueError("Local refinement sample has an invalid local sample index.")
        key = (face, int(index))
        if key not in grouped:
            grouped[key] = {}
        if int(local) in grouped[key]:
            raise ValueError("Local refinement contains duplicate source samples.")
        grouped[key][int(local)] = _vec3(
            sample["source_point_world_mm"], "Local refinement source point")
        normal = _vec3(sample.get("reference_normal_world_mm"),
                       "Local refinement reference normal")
        if abs(_norm(normal)-1.0) > 1e-6:
            raise ValueError("Local refinement reference normal must be a unit vector.")
        if key in normals and _norm(_sub(normal, normals[key])) > 1e-9:
            raise ValueError("Reference normal changes within a source triangle.")
        normals[key] = normal

    source_triangles = {"first": {}, "second": {}}
    for (face, index), values in grouped.items():
        if set(values) != set(range(7)):
            raise ValueError("Every source triangle needs all seven original samples.")
        source_triangles[face][index] = (values[0], values[1], values[2])

    recommendations = refinement_plan.get("recommendations")
    if not isinstance(recommendations, list):
        raise ValueError("Refinement plan recommendations must be a list.")
    requested = []
    for item in recommendations:
        face, index = item.get("source_face"), item.get("source_triangle_index")
        if face not in ("first", "second") or isinstance(index, bool) or int(index) != index:
            raise ValueError("Refinement plan contains an invalid triangle reference.")
        index = int(index)
        if index not in source_triangles[face]:
            raise ValueError("Refinement plan references a missing source triangle.")
        level = int(item.get("recommended_refinement_levels", 1))
        if level < 1:
            raise ValueError("Recommended refinement levels must be positive.")
        requested.append((face, index, min(level, levels)))
    requested.sort(key=lambda item: (item[0], item[1]))

    generated_count = sum(4 ** level for _, _, level in requested)
    if generated_count > budget:
        raise ValueError(
            "Local refinement requires {} child triangles, exceeding budget {}.".format(
                generated_count, budget))

    target_meshes = {}
    for face in ("first", "second"):
        target = [triangle for _, triangle in sorted(
            source_triangles["second" if face == "first" else "first"].items())]
        target_meshes[face] = _build_triangle_bvh(target)

    def midpoint(a, b):
        return tuple((a[axis]+b[axis])*0.5 for axis in range(3))

    def split(triangle):
        a, b, c = triangle
        ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
        return ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))

    def sample_points(triangle):
        a, b, c = triangle
        return (a, b, c, midpoint(a, b), midpoint(b, c),
                midpoint(c, a),
                tuple((a[axis]+b[axis]+c[axis])/3.0 for axis in range(3)))

    output = []
    for face, original_index, level in requested:
        opposite_face = "second" if face == "first" else "first"
        tree = target_meshes[face]
        normal = normals[(face, original_index)]
        frontier = [(source_triangles[face][original_index], "")]
        for _ in range(level):
            frontier = [(child, path + str(child_index))
                        for triangle, path in frontier
                        for child_index, child in enumerate(split(triangle))]
        for refined_index, (triangle, path) in enumerate(frontier):
            area = 0.5*_norm(_cross(_sub(triangle[1], triangle[0]),
                                    _sub(triangle[2], triangle[0])))
            for sample_index, point in enumerate(sample_points(triangle)):
                closest, distance, _, _ = _nearest_triangle_bvh(point, tree)
                delta = _sub(closest, point)
                raw_projection = _dot(delta, normal)
                nearest_signed = raw_projection if face == "first" else -raw_projection
                nearest_lateral = _norm(_sub(
                    delta, tuple(raw_projection*normal[i] for i in range(3))))
                ray_hits, _, _ = _normal_ray_hits(point, normal, tree)
                ray_hit = (None if not ray_hits else ray_hits[0]["point_world_mm"])
                ray_signed_reference = (None if not ray_hits else
                                        ray_hits[0]["signed_gap_reference_mm"])
                if ray_hits:
                    signed = ray_signed_reference if face == "first" else -ray_signed_reference
                    lateral = 0.0
                    gap_method = "bidirectional_normal_ray_intersection"
                else:
                    signed = nearest_signed
                    lateral = nearest_lateral
                    gap_method = "nearest_point_projection_fallback_no_normal_ray_hit"
                signed_ray_intersections = [{
                    "signed_gap_mm": (
                        item["signed_gap_reference_mm"] if face == "first"
                        else -item["signed_gap_reference_mm"]),
                    "point_world_mm": item["point_world_mm"],
                    "opposing_triangle_indices": item["triangle_indices"]
                } for item in ray_hits]
                if lateral > lateral_limit:
                    classification = "lateral_mismatch"
                elif signed < -gap_limit:
                    classification = "interference"
                elif signed > gap_limit:
                    classification = "excessive_gap"
                else:
                    classification = "within_tolerance"
                output.append({
                    "source_face": face,
                    "source_triangle_index": original_index,
                    "refined_triangle_index": refined_index,
                    "refinement_path": path,
                    "refinement_level": level,
                    "sample_index": sample_index,
                    "source_triangle_area_mm2": area,
                    "sample_area_attribution_mm2": area/7.0,
                    "source_point_world_mm": list(point),
                    "nearest_point_world_mm": list(closest),
                    "signed_gap_mm": signed,
                    "nearest_distance_mm": distance,
                    "lateral_offset_mm": lateral,
                    "nearest_point_projection_signed_gap_mm": nearest_signed,
                    "nearest_point_lateral_offset_mm": nearest_lateral,
                    "normal_ray_hit": ray_hit is not None,
                    "normal_ray_hit_point_world_mm": (None if ray_hit is None else list(ray_hit)),
                    "normal_ray_intersection_count": len(ray_hits),
                    "normal_ray_multiple_hits": len(ray_hits) > 1,
                    "normal_ray_intersections": signed_ray_intersections,
                    "gap_measurement_method": gap_method,
                    "classification": classification,
                    "nearest_search_method": "original_opposing_mesh_bvh"
                })
    return {
        "status": "locally_resampled" if output else "no_local_refinement_requested",
        "refined_sample_count": len(output),
        "generated_triangle_count": generated_count,
        "normal_ray_hit_count": sum(1 for row in output if row["normal_ray_hit"]),
        "normal_ray_fallback_count": sum(1 for row in output if not row["normal_ray_hit"]),
        "normal_ray_multiple_hit_sample_count": sum(
            1 for row in output if row["normal_ray_multiple_hits"]),
        "normal_ray_intersection_total_count": sum(
            row["normal_ray_intersection_count"] for row in output),
        "maximum_generated_triangles": budget,
        "maximum_level": levels,
        "classification_counts": {
            category: sum(1 for row in output if row["classification"] == category)
            for category in ("interference", "within_tolerance",
                             "excessive_gap", "lateral_mismatch")
        },
        "maximum_absolute_gap_mm": gap_limit,
        "maximum_lateral_offset_mm": lateral_limit,
        "refined_samples": output,
        "method": "recursive_four_way_subdivision_and_opposing_mesh_bvh",
        "cad_curvature_recovered": False,
        "is_exact_surface_refinement": False,
        "limitations": "Only flagged input planar triangles are subdivided. Opposing nearest-point searches still use the original opposing mesh; this does not recover omitted CAD curvature or constitute exact B-rep gap analysis."
    }



def local_contact_gap_refinement_csv(local_refinement):
    """Export locally resampled contact-gap points as a portable CSV file."""
    if not isinstance(local_refinement, dict):
        raise ValueError("Local refinement result must be a dictionary.")
    samples = local_refinement.get("refined_samples")
    if not isinstance(samples, list):
        raise ValueError("Local refinement result has no sample list.")
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow([
        "source_face", "source_triangle_index", "refined_triangle_index",
        "refinement_path", "refinement_level", "sample_index",
        "source_triangle_area_mm2", "sample_area_attribution_mm2",
        "source_x_mm", "source_y_mm", "source_z_mm",
        "nearest_x_mm", "nearest_y_mm", "nearest_z_mm",
        "signed_gap_mm", "nearest_distance_mm", "lateral_offset_mm",
        "classification", "nearest_point_projection_signed_gap_mm",
        "nearest_point_lateral_offset_mm", "normal_ray_hit",
        "normal_ray_hit_x_mm", "normal_ray_hit_y_mm", "normal_ray_hit_z_mm",
        "gap_measurement_method", "normal_ray_intersection_count",
        "normal_ray_multiple_hits", "normal_ray_intersections_json"
    ])
    for index, sample in enumerate(samples):
        try:
            source = _vec3(sample["source_point_world_mm"], "CSV source point")
            nearest = _vec3(sample["nearest_point_world_mm"], "CSV nearest point")
            numeric = [
                float(sample["source_triangle_area_mm2"]),
                float(sample["sample_area_attribution_mm2"]),
                float(sample["signed_gap_mm"]),
                float(sample["nearest_distance_mm"]),
                float(sample["lateral_offset_mm"])
            ]
            if not all(math.isfinite(value) for value in numeric):
                raise ValueError("non-finite numeric value")
            if sample["source_face"] not in ("first", "second"):
                raise ValueError("invalid source face")
            nearest_projection_gap = float(
                sample["nearest_point_projection_signed_gap_mm"])
            nearest_projection_lateral = float(
                sample["nearest_point_lateral_offset_mm"])
            ray_hit = sample["normal_ray_hit"]
            if not isinstance(ray_hit, bool):
                raise ValueError("normal-ray hit flag must be boolean")
            ray_point = sample.get("normal_ray_hit_point_world_mm")
            ray_coordinates = ([None, None, None] if ray_point is None else
                               list(_vec3(ray_point, "CSV normal-ray hit point")))
            if not math.isfinite(nearest_projection_gap) or not math.isfinite(nearest_projection_lateral) or nearest_projection_lateral < 0.0:
                raise ValueError("invalid nearest-point projection metrics")
            row = [
                sample["source_face"], int(sample["source_triangle_index"]),
                int(sample["refined_triangle_index"]), str(sample["refinement_path"]),
                int(sample["refinement_level"]), int(sample["sample_index"])
            ] + numeric[:2] + list(source) + list(nearest) + numeric[2:] + [
                sample["classification"], nearest_projection_gap,
                nearest_projection_lateral, ray_hit
            ] + ray_coordinates + [
                sample["gap_measurement_method"],
                int(sample["normal_ray_intersection_count"]),
                bool(sample["normal_ray_multiple_hits"]),
                json.dumps(sample["normal_ray_intersections"],
                           sort_keys=True, separators=(",", ":"))
            ]
            writer.writerow(["{:.12g}".format(value) if isinstance(value, float)
                             else value for value in row])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Local refinement CSV row {} is malformed: {}".format(index, exc))
    return output.getvalue()


def analyze_opposing_contact_meshes_adaptive(
        first_face_tessellator, second_face_tessellator, initial_deflection_mm,
        reference_normal, maximum_gap_mm=0.1, maximum_lateral_offset_mm=0.1,
        gap_residual_tolerance_mm=0.01, lateral_residual_tolerance_mm=0.01,
        maximum_refinement_passes=3, deflection_reduction_factor=0.5,
        maximum_triangles_per_face=2000, maximum_flagged_triangles=10000,
        area_fraction_change_tolerance_percentage_points=1.0):
    """Re-tessellate both CAD faces at progressively finer deflections.

    Convergence requires both within-mesh interpolation checks and stable
    summary metrics between consecutive tessellations. Tessellator callbacks
    receive a linear deflection in mm and return (vertices, triangles).
    """
    if not callable(first_face_tessellator) or not callable(second_face_tessellator):
        raise ValueError("Both CAD face tessellator callbacks are required.")
    deflection = float(initial_deflection_mm)
    if not math.isfinite(deflection) or deflection <= 0.0:
        raise ValueError("Initial tessellation deflection must be finite and positive.")
    gap_tolerance = float(gap_residual_tolerance_mm)
    lateral_tolerance = float(lateral_residual_tolerance_mm)
    area_tolerance = float(area_fraction_change_tolerance_percentage_points)
    if (not math.isfinite(gap_tolerance) or gap_tolerance < 0.0 or
            not math.isfinite(lateral_tolerance) or lateral_tolerance < 0.0 or
            not math.isfinite(area_tolerance) or area_tolerance < 0.0):
        raise ValueError("Residual and area-change tolerances must be finite and non-negative.")
    factor = float(deflection_reduction_factor)
    if not math.isfinite(factor) or not 0.0 < factor < 1.0:
        raise ValueError("Deflection reduction factor must be strictly between zero and one.")
    if (isinstance(maximum_refinement_passes, bool) or
            int(maximum_refinement_passes) != maximum_refinement_passes or
            int(maximum_refinement_passes) < 0 or int(maximum_refinement_passes) > 8):
        raise ValueError("Maximum refinement passes must be an integer from zero to eight.")
    if (isinstance(maximum_flagged_triangles, bool) or
            int(maximum_flagged_triangles) != maximum_flagged_triangles or
            int(maximum_flagged_triangles) < 1):
        raise ValueError("Maximum flagged triangles must be a positive integer.")

    history = []
    final_result = None
    final_plan = None
    previous_metrics = None
    for pass_index in range(int(maximum_refinement_passes) + 1):
        try:
            first_vertices, first_triangles = first_face_tessellator(deflection)
            second_vertices, second_triangles = second_face_tessellator(deflection)
        except Exception as exc:
            raise ValueError("CAD face tessellation failed at deflection {:.9g} mm: {}".format(
                deflection, exc))
        result = analyze_opposing_contact_meshes(
            first_vertices, first_triangles, second_vertices, second_triangles,
            reference_normal, maximum_gap_mm, maximum_lateral_offset_mm,
            maximum_triangles_per_face)
        stats = result["interpolated_area_statistics"]
        plan = plan_contact_gap_mesh_refinement(
            result["gap_samples"], maximum_gap_mm, maximum_lateral_offset_mm,
            gap_tolerance, lateral_tolerance,
            maximum_flagged_triangles=maximum_flagged_triangles)
        gap_residual = float(stats["maximum_gap_interpolation_residual_mm"])
        lateral_residual = float(stats["maximum_lateral_interpolation_residual_mm"])
        residuals_within_limits = (gap_residual <= gap_tolerance and
                                   lateral_residual <= lateral_tolerance)
        no_flagged_triangles = plan["flagged_triangle_count"] == 0
        area_percentages = stats["classification_interpolated_area_percent"]
        current_metrics = {
            "minimum_signed_gap_mm": result["minimum_signed_gap_mm"],
            "maximum_signed_gap_mm": result["maximum_signed_gap_mm"],
            "mean_signed_gap_mm": result["mean_signed_gap_mm"],
            "maximum_lateral_offset_mm": result["maximum_lateral_offset_mm"],
            "classification_area_percent": dict(area_percentages)
        }
        if previous_metrics is None:
            gap_metric_change = None
            lateral_metric_change = None
            area_metric_change = None
            inter_pass_stable = False
        else:
            gap_metric_change = max(
                abs(current_metrics[key]-previous_metrics[key])
                for key in ("minimum_signed_gap_mm", "maximum_signed_gap_mm",
                            "mean_signed_gap_mm"))
            lateral_metric_change = abs(
                current_metrics["maximum_lateral_offset_mm"] -
                previous_metrics["maximum_lateral_offset_mm"])
            area_metric_change = max(
                abs(current_metrics["classification_area_percent"][key] -
                    previous_metrics["classification_area_percent"][key])
                for key in ("interference", "within_tolerance",
                            "excessive_gap", "lateral_mismatch"))
            inter_pass_stable = (
                gap_metric_change <= gap_tolerance and
                lateral_metric_change <= lateral_tolerance and
                area_metric_change <= area_tolerance)
        history.append({
            "pass_index": pass_index,
            "tessellation_deflection_mm": deflection,
            "first_triangle_count": len(first_triangles),
            "second_triangle_count": len(second_triangles),
            "sample_count": result["sample_count"],
            "maximum_gap_interpolation_residual_mm": gap_residual,
            "maximum_lateral_interpolation_residual_mm": lateral_residual,
            "flagged_triangle_count": plan["flagged_triangle_count"],
            "residuals_within_limits": residuals_within_limits,
            "no_flagged_triangles": no_flagged_triangles,
            "maximum_gap_metric_change_mm": gap_metric_change,
            "maximum_lateral_metric_change_mm": lateral_metric_change,
            "maximum_classification_area_change_percentage_points": area_metric_change,
            "inter_pass_metrics_stable": inter_pass_stable
        })
        final_result, final_plan = result, plan
        if residuals_within_limits and no_flagged_triangles and inter_pass_stable:
            status = "converged"
            break
        if pass_index >= int(maximum_refinement_passes):
            status = ("insufficient_passes_for_comparison" if previous_metrics is None
                      else "maximum_refinement_passes_reached")
            break
        previous_metrics = current_metrics
        deflection *= factor

    return {
        "status": status,
        "converged": status == "converged",
        "initial_deflection_mm": float(initial_deflection_mm),
        "final_deflection_mm": history[-1]["tessellation_deflection_mm"],
        "deflection_reduction_factor": factor,
        "maximum_refinement_passes": int(maximum_refinement_passes),
        "gap_residual_tolerance_mm": gap_tolerance,
        "lateral_residual_tolerance_mm": lateral_tolerance,
        "area_fraction_change_tolerance_percentage_points": area_tolerance,
        "history": history,
        "refinement_plan": final_plan,
        "result": final_result,
        "method": "iterative_original_cad_face_retessellation_with_residual_and_interpass_checks",
        "is_exact_geometry_convergence_proof": False,
        "limitations": "Convergence means only that finite sampled interpolation residuals, sampled classification checks and successive summary metrics meet configured criteria. Tessellation deflection is not a guaranteed global distance bound; nearest-point correspondence can change discontinuously. CAD placement and face tessellation behavior must be verified in the target FreeCAD runtime."
    }


def transform_contact_mesh_vertices(vertices, triangles, transform_point):
    """Apply an explicit CAD object-placement transform to mesh vertices.

    Triangle connectivity is preserved. The caller is responsible for ensuring
    the input vertices are in object-local coordinates and the transform maps
    them to the common world coordinate system used by the opposing face.
    """
    if not callable(transform_point):
        raise ValueError("A callable point transform is required.")
    transformed = []
    for index, vertex in enumerate(vertices):
        if len(vertex) != 3:
            raise ValueError("Mesh vertex {} must contain three coordinates.".format(index))
        point = tuple(float(value) for value in vertex)
        if not all(math.isfinite(value) for value in point):
            raise ValueError("Mesh vertex coordinates must be finite.")
        try:
            mapped = transform_point(point)
            mapped = tuple(float(value) for value in mapped)
        except Exception as exc:
            raise ValueError("Mesh vertex transform failed at index {}: {}".format(index, exc))
        if len(mapped) != 3 or not all(math.isfinite(value) for value in mapped):
            raise ValueError("Transformed mesh vertices must contain three finite coordinates.")
        transformed.append(mapped)
    _validated_mesh_triangles(transformed, triangles, "transformed contact mesh")
    connectivity = [tuple(int(index) for index in triangle) for triangle in triangles]
    return {
        "vertices_world_mm": transformed,
        "triangles": connectivity,
        "coordinate_space": "world",
        "placement_transform_applied": True,
        "limitations": "Correctness depends on the caller supplying object-local input vertices and applying the object placement exactly once."
    }


def _point_segment_distance(point, start, end):
    direction = _sub(end, start)
    length_sq = _dot(direction, direction)
    if length_sq <= 1e-30:
        return _norm(_sub(point, start))
    fraction = max(0.0, min(1.0, _dot(_sub(point, start), direction) / length_sq))
    closest = tuple(start[i] + fraction*direction[i] for i in range(3))
    return _norm(_sub(point, closest))


def _sample_segment(start, end):
    return [tuple(start[i] + fraction*(end[i]-start[i]) for i in range(3))
            for fraction in (0.0, 0.25, 0.5, 0.75, 1.0)]


def validate_contact_mesh_boundary_correspondence(
        mesh_boundary_segments_world_mm, cad_boundary_polylines_world_mm,
        tolerance_mm=0.05):
    """Perform a symmetric sampled distance check between mesh and CAD boundaries."""
    tolerance = float(tolerance_mm)
    if not math.isfinite(tolerance) or tolerance <= 0.0:
        raise ValueError("Boundary correspondence tolerance must be finite and positive.")
    if not mesh_boundary_segments_world_mm or not cad_boundary_polylines_world_mm:
        raise ValueError("Both mesh and CAD boundary representations must be non-empty.")

    def normalize_segments(raw_segments, label):
        segments = []
        for index, raw in enumerate(raw_segments):
            if len(raw) != 2:
                raise ValueError("{} segment {} must have two endpoints.".format(label, index))
            start, end = (_vec3(raw[0], label + " start"), _vec3(raw[1], label + " end"))
            if _norm(_sub(end, start)) <= 1e-12:
                raise ValueError("{} segment {} is degenerate.".format(label, index))
            segments.append((start, end))
        return segments

    mesh_segments = normalize_segments(mesh_boundary_segments_world_mm, "Mesh boundary")
    cad_segments = []
    for polyline_index, raw_points in enumerate(cad_boundary_polylines_world_mm):
        points = [_vec3(point, "CAD boundary point") for point in raw_points]
        if len(points) < 2:
            raise ValueError("CAD boundary polyline {} needs at least two points.".format(polyline_index))
        cad_segments.extend((points[i], points[i+1]) for i in range(len(points)-1)
                            if _norm(_sub(points[i+1], points[i])) > 1e-12)
    if not cad_segments:
        raise ValueError("CAD boundary polylines contain no non-degenerate segments.")

    def directed_max(source, target):
        maximum = 0.0
        for start, end in source:
            for point in _sample_segment(start, end):
                maximum = max(maximum, min(_point_segment_distance(point, a, b)
                                           for a, b in target))
        return maximum

    mesh_to_cad = directed_max(mesh_segments, cad_segments)
    cad_to_mesh = directed_max(cad_segments, mesh_segments)
    mesh_length = sum(_norm(_sub(b, a)) for a, b in mesh_segments)
    cad_length = sum(_norm(_sub(b, a)) for a, b in cad_segments)
    perimeter_error = 100.0*(mesh_length-cad_length)/cad_length
    maximum_deviation = max(mesh_to_cad, cad_to_mesh)
    passed = maximum_deviation <= tolerance
    return {
        "boundary_correspondence_status": "within_tolerance" if passed else "mismatch",
        "boundary_correspondence_passed": passed,
        "boundary_tolerance_mm": tolerance,
        "mesh_to_cad_max_sampled_deviation_mm": mesh_to_cad,
        "cad_to_mesh_max_sampled_deviation_mm": cad_to_mesh,
        "maximum_sampled_boundary_deviation_mm": maximum_deviation,
        "mesh_boundary_segment_count": len(mesh_segments),
        "cad_boundary_segment_count": len(cad_segments),
        "mesh_boundary_length_mm": mesh_length,
        "cad_boundary_length_mm": cad_length,
        "boundary_length_error_percent": perimeter_error,
        "boundary_method": "symmetric_quarter_point_to_segment_distance",
        "boundary_correspondence_is_exact_proof": False,
        "limitations": "Sampled check only; exact B-rep wire topology, loop nesting, orientation, and sub-tolerance defects are not proven."
    }

def validate_contact_mesh_face_membership(vertices_world_mm, triangles,
                                           contains_point, tolerance_mm=1e-6):
    """Sample mesh vertices, edge interiors and centroids against a trimmed CAD face.

    The callback classifies a 3D point against the original CAD face. This is
    a defensive sampling check, not an exact proof of triangle containment.
    """
    if not callable(contains_point):
        raise ValueError("A CAD face point-classification callback is required.")
    tolerance = float(tolerance_mm)
    if not math.isfinite(tolerance) or tolerance <= 0.0:
        raise ValueError("Face membership tolerance must be finite and positive.")
    vertices = [_vec3(point, "Contact mesh vertex") for point in vertices_world_mm]
    if not vertices or not triangles:
        raise ValueError("A non-empty contact mesh is required for face membership checks.")
    checked = 0

    def check(point, triangle_index, location):
        nonlocal checked
        checked += 1
        try:
            inside = bool(contains_point(point))
        except Exception as exc:
            raise ValueError(
                "CAD face point classification failed at triangle {} {}: {}".format(
                    triangle_index, location, exc))
        if not inside:
            raise ValueError(
                "Contact mesh triangle {} has a {} sample outside the selected trimmed CAD face.".format(
                    triangle_index, location))

    for index, triangle in enumerate(triangles):
        if len(triangle) != 3:
            raise ValueError("Triangle {} must contain exactly three vertex indices.".format(index))
        ids = []
        for raw in triangle:
            if isinstance(raw, bool):
                raise ValueError("Triangle {} contains a non-integer vertex index.".format(index))
            try:
                vertex_id = int(raw)
            except (TypeError, ValueError, OverflowError):
                raise ValueError("Triangle {} contains a non-integer vertex index.".format(index))
            if vertex_id != raw or vertex_id < 0 or vertex_id >= len(vertices):
                raise ValueError("Triangle {} contains an invalid vertex index.".format(index))
            ids.append(vertex_id)
        if len(set(ids)) != 3:
            raise ValueError("Triangle {} repeats a vertex index.".format(index))
        points = [vertices[vertex_id] for vertex_id in ids]
        for local_index, point in enumerate(points):
            check(point, index, "vertex {}".format(local_index))
        for edge_index in range(3):
            start, end = points[edge_index], points[(edge_index+1) % 3]
            for fraction in (0.25, 0.5, 0.75):
                sample = tuple(start[axis] + fraction*(end[axis]-start[axis])
                               for axis in range(3))
                check(sample, index, "edge {} at {:.2f}".format(edge_index, fraction))
        centroid = tuple(sum(point[axis] for point in points)/3.0
                         for axis in range(3))
        check(centroid, index, "centroid")
    return {
        "face_membership_sample_count": checked,
        "face_membership_method": "vertices_edge_quarter_midpoints_and_centroids",
        "face_membership_tolerance_mm": tolerance,
        "face_membership_sampled": True,
        "face_membership_is_exact_proof": False
    }


def analyze_shutoff_land_mesh_continuity(
        vertices_world_mm, triangles, boundary_analysis,
        inner_boundary_loop, outer_boundary_loop, reference_normal,
        projected_land_area_mm2, planarity_tolerance_mm=0.05,
        area_relative_tolerance=0.02):
    """Screen a triangulated planar face as one annular shut-off land."""
    mesh_points = _validated_mesh_triangles(
        vertices_world_mm, triangles, "Shut-off continuity")
    vertices = [_vec3(point, "Shut-off continuity vertex")
                for point in vertices_world_mm]
    indexed_mesh = [tuple(int(index) for index in triangle)
                    for triangle in triangles]
    normal = _vec3(reference_normal, "Shut-off continuity normal")
    if abs(_norm(normal)-1.0) > 1e-6:
        raise ValueError("Shut-off continuity normal must be a unit vector.")
    planarity = float(planarity_tolerance_mm)
    area_tolerance = float(area_relative_tolerance)
    expected_area = float(projected_land_area_mm2)
    if not math.isfinite(planarity) or planarity < 0.0:
        raise ValueError("Planarity tolerance must be finite and non-negative.")
    if not math.isfinite(area_tolerance) or area_tolerance < 0.0:
        raise ValueError("Area relative tolerance must be finite and non-negative.")
    if not math.isfinite(expected_area) or expected_area <= 0.0:
        raise ValueError("Projected land area must be finite and positive.")
    if not isinstance(boundary_analysis, dict):
        raise ValueError("Boundary analysis must be a mapping.")

    edge_uses, edge_owner = {}, {}
    adjacency = [set() for _ in indexed_mesh]
    for triangle_index, ids in enumerate(indexed_mesh):
        for a, b in ((ids[0], ids[1]), (ids[1], ids[2]), (ids[2], ids[0])):
            edge = tuple(sorted((a, b)))
            edge_uses[edge] = edge_uses.get(edge, 0)+1
            if edge in edge_owner:
                other = edge_owner[edge]
                adjacency[triangle_index].add(other)
                adjacency[other].add(triangle_index)
            else:
                edge_owner[edge] = triangle_index
    nonmanifold_count = sum(count > 2 for count in edge_uses.values())
    components, unseen = 0, set(range(len(indexed_mesh)))
    while unseen:
        components += 1
        pending = [unseen.pop()]
        while pending:
            current = pending.pop()
            for neighbour in adjacency[current]:
                if neighbour in unseen:
                    unseen.remove(neighbour)
                    pending.append(neighbour)

    loops = boundary_analysis.get("closed_loops", [])
    chains = int(boundary_analysis.get("open_chain_count", 0))
    boundary_nonmanifold = len(boundary_analysis.get("nonmanifold_edges", []))
    selected = []
    for loop in (inner_boundary_loop, outer_boundary_loop):
        if not isinstance(loop, dict) or not loop.get("closed"):
            raise ValueError("Selected shut-off contours must be closed.")
        indices = loop.get("vertex_indices")
        if indices is None:
            raise ValueError("Selected shut-off loops need indexed boundary vertices.")
        selected.append(set(indices))
    observed = [set(loop.get("vertex_indices", [])) for loop in loops]
    loops_match = (
        len(selected[0]) >= 3 and len(selected[1]) >= 3 and
        selected[0] != selected[1] and len(observed) == 2 and
        all(any(candidate == item for candidate in observed) for item in selected))
    actual_boundary_edges = {
        edge for edge, count in edge_uses.items() if count == 1}
    expected_boundary_edges = set()
    selected_loops_valid = True
    for loop in (inner_boundary_loop, outer_boundary_loop):
        indices = loop.get("vertex_indices", [])
        if (len(indices) < 3 or len(set(indices)) != len(indices) or
                any(isinstance(index, bool) or not isinstance(index, int) or
                    index < 0 or index >= len(vertices) for index in indices)):
            selected_loops_valid = False
            continue
        for index, first in enumerate(indices):
            second = indices[(index+1) % len(indices)]
            expected_boundary_edges.add(tuple(sorted((first, second))))
    boundary_edges_match = (
        selected_loops_valid and
        expected_boundary_edges == actual_boundary_edges)

    origin = vertices[indexed_mesh[0][0]]
    maximum_deviation = max(abs(_dot(_sub(point, origin), normal))
                            for point in vertices)
    projected_area, signed_areas = 0.0, []
    for triangle_points in mesh_points:
        a, b, c = triangle_points
        signed = 0.5*_dot(_cross(_sub(b, a), _sub(c, a)), normal)
        signed_areas.append(signed)
        projected_area += abs(signed)
    winding_consistent = (
        all(value > 1e-14 for value in signed_areas) or
        all(value < -1e-14 for value in signed_areas))
    area_error = abs(projected_area-expected_area)/expected_area

    # Project the complete triangulation into one common plane and reject
    # positive-area overlap between any two facets. This closes a key gap in
    # the former topology+area-only screen: overlap cannot silently compensate
    # for a missing patch. A sweep-line broad phase keeps sparse meshes cheap.
    axis_seed = ((1.0, 0.0, 0.0) if abs(normal[0]) < 0.8
                 else (0.0, 1.0, 0.0))
    seed_projection = _dot(axis_seed, normal)
    axis_u = tuple(axis_seed[i]-seed_projection*normal[i] for i in range(3))
    axis_u_length = _norm(axis_u)
    axis_u = tuple(value/axis_u_length for value in axis_u)
    axis_v = _cross(normal, axis_u)
    projected_triangles = []
    projected_bounds = []
    for triangle_points in mesh_points:
        points_2d = []
        for point in triangle_points:
            delta = _sub(point, origin)
            points_2d.append((_dot(delta, axis_u), _dot(delta, axis_v)))
        projected_triangles.append(tuple(points_2d))
        projected_bounds.append((
            min(point[0] for point in points_2d),
            max(point[0] for point in points_2d),
            min(point[1] for point in points_2d),
            max(point[1] for point in points_2d)))
    coordinate_span = max(
        max(item[1] for item in projected_bounds) -
        min(item[0] for item in projected_bounds),
        max(item[3] for item in projected_bounds) -
        min(item[2] for item in projected_bounds), 1.0)
    overlap_area_tolerance = max(1e-12, coordinate_span**2*1e-12)
    overlap_linear_tolerance = max(1e-12, coordinate_span*1e-12)
    sweep_order = sorted(range(len(projected_bounds)),
                         key=lambda index: projected_bounds[index][0])
    active = []
    overlap_candidate_count = 0
    overlap_pair_count = 0
    total_pairwise_overlap_area = 0.0
    maximum_pairwise_overlap_area = 0.0
    for current in sweep_order:
        bounds = projected_bounds[current]
        active = [entry for entry in active
                  if entry[1][1] >= bounds[0]-overlap_linear_tolerance]
        for other, other_bounds in active:
            if (other_bounds[3] < bounds[2]-overlap_linear_tolerance or
                    bounds[3] < other_bounds[2]-overlap_linear_tolerance):
                continue
            overlap_candidate_count += 1
            overlap = _triangle_intersection_area(
                projected_triangles[current], projected_triangles[other],
                overlap_linear_tolerance)
            if overlap > overlap_area_tolerance:
                overlap_pair_count += 1
                total_pairwise_overlap_area += overlap
                maximum_pairwise_overlap_area = max(
                    maximum_pairwise_overlap_area, overlap)
        active.append((current, bounds))

    if nonmanifold_count or boundary_nonmanifold:
        status = "nonmanifold_mesh"
    elif components != 1:
        status = "disconnected_mesh"
    elif (chains or len(loops) != 2 or not loops_match or
          not boundary_edges_match):
        status = "unexpected_boundary_topology"
    elif maximum_deviation > planarity:
        status = "nonplanar_mesh"
    elif not winding_consistent:
        status = "inconsistent_triangle_winding"
    elif overlap_pair_count:
        status = "overlapping_projected_triangles"
    elif area_error > area_tolerance:
        status = "mesh_area_mismatch"
    else:
        status = "annular_mesh_screen_pass"
    return {
        "status": status, "triangle_count": len(indexed_mesh),
        "connected_component_count": components,
        "boundary_loop_count": len(loops), "open_chain_count": chains,
        "nonmanifold_edge_count": max(nonmanifold_count, boundary_nonmanifold),
        "selected_inner_outer_loops_match_mesh_boundary": loops_match,
        "selected_loop_edge_sets_match_mesh_boundary": boundary_edges_match,
        "actual_boundary_edge_count": len(actual_boundary_edges),
        "expected_selected_boundary_edge_count": len(expected_boundary_edges),
        "maximum_planarity_deviation_mm": maximum_deviation,
        "planarity_tolerance_mm": planarity,
        "projected_triangle_area_mm2": projected_area,
        "expected_polygonal_land_area_mm2": expected_area,
        "relative_projected_area_error": area_error,
        "area_relative_tolerance": area_tolerance,
        "projected_overlap_candidate_pair_count": overlap_candidate_count,
        "projected_overlap_pair_count": overlap_pair_count,
        "total_pairwise_projected_overlap_area_mm2": total_pairwise_overlap_area,
        "maximum_pairwise_projected_overlap_area_mm2": maximum_pairwise_overlap_area,
        "projected_triangle_overlap_status": (
            "positive_area_overlap_detected" if overlap_pair_count
            else "no_positive_area_overlap_detected"),
        "triangle_winding_consistent": winding_consistent,
        "method": "indexed_annular_boundary_edge_correspondence_projected_area_and_sweep_line_triangle_overlap_screen",
        "is_exact_surface_coverage_proof": False,
        "is_exact_brep_analysis": False,
        "limitations": (
            "The projected overlap test detects positive-area intersections between "
            "facets, while boundary topology and total area constrain the polygonal "
            "annulus. This is a computational screen of the supplied planar mesh, not "
            "an exact CAD B-rep coverage proof; sub-tolerance defects, tessellation "
            "deviation, curved-surface coverage and sealing pressure remain unproven.")
    }


def analyze_shutoff_land_geometry(inner_boundary_loop, outer_boundary_loop,
                                  reference_normal,
                                  planarity_tolerance_mm=0.05,
                                  minimum_land_width_mm=0.0,
                                  samples_per_edge=8):
    """Estimate a planar annular shut-off land from nested closed boundary loops.

    The inner and outer loops must describe the two boundaries of one planar
    land region. Width is the symmetric sampled nearest-contour distance; it is
    not a continuous minimum-distance proof or a sealing/leakage prediction.
    """
    normal = _vec3(reference_normal, "Shut-off land normal")
    normal_length = _norm(normal)
    if abs(normal_length-1.0) > 1e-6:
        raise ValueError("Shut-off land reference normal must be a unit vector.")
    tolerance = float(planarity_tolerance_mm)
    minimum_width = float(minimum_land_width_mm)
    if not math.isfinite(tolerance) or tolerance < 0.0:
        raise ValueError("Planarity tolerance must be finite and non-negative.")
    if not math.isfinite(minimum_width) or minimum_width < 0.0:
        raise ValueError("Minimum land width must be finite and non-negative.")
    if (isinstance(samples_per_edge, bool) or
            int(samples_per_edge) != samples_per_edge or
            int(samples_per_edge) < 1 or int(samples_per_edge) > 1000):
        raise ValueError("Samples per edge must be an integer from 1 to 1000.")

    def read_loop(record, label):
        if not isinstance(record, dict) or not record.get("closed"):
            raise ValueError("{} boundary must be a closed loop record.".format(label))
        points = [_vec3(point, label + " boundary point")
                  for point in record.get("points_world_mm", [])]
        if len(points) < 3:
            raise ValueError("{} boundary needs at least three points.".format(label))
        if any(_norm(_sub(points[(i+1) % len(points)], points[i])) <= 1e-12
               for i in range(len(points))):
            raise ValueError("{} boundary contains a zero-length edge.".format(label))
        return points

    inner = read_loop(inner_boundary_loop, "Inner")
    outer = read_loop(outer_boundary_loop, "Outer")
    origin = inner[0]
    axis_u_seed = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.8 else (0.0, 1.0, 0.0)
    projection = _dot(axis_u_seed, normal)
    axis_u = tuple(axis_u_seed[i]-projection*normal[i] for i in range(3))
    axis_u = tuple(value/_norm(axis_u) for value in axis_u)
    axis_v = _cross(normal, axis_u)

    def project(points, label):
        result = []
        deviations = []
        for point in points:
            delta = _sub(point, origin)
            signed = _dot(delta, normal)
            deviations.append(abs(signed))
            result.append((_dot(delta, axis_u), _dot(delta, axis_v)))
        maximum = max(deviations)
        if maximum > tolerance:
            raise ValueError("{} boundary exceeds the common-plane tolerance.".format(label))
        return result, maximum

    inner2, inner_plane_error = project(inner, "Inner")
    outer2, outer_plane_error = project(outer, "Outer")

    def cross2(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])

    def on_segment(a, b, p, eps=1e-10):
        return (abs(cross2(a, b, p)) <= eps and
                min(a[0], b[0])-eps <= p[0] <= max(a[0], b[0])+eps and
                min(a[1], b[1])-eps <= p[1] <= max(a[1], b[1])+eps)

    def segments_intersect(a, b, c, d):
        o1, o2, o3, o4 = (cross2(a,b,c), cross2(a,b,d),
                         cross2(c,d,a), cross2(c,d,b))
        eps = 1e-10
        if ((o1 > eps and o2 < -eps or o1 < -eps and o2 > eps) and
                (o3 > eps and o4 < -eps or o3 < -eps and o4 > eps)):
            return True
        return ((abs(o1) <= eps and on_segment(a,b,c)) or
                (abs(o2) <= eps and on_segment(a,b,d)) or
                (abs(o3) <= eps and on_segment(c,d,a)) or
                (abs(o4) <= eps and on_segment(c,d,b)))

    def validate_simple(poly, label):
        count = len(poly)
        for i in range(count):
            a, b = poly[i], poly[(i+1) % count]
            for j in range(i+1, count):
                if j == i or j == (i+1) % count or i == (j+1) % count:
                    continue
                c, d = poly[j], poly[(j+1) % count]
                if segments_intersect(a,b,c,d):
                    raise ValueError("{} boundary self-intersects.".format(label))

    validate_simple(inner2, "Inner")
    validate_simple(outer2, "Outer")

    def point_in_polygon(point, polygon):
        inside = False
        x, y = point
        for i, first in enumerate(polygon):
            second = polygon[(i+1) % len(polygon)]
            if on_segment(first, second, point):
                return 0
            if (first[1] > y) != (second[1] > y):
                crossing_x = first[0] + (y-first[1])*(second[0]-first[0])/(second[1]-first[1])
                if crossing_x > x:
                    inside = not inside
        return 1 if inside else -1

    if any(point_in_polygon(point, outer2) != 1 for point in inner2):
        raise ValueError("Inner boundary must lie strictly inside the outer boundary.")
    for i, a in enumerate(inner2):
        b = inner2[(i+1) % len(inner2)]
        for j, c in enumerate(outer2):
            d = outer2[(j+1) % len(outer2)]
            if segments_intersect(a,b,c,d):
                raise ValueError("Inner and outer boundaries cross or touch.")

    def signed_area(poly):
        return 0.5*sum(poly[i][0]*poly[(i+1)%len(poly)][1] -
                       poly[(i+1)%len(poly)][0]*poly[i][1]
                       for i in range(len(poly)))

    def closest_point_on_segment_2d(point, first, second):
        dx, dy = second[0]-first[0], second[1]-first[1]
        length_sq = dx*dx+dy*dy
        fraction = 0.0 if length_sq <= 1e-30 else max(
            0.0, min(1.0, ((point[0]-first[0])*dx+
                           (point[1]-first[1])*dy)/length_sq))
        closest = (first[0]+fraction*dx, first[1]+fraction*dy)
        return closest, math.hypot(point[0]-closest[0], point[1]-closest[1])

    def to_world(point):
        return tuple(origin[axis] + axis_u[axis]*point[0] +
                     axis_v[axis]*point[1] for axis in range(3))

    def directed_width_samples(source, target, source_name):
        records = []
        count = int(samples_per_edge)
        for index, first in enumerate(source):
            second = source[(index+1) % len(source)]
            for sample_index in range(count):
                fraction = float(sample_index)/count
                point = (first[0]+fraction*(second[0]-first[0]),
                         first[1]+fraction*(second[1]-first[1]))
                candidates = [
                    closest_point_on_segment_2d(
                        point, target[j], target[(j+1) % len(target)])
                    for j in range(len(target))]
                closest, distance = min(candidates, key=lambda item: item[1])
                records.append({
                    "source_boundary": source_name,
                    "source_edge_index": index,
                    "sample_index_on_edge": sample_index,
                    "width_mm": distance,
                    "source_point_world_mm": list(to_world(point)),
                    "nearest_opposing_boundary_point_world_mm": list(to_world(closest))
                })
        return records

    width_samples = (directed_width_samples(inner2, outer2, "inner") +
                     directed_width_samples(outer2, inner2, "outer"))
    widths = [item["width_mm"] for item in width_samples]

    # Each sample represents an equal-length interval on its source edge.
    # This is a length-weighted polygonal estimate, not continuous certification.
    boundary_records = {}
    for source_name, source_points in (("inner", inner2), ("outer", outer2)):
        records = sorted(
            (item for item in width_samples
             if item["source_boundary"] == source_name),
            key=lambda item: (item["source_edge_index"],
                              item["sample_index_on_edge"]))
        count = int(samples_per_edge)
        edge_lengths = [
            math.hypot(source_points[(i+1) % len(source_points)][0]-point[0],
                       source_points[(i+1) % len(source_points)][1]-point[1])
            for i, point in enumerate(source_points)]
        for item in records:
            item["represented_boundary_length_mm"] = (
                edge_lengths[item["source_edge_index"]]/count)
        adequate = [item["width_mm"] >= minimum_width for item in records]
        total_length = sum(item["represented_boundary_length_mm"]
                           for item in records)
        adequate_length = sum(
            item["represented_boundary_length_mm"]
            for item, is_adequate in zip(records, adequate) if is_adequate)
        deficient_sections = []
        if records and not all(adequate):
            starts = ([0] if not any(adequate) else [
                index for index, value in enumerate(adequate)
                if not value and adequate[(index-1) % len(adequate)]])
            for start_index in starts:
                run_indices, cursor = [], start_index
                while not adequate[cursor] and cursor not in run_indices:
                    run_indices.append(cursor)
                    cursor = (cursor+1) % len(records)
                run = [records[index] for index in run_indices]
                deficient_sections.append({
                    "source_boundary": source_name,
                    "start_point_world_mm": run[0]["source_point_world_mm"],
                    "end_point_world_mm": records[cursor]["source_point_world_mm"],
                    "length_mm": sum(item["represented_boundary_length_mm"]
                                     for item in run),
                    "minimum_sampled_width_mm": min(item["width_mm"] for item in run),
                    "mean_sampled_width_mm": sum(item["width_mm"] for item in run)/len(run),
                    "sample_count": len(run),
                    "first_source_edge_index": run[0]["source_edge_index"],
                    "last_source_edge_index": run[-1]["source_edge_index"],
                })
        boundary_records[source_name] = {
            "total_boundary_length_mm": total_length,
            "width_qualified_length_mm": adequate_length,
            "width_deficient_length_mm": total_length-adequate_length,
            "width_qualified_percentage": (
                100.0*adequate_length/total_length if total_length else 0.0),
            "deficient_section_count": len(deficient_sections),
            "deficient_sections": deficient_sections,
            "method": "equal_source_edge_length_intervals_classified_by_sampled_nearest_width",
            "is_continuous_length_proof": False,
        }
    conservative_width_qualified_length = min(
        boundary_records["inner"]["width_qualified_length_mm"],
        boundary_records["outer"]["width_qualified_length_mm"])
    all_deficient_sections = (
        boundary_records["inner"]["deficient_sections"] +
        boundary_records["outer"]["deficient_sections"])
    ordered = sorted(widths)
    def percentile(fraction):
        position = fraction*(len(ordered)-1)
        lower = int(math.floor(position))
        upper = int(math.ceil(position))
        return ordered[lower] + (position-lower)*(ordered[upper]-ordered[lower])

    inner_area = abs(signed_area(inner2))
    outer_area = abs(signed_area(outer2))
    land_area = outer_area-inner_area
    if land_area <= 1e-12:
        raise ValueError("Outer boundary must enclose a larger projected area.")
    minimum_sampled = ordered[0]
    return {
        "status": ("minimum_width_below_configured_limit"
                   if minimum_sampled < minimum_width else "geometry_within_configured_width"),
        "inner_perimeter_mm": float(inner_boundary_loop.get("perimeter_mm", 0.0)),
        "outer_perimeter_mm": float(outer_boundary_loop.get("perimeter_mm", 0.0)),
        "inner_projected_area_mm2": inner_area,
        "outer_projected_area_mm2": outer_area,
        "projected_land_area_mm2": land_area,
        "minimum_sampled_width_mm": minimum_sampled,
        "mean_sampled_width_mm": sum(widths)/len(widths),
        "p05_sampled_width_mm": percentile(0.05),
        "p50_sampled_width_mm": percentile(0.50),
        "p95_sampled_width_mm": percentile(0.95),
        "maximum_sampled_width_mm": ordered[-1],
        "width_sample_count": len(widths),
        "width_samples": width_samples,
        "boundary_length_diagnostics": boundary_records,
        "width_deficient_sections": all_deficient_sections,
        "width_deficient_section_count": len(all_deficient_sections),
        "conservative_width_qualified_boundary_length_mm": conservative_width_qualified_length,
        "samples_per_edge": int(samples_per_edge),
        "minimum_land_width_mm": minimum_width,
        "planarity_tolerance_mm": tolerance,
        "maximum_inner_plane_deviation_mm": inner_plane_error,
        "maximum_outer_plane_deviation_mm": outer_plane_error,
        "method": "nested_planar_polygons_symmetric_sampled_nearest_segment_width",
        "is_continuous_minimum_width_proof": False,
        "is_exact_brep_analysis": False,
        "is_leak_tightness_prediction": False,
        "limitations": (
            "Width is a symmetric finite-sample nearest-contour estimate for two "
            "nested planar polygonal loops. It does not establish continuous minimum "
            "width between samples, CAD B-rep curve accuracy, surface contact pressure, "
            "material deformation, process capability or leak-tightness.")
    }
