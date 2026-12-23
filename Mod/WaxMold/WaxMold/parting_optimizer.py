"""Heuristic ranking of planar parting candidates along a supplied pull axis.

This is a screening aid, not a full moldability or curved-parting optimizer.
"""
import FreeCAD as App
import Part
import math
from .pull_direction import normalized
from .parting import (create_parting_plane, _rectangular_face,
                     analyze_planar_parting_interface)


def rank_planar_parting_candidates(doc, source_obj, pull_direction,
                                   candidate_count=9,
                                   section_complexity_weight=0.05,
                                   open_wire_penalty=0.5,
                                   multiple_wire_penalty=0.2):
    """Create and rank evenly distributed planar split candidates.

    Ranking favours balanced pattern volume on both sides and, as a weaker
    tie-breaker, shorter intersection curves. It does not evaluate complete
    demolding kinematics, sliders, curved parting surfaces or manufacturability.
    """
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A source pattern object is required.")
    shape = source_obj.Shape
    if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
        raise ValueError("The selected pattern must be one valid solid.")
    count = int(candidate_count)
    if count < 1:
        raise ValueError("Candidate count must be at least 1.")
    weights = (float(section_complexity_weight), float(open_wire_penalty),
               float(multiple_wire_penalty))
    if any(not math.isfinite(value) or value < 0.0 for value in weights):
        raise ValueError("Parting ranking penalties must be finite and non-negative.")

    axis = normalized(pull_direction)
    rotation = App.Rotation(App.Vector(0, 0, 1), axis)
    local_shape = shape.copy()
    local_shape.transformShape(rotation.inverted().toMatrix(), True)
    bb = local_shape.BoundBox
    depth = bb.ZLength
    if depth <= 1e-8:
        raise ValueError("Pattern has no usable extent along the pull direction.")

    margin = max(bb.DiagonalLength, 10.0)
    x0, x1 = bb.XMin - margin, bb.XMax + margin
    y0, y1 = bb.YMin - margin, bb.YMax + margin
    z0, z1 = bb.ZMin - margin, bb.ZMax + margin
    pattern_volume = float(local_shape.Volume)
    diagonal = max(bb.DiagonalLength, 1.0)
    results = []

    for index in range(1, count + 1):
        fraction = float(index) / float(count + 1)
        split_z = bb.ZMin + depth * fraction
        lower_box = Part.makeBox(x1-x0, y1-y0, split_z-z0,
                                 App.Vector(x0, y0, z0))
        upper_box = Part.makeBox(x1-x0, y1-y0, z1-split_z,
                                 App.Vector(x0, y0, split_z))
        lower_volume = float(local_shape.common(lower_box).Volume)
        upper_volume = float(local_shape.common(upper_box).Volume)
        volume_error = abs((lower_volume + upper_volume) - pattern_volume)
        if volume_error > max(1e-5, pattern_volume * 1e-7):
            continue
        smaller = min(lower_volume, upper_volume)
        larger = max(lower_volume, upper_volume)
        balance = smaller / larger if larger > 1e-12 else 0.0

        local_center = App.Vector((bb.XMin+bb.XMax)*0.5,
                                  (bb.YMin+bb.YMax)*0.5, split_z)
        world_center = rotation.multVec(local_center)
        world_plane = _rectangular_face(
            world_center, axis, max(shape.BoundBox.DiagonalLength * 2.0, 20.0))
        try:
            interface = analyze_planar_parting_interface(
                shape, world_center, axis)
        except (ValueError, RuntimeError):
            continue
        section_length = interface["total_section_length"]
        complexity = section_length / diagonal
        wire_penalty = max(0, interface["wire_count"] - 1) * weights[2]
        open_penalty = interface["open_wire_count"] * weights[1]
        score = balance / (1.0 + weights[0] * complexity +
                           wire_penalty + open_penalty)

        results.append({
            "fraction": fraction,
            "offset": split_z,
            "balance": balance,
            "section_length": section_length,
            "section_edge_count": interface["edge_count"],
            "section_wire_count": interface["wire_count"],
            "closed_wire_count": interface["closed_wire_count"],
            "open_wire_count": interface["open_wire_count"],
            "section_complexity": complexity,
            "score": score,
            "volume_error": volume_error,
        })

    if not results:
        raise RuntimeError("No candidate plane passed the geometric volume checks.")
    results.sort(key=lambda item: (item["score"], item["balance"]), reverse=True)

    created = []
    for rank, item in enumerate(results, 1):
        proposal = create_parting_plane(
            doc, shape, axis,
            label="Auto planar candidate {:02d} — score {:.4f}".format(rank, item["score"]),
            offset=item["offset"], source_pattern=source_obj)[0]
        proposal.addProperty("App::PropertyInteger", "CandidateRank", "WaxMold")
        proposal.CandidateRank = rank
        proposal.addProperty("App::PropertyBool", "IsRecommended", "WaxMold")
        proposal.IsRecommended = (rank == 1)
        if rank == 1:
            proposal.Label = "RECOMMENDED — " + proposal.Label
            proposal.ViewObject.ShapeColor = (0.15, 0.85, 0.25)
            proposal.ViewObject.LineColor = (0.05, 0.35, 0.08)
            proposal.ViewObject.Transparency = 35
        proposal.addProperty("App::PropertyFloat", "CandidateScore", "WaxMold")
        proposal.CandidateScore = item["score"]
        proposal.addProperty("App::PropertyFloat", "VolumeBalanceRatio", "WaxMold")
        proposal.VolumeBalanceRatio = item["balance"]
        proposal.addProperty("App::PropertyLength", "SectionEdgeLength", "WaxMold")
        proposal.SectionEdgeLength = item["section_length"]
        proposal.addProperty("App::PropertyInteger", "SectionEdgeCount", "WaxMold")
        proposal.SectionEdgeCount = item["section_edge_count"]
        proposal.addProperty("App::PropertyInteger", "SectionWireCount", "WaxMold")
        proposal.SectionWireCount = item["section_wire_count"]
        proposal.addProperty("App::PropertyInteger", "OpenSectionWireCount", "WaxMold")
        proposal.OpenSectionWireCount = item["open_wire_count"]
        proposal.addProperty("App::PropertyFloat", "SectionComplexity", "WaxMold")
        proposal.SectionComplexity = item["section_complexity"]
        proposal.addProperty("App::PropertyString", "RankingMethod", "WaxMold")
        proposal.RankingMethod = (
            "Heuristic: volume balance plus section-edge-length penalty; "
            "not a complete moldability optimizer."
        )
        created.append(proposal)

    doc.recompute()
    return created, results
