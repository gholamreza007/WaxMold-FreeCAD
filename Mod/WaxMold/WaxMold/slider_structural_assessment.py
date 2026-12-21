"""Preliminary analytical checks for slider guides and mounting fasteners.

SI units are used internally. The guide-rod model is a simply supported beam
with a central point load; real support geometry and load distribution must
be verified before design release.
"""
import math
import json


def _positive(value, name, allow_zero=False):
    number = float(value)
    if not math.isfinite(number) or (number < 0.0 if allow_zero else number <= 0.0):
        raise ValueError("{} must be finite and {}.".format(
            name, "non-negative" if allow_zero else "positive"))
    return number


def assess_slider_guide_structure(
        transverse_load_n, axial_load_n, support_span_mm,
        guide_diameter_mm, elastic_modulus_gpa, yield_strength_mpa,
        bushing_length_mm, bushings_per_rod=2, guide_rod_count=2,
        bolt_diameter_mm=5.0, bolt_count=4, bolt_yield_strength_mpa=None,
        design_factor=2.0, deflection_limit_mm=None):
    """Estimate rod bending/deflection, bushing projected pressure and bolt stress."""
    transverse = _positive(transverse_load_n, "Transverse load", True)
    axial = _positive(axial_load_n, "Axial load", True)
    span = _positive(support_span_mm, "Guide support span") / 1000.0
    diameter = _positive(guide_diameter_mm, "Guide diameter") / 1000.0
    modulus = _positive(elastic_modulus_gpa, "Elastic modulus") * 1e9
    yield_strength = _positive(yield_strength_mpa, "Guide yield strength") * 1e6
    bushing_length = _positive(bushing_length_mm, "Bushing length") / 1000.0
    bushings = int(bushings_per_rod)
    rods = int(guide_rod_count)
    bolts = int(bolt_count)
    if bushings < 1 or rods < 1 or bolts < 1:
        raise ValueError("Rod, bushing and bolt counts must be positive integers.")
    bolt_diameter = _positive(bolt_diameter_mm, "Bolt diameter") / 1000.0
    bolt_yield = _positive(
        yield_strength_mpa if bolt_yield_strength_mpa is None
        else bolt_yield_strength_mpa, "Bolt yield strength") * 1e6
    factor = _positive(design_factor, "Design factor")
    limit = None if deflection_limit_mm is None else _positive(
        deflection_limit_mm, "Deflection limit")

    load_per_rod = transverse / rods
    second_moment = math.pi * diameter**4 / 64.0
    section_modulus = math.pi * diameter**3 / 32.0
    max_moment = load_per_rod * span / 4.0
    bending_stress = max_moment / section_modulus
    deflection = load_per_rod * span**3 / (48.0 * modulus * second_moment)
    allowable_guide = yield_strength / factor
    guide_utilization = bending_stress / allowable_guide if allowable_guide else math.inf

    bearing_pressure = transverse / (
        rods * bushings * (diameter * bushing_length))
    bolt_area = math.pi * bolt_diameter**2 / 4.0
    tension_per_bolt = axial / bolts
    shear_per_bolt = transverse / bolts
    bolt_tension_stress = tension_per_bolt / bolt_area
    bolt_shear_stress = shear_per_bolt / bolt_area
    bolt_von_mises = math.sqrt(
        bolt_tension_stress**2 + 3.0 * bolt_shear_stress**2)
    allowable_bolt = bolt_yield / factor
    bolt_utilization = bolt_von_mises / allowable_bolt

    guide_pass = guide_utilization <= 1.0
    bolt_pass = bolt_utilization <= 1.0
    deflection_pass = True if limit is None else deflection * 1000.0 <= limit
    return {
        "loads": {
            "transverse_load_n": transverse,
            "axial_load_n": axial,
            "load_per_guide_rod_n": load_per_rod,
            "support_span_mm": span * 1000.0,
        },
        "guide_rods": {
            "count": rods,
            "diameter_mm": diameter * 1000.0,
            "maximum_bending_moment_nm": max_moment,
            "maximum_bending_stress_mpa": bending_stress / 1e6,
            "maximum_midspan_deflection_mm": deflection * 1000.0,
            "elastic_modulus_gpa": modulus / 1e9,
            "yield_strength_mpa": yield_strength / 1e6,
            "allowable_stress_mpa": allowable_guide / 1e6,
            "utilization": guide_utilization,
            "preliminary_strength_check": "pass" if guide_pass else "fail",
            "deflection_check": "not_specified" if limit is None else (
                "pass" if deflection_pass else "fail"),
        },
        "bushings": {
            "count_per_rod": bushings,
            "length_mm": bushing_length * 1000.0,
            "projected_bearing_pressure_mpa": bearing_pressure / 1e6,
            "note": "Compare with the selected bushing material's temperature-, lubrication- and duty-specific allowable pressure."
        },
        "fasteners": {
            "count": bolts,
            "diameter_mm": bolt_diameter * 1000.0,
            "tensile_load_per_bolt_n": tension_per_bolt,
            "shear_load_per_bolt_n": shear_per_bolt,
            "tensile_stress_mpa": bolt_tension_stress / 1e6,
            "shear_stress_mpa": bolt_shear_stress / 1e6,
            "von_mises_stress_mpa": bolt_von_mises / 1e6,
            "allowable_stress_mpa": allowable_bolt / 1e6,
            "utilization": bolt_utilization,
            "preliminary_strength_check": "pass" if bolt_pass else "fail",
            "note": "Equal load sharing assumed; thread-root area, preload, prying, fatigue and joint slip are not included."
        },
        "overall_status": "preliminary_pass" if (
            guide_pass and bolt_pass and deflection_pass) else "preliminary_fail",
        "design_factor": factor,
        "assumptions": [
            "Each guide rod is a simply supported beam with a central point load.",
            "Transverse load is shared equally among guide rods.",
            "Bushing projected area is diameter multiplied by bearing length.",
            "Fastener axial and transverse loads are shared equally.",
            "Linear elastic, room-temperature material properties are assumed."
        ],
        "limitations": (
            "Preliminary screening only. No verification of actual support fixity, "
            "distributed/contact loads, local stress concentrations, plate bending, "
            "guide alignment, bearing edge loading, buckling, fatigue, thermal gradients, "
            "wear, lubrication, fastener preload, thread engagement, joint separation, "
            "or dynamic impact. Not a substitute for FEA and engineering review."
        ),
    }


def create_slider_structural_assessment_object(
        doc, guide_group, carriage_obj, result):
    """Persist an analytical assessment linked to the guide and carriage objects."""
    if doc is None or guide_group is None:
        raise ValueError("Document and slider guide layout are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderStructuralAssessment")
    obj.Label = "Slider structural assessment"
    for name, property_type, value in (
        ("GuideLayout", "App::PropertyLink", guide_group),
        ("CarriagePlate", "App::PropertyLink", carriage_obj),
        ("OverallStatus", "App::PropertyString", result["overall_status"]),
        ("GuideRodBendingStress", "App::PropertyFloat", result["guide_rods"]["maximum_bending_stress_mpa"]),
        ("GuideRodDeflection", "App::PropertyLength", result["guide_rods"]["maximum_midspan_deflection_mm"]),
        ("BushingBearingPressure", "App::PropertyFloat", result["bushings"]["projected_bearing_pressure_mpa"]),
        ("BoltVonMisesStress", "App::PropertyFloat", result["fasteners"]["von_mises_stress_mpa"]),
        ("AssessmentJSON", "App::PropertyString", json.dumps(result, sort_keys=True)),
        ("AssessmentLimitations", "App::PropertyString", result["limitations"]),
    ):
        obj.addProperty(property_type, name, "WaxMold Structural Assessment")
        setattr(obj, name, value)
    doc.recompute()
    return obj
