"""Preliminary bolted-plate net-section, bearing and edge tear-out checks.

This is a transparent limit-state screening calculator, not a code-compliance
module or a substitute for detailed contact/FEA analysis.
"""
import json
import math


def _positive(value, name):
    value = float(value)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("{} must be finite and positive.".format(name))
    return value


def assess_bolted_plate_limit_states(
        bolt_results, plate_width_mm, plate_thickness_mm, hole_diameter_mm,
        holes_on_critical_net_section, edge_distance_mm,
        yield_strength_mpa, ultimate_strength_mpa, safety_factor=1.5):
    """Check net-section tension, bearing and two-plane edge tear-out.

    Bolt result dictionaries require axial_tension_n and shear_resultant_n.
    Net-section demand is the sum of all supplied axial bolt tensions divided
    by the user-defined critical net width. Bearing and tear-out are checked
    bolt-by-bolt using in-plane shear only.
    """
    if not bolt_results:
        raise ValueError("At least one bolt result is required.")
    width = _positive(plate_width_mm, "Plate width")
    thickness = _positive(plate_thickness_mm, "Plate thickness")
    diameter = _positive(hole_diameter_mm, "Hole diameter")
    edge = _positive(edge_distance_mm, "Edge distance")
    fy = _positive(yield_strength_mpa, "Plate yield strength")
    fu = _positive(ultimate_strength_mpa, "Plate ultimate strength")
    factor = _positive(safety_factor, "Safety factor")
    count = int(holes_on_critical_net_section)
    if count < 1:
        raise ValueError("At least one hole must cross the critical net section.")
    net_width = width - count * diameter
    if net_width <= 0.0:
        raise ValueError("Critical net width is zero or negative.")
    if edge < diameter * 0.5:
        raise ValueError("Edge distance must be at least half the hole diameter.")
    clear_edge = edge - diameter * 0.5
    if clear_edge <= 0.0:
        raise ValueError("Clear edge ligament must be positive.")
    bolts = []
    total_tension = 0.0
    for index, item in enumerate(bolt_results):
        tension = float(item["axial_tension_n"])
        shear = float(item["shear_resultant_n"])
        if not math.isfinite(tension) or not math.isfinite(shear) or tension < 0.0 or shear < 0.0:
            raise ValueError("Bolt {} loads must be finite and non-negative.".format(index + 1))
        total_tension += tension
        bearing = shear / (thickness * diameter)
        tearout = shear / (2.0 * clear_edge * thickness)
        bearing_allowable = fy / factor
        tearout_allowable = min(fy, 0.6 * fu) / factor
        bolts.append({
            "bolt_index": item.get("bolt_index", index + 1),
            "shear_demand_n": shear,
            "bearing_stress_mpa": bearing,
            "bearing_allowable_mpa": bearing_allowable,
            "bearing_utilization": bearing / bearing_allowable,
            "edge_tearout_stress_mpa": tearout,
            "edge_tearout_allowable_mpa": tearout_allowable,
            "edge_tearout_utilization": tearout / tearout_allowable
        })
    net_stress = total_tension / (thickness * net_width)
    gross_stress = total_tension / (thickness * width)
    net_yield_allowable = fy / factor
    net_rupture_allowable = fu / factor
    net_yield_util = net_stress / net_yield_allowable
    net_rupture_util = net_stress / net_rupture_allowable
    maximum_bearing = max((x["bearing_utilization"] for x in bolts), default=0.0)
    maximum_tearout = max((x["edge_tearout_utilization"] for x in bolts), default=0.0)
    checks = {
        "net_section_yield": net_yield_util <= 1.0,
        "net_section_rupture_screen": net_rupture_util <= 1.0,
        "bearing_yield_screen": maximum_bearing <= 1.0,
        "edge_tearout_screen": maximum_tearout <= 1.0
    }
    return {
        "model": "Bolted plate net-section, bearing and edge tear-out screening",
        "geometry": {"plate_width_mm": width, "plate_thickness_mm": thickness,
                     "hole_diameter_mm": diameter,
                     "holes_on_critical_net_section": count,
                     "critical_net_width_mm": net_width,
                     "edge_distance_center_to_free_edge_mm": edge,
                     "clear_edge_ligament_mm": clear_edge},
        "material": {"yield_strength_mpa": fy, "ultimate_strength_mpa": fu,
                     "safety_factor": factor},
        "net_section": {
            "total_axial_tension_n": total_tension,
            "gross_section_stress_mpa": gross_stress,
            "net_section_stress_mpa": net_stress,
            "yield_allowable_mpa": net_yield_allowable,
            "rupture_screen_allowable_mpa": net_rupture_allowable,
            "yield_utilization": net_yield_util,
            "rupture_screen_utilization": net_rupture_util
        },
        "per_bolt": bolts,
        "maximum_bearing_utilization": maximum_bearing,
        "maximum_edge_tearout_utilization": maximum_tearout,
        "checks": checks,
        "overall_status": "PASS_SCREENING" if all(checks.values()) else "REVIEW_REQUIRED",
        "limitations": (
            "Preliminary limit-state screening only. Net-section tension uses the sum of "
            "the supplied bolt axial tensions and a user-defined straight critical section; "
            "the actual load path and block-shear path must be established from the geometry. "
            "Bearing and two-plane edge tear-out use in-plane bolt shear only and uniform "
            "thickness/edge-distance assumptions. No code-specific resistance factors, "
            "eccentric bolt-group redistribution after slip, prying, local contact, hole "
            "clearance, countersinks, fatigue, welds, block shear, tension-shear interaction, "
            "plastic redistribution or material anisotropy are modeled. Use the applicable "
            "design standard and detailed FEA for final qualification."
        )
    }


def create_plate_limit_state_assessment_object(doc, source_assessment, result):
    if doc is None or source_assessment is None:
        raise ValueError("Document and source combined-joint assessment are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldPlateLimitStateAssessment")
    obj.Label = "Bolted plate limit-state screening"
    obj.addProperty("App::PropertyLink", "SourceAssessment", "WaxMold Plate Limit States")
    obj.SourceAssessment = source_assessment
    obj.addProperty("App::PropertyString", "OverallStatus", "WaxMold Plate Limit States")
    obj.OverallStatus = result["overall_status"]
    obj.addProperty("App::PropertyFloat", "MaximumBearingUtilization", "WaxMold Plate Limit States")
    obj.MaximumBearingUtilization = result["maximum_bearing_utilization"]
    obj.addProperty("App::PropertyFloat", "MaximumEdgeTearoutUtilization", "WaxMold Plate Limit States")
    obj.MaximumEdgeTearoutUtilization = result["maximum_edge_tearout_utilization"]
    obj.addProperty("App::PropertyFloat", "NetSectionUtilization", "WaxMold Plate Limit States")
    obj.NetSectionUtilization = max(result["net_section"]["yield_utilization"],
                                    result["net_section"]["rupture_screen_utilization"])
    obj.addProperty("App::PropertyString", "AssessmentJSON", "WaxMold Plate Limit States")
    obj.AssessmentJSON = json.dumps(result, sort_keys=True)
    obj.addProperty("App::PropertyString", "AssessmentLimitations", "WaxMold Plate Limit States")
    obj.AssessmentLimitations = result["limitations"]
    doc.recompute()
    return obj
