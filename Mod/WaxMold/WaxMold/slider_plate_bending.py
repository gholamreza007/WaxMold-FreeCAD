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
