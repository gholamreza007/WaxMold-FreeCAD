"""Approximate multi-sample draft/face-orientation screening.

This samples the trimmed face domain. It is not a visibility-based undercut
solver and does not prove that a face can be released from the mold.
"""
import math
from .pull_direction import normalized, face_normal_at_center


def _face_samples(face, divisions=5):
    """Return valid unit normals at a UV grid of points inside a trimmed face."""
    u0, u1, v0, v1 = face.ParameterRange
    normals = []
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
                normals.append(normal)
            except Exception:
                continue
    if not normals:
        normals.append(face_normal_at_center(face))
    return normals


def analyze_draft(shape, pull_direction, minimum_draft_degrees=1.0,
                  samples_per_axis=5):
    if shape is None or shape.isNull():
        raise ValueError("A non-null shape is required.")
    if not shape.isValid():
        raise ValueError("Shape is invalid; repair it before draft analysis.")

    axis = normalized(pull_direction)
    threshold = float(minimum_draft_degrees)
    if threshold < 0.0 or threshold >= 90.0:
        raise ValueError("Minimum draft must be between 0 and 90 degrees.")
    divisions = int(samples_per_axis)
    if divisions < 2 or divisions > 15:
        raise ValueError("Samples per axis must be between 2 and 15.")

    records = []
    low_draft = []
    total_samples = 0
    for index, face in enumerate(shape.Faces, 1):
        normals = _face_samples(face, divisions)
        angles = []
        orientations = set()
        for normal in normals:
            dot = max(-1.0, min(1.0, normal.dot(axis)))
            angles.append(math.degrees(math.asin(min(1.0, abs(dot)))))
            if dot > 1e-7:
                orientations.add("faces along pull")
            elif dot < -1e-7:
                orientations.add("faces against pull")
            else:
                orientations.add("approximately parallel to pull")
        total_samples += len(normals)
        minimum = min(angles)
        maximum = max(angles)
        is_low = minimum < threshold
        record = {
            "face": index,
            "area": float(face.Area),
            "sample_count": len(normals),
            "minimum_draft_degrees": minimum,
            "maximum_draft_degrees": maximum,
            "orientation": ", ".join(sorted(orientations)),
            "low_draft": is_low,
        }
        records.append(record)
        if is_low:
            low_draft.append(index)

    return {
        "pull_direction": (axis.x, axis.y, axis.z),
        "minimum_draft_degrees": threshold,
        "face_count": len(records),
        "sample_count": total_samples,
        "low_draft_faces": low_draft,
        "faces": records,
        "note": ("UV-grid sampling across trimmed face regions. Curved-face variation is better screened, "
                 "but visibility, occlusion, mold-side assignment and true undercuts are not solved."),
    }
