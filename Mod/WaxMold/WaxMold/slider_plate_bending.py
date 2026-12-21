"""Navier-series bending assessment for a simply supported rectangular plate.

The model uses Kirchhoff-Love thin-plate theory and a finite rectangular pressure
patch. It is an analytical screening model, not a general CAD/FEA solver.
"""
import json
import math


def _positive(value, name):
    value = float(value)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("{} must be finite and positive.".format(name))
    return value


def _integer(value, name):
    result = int(value)
    if result < 1:
        raise ValueError("{} must be at least one.".format(name))
    return result


def analyze_simply_supported_plate(
        length_x_mm, length_y_mm, thickness_mm, elastic_modulus_gpa,
        poisson_ratio, total_load_n, patch_width_x_mm, patch_width_y_mm,
        patch_center_x_mm=None, patch_center_y_mm=None,
        series_terms_x=40, series_terms_y=40, evaluation_grid=21):
    """Analyze an SSSS rectangular plate under a uniform finite-area patch load.

    Coordinates are measured from the lower-left plate corner. Positive load is
    downward. Navier double-sine series is evaluated at a regular grid.
    """
    a = _positive(length_x_mm, "Plate X length")
    b = _positive(length_y_mm, "Plate Y length")
    t = _positive(thickness_mm, "Plate thickness")
    e = _positive(elastic_modulus_gpa, "Elastic modulus") * 1e9
    nu = float(poisson_ratio)
    if not math.isfinite(nu) or not 0.0 < nu < 0.5:
        raise ValueError("Poisson ratio must be finite and between zero and 0.5.")
    load = float(total_load_n)
    if not math.isfinite(load):
        raise ValueError("Total load must be finite.")
    if load == 0.0:
        raise ValueError("Total load must be non-zero.")
    px = _positive(patch_width_x_mm, "Load patch X width")
    py = _positive(patch_width_y_mm, "Load patch Y width")
    cx = a * 0.5 if patch_center_x_mm is None else float(patch_center_x_mm)
    cy = b * 0.5 if patch_center_y_mm is None else float(patch_center_y_mm)
    if not math.isfinite(cx) or not math.isfinite(cy):
        raise ValueError("Load patch center coordinates must be finite.")
    x1, x2 = cx - px * 0.5, cx + px * 0.5
    y1, y2 = cy - py * 0.5, cy + py * 0.5
    tolerance = 1e-9 * max(a, b, 1.0)
    if x1 < -tolerance or x2 > a + tolerance or y1 < -tolerance or y2 > b + tolerance:
        raise ValueError("The finite load patch must lie entirely inside the plate boundaries.")
    mx_terms = _integer(series_terms_x, "X series terms")
    ny_terms = _integer(series_terms_y, "Y series terms")
    grid = _integer(evaluation_grid, "Evaluation grid")
    if grid < 3:
        raise ValueError("Evaluation grid must contain at least three points per axis.")
    patch_area = (px * 1e-3) * (py * 1e-3)
    pressure = load / patch_area
    a_m, b_m, t_m = a * 1e-3, b * 1e-3, t * 1e-3
    d = e * t_m ** 3 / (12.0 * (1.0 - nu * nu))
    x_values = [a_m * i / float(grid - 1) for i in range(grid)]
    y_values = [b_m * j / float(grid - 1) for j in range(grid)]
    x1_m, x2_m, y1_m, y2_m = x1 * 1e-3, x2 * 1e-3, y1 * 1e-3, y2 * 1e-3
    modes = []
    for m in range(1, mx_terms + 1):
        alpha = m * math.pi / a_m
        sx = (math.cos(alpha * x1_m) - math.cos(alpha * x2_m)) / alpha
        for n in range(1, ny_terms + 1):
            beta = n * math.pi / b_m
            sy = (math.cos(beta * y1_m) - math.cos(beta * y2_m)) / beta
            qmn = (4.0 * pressure / (a_m * b_m)) * sx * sy
            denominator = d * (alpha * alpha + beta * beta) ** 2
            coefficient = qmn / denominator
            modes.append((alpha, beta, coefficient))

    max_deflection = 0.0
    max_abs_mx = 0.0
    max_abs_my = 0.0
    max_abs_mxy = 0.0
    max_abs_sigma_x = 0.0
    max_abs_sigma_y = 0.0
    max_vm_stress = 0.0
    max_location = (0.0, 0.0)
    max_stress_location = (0.0, 0.0)
    peak_values = None
    for x in x_values:
        for y in y_values:
            w = wx = wy = wxx = wyy = wxy = 0.0
            for alpha, beta, coefficient in modes:
                sx = math.sin(alpha * x)
                cxv = math.cos(alpha * x)
                sy = math.sin(beta * y)
                cyv = math.cos(beta * y)
                w += coefficient * sx * sy
                wx += coefficient * alpha * cxv * sy
                wy += coefficient * beta * sx * cyv
                wxx -= coefficient * alpha * alpha * sx * sy
                wyy -= coefficient * beta * beta * sx * sy
                wxy += coefficient * alpha * beta * cxv * cyv
            moment_x = -d * (wxx + nu * wyy)
            moment_y = -d * (wyy + nu * wxx)
            moment_xy = -d * (1.0 - nu) * wxy
            sigma_x = 6.0 * moment_x / (t_m * t_m)
            sigma_y = 6.0 * moment_y / (t_m * t_m)
            tau_xy = 6.0 * moment_xy / (t_m * t_m)
            vm = math.sqrt(max(0.0, sigma_x * sigma_x - sigma_x * sigma_y +
                               sigma_y * sigma_y + 3.0 * tau_xy * tau_xy))
            if abs(w) > max_deflection:
                max_deflection = abs(w)
                max_location = (x, y)
                peak_values = (moment_x, moment_y, moment_xy, sigma_x, sigma_y, tau_xy, vm)
            if abs(moment_x) > max_abs_mx:
                max_abs_mx = abs(moment_x)
            if abs(moment_y) > max_abs_my:
                max_abs_my = abs(moment_y)
            if abs(moment_xy) > max_abs_mxy:
                max_abs_mxy = abs(moment_xy)
            if abs(sigma_x) > max_abs_sigma_x:
                max_abs_sigma_x = abs(sigma_x)
            if abs(sigma_y) > max_abs_sigma_y:
                max_abs_sigma_y = abs(sigma_y)
            if vm > max_vm_stress:
                max_vm_stress = vm
                max_stress_location = (x, y)

    return {
        "model": "Kirchhoff-Love thin plate; Navier double-sine series; simply supported on all four edges",
        "plate": {
            "length_x_mm": a, "length_y_mm": b, "thickness_mm": t,
            "elastic_modulus_gpa": e / 1e9, "poisson_ratio": nu,
            "flexural_rigidity_n_m": d
        },
        "load": {
            "total_load_n": load, "patch_width_x_mm": px,
            "patch_width_y_mm": py, "patch_center_x_mm": cx,
            "patch_center_y_mm": cy, "uniform_pressure_mpa": pressure / 1e6
        },
        "series": {"terms_x": mx_terms, "terms_y": ny_terms,
                   "evaluation_grid": grid, "mode_count": len(modes)},
        "maximum_absolute_deflection_mm": max_deflection * 1000.0,
        "maximum_deflection_location_mm": [max_location[0] * 1000.0,
                                           max_location[1] * 1000.0],
        "maximum_abs_moment_x_n_m_per_m": max_abs_mx,
        "maximum_abs_moment_y_n_m_per_m": max_abs_my,
        "maximum_abs_twisting_moment_n_m_per_m": max_abs_mxy,
        "maximum_abs_bending_stress_x_mpa": max_abs_sigma_x / 1e6,
        "maximum_abs_bending_stress_y_mpa": max_abs_sigma_y / 1e6,
        "maximum_von_mises_surface_stress_mpa": max_vm_stress / 1e6,
        "maximum_stress_location_mm": [max_stress_location[0] * 1000.0,
                                       max_stress_location[1] * 1000.0],
        "moments_at_max_deflection_n_m_per_m": list(peak_values[:3]) if peak_values else None,
        "surface_stresses_at_max_deflection_mpa": [v / 1e6 for v in peak_values[3:]] if peak_values else None,
        "limitations": (
            "Analytical thin-plate screening only. Assumes a homogeneous isotropic linear-elastic "
            "plate, small deflection, constant thickness, ideal simply-supported edges and a "
            "uniform finite rectangular pressure patch. It does not model bolt preload/contact, "
            "discrete supports, local bearing, holes, ribs, welds, plasticity, fatigue, residual "
            "stress, large deflection, or actual three-dimensional CAD boundary conditions. "
            "Peak values are maxima on the stated evaluation grid and may under-resolve local "
            "stress gradients; increase series terms and grid and perform mesh-converged FEA for "
            "design release. The thin-plate assumption should be checked against span/thickness."
        )
    }


def create_plate_bending_assessment_object(doc, guide_group, plate_obj, result):
    if doc is None or guide_group is None or plate_obj is None:
        raise ValueError("Document, slider guide layout and plate object are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldPlateBendingAssessment")
    obj.Label = "Slider support plate bending assessment"
    obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold Plate Bending")
    obj.GuideLayout = guide_group
    obj.addProperty("App::PropertyLink", "SupportPlate", "WaxMold Plate Bending")
    obj.SupportPlate = plate_obj
    obj.addProperty("App::PropertyLength", "MaximumDeflection", "WaxMold Plate Bending")
    obj.MaximumDeflection = result["maximum_absolute_deflection_mm"]
    obj.addProperty("App::PropertyFloat", "MaximumVonMisesStress", "WaxMold Plate Bending")
    obj.MaximumVonMisesStress = result["maximum_von_mises_surface_stress_mpa"]
    obj.addProperty("App::PropertyString", "AssessmentJSON", "WaxMold Plate Bending")
    obj.AssessmentJSON = json.dumps(result, sort_keys=True)
    obj.addProperty("App::PropertyString", "AssessmentLimitations", "WaxMold Plate Bending")
    obj.AssessmentLimitations = result["limitations"]
    doc.recompute()
    return obj


def _solve_coupled_spring_system(matrix, vector):
    """Scaled partial-pivoting solve for the reduced bolt-space system."""
    n = len(vector)
    if len(matrix) != n or any(len(row) != n for row in matrix):
        raise ValueError("Bolt-space stiffness matrix must be square.")
    a = [list(map(float, row)) + [float(vector[i])] for i, row in enumerate(matrix)]
    scales = [max(abs(value) for value in row[:n]) for row in a]
    if any(scale == 0.0 or not math.isfinite(scale) for scale in scales):
        raise ValueError("Bolt-space system contains a zero or non-finite row.")
    for column in range(n):
        pivot = max(range(column, n),
                    key=lambda row: abs(a[row][column]) / scales[row])
        if abs(a[pivot][column]) <= 1e-13 * scales[pivot]:
            raise ValueError("Bolt-space system is singular or ill-conditioned.")
        a[column], a[pivot] = a[pivot], a[column]
        scales[column], scales[pivot] = scales[pivot], scales[column]
        divisor = a[column][column]
        for j in range(column, n + 1):
            a[column][j] /= divisor
        for row in range(n):
            if row == column:
                continue
            factor = a[row][column]
            for j in range(column, n + 1):
                a[row][j] -= factor * a[column][j]
    result = [a[i][n] for i in range(n)]
    if not all(math.isfinite(value) for value in result):
        raise ValueError("Bolt-space solution contains non-finite values.")
    return result


def analyze_plate_with_bolt_springs(
        length_x_mm, length_y_mm, thickness_mm, elastic_modulus_gpa,
        poisson_ratio, total_load_n, patch_width_x_mm, patch_width_y_mm,
        bolt_positions_mm, bolt_axial_stiffness_n_mm,
        patch_center_x_mm=None, patch_center_y_mm=None,
        series_terms_x=12, series_terms_y=12, evaluation_grid=31):
    """Couple a flexible simply-supported plate to discrete axial bolt springs.

    Plate deflection is represented by a Navier double-sine Ritz basis.
    Bolt springs act normal to the plate and are assembled into the same
    generalized stiffness matrix. All coordinates are from the lower-left
    plate corner. The bolt spring stiffness is the effective axial stiffness
    of each complete bolt/joint load path, not merely Young's modulus/area.
    """
    a = _positive(length_x_mm, "Plate X length") * 1e-3
    b = _positive(length_y_mm, "Plate Y length") * 1e-3
    t = _positive(thickness_mm, "Plate thickness") * 1e-3
    e = _positive(elastic_modulus_gpa, "Elastic modulus") * 1e9
    nu = float(poisson_ratio)
    if not math.isfinite(nu) or not 0.0 < nu < 0.5:
        raise ValueError("Poisson ratio must be finite and between zero and 0.5.")
    load = float(total_load_n)
    if not math.isfinite(load) or load == 0.0:
        raise ValueError("Total load must be finite and non-zero.")
    px = _positive(patch_width_x_mm, "Load patch X width") * 1e-3
    py = _positive(patch_width_y_mm, "Load patch Y width") * 1e-3
    cx = a * 0.5 if patch_center_x_mm is None else float(patch_center_x_mm) * 1e-3
    cy = b * 0.5 if patch_center_y_mm is None else float(patch_center_y_mm) * 1e-3
    x1, x2, y1, y2 = cx - px * 0.5, cx + px * 0.5, cy - py * 0.5, cy + py * 0.5
    tolerance = 1e-10 * max(a, b, 1.0)
    if x1 < -tolerance or x2 > a + tolerance or y1 < -tolerance or y2 > b + tolerance:
        raise ValueError("Load patch must lie entirely inside the plate.")
    mx = _integer(series_terms_x, "X series terms")
    ny = _integer(series_terms_y, "Y series terms")
    grid = _integer(evaluation_grid, "Evaluation grid")
    if grid < 3:
        raise ValueError("Evaluation grid must be at least three.")
    stiffness_values = bolt_axial_stiffness_n_mm
    if isinstance(stiffness_values, (list, tuple)):
        if len(stiffness_values) != len(bolt_positions_mm):
            raise ValueError("Provide one axial spring stiffness for each bolt position.")
        spring_k = [_positive(value, "Bolt axial stiffness") * 1000.0
                    for value in stiffness_values]
    else:
        value = _positive(stiffness_values, "Bolt axial stiffness") * 1000.0
        spring_k = [value] * len(bolt_positions_mm)
    if not bolt_positions_mm:
        raise ValueError("At least one discrete bolt spring is required.")
    bolts = []
    for index, point in enumerate(bolt_positions_mm):
        if len(point) != 2:
            raise ValueError("Each bolt position must be an (x, y) pair in mm.")
        x, y = float(point[0]) * 1e-3, float(point[1]) * 1e-3
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("Bolt coordinates must be finite.")
        if x <= 0.0 or x >= a or y <= 0.0 or y >= b:
            raise ValueError("Bolt springs must be strictly inside the simply-supported plate.")
        bolts.append((x, y))

    d = e * t ** 3 / (12.0 * (1.0 - nu * nu))
    area = px * py
    pressure = load / area
    modes = []
    for m in range(1, mx + 1):
        alpha = m * math.pi / a
        sx = (math.cos(alpha * x1) - math.cos(alpha * x2)) / alpha
        for n in range(1, ny + 1):
            beta = n * math.pi / b
            sy = (math.cos(beta * y1) - math.cos(beta * y2)) / beta
            load_generalized = pressure * sx * sy
            plate_modal_k = d * (alpha * alpha + beta * beta) ** 2 * a * b / 4.0
            modes.append((m, n, alpha, beta, plate_modal_k, load_generalized))

    count = len(modes)
    inverse_modal_stiffness = [1.0 / mode[4] for mode in modes]
    free_coefficients = [mode[5] / mode[4] for mode in modes]
    bolt_mode_values = []
    for bx, by in bolts:
        bolt_mode_values.append([
            math.sin(mode[2] * bx) * math.sin(mode[3] * by)
            for mode in modes
        ])
    # Woodbury reduction: dense solve is performed in bolt space, not mode space.
    bolt_count = len(bolts)
    reduced = [[0.0] * bolt_count for _ in range(bolt_count)]
    reduced_rhs = [0.0] * bolt_count
    for i in range(bolt_count):
        reduced[i][i] = 1.0 / spring_k[i]
        hi = bolt_mode_values[i]
        reduced_rhs[i] = sum(hi[k] * free_coefficients[k] for k in range(count))
        for j in range(i + 1):
            hj = bolt_mode_values[j]
            value = sum(hi[k] * hj[k] * inverse_modal_stiffness[k]
                        for k in range(count))
            reduced[i][j] += value
            if i != j:
                reduced[j][i] += value
    reduced_solution = _solve_coupled_spring_system(reduced, reduced_rhs)
    coefficients = [
        free_coefficients[k] - inverse_modal_stiffness[k] *
        sum(bolt_mode_values[i][k] * reduced_solution[i]
            for i in range(bolt_count))
        for k in range(count)
    ]
    bolt_deflections = [
        sum(coefficients[k] * bolt_mode_values[i][k] for k in range(count))
        for i in range(bolt_count)
    ]
    bolt_reactions = [-spring_k[i] * bolt_deflections[i]
                      for i in range(bolt_count)]

    x_values = [a * i / float(grid - 1) for i in range(grid)]
    y_values = [b * j / float(grid - 1) for j in range(grid)]
    max_w = max_vm = max_mx = max_my = max_mxy = 0.0
    max_w_location = (0.0, 0.0)
    max_stress_location = (0.0, 0.0)
    for x in x_values:
        for y in y_values:
            w = wxx = wyy = wxy = 0.0
            for i, mode in enumerate(modes):
                alpha, beta = mode[2], mode[3]
                sx, cxv = math.sin(alpha * x), math.cos(alpha * x)
                sy, cyv = math.sin(beta * y), math.cos(beta * y)
                c = coefficients[i]
                w += c * sx * sy
                wxx -= c * alpha * alpha * sx * sy
                wyy -= c * beta * beta * sx * sy
                wxy += c * alpha * beta * cxv * cyv
            moment_x = -d * (wxx + nu * wyy)
            moment_y = -d * (wyy + nu * wxx)
            moment_xy = -d * (1.0 - nu) * wxy
            sx_stress = 6.0 * moment_x / (t * t)
            sy_stress = 6.0 * moment_y / (t * t)
            tau = 6.0 * moment_xy / (t * t)
            vm = math.sqrt(max(0.0, sx_stress ** 2 - sx_stress * sy_stress +
                               sy_stress ** 2 + 3.0 * tau ** 2))
            if abs(w) > max_w:
                max_w = abs(w)
                max_w_location = (x, y)
            if vm > max_vm:
                max_vm = vm
                max_stress_location = (x, y)
            max_mx = max(max_mx, abs(moment_x))
            max_my = max(max_my, abs(moment_y))
            max_mxy = max(max_mxy, abs(moment_xy))

    residual_max = 0.0
    for k in range(count):
        spring_term = sum(spring_k[i] * bolt_mode_values[i][k] *
                          bolt_deflections[i] for i in range(bolt_count))
        residual_max = max(residual_max, abs(modes[k][4] * coefficients[k] +
                                             spring_term - modes[k][5]))
    return {
        "model": "Kirchhoff-Love simply-supported plate + Navier Ritz modes + discrete axial bolt springs",
        "plate": {"length_x_mm": a * 1000.0, "length_y_mm": b * 1000.0,
                  "thickness_mm": t * 1000.0, "elastic_modulus_gpa": e / 1e9,
                  "poisson_ratio": nu, "flexural_rigidity_n_m": d},
        "load": {"total_load_n": load, "patch_width_x_mm": px * 1000.0,
                 "patch_width_y_mm": py * 1000.0,
                 "patch_center_x_mm": cx * 1000.0, "patch_center_y_mm": cy * 1000.0,
                 "uniform_pressure_mpa": pressure / 1e6},
        "series": {"terms_x": mx, "terms_y": ny, "mode_count": count,
                   "evaluation_grid": grid},
        "bolt_springs": [{
            "index": i, "position_mm": [bolts[i][0] * 1000.0, bolts[i][1] * 1000.0],
            "axial_stiffness_n_mm": spring_k[i] / 1000.0,
            "plate_deflection_mm": bolt_deflections[i] * 1000.0,
            "restoring_reaction_n": bolt_reactions[i]
        } for i in range(len(bolts))],
        "total_bolt_restoring_reaction_n": sum(bolt_reactions),
        "maximum_absolute_deflection_mm": max_w * 1000.0,
        "maximum_deflection_location_mm": [max_w_location[0] * 1000.0,
                                           max_w_location[1] * 1000.0],
        "maximum_surface_von_mises_stress_mpa": max_vm / 1e6,
        "maximum_stress_location_mm": [max_stress_location[0] * 1000.0,
                                       max_stress_location[1] * 1000.0],
        "maximum_abs_moment_x_n_m_per_m": max_mx,
        "maximum_abs_moment_y_n_m_per_m": max_my,
        "maximum_abs_twisting_moment_n_m_per_m": max_mxy,
        "generalized_equilibrium_residual_max": residual_max,
        "limitations": (
            "Coupled linear elastic screening model. The plate is homogeneous, isotropic, "
            "thin, small-deflection and simply supported on all four edges. Bolt connections "
            "are discrete linear axial springs normal to the plate; their effective stiffness "
            "must represent the complete bolt/joint load path. No bolt preload, tension-only "
            "contact, separation, frictional slip, shear transfer, prying, hole stress "
            "concentration, local bearing, ribs, welds, plasticity, fatigue or large deflection "
            "is modeled. The finite Navier basis and evaluation grid require convergence "
            "checks. The support boundary condition must match the real structure."
        )
    }


def create_coupled_plate_bolt_assessment_object(doc, guide_group, plate_obj, result):
    if doc is None or guide_group is None or plate_obj is None:
        raise ValueError("Document, guide layout and support plate are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldCoupledPlateBoltAssessment")
    obj.Label = "Coupled flexible plate and bolt spring assessment"
    obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold Coupled Plate-Bolt")
    obj.GuideLayout = guide_group
    obj.addProperty("App::PropertyLink", "SupportPlate", "WaxMold Coupled Plate-Bolt")
    obj.SupportPlate = plate_obj
    obj.addProperty("App::PropertyLength", "MaximumDeflection", "WaxMold Coupled Plate-Bolt")
    obj.MaximumDeflection = result["maximum_absolute_deflection_mm"]
    obj.addProperty("App::PropertyFloat", "MaximumVonMisesStress", "WaxMold Coupled Plate-Bolt")
    obj.MaximumVonMisesStress = result["maximum_surface_von_mises_stress_mpa"]
    obj.addProperty("App::PropertyFloat", "TotalBoltRestoringReaction", "WaxMold Coupled Plate-Bolt")
    obj.TotalBoltRestoringReaction = result["total_bolt_restoring_reaction_n"]
    obj.addProperty("App::PropertyString", "AssessmentJSON", "WaxMold Coupled Plate-Bolt")
    obj.AssessmentJSON = json.dumps(result, sort_keys=True)
    obj.addProperty("App::PropertyString", "AssessmentLimitations", "WaxMold Coupled Plate-Bolt")
    obj.AssessmentLimitations = result["limitations"]
    doc.recompute()
    return obj
