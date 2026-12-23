"""Geometric screening for likely high-point air-trap candidates.

This module ranks supplied face samples. It is a screening heuristic only;
it does not simulate a moving wax front or prove that air will be trapped.
"""
import math


def _unit(vector):
    values = tuple(float(v) for v in vector)
    if len(values) != 3 or not all(math.isfinite(v) for v in values):
        raise ValueError("Direction must be a finite 3D vector.")
    length = math.sqrt(sum(v*v for v in values))
    if length <= 1e-12:
        raise ValueError("Direction cannot be zero.")
    return tuple(v/length for v in values)


def rank_air_trap_samples(samples, air_rise_direction=(0, 0, 1),
                          maximum_candidates=20, minimum_alignment=0.35,
                          minimum_height_fraction=0.75, minimum_area=1e-8,
                          separation=1.0):
    """Rank upward-facing face samples near the global high point.

    Each sample requires face_index, point=(x,y,z), normal=(x,y,z), area.
    Scores combine normalized height, outward-normal alignment and area.
    Spatial suppression avoids returning many markers on one broad face.
    """
    direction = _unit(air_rise_direction)
    maximum_candidates = int(maximum_candidates)
    if not 1 <= maximum_candidates <= 200:
        raise ValueError("Candidate count must be between 1 and 200.")
    alignment_limit = float(minimum_alignment)
    height_limit = float(minimum_height_fraction)
    area_limit = float(minimum_area)
    separation = float(separation)
    if not -1.0 <= alignment_limit <= 1.0 or not 0.0 <= height_limit <= 1.0:
        raise ValueError("Alignment and height thresholds are outside their valid ranges.")
    if not all(math.isfinite(v) for v in (area_limit, separation)) or area_limit < 0 or separation < 0:
        raise ValueError("Area and separation must be finite and nonnegative.")
    normalized = []
    for sample in samples:
        point = tuple(float(v) for v in sample["point"])
        normal = _unit(sample["normal"])
        area = float(sample["area"])
        if len(point) != 3 or not all(math.isfinite(v) for v in point) or not math.isfinite(area) or area < 0:
            raise ValueError("Face sample contains invalid geometry values.")
        height = sum(a*b for a, b in zip(point, direction))
        alignment = sum(a*b for a, b in zip(normal, direction))
        normalized.append({"face_index": int(sample["face_index"]), "point": point,
                           "normal": normal, "area": area, "height": height,
                           "alignment": alignment})
    if not normalized:
        return []
    low = min(item["height"] for item in normalized)
    high = max(item["height"] for item in normalized)
    span = high-low
    candidates = []
    for item in normalized:
        height_fraction = 1.0 if span <= 1e-12 else (item["height"]-low)/span
        if item["alignment"] < alignment_limit or item["area"] < area_limit or height_fraction < height_limit:
            continue
        score = height_fraction * max(0.0, item["alignment"]) * math.sqrt(max(item["area"], 0.0))
        record = dict(item)
        record.update({"height_fraction": height_fraction, "score": score,
                       "status": "geometric_screening_candidate",
                       "warning": "Not a moving-front air-trap prediction."})
        candidates.append(record)
    candidates.sort(key=lambda item: (-item["score"], item["face_index"]))
    selected = []
    for candidate in candidates:
        if any(math.dist(candidate["point"], item["point"]) < separation for item in selected):
            continue
        selected.append(candidate)
        if len(selected) >= maximum_candidates:
            break
    return selected


