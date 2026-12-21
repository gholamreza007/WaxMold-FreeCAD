"""Integrated, direction-sampled machining assessment for WaxMold.

This module orchestrates existing geometric analyzers; it does not emit NC code
or claim a validated CAM solution. Direction scores are comparative heuristics.
"""
import math
import re
import FreeCAD as App

from .core_geometry import (
    analyze_planar_machining_directions,
    analyze_cylindrical_machining_features,
    analyze_narrow_machining_gaps,
    analyze_internal_radius_candidates,
)


def fibonacci_sphere_directions(sample_count=42):
    """Return deterministic, approximately uniform unit vectors over 4*pi."""
    count = int(sample_count)
    if count < 6 or count > 512:
        raise ValueError("Direction sample count must be between 6 and 512.")
    result = []
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    for index in range(count):
        z = 1.0 - 2.0 * (index + 0.5) / count
        radius = math.sqrt(max(0.0, 1.0 - z * z))
        theta = golden_angle * index
        vector = App.Vector(radius * math.cos(theta),
                            radius * math.sin(theta), z)
        vector.normalize()
        result.append(vector)
    return result


def _safe_number(obj, name, default=0.0):
    try:
        return float(getattr(obj, name))
    except Exception:
        return float(default)


def analyze_comprehensive_machining(doc, source_obj, tool_diameter,
                                    tool_reach, sample_count=42,
                                    obstacles=None, angular_tolerance=5.0,
                                    radial_clearance=0.5,
                                    tool_profile="flat", corner_radius=0.0,
                                    flute_length=None, shank_diameter=0.0,
                                    shank_radial_clearance=0.5,
                                    holder_diameter=0.0, holder_length=0.0,
                                    holder_radial_clearance=0.5,
                                    minimum_bore_ld=1.0):
    """Run the integrated geometric screening suite for one source solid.

    The spherical direction field is a finite, approximately uniform sample,
    not a mathematical proof over every possible orientation. Surface access
    inherits the sampling and B-rep limitations of the underlying analyzers.
    """
    if doc is None or source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("An active document and one source solid are required.")
    shape = source_obj.Shape
    if shape.isNull() or not shape.isValid() or not shape.Solids:
        raise ValueError("Source must contain valid solid geometry.")
    diameter = float(tool_diameter)
    reach = float(tool_reach)
    clearance = float(radial_clearance)
    angular = float(angular_tolerance)
    flute = reach if flute_length is None else float(flute_length)
    shank = float(shank_diameter)
    holder = float(holder_diameter)
    holder_len = float(holder_length)
    if (diameter <= 0 or reach <= 0 or flute <= 0 or flute > reach or
            clearance < 0 or angular < 0 or angular >= 90 or
            shank < 0 or holder < 0 or holder_len < 0 or
            (holder == 0 and holder_len != 0)):
        raise ValueError("Invalid cutter, flute, shank, holder or clearance dimensions.")

    directions = fibonacci_sphere_directions(sample_count)
    direction_report = analyze_planar_machining_directions(
        doc, source_obj, directions, diameter, reach, obstacles,
        angular, clearance, holder, holder_len, holder_radial_clearance,
        1e-7, tool_profile, corner_radius, 0.0, 0.0, 0.5,
        flute, shank, shank_radial_clearance)

    ranked = []
    for child in getattr(direction_report, "DirectionReports", []):
        accessible = _safe_number(child, "AccessibleFaceCount")
        partial = _safe_number(child, "PartiallyAccessibleFaceCount")
        blocked = _safe_number(child, "BlockedFaceCount")
        holder_blocked = _safe_number(child, "HolderBlockedFaceCount")
        neck_blocked = _safe_number(child, "NeckBlockedFaceCount")
        shank_blocked = _safe_number(child, "ShankBlockedFaceCount")
        samples = _safe_number(child, "AccessibleSampleCount")
        tested = _safe_number(child, "TestedSampleCount")
        sample_ratio = samples / tested if tested > 0 else 0.0
        score = (100.0 * accessible + 35.0 * partial +
                 10.0 * sample_ratio - 20.0 * blocked -
                 15.0 * holder_blocked - 15.0 * neck_blocked -
                 15.0 * shank_blocked)
        axis = getattr(child, "ApproachDirection", App.Vector(0, 0, 0))
        ranked.append((score, axis, child))
    ranked.sort(key=lambda item: item[0], reverse=True)

    # Consolidate per-face access results across the sampled direction field.
    face_best = {}
    for score, axis, child in ranked:
        for line in getattr(child, "Report", []):
            match = re.match(r"Face (\d+):\s*(.*)", str(line))
            if not match:
                continue
            face_index = int(match.group(1))
            detail = match.group(2)
            if detail.startswith("all "):
                access_rank, status = 2, "accessible"
            elif detail.startswith("partially accessible"):
                access_rank, status = 1, "partially-accessible"
            elif detail.startswith("blocked"):
                access_rank, status = 0, "blocked"
            else:
                continue
            previous = face_best.get(face_index)
            if previous is None or access_rank > previous[0]:
                face_best[face_index] = (
                    access_rank, status, axis, score, detail)

    cylindrical = analyze_cylindrical_machining_features(
        doc, source_obj, minimum_bore_ld, angular, diameter, clearance)
    narrow = analyze_narrow_machining_gaps(
        doc, source_obj, diameter, clearance, angular)
    radii = analyze_internal_radius_candidates(
        doc, source_obj, diameter, clearance,
        tool_profile=tool_profile, corner_radius=corner_radius)

    result = doc.addObject("App::DocumentObjectGroup",
                           "WaxMoldComprehensiveMachiningReport")
    result.Label = "Comprehensive machining assessment"
    for child in (direction_report, cylindrical, narrow, radii):
        result.addObject(child)

    best_axis = ranked[0][1] if ranked else App.Vector(0, 0, 0)
    best_score = ranked[0][0] if ranked else 0.0
    summary = [
        "Directional field: {} approximately uniform full-sphere candidates.".format(
            len(directions)),
        "Successful direction reports: {}.".format(len(ranked)),
        "Best sampled direction: ({:.6f}, {:.6f}, {:.6f}); heuristic score {:.3f}.".format(
            best_axis.x, best_axis.y, best_axis.z, best_score),
        "Cylindrical features: {}; probable bores: {}; deep-bore candidates: {}.".format(
            cylindrical.CylindricalFaceCount, cylindrical.ProbableBoreCount,
            cylindrical.DeepBoreCandidateCount),
        "Narrow-gap candidates: {}.".format(narrow.CandidatePairCount),
        "Internal-radius candidates: {}; corner-contact fits: {}.".format(
            radii.CandidateCount, radii.CornerFitCount),
    ]
    ranked_lines = []
    for rank, item in enumerate(ranked[:min(10, len(ranked))], 1):
        axis = item[1]
        ranked_lines.append(
            "Rank {}: axis ({:.5f}, {:.5f}, {:.5f}); score {:.3f}; accessible faces {}; partial {}; blocked {}.".format(
                rank, axis.x, axis.y, axis.z, item[0],
                int(_safe_number(item[2], "AccessibleFaceCount")),
                int(_safe_number(item[2], "PartiallyAccessibleFaceCount")),
                int(_safe_number(item[2], "BlockedFaceCount"))))
    face_access_lines = []
    for face_index in sorted(face_best):
        rank, face_status, axis, score, detail = face_best[face_index]
        face_access_lines.append(
            "Face {}: best sampled status {}; direction ({:.5f}, {:.5f}, {:.5f}); score {:.3f}; {}.".format(
                face_index, face_status, axis.x, axis.y, axis.z, score, detail))
    inaccessible_faces = sum(1 for item in face_best.values() if item[0] == 0)
    partial_faces = sum(1 for item in face_best.values() if item[0] == 1)
    accessible_faces = sum(1 for item in face_best.values() if item[0] == 2)
    unclassified_faces = max(0, len(shape.Faces) - len(face_best))

    summary.extend([
        "Per-face access across sampled axes: {} accessible, {} partially accessible, {} blocked in all sampled directions, {} unclassified.".format(
            accessible_faces, partial_faces, inaccessible_faces, unclassified_faces)
    ])
    status = ("direction-analysis-incomplete"
              if direction_report.FailedDirectionCount else
              "geometric-screening-complete")
    values = (
        ("SourceObject", "App::PropertyLink", source_obj),
        ("DirectionReport", "App::PropertyLink", direction_report),
        ("CylindricalReport", "App::PropertyLink", cylindrical),
        ("NarrowGapReport", "App::PropertyLink", narrow),
        ("InternalRadiusReport", "App::PropertyLink", radii),
        ("ToolDiameter", "App::PropertyLength", diameter),
        ("ToolReach", "App::PropertyLength", reach),
        ("FluteLength", "App::PropertyLength", flute),
        ("DirectionSampleCount", "App::PropertyInteger", len(directions)),
        ("SuccessfulDirectionCount", "App::PropertyInteger", len(ranked)),
        ("BestSampledDirection", "App::PropertyVector", best_axis),
        ("BestDirectionScore", "App::PropertyFloat", best_score),
        ("CylindricalFeatureCount", "App::PropertyInteger", cylindrical.CylindricalFaceCount),
        ("ProbableBoreCount", "App::PropertyInteger", cylindrical.ProbableBoreCount),
        ("NarrowGapCandidateCount", "App::PropertyInteger", narrow.CandidatePairCount),
        ("InternalRadiusCandidateCount", "App::PropertyInteger", radii.CandidateCount),
        ("AccessibleFaceCountAnySampledDirection", "App::PropertyInteger", accessible_faces),
        ("PartiallyAccessibleFaceCountBestAvailableSample", "App::PropertyInteger", partial_faces),
        ("InaccessibleFaceCountAllSampledDirections", "App::PropertyInteger", inaccessible_faces),
        ("UnclassifiedFaceCount", "App::PropertyInteger", unclassified_faces),
        ("FaceAccessibilityReport", "App::PropertyStringList", face_access_lines),
        ("AnalysisStatus", "App::PropertyString", status),
        ("Report", "App::PropertyStringList", summary + face_access_lines + ranked_lines),
        ("AnalysisLimitations", "App::PropertyStringList", [
            "A face is marked inaccessible only when it was blocked in every sampled direction; faces omitted by the underlying planar-only screen remain unclassified.",
            "Finite Fibonacci-sphere sampling does not prove accessibility for every possible direction.",
            "Underlying planar access is a sampled geometric screen, not full visibility or swept-surface CAM verification.",
            "Direction score is a heuristic ranking, not a machining-time, rigidity, chatter or quality optimizer.",
            "Cylindrical, narrow-gap and internal-radius recognition are candidate classifiers and may be ambiguous.",
            "No NC/G-code, feeds/speeds, tool deflection, cutting forces, thermal effects, machine kinematics or postprocessor output is generated.",
            "Tool geometry is parameterized conservatively; no manufacturer catalogue or measured tool profile is assumed."
        ]),
    )
    for name, prop_type, value in values:
        result.addProperty(prop_type, name, "WaxMold")
        setattr(result, name, value)
    doc.recompute()
    return result
