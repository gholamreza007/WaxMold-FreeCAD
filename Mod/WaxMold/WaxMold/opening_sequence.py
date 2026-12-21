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


def _validate_component_shape(shape, label):
    if shape is None or shape.isNull() or not shape.isValid() or not shape.Solids:
        raise ValueError("{} must contain valid solid geometry.".format(label))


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
