"""Multi-sample draft-angle screening and persistent review geometry.

Angles are measured between the face tangent plane and the pull axis:
0 degrees is parallel to the pull axis (zero draft), 90 degrees is
perpendicular to it. This is a geometric screening metric, not a release proof.
"""
import json
import math
import FreeCAD as App
import Part
from .pull_direction import normalized, face_normal_at_center


def _face_samples(face, divisions=5):
    """Return valid unit normals at UV cell centers inside a trimmed face."""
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


def _percentile(values, fraction):
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return 0.0
    position = (len(ordered) - 1) * fraction
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    blend = position - lower
    return ordered[lower] * (1.0 - blend) + ordered[upper] * blend


def analyze_draft(shape, pull_direction, minimum_draft_degrees=1.0,
                  samples_per_axis=5):
    """Analyze per-face draft distribution with orientation and margin metrics.

    Face sample ratios are not exact surface-area fractions. Face normals are
    oriented by the source B-rep; positive/negative pull alignment is retained
    separately so the two mold sides can be reviewed independently.
    """
    if shape is None or shape.isNull():
        raise ValueError("A non-null shape is required.")
    if not shape.isValid():
        raise ValueError("Shape is invalid; repair it before draft analysis.")
    if len(shape.Solids) != 1:
        raise ValueError("Draft screening currently requires exactly one solid.")

    axis = normalized(pull_direction)
    threshold = float(minimum_draft_degrees)
    if not math.isfinite(threshold) or threshold < 0.0 or threshold >= 90.0:
        raise ValueError("Minimum draft must be finite and between 0 and 90 degrees.")
    divisions = int(samples_per_axis)
    if divisions < 2 or divisions > 30:
        raise ValueError("Samples per axis must be between 2 and 30.")

    records = []
    low_draft = []
    total_samples = 0
    total_area = sum(float(face.Area) for face in shape.Faces)
    low_draft_area = 0.0
    for index, face in enumerate(shape.Faces, 1):
        normals = _face_samples(face, divisions)
        angles = []
        signed_dots = []
        for normal in normals:
            dot = max(-1.0, min(1.0, normal.dot(axis)))
            signed_dots.append(dot)
            angles.append(math.degrees(math.asin(min(1.0, abs(dot)))))
        total_samples += len(normals)
        minimum = min(angles)
        maximum = max(angles)
        mean = sum(angles) / float(len(angles))
        low_count = sum(1 for angle in angles if angle + 1e-9 < threshold)
        low_fraction = low_count / float(len(angles))
        positive = sum(1 for dot in signed_dots if dot > 1e-7)
        negative = sum(1 for dot in signed_dots if dot < -1e-7)
        parallel = len(signed_dots) - positive - negative
        if positive and negative:
            orientation = "mixed-facing"
        elif positive:
            orientation = "faces-along-pull"
        elif negative:
            orientation = "faces-against-pull"
        else:
            orientation = "parallel-to-pull"
        is_low = low_count > 0
        if is_low:
            low_draft.append(index)
            low_draft_area += float(face.Area)
        records.append({
            "face": index,
            "area": float(face.Area),
            "sample_count": len(normals),
            "minimum_draft_degrees": minimum,
            "maximum_draft_degrees": maximum,
            "mean_draft_degrees": mean,
            "draft_p10_degrees": _percentile(angles, 0.10),
            "draft_p50_degrees": _percentile(angles, 0.50),
            "draft_p90_degrees": _percentile(angles, 0.90),
            "minimum_margin_degrees": minimum - threshold,
            "low_draft_sample_count": low_count,
            "low_draft_sample_fraction": low_fraction,
            "positive_pull_normal_samples": positive,
            "negative_pull_normal_samples": negative,
            "parallel_normal_samples": parallel,
            "orientation": orientation,
            "low_draft": is_low,
        })

    return {
        "pull_direction": (axis.x, axis.y, axis.z),
        "minimum_draft_degrees": threshold,
        "face_count": len(records),
        "sample_count": total_samples,
        "low_draft_faces": low_draft,
        "low_draft_face_area_mm2": low_draft_area,
        "low_draft_face_area_fraction": (
            low_draft_area / total_area if total_area > 1e-12 else 0.0),
        "faces": records,
        "note": (
            "Trimmed-face UV sampling with per-face minimum, mean and percentile draft. "
            "Low-draft face area is the full area of any flagged face, not the exact "
            "area below threshold. Visibility, parting assignment, shrinkage, friction "
            "and actual demolding are not solved."),
    }


def create_draft_review_object(doc, source_obj, result,
                               label="Low-draft face review"):
    """Create a persistent, source-linked compound for low-draft face review."""
    if doc is None or source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A document and source Part object are required.")
    if not isinstance(result, dict) or "low_draft_faces" not in result:
        raise ValueError("A valid draft analysis result is required.")
    indices = sorted(set(int(value) for value in result["low_draft_faces"]))
    if any(index < 1 or index > len(source_obj.Shape.Faces) for index in indices):
        raise ValueError("Draft result contains a face index outside the source shape.")
    if not indices:
        return None
    compound = Part.makeCompound([
        source_obj.Shape.Faces[index - 1].copy() for index in indices])
    if compound.isNull() or not compound.isValid():
        raise RuntimeError("Could not create valid low-draft review geometry.")
    obj = doc.addObject("Part::Feature", "WaxMoldLowDraftFaces")
    obj.Label = label
    obj.Shape = compound
    obj.ViewObject.ShapeColor = (1.0, 0.58, 0.08)
    obj.ViewObject.Transparency = 25
    obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
    obj.SourcePattern = source_obj
    obj.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
    obj.PullDirection = App.Vector(*result["pull_direction"])
    obj.addProperty("App::PropertyFloat", "RequiredDraftDegrees", "WaxMold")
    obj.RequiredDraftDegrees = float(result["minimum_draft_degrees"])
    obj.addProperty("App::PropertyString", "LowDraftFaceIndices", "WaxMold")
    obj.LowDraftFaceIndices = ", ".join(str(index) for index in indices)
    obj.addProperty("App::PropertyInteger", "LowDraftFaceCount", "WaxMold")
    obj.LowDraftFaceCount = len(indices)
    obj.addProperty("App::PropertyFloat", "FlaggedFaceAreaMm2", "WaxMold")
    obj.FlaggedFaceAreaMm2 = float(result.get("low_draft_face_area_mm2", 0.0))
    obj.addProperty("App::PropertyFloat", "FlaggedFaceAreaFraction", "WaxMold")
    obj.FlaggedFaceAreaFraction = float(result.get("low_draft_face_area_fraction", 0.0))
    obj.addProperty("App::PropertyString", "FaceMetricsJSON", "WaxMold")
    obj.FaceMetricsJSON = json.dumps(
        [item for item in result.get("faces", []) if item.get("low_draft")],
        sort_keys=True, separators=(",", ":"))
    obj.addProperty("App::PropertyString", "ReviewStatus", "WaxMold")
    obj.ReviewStatus = "Draft screening only; no release or mold-side validation is implied."
    doc.recompute()
    return obj
