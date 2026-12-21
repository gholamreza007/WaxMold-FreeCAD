"""First-order compliance budget for a slider guide/support assembly.

All dimensions are entered in mm, loads in N, elastic moduli in GPa.
Members are idealized as linear-elastic springs / simply-supported beams.
This is a screening model, not a frame solver or finite-element analysis.
"""
import json
import math


def _positive(value, name, allow_zero=False):
    value = float(value)
    if not math.isfinite(value) or (value < 0.0 if allow_zero else value <= 0.0):
        raise ValueError("{} must be finite and {}.".format(
            name, "non-negative" if allow_zero else "positive"))
    return value


def assess_slider_assembly_stiffness(
        transverse_load_n, axial_load_n,
        guide_span_mm, guide_diameter_mm, guide_modulus_gpa,
        guide_count,
        support_plate_span_mm, support_plate_width_mm,
        support_plate_thickness_mm, support_plate_modulus_gpa,
        bushing_count, bushing_outer_diameter_mm,
        bushing_length_mm, bushing_modulus_gpa,
        bolt_count, bolt_diameter_mm, bolt_grip_length_mm,
        bolt_modulus_gpa):
    """Estimate series compliance of guide, support plate, bushings and bolts."""
    ft = _positive(transverse_load_n, "Transverse load", True)
    fa = _positive(axial_load_n, "Axial load", True)
    ng = int(_positive(guide_count, "Guide count"))
    nb = int(_positive(bushing_count, "Bushing count"))
    nf = int(_positive(bolt_count, "Bolt count"))

    Lg = _positive(guide_span_mm, "Guide span") / 1000.0
    dg = _positive(guide_diameter_mm, "Guide diameter") / 1000.0
    Eg = _positive(guide_modulus_gpa, "Guide modulus") * 1e9
    Lp = _positive(support_plate_span_mm, "Support plate span") / 1000.0
    bp = _positive(support_plate_width_mm, "Support plate width") / 1000.0
    tp = _positive(support_plate_thickness_mm, "Support plate thickness") / 1000.0
    Ep = _positive(support_plate_modulus_gpa, "Support plate modulus") * 1e9
    do = _positive(bushing_outer_diameter_mm, "Bushing outer diameter") / 1000.0
    Lb = _positive(bushing_length_mm, "Bushing length") / 1000.0
    Eb = _positive(bushing_modulus_gpa, "Bushing modulus") * 1e9
    df = _positive(bolt_diameter_mm, "Bolt diameter") / 1000.0
    Lf = _positive(bolt_grip_length_mm, "Bolt grip length") / 1000.0
    Ef = _positive(bolt_modulus_gpa, "Bolt modulus") * 1e9

    Ig = math.pi * dg**4 / 64.0
    guide_k_each = 48.0 * Eg * Ig / Lg**3
    guide_k = ng * guide_k_each

    Ip = bp * tp**3 / 12.0
    plate_k = 48.0 * Ep * Ip / Lp**3

    # Equivalent solid-cylinder area is an explicit first-order approximation;
    # actual bushing stiffness requires its real annular geometry and contact model.
    Ab = math.pi * do**2 / 4.0
    bushing_k = nb * Eb * Ab / Lb

    Af = math.pi * df**2 / 4.0
    bolt_k = nf * Ef * Af / Lf

    components = {
        "guide_rods": {"stiffness_n_m": guide_k, "deflection_mm": (
            (ft / guide_k) * 1000.0 if guide_k else 0.0)},
        "support_plate": {"stiffness_n_m": plate_k, "deflection_mm": (
            (ft / plate_k) * 1000.0 if plate_k else 0.0)},
        "bushings": {"stiffness_n_m": bushing_k, "deflection_mm": (
            (ft / bushing_k) * 1000.0 if bushing_k else 0.0)},
        "mounting_bolts": {"stiffness_n_m": bolt_k, "deflection_mm": (
            (fa / bolt_k) * 1000.0 if bolt_k else 0.0)},
    }
    transverse_compliance = sum(
        1.0 / components[key]["stiffness_n_m"]
        for key in ("guide_rods", "support_plate", "bushings"))
    axial_compliance = 1.0 / bolt_k
    transverse_deflection = ft * transverse_compliance * 1000.0
    axial_deflection = fa * axial_compliance * 1000.0
    combined = math.hypot(transverse_deflection, axial_deflection)
    return {
        "loads": {"transverse_n": ft, "axial_n": fa},
        "component_stiffness": components,
        "effective_transverse_stiffness_n_mm": 1.0 / transverse_compliance / 1000.0,
        "effective_axial_stiffness_n_mm": bolt_k / 1000.0,
        "transverse_deflection_mm": transverse_deflection,
        "axial_deflection_mm": axial_deflection,
        "combined_resultant_deflection_mm": combined,
        "overall_status": "finite_compliance_estimate",
        "assumptions": [
            "Linear elastic small-deflection behavior.",
            "Guide rods and support plate are each idealized as simply-supported beams with a central point load.",
            "Guide rods share transverse load equally.",
            "Guide, plate and bushing compliance are placed in series for transverse displacement.",
            "Bolts share axial load equally and act as axial springs.",
            "Bushing compression uses a solid-cylinder equivalent area based on outer diameter."
        ],
        "limitations": (
            "First-order compliance budget only. Actual plate boundary conditions, "
            "multiple load paths, contact stiffness, bushing inner/outer geometry, "
            "joint preload, bolt-group prying, shear deformation, torsion, plate "
            "local bending, guide spacing, load eccentricity, nonlinear contact, "
            "fatigue and temperature-dependent properties are not solved. The "
            "series spring arrangement is a simplifying assumption and may not "
            "represent the actual assembly topology."
        )
    }


def create_slider_assembly_stiffness_object(doc, guide_group, structural_obj, result):
    if doc is None or guide_group is None:
        raise ValueError("Document and guide layout are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderAssemblyStiffness")
    obj.Label = "Slider assembly stiffness assessment"
    obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold Assembly Stiffness")
    obj.GuideLayout = guide_group
    if structural_obj is not None:
        obj.addProperty("App::PropertyLink", "StructuralAssessment", "WaxMold Assembly Stiffness")
        obj.StructuralAssessment = structural_obj
    for name, typ, value in (
        ("OverallStatus", "App::PropertyString", result["overall_status"]),
        ("TransverseDeflection", "App::PropertyLength", result["transverse_deflection_mm"]),
        ("AxialDeflection", "App::PropertyLength", result["axial_deflection_mm"]),
        ("ResultantDeflection", "App::PropertyLength", result["combined_resultant_deflection_mm"]),
        ("AssessmentJSON", "App::PropertyString", json.dumps(result, sort_keys=True)),
        ("AssessmentLimitations", "App::PropertyString", result["limitations"]),
    ):
        obj.addProperty(typ, name, "WaxMold Assembly Stiffness")
        setattr(obj, name, value)
    doc.recompute()
    return obj



def _solve_dense_system(matrix, vector, pivot_tolerance=1e-12):
    """Solve a small dense linear system using scaled partial pivoting."""
    n = len(vector)
    if len(matrix) != n or any(len(row) != n for row in matrix):
        raise ValueError("Stiffness matrix must be square and match the load vector.")
    a = [list(map(float, row)) + [float(vector[i])] for i, row in enumerate(matrix)]
    scales = [max(abs(value) for value in row[:n]) for row in a]
    if any(scale == 0.0 or not math.isfinite(scale) for scale in scales):
        raise ValueError("Support stiffness matrix contains a zero or non-finite row.")
    for column in range(n):
        pivot = max(
            range(column, n),
            key=lambda row: abs(a[row][column]) / scales[row])
        if abs(a[pivot][column]) <= pivot_tolerance * scales[pivot]:
            raise ValueError(
                "Support stiffness matrix is singular or ill-conditioned; "
                "the selected layout cannot restrain all five modeled DOFs.")
        a[column], a[pivot] = a[pivot], a[column]
        scales[column], scales[pivot] = scales[pivot], scales[column]
        divisor = a[column][column]
        for j in range(column, n + 1):
            a[column][j] /= divisor
        for row in range(n):
            if row == column:
                continue
            factor = a[row][column]
            if factor == 0.0:
                continue
            for j in range(column, n + 1):
                a[row][j] -= factor * a[column][j]
    solution = [a[i][n] for i in range(n)]
    if not all(math.isfinite(value) for value in solution):
        raise ValueError("Support stiffness solution is non-finite.")
    return solution

def analyze_bushing_support_rigidity(
        support_positions_mm, guide_axis, radial_stiffness_n_mm,
        force_n, moment_n_m, reference_point_mm=(0.0, 0.0, 0.0)):
    """Solve five constrained DOFs: two transverse translations and three rotations.

    Translation along the guide axis is intentionally free and is not solved.
    An applied axial force is therefore rejected rather than silently restrained.
    """
    if len(support_positions_mm) < 3:
        raise ValueError("At least three spatially distributed bushing supports are required.")
    if len(force_n) != 3 or len(moment_n_m) != 3 or len(guide_axis) != 3:
        raise ValueError("Force, moment and guide axis must each have three components.")
    if isinstance(radial_stiffness_n_mm, (list, tuple)):
        if len(radial_stiffness_n_mm) != len(support_positions_mm):
            raise ValueError("Provide one radial stiffness value for every bushing support.")
        k_values_n_m = [
            _positive(value, "Radial bushing stiffness") * 1000.0
            for value in radial_stiffness_n_mm]
    else:
        common_k = _positive(radial_stiffness_n_mm, "Radial bushing stiffness") * 1000.0
        k_values_n_m = [common_k] * len(support_positions_mm)
    axis = [float(v) for v in guide_axis]
    axis_norm = math.sqrt(sum(v * v for v in axis))
    if not math.isfinite(axis_norm) or axis_norm <= 1e-12:
        raise ValueError("Guide axis must be a finite non-zero vector.")
    axis = [v / axis_norm for v in axis]
    ref = [float(v) / 1000.0 for v in reference_point_mm]
    positions = []
    for point in support_positions_mm:
        if len(point) != 3:
            raise ValueError("Every support position must have three coordinates.")
        p = [float(point[i]) / 1000.0 - ref[i] for i in range(3)]
        if not all(math.isfinite(v) for v in p):
            raise ValueError("Support coordinates must be finite.")
        positions.append(p)

    trial = [1.0, 0.0, 0.0] if abs(axis[0]) < 0.8 else [0.0, 1.0, 0.0]
    dot = sum(trial[i] * axis[i] for i in range(3))
    e1 = [trial[i] - dot * axis[i] for i in range(3)]
    norm = math.sqrt(sum(v * v for v in e1))
    e1 = [v / norm for v in e1]
    e2 = [axis[1] * e1[2] - axis[2] * e1[1],
          axis[2] * e1[0] - axis[0] * e1[2],
          axis[0] * e1[1] - axis[1] * e1[0]]

    force = [float(v) for v in force_n]
    moment = [float(v) for v in moment_n_m]
    if not all(math.isfinite(v) for v in force + moment):
        raise ValueError("Applied force and moment must be finite.")
    axial_force = sum(force[i] * axis[i] for i in range(3))
    force_scale = max(1.0, math.sqrt(sum(v * v for v in force)))
    if abs(axial_force) > 1e-9 * force_scale:
        raise ValueError(
            "The bushing model leaves translation along the guide axis free. "
            "Resolve axial force through the actuator/stop model separately.")

    stiffness = [[0.0] * 5 for _ in range(5)]
    for support_index, p in enumerate(positions):
        k_support = k_values_n_m[support_index]
        for direction in (e1, e2):
            cross = [
                p[1] * direction[2] - p[2] * direction[1],
                p[2] * direction[0] - p[0] * direction[2],
                p[0] * direction[1] - p[1] * direction[0],
            ]
            row = [
                sum(direction[i] * e1[i] for i in range(3)),
                sum(direction[i] * e2[i] for i in range(3)),
                cross[0], cross[1], cross[2],
            ]
            for i in range(5):
                for j in range(5):
                    stiffness[i][j] += k_support * row[i] * row[j]

    wrench = [sum(force[i] * e1[i] for i in range(3)),
              sum(force[i] * e2[i] for i in range(3))] + moment
    displacement = _solve_dense_system(stiffness, wrench)
    translation_m = [displacement[0] * e1[i] +
                      displacement[1] * e2[i] for i in range(3)]
    rotation_rad = displacement[2:]
    residual = [
        sum(stiffness[i][j] * displacement[j] for j in range(5)) - wrench[i]
        for i in range(5)
    ]
    translation_mm = [v * 1000.0 for v in translation_m]
    rotation_mrad = [v * 1000.0 for v in rotation_rad]
    support_displacements = []
    for p in positions:
        omega_cross_r = [
            rotation_rad[1] * p[2] - rotation_rad[2] * p[1],
            rotation_rad[2] * p[0] - rotation_rad[0] * p[2],
            rotation_rad[0] * p[1] - rotation_rad[1] * p[0],
        ]
        movement = [translation_m[i] + omega_cross_r[i] for i in range(3)]
        axial_movement = sum(movement[i] * axis[i] for i in range(3))
        radial_movement = [movement[i] - axial_movement * axis[i] for i in range(3)]
        magnitude_mm = math.sqrt(sum(v * v for v in radial_movement)) * 1000.0
        support_displacements.append(magnitude_mm)
    max_support_displacement = max(support_displacements)
    return {
        "support_count": len(positions),
        "radial_stiffness_each_n_mm": sum(k_values_n_m) / (1000.0 * len(k_values_n_m)),
        "radial_stiffness_by_support_n_mm": [v / 1000.0 for v in k_values_n_m],
        "translation_mm": translation_mm,
        "rotation_mrad": rotation_mrad,
        "translation_magnitude_mm": math.sqrt(sum(v * v for v in translation_mm)),
        "rotation_magnitude_mrad": math.sqrt(sum(v * v for v in rotation_mrad)),
        "support_radial_displacements_mm": support_displacements,
        "max_support_radial_displacement_mm": max_support_displacement,
        "generalized_equilibrium_residual": residual,
        "support_positions_mm": [list(map(float, p)) for p in support_positions_mm],
        "guide_axis_unit": axis,
        "assumptions": [
            "Carriage is a rigid body with two transverse translations and three small rotations.",
            "Translation along guide axis is free and excluded from this support model.",
            "Each bushing support is an isotropic linear radial spring.",
            "Each support uses its own user-supplied radial stiffness; a scalar input applies one common value to all supports.",
            "Support coordinates are relative to the supplied reference point.",
            "No contact loss, preload, friction, nonlinear stiffness or guide/plate elastic deformation is included."
        ],
        "limitations": (
            "Rigid-carriage support model only. It estimates transverse carriage translation "
            "and rotation from bushing radial compliance, not local plate, rail, bolt or contact "
            "deformation. Axial load must be analyzed separately through the actuator/stop "
            "load path. Use measured or manufacturer-supported bushing stiffness. The result "
            "is invalid for a singular or poorly conditioned support arrangement."
        )
    }

def create_slider_support_rigidity_object(doc, guide_group, result):
    if doc is None or guide_group is None:
        raise ValueError("Document and guide layout are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderSupportRigidity")
    obj.Label = "Slider bushing support rigidity assessment"
    obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold Support Rigidity")
    obj.GuideLayout = guide_group
    for name, typ, value in (
        ("SupportCount", "App::PropertyInteger", result["support_count"]),
        ("RadialStiffnessEach", "App::PropertyFloat", result["radial_stiffness_each_n_mm"]),
        ("RadialStiffnessBySupport", "App::PropertyString",
         json.dumps(result["radial_stiffness_by_support_n_mm"])),
        ("TranslationMagnitude", "App::PropertyLength", result["translation_magnitude_mm"]),
        ("RotationMagnitude", "App::PropertyFloat", result["rotation_magnitude_mrad"]),
        ("MaxSupportRadialDisplacement", "App::PropertyLength", result["max_support_radial_displacement_mm"]),
        ("TranslationX", "App::PropertyLength", result["translation_mm"][0]),
        ("TranslationY", "App::PropertyLength", result["translation_mm"][1]),
        ("TranslationZ", "App::PropertyLength", result["translation_mm"][2]),
        ("RotationX", "App::PropertyFloat", result["rotation_mrad"][0]),
        ("RotationY", "App::PropertyFloat", result["rotation_mrad"][1]),
        ("RotationZ", "App::PropertyFloat", result["rotation_mrad"][2]),
        ("AssessmentJSON", "App::PropertyString", json.dumps(result, sort_keys=True)),
        ("AssessmentLimitations", "App::PropertyString", result["limitations"]),
    ):
        obj.addProperty(typ, name, "WaxMold Support Rigidity")
        setattr(obj, name, value)
    doc.recompute()
    return obj
