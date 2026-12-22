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
        yield_strength_mpa, ultimate_strength_mpa, safety_factor=1.5,
        plate_tension_force_n=0.0, plate_inplane_shear_force_n=0.0):
    """Check net-section tension, bearing and two-plane edge tear-out.

    Bolt result dictionaries require axial_tension_n and shear_resultant_n.
    Plate gross-yield and net-rupture demands use separately supplied external
    in-plane plate tension; bolt preload is deliberately excluded. Bearing and
    edge tear-out are checked bolt-by-bolt using each bolt's in-plane shear.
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
    raw_count = float(holes_on_critical_net_section)
    if not math.isfinite(raw_count) or not raw_count.is_integer():
        raise ValueError("Critical net-section hole count must be an integer.")
    count = int(raw_count)
    if count < 1:
        raise ValueError("At least one hole must cross the critical net section.")
    net_width = width - count * diameter
    if net_width <= 0.0:
        raise ValueError("Critical net width is zero or negative.")
    if fu < fy:
        raise ValueError("Plate ultimate strength must not be below yield strength.")
    if edge < diameter * 0.5:
        raise ValueError("Edge distance must be at least half the hole diameter.")
    if edge > width:
        raise ValueError("Hole-center edge distance cannot exceed the plate width.")
    clear_edge = edge - diameter * 0.5
    if clear_edge <= 0.0:
        raise ValueError("Clear edge ligament must be positive.")
    plate_tension = float(plate_tension_force_n)
    plate_shear = float(plate_inplane_shear_force_n)
    if (not math.isfinite(plate_tension) or plate_tension < 0.0 or
            not math.isfinite(plate_shear) or plate_shear < 0.0):
        raise ValueError("Plate tensile and in-plane shear loads must be finite and non-negative.")
    bolts = []
    for index, item in enumerate(bolt_results):
        tension = float(item["axial_tension_n"])
        shear = float(item["shear_resultant_n"])
        if not math.isfinite(tension) or not math.isfinite(shear) or tension < 0.0 or shear < 0.0:
            raise ValueError("Bolt {} loads must be finite and non-negative.".format(index + 1))
        bearing = shear / (thickness * diameter)
        tearout = shear / (2.0 * clear_edge * thickness)
        bearing_allowable = fy / factor
        tearout_allowable = 0.6 * fu / factor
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
    net_stress = plate_tension / (thickness * net_width)
    gross_stress = plate_tension / (thickness * width)
    net_yield_allowable = fy / factor
    net_rupture_allowable = fu / factor
    net_rupture_util = net_stress / net_rupture_allowable
    maximum_bearing = max((x["bearing_utilization"] for x in bolts), default=0.0)
    maximum_tearout = max((x["edge_tearout_utilization"] for x in bolts), default=0.0)
    checks = {
        "gross_section_yield": gross_stress <= fy / factor,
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
            "applied_plate_tension_force_n": plate_tension,
            "applied_plate_inplane_shear_force_n": plate_shear,
            "gross_section_stress_mpa": gross_stress,
            "net_section_stress_mpa": net_stress,
            "gross_section_yield_allowable_mpa": net_yield_allowable,
            "rupture_screen_allowable_mpa": net_rupture_allowable,
            "gross_section_yield_utilization": gross_stress / net_yield_allowable,
            "rupture_screen_utilization": net_rupture_util
        },
        "per_bolt": bolts,
        "maximum_bearing_utilization": maximum_bearing,
        "maximum_edge_tearout_utilization": maximum_tearout,
        "checks": checks,
        "overall_status": "PASS_SCREENING" if all(checks.values()) else "REVIEW_REQUIRED",
        "limitations": (
            "Preliminary limit-state screening only. Plate gross-yield and net-rupture "
            "checks use separately supplied external in-plane plate tension, not bolt preload. "
            "The critical net section, load path and minimum edge distance must be selected "
            "from actual geometry. Bearing and two-plane edge tear-out use bolt shear with "
            "uniform thickness and one conservative common edge-distance input. No code-specific "
            "resistance factors, post-slip redistribution, prying, local contact, hole clearance, "
            "countersinks, fatigue, weld interaction, plastic redistribution or material "
            "anisotropy are modeled. Use the applicable design standard and detailed FEA "
            "for final qualification."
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
    obj.NetSectionUtilization = max(result["net_section"]["gross_section_yield_utilization"],
                                    result["net_section"]["rupture_screen_utilization"])
    obj.addProperty("App::PropertyString", "AssessmentJSON", "WaxMold Plate Limit States")
    obj.AssessmentJSON = json.dumps(result, sort_keys=True)
    obj.addProperty("App::PropertyString", "AssessmentLimitations", "WaxMold Plate Limit States")
    obj.AssessmentLimitations = result["limitations"]
    doc.recompute()
    return obj


def assess_bolted_plate_complete_limit_states(
        bolt_results, plate_width_mm, plate_thickness_mm, hole_diameter_mm,
        holes_on_critical_net_section, edge_distance_mm,
        yield_strength_mpa, ultimate_strength_mpa,
        block_shear_gross_shear_area_mm2, block_shear_net_shear_area_mm2,
        block_shear_net_tension_area_mm2,
        bolt_tensile_stress_area_mm2, bolt_shear_area_mm2,
        bolt_yield_strength_mpa, bolt_ultimate_strength_mpa,
        washer_outer_diameter_mm, thread_shear_area_mm2,
        thread_material_ultimate_strength_mpa, safety_factor=1.5,
        plate_tension_force_n=0.0, plate_inplane_shear_force_n=0.0):
    """Extended screening including block shear, hole Kt and fastener limit states.

    Plate tension and shear are external in-plane loads, separate from bolt
    preload. Block-shear areas are user-supplied effective areas from the
    selected critical path. Bolt tensile/shear areas must reflect the actual
    thread location and shear plane. The result is not a design-code check.
    """
    base = assess_bolted_plate_limit_states(
        bolt_results, plate_width_mm, plate_thickness_mm, hole_diameter_mm,
        holes_on_critical_net_section, edge_distance_mm,
        yield_strength_mpa, ultimate_strength_mpa, safety_factor,
        plate_tension_force_n, plate_inplane_shear_force_n)
    agv = _positive(block_shear_gross_shear_area_mm2, "Block shear gross shear area")
    anv = _positive(block_shear_net_shear_area_mm2, "Block shear net shear area")
    ant = _positive(block_shear_net_tension_area_mm2, "Block shear net tension area")
    at = _positive(bolt_tensile_stress_area_mm2, "Bolt tensile stress area")
    av = _positive(bolt_shear_area_mm2, "Bolt shear area")
    bolt_fy = _positive(bolt_yield_strength_mpa, "Bolt yield strength")
    bolt_fu = _positive(bolt_ultimate_strength_mpa, "Bolt ultimate strength")
    if bolt_fu < bolt_fy:
        raise ValueError("Bolt ultimate strength must not be below bolt yield strength.")
    washer_d = _positive(washer_outer_diameter_mm, "Washer or head bearing diameter")
    thread_area = _positive(thread_shear_area_mm2, "Effective thread stripping shear area")
    thread_fu = _positive(thread_material_ultimate_strength_mpa, "Threaded member ultimate strength")
    hole_d = base["geometry"]["hole_diameter_mm"]
    if washer_d <= hole_d:
        raise ValueError("Washer/head bearing diameter must exceed the hole diameter.")
    washer_area = math.pi * 0.25 * (washer_d * washer_d - hole_d * hole_d)
    if washer_area <= 0.0:
        raise ValueError("Washer bearing area must be positive.")
    factor = base["material"]["safety_factor"]
    fy, fu = base["material"]["yield_strength_mpa"], base["material"]["ultimate_strength_mpa"]
    block_yield_capacity = 0.6 * fy * agv + fu * ant
    block_rupture_capacity = 0.6 * fu * anv + fu * ant
    if anv > agv:
        raise ValueError("Block-shear net shear area cannot exceed gross shear area.")
    block_capacity = min(block_yield_capacity, block_rupture_capacity) / factor
    block_demand = base["net_section"]["applied_plate_inplane_shear_force_n"]
    block_util = block_demand / block_capacity
    width, diameter = base["geometry"]["plate_width_mm"], base["geometry"]["hole_diameter_mm"]
    ratio = diameter / width
    if ratio >= 0.5:
        raise ValueError("Central-hole Kt approximation requires hole_diameter / plate_width < 0.5.")
    kt = 3.0 - 3.14 * ratio + 3.667 * ratio ** 2 - 1.527 * ratio ** 3
    gross = base["net_section"]["gross_section_stress_mpa"]
    local_elastic = kt * gross
    local_yield_util = local_elastic / (fy / factor)
    bolt_items = []
    max_bolt_interaction = 0.0
    max_bolt_rupture_utilization = 0.0
    max_bolt_shear_rupture_utilization = 0.0
    max_bolt_rupture_interaction = 0.0
    max_thread_strip_utilization = 0.0
    max_pullthrough_utilization = 0.0
    max_washer_bearing_utilization = 0.0
    for index, item in enumerate(bolt_results):
        tension = float(item["axial_tension_n"])
        shear = float(item["shear_resultant_n"])
        tensile_stress = tension / at
        shear_stress = shear / av
        tensile_allowable = bolt_fy / factor
        tensile_rupture_allowable = bolt_fu / factor
        shear_allowable = 0.6 * bolt_fy / factor
        shear_rupture_allowable = 0.6 * bolt_fu / factor
        shear_rupture_utilization = shear_stress / shear_rupture_allowable
        max_bolt_shear_rupture_utilization = max(
            max_bolt_shear_rupture_utilization, shear_rupture_utilization)
        rupture_utilization = tensile_stress / tensile_rupture_allowable
        max_bolt_rupture_utilization = max(max_bolt_rupture_utilization, rupture_utilization)
        thread_capacity = 0.6 * thread_fu * thread_area / factor
        thread_utilization = tension / thread_capacity
        pullthrough_capacity = 0.6 * fu * math.pi * washer_d * base["geometry"]["plate_thickness_mm"] / factor
        pullthrough_utilization = tension / pullthrough_capacity
        washer_stress = tension / washer_area
        washer_allowable = fy / factor
        washer_utilization = washer_stress / washer_allowable
        max_thread_strip_utilization = max(max_thread_strip_utilization, thread_utilization)
        max_pullthrough_utilization = max(max_pullthrough_utilization, pullthrough_utilization)
        max_washer_bearing_utilization = max(max_washer_bearing_utilization, washer_utilization)
        interaction = (tensile_stress / tensile_allowable) ** 2 + (shear_stress / shear_allowable) ** 2
        max_bolt_interaction = max(max_bolt_interaction, interaction)
        rupture_interaction = (tensile_stress / tensile_rupture_allowable) ** 2 + (shear_stress / shear_rupture_allowable) ** 2
        max_bolt_rupture_interaction = max(max_bolt_rupture_interaction, rupture_interaction)
        bolt_items.append({
            "bolt_index": item.get("bolt_index", index + 1),
            "tensile_force_n": tension, "shear_force_n": shear,
            "tensile_stress_mpa": tensile_stress,
            "shear_stress_mpa": shear_stress,
            "tensile_allowable_mpa": tensile_allowable,
            "tensile_rupture_allowable_mpa": tensile_rupture_allowable,
            "tensile_rupture_utilization": rupture_utilization,
            "shear_allowable_mpa": shear_allowable,
            "shear_rupture_allowable_mpa": shear_rupture_allowable,
            "shear_rupture_utilization": shear_rupture_utilization,
            "quadratic_interaction": interaction,
            "interaction_pass": interaction <= 1.0,
            "rupture_interaction": rupture_interaction,
            "thread_stripping_capacity_n": thread_capacity,
            "thread_stripping_utilization": thread_utilization,
            "pullthrough_capacity_n": pullthrough_capacity,
            "pullthrough_utilization": pullthrough_utilization,
            "washer_bearing_stress_mpa": washer_stress,
            "washer_bearing_utilization": washer_utilization
        })
    extended_checks = {
        "block_shear_screen": block_util <= 1.0,
        "finite_width_hole_elastic_yield_screen": local_yield_util <= 1.0,
        "bolt_tension_shear_interaction_screen": max_bolt_interaction <= 1.0,
        "bolt_tensile_rupture_screen": max_bolt_rupture_utilization <= 1.0,
        "bolt_shear_rupture_screen": max_bolt_shear_rupture_utilization <= 1.0,
        "bolt_tension_shear_rupture_interaction_screen": max_bolt_rupture_interaction <= 1.0,
        "thread_stripping_screen": max_thread_strip_utilization <= 1.0,
        "plate_pullthrough_screen": max_pullthrough_utilization <= 1.0,
        "washer_bearing_screen": max_washer_bearing_utilization <= 1.0
    }
    checks = dict(base["checks"])
    checks.update(extended_checks)
    base.update({
        "model": "Extended bolted plate and fastener limit-state screening",
        "block_shear": {
            "gross_shear_area_mm2": agv, "net_shear_area_mm2": anv,
            "net_tension_area_mm2": ant,
            "yield_expression_capacity_n": block_yield_capacity,
            "rupture_expression_capacity_n": block_rupture_capacity,
            "design_screen_capacity_n": block_capacity,
            "applied_plate_inplane_shear_force_n": block_demand,
            "utilization": block_util
        },
        "finite_width_hole_stress_concentration": {
            "hole_to_width_ratio": ratio, "elastic_stress_concentration_factor": kt,
            "gross_remote_stress_mpa": gross,
            "estimated_peak_elastic_stress_mpa": local_elastic,
            "yield_allowable_mpa": fy / factor,
            "yield_utilization": local_yield_util,
            "applicability": "Centered isolated circular hole in a finite-width plate under remote uniaxial tension; not for interacting hole arrays or arbitrary biaxial stress."
        },
        "bolt_material": {"tensile_stress_area_mm2": at, "shear_area_mm2": av,
                          "yield_strength_mpa": bolt_fy,
                          "ultimate_strength_mpa": bolt_fu},
        "bolt_strength": bolt_items,
        "maximum_bolt_tension_shear_interaction": max_bolt_interaction,
        "maximum_bolt_tensile_rupture_utilization": max_bolt_rupture_utilization,
        "maximum_bolt_shear_rupture_utilization": max_bolt_shear_rupture_utilization,
        "maximum_bolt_rupture_interaction": max_bolt_rupture_interaction,
        "maximum_thread_stripping_utilization": max_thread_strip_utilization,
        "maximum_plate_pullthrough_utilization": max_pullthrough_utilization,
        "maximum_washer_bearing_utilization": max_washer_bearing_utilization,
        "washer_geometry": {"outer_diameter_mm": washer_d, "bearing_area_mm2": washer_area},
        "thread_geometry": {"effective_stripping_shear_area_mm2": thread_area,
                            "thread_material_ultimate_strength_mpa": thread_fu},
        "checks": checks,
        "overall_status": "PASS_SCREENING" if all(checks.values()) else "REVIEW_REQUIRED",
        "limitations": base["limitations"] + (
            " Additional screens use user-entered block-shear path areas and simplified "
            "gross/net shear expressions with Ubs implicitly set to 1.0; verify the actual block path and applicable code "
            "equations. Hole Kt is a finite-width isolated-hole elastic approximation and "
            "does not represent interacting holes, edge holes, countersinks or plasticity. "
            "Bolt tension/shear interaction is a quadratic screening using user-entered "
            "effective areas and bolt yield strength; it is not a certified fastener "
            "interaction equation. Thread stripping is a simplified area-based screen. No fatigue "
            "spectrum, preload relaxation, thread-root stress concentration, bolt bending, prying, slip-critical "
            "friction, corrosion, temperature derating or code resistance factors are included."
        )
    })
    return base
