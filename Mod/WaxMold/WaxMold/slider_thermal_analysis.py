"""Analytical thermal-expansion screening for WaxMold slider assemblies.

All lengths are mm, temperatures are degC, CTE inputs are microstrain/K.
This is a free-expansion compatibility screen, not a constrained thermoelastic FEA.
"""
import json
import math


def _positive(name, value, allow_zero=False):
    value = float(value)
    if not math.isfinite(value) or (value < 0 if allow_zero else value <= 0):
        raise ValueError("{} must be {} and finite.".format(
            name, "non-negative" if allow_zero else "positive"))
    return value


def _temperature(name, value):
    value = float(value)
    if not math.isfinite(value) or value < -273.15:
        raise ValueError("{} must be finite and above absolute zero.".format(name))
    return value


def _expansion(length_mm, cte_micro_per_k, temperature_c, reference_c):
    return length_mm * cte_micro_per_k * 1e-6 * (temperature_c - reference_c)


def analyze_slider_thermal_expansion(
        guide_diameter_mm, guide_length_mm, cold_diametral_clearance_mm,
        guide_cte_micro_per_k, guide_temperature_c,
        bushing_cte_micro_per_k, bushing_temperature_c,
        frame_cte_micro_per_k, frame_temperature_c,
        reference_temperature_c=20.0,
        guide_support_pitch_mm=None, core_mount_length_mm=None,
        core_cte_micro_per_k=None, core_temperature_c=None,
        minimum_running_clearance_mm=0.0):
    """Evaluate hot running clearance, support-pitch mismatch and core axial drift.

    Each member expands freely from the common reference temperature.  The
    diametral clearance uses the bushing bore and guide outside diameter at
    their respective temperatures.  Pitch mismatch is the differential
    free expansion between the guide support pitch and frame over the same
    nominal pitch.  Core drift is relative axial growth of core and its mount.
    """
    d = _positive("Guide diameter", guide_diameter_mm)
    length = _positive("Guide length", guide_length_mm)
    cold_clearance = _positive("Cold diametral clearance", cold_diametral_clearance_mm, True)
    guide_cte = _positive("Guide CTE", guide_cte_micro_per_k, True)
    bush_cte = _positive("Bushing CTE", bushing_cte_micro_per_k, True)
    frame_cte = _positive("Frame CTE", frame_cte_micro_per_k, True)
    t_ref = _temperature("Reference temperature", reference_temperature_c)
    t_guide = _temperature("Guide temperature", guide_temperature_c)
    t_bush = _temperature("Bushing temperature", bushing_temperature_c)
    t_frame = _temperature("Frame temperature", frame_temperature_c)
    min_clearance = _positive("Minimum running clearance", minimum_running_clearance_mm, True)

    guide_d_growth = _expansion(d, guide_cte, t_guide, t_ref)
    bush_d_growth = _expansion(d + cold_clearance, bush_cte, t_bush, t_ref)
    hot_clearance = cold_clearance + bush_d_growth - guide_d_growth
    guide_axial_growth = _expansion(length, guide_cte, t_guide, t_ref)
    frame_axial_growth = _expansion(length, frame_cte, t_frame, t_ref)

    pitch_result = None
    if guide_support_pitch_mm is not None:
        pitch = _positive("Guide support pitch", guide_support_pitch_mm)
        guide_pitch_growth = _expansion(pitch, guide_cte, t_guide, t_ref)
        frame_pitch_growth = _expansion(pitch, frame_cte, t_frame, t_ref)
        pitch_result = {
            "nominal_pitch_mm": pitch,
            "guide_pitch_growth_mm": guide_pitch_growth,
            "frame_pitch_growth_mm": frame_pitch_growth,
            "differential_pitch_change_mm": guide_pitch_growth - frame_pitch_growth,
            "interpretation": "Free-expansion mismatch only; actual alignment depends on support stiffness and constraints."
        }

    core_result = None
    if core_mount_length_mm is not None or core_cte_micro_per_k is not None or core_temperature_c is not None:
        if core_mount_length_mm is None or core_cte_micro_per_k is None or core_temperature_c is None:
            raise ValueError("Core mount length, core CTE and core temperature must be supplied together.")
        core_length = _positive("Core mount length", core_mount_length_mm)
        core_cte = _positive("Core CTE", core_cte_micro_per_k, True)
        t_core = _temperature("Core temperature", core_temperature_c)
        core_growth = _expansion(core_length, core_cte, t_core, t_ref)
        mount_growth = _expansion(core_length, frame_cte, t_frame, t_ref)
        core_result = {
            "nominal_length_mm": core_length,
            "core_growth_mm": core_growth,
            "mount_growth_mm": mount_growth,
            "relative_axial_drift_mm": core_growth - mount_growth,
            "interpretation": "Relative free axial growth; datum location and restraint determine actual core position."
        }

    if hot_clearance < 0:
        clearance_status = "interference_predicted"
    elif hot_clearance < min_clearance:
        clearance_status = "below_minimum_running_clearance"
    else:
        clearance_status = "clearance_within_user_limit"

    return {
        "reference_temperature_c": t_ref,
        "temperatures_c": {"guide": t_guide, "bushing": t_bush, "frame": t_frame},
        "guide": {
            "nominal_diameter_mm": d,
            "nominal_length_mm": length,
            "diameter_growth_mm": guide_d_growth,
            "axial_growth_mm": guide_axial_growth
        },
        "bushing": {
            "nominal_bore_diameter_mm": d + cold_clearance,
            "bore_diameter_growth_mm": bush_d_growth
        },
        "clearance": {
            "cold_diametral_mm": cold_clearance,
            "hot_diametral_mm": hot_clearance,
            "change_mm": hot_clearance - cold_clearance,
            "minimum_running_mm": min_clearance,
            "status": clearance_status
        },
        "frame": {
            "axial_growth_over_guide_length_mm": frame_axial_growth,
            "guide_frame_axial_growth_difference_mm": guide_axial_growth - frame_axial_growth
        },
        "support_pitch": pitch_result,
        "core": core_result,
        "overall_status": (
            "thermal_interference_risk" if clearance_status == "interference_predicted"
            else "clearance_margin_not_met" if clearance_status == "below_minimum_running_clearance"
            else "analytical_screen_passed"
        ),
        "method": (
            "One-dimensional free thermal expansion using constant linear CTE values. "
            "Hot clearance = cold clearance + bushing-bore growth - guide-diameter growth."
        ),
        "limitations": (
            "Not thermoelastic FEA. Does not model temperature gradients within a part, "
            "contact pressure, elastic restraint, bending, buckling, transient heat transfer, "
            "lubricant viscosity, wear, polymer creep, fit tolerances, manufacturing variation, "
            "or nonlinear temperature-dependent material properties. Use certified material "
            "CTE data over the actual temperature range and verify the complete tolerance stack."
        )
    }


def create_slider_thermal_assessment_object(doc, guide_group, result):
    if doc is None or guide_group is None:
        raise ValueError("Document and slider guide layout are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderThermalAssessment")
    obj.Label = "Slider thermal expansion assessment"
    obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold Thermal Assessment")
    obj.GuideLayout = guide_group
    for name, value in (
        ("OverallStatus", result["overall_status"]),
        ("HotDiametralClearance", result["clearance"]["hot_diametral_mm"]),
        ("ClearanceStatus", result["clearance"]["status"]),
        ("GuideDiameterGrowth", result["guide"]["diameter_growth_mm"]),
        ("GuideAxialGrowth", result["guide"]["axial_growth_mm"]),
        ("AssessmentJSON", json.dumps(result, sort_keys=True)),
        ("AssessmentLimitations", result["limitations"]),
    ):
        obj.addProperty("App::PropertyString" if isinstance(value, str) else "App::PropertyFloat",
                        name, "WaxMold Thermal Assessment")
        setattr(obj, name, value)
    doc.recompute()
    return obj
