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


def create_undercut_review_object(doc, source_obj, result,
                                  label="Potential side-action face candidates"):
    """Create a visible review compound from the flagged source faces.

    The output is intentionally a review marker only; it is not a generated
    slider/core solid and does not claim that a flagged face requires a side
    action.
    """
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A source Part object is required.")
    if not isinstance(result, dict) or "potential_side_action_faces" not in result:
        raise ValueError("A valid undercut analysis result is required.")
    indices = sorted(set(int(index) for index in result["potential_side_action_faces"]))
    if not indices:
        raise ValueError("No potential side-action faces were flagged.")
    faces = source_obj.Shape.Faces
    if any(index < 1 or index > len(faces) for index in indices):
        raise ValueError("Undercut result contains a face index outside the source shape.")
    compound = Part.makeCompound([faces[index - 1].copy() for index in indices])
    if compound.isNull() or not compound.isValid():
        raise RuntimeError("Could not create a valid undercut review compound.")
    obj = doc.addObject("Part::Feature", "WaxMoldUndercutCandidates")
    obj.Label = label
    obj.Shape = compound
    obj.ViewObject.ShapeColor = (0.95, 0.18, 0.12)
    obj.ViewObject.Transparency = 35
    obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
    obj.SourcePattern = source_obj
    obj.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
    obj.PullDirection = App.Vector(*result["pull_direction"])
    obj.addProperty("App::PropertyString", "CandidateFaceIndices", "WaxMold")
    obj.CandidateFaceIndices = ", ".join(str(index) for index in indices)
    obj.addProperty("App::PropertyInteger", "CandidateFaceCount", "WaxMold")
    obj.CandidateFaceCount = len(indices)
    obj.addProperty("App::PropertyInteger", "SamplesPerFace", "WaxMold")
    counts = [entry["sample_count"] for entry in result["faces"]]
    obj.SamplesPerFace = int(round(sum(counts) / float(len(counts)))) if counts else 0
    obj.addProperty("App::PropertyString", "ReviewStatus", "WaxMold")
    obj.ReviewStatus = "Heuristic face markers only; side-action geometry and release validation are not generated."
    doc.recompute()
    return obj
