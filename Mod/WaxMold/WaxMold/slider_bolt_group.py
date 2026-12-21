"""Six-DOF elastic bolt-group model for a slider support/carriage plate.

The plate is treated as rigid and each bolt as three independent linear springs:
one axial spring normal to the plate and two shear springs in its plane.
This is a joint-group screening model, not a plate FEA or a preloaded-contact model.
"""
import json
import math

from .slider_assembly_stiffness import _solve_dense_system


def _finite_positive(value, name):
    value = float(value)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("{} must be finite and positive.".format(name))
    return value


def rectangular_bolt_pattern(width_mm, height_mm, columns=2, rows=2):
    width = float(width_mm)
    height = float(height_mm)
    columns = int(columns)
    rows = int(rows)
    if not math.isfinite(width) or not math.isfinite(height) or width <= 0 or height <= 0:
        raise ValueError("Bolt-pattern width and height must be finite and positive.")
    if columns < 2 or rows < 2:
        raise ValueError("A rectangular bolt pattern requires at least two rows and columns.")
    if columns * rows < 4:
        raise ValueError("At least four bolt positions are required.")
    return [
        ((column / float(columns - 1) - 0.5) * width,
         (row / float(rows - 1) - 0.5) * height)
        for row in range(rows) for column in range(columns)
    ]


def analyze_elastic_bolt_group(
        bolt_positions_mm, plate_normal, axial_stiffness_n_mm,
        shear_stiffness_n_mm, force_n, moment_n_m,
        reference_point_mm=(0.0, 0.0, 0.0)):
    """Solve rigid-plate 6-DOF response and per-bolt spring reactions."""
    if len(bolt_positions_mm) < 4:
        raise ValueError("At least four bolt locations are required.")
    if len(plate_normal) != 3 or len(force_n) != 3 or len(moment_n_m) != 3:
        raise ValueError("Plate normal, force and moment must each have three components.")
    ka = _finite_positive(axial_stiffness_n_mm, "Bolt axial stiffness") * 1000.0
    ks = _finite_positive(shear_stiffness_n_mm, "Bolt shear stiffness") * 1000.0
    normal = [float(v) for v in plate_normal]
    norm = math.sqrt(sum(v * v for v in normal))
    if not math.isfinite(norm) or norm <= 1e-12:
        raise ValueError("Plate normal must be a finite non-zero vector.")
    normal = [v / norm for v in normal]
    trial = [1.0, 0.0, 0.0] if abs(normal[0]) < 0.8 else [0.0, 1.0, 0.0]
    projection = sum(trial[i] * normal[i] for i in range(3))
    u = [trial[i] - projection * normal[i] for i in range(3)]
    u_norm = math.sqrt(sum(v * v for v in u))
    u = [v / u_norm for v in u]
    v = [normal[1] * u[2] - normal[2] * u[1],
         normal[2] * u[0] - normal[0] * u[2],
         normal[0] * u[1] - normal[1] * u[0]]
    reference = [float(x) / 1000.0 for x in reference_point_mm]
    positions = []
    for point in bolt_positions_mm:
        if len(point) != 3:
            raise ValueError("Each bolt position must contain three coordinates.")
        p = [float(point[i]) / 1000.0 - reference[i] for i in range(3)]
        if not all(math.isfinite(x) for x in p):
            raise ValueError("Bolt coordinates must be finite.")
        positions.append(p)
    force = [float(x) for x in force_n]
    moment = [float(x) for x in moment_n_m]
    if not all(math.isfinite(x) for x in force + moment):
        raise ValueError("Applied force and moment must be finite.")

    # Scale rotational generalized coordinates by a characteristic pattern radius.
    # This keeps translational and rotational terms numerically comparable in the
    # assembled stiffness matrix while preserving the exact linear spring model.
    characteristic_length = max(
        math.sqrt(sum(component * component for component in point))
        for point in positions)
    if characteristic_length <= 1e-12:
        raise ValueError("Bolt positions must span a non-zero lever arm about the plate reference.")
    stiffness = [[0.0] * 6 for _ in range(6)]
    spring_records = []
    for bolt_index, point in enumerate(positions):
        for direction, spring_k, component in (
            (normal, ka, "axial"), (u, ks, "shear_u"), (v, ks, "shear_v")):
            r_cross_d = [
                point[1] * direction[2] - point[2] * direction[1],
                point[2] * direction[0] - point[0] * direction[2],
                point[0] * direction[1] - point[1] * direction[0],
            ]
            row = list(direction) + [component / characteristic_length for component in r_cross_d]
            for i in range(6):
                for j in range(6):
                    stiffness[i][j] += spring_k * row[i] * row[j]
            spring_records.append((bolt_index, component, spring_k, row))

    wrench = force + [component / characteristic_length for component in moment]
    generalized_displacement = _solve_dense_system(stiffness, wrench)
    displacement = generalized_displacement[:3] + [
        component / characteristic_length for component in generalized_displacement[3:]]
    residual = [
        sum(stiffness[i][j] * generalized_displacement[j] for j in range(6)) - wrench[i]
        for i in range(6)
    ]
    bolt_reactions = [{
        "bolt_index": i,
        "axial_n": 0.0,
        "shear_u_n": 0.0,
        "shear_v_n": 0.0,
    } for i in range(len(positions))]
    for bolt_index, component, spring_k, row in spring_records:
        spring_deflection = sum(row[j] * displacement[j] for j in range(6))
        reaction = spring_k * spring_deflection
        bolt_reactions[bolt_index][component + "_n"] = reaction
    for item in bolt_reactions:
        item["resultant_n"] = math.sqrt(
            item["axial_n"] ** 2 + item["shear_u_n"] ** 2 + item["shear_v_n"] ** 2)

    translation_mm = [x * 1000.0 for x in displacement[:3]]
    rotation_mrad = [x * 1000.0 for x in displacement[3:]]
    return {
        "bolt_count": len(positions),
        "axial_stiffness_each_n_mm": ka / 1000.0,
        "shear_stiffness_each_n_mm": ks / 1000.0,
        "translation_mm": translation_mm,
        "rotation_mrad": rotation_mrad,
        "translation_magnitude_mm": math.sqrt(sum(x * x for x in translation_mm)),
        "rotation_magnitude_mrad": math.sqrt(sum(x * x for x in rotation_mrad)),
        "bolt_reactions": bolt_reactions,
        "maximum_bolt_resultant_n": max(item["resultant_n"] for item in bolt_reactions),
        "equilibrium_residual": residual,
        "bolt_positions_mm": [list(map(float, p)) for p in bolt_positions_mm],
        "plate_normal_unit": normal,
        "characteristic_length_mm": characteristic_length * 1000.0,
        "loads": {"force_n": force, "moment_n_m": moment},
        "assumptions": [
            "Support plate is a perfectly rigid body with six small-motion degrees of freedom.",
            "Each bolt is represented by one linear axial spring and two independent linear shear springs.",
            "All bolts use identical user-entered axial and shear stiffness values.",
            "Bolt coordinates are relative to the plate reference point.",
            "No bolt preload, joint separation, frictional slip, prying, bearing nonlinearity or plate flexibility is modeled."
        ],
        "limitations": (
            "Elastic bolt-group screening model only. It distributes load through linear springs "
            "on a rigid plate. It does not calculate bolt stress from thread tensile area, proof "
            "load, preload loss, joint separation, frictional slip, prying action, local bearing, "
            "plate bending, weld flexibility or fatigue. Obtain axial and shear stiffness from "
            "the actual bolt grip stack and joint geometry; do not interpret spring reactions as "
            "a bolt strength pass/fail result."
        )
    }


def create_bolt_group_assessment_object(doc, guide_group, plate_obj, result):
    if doc is None or guide_group is None:
        raise ValueError("Document and slider guide layout are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldBoltGroupAssessment")
    obj.Label = "Slider plate elastic bolt-group assessment"
    obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold Bolt Group")
    obj.GuideLayout = guide_group
    if plate_obj is not None:
        obj.addProperty("App::PropertyLink", "SupportPlate", "WaxMold Bolt Group")
        obj.SupportPlate = plate_obj
    values = (
        ("BoltCount", "App::PropertyInteger", result["bolt_count"]),
        ("AxialStiffnessEach", "App::PropertyFloat", result["axial_stiffness_each_n_mm"]),
        ("ShearStiffnessEach", "App::PropertyFloat", result["shear_stiffness_each_n_mm"]),
        ("TranslationMagnitude", "App::PropertyLength", result["translation_magnitude_mm"]),
        ("RotationMagnitude", "App::PropertyFloat", result["rotation_magnitude_mrad"]),
        ("MaximumBoltResultant", "App::PropertyFloat", result["maximum_bolt_resultant_n"]),
        ("AssessmentJSON", "App::PropertyString", json.dumps(result, sort_keys=True)),
        ("AssessmentLimitations", "App::PropertyString", result["limitations"]),
    )
    for name, prop_type, value in values:
        obj.addProperty(prop_type, name, "WaxMold Bolt Group")
        setattr(obj, name, value)
    doc.recompute()
    return obj

def extract_bolt_hole_pattern(shape, plate_origin_mm, axis_u, axis_v, plate_normal,
                              minimum_radius_mm=1.0, maximum_radius_mm=50.0,
                              angular_tolerance_deg=1.0,
                              position_tolerance_mm=0.02,
                              plate_thickness_mm=None,
                              through_tolerance_mm=0.10):
    """Extract cylindrical hole candidates and optionally classify through coverage.

    If plate_thickness_mm is supplied, axial spans are sampled from each
    cylindrical face's parametric V limits. Coaxial, same-radius face segments
    are merged. through_candidate is a geometric screening result, not proof
    of a valid fastener passage or absence of internal obstructions.
    """
    def vector3(value, name):
        if hasattr(value, "x") and hasattr(value, "y") and hasattr(value, "z"):
            result = (float(value.x), float(value.y), float(value.z))
        else:
            if len(value) != 3:
                raise ValueError("{} must have three components.".format(name))
            result = tuple(float(component) for component in value)
        if not all(math.isfinite(component) for component in result):
            raise ValueError("{} must be finite.".format(name))
        return result

    def dot(left, right):
        return sum(left[i] * right[i] for i in range(3))

    def subtract(left, right):
        return tuple(left[i] - right[i] for i in range(3))

    def norm(value):
        return math.sqrt(dot(value, value))

    if shape is None or not hasattr(shape, "Faces"):
        raise ValueError("A valid CAD shape with faces is required.")
    origin = vector3(plate_origin_mm, "Plate origin")
    u = vector3(axis_u, "Plate X axis")
    v = vector3(axis_v, "Plate Y axis")
    normal = vector3(plate_normal, "Plate normal")
    u_norm, v_norm, n_norm = norm(u), norm(v), norm(normal)
    if min(u_norm, v_norm, n_norm) <= 1e-12:
        raise ValueError("Plate basis vectors must be non-zero.")
    u = tuple(value / u_norm for value in u)
    v = tuple(value / v_norm for value in v)
    normal = tuple(value / n_norm for value in normal)
    if (abs(dot(u, v)) > 1e-6 or abs(dot(u, normal)) > 1e-6 or
            abs(dot(v, normal)) > 1e-6):
        raise ValueError("Plate local axes must form an orthogonal basis.")
    rmin = _finite_positive(minimum_radius_mm, "Minimum hole radius")
    rmax = _finite_positive(maximum_radius_mm, "Maximum hole radius")
    if rmax < rmin:
        raise ValueError("Maximum hole radius must not be smaller than minimum radius.")
    angle = _finite_positive(angular_tolerance_deg, "Angular tolerance")
    if angle >= 90.0:
        raise ValueError("Angular tolerance must be below 90 degrees.")
    position_tol = _finite_positive(position_tolerance_mm, "Position tolerance")
    thickness = (None if plate_thickness_mm is None else
                 _finite_positive(plate_thickness_mm, "Plate thickness"))
    through_tol = _finite_positive(through_tolerance_mm, "Through-hole tolerance")
    axis_limit = math.cos(math.radians(angle))
    found = []
    for face_index, face in enumerate(shape.Faces):
        surface = getattr(face, "Surface", None)
        if surface is None or not all(hasattr(surface, attr)
                                      for attr in ("Radius", "Axis", "Center")):
            continue
        try:
            radius = float(surface.Radius)
            axis = vector3(surface.Axis, "Cylinder axis")
            cylinder_center = vector3(surface.Center, "Cylinder center")
        except (TypeError, ValueError, AttributeError):
            continue
        if not math.isfinite(radius) or radius < rmin or radius > rmax:
            continue
        axis_length = norm(axis)
        if axis_length <= 1e-12:
            continue
        alignment = abs(dot(tuple(value / axis_length for value in axis), normal))
        if alignment < axis_limit:
            continue
        offset = subtract(cylinder_center, origin)
        x, y = dot(offset, u), dot(offset, v)

        axial_interval = None
        if thickness is not None:
            try:
                u_min, u_max, v_min, v_max = face.ParameterRange
                u_mid = 0.5 * (float(u_min) + float(u_max))
                p0 = surface.value(u_mid, float(v_min))
                p1 = surface.value(u_mid, float(v_max))
                z0 = dot(subtract(vector3(p0, "Cylinder start"), origin), normal)
                z1 = dot(subtract(vector3(p1, "Cylinder end"), origin), normal)
                axial_interval = (min(z0, z1), max(z0, z1))
            except (AttributeError, TypeError, ValueError):
                axial_interval = None

        match = None
        for item in found:
            if (math.hypot(x - item["x_mm"], y - item["y_mm"]) <= position_tol and
                    abs(radius - item["radius_mm"]) <= position_tol):
                match = item
                break
        if match is None:
            match = {
                "x_mm": x, "y_mm": y, "radius_mm": radius,
                "face_indices": [], "axis_alignment": alignment,
                "axial_intervals_mm": []
            }
            found.append(match)
        match["face_indices"].append(face_index + 1)
        match["axis_alignment"] = max(match["axis_alignment"], alignment)
        if axial_interval is not None:
            match["axial_intervals_mm"].append(axial_interval)

    for item in found:
        intervals = sorted(item["axial_intervals_mm"])
        merged = []
        for lower, upper in intervals:
            if not merged or lower > merged[-1][1] + position_tol:
                merged.append([lower, upper])
            else:
                merged[-1][1] = max(merged[-1][1], upper)
        item["axial_intervals_mm"] = [[pair[0], pair[1]] for pair in merged]
        item["through_candidate"] = None
        item["axial_coverage_mm"] = sum(pair[1] - pair[0] for pair in merged)
        if thickness is not None and merged:
            half = thickness * 0.5
            reaches_lower = any(pair[0] <= -half + through_tol for pair in merged)
            reaches_upper = any(pair[1] >= half - through_tol for pair in merged)
            continuous_span = any(
                pair[0] <= -half + through_tol and pair[1] >= half - through_tol
                for pair in merged)
            item["through_candidate"] = bool(
                reaches_lower and reaches_upper and continuous_span)
        elif thickness is not None:
            item["through_candidate"] = False
    found.sort(key=lambda item: (item["y_mm"], item["x_mm"], item["radius_mm"]))
    return found



def group_bolt_hole_radius_bands(candidates, position_tolerance_mm=0.02):
    """Collapse concentric cylindrical radius bands into unique fastener axes."""
    tolerance = _finite_positive(position_tolerance_mm, "Hole-axis position tolerance")
    groups = []
    for candidate in candidates:
        x = float(candidate["x_mm"])
        y = float(candidate["y_mm"])
        radius = _finite_positive(candidate["radius_mm"], "Hole radius")
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("Hole-axis coordinates must be finite.")
        group = next((item for item in groups
                      if math.hypot(x - item["x_mm"], y - item["y_mm"]) <= tolerance),
                     None)
        if group is None:
            group = {"x_mm": x, "y_mm": y, "radius_candidates": []}
            groups.append(group)
        group["radius_candidates"].append(dict(candidate))
    for group in groups:
        group["radius_candidates"].sort(
            key=lambda item: (
                item.get("through_candidate") is not True,
                -float(item.get("axial_coverage_mm", 0.0)),
                float(item["radius_mm"])))
        preferred = group["radius_candidates"][0]
        group["selected_radius_mm"] = float(preferred["radius_mm"])
        group["selected_through_candidate"] = preferred.get("through_candidate")
    groups.sort(key=lambda item: (item["y_mm"], item["x_mm"]))
    return groups


