"""Automatic pull-direction screening for wax-pattern mold design.

This module proposes and ranks candidate axes. It is a directional visibility
heuristic, not a proof of demolding or a substitute for motion/collision checks.
"""
import FreeCAD as App
from .pull_direction import normalized, face_normal_at_center
from .undercut_analysis import analyze_undercuts


def _direction_key(vector, digits=9):
    axis = normalized(vector)
    values = (round(axis.x, digits), round(axis.y, digits),
              round(axis.z, digits))
    # Keep opposite directions distinct: opening from +Z differs from -Z.
    return values


def generate_pull_direction_candidates(shape):
    """Build deterministic axes from world axes and every planar face normal."""
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid pattern shape is required.")
    candidates = [
        App.Vector(1, 0, 0), App.Vector(-1, 0, 0),
        App.Vector(0, 1, 0), App.Vector(0, -1, 0),
        App.Vector(0, 0, 1), App.Vector(0, 0, -1),
    ]
    face_normals = []
    for index, face in enumerate(shape.Faces, 1):
        try:
            # Use every face, including curved faces, as a geometry-derived
            # candidate source. Curved-face center normals are only samples.
            normal = face_normal_at_center(face)
            face_normals.append((float(face.Area), index, normal))
        except Exception:
            continue
    face_normals.sort(key=lambda item: (-item[0], item[1]))
    for area, index, normal in face_normals:
        candidates.extend((normal, normal.negative()))

    unique = {}
    for vector in candidates:
        try:
            axis = normalized(vector)
            unique.setdefault(_direction_key(axis), axis)
        except Exception:
            continue
    return list(unique.values())


def rank_pull_directions(shape, samples_per_axis=3):
    """Rank candidate axes by screened side-action area and face count.

    The score penalizes area-weighted directional occlusion first, then the
    number of flagged faces. This is only a coarse screening metric.
    """
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid pattern shape is required.")
    if len(shape.Solids) != 1:
        raise ValueError("Automatic pull-direction screening requires one solid.")
    directions = generate_pull_direction_candidates(shape)
    face_areas = [float(face.Area) for face in shape.Faces]
    total_area = sum(face_areas)
    if total_area <= 1e-12:
        raise ValueError("Pattern has no measurable surface area.")

    face_count_used = len(shape.Faces)
    results = []
    for axis in directions:
        analysis = analyze_undercuts(
            shape, axis, samples_per_axis=samples_per_axis)
        flagged = set(analysis["potential_side_action_faces"])
        flagged_area = sum(face_areas[index - 1] for index in flagged)
        area_fraction = flagged_area / total_area
        face_fraction = (float(len(flagged)) / float(len(face_areas))
                         if face_areas else 1.0)
        # Prefer lower occluded area; face fraction is a weaker tie-breaker.
        score = 1.0 - (0.85 * area_fraction + 0.15 * face_fraction)
        results.append({
            "direction": (axis.x, axis.y, axis.z),
            "score": score,
            "potential_side_action_face_count": len(flagged),
            "potential_side_action_area": flagged_area,
            "potential_side_action_area_fraction": area_fraction,
            "potential_side_action_face_fraction": face_fraction,
            "sample_count": analysis["sample_count"],
            "candidate_faces": sorted(flagged),
            "assessment": "heuristic-direction-screening-only",
        })

    results.sort(key=lambda item: (
        item["score"],
        -item["potential_side_action_area_fraction"],
        -item["potential_side_action_face_count"]), reverse=True)
    for rank, item in enumerate(results, 1):
        item["rank"] = rank
        item["candidate_direction_count"] = len(directions)
        item["face_count_used"] = face_count_used
    return results
