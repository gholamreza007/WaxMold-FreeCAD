"""Directional visibility screening for potential undercuts.

The algorithm casts short-to-long axial probe lines from sampled points on
trimmed faces. It reports geometric occlusion from the selected pull side.
It is a candidate detector only: tangent contacts, topology seams, draft,
parting surfaces and actual mold-side connectivity still require review.
"""
import math
import FreeCAD as App
import Part
from .pull_direction import normalized, face_normal_at_center


def _sample_face(face, divisions):
    u0, u1, v0, v1 = face.ParameterRange
    samples = []
    for iu in range(divisions):
        u = u0 + (u1 - u0) * (iu + 0.5) / divisions
        for iv in range(divisions):
            v = v0 + (v1 - v0) * (iv + 0.5) / divisions
            try:
                point = face.valueAt(u, v)
                if not face.isInside(point, 1e-7, True):
                    continue
                normal = face.normalAt(u, v)
                if normal.Length <= 1e-9:
                    continue
                normal.normalize()
                samples.append((point, normal))
            except Exception:
                continue
    if not samples:
        point = face.CenterOfMass
        normal = face_normal_at_center(face)
        samples.append((point, normal))
    return samples


def _ray_is_occluded(shape, point, normal, direction, epsilon, ray_length):
    # Move just outside the sampled face before casting. This avoids rays
    # coincident with side faces when the pull vector is tangent to them.
    start = point + normal * (2.0 * epsilon) + direction * epsilon
    end = start + direction * ray_length
    ray = Part.makeLine(start, end)
    section = shape.section(ray)
    # A line crossing the solid after leaving the sampled surface indicates
    # another portion of the part blocks axial access from this side.
    return bool(section.Vertexes or section.Edges)


def analyze_undercuts(shape, pull_direction, samples_per_axis=5,
                      occlusion_tolerance=1e-5):
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid, non-null pattern shape is required.")
    if len(shape.Solids) != 1:
        raise ValueError("Undercut screening currently requires exactly one solid.")
    axis = normalized(pull_direction)
    divisions = int(samples_per_axis)
    if divisions < 2 or divisions > 12:
        raise ValueError("Samples per axis must be between 2 and 12.")

    diagonal = max(shape.BoundBox.DiagonalLength, 1.0)
    epsilon = max(diagonal * 1e-7, float(occlusion_tolerance))
    ray_length = diagonal * 2.5 + epsilon
    face_results = []
    candidate_faces = []
    total_samples = 0

    for face_index, face in enumerate(shape.Faces, 1):
        samples = _sample_face(face, divisions)
        plus_blocked = 0
        minus_blocked = 0
        near_parallel = 0
        for point, normal in samples:
            total_samples += 1
            dot = max(-1.0, min(1.0, normal.dot(axis)))
            if abs(dot) < 0.05:
                near_parallel += 1
            if _ray_is_occluded(shape, point, normal, axis, epsilon, ray_length):
                plus_blocked += 1
            if _ray_is_occluded(shape, point, normal, axis.negative(), epsilon, ray_length):
                minus_blocked += 1

        count = len(samples)
        plus_ratio = float(plus_blocked) / count
        minus_ratio = float(minus_blocked) / count
        # Strongly blocked from the selected opening direction, but accessible
        # from the opposite side: flag for human review as a side-action candidate.
        candidate = plus_ratio >= 0.5 and minus_ratio < 0.5
        if candidate:
            candidate_faces.append(face_index)
        face_results.append({
            "face": face_index,
            "area": float(face.Area),
            "sample_count": count,
            "occluded_from_pull_fraction": plus_ratio,
            "occluded_from_opposite_fraction": minus_ratio,
            "near_parallel_samples": near_parallel,
            "potential_side_action": candidate,
        })

    return {
        "pull_direction": (axis.x, axis.y, axis.z),
        "face_count": len(face_results),
        "sample_count": total_samples,
        "potential_side_action_faces": candidate_faces,
        "faces": face_results,
        "note": ("Directional ray-occlusion screening only. A flagged face is a review candidate, not a proven undercut; "
                 "unflagged faces are not guaranteed to release. Validate with parting topology and mold-motion analysis."),
    }
