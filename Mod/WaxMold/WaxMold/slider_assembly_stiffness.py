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

    Ab = math.pi * (do**2 - (do - 2.0 * Lb * 0.0)**2) / 4.0
    # Annular projected compression area requires an inner diameter. A conservative
    # full outer-diameter cylinder is not appropriate; use the supplied bearing
    # diameter as an equivalent area only for this scalar compliance estimate.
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
