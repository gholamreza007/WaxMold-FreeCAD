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
