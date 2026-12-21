"""Automatic pull-direction screening for wax-pattern mold design.

This module proposes and ranks candidate axes. It is a directional visibility
heuristic, not a proof of demolding or a substitute for motion/collision checks.
"""
import json
import FreeCAD as App
from .pull_direction import normalized, face_normal_at_center
from .undercut_analysis import analyze_undercuts, _sample_face


def _direction_key(vector, digits=9):
    axis = normalized(vector)
    values = (round(axis.x, digits), round(axis.y, digits),
              round(axis.z, digits))
    # Keep opposite directions distinct: opening from +Z differs from -Z.
    return values


def generate_pull_direction_candidates(shape, samples_per_axis=5):
    """Build axes from world axes and interior/boundary normals on every face.

    Sampling the trimmed parameter domain captures changing normals on curved
    surfaces and boundary transitions; center-only normals can miss useful
    opening directions. Opposite directions remain distinct.
    """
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
            # Use all valid points over each trimmed face, not only its center.
            for point, normal in _sample_face(face, int(samples_per_axis)):
                face_normals.append((float(face.Area), index, normal))
        except Exception:
            try:
                face_normals.append((
                    float(face.Area), index, face_normal_at_center(face)))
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


def rank_pull_directions(shape, samples_per_axis=5):
    """Rank candidate axes using boundary-aware sampled directional occlusion.

    The score penalizes area-weighted directional occlusion first, then the
    number of flagged faces. This remains a screening metric, not release proof.
    """
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid pattern shape is required.")
    if len(shape.Solids) != 1:
        raise ValueError("Automatic pull-direction screening requires one solid.")
    directions = generate_pull_direction_candidates(shape, samples_per_axis)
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
        item["normal_samples_per_face_axis"] = int(samples_per_axis)
    return results



def create_pull_direction_ranking_object(doc, source_obj, ranked,
                                         samples_per_axis):
    """Persist a complete, inspectable pull-direction ranking in the document."""
    if doc is None or source_obj is None or not ranked:
        raise ValueError("Document, source pattern and ranked directions are required.")
    best = ranked[0]
    obj = doc.addObject("App::DocumentObjectGroup",
                        "WaxMoldPullDirectionRanking")
    obj.Label = "WaxMold — Automatic Pull Direction Ranking"
    obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
    obj.SourcePattern = source_obj
    obj.addProperty("App::PropertyVector", "RecommendedPullDirection", "WaxMold")
    obj.RecommendedPullDirection = App.Vector(*best["direction"])
    obj.addProperty("App::PropertyFloat", "RecommendedScore", "WaxMold")
    obj.RecommendedScore = float(best["score"])
    obj.addProperty("App::PropertyInteger", "CandidateDirectionCount", "WaxMold")
    obj.CandidateDirectionCount = len(ranked)
    obj.addProperty("App::PropertyInteger", "SamplesPerParameterAxis", "WaxMold")
    obj.SamplesPerParameterAxis = int(samples_per_axis)
    obj.addProperty("App::PropertyString", "RankingDataJSON", "WaxMold")
    obj.RankingDataJSON = json.dumps(ranked, sort_keys=True, separators=(",", ":"))
    obj.addProperty("App::PropertyString", "Assessment", "WaxMold")
    obj.Assessment = (
        "Heuristic directional visibility screening only. This ranking does not "
        "prove demolding, slider travel, parting topology or collision-free opening."
    )
    doc.recompute()
    return obj
