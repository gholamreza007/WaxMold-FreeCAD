"""Dependency-aware mold opening order analysis using exact linear sweeps.

Each component is assigned an incremental polyline translation path. The
planner repeatedly identifies components whose complete piecewise-linear
swept envelopes do not interfere with any component still in the mold.
The result is a feasible sampled-in-order removal sequence when one exists;
it does not optimize machine setup, account for flexible parts, or prove
clearance for rotational/compound kinematics.
"""
import math
import FreeCAD as App
import Part


def _as_vector(value, label):
    try:
        vector = App.Vector(value)
    except Exception:
        try:
            vector = App.Vector(float(value[0]), float(value[1]), float(value[2]))
        except Exception:
            raise ValueError("{} must be a 3D displacement vector.".format(label))
    if not all(math.isfinite(component) for component in
               (vector.x, vector.y, vector.z)):
        raise ValueError("{} contains a non-finite value.".format(label))
    if vector.Length <= 1e-12:
        raise ValueError("{} must be non-zero.".format(label))
    return vector



def estimate_part_ejection_stroke(components, part_id, ejection_direction,
                                  required_clearance=0.0):
    """Estimate a conservative axial stroke to clear all obstacle bounds.

    Uses world-axis-aligned bounding-box corners projected onto the normalized
    ejection direction. The estimate moves the part's trailing projection past
    the furthest obstacle projection plus clearance. It deliberately ignores
    transverse separation, so it can substantially overestimate the needed
    stroke. It is an initial sizing estimate, never a collision-free proof.
    """
    items = list(components or [])
    if len(items) < 2:
        raise ValueError("Stroke estimation requires the part and at least one obstacle solid.")
    component_map = {}
    for index, item in enumerate(items, 1):
        if not isinstance(item, (tuple, list)) or len(item) != 3:
            raise ValueError("Component {} must be an (id, label, shape) tuple.".format(index))
        identifier, label, shape = item
        if not isinstance(identifier, str) or not identifier.strip() or identifier in component_map:
            raise ValueError("Component identifiers must be unique non-empty strings.")
        _validate_component_shape(shape, label)
        component_map[identifier] = (str(label), shape)
    if not isinstance(part_id, str) or part_id not in component_map:
        raise ValueError("The ejected part id is not present in the component set.")
    direction = _as_vector(ejection_direction, "Ejection direction")
    direction.normalize()
    clearance = float(required_clearance)
    if not math.isfinite(clearance) or clearance < 0.0:
        raise ValueError("Required clearance must be finite and non-negative (mm).")

    def projection_interval(shape):
        bounds = shape.BoundBox
        corners = [
            App.Vector(x, y, z)
            for x in (bounds.XMin, bounds.XMax)
            for y in (bounds.YMin, bounds.YMax)
            for z in (bounds.ZMin, bounds.ZMax)
        ]
        projections = [point.dot(direction) for point in corners]
        return min(projections), max(projections)

    part_label, part_shape = component_map[part_id]
    part_min, part_max = projection_interval(part_shape)
    obstacle_reports = []
    suggested = 0.0
    for identifier, (label, shape) in component_map.items():
        if identifier == part_id:
            continue
        obstacle_min, obstacle_max = projection_interval(shape)
        raw_stroke = obstacle_max - part_min + clearance
        stroke = max(0.0, raw_stroke)
        suggested = max(suggested, stroke)
        obstacle_reports.append({
            "obstacle_id": identifier,
            "obstacle_label": label,
            "part_projection_interval_mm": [part_min, part_max],
            "obstacle_projection_interval_mm": [obstacle_min, obstacle_max],
            "axial_separation_stroke_mm": stroke,
        })
    return {
        "status": "bounding_box_stroke_estimate",
        "part_id": part_id,
        "part_label": part_label,
        "ejection_direction_unit": (direction.x, direction.y, direction.z),
        "required_clearance_mm": clearance,
        "suggested_stroke_mm": suggested,
        "part_projection_interval_mm": [part_min, part_max],
        "obstacle_estimates": obstacle_reports,
        "method": ("Conservative axial separation estimate from world AABB corner "
                   "projections. The part trailing projection is moved beyond the "
                   "furthest supplied obstacle projection plus clearance. Transverse "
                   "separation is ignored, so the estimate may be excessive. A bounding "
                   "box estimate does not test the actual swept B-rep path; run "
                   "analyze_part_ejection_path with this stroke to assess geometric "
                   "clearance. No demolding force, adhesion, shrinkage, deformation, "
                   "friction or surface damage is predicted.")
    }
def analyze_part_ejection_path(components, part_id, ejection_direction, stroke,
                               duration, required_clearance=0.0,
                               volume_tolerance=1e-7, max_phase_step=0.02,
                               max_samples=2001, max_subdivision_depth=12,
                               min_phase_interval=1e-5):
    """Continuously assess a rigid part's linear ejection path through a mold.

    `components` contains the part and every relevant mold/obstacle solid as
    (id, label, shape) tuples in the already-opened mold configuration. The
    ejection direction is normalized internally; stroke is measured in mm.
    This is a geometric path-clearance assessment, not a demolding-force,
    adhesion, elastic-deformation, or surface-damage prediction.
    """
    items = list(components or [])
    if len(items) < 2:
        raise ValueError("Ejection analysis requires the part and at least one obstacle solid.")
    component_map = {}
    for index, item in enumerate(items, 1):
        if not isinstance(item, (tuple, list)) or len(item) != 3:
            raise ValueError("Component {} must be an (id, label, shape) tuple.".format(index))
        identifier, label, shape = item
        if not isinstance(identifier, str) or not identifier.strip() or identifier in component_map:
            raise ValueError("Ejection component identifiers must be unique non-empty strings.")
        _validate_component_shape(shape, label)
        component_map[identifier] = (identifier, label, shape)
    if part_id not in component_map:
        raise ValueError("The ejected part id is not present in the component set.")
    direction = _as_vector(ejection_direction, "Ejection direction")
    direction.normalize()
    stroke = float(stroke)
    duration = float(duration)
    if not math.isfinite(stroke) or stroke <= 0.0:
        raise ValueError("Ejection stroke must be finite and positive (mm).")
    if not math.isfinite(duration) or duration <= 0.0:
        raise ValueError("Ejection duration must be finite and positive (seconds).")
    motion_paths = {}
    for identifier in component_map:
        if identifier == part_id:
            travel = direction * stroke
            motion_paths[identifier] = [{
                "type": "translation",
                "vector": (travel.x, travel.y, travel.z),
                "duration": duration
            }]
        else:
            motion_paths[identifier] = [{
                "type": "translation", "vector": (0.0, 0.0, 0.0),
                "duration": duration
            }]
    analysis = analyze_time_synchronized_multiaxis_paths(
        list(component_map.values()), motion_paths,
        required_clearance=required_clearance,
        volume_tolerance=volume_tolerance,
        max_phase_step=max_phase_step, max_samples=max_samples,
        max_subdivision_depth=max_subdivision_depth,
        min_phase_interval=min_phase_interval)
    part_shape = component_map[part_id][2]
    bounds = part_shape.BoundBox
    center = App.Vector(bounds.Center)
    start_projection = center.dot(direction)
    end_center = center + direction * stroke
    stroke_estimate = estimate_part_ejection_stroke(
        list(component_map.values()), part_id, direction, required_clearance)
    return {
        "status": analysis["status"],
        "stroke_estimate": stroke_estimate,
        "part_id": part_id,
        "obstacle_ids": [identifier for identifier in component_map if identifier != part_id],
        "ejection_direction_unit": (direction.x, direction.y, direction.z),
        "stroke_mm": stroke,
        "duration_seconds": duration,
        "start_center_projection_mm": start_projection,
        "end_center_projection_mm": end_center.dot(direction),
        "analysis": analysis,
        "method": ("The part is translated along a normalized straight ejection vector while "
                    "all supplied mold solids are held stationary. Adaptive synchronized "
                    "rigid-body displacement bounds certify clearance over the full path "
                    "or leave intervals unresolved. Results apply only to the supplied "
                    "opened-mold configuration and rigid geometry; release force, wax "
                    "shrinkage, adhesion, elastic deformation, draft friction and "
                    "surface damage are not predicted.")
    }

def _validate_component_shape(shape, label):
    if shape is None or shape.isNull() or not shape.isValid() or not shape.Solids:
        raise ValueError("{} must contain valid solid geometry.".format(label))

def _as_point(value, label):
    """Convert a 3D point without applying the non-zero vector constraint."""
    try:
        point = App.Vector(value)
    except Exception:
        try:
            point = App.Vector(float(value[0]), float(value[1]), float(value[2]))
        except Exception:
            raise ValueError("{} must be a 3D point.".format(label))
    if not all(math.isfinite(component) for component in
               (point.x, point.y, point.z)):
        raise ValueError("{} contains non-finite coordinates.".format(label))
    return point


def _trapezoidal_profile(distance, duration, max_speed, max_acceleration,
                            max_deceleration):
    """Return a feasible rest-to-rest trapezoidal scalar motion profile."""
    distance, duration, vmax, accel, decel = map(
        float, (distance, duration, max_speed, max_acceleration, max_deceleration))
    if not all(math.isfinite(value) for value in
               (distance, duration, vmax, accel, decel)):
        raise ValueError("Trapezoidal profile inputs must be finite.")
    if distance <= 0.0 or duration <= 0.0 or min(vmax, accel, decel) <= 0.0:
        raise ValueError("Distance, duration and motion limits must be positive.")
    coefficient = 0.5 * (1.0 / accel + 1.0 / decel)
    discriminant = duration * duration - 4.0 * coefficient * distance
    if discriminant < -1e-10:
        raise ValueError("Requested duration is too short for the acceleration limits.")
    peak = (duration - math.sqrt(max(0.0, discriminant))) / (2.0 * coefficient)
    ta, td = peak / accel, peak / decel
    tc = duration - ta - td
    if peak > vmax + 1e-9 or tc < -1e-9:
        raise ValueError("Requested duration violates the speed or acceleration limits.")
    return {"distance": distance, "duration": duration, "peak_speed": peak,
            "acceleration": accel, "deceleration": decel,
            "acceleration_time": ta, "cruise_time": max(0.0, tc),
            "deceleration_time": td, "profile": "trapezoidal"}


def _profile_progress(profile, elapsed):
    """Normalized rest-to-rest displacement at elapsed seconds."""
    t = min(profile["duration"], max(0.0, float(elapsed)))
    ta, tc = profile["acceleration_time"], profile["cruise_time"]
    peak, accel, distance = (profile["peak_speed"], profile["acceleration"],
                             profile["distance"])
    if t <= ta:
        travelled = 0.5 * accel * t * t
    elif t <= ta + tc:
        travelled = 0.5 * accel * ta * ta + peak * (t - ta)
    else:
        remaining = profile["duration"] - t
        travelled = distance - 0.5 * profile["deceleration"] * remaining * remaining
    return min(1.0, max(0.0, travelled / distance))


def _path_swept_envelopes(shape, vectors, component_label):
    """Build one exact translational swept envelope per consecutive path leg."""
    offset = App.Vector(0, 0, 0)
    envelopes = []
    total_length = 0.0
    for index, raw_vector in enumerate(vectors, 1):
        displacement = _as_vector(
            raw_vector, "{} path segment {}".format(component_label, index))
        leg_solids = []
        for solid in shape.Solids:
            start = solid.copy()
            start.translate(offset)
            swept = start.extrude(displacement)
            if swept.isNull() or not swept.isValid() or not swept.Solids:
                raise RuntimeError(
                    "Could not construct valid swept envelope for {} segment {}.".format(
                        component_label, index))
            leg_solids.extend(swept.Solids)
        envelope = Part.makeCompound(leg_solids)
        if envelope.isNull() or not envelope.isValid() or not envelope.Solids:
            raise RuntimeError(
                "Invalid swept envelope for {} segment {}.".format(
                    component_label, index))
        envelopes.append({
            "segment_index": index,
            "start_offset": (offset.x, offset.y, offset.z),
            "displacement": (displacement.x, displacement.y, displacement.z),
            "length": displacement.Length,
            "shape": envelope,
        })
        offset = offset + displacement
        total_length += displacement.Length
    if not envelopes:
        raise ValueError("{} must have at least one path segment.".format(
            component_label))
    return envelopes, offset, total_length


def _check_envelope_against_obstacle(envelope, obstacle, clearance, volume_tol):
    try:
        common = envelope.common(obstacle)
        overlap = abs(float(common.Volume)) if not common.isNull() else 0.0
    except Exception as exc:
        return {"status": "unavailable", "overlap_volume": None,
                "minimum_distance": None, "error": str(exc)}
    if overlap > volume_tol:
        return {"status": "blocked", "overlap_volume": overlap,
                "minimum_distance": None, "error": ""}
    try:
        distance = float(envelope.distToShape(obstacle)[0])
    except Exception as exc:
        return {"status": "unavailable", "overlap_volume": overlap,
                "minimum_distance": None, "error": str(exc)}
    if distance + 1e-9 < clearance:
        return {"status": "clearance_blocked", "overlap_volume": overlap,
                "minimum_distance": distance, "error": ""}
    return {"status": "clear", "overlap_volume": overlap,
            "minimum_distance": distance, "error": ""}


def plan_mold_opening_sequence(components, motion_paths, required_clearance=0.0,
                               volume_tolerance=1e-7):
    """Infer a removable-first order from per-component translation paths.

    components: ordered iterable of (unique_id, display_label, Part.Shape).
    motion_paths: mapping unique_id -> iterable of incremental 3D vectors.
    The selected input order breaks ties between simultaneously removable
    components, and all alternatives available at each step are reported.
    """
    items = list(components or [])
    if len(items) < 2:
        raise ValueError("Select at least two distinct mold components.")
    clearance = float(required_clearance)
    volume_tol = float(volume_tolerance)
    if not math.isfinite(clearance) or clearance < 0.0:
        raise ValueError("Required clearance must be finite and non-negative.")
    if not math.isfinite(volume_tol) or volume_tol < 0.0:
        raise ValueError("Volume tolerance must be finite and non-negative.")

    unique = []
    seen = set()
    for unique_id, label, shape in items:
        if not unique_id or unique_id in seen:
            raise ValueError("Every component must have a unique non-empty identifier.")
        seen.add(unique_id)
        _validate_component_shape(shape, label)
        if unique_id not in motion_paths:
            raise ValueError("No opening path was supplied for {}.".format(label))
        unique.append({
            "id": unique_id,
            "label": str(label),
            "shape": shape,
            "segments": _path_swept_envelopes(
                shape, motion_paths[unique_id], str(label))[0],
        })

    remaining = list(unique)
    sequence = []
    rounds = []
    pair_cache = {}

    # Precompute every ordered pair so the dependency graph is complete.
    for candidate in unique:
        for obstacle in unique:
            if candidate["id"] == obstacle["id"]:
                continue
            segment_checks = []
            blocked_segments = []
            minimum_distance = None
            for segment in candidate["segments"]:
                result = _check_envelope_against_obstacle(
                    segment["shape"], obstacle["shape"], clearance, volume_tol)
                segment_checks.append({
                    "segment_index": segment["segment_index"],
                    "status": result["status"],
                    "overlap_volume": result["overlap_volume"],
                    "minimum_distance": result["minimum_distance"],
                    "error": result["error"],
                })
                if result["status"] != "clear":
                    blocked_segments.append(segment["segment_index"])
                value = result["minimum_distance"]
                if value is not None:
                    minimum_distance = (
                        value if minimum_distance is None
                        else min(minimum_distance, value))
            pair_status = "clear" if not blocked_segments else (
                "unavailable" if any(
                    entry["status"] == "unavailable" for entry in segment_checks)
                else "blocked")
            pair_cache[(candidate["id"], obstacle["id"])] = {
                "candidate_id": candidate["id"],
                "candidate_label": candidate["label"],
                "obstacle_id": obstacle["id"],
                "obstacle_label": obstacle["label"],
                "status": pair_status,
                "blocked_segments": blocked_segments,
                "minimum_sampled_clearance": minimum_distance,
                "segment_checks": segment_checks,
            }

    def evaluate(candidate, obstacle):
        return pair_cache[(candidate["id"], obstacle["id"])]

    while remaining:
        available = []
        candidate_reports = []
        for candidate in remaining:
            blockers = []
            unavailable = []
            checks = []
            for obstacle in remaining:
                if obstacle["id"] == candidate["id"]:
                    continue
                check = evaluate(candidate, obstacle)
                checks.append(check)
                if check["status"] == "blocked":
                    blockers.append(obstacle["label"])
                elif check["status"] == "unavailable":
                    unavailable.append(obstacle["label"])
            status = ("removable" if not blockers and not unavailable
                      else "incomplete" if unavailable and not blockers
                      else "blocked")
            candidate_reports.append({
                "component_id": candidate["id"],
                "component_label": candidate["label"],
                "status": status,
                "blockers": blockers,
                "unavailable_against": unavailable,
                "pair_checks": checks,
            })
            if status == "removable":
                available.append(candidate)

        if not available:
            rounds.append({
                "round_index": len(rounds) + 1,
                "available_choices": [],
                "candidate_assessments": candidate_reports,
            })
            break

        chosen = available[0]
        sequence.append({
            "order": len(sequence) + 1,
            "component_id": chosen["id"],
            "component_label": chosen["label"],
            "simultaneously_removable_choices": [
                item["label"] for item in available],
            "path_segment_count": len(chosen["segments"]),
            "path_length": sum(item["length"] for item in chosen["segments"]),
        })
        rounds.append({
            "round_index": len(rounds) + 1,
            "available_choices": [item["label"] for item in available],
            "chosen": chosen["label"],
            "candidate_assessments": candidate_reports,
        })
        remaining = [item for item in remaining
                     if item["id"] != chosen["id"]]

    unresolved = [{
        "component_id": item["id"],
        "component_label": item["label"],
    } for item in remaining]
    if not unresolved:
        status = "complete_feasible_order"
    elif any(
        assessment["status"] == "incomplete"
        for assessment in (rounds[-1]["candidate_assessments"] if rounds else [])
    ):
        status = "incomplete_geometry_checks"
    else:
        status = "no_feasible_next_removal_found"

    # Directed edge prerequisite -> dependent.
    graph_nodes = [{
        "component_id": item["id"],
        "component_label": item["label"],
    } for item in unique]
    graph_edges = []
    uncertain_relations = []
    for check in pair_cache.values():
        if check["status"] == "blocked":
            graph_edges.append({
                "from_id": check["obstacle_id"],
                "from_label": check["obstacle_label"],
                "to_id": check["candidate_id"],
                "to_label": check["candidate_label"],
                "reason": "candidate extraction sweep intersects prerequisite component",
                "blocked_segments": check["blocked_segments"],
            })
        elif check["status"] == "unavailable":
            uncertain_relations.append({
                "candidate_id": check["candidate_id"],
                "candidate_label": check["candidate_label"],
                "obstacle_id": check["obstacle_id"],
                "obstacle_label": check["obstacle_label"],
                "reason": "one or more geometric checks could not be completed",
            })

    incoming = {item["id"]: 0 for item in unique}
    outgoing = {item["id"]: [] for item in unique}
    for edge in graph_edges:
        outgoing[edge["from_id"]].append(edge["to_id"])
        incoming[edge["to_id"]] += 1
    ready = [item["id"] for item in unique if incoming[item["id"]] == 0]
    topological_layers = []
    visited = []
    while ready:
        current_layer = list(ready)
        topological_layers.append([
            next(item["label"] for item in unique if item["id"] == node_id)
            for node_id in current_layer
        ])
        ready = []
        for node_id in current_layer:
            visited.append(node_id)
            for dependent_id in outgoing[node_id]:
                incoming[dependent_id] -= 1
                if incoming[dependent_id] == 0:
                    ready.append(dependent_id)
    # Tarjan strongly-connected components: report only nodes actually
    # participating in a directed cycle, not downstream nodes blocked by one.
    index_counter = [0]
    indices = {}
    lowlinks = {}
    stack = []
    on_stack = set()
    cyclic_ids = set()

    def visit(node_id):
        indices[node_id] = index_counter[0]
        lowlinks[node_id] = index_counter[0]
        index_counter[0] += 1
        stack.append(node_id)
        on_stack.add(node_id)
        for dependent_id in outgoing[node_id]:
            if dependent_id not in indices:
                visit(dependent_id)
                lowlinks[node_id] = min(
                    lowlinks[node_id], lowlinks[dependent_id])
            elif dependent_id in on_stack:
                lowlinks[node_id] = min(
                    lowlinks[node_id], indices[dependent_id])
        if lowlinks[node_id] == indices[node_id]:
            component = []
            while stack:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == node_id:
                    break
            if len(component) > 1:
                cyclic_ids.update(component)
            elif component and component[0] in outgoing[component[0]]:
                cyclic_ids.add(component[0])

    for item in unique:
        if item["id"] not in indices:
            visit(item["id"])
    cyclic_components = [
        {"component_id": item["id"], "component_label": item["label"]}
        for item in unique if item["id"] in cyclic_ids
    ]
    dependency_graph = {
        "edge_semantics": "from is a required prerequisite; to depends on from",
        "nodes": graph_nodes,
        "edges": graph_edges,
        "uncertain_relations": uncertain_relations,
        "topological_layers": topological_layers,
        "cycle_detected": bool(cyclic_components),
        "cycle_involved_components": cyclic_components,
        "topological_order_complete": len(visited) == len(unique),
    }

    return {
        "status": status,
        "component_count": len(unique),
        "removed_component_count": len(sequence),
        "unresolved_components": unresolved,
        "opening_sequence": sequence,
        "rounds": rounds,
        "pairwise_motion_checks": list(pair_cache.values()),
        "dependency_graph": dependency_graph,
        "required_clearance": clearance,
        "volume_tolerance": volume_tol,
        "method": (
            "Each straight path leg is checked using an OpenCascade linear "
            "extrusion sweep envelope against components still present. "
            "Leg envelopes are checked independently in path order. This "
            "does not model rotation, elastic deformation, thermal effects, "
            "fixture motion, or unmodeled machine constraints."
        ),
    }


def analyze_synchronized_motion_paths(components, motion_paths,
                                      required_clearance=0.0,
                                      volume_tolerance=1e-7):
    """Check pairwise collisions between components moving simultaneously.

    Each path is a sequence of incremental translations. Its segments are
    assumed to occupy equal fractions of the normalized motion interval
    [0, 1], independently for each component. The union of all segment
    breakpoints partitions time so each pair's relative motion is linear
    within every interval. Pair checks use exact OpenCascade linear sweep
    envelopes in relative coordinates; timing, acceleration and rotation
    are not inferred from the paths.
    """
    items = list(components or [])
    if len(items) < 2:
        raise ValueError("At least two moving components are required.")
    clearance = float(required_clearance)
    volume_tol = float(volume_tolerance)
    if not math.isfinite(clearance) or clearance < 0.0:
        raise ValueError("Required clearance must be finite and non-negative.")
    if not math.isfinite(volume_tol) or volume_tol < 0.0:
        raise ValueError("Volume tolerance must be finite and non-negative.")

    if not hasattr(motion_paths, "get"):
        raise ValueError("Motion paths must be supplied as a mapping keyed by component identifier.")

    prepared = []
    seen = set()
    for component_index, component in enumerate(items, 1):
        if not isinstance(component, (tuple, list)) or len(component) != 3:
            raise ValueError("Component {} must be a (unique_id, label, shape) tuple.".format(component_index))
        unique_id, label, shape = component
        if not unique_id or unique_id in seen:
            raise ValueError("Every moving component needs a unique non-empty identifier.")
        seen.add(unique_id)
        _validate_component_shape(shape, label)
        if unique_id not in motion_paths:
            raise ValueError("No synchronized motion path was supplied for {}.".format(label))
        raw_path = motion_paths[unique_id]
        if isinstance(raw_path, (str, bytes)):
            raise ValueError("{} path must be a sequence of 3D vectors, not text.".format(label))
        try:
            vectors = [_as_vector(value, "{} path segment {}".format(label, index))
                       for index, value in enumerate(raw_path, 1)]
        except TypeError:
            raise ValueError("{} path must be an iterable of 3D vectors.".format(label))
        if not vectors:
            raise ValueError("{} must have at least one motion segment.".format(label))
        offsets = [App.Vector(0, 0, 0)]
        for vector in vectors:
            offsets.append(offsets[-1] + vector)
        prepared.append({"id": unique_id, "label": str(label),
                         "shape": shape, "vectors": vectors,
                         "offsets": offsets})

    def position_at(item, phase):
        count = len(item["vectors"])
        scaled = min(float(count), max(0.0, phase * count))
        index = min(count - 1, int(math.floor(scaled)))
        fraction = scaled - index
        if phase >= 1.0:
            return item["offsets"][-1]
        return item["offsets"][index] + item["vectors"][index] * fraction

    unknown_path_ids = set(motion_paths.keys()) - seen
    if unknown_path_ids:
        raise ValueError("Motion paths contain unknown component identifiers: {}.".format(
            ", ".join(sorted(str(value) for value in unknown_path_ids))))

    pair_reports = []
    for first_index, first in enumerate(prepared):
        for second in prepared[first_index + 1:]:
            breakpoints = sorted(set(
                [float(index) / len(first["vectors"])
                 for index in range(len(first["vectors"]) + 1)] +
                [float(index) / len(second["vectors"])
                 for index in range(len(second["vectors"]) + 1)]))
            checks = []
            minimum_distance = None
            maximum_overlap = 0.0
            pair_status = "clear"
            for segment_index, (phase_start, phase_end) in enumerate(
                    zip(breakpoints[:-1], breakpoints[1:]), 1):
                relative_start = (position_at(first, phase_start) -
                                  position_at(second, phase_start))
                relative_end = (position_at(first, phase_end) -
                                position_at(second, phase_end))
                relative_delta = relative_end - relative_start
                try:
                    moving_shape = first["shape"].copy()
                    moving_shape.translate(relative_start)
                    if relative_delta.Length > 1e-12:
                        swept = moving_shape.extrude(relative_delta)
                    else:
                        swept = moving_shape
                    if swept.isNull() or not swept.isValid() or not swept.Solids:
                        raise RuntimeError("Relative swept geometry is invalid.")
                    common = swept.common(second["shape"])
                    overlap = abs(float(common.Volume)) if not common.isNull() else 0.0
                    distance = float(swept.distToShape(second["shape"])[0])
                    if overlap > volume_tol:
                        segment_status = "collision"
                    elif distance + 1e-9 < clearance:
                        segment_status = "clearance-violation"
                    else:
                        segment_status = "clear"
                    maximum_overlap = max(maximum_overlap, overlap)
                    minimum_distance = (distance if minimum_distance is None
                                        else min(minimum_distance, distance))
                except Exception as exc:
                    overlap, distance = None, None
                    segment_status = "unavailable"
                    error = str(exc)
                else:
                    error = ""
                checks.append({
                    "segment_index": segment_index,
                    "phase_start": phase_start,
                    "phase_end": phase_end,
                    "relative_displacement": (relative_delta.x,
                                               relative_delta.y,
                                               relative_delta.z),
                    "status": segment_status,
                    "overlap_volume": overlap,
                    "minimum_distance": distance,
                    "error": error,
                })
                if segment_status == "collision":
                    pair_status = "collision"
                elif segment_status == "clearance-violation" and pair_status == "clear":
                    pair_status = "clearance-violation"
                elif segment_status == "unavailable" and pair_status == "clear":
                    pair_status = "incomplete"
            pair_reports.append({
                "first_id": first["id"], "first_label": first["label"],
                "second_id": second["id"], "second_label": second["label"],
                "status": pair_status, "segment_checks": checks,
                "minimum_separation": minimum_distance,
                "maximum_overlap_volume": maximum_overlap,
            })

    if any(item["status"] == "collision" for item in pair_reports):
        overall = "collision"
    elif any(item["status"] == "clearance-violation" for item in pair_reports):
        overall = "clearance-violation"
    elif any(item["status"] == "incomplete" for item in pair_reports):
        overall = "incomplete-geometry-checks"
    else:
        overall = "clear-over-synchronized-linear-paths"
    return {
        "status": overall,
        "component_count": len(prepared),
        "pair_count": len(pair_reports),
        "pairwise_checks": pair_reports,
        "required_clearance": clearance,
        "volume_tolerance": volume_tol,
        "timing_assumption": "Each component path segment occupies an equal fraction of normalized motion time.",
        "method": (
            "The union of per-component normalized segment breakpoints is used. "
            "Within each interval, pairwise relative translation is linear and "
            "checked with an OpenCascade swept envelope. No rotation, acceleration, "
            "flexibility, contact dynamics or actuator synchronization error is modeled."
        ),
    }


def analyze_rigid_multiaxis_motion_paths(components, motion_paths,
                                        required_clearance=0.0,
                                        volume_tolerance=1e-7):
    """Conservatively screen rigid components following translation/rotation legs.

    Each path is a sequence of dictionaries:
      {"type": "translation", "vector": (x, y, z)}
      {"type": "rotation", "pivot": (x, y, z),
       "axis": (x, y, z), "angle_degrees": signed_angle}

    Each leg is swept as a complete B-rep envelope, then the component's
    subsequent legs start from its transformed final shape. Pairwise overlap
    of complete path envelopes is a conservative interference screen: it
    may flag components that occupy the same region at different times.
    It does not claim synchronized time-of-contact or actuator feasibility.
    """
    items = list(components or [])
    if len(items) < 2:
        raise ValueError("At least two moving components are required.")
    clearance = float(required_clearance)
    volume_tol = float(volume_tolerance)
    if not math.isfinite(clearance) or clearance < 0.0:
        raise ValueError("Required clearance must be finite and non-negative.")
    if not math.isfinite(volume_tol) or volume_tol < 0.0:
        raise ValueError("Volume tolerance must be finite and non-negative.")
    if not hasattr(motion_paths, "get"):
        raise ValueError("Motion paths must be a mapping keyed by component identifier.")

    prepared = []
    seen = set()
    for component_index, component in enumerate(items, 1):
        if not isinstance(component, (tuple, list)) or len(component) != 3:
            raise ValueError("Component {} must be a (unique_id, label, shape) tuple.".format(component_index))
        unique_id, label, source_shape = component
        if not unique_id or unique_id in seen:
            raise ValueError("Every moving component needs a unique non-empty identifier.")
        seen.add(unique_id)
        _validate_component_shape(source_shape, label)
        if unique_id not in motion_paths:
            raise ValueError("No multi-axis motion path was supplied for {}.".format(label))
        raw_legs = motion_paths[unique_id]
        if isinstance(raw_legs, (str, bytes)):
            raise ValueError("{} path must be a sequence of motion-leg dictionaries.".format(label))
        try:
            legs = list(raw_legs)
        except TypeError:
            raise ValueError("{} path must be iterable.".format(label))
        if not legs:
            raise ValueError("{} must have at least one motion leg.".format(label))
        current = source_shape.copy()
        envelopes = []
        leg_reports = []
        for leg_index, leg in enumerate(legs, 1):
            if not hasattr(leg, "get"):
                raise ValueError("{} motion leg {} must be a mapping.".format(label, leg_index))
            leg_type = str(leg.get("type", "")).strip().lower()
            if leg_type == "translation":
                delta = _as_vector(leg.get("vector"),
                                   "{} translation leg {}".format(label, leg_index))
                envelope_solids = []
                for solid in current.Solids:
                    swept = solid.extrude(delta)
                    if swept.isNull() or not swept.isValid() or not swept.Solids:
                        raise RuntimeError("Invalid translational sweep for {} leg {}.".format(label, leg_index))
                    envelope_solids.extend(swept.Solids)
                envelope = Part.makeCompound(envelope_solids)
                current.translate(delta)
                descriptor = {"type": "translation", "vector": (delta.x, delta.y, delta.z)}
            elif leg_type == "rotation":
                pivot = _as_point(leg.get("pivot"),
                                   "{} rotation pivot {}".format(label, leg_index))
                axis = _as_vector(leg.get("axis"),
                                 "{} rotation axis {}".format(label, leg_index))
                angle = float(leg.get("angle_degrees"))
                if not math.isfinite(angle) or abs(angle) <= 1e-12 or abs(angle) > 360.0:
                    raise ValueError("{} rotation angle must be finite, non-zero and no greater than 360 degrees in magnitude.".format(label))
                if not all(math.isfinite(value) for value in (pivot.x, pivot.y, pivot.z)):
                    raise ValueError("{} rotation pivot contains non-finite coordinates.".format(label))
                envelope = current.revolve(pivot, axis, angle)
                if envelope.isNull() or not envelope.isValid() or not envelope.Solids:
                    raise RuntimeError("Invalid rotational sweep for {} leg {}.".format(label, leg_index))
                current.rotate(pivot, axis, angle)
                descriptor = {"type": "rotation", "pivot": (pivot.x, pivot.y, pivot.z),
                              "axis": (axis.x, axis.y, axis.z), "angle_degrees": angle}
            else:
                raise ValueError("{} motion leg {} has unsupported type '{}'.".format(label, leg_index, leg_type))
            if envelope.isNull() or not envelope.isValid() or not envelope.Solids:
                raise RuntimeError("Motion envelope for {} leg {} is invalid.".format(label, leg_index))
            envelopes.append(envelope)
            leg_reports.append({"leg_index": leg_index, "motion": descriptor,
                                "envelope_volume": abs(float(envelope.Volume))})
        compound = Part.makeCompound([solid for env in envelopes for solid in env.Solids])
        if compound.isNull() or not compound.isValid() or not compound.Solids:
            raise RuntimeError("Could not combine motion envelopes for {}.".format(label))
        prepared.append({"id": unique_id, "label": str(label),
                         "envelope": compound, "legs": leg_reports,
                         "final_shape": current})

    unknown_ids = set(motion_paths.keys()) - seen
    if unknown_ids:
        raise ValueError("Motion paths contain unknown component identifiers: {}.".format(
            ", ".join(sorted(str(value) for value in unknown_ids))))

    pair_reports = []
    for index, first in enumerate(prepared):
        for second in prepared[index + 1:]:
            try:
                common = first["envelope"].common(second["envelope"])
                overlap = abs(float(common.Volume)) if not common.isNull() else 0.0
                distance = float(first["envelope"].distToShape(second["envelope"])[0])
                if overlap > volume_tol:
                    status = "path-envelope-interference"
                elif distance + 1e-9 < clearance:
                    status = "path-envelope-clearance-violation"
                else:
                    status = "clear-between-conservative-path-envelopes"
                error = ""
            except Exception as exc:
                overlap, distance = None, None
                status = "unavailable"
                error = str(exc)
            pair_reports.append({
                "first_id": first["id"], "first_label": first["label"],
                "second_id": second["id"], "second_label": second["label"],
                "status": status, "overlap_volume": overlap,
                "minimum_envelope_distance": distance, "error": error})
    if any(item["status"] == "path-envelope-interference" for item in pair_reports):
        overall = "path-envelope-interference"
    elif any(item["status"] == "path-envelope-clearance-violation" for item in pair_reports):
        overall = "path-envelope-clearance-violation"
    elif any(item["status"] == "unavailable" for item in pair_reports):
        overall = "incomplete-geometry-checks"
    else:
        overall = "clear-between-conservative-path-envelopes"
    return {
        "status": overall, "component_count": len(prepared),
        "pair_count": len(pair_reports), "pairwise_checks": pair_reports,
        "components": [{"id": item["id"], "label": item["label"],
                        "legs": item["legs"],
                        "final_volume": abs(float(item["final_shape"].Volume))}
                       for item in prepared],
        "required_clearance": clearance, "volume_tolerance": volume_tol,
        "method": ("Each translation leg uses an OpenCascade extrusion sweep; "
                   "each fixed-axis rotation leg uses a B-rep revolution sweep. "
                   "Legs are applied sequentially to the component pose. Pairwise "
                   "complete-path envelope intersections are conservative and "
                   "can report false positives for motions occurring at different times. "
                   "No synchronized time law, acceleration, actuator lag, flexible-body "
                   "deformation, contact dynamics or machine interlocks are modeled.")
    }


def analyze_time_synchronized_multiaxis_paths(components, motion_paths,
                                              required_clearance=0.0,
                                              volume_tolerance=1e-7,
                                              max_phase_step=0.02,
                                              max_samples=2001,
                                              max_subdivision_depth=12,
                                              min_phase_interval=1e-5):
    """Conservatively evaluate synchronized rigid trajectories.

    Shared timestamps include all leg boundaries. Between timestamps an
    adaptive Lipschitz-style displacement bound is used. An interval is
    certified clear only when midpoint separation exceeds the requested
    clearance plus the maximum possible movement of both bodies from midpoint.
    Intervals that cannot be certified within limits remain unresolved.
    """
    items = list(components or [])
    if len(items) < 2:
        raise ValueError("At least two moving components are required.")
    clearance = float(required_clearance)
    volume_tol = float(volume_tolerance)
    step = float(max_phase_step)
    sample_limit = int(max_samples)
    depth_limit = int(max_subdivision_depth)
    min_interval = float(min_phase_interval)
    if not math.isfinite(clearance) or clearance < 0.0:
        raise ValueError("Required clearance must be finite and non-negative.")
    if not math.isfinite(volume_tol) or volume_tol < 0.0:
        raise ValueError("Volume tolerance must be finite and non-negative.")
    if not math.isfinite(step) or step <= 0.0 or step > 1.0:
        raise ValueError("Maximum normalized time step must be in (0, 1].")
    if sample_limit < 3 or sample_limit > 100000:
        raise ValueError("Maximum sample count must be between 3 and 100000.")
    if depth_limit < 1 or depth_limit > 30:
        raise ValueError("Maximum subdivision depth must be between 1 and 30.")
    if not math.isfinite(min_interval) or min_interval <= 0.0 or min_interval >= 1.0:
        raise ValueError("Minimum normalized interval must be in (0, 1).")
    if not hasattr(motion_paths, "get"):
        raise ValueError("Motion paths must be a mapping keyed by component identifier.")

    prepared = []
    seen = set()
    for index, component in enumerate(items, 1):
        if not isinstance(component, (tuple, list)) or len(component) != 3:
            raise ValueError("Component {} must be a (unique_id, label, shape) tuple.".format(index))
        unique_id, label, shape = component
        if not unique_id or unique_id in seen:
            raise ValueError("Every component needs a unique non-empty identifier.")
        seen.add(unique_id)
        _validate_component_shape(shape, label)
        if unique_id not in motion_paths:
            raise ValueError("Missing timed motion path for {}.".format(label))
        raw_legs = motion_paths[unique_id]
        if isinstance(raw_legs, (str, bytes)):
            raise ValueError("{} timed path must be a sequence of leg dictionaries.".format(label))
        try:
            raw_legs = list(raw_legs)
        except TypeError:
            raise ValueError("{} timed path must be iterable.".format(label))
        if not raw_legs:
            raise ValueError("{} timed path must contain at least one leg.".format(label))
        legs = []
        total = 0.0
        for leg_index, raw in enumerate(raw_legs, 1):
            if not hasattr(raw, "get"):
                raise ValueError("{} timed leg {} must be a mapping.".format(label, leg_index))
            kind = str(raw.get("type", "")).strip().lower()
            duration = float(raw.get("duration"))
            if not math.isfinite(duration) or duration <= 0.0:
                raise ValueError("{} leg {} duration must be finite and positive.".format(label, leg_index))
            if kind == "translation":
                vector = _as_point(raw.get("vector"), "{} timed translation {}".format(label, leg_index))
                descriptor = {"type": kind, "vector": vector, "duration": duration}
                travel_distance = vector.Length
            elif kind == "rotation":
                pivot = _as_point(raw.get("pivot"), "{} timed pivot {}".format(label, leg_index))
                axis = _as_vector(raw.get("axis"), "{} timed axis {}".format(label, leg_index))
                angle = float(raw.get("angle_degrees"))
                if not math.isfinite(angle) or abs(angle) <= 1e-12 or abs(angle) > 360.0:
                    raise ValueError("{} leg {} angle must be non-zero and within ±360 degrees.".format(label, leg_index))
                descriptor = {"type": kind, "pivot": pivot, "axis": axis,
                              "angle_degrees": angle, "duration": duration}
                travel_distance = abs(angle)
            else:
                raise ValueError("{} leg {} has unsupported type '{}'.".format(label, kind))
            profile_kind = str(raw.get("profile", "linear")).strip().lower()
            if profile_kind == "trapezoidal":
                descriptor["profile_data"] = _trapezoidal_profile(
                    travel_distance, duration, raw.get("max_speed"),
                    raw.get("max_acceleration"), raw.get("max_deceleration"))
            elif profile_kind == "linear":
                descriptor["profile_data"] = None
            else:
                raise ValueError("{} leg {} has unsupported profile '{}'.".format(
                    label, leg_index, profile_kind))
            total += duration
            if not math.isfinite(total):
                raise ValueError("{} total path duration is not finite.".format(label))
            descriptor["end_time"] = total
            legs.append(descriptor)
        prepared.append({"id": unique_id, "label": str(label),
                         "shape": shape.copy(), "legs": legs, "duration": total})

    unknown = set(motion_paths.keys()) - seen
    if unknown:
        raise ValueError("Unknown timed path identifiers: {}.".format(
            ", ".join(sorted(str(value) for value in unknown))))
    total_time = max(item["duration"] for item in prepared)
    phases = {0.0, 1.0}
    for item in prepared:
        for leg in item["legs"]:
            phases.add(min(1.0, leg["end_time"] / total_time))
    intervals = max(1, int(math.ceil(1.0 / step)))
    phases.update(float(i) / intervals for i in range(1, intervals))
    phases = sorted(phases)
    if len(phases) > sample_limit:
        raise ValueError("Synchronized breakpoint count exceeds max_samples.")

    def pose_at(item, timestamp):
        elapsed = max(0.0, min(total_time, float(timestamp)))
        result_shape = item["shape"].copy()
        for leg in item["legs"]:
            start_time = leg["end_time"] - leg["duration"]
            if elapsed <= start_time + 1e-12:
                break
            leg_elapsed = min(leg["duration"], max(0.0, elapsed - start_time))
            fraction = (leg_elapsed / leg["duration"] if leg["profile_data"] is None
                        else _profile_progress(leg["profile_data"], leg_elapsed))
            if leg["type"] == "translation":
                result_shape.translate(leg["vector"] * fraction)
            else:
                result_shape.rotate(leg["pivot"], leg["axis"],
                                    leg["angle_degrees"] * fraction)
            if fraction < 1.0:
                break
        return result_shape

    def movement_bound(item, midpoint_time, half_interval_seconds, midpoint_shape):
        active = None
        for leg in item["legs"]:
            start_time = leg["end_time"] - leg["duration"]
            if start_time - 1e-12 <= midpoint_time <= leg["end_time"] + 1e-12:
                active = leg
                break
        if active is None:
            return 0.0
        start_time = active["end_time"] - active["duration"]
        if active["profile_data"] is None:
            delta_fraction = half_interval_seconds / active["duration"]
        else:
            profile = active["profile_data"]
            midpoint_fraction = _profile_progress(
                profile, midpoint_time - start_time)
            before = _profile_progress(
                profile, midpoint_time - start_time - half_interval_seconds)
            after = _profile_progress(
                profile, midpoint_time - start_time + half_interval_seconds)
            delta_fraction = max(abs(midpoint_fraction - before),
                                 abs(after - midpoint_fraction))
        if active["type"] == "translation":
            return active["vector"].Length * delta_fraction
        box = midpoint_shape.BoundBox
        corners = [
            App.Vector(x, y, z)
            for x in (box.XMin, box.XMax)
            for y in (box.YMin, box.YMax)
            for z in (box.ZMin, box.ZMax)
        ]
        radius = max((corner - active["pivot"]).Length for corner in corners)
        half_angle = math.radians(abs(active["angle_degrees"]) * delta_fraction)
        return 2.0 * radius * math.sin(min(math.pi, half_angle) * 0.5)

    pair_reports = []
    total_evaluations = 0
    for i, first in enumerate(prepared):
        for second in prepared[i + 1:]:
            checks = []
            unresolved = []
            pair_status = "continuous-clearance-certified"
            min_distance = None
            max_overlap = 0.0
            pair_evaluations = 0

            def evaluate(timestamp, phase, interval_depth):
                nonlocal_placeholder = None
                first_pose = pose_at(first, timestamp)
                second_pose = pose_at(second, timestamp)
                common = first_pose.common(second_pose)
                overlap = abs(float(common.Volume)) if not common.isNull() else 0.0
                distance = float(first_pose.distToShape(second_pose)[0])
                checks.append({"phase": phase, "time": timestamp,
                               "depth": interval_depth,
                               "overlap_volume": overlap, "distance": distance})
                return first_pose, second_pose, overlap, distance

            for phase in phases:
                timestamp = phase * total_time
                try:
                    _, _, overlap, distance = evaluate(timestamp, phase, 0)
                    pair_evaluations += 1
                    min_distance = distance if min_distance is None else min(min_distance, distance)
                    max_overlap = max(max_overlap, overlap)
                    if overlap > volume_tol:
                        pair_status = "collision-at-sample"
                    elif distance + 1e-9 < clearance and pair_status != "collision-at-sample":
                        pair_status = "clearance-violation-at-sample"
                except Exception as exc:
                    pair_status = "incomplete-geometry-checks"
                    unresolved.append({"phase_start": phase, "phase_end": phase,
                                       "reason": "geometry-evaluation-failed", "error": str(exc)})

            if pair_status not in ("collision-at-sample", "incomplete-geometry-checks"):
                def certify_interval(t0, t1, depth):
                    nonlocal_state = None
                    mid = 0.5 * (t0 + t1)
                    phase_mid = mid / total_time
                    try:
                        first_pose, second_pose, overlap, distance = evaluate(mid, phase_mid, depth)
                    except Exception as exc:
                        unresolved.append({"phase_start": t0 / total_time,
                                           "phase_end": t1 / total_time,
                                           "reason": "geometry-evaluation-failed",
                                           "error": str(exc)})
                        return
                    nonlocal_min[0] = distance if nonlocal_min[0] is None else min(nonlocal_min[0], distance)
                    nonlocal_overlap[0] = max(nonlocal_overlap[0], overlap)
                    nonlocal_eval[0] += 1
                    if overlap > volume_tol:
                        nonlocal_status[0] = "collision-at-sample"
                        return
                    if distance + 1e-9 < clearance:
                        nonlocal_status[0] = "clearance-violation-at-sample"
                        return
                    half_seconds = 0.5 * (t1 - t0)
                    bound = (movement_bound(first, mid, half_seconds, first_pose) +
                             movement_bound(second, mid, half_seconds, second_pose))
                    if distance > clearance + bound + 1e-9:
                        return
                    if depth >= depth_limit or (t1 - t0) / total_time <= min_interval:
                        unresolved.append({"phase_start": t0 / total_time,
                                           "phase_end": t1 / total_time,
                                           "reason": "motion-bound-not-small-enough",
                                           "midpoint_distance": distance,
                                           "combined_motion_bound": bound})
                        return
                    if len(checks) + 2 > sample_limit:
                        unresolved.append({"phase_start": t0 / total_time,
                                           "phase_end": t1 / total_time,
                                           "reason": "sample-limit-reached",
                                           "midpoint_distance": distance,
                                           "combined_motion_bound": bound})
                        return
                    certify_interval(t0, mid, depth + 1)
                    certify_interval(mid, t1, depth + 1)

                nonlocal_min = [min_distance]
                nonlocal_overlap = [max_overlap]
                nonlocal_eval = [pair_evaluations]
                nonlocal_status = [pair_status]
                for phase_start, phase_end in zip(phases[:-1], phases[1:]):
                    if nonlocal_status[0] in ("collision-at-sample",
                                               "clearance-violation-at-sample",
                                               "incomplete-geometry-checks"):
                        break
                    certify_interval(phase_start * total_time,
                                     phase_end * total_time, 0)
                min_distance = nonlocal_min[0]
                max_overlap = nonlocal_overlap[0]
                pair_evaluations = nonlocal_eval[0]
                pair_status = nonlocal_status[0]
                if pair_status == "continuous-clearance-certified" and unresolved:
                    pair_status = "possible-interference-unresolved"
            pair_reports.append({"first_id": first["id"], "first_label": first["label"],
                                 "second_id": second["id"], "second_label": second["label"],
                                 "status": pair_status, "sample_checks": checks,
                                 "unresolved_intervals": unresolved,
                                 "minimum_sampled_distance": min_distance,
                                 "maximum_sampled_overlap_volume": max_overlap,
                                 "geometry_evaluations": pair_evaluations})

    if any(pair["status"] == "collision-at-sample" for pair in pair_reports):
        overall = "collision-at-sample"
    elif any(pair["status"] == "clearance-violation-at-sample" for pair in pair_reports):
        overall = "clearance-violation-at-sample"
    elif any(pair["status"] == "incomplete-geometry-checks" for pair in pair_reports):
        overall = "incomplete-geometry-checks"
    elif any(pair["status"] == "possible-interference-unresolved" for pair in pair_reports):
        overall = "possible-interference-unresolved"
    else:
        overall = "continuous-clearance-certified"
    total_evaluations = sum(pair["geometry_evaluations"] for pair in pair_reports)
    return {"status": overall, "component_count": len(prepared),
            "pair_count": len(pair_reports), "pairwise_checks": pair_reports,
            "sample_count": len(phases), "total_geometry_evaluations": total_evaluations,
            "sample_phases": phases, "total_duration_seconds": total_time,
            "required_clearance": clearance, "volume_tolerance": volume_tol,
            "max_phase_step_requested": step,
            "max_subdivision_depth": depth_limit,
            "minimum_phase_interval": min_interval,
            "method": ("Synchronized global timestamps include every motion-leg boundary. "
                       "Between timestamps, adaptive interval subdivision uses a conservative "
                       "rigid-body displacement bound: translational travel plus the maximum "
                       "rotational chord displacement based on the midpoint bounding-box radius "
                       "about the fixed world pivot. An interval is certified only if midpoint "
                       "separation exceeds required clearance plus both bodies' displacement "
                       "bounds. Unresolved intervals are reported, never silently treated as clear. "
                       "This bound assumes the specified piecewise linear or trapezoidal rest-to-rest rigid motions and "
                       "fixed-axis rotations; actuator lag, flexible bodies, "
                       "contact dynamics and machine interlocks are not modeled.")}


def plan_mold_mechanism_sequence(components, dependencies=None):
    """Build deterministic parallel opening stages from mechanism dependencies.

    Each component is a mapping with id, optional label/kind and optional
    requires list. The optional dependencies mapping can add prerequisite IDs.
    Edges point from prerequisite to dependent component.
    """
    if isinstance(components, (str, bytes)):
        raise ValueError("Mechanism components must be a sequence of mappings.")
    try:
        entries = list(components)
    except TypeError:
        raise ValueError("Mechanism components must be iterable.")
    if not entries:
        raise ValueError("At least one mechanism component is required.")
    nodes = {}
    order = []
    for index, entry in enumerate(entries, 1):
        if not hasattr(entry, "get"):
            raise ValueError("Mechanism component {} must be a mapping.".format(index))
        identifier = str(entry.get("id", "")).strip()
        if not identifier:
            raise ValueError("Mechanism component {} needs a non-empty id.".format(index))
        if identifier in nodes:
            raise ValueError("Duplicate mechanism component id: {}.".format(identifier))
        label = str(entry.get("label", identifier)).strip() or identifier
        kind = str(entry.get("kind", "component")).strip().lower() or "component"
        raw_requires = entry.get("requires", [])
        if isinstance(raw_requires, (str, bytes)):
            raise ValueError("Prerequisites for {} must be a list of ids.".format(identifier))
        try:
            requires = [str(value).strip() for value in raw_requires]
        except TypeError:
            raise ValueError("Prerequisites for {} must be iterable.".format(identifier))
        if any(not value for value in requires):
            raise ValueError("Prerequisite ids for {} cannot be empty.".format(identifier))
        if len(set(requires)) != len(requires):
            raise ValueError("Duplicate prerequisite for {}.".format(identifier))
        nodes[identifier] = {"id": identifier, "label": label, "kind": kind,
                             "requires": list(requires)}
        order.append(identifier)
    if dependencies is not None:
        if not hasattr(dependencies, "items"):
            raise ValueError("Additional dependencies must be a mapping.")
        for identifier, required in dependencies.items():
            identifier = str(identifier)
            if identifier not in nodes:
                raise ValueError("Dependency target is unknown: {}.".format(identifier))
            if isinstance(required, (str, bytes)):
                raise ValueError("Dependencies for {} must be a list.".format(identifier))
            try:
                required_ids = [str(value).strip() for value in required]
            except TypeError:
                raise ValueError("Dependencies for {} must be iterable.".format(identifier))
            nodes[identifier]["requires"].extend(required_ids)
            if len(set(nodes[identifier]["requires"])) != len(nodes[identifier]["requires"]):
                raise ValueError("Duplicate dependency for {}.".format(identifier))
    for identifier, node in nodes.items():
        missing = [value for value in node["requires"] if value not in nodes]
        if missing:
            raise ValueError("Unknown prerequisites for {}: {}.".format(
                identifier, ", ".join(missing)))
        if identifier in node["requires"]:
            raise ValueError("Component {} cannot depend on itself.".format(identifier))

    remaining = set(order)
    completed = set()
    stages = []
    while remaining:
        ready = [identifier for identifier in order
                 if identifier in remaining and
                 set(nodes[identifier]["requires"]).issubset(completed)]
        if not ready:
            blocked = {identifier: [value for value in nodes[identifier]["requires"]
                                    if value in remaining]
                       for identifier in order if identifier in remaining}
            raise ValueError("Cyclic mechanism dependencies detected: {}.".format(
                "; ".join("{} <- {}".format(key, ",".join(value))
                          for key, value in blocked.items())))
        stage_number = len(stages) + 1
        stage = {"stage": stage_number, "components": [
            {"id": nodes[identifier]["id"], "label": nodes[identifier]["label"],
             "kind": nodes[identifier]["kind"],
             "requires": list(nodes[identifier]["requires"])}
            for identifier in ready]}
        stages.append(stage)
        completed.update(ready)
        remaining.difference_update(ready)

    sequence = [component for stage in stages for component in stage["components"]]
    return {"status": "dependency-order-valid", "component_count": len(nodes),
            "stage_count": len(stages), "parallel_capacity": max(
                len(stage["components"]) for stage in stages),
            "stages": stages, "sequence": sequence,
            "dependency_edges": [
                {"prerequisite": prerequisite, "dependent": identifier}
                for identifier in order for prerequisite in nodes[identifier]["requires"]],
            "method": ("Deterministic Kahn topological layering. Components in the same "
                       "stage have no direct or transitive prerequisite ordering between "
                       "them in the supplied graph; parallel execution is only a logical "
                       "opportunity, not a verified collision-free motion plan. Geometry, "
                       "timing, actuator limits and machine safety interlocks require "
                       "separate motion analysis.")}



def plan_side_action_release_sequence(undercut_result, side_actions,
                                     ejection_action=None,
                                     stationary_components=None):
    """Build an explicit dependency plan linking candidate undercuts to actions.

    Each side action maps one or more candidate face indices to a mechanism
    component id. The caller supplies dependencies; this function does not
    infer mechanical precedence from visibility samples. If an ejection_action
    is supplied, it is scheduled after every side action by default, plus any
    additional prerequisites supplied in its ``requires`` list.
    """
    if not hasattr(undercut_result, "get"):
        raise ValueError("Undercut analysis result must be a mapping.")
    candidate_raw = undercut_result.get("potential_side_action_faces")
    if isinstance(candidate_raw, (str, bytes)) or candidate_raw is None:
        raise ValueError("Undercut candidate face indices must be a sequence.")
    try:
        candidate_faces = [int(value) for value in candidate_raw]
    except (TypeError, ValueError):
        raise ValueError("Undercut candidate face indices must be integers.")
    if any(value < 1 for value in candidate_faces) or len(set(candidate_faces)) != len(candidate_faces):
        raise ValueError("Undercut candidate face indices must be unique positive integers.")
    candidate_set = set(candidate_faces)
    if isinstance(side_actions, (str, bytes)):
        raise ValueError("Side actions must be a sequence of mappings.")
    try:
        actions = list(side_actions)
    except TypeError:
        raise ValueError("Side actions must be iterable.")
    if candidate_set and not actions:
        raise ValueError("Every candidate undercut face must be assigned to a side action.")
    definitions = []
    assigned = {}
    action_ids = set()
    face_map = []
    for index, action in enumerate(actions, 1):
        if not hasattr(action, "get"):
            raise ValueError("Side action {} must be a mapping.".format(index))
        identifier = str(action.get("id", "")).strip()
        if not identifier or identifier in action_ids:
            raise ValueError("Side-action ids must be unique and non-empty.")
        action_ids.add(identifier)
        raw_faces = action.get("face_indices", [])
        if isinstance(raw_faces, (str, bytes)):
            raise ValueError("Face indices for {} must be a sequence.".format(identifier))
        try:
            face_indices = [int(value) for value in raw_faces]
        except (TypeError, ValueError):
            raise ValueError("Face indices for {} must be integers.".format(identifier))
        if not face_indices or len(set(face_indices)) != len(face_indices):
            raise ValueError("Side action {} needs unique candidate face indices.".format(identifier))
        unknown = sorted(set(face_indices) - candidate_set)
        if unknown:
            raise ValueError("Side action {} references non-candidate faces: {}.".format(
                identifier, ", ".join(str(value) for value in unknown)))
        for face_index in face_indices:
            if face_index in assigned:
                raise ValueError("Candidate face {} is assigned to multiple side actions.".format(face_index))
            assigned[face_index] = identifier
        requires = action.get("requires", [])
        if isinstance(requires, (str, bytes)):
            raise ValueError("Prerequisites for {} must be a list.".format(identifier))
        definitions.append({
            "id": identifier,
            "label": str(action.get("label", identifier)),
            "kind": str(action.get("kind", "side_action")),
            "requires": list(requires),
        })
        face_map.append({"action_id": identifier, "face_indices": face_indices})
    missing = sorted(candidate_set - set(assigned))
    if missing:
        raise ValueError("Candidate faces are not assigned to a side action: {}.".format(
            ", ".join(str(value) for value in missing)))
    if stationary_components is not None:
        if isinstance(stationary_components, (str, bytes)):
            raise ValueError("Stationary components must be a sequence of mappings.")
        try:
            fixed_items = list(stationary_components)
        except TypeError:
            raise ValueError("Stationary components must be iterable.")
        for index, fixed in enumerate(fixed_items, 1):
            if not hasattr(fixed, "get"):
                raise ValueError("Stationary component {} must be a mapping.".format(index))
            identifier = str(fixed.get("id", "")).strip()
            if not identifier or identifier in action_ids:
                raise ValueError("Stationary component ids must be unique and not overlap action ids.")
            action_ids.add(identifier)
            requires = fixed.get("requires", [])
            if isinstance(requires, (str, bytes)):
                raise ValueError("Stationary component prerequisites must be a list.")
            definitions.append({
                "id": identifier,
                "label": str(fixed.get("label", identifier)),
                "kind": str(fixed.get("kind", "fixed_component")),
                "requires": list(requires),
            })
    ejection_id = None
    if ejection_action is not None:
        if not hasattr(ejection_action, "get"):
            raise ValueError("Ejection action must be a mapping.")
        ejection_id = str(ejection_action.get("id", "")).strip()
        if not ejection_id or ejection_id in action_ids:
            raise ValueError("Ejection action needs a unique non-empty id.")
        extra_requires = ejection_action.get("requires", [])
        if isinstance(extra_requires, (str, bytes)):
            raise ValueError("Ejection prerequisites must be a list.")
        prerequisites = list(dict.fromkeys(list(action_ids) + list(extra_requires)))
        definitions.append({
            "id": ejection_id,
            "label": str(ejection_action.get("label", ejection_id)),
            "kind": str(ejection_action.get("kind", "part_ejection")),
            "requires": prerequisites,
        })
    plan = plan_mold_mechanism_sequence(definitions) if definitions else {
        "status": "no-side-actions-required", "component_count": 0,
        "stage_count": 0, "parallel_capacity": 0, "stages": [],
        "sequence": [], "dependency_edges": [],
        "method": "No potential side-action faces were supplied."
    }
    trapped_faces = undercut_result.get("blocked_from_both_directions_faces", [])
    return {
        "status": "release-order-planned" if definitions else "no-side-actions-required",
        "candidate_face_count": len(candidate_set),
        "assigned_candidate_face_count": len(assigned),
        "unassigned_candidate_faces": missing,
        "side_action_face_map": face_map,
        "ejection_action_id": ejection_id,
        "blocked_from_both_directions_faces": list(trapped_faces),
        "blocked_faces_require_manual_review": bool(trapped_faces),
        "sequence_plan": plan,
        "method": ("Explicit user-authored face-to-mechanism mapping and dependency DAG. "
                   "Sampled undercut visibility identifies review candidates only; it "
                   "does not determine exact slider geometry, travel direction, stroke, "
                   "or mechanical release precedence. The ejection action is ordered "
                   "after all listed side actions, but this ordering is not a motion "
                   "clearance or physical demolding certificate.")
    }

def analyze_side_action_release_motion(components, release_plan,
                                      stage_motion_paths, stage_durations=None,
                                      required_clearance=0.0,
                                      volume_tolerance=1e-7,
                                      max_phase_step=0.02, max_samples=2001,
                                      max_subdivision_depth=12,
                                      min_phase_interval=1e-5):
    """Validate a planned side-action release order against the full mold.

    The release plan must come from `plan_side_action_release_sequence`. Motion
    paths are supplied per dependency stage using the same schema as
    `analyze_mold_mechanism_sequence_motion`; all non-moving mold components
    remain obstacles. This wrapper does not infer trajectories from face IDs.
    """
    if not hasattr(release_plan, "get"):
        raise ValueError("A side-action release plan mapping is required.")
    if release_plan.get("status") != "release-order-planned":
        raise ValueError("Release plan must contain a valid side-action sequence.")
    sequence_plan = release_plan.get("sequence_plan")
    if not hasattr(sequence_plan, "get") or not sequence_plan.get("stages"):
        raise ValueError("Release plan does not contain dependency stages.")
    result = analyze_mold_mechanism_sequence_motion(
        components, sequence_plan, stage_motion_paths,
        stage_durations=stage_durations,
        required_clearance=required_clearance,
        volume_tolerance=volume_tolerance,
        max_phase_step=max_phase_step, max_samples=max_samples,
        max_subdivision_depth=max_subdivision_depth,
        min_phase_interval=min_phase_interval)
    result["release_plan_status"] = release_plan["status"]
    result["candidate_face_count"] = release_plan.get("candidate_face_count", 0)
    result["side_action_face_map"] = release_plan.get("side_action_face_map", [])
    result["blocked_from_both_directions_faces"] = release_plan.get(
        "blocked_from_both_directions_faces", [])
    result["blocked_faces_require_manual_review"] = release_plan.get(
        "blocked_faces_require_manual_review", False)
    result["method"] += (" The stage order originated from an explicit undercut-face "
                         "to side-action mapping; face visibility did not generate "
                         "or validate the supplied motion paths.")
    return result
def analyze_mold_mechanism_sequence_motion(components, sequence_plan,
                                           stage_motion_paths,
                                           stage_durations=None,
                                           required_clearance=0.0,
                                           volume_tolerance=1e-7,
                                           max_phase_step=0.02,
                                           max_samples=2001,
                                           max_subdivision_depth=12,
                                           min_phase_interval=1e-5):
    """Validate each dependency stage against every other mold component.

    components: (id, label, shape) tuples for the complete mold mechanism set.
    stage_motion_paths: one mapping per planned stage, containing paths only
        for components that move in that stage. Every other component is held
        stationary for that stage. Active paths may finish early and then hold.
    stage_durations: optional positive duration per stage; if omitted, the
        longest active path determines that stage's duration.
    """
    if not hasattr(sequence_plan, "get") or sequence_plan.get("status") != "dependency-order-valid":
        raise ValueError("A valid dependency-order plan is required.")
    component_items = list(components or [])
    if len(component_items) < 2:
        raise ValueError("At least two mold components are required for sequence motion analysis.")
    component_map = {}
    for index, item in enumerate(component_items, 1):
        if not isinstance(item, (tuple, list)) or len(item) != 3:
            raise ValueError("Component {} must be an (id, label, shape) tuple.".format(index))
        identifier, label, shape = item
        if not identifier or identifier in component_map:
            raise ValueError("Mold component identifiers must be unique and non-empty.")
        _validate_component_shape(shape, label)
        component_map[identifier] = (identifier, label, shape)
    planned_ids = [entry["id"] for entry in sequence_plan.get("sequence", [])]
    if set(planned_ids) != set(component_map) or len(planned_ids) != len(component_map):
        raise ValueError("Sequence plan must contain exactly the supplied mold components.")
    stages = sequence_plan.get("stages", [])
    if not isinstance(stages, (list, tuple)) or not stages:
        raise ValueError("The dependency plan must contain at least one stage.")
    staged_ids = []
    for stage_index, stage in enumerate(stages, 1):
        if not hasattr(stage, "get"):
            raise ValueError("Dependency stage {} must be a mapping.".format(stage_index))
        if int(stage.get("stage", stage_index)) != stage_index:
            raise ValueError("Dependency stage indices must be consecutive and ordered.")
        entries = stage.get("components")
        if not isinstance(entries, (list, tuple)) or not entries:
            raise ValueError("Dependency stage {} must contain components.".format(stage_index))
        for entry in entries:
            if not hasattr(entry, "get"):
                raise ValueError("Every staged component must be a mapping.")
            identifier = str(entry.get("id", "")).strip()
            if not identifier:
                raise ValueError("Every staged component needs a non-empty id.")
            staged_ids.append(identifier)
    if len(staged_ids) != len(set(staged_ids)) or set(staged_ids) != set(component_map):
        raise ValueError("Dependency stages must contain every supplied component exactly once.")
    if staged_ids != planned_ids:
        raise ValueError("Flattened dependency stages must match the plan's declared sequence order.")
    if not isinstance(stage_motion_paths, (list, tuple)) or len(stage_motion_paths) != len(stages):
        raise ValueError("Provide exactly one motion-path mapping for each dependency stage.")
    if stage_durations is not None:
        if not isinstance(stage_durations, (list, tuple)) or len(stage_durations) != len(stages):
            raise ValueError("Stage durations must contain one value per dependency stage.")
    stage_reports = []
    all_statuses = []
    for stage_index, stage in enumerate(stages):
        stage_ids = {entry["id"] for entry in stage.get("components", [])}
        raw_paths = stage_motion_paths[stage_index]
        if not hasattr(raw_paths, "items"):
            raise ValueError("Motion paths for stage {} must be a mapping.".format(stage_index + 1))
        if not raw_paths and stage_durations is None:
            raise ValueError("An empty stage requires an explicit positive stage duration.")
        unknown = set(raw_paths) - stage_ids
        if unknown:
            raise ValueError("Stage {} contains paths for components outside that stage: {}.".format(
                stage_index + 1, ", ".join(sorted(str(value) for value in unknown))))
        active_durations = []
        normalized_paths = {}
        for identifier, path in raw_paths.items():
            if isinstance(path, (str, bytes)):
                raise ValueError("Stage {} path for {} must be a leg sequence.".format(
                    stage_index + 1, identifier))
            try:
                legs = list(path)
            except TypeError:
                raise ValueError("Stage {} path for {} must be iterable.".format(
                    stage_index + 1, identifier))
            if not legs:
                raise ValueError("Stage {} path for {} cannot be empty.".format(
                    stage_index + 1, identifier))
            normalized_paths[identifier] = legs
            duration = 0.0
            for leg in legs:
                if not hasattr(leg, "get"):
                    raise ValueError("Stage {} path legs must be mappings.".format(stage_index + 1))
                leg_duration = float(leg.get("duration"))
                if not math.isfinite(leg_duration) or leg_duration <= 0.0:
                    raise ValueError("Stage {} leg durations must be finite and positive.".format(
                        stage_index + 1))
                duration += leg_duration
            active_durations.append(duration)
        duration = (max(active_durations) if stage_durations is None
                    else float(stage_durations[stage_index]))
        if not math.isfinite(duration) or duration <= 0.0:
            raise ValueError("Stage {} duration must be finite and positive.".format(stage_index + 1))
        if any(value > duration + 1e-9 for value in active_durations):
            raise ValueError("A motion path in stage {} exceeds the stage duration.".format(
                stage_index + 1))
        synchronized_paths = {}
        for identifier in component_map:
            if identifier in normalized_paths:
                active_path = list(normalized_paths[identifier])
                active_duration = sum(float(leg["duration"]) for leg in active_path)
                if active_duration < duration - 1e-9:
                    active_path.append({
                        "type": "translation", "vector": (0.0, 0.0, 0.0),
                        "duration": duration - active_duration})
                synchronized_paths[identifier] = active_path
            else:
                synchronized_paths[identifier] = [
                    {"type": "translation", "vector": (0.0, 0.0, 0.0),
                     "duration": duration}]
        analysis = analyze_time_synchronized_multiaxis_paths(
            list(component_map.values()), synchronized_paths,
            required_clearance=required_clearance,
            volume_tolerance=volume_tolerance,
            max_phase_step=max_phase_step, max_samples=max_samples,
            max_subdivision_depth=max_subdivision_depth,
            min_phase_interval=min_phase_interval)
        report = {"stage": stage_index + 1,
                  "component_ids": [entry["id"] for entry in stage.get("components", [])],
                  "moving_component_ids": list(normalized_paths.keys()),
                  "stage_duration_seconds": duration,
                  "analysis": analysis}
        stage_reports.append(report)
        all_statuses.append(analysis["status"])
        if analysis["status"] in ("collision-at-sample",
                                  "clearance-violation-at-sample",
                                  "incomplete-geometry-checks",
                                  "possible-interference-unresolved"):
            # Do not propagate an uncertain pose into later stages. A later
            # stage is meaningful only when the preceding stage is certified.
            break
        # Carry each completed stage's final rigid pose into the next stage.
        for identifier, path in normalized_paths.items():
            current_id, current_label, current_shape = component_map[identifier]
            final_shape = current_shape.copy()
            for leg in path:
                kind = str(leg.get("type", "")).strip().lower()
                if kind == "translation":
                    vector = _as_point(leg.get("vector"),
                                       "Stage {} translation".format(stage_index + 1))
                    final_shape.translate(vector)
                elif kind == "rotation":
                    pivot = _as_point(leg.get("pivot"),
                                      "Stage {} rotation pivot".format(stage_index + 1))
                    axis = _as_vector(leg.get("axis"),
                                      "Stage {} rotation axis".format(stage_index + 1))
                    angle = float(leg.get("angle_degrees"))
                    if not math.isfinite(angle) or abs(angle) <= 1e-12 or abs(angle) > 360.0:
                        raise ValueError("Stage {} rotation angle is invalid.".format(stage_index + 1))
                    final_shape.rotate(pivot, axis, angle)
                else:
                    raise ValueError("Unsupported motion leg in completed stage.")
            component_map[identifier] = (current_id, current_label, final_shape)
    if "collision-at-sample" in all_statuses:
        overall = "collision-at-sample"
    elif "clearance-violation-at-sample" in all_statuses:
        overall = "clearance-violation-at-sample"
    elif "incomplete-geometry-checks" in all_statuses:
        overall = "incomplete-geometry-checks"
    elif "possible-interference-unresolved" in all_statuses:
        overall = "possible-interference-unresolved"
    elif len(stage_reports) != len(stages):
        overall = "sequence-analysis-incomplete"
    else:
        overall = "all-stages-continuous-clearance-certified"
    return {"status": overall, "planned_stage_count": len(stages),
            "analyzed_stage_count": len(stage_reports),
            "component_count": len(component_map),
            "stage_reports": stage_reports,
            "total_geometry_evaluations": sum(
                report["analysis"]["total_geometry_evaluations"]
                for report in stage_reports),
            "method": ("Each dependency stage is checked against the complete mold component "
                       "set. Components without a path in the active stage are held stationary; "
                       "active components hold their final pose after their path ends. Each stage "
                       "uses adaptive conservative synchronized rigid-motion clearance analysis. "
                       "This validates stages independently, not transition dynamics between "
                       "stages, accumulated machine compliance, actuator synchronization error, "
                       "or physical safety interlocks. Logical parallel eligibility is not "
                       "assumed collision-free; all pairs are geometrically evaluated.")}
