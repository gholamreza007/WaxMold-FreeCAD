"""Bolt fatigue history processing with explicit local concentration factors.

This module converts an ordered per-bolt force history to a scalar von-Mises
stress history, performs ASTM-style rainflow cycle counting, then delegates
life screening to the Goodman/Basquin/Miner implementation. The scalar
equivalent-stress reduction is a screening approximation, not critical-plane
multiaxial fatigue analysis.
"""
import math

from .slider_fastener_strength import assess_bolt_fatigue_miner


def _positive(value, name):
    value = float(value)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("{} must be finite and positive.".format(name))
    return value


def _nonnegative(value, name):
    value = float(value)
    if not math.isfinite(value) or value < 0.0:
        raise ValueError("{} must be finite and non-negative.".format(name))
    return value


def _turning_points(values):
    """Return endpoints and slope-reversal points, removing flat repeats."""
    if len(values) < 2:
        raise ValueError("At least two history samples are required.")
    compact = []
    for value in values:
        if not math.isfinite(value):
            raise ValueError("Stress history must contain only finite values.")
        if not compact or value != compact[-1]:
            compact.append(value)
    if len(compact) < 2:
        return compact
    points = [compact[0]]
    for index in range(1, len(compact) - 1):
        before = compact[index] - compact[index - 1]
        after = compact[index + 1] - compact[index]
        if before * after < 0.0:
            points.append(compact[index])
    points.append(compact[-1])
    return points


def rainflow_count(stress_history_mpa):
    """Count scalar stress cycles using a four-point rainflow stack.

    Returns full cycles with count 1.0 and residual half cycles with count
    0.5. Range and mean are reported for each counted cycle; no bin merging
    is performed, preserving the counted cycle data exactly.
    """
    values = [float(value) for value in stress_history_mpa]
    points = _turning_points(values)
    stack = []
    cycles = []
    for point in points:
        stack.append(point)
        while len(stack) >= 3:
            older = abs(stack[-2] - stack[-3])
            newer = abs(stack[-1] - stack[-2])
            if newer < older:
                break
            if len(stack) == 3:
                low, high = stack[0], stack[1]
                cycles.append({"stress_range_mpa": abs(high-low),
                               "mean_stress_mpa": 0.5*(high+low), "count": 0.5})
                stack.pop(0)
            else:
                low, high = stack[-3], stack[-2]
                cycles.append({"stress_range_mpa": abs(high-low),
                               "mean_stress_mpa": 0.5*(high+low), "count": 1.0})
                del stack[-3:-1]
    for index in range(len(stack)-1):
        low, high = stack[index], stack[index+1]
        cycles.append({"stress_range_mpa": abs(high-low),
                       "mean_stress_mpa": 0.5*(high+low), "count": 0.5})
    return cycles


def assess_bolt_fatigue_history(samples, bolt_index, tensile_stress_area_mm2,
                                shear_plane_area_mm2, preload_n,
                                axial_fatigue_factor, shear_fatigue_factor,
                                fatigue_strength_ref_mpa, reference_cycles,
                                basquin_exponent, ultimate_strength_mpa,
                                design_factor=1.5, endurance_limit_mpa=None):
    """Build and assess one bolt fatigue history from ordered force samples.

    Each sample is a dict containing bolt_index, axial_force_n, shear_u_n and
    shear_v_n. Factors are user-supplied fatigue stress concentration factors
    (Kf axial and Kfs shear); they must come from validated thread/geometry
    data or an accepted design method, never from these defaults.
    """
    if not isinstance(samples, list) or len(samples) < 2:
        raise ValueError("At least two ordered force-history samples are required.")
    index = int(bolt_index)
    tensile_area = _positive(tensile_stress_area_mm2, "Tensile stress area")
    shear_area = _positive(shear_plane_area_mm2, "Shear-plane area")
    preload = _nonnegative(preload_n, "Installed preload")
    kf = _positive(axial_fatigue_factor, "Axial fatigue concentration factor")
    kfs = _positive(shear_fatigue_factor, "Shear fatigue concentration factor")
    stress_history = []
    for sample_number, sample in enumerate(samples, 1):
        if not isinstance(sample, dict) or int(sample.get("bolt_index", -1)) != index:
            raise ValueError("Sample {} does not match requested bolt index {}.".format(sample_number, index))
        axial = float(sample.get("axial_force_n"))
        shear_u = float(sample.get("shear_u_n"))
        shear_v = float(sample.get("shear_v_n"))
        sample_preload = _nonnegative(
            sample.get("preload_n", preload), "Sample installed preload")
        if not all(math.isfinite(v) for v in (axial, shear_u, shear_v)):
            raise ValueError("Force history contains non-finite values.")
        tensile = max(0.0, sample_preload + axial)
        shear = math.hypot(shear_u, shear_v)
        sigma = kf * tensile / tensile_area
        tau = kfs * shear / shear_area
        stress_history.append(math.sqrt(sigma*sigma + 3.0*tau*tau))
    cycles = rainflow_count(stress_history)
    if not cycles:
        raise ValueError("Force history contains no countable stress cycles.")
    fatigue = assess_bolt_fatigue_miner(
        cycles, fatigue_strength_ref_mpa, reference_cycles, basquin_exponent,
        ultimate_strength_mpa, design_factor, endurance_limit_mpa)
    return {
        "status": fatigue["status"],
        "bolt_index": index,
        "method": "force history -> scalar local von-Mises stress -> rainflow -> Goodman/Basquin/Miner",
        "stress_history_mpa": stress_history,
        "rainflow_cycles": cycles,
        "fatigue_assessment": fatigue,
        "inputs": {"tensile_stress_area_mm2": tensile_area,
                   "shear_plane_area_mm2": shear_area, "preload_n": preload,
                   "axial_fatigue_factor_Kf": kf, "shear_fatigue_factor_Kfs": kfs},
        "limitations": (
            "Screening only. The signed axial preload-clamp approximation and scalar von-Mises history "
            "discard stress tensor direction/phase and cannot replace critical-plane multiaxial fatigue. "
            "Rainflow is applied to the resulting scalar series; sample order and sampling must capture "
            "all relevant peaks. No transient FEA, thread-root notch solution, local contact, bolt bending, "
            "fretting, corrosion, thermal gradients, preload relaxation, sequence/environment effects, "
            "or material scatter is modeled. Kf/Kfs and S-N inputs must be validated for the actual fastener."
        ),
    }

def create_slider_fastener_fatigue_history_object(doc, source_obj, result):
    """Persist a history-derived fatigue report linked to its strength assessment."""
    import json
    if doc is None or source_obj is None:
        raise ValueError("Document and source fastener assessment are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldFastenerFatigueHistory")
    obj.Label = "Slider fastener rainflow fatigue history"
    obj.addProperty("App::PropertyLink", "FastenerStrengthAssessment", "WaxMold Fastener Fatigue")
    obj.FastenerStrengthAssessment = source_obj
    for name, typ, value in (
            ("OverallStatus", "App::PropertyString", result["status"]),
            ("BoltIndex", "App::PropertyInteger", result["bolt_index"]),
            ("CycleCount", "App::PropertyInteger", len(result["rainflow_cycles"])),
            ("TotalMinerDamage", "App::PropertyFloat", result["fatigue_assessment"]["total_miner_damage"]),
            ("AssessmentJSON", "App::PropertyString", json.dumps(result, sort_keys=True)),
            ("AssessmentLimitations", "App::PropertyString", result["limitations"])):
        obj.addProperty(typ, name, "WaxMold Fastener Fatigue")
        setattr(obj, name, value)
    doc.recompute()
    return obj
