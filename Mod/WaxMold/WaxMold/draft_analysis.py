"""Approximate draft/face-orientation analysis for a chosen pull direction.

This samples one normal per face. It is a screening aid, not a complete
visibility-based undercut solver.
"""
import math
from .pull_direction import normalized, face_normal_at_center


def analyze_draft(shape, pull_direction, minimum_draft_degrees=1.0):
    if shape is None or shape.isNull():
        raise ValueError("A non-null shape is required.")
    if not shape.isValid():
        raise ValueError("Shape is invalid; repair it before draft analysis.")

    axis = normalized(pull_direction)
    threshold = float(minimum_draft_degrees)
    if threshold < 0.0 or threshold >= 90.0:
        raise ValueError("Minimum draft must be between 0 and 90 degrees.")

    records = []
    low_draft = []
    for index, face in enumerate(shape.Faces, 1):
        normal = face_normal_at_center(face)
        dot = max(-1.0, min(1.0, normal.dot(axis)))
        draft = math.degrees(math.asin(min(1.0, abs(dot))))
        if dot > 1e-7:
            side = "faces along pull"
        elif dot < -1e-7:
            side = "faces against pull"
        else:
            side = "approximately parallel to pull"
        record = {
            "face": index,
            "area": float(face.Area),
            "normal": (normal.x, normal.y, normal.z),
            "dot": dot,
            "draft_degrees": draft,
            "orientation": side,
            "low_draft": draft < threshold,
        }
        records.append(record)
        if record["low_draft"]:
            low_draft.append(index)

    return {
        "pull_direction": (axis.x, axis.y, axis.z),
        "minimum_draft_degrees": threshold,
        "face_count": len(records),
        "low_draft_faces": low_draft,
        "faces": records,
        "note": ("One normal sample per face. Curved faces, local draft variation, "
                 "occlusion and true undercuts require more advanced analysis."),
    }
