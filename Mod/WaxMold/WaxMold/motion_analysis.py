"""Sampled translational mold-motion interference analysis.

This module evaluates a moving solid against fixed obstacle solids at user-
specified positions along a straight translation. It reports volumetric
interference and geometric distance at each sampled position. It is a discrete
motion screen, not a continuous swept-volume proof or a substitute for machine
kinematics, tolerance analysis, or validation in the target FreeCAD version.
"""
import math
import FreeCAD as App


def _valid_solid(shape, label, require_single=True):
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("{} must be a valid, non-null shape.".format(label))
    solid_count = len(shape.Solids)
    if solid_count < 1:
        raise ValueError("{} must contain at least one solid.".format(label))
    if require_single and solid_count != 1:
        raise ValueError("{} must contain exactly one solid.".format(label))


def _shape_distance(first, second):
    """Return minimum shape distance, or None if the kernel cannot calculate it."""
    try:
        result = first.distToShape(second)
        if result and result[0] is not None:
            return float(result[0])
    except Exception:
        pass
    return None


def analyze_translation_motion(moving_shape, obstacle_shapes, direction,
                               travel_distance, sample_count=100,
                               clearance_tolerance=1e-5,
                               volume_tolerance=1e-9):
    """Sample a linear opening/slider motion against fixed obstacle shapes.

    sample_count is the number of intervals; both endpoints are evaluated,
    so the total evaluated positions are sample_count + 1. No upper software
    cap is imposed. Smaller intervals improve detection but increase runtime.
    """
    _valid_solid(moving_shape, "Moving shape")
    obstacles = list(obstacle_shapes or [])
    if not obstacles:
        raise ValueError("At least one fixed obstacle shape is required.")
    for index, obstacle in enumerate(obstacles, 1):
        _valid_solid(obstacle, "Obstacle {}".format(index), require_single=False)

    axis = App.Vector(direction)
    if axis.Length <= 1e-12:
        raise ValueError("Motion direction must be non-zero.")
    axis.normalize()

    distance = float(travel_distance)
    if not math.isfinite(distance) or distance <= 0.0:
        raise ValueError("Travel distance must be a finite positive value.")
    intervals = int(sample_count)
    if intervals < 1:
        raise ValueError("Sample count must be at least 1.")
    clearance_tol = float(clearance_tolerance)
    volume_tol = float(volume_tolerance)
    if not math.isfinite(clearance_tol) or clearance_tol < 0.0:
        raise ValueError("Clearance tolerance must be finite and non-negative.")
    if not math.isfinite(volume_tol) or volume_tol < 0.0:
        raise ValueError("Volume tolerance must be finite and non-negative.")

    results = []
    first_clear = [None] * len(obstacles)
    first_interference = [None] * len(obstacles)
    minimum_clearance = [None] * len(obstacles)

    for sample_index in range(intervals + 1):
        travel = distance * float(sample_index) / float(intervals)
        moved = moving_shape.copy()
        moved.translate(axis * travel)
        sample_obstacles = []
        for obstacle_index, obstacle in enumerate(obstacles):
            try:
                overlap = moved.common(obstacle)
                overlap_volume = abs(float(overlap.Volume)) if not overlap.isNull() else 0.0
            except Exception as exc:
                raise RuntimeError(
                    "Boolean intersection failed at sample {} with obstacle {}: {}".format(
                        sample_index, obstacle_index + 1, exc))
            separation = _shape_distance(moved, obstacle)
            intersects = overlap_volume > volume_tol
            within_clearance = (
                separation is not None and separation <= clearance_tol
            )
            collision = intersects or within_clearance
            if collision and first_interference[obstacle_index] is None:
                first_interference[obstacle_index] = travel
            if not collision and first_clear[obstacle_index] is None:
                first_clear[obstacle_index] = travel
            if separation is not None:
                previous = minimum_clearance[obstacle_index]
                minimum_clearance[obstacle_index] = (
                    separation if previous is None else min(previous, separation)
                )
            sample_obstacles.append({
                "obstacle_index": obstacle_index + 1,
                "interference_volume": overlap_volume,
                "minimum_distance": separation,
                "volumetric_interference": intersects,
                "within_clearance_tolerance": within_clearance,
                "collision_at_sample": collision,
            })
        results.append({
            "sample_index": sample_index,
            "travel_distance": travel,
            "obstacles": sample_obstacles,
            "collision_with_any_obstacle": any(
                item["collision_at_sample"] for item in sample_obstacles
            ),
        })

    obstacle_summary = []
    for index in range(len(obstacles)):
        obstacle_summary.append({
            "obstacle_index": index + 1,
            "first_interference_sample_distance": first_interference[index],
            "first_clear_sample_distance": first_clear[index],
            "minimum_sampled_distance": minimum_clearance[index],
            "assessment": (
                "sampled-collision-detected"
                if first_interference[index] is not None
                else "no-collision-at-sampled-positions"
            ),
        })

    return {
        "motion_type": "straight_translation",
        "direction": (axis.x, axis.y, axis.z),
        "requested_travel_distance": distance,
        "sample_interval_count": intervals,
        "evaluated_position_count": intervals + 1,
        "clearance_tolerance": clearance_tol,
        "volume_tolerance": volume_tol,
        "obstacle_count": len(obstacles),
        "obstacles": obstacle_summary,
        "samples": results,
        "assessment": (
            "Discrete sampled translation only. No collision at sampled "
            "positions does not prove continuous collision-free motion; "
            "reduce interval spacing and validate swept motion and tolerances."
        ),
    }


def analyze_polyline_motion(moving_shape, obstacle_shapes, segment_vectors,
                            sample_count=100, clearance_tolerance=1e-5,
                            volume_tolerance=1e-9):
    """Analyze a piecewise-linear translation path against fixed obstacles.

    segment_vectors are incremental displacement vectors, in order. Each
    segment begins where the previous segment ended. Every segment is sampled
    independently, including its endpoints. The moving solid is copied and
    translated to each segment's start pose; the input shape is never mutated.

    This remains a discrete collision screen. It does not certify the
    continuous swept volume between samples.
    """
    _valid_solid(moving_shape, "Moving shape")
    obstacles = list(obstacle_shapes or [])
    if not obstacles:
        raise ValueError("At least one fixed obstacle shape is required.")
    for index, obstacle in enumerate(obstacles, 1):
        _valid_solid(obstacle, "Obstacle {}".format(index), require_single=False)

    vectors = []
    for index, value in enumerate(segment_vectors or [], 1):
        try:
            vector = App.Vector(value)
        except Exception:
            try:
                vector = App.Vector(float(value[0]), float(value[1]), float(value[2]))
            except Exception:
                raise ValueError("Path segment {} must be a 3D displacement vector.".format(index))
        if not all(math.isfinite(component) for component in
                   (vector.x, vector.y, vector.z)):
            raise ValueError("Path segment {} contains a non-finite value.".format(index))
        if vector.Length <= 1e-12:
            raise ValueError("Path segment {} has zero length.".format(index))
        vectors.append(vector)

    if not vectors:
        raise ValueError("At least one non-zero path segment is required.")

    intervals = int(sample_count)
    if intervals < 1:
        raise ValueError("Sample count must be at least 1.")
    clearance_tol = float(clearance_tolerance)
    volume_tol = float(volume_tolerance)
    if not math.isfinite(clearance_tol) or clearance_tol < 0.0:
        raise ValueError("Clearance tolerance must be finite and non-negative.")
    if not math.isfinite(volume_tol) or volume_tol < 0.0:
        raise ValueError("Volume tolerance must be finite and non-negative.")

    cumulative = App.Vector(0, 0, 0)
    segment_results = []
    path_collision = False
    first_path_collision = None
    path_minimum_clearance = [None] * len(obstacles)
    total_length = 0.0
    evaluated_positions = 0

    for segment_index, displacement in enumerate(vectors, 1):
        segment_length = displacement.Length
        segment_shape = moving_shape.copy()
        segment_shape.translate(cumulative)
        result = analyze_translation_motion(
            segment_shape, obstacles, displacement, segment_length,
            intervals, clearance_tol, volume_tol)

        for sample in result["samples"]:
            evaluated_positions += 1
            path_distance = total_length + sample["travel_distance"]
            if sample["collision_with_any_obstacle"]:
                path_collision = True
                if first_path_collision is None:
                    first_path_collision = {
                        "segment_index": segment_index,
                        "segment_travel_distance": sample["travel_distance"],
                        "cumulative_path_length": path_distance,
                        "sample_index": sample["sample_index"],
                    }
            for item in sample["obstacles"]:
                idx = item["obstacle_index"] - 1
                value = item["minimum_distance"]
                if value is not None:
                    old = path_minimum_clearance[idx]
                    path_minimum_clearance[idx] = (
                        value if old is None else min(old, value))

        segment_results.append({
            "segment_index": segment_index,
            "start_offset": (cumulative.x, cumulative.y, cumulative.z),
            "displacement": (displacement.x, displacement.y, displacement.z),
            "length": segment_length,
            "cumulative_start_length": total_length,
            "analysis": result,
        })
        cumulative = cumulative + displacement
        total_length += segment_length

    return {
        "motion_type": "piecewise_linear_translation",
        "segment_count": len(segment_results),
        "sample_interval_count_per_segment": intervals,
        "evaluated_position_count_including_shared_segment_endpoints":
            evaluated_positions,
        "total_path_length": total_length,
        "final_offset": (cumulative.x, cumulative.y, cumulative.z),
        "obstacle_count": len(obstacles),
        "path_collision_detected_at_sample": path_collision,
        "first_path_collision": first_path_collision,
        "minimum_sampled_clearance_by_obstacle": path_minimum_clearance,
        "segments": segment_results,
        "assessment": (
            "Discrete piecewise-linear path sampling only. A clear result "
            "does not prove continuous collision-free motion between samples "
            "or account for machine tolerances, deflection, or alternate "
            "kinematic constraints."
        ),
    }
