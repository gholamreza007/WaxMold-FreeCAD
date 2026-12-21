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

    def evaluate(candidate, obstacle):
        key = (candidate["id"], obstacle["id"])
        if key not in pair_cache:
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
            status = "clear" if not blocked_segments else (
                "unavailable" if any(
                    entry["status"] == "unavailable" for entry in segment_checks)
                else "blocked")
            pair_cache[key] = {
                "candidate_id": candidate["id"],
                "candidate_label": candidate["label"],
                "obstacle_id": obstacle["id"],
                "obstacle_label": obstacle["label"],
                "status": status,
                "blocked_segments": blocked_segments,
                "minimum_sampled_clearance": minimum_distance,
                "segment_checks": segment_checks,
            }
        return pair_cache[key]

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

    return {
        "status": status,
        "component_count": len(unique),
        "removed_component_count": len(sequence),
        "unresolved_components": unresolved,
        "opening_sequence": sequence,
        "rounds": rounds,
        "pairwise_motion_checks": list(pair_cache.values()),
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
