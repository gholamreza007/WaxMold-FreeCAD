"""Dimensional tolerance-stack analysis for slider guide/bushing clearance."""
import json
import math


def _finite(name, value):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("{} must be finite.".format(name))
    return value


def analyze_slider_clearance_tolerance(
        nominal_shaft_diameter_mm, nominal_bore_diameter_mm,
        shaft_upper_deviation_mm, shaft_lower_deviation_mm,
        bore_upper_deviation_mm, bore_lower_deviation_mm,
        minimum_functional_clearance_mm=0.0,
        thermal_clearance_change_mm=0.0,
        tolerance_to_sigma_factor=3.0):
    """Compute limit stack and normal-model probability of meeting clearance.

    Deviations are signed deviations from nominal (upper >= lower). Statistical
    sigma is inferred from each bilateral tolerance width as width/(2*k),
    with each part's distribution centered at its tolerance-zone midpoint.
    This is a stated process model, not a claim about actual capability.
    """
    shaft = _finite("Nominal shaft diameter", nominal_shaft_diameter_mm)
    bore = _finite("Nominal bushing bore diameter", nominal_bore_diameter_mm)
    su = _finite("Shaft upper deviation", shaft_upper_deviation_mm)
    sl = _finite("Shaft lower deviation", shaft_lower_deviation_mm)
    bu = _finite("Bore upper deviation", bore_upper_deviation_mm)
    bl = _finite("Bore lower deviation", bore_lower_deviation_mm)
    required = _finite("Minimum functional clearance", minimum_functional_clearance_mm)
    thermal = _finite("Thermal clearance change", thermal_clearance_change_mm)
    k = _finite("Tolerance-to-sigma factor", tolerance_to_sigma_factor)
    if shaft <= 0 or bore <= 0:
        raise ValueError("Nominal diameters must be positive.")
    if su < sl or bu < bl:
        raise ValueError("Each upper deviation must be greater than or equal to its lower deviation.")
    if shaft + sl <= 0 or bore + bl <= 0:
        raise ValueError("Tolerance limits produce a non-positive physical diameter.")
    if required < 0:
        raise ValueError("Minimum functional clearance cannot be negative.")
    if k <= 0:
        raise ValueError("Tolerance-to-sigma factor must be positive.")

    nominal_clearance = bore - shaft
    cold_min = (bore + bl) - (shaft + su)
    cold_max = (bore + bu) - (shaft + sl)
    hot_min = cold_min + thermal
    hot_max = cold_max + thermal

    shaft_mean_dev = (su + sl) / 2.0
    bore_mean_dev = (bu + bl) / 2.0
    mean_clearance = nominal_clearance + bore_mean_dev - shaft_mean_dev + thermal
    shaft_sigma = (su - sl) / (2.0 * k)
    bore_sigma = (bu - bl) / (2.0 * k)
    sigma = math.hypot(shaft_sigma, bore_sigma)
    if sigma == 0.0:
        probability = 1.0 if mean_clearance >= required else 0.0
        z_score = None
    else:
        z_score = (mean_clearance - required) / sigma
        probability = 0.5 * (1.0 + math.erf(z_score / math.sqrt(2.0)))

    if hot_min < 0:
        worst_case_status = "interference_possible"
    elif hot_min < required:
        worst_case_status = "minimum_clearance_not_guaranteed"
    else:
        worst_case_status = "worst_case_clearance_pass"

    return {
        "nominal": {
            "shaft_diameter_mm": shaft,
            "bore_diameter_mm": bore,
            "cold_clearance_mm": nominal_clearance,
            "thermal_clearance_change_mm": thermal,
            "hot_mean_clearance_mm": mean_clearance
        },
        "limits": {
            "cold_minimum_clearance_mm": cold_min,
            "cold_maximum_clearance_mm": cold_max,
            "hot_minimum_clearance_mm": hot_min,
            "hot_maximum_clearance_mm": hot_max,
            "required_minimum_clearance_mm": required,
            "worst_case_status": worst_case_status
        },
        "statistical_model": {
            "assumption": "Independent normal shaft and bore dimensions; each bilateral tolerance width equals 2*k standard deviations; each distribution is centered at its tolerance-zone midpoint.",
            "tolerance_to_sigma_factor": k,
            "shaft_sigma_mm": shaft_sigma,
            "bore_sigma_mm": bore_sigma,
            "clearance_sigma_mm": sigma,
            "clearance_z_score": z_score,
            "probability_clearance_meets_minimum": probability,
            "estimated_nonconformance_probability": 1.0 - probability
        },
        "overall_status": (
            "worst_case_interference_risk" if hot_min < 0
            else "worst_case_requirement_not_guaranteed" if hot_min < required
            else "worst_case_pass_statistical_model_review_required"
        ),
        "method": (
            "Worst-case stack: bore lower limit minus shaft upper limit; "
            "hot limits add the supplied thermal clearance change. Statistical "
            "yield is a normal-distribution estimate under the explicit model."
        ),
        "limitations": (
            "Statistical probability is only as credible as the assumed independent "
            "normal distributions and tolerance-to-sigma factor. It is not measured "
            "process capability and does not account for correlation, selective assembly, "
            "form error, cylindricity, coaxiality, surface finish, elastic deformation, "
            "lubrication, wear, misalignment or measurement uncertainty. Include geometric "
            "tolerances and datum strategy in the production drawing; verify with actual "
            "supplier/process data and a complete tolerance budget."
        )
    }


def create_slider_tolerance_assessment_object(doc, guide_group, thermal_obj, result):
    if doc is None or guide_group is None:
        raise ValueError("Document and slider guide layout are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderToleranceAssessment")
    obj.Label = "Slider clearance tolerance assessment"
    obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold Tolerance Assessment")
    obj.GuideLayout = guide_group
    if thermal_obj is not None:
        obj.addProperty("App::PropertyLink", "ThermalAssessment", "WaxMold Tolerance Assessment")
        obj.ThermalAssessment = thermal_obj
    values = (
        ("OverallStatus", result["overall_status"]),
        ("WorstCaseHotMinimum", result["limits"]["hot_minimum_clearance_mm"]),
        ("WorstCaseHotMaximum", result["limits"]["hot_maximum_clearance_mm"]),
        ("ClearanceSigma", result["statistical_model"]["clearance_sigma_mm"]),
        ("EstimatedYield", result["statistical_model"]["probability_clearance_meets_minimum"]),
        ("AssessmentJSON", json.dumps(result, sort_keys=True)),
        ("AssessmentLimitations", result["limitations"]),
    )
    for name, value in values:
        typ = "App::PropertyString" if isinstance(value, str) else "App::PropertyFloat"
        obj.addProperty(typ, name, "WaxMold Tolerance Assessment")
        setattr(obj, name, value)
    doc.recompute()
    return obj
