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
    """Sample a trimmed face at cell centers and parameter-grid nodes.

    Cell centers capture interior curvature; grid nodes add boundary and corner
    coverage. Points outside the trimmed face are discarded using its topology.
    """
    u0, u1, v0, v1 = face.ParameterRange
    samples = []
    seen = set()

    def add_sample(u, v):
        try:
            point = face.valueAt(u, v)
            if not face.isInside(point, 1e-7, True):
                return
            normal = face.normalAt(u, v)
            if normal.Length <= 1e-9:
                return
            normal.normalize()
            key = (round(point.x, 10), round(point.y, 10),
                   round(point.z, 10))
            if key in seen:
                return
            seen.add(key)
            samples.append((point, normal))
        except Exception:
            return

    for iu in range(divisions):
        u = u0 + (u1 - u0) * (iu + 0.5) / divisions
        for iv in range(divisions):
            v = v0 + (v1 - v0) * (iv + 0.5) / divisions
            add_sample(u, v)

    for iu in range(divisions + 1):
        u = u0 + (u1 - u0) * iu / divisions
        for iv in range(divisions + 1):
            v = v0 + (v1 - v0) * iv / divisions
            add_sample(u, v)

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
                      occlusion_tolerance=1e-5,
                      blocked_fraction_threshold=0.5,
                      accessible_fraction_threshold=0.25):
    """Screen directional accessibility and classify face-level release risk.

    Fractions are sampled visibility estimates, not exact area fractions or
    proof of mold release. Both-side blockage is reported separately from a
    one-sided side-action candidate so trapped geometry is not mislabelled.
    """
    if shape is None or shape.isNull() or not shape.isValid():
        raise ValueError("A valid, non-null pattern shape is required.")
    if len(shape.Solids) != 1:
        raise ValueError("Undercut screening currently requires exactly one solid.")
    axis = normalized(pull_direction)
    divisions = int(samples_per_axis)
    if divisions < 2 or divisions > 30:
        raise ValueError("Samples per axis must be between 2 and 30.")
    tolerance = float(occlusion_tolerance)
    if not math.isfinite(tolerance) or tolerance <= 0.0:
        raise ValueError("Occlusion tolerance must be finite and positive.")
    blocked_threshold = float(blocked_fraction_threshold)
    accessible_threshold = float(accessible_fraction_threshold)
    if (not math.isfinite(blocked_threshold) or
            not math.isfinite(accessible_threshold) or
            not 0.0 < blocked_threshold <= 1.0 or
            not 0.0 <= accessible_threshold < blocked_threshold):
        raise ValueError("Accessibility thresholds must satisfy 0 <= accessible < blocked <= 1.")

    diagonal = max(shape.BoundBox.DiagonalLength, 1.0)
    epsilon = max(diagonal * 1e-7, tolerance)
    ray_length = diagonal * 2.5 + epsilon
    face_results = []
    candidate_faces = []
    trapped_faces = []
    accessible_faces = []
    reverse_access_faces = []
    area_totals = {
        "potential_side_action": 0.0,
        "trapped_or_ambiguous": 0.0,
        "accessible_from_pull": 0.0,
        "accessible_from_opposite": 0.0,
    }
    total_area = sum(float(face.Area) for face in shape.Faces)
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
        # Classify visibility from both possible opening directions. A face
        # blocked in both directions is not a conventional slider candidate:
        # it may be trapped, enclosed, or affected by the ray sampling method.
        blocked_pull = plus_ratio >= blocked_threshold
        blocked_opposite = minus_ratio >= blocked_threshold
        accessible_pull = plus_ratio <= accessible_threshold
        accessible_opposite = minus_ratio <= accessible_threshold
        candidate = blocked_pull and accessible_opposite
        trapped = blocked_pull and blocked_opposite
        if candidate:
            candidate_faces.append(face_index)
            area_totals["potential_side_action"] += float(face.Area)
        if trapped:
            trapped_faces.append(face_index)
            area_totals["trapped_or_ambiguous"] += float(face.Area)
        if accessible_pull:
            accessible_faces.append(face_index)
            area_totals["accessible_from_pull"] += float(face.Area)
        if accessible_opposite:
            reverse_access_faces.append(face_index)
            area_totals["accessible_from_opposite"] += float(face.Area)
        if trapped:
            classification = "blocked_from_both_directions"
        elif candidate:
            classification = "potential_side_action"
        elif blocked_opposite and accessible_pull:
            classification = "accessible_from_pull_only"
        elif accessible_pull and accessible_opposite:
            classification = "accessible_from_both_directions"
        elif blocked_pull:
            classification = "blocked_from_pull_direction"
        else:
            classification = "inconclusive_visibility"
        face_results.append({
            "face": face_index,
            "area": float(face.Area),
            "sample_count": count,
            "occluded_from_pull_fraction": plus_ratio,
            "occluded_from_opposite_fraction": minus_ratio,
            "near_parallel_samples": near_parallel,
            "potential_side_action": candidate,
            "blocked_from_both_directions": trapped,
            "accessible_from_pull": accessible_pull,
            "accessible_from_opposite": accessible_opposite,
            "classification": classification,
        })

    return {
        "pull_direction": (axis.x, axis.y, axis.z),
        "face_count": len(face_results),
        "sample_count": total_samples,
        "potential_side_action_faces": candidate_faces,
        "blocked_from_both_directions_faces": trapped_faces,
        "accessible_from_pull_faces": accessible_faces,
        "accessible_from_opposite_faces": reverse_access_faces,
        "area_summary": {key: value for key, value in area_totals.items()},
        "area_fraction_summary": {
            key: (value / total_area if total_area > 1e-12 else 0.0)
            for key, value in area_totals.items()
        },
        "thresholds": {
            "blocked_fraction": blocked_threshold,
            "accessible_fraction": accessible_threshold,
            "occlusion_tolerance": tolerance,
        },
        "faces": face_results,
        "note": ("Directional ray-occlusion screening only. Fractions are sample ratios, not exact visible-area fractions. "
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
    obj.addProperty("App::PropertyString", "BlockedBothFaceIndices", "WaxMold")
    obj.BlockedBothFaceIndices = ", ".join(str(i) for i in result.get("blocked_from_both_directions_faces", []))
    obj.addProperty("App::PropertyInteger", "BlockedBothFaceCount", "WaxMold")
    obj.BlockedBothFaceCount = len(result.get("blocked_from_both_directions_faces", []))
    obj.addProperty("App::PropertyFloat", "CandidateAreaMm2", "WaxMold")
    obj.CandidateAreaMm2 = float(result.get("area_summary", {}).get("potential_side_action", 0.0))
    obj.addProperty("App::PropertyFloat", "BlockedBothAreaMm2", "WaxMold")
    obj.BlockedBothAreaMm2 = float(result.get("area_summary", {}).get("trapped_or_ambiguous", 0.0))
    obj.addProperty("App::PropertyFloat", "BlockedFractionThreshold", "WaxMold")
    obj.BlockedFractionThreshold = float(result.get("thresholds", {}).get("blocked_fraction", 0.5))
    obj.addProperty("App::PropertyFloat", "AccessibleFractionThreshold", "WaxMold")
    obj.AccessibleFractionThreshold = float(result.get("thresholds", {}).get("accessible_fraction", 0.5))
    obj.addProperty("App::PropertyInteger", "SamplesPerFace", "WaxMold")
    counts = [entry["sample_count"] for entry in result["faces"]]
    obj.SamplesPerFace = int(round(sum(counts) / float(len(counts)))) if counts else 0
    obj.addProperty("App::PropertyString", "ReviewStatus", "WaxMold")
    obj.ReviewStatus = "Heuristic face markers only; side-action geometry and release validation are not generated."
    doc.recompute()
    return obj



def create_bidirectionally_blocked_review_object(
        doc, source_obj, result, label="Faces blocked from both pull directions"):
    """Create a distinct review marker for faces occluded from both directions."""
    if source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A source Part object is required.")
    if not isinstance(result, dict) or "blocked_from_both_directions_faces" not in result:
        raise ValueError("A bidirectional undercut analysis result is required.")
    indices = sorted(set(int(i) for i in result["blocked_from_both_directions_faces"]))
    if not indices:
        raise ValueError("No faces are blocked from both directions.")
    faces = source_obj.Shape.Faces
    if any(i < 1 or i > len(faces) for i in indices):
        raise ValueError("Blocked-face index is outside the source shape.")
    compound = Part.makeCompound([faces[i - 1].copy() for i in indices])
    if compound.isNull() or not compound.isValid():
        raise RuntimeError("Could not create the blocked-face review geometry.")
    obj = doc.addObject("Part::Feature", "WaxMoldBidirectionallyBlockedFaces")
    obj.Label = label
    obj.Shape = compound
    obj.ViewObject.ShapeColor = (0.65, 0.12, 0.85)
    obj.ViewObject.Transparency = 25
    obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
    obj.SourcePattern = source_obj
    obj.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
    obj.PullDirection = App.Vector(*result["pull_direction"])
    obj.addProperty("App::PropertyString", "BlockedFaceIndices", "WaxMold")
    obj.BlockedFaceIndices = ", ".join(str(i) for i in indices)
    obj.addProperty("App::PropertyInteger", "BlockedFaceCount", "WaxMold")
    obj.BlockedFaceCount = len(indices)
    obj.addProperty("App::PropertyFloat", "BlockedAreaMm2", "WaxMold")
    obj.BlockedAreaMm2 = float(result.get("area_summary", {}).get(
        "trapped_or_ambiguous", 0.0))
    obj.addProperty("App::PropertyString", "ReviewStatus", "WaxMold")
    obj.ReviewStatus = (
        "Blocked from both sampled directions; trapped geometry, enclosed faces, "
        "or visibility-sampling limitations require topology and motion review.")
    doc.recompute()
    return obj

def group_adjacent_candidate_faces(shape, result):
    """Group flagged faces into edge-connected surface regions.

    Connectivity is based on shared topological edges, not vertex-only
    contact. Region IDs are deterministic: the smallest source face index.
    """
    if shape is None or shape.isNull():
        raise ValueError("A non-null source shape is required.")
    indices = sorted(set(int(i) for i in result.get("potential_side_action_faces", [])))
    face_count = len(shape.Faces)
    if any(i < 1 or i > face_count for i in indices):
        raise ValueError("Candidate face index is outside the source shape.")
    if not indices:
        return []

    details = {int(item["face"]): item for item in result.get("faces", [])}
    edge_sets = {}
    for index in indices:
        edge_sets[index] = list(shape.Faces[index - 1].Edges)

    adjacency = {index: set() for index in indices}
    for pos, first in enumerate(indices):
        for second in indices[pos + 1:]:
            shared = any(edge_a.isSame(edge_b)
                         for edge_a in edge_sets[first]
                         for edge_b in edge_sets[second])
            if shared:
                adjacency[first].add(second)
                adjacency[second].add(first)

    groups = []
    unseen = set(indices)
    while unseen:
        seed = min(unseen)
        stack = [seed]
        component = []
        unseen.remove(seed)
        while stack:
            current = stack.pop()
            component.append(current)
            for neighbor in sorted(adjacency[current]):
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    stack.append(neighbor)
        component.sort()
        entries = [details[i] for i in component if i in details]
        area = sum(float(shape.Faces[i - 1].Area) for i in component)
        weight = area if area > 1e-12 else float(len(component))
        pull = sum(float(e.get("occluded_from_pull_fraction", 0.0)) *
                   float(shape.Faces[int(e["face"]) - 1].Area) for e in entries)
        opposite = sum(float(e.get("occluded_from_opposite_fraction", 0.0)) *
                       float(shape.Faces[int(e["face"]) - 1].Area) for e in entries)
        groups.append({
            "region_id": component[0],
            "face_indices": component,
            "face_count": len(component),
            "area": area,
            "mean_occluded_from_pull_fraction": pull / weight,
            "mean_occluded_from_opposite_fraction": opposite / weight,
        })
    return groups


def measure_region_vertex_span(shape, face_indices, travel_direction,
                                samples_per_axis=7):
    """Estimate the projected region extent using vertices and face samples.

    Surface samples improve coverage of curved faces whose projection extrema
    may lie between topological vertices. The result remains an extent estimate,
    not a required slider stroke or proof of collision-free release.
    """
    axis = normalized(travel_direction)
    indices = [int(index) for index in face_indices]
    if not indices:
        raise ValueError("At least one face index is required.")
    faces = shape.Faces
    if any(index < 1 or index > len(faces) for index in indices):
        raise ValueError("A face index is outside the source shape.")
    divisions = int(samples_per_axis)
    if divisions < 2:
        raise ValueError("Samples per axis must be at least 2.")
    projections = []
    sampled_point_count = 0
    vertex_count = 0
    for index in indices:
        face = faces[index - 1]
        for vertex in face.Vertexes:
            projections.append(vertex.Point.dot(axis))
            vertex_count += 1
        for point, normal in _sample_face(face, divisions):
            projections.append(point.dot(axis))
            sampled_point_count += 1
    if not projections:
        raise ValueError("Selected faces contain no measurable geometry.")
    minimum, maximum = min(projections), max(projections)
    return {
        "minimum": minimum,
        "maximum": maximum,
        "span": maximum - minimum,
        "vertex_count": vertex_count,
        "sampled_point_count": sampled_point_count,
        "samples_per_parameter_axis": divisions,
        "assessment": (
            "Vertex and trimmed-face sample projected extent estimate; "
            "not a required slider stroke or release validation."
        ),
    }


def create_undercut_region_objects(doc, source_obj, result):
    """Create one source-linked review compound per edge-connected region."""
    regions = group_adjacent_candidate_faces(source_obj.Shape, result)
    directions = {
        item["region_id"]: item for item in
        propose_side_action_directions(source_obj.Shape, regions,
                                       result["pull_direction"])
    }
    created = []
    for region in regions:
        indices = region["face_indices"]
        compound = Part.makeCompound(
            [source_obj.Shape.Faces[index - 1].copy() for index in indices])
        if compound.isNull() or not compound.isValid():
            raise RuntimeError("Could not create review geometry for region {}.".format(
                region["region_id"]))
        obj = doc.addObject("Part::Feature", "WaxMoldUndercutRegion")
        obj.Label = "Potential side-action region {}".format(region["region_id"])
        obj.Shape = compound
        obj.ViewObject.ShapeColor = (0.95, 0.18, 0.12)
        obj.ViewObject.Transparency = 35
        obj.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
        obj.SourcePattern = source_obj
        obj.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
        obj.PullDirection = App.Vector(*result["pull_direction"])
        obj.addProperty("App::PropertyInteger", "RegionId", "WaxMold")
        obj.RegionId = region["region_id"]
        obj.addProperty("App::PropertyString", "CandidateFaceIndices", "WaxMold")
        obj.CandidateFaceIndices = ", ".join(str(i) for i in indices)
        obj.addProperty("App::PropertyInteger", "FaceCount", "WaxMold")
        obj.FaceCount = region["face_count"]
        obj.addProperty("App::PropertyFloat", "AreaMm2", "WaxMold")
        obj.AreaMm2 = region["area"]
        obj.addProperty("App::PropertyFloat", "MeanOccludedFromPullFraction", "WaxMold")
        obj.MeanOccludedFromPullFraction = region["mean_occluded_from_pull_fraction"]
        obj.addProperty("App::PropertyFloat", "MeanOccludedFromOppositeFraction", "WaxMold")
        obj.MeanOccludedFromOppositeFraction = region["mean_occluded_from_opposite_fraction"]
        proposal = directions[region["region_id"]]
        obj.addProperty("App::PropertyVector", "ProposedTravelDirection", "WaxMold")
        obj.ProposedTravelDirection = App.Vector(*proposal["direction"])
        obj.addProperty("App::PropertyString", "DirectionAssessment", "WaxMold")
        obj.DirectionAssessment = proposal["status"]
        obj.addProperty("App::PropertyFloat", "DirectionCoherence", "WaxMold")
        obj.DirectionCoherence = proposal["coherence"]
        obj.addProperty("App::PropertyFloat", "MeanLateralNormalComponent", "WaxMold")
        obj.MeanLateralNormalComponent = proposal["mean_lateral_component"]
        obj.addProperty("App::PropertyString", "ReviewStatus", "WaxMold")
        obj.ReviewStatus = "Normal-derived direction is preliminary; collision and release are not validated."
        if proposal["status"] == "review-direction-only":
            extent = measure_region_vertex_span(
                source_obj.Shape, indices, App.Vector(*proposal["direction"]))
            obj.addProperty("App::PropertyFloat", "VertexProjectedSpanMm", "WaxMold")
            obj.VertexProjectedSpanMm = extent["span"]
            obj.addProperty("App::PropertyString", "ExtentAssessment", "WaxMold")
            obj.ExtentAssessment = extent["assessment"]
        else:
            obj.addProperty("App::PropertyFloat", "VertexProjectedSpanMm", "WaxMold")
            obj.VertexProjectedSpanMm = -1.0
            obj.addProperty("App::PropertyString", "ExtentAssessment", "WaxMold")
            obj.ExtentAssessment = "No reliable lateral direction; extent not calculated."
        created.append(obj)
    doc.recompute()
    return created



def propose_side_action_directions(shape, regions, pull_direction,
                                    min_coherence=0.25,
                                    min_lateral_component=0.15,
                                    samples_per_axis=7):
    """Estimate review-only lateral axes from area-weighted sampled normals.

    Each sampled normal contributes in proportion to its face's area divided
    by its sample count. This captures changing normals on curved faces rather
    than relying only on one center normal per face. The result is not a
    collision-free slider trajectory.
    """
    axis = normalized(pull_direction)
    if not 0.0 <= float(min_coherence) <= 1.0:
        raise ValueError("Minimum direction coherence must be between 0 and 1.")
    if not 0.0 <= float(min_lateral_component) < 1.0:
        raise ValueError("Minimum lateral component must be in [0, 1).")
    divisions = int(samples_per_axis)
    if divisions < 2:
        raise ValueError("Samples per axis must be at least 2.")
    output = []
    faces = shape.Faces
    for region in regions:
        weighted = App.Vector(0, 0, 0)
        total_weight = 0.0
        total_sample_weight = 0.0
        weighted_lateral = 0.0
        sample_count = 0
        for index in region["face_indices"]:
            face = faces[int(index) - 1]
            samples = _sample_face(face, divisions)
            if not samples:
                continue
            sample_weight = max(float(face.Area), 1e-12) / float(len(samples))
            for point, normal in samples:
                lateral = normal - axis * normal.dot(axis)
                strength = lateral.Length
                weighted_lateral += strength * sample_weight
                total_sample_weight += sample_weight
                sample_count += 1
                if strength <= 1e-9:
                    continue
                lateral.normalize()
                weighted = weighted + lateral * sample_weight
                total_weight += sample_weight
        resultant = weighted.Length
        coherence = resultant / total_weight if total_weight > 1e-12 else 0.0
        mean_lateral = (
            weighted_lateral / total_sample_weight
            if total_sample_weight > 1e-12 else 0.0
        )
        if mean_lateral < float(min_lateral_component):
            status = "rejected-main-pull-aligned"
            direction = (0.0, 0.0, 0.0)
        elif coherence < float(min_coherence) or resultant <= 1e-9:
            status = "ambiguous-normal-distribution"
            direction = (0.0, 0.0, 0.0)
        else:
            weighted.normalize()
            status = "review-direction-only"
            direction = (weighted.x, weighted.y, weighted.z)
        output.append({
            "region_id": region["region_id"],
            "direction": direction,
            "coherence": coherence,
            "mean_lateral_component": mean_lateral,
            "normal_sample_count": sample_count,
            "normal_samples_per_parameter_axis": divisions,
            "status": status,
        })
    return output





def create_side_action_insert_blank(doc, source_obj, region, travel_direction,
                                   lateral_padding=3.0, insert_depth=15.0,
                                   backing_thickness=12.0, travel=15.0,
                                   samples_per_axis=11,
                                   volume_tolerance=1e-7):
    """Create a rough slider-insert stock with a Boolean-matched pattern pocket.

    The stock is built around the selected region in a travel-aligned frame,
    then the source pattern is subtracted to create a local complementary
    impression. It is a preliminary insert blank, not a finished slider:
    no shutoff design, split-line treatment, wear allowance, guide/retainer,
    actuator, draft optimization or continuous release validation is implied.
    """
    if doc is None or source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A document and source Part object are required.")
    shape = source_obj.Shape
    if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
        raise ValueError("Source pattern must be one valid solid.")
    if not hasattr(region, "get"):
        raise ValueError("Candidate region must be a mapping.")
    indices = [int(value) for value in region.get("face_indices", [])]
    if not indices or len(set(indices)) != len(indices):
        raise ValueError("Region must contain unique face indices.")
    if any(index < 1 or index > len(shape.Faces) for index in indices):
        raise ValueError("Region face index is outside the source pattern.")
    axis = App.Vector(float(travel_direction[0]), float(travel_direction[1]),
                      float(travel_direction[2]))
    if not all(math.isfinite(value) for value in (axis.x, axis.y, axis.z)) or axis.Length <= 1e-9:
        raise ValueError("Travel direction must be finite and non-zero.")
    axis.normalize()
    padding, depth, backing, stroke = (float(lateral_padding), float(insert_depth),
                                       float(backing_thickness), float(travel))
    divisions = int(samples_per_axis)
    tolerance = float(volume_tolerance)
    if not all(math.isfinite(value) for value in (padding, depth, backing, stroke, tolerance)):
        raise ValueError("Stock dimensions and volume tolerance must be finite.")
    if padding <= 0.0 or depth <= 0.0 or backing <= 0.0 or stroke <= 0.0 or tolerance < 0.0:
        raise ValueError("Padding, insert depth, backing thickness and travel must be positive; tolerance cannot be negative.")
    if divisions < 2 or divisions > 50:
        raise ValueError("Samples per parameter axis must be between 2 and 50.")

    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0),
                     App.Vector(0, 0, 1)), key=lambda vector: abs(vector.dot(axis)))
    basis_u = axis.cross(reference)
    basis_u.normalize()
    basis_v = axis.cross(basis_u)
    basis_v.normalize()
    projections = [[], [], []]
    normal_alignment_sum = 0.0
    normal_weight_sum = 0.0
    vertex_count = 0
    sample_count = 0
    for index in indices:
        face = shape.Faces[index - 1]
        area = max(float(face.Area), 1e-12)
        vertices = [vertex.Point for vertex in face.Vertexes]
        vertex_count += len(vertices)
        sampled = _sample_face(face, divisions)
        sample_count += len(sampled)
        for point in vertices + [item[0] for item in sampled]:
            projections[0].append(point.dot(basis_u))
            projections[1].append(point.dot(basis_v))
            projections[2].append(point.dot(axis))
        for point, normal in sampled:
            normal_alignment_sum += normal.dot(axis) * area / float(len(sampled))
            normal_weight_sum += area / float(len(sampled))
    if not projections[0] or normal_weight_sum <= 1e-12:
        raise ValueError("Candidate region has no measurable surface samples.")
    mean_alignment = normal_alignment_sum / normal_weight_sum
    if mean_alignment <= 0.05:
        raise ValueError("Travel vector is not outward-aligned with the candidate region normals; reverse or review it.")

    u_min, u_max = min(projections[0]) - padding, max(projections[0]) + padding
    v_min, v_max = min(projections[1]) - padding, max(projections[1]) + padding
    face_min, face_max = min(projections[2]), max(projections[2])
    axial_min = face_min - depth
    axial_max = face_max + backing
    p0 = basis_u * u_min + basis_v * v_min + axis * axial_min
    p1 = basis_u * u_max + basis_v * v_min + axis * axial_min
    p2 = basis_u * u_max + basis_v * v_max + axis * axial_min
    p3 = basis_u * u_min + basis_v * v_max + axis * axial_min
    prism = Part.Face(Part.Wire(Part.makePolygon([p0, p1, p2, p3, p0]).Edges))
    stock = prism.extrude(axis * (axial_max - axial_min))
    if stock.isNull() or not stock.isValid() or stock.Volume <= tolerance:
        raise RuntimeError("Preliminary slider stock prism is invalid or has negligible volume.")
    overlap = stock.common(shape)
    overlap_volume = float(overlap.Volume) if not overlap.isNull() else 0.0
    if overlap_volume <= tolerance:
        raise RuntimeError("The proposed insert stock does not intersect the source pattern; direction/depth needs review.")
    insert = stock.cut(shape)
    if insert.isNull() or not insert.isValid() or not insert.Solids:
        raise RuntimeError("Boolean pattern subtraction did not produce valid insert stock solids.")
    solids = list(insert.Solids)
    insert = Part.makeCompound(solids) if len(solids) > 1 else solids[0]
    if insert.isNull() or not insert.isValid():
        raise RuntimeError("Resulting slider insert blank is invalid.")

    obj = doc.addObject("Part::Feature", "WaxMoldSideActionInsertBlank")
    obj.Label = "Side-action insert blank — region {}".format(region.get("region_id", indices[0]))
    obj.Shape = insert
    obj.ViewObject.ShapeColor = (0.78, 0.66, 0.42)
    for name, prop_type, value in (
        ("SourcePattern", "App::PropertyLink", source_obj),
        ("RegionId", "App::PropertyInteger", int(region.get("region_id", indices[0]))),
        ("CandidateFaceIndices", "App::PropertyString", ", ".join(str(i) for i in indices)),
        ("TravelDirection", "App::PropertyVector", axis),
        ("Travel", "App::PropertyLength", stroke),
        ("LateralPaddingMM", "App::PropertyLength", padding),
        ("InsertDepthMM", "App::PropertyLength", depth),
        ("BackingThicknessMM", "App::PropertyLength", backing),
        ("StockVolumeMM3", "App::PropertyVolume", float(stock.Volume)),
        ("PatternOverlapVolumeMM3", "App::PropertyVolume", overlap_volume),
        ("RemainingInsertVolumeMM3", "App::PropertyVolume", float(insert.Volume)),
        ("NormalAlignment", "App::PropertyFloat", mean_alignment),
        ("SourceVertexCount", "App::PropertyInteger", vertex_count),
        ("SurfaceSampleCount", "App::PropertyInteger", sample_count),
        ("ResultSolidCount", "App::PropertyInteger", len(solids)),
        ("GeometryRole", "App::PropertyString", "Preliminary Boolean-matched side-action insert blank"),
        ("DesignStatus", "App::PropertyString",
         "Local pattern impression only; shutoff, guide, retention, drive, fit, strength and swept release remain unvalidated."),
    ):
        obj.addProperty(prop_type, name, "WaxMold")
        setattr(obj, name, value)
    doc.recompute()
    return obj

def create_side_action_envelope(doc, source_obj, region, travel_direction,
                                lateral_padding=3.0, axial_extension=5.0,
                                samples_per_axis=9):
    """Create a review-only prismatic envelope around a candidate face region.

    The envelope is built in a local orthonormal frame aligned with the
    proposed travel vector. It is a packaging/space-claim preview, not a
    conformal slider insert, mating core, guide design or release proof.
    """
    if doc is None or source_obj is None or not hasattr(source_obj, "Shape"):
        raise ValueError("A document and source Part object are required.")
    shape = source_obj.Shape
    if shape.isNull() or not shape.isValid():
        raise ValueError("Source pattern shape must be valid and non-null.")
    if not hasattr(region, "get"):
        raise ValueError("Candidate region must be a mapping.")
    indices = [int(value) for value in region.get("face_indices", [])]
    if not indices or len(set(indices)) != len(indices):
        raise ValueError("Region must contain unique face indices.")
    if any(index < 1 or index > len(shape.Faces) for index in indices):
        raise ValueError("Region face index is outside the source pattern.")
    axis = App.Vector(float(travel_direction[0]), float(travel_direction[1]),
                      float(travel_direction[2]))
    if not all(math.isfinite(value) for value in (axis.x, axis.y, axis.z)) or axis.Length <= 1e-9:
        raise ValueError("Travel direction must be finite and non-zero.")
    axis.normalize()
    padding = float(lateral_padding)
    extension = float(axial_extension)
    divisions = int(samples_per_axis)
    if not math.isfinite(padding) or padding <= 0.0:
        raise ValueError("Lateral padding must be finite and positive (mm).")
    if not math.isfinite(extension) or extension < 0.0:
        raise ValueError("Axial extension must be finite and non-negative (mm).")
    if divisions < 2 or divisions > 50:
        raise ValueError("Samples per parameter axis must be between 2 and 50.")

    reference = min((App.Vector(1, 0, 0), App.Vector(0, 1, 0),
                     App.Vector(0, 0, 1)), key=lambda vector: abs(vector.dot(axis)))
    basis_u = axis.cross(reference)
    basis_u.normalize()
    basis_v = axis.cross(basis_u)
    basis_v.normalize()
    projections = [[], [], []]
    sampled_count = 0
    vertex_count = 0
    for index in indices:
        face = shape.Faces[index - 1]
        points = [vertex.Point for vertex in face.Vertexes]
        vertex_count += len(points)
        sampled = _sample_face(face, divisions)
        points.extend(point for point, normal in sampled)
        sampled_count += len(sampled)
        for point in points:
            projections[0].append(point.dot(basis_u))
            projections[1].append(point.dot(basis_v))
            projections[2].append(point.dot(axis))
    if any(not values for values in projections):
        raise ValueError("Candidate region has no measurable vertices or surface samples.")
    u_min, u_max = min(projections[0]) - padding, max(projections[0]) + padding
    v_min, v_max = min(projections[1]) - padding, max(projections[1]) + padding
    t_min, t_max = min(projections[2]) - extension, max(projections[2]) + extension
    length = t_max - t_min
    p0 = basis_u * u_min + basis_v * v_min + axis * t_min
    p1 = basis_u * u_max + basis_v * v_min + axis * t_min
    p2 = basis_u * u_max + basis_v * v_max + axis * t_min
    p3 = basis_u * u_min + basis_v * v_max + axis * t_min
    wire = Part.makePolygon([p0, p1, p2, p3, p0])
    profile = Part.Face(wire)
    envelope = profile.extrude(axis * length)
    if envelope.isNull() or not envelope.isValid() or envelope.Volume <= 1e-9:
        raise RuntimeError("Generated side-action envelope is not a valid positive-volume solid.")
    obj = doc.addObject("Part::Feature", "WaxMoldSideActionEnvelope")
    obj.Label = "Side-action envelope — region {}".format(region.get("region_id", indices[0]))
    obj.Shape = envelope
    obj.ViewObject.ShapeColor = (0.15, 0.55, 0.95)
    obj.ViewObject.Transparency = 78
    properties = [
        ("SourcePattern", "App::PropertyLink", source_obj),
        ("RegionId", "App::PropertyInteger", int(region.get("region_id", indices[0]))),
        ("CandidateFaceIndices", "App::PropertyString", ", ".join(str(i) for i in indices)),
        ("TravelDirection", "App::PropertyVector", axis),
        ("LateralPaddingMM", "App::PropertyLength", padding),
        ("AxialExtensionMM", "App::PropertyLength", extension),
        ("EnvelopeLengthMM", "App::PropertyLength", length),
        ("EnvelopeWidthMM", "App::PropertyLength", u_max - u_min),
        ("EnvelopeHeightMM", "App::PropertyLength", v_max - v_min),
        ("VertexCount", "App::PropertyInteger", vertex_count),
        ("SurfaceSampleCount", "App::PropertyInteger", sampled_count),
        ("GeometryRole", "App::PropertyString", "Preliminary side-action packaging envelope"),
        ("ReviewStatus", "App::PropertyString",
         "Envelope only: no conformal shutoff, slider/core interface, guide, retention, drive or motion clearance is designed."),
    ]
    for name, prop_type, value in properties:
        obj.addProperty(prop_type, name, "WaxMold")
        setattr(obj, name, value)
    doc.recompute()
    return obj
