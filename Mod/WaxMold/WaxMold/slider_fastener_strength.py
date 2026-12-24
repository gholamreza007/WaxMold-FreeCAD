"""Strength screening for individual bolts from an elastic bolt-group solution.

Consumes reactions from slider_bolt_group.analyze_elastic_bolt_group. User supplies
the actual fastener tensile-stress area and shear-plane area; no nominal-diameter
area substitution or implicit thread-series assumption is made.
"""
import math


def _finite_nonnegative(value, name):
    number = float(value)
    if not math.isfinite(number) or number < 0.0:
        raise ValueError("{} must be finite and non-negative.".format(name))
    return number


def _finite_positive(value, name):
    number = float(value)
    if not math.isfinite(number) or number <= 0.0:
        raise ValueError("{} must be finite and positive.".format(name))
    return number


def assess_elastic_bolt_group_strength(
        bolt_group_result, tensile_stress_area_mm2, shear_plane_area_mm2,
        proof_strength_mpa, yield_strength_mpa=None, preload_each_n=0.0,
        design_factor=1.5):
    """Check per-bolt tensile proof and combined von-Mises stress.

    Axial spring reaction is interpreted as positive in tension. Preload is
    added to tensile reaction; compressive reaction is not credited as reducing
    preload. The two in-plane shear reactions are combined vectorially.
    Stress = sqrt(sigma_t**2 + 3*tau**2), with user-supplied effective areas.
    """
    if not isinstance(bolt_group_result, dict):
        raise ValueError("A bolt-group result dictionary is required.")
    reactions = bolt_group_result.get("bolt_reactions")
    if not isinstance(reactions, list) or not reactions:
        raise ValueError("Bolt-group result must contain non-empty bolt_reactions.")
    tensile_area = _finite_positive(tensile_stress_area_mm2, "Tensile stress area")
    shear_area = _finite_positive(shear_plane_area_mm2, "Shear-plane area")
    proof = _finite_positive(proof_strength_mpa, "Proof strength")
    yield_strength = (None if yield_strength_mpa is None else
                      _finite_positive(yield_strength_mpa, "Yield strength"))
    preload = _finite_nonnegative(preload_each_n, "Bolt preload")
    factor = _finite_positive(design_factor, "Design factor")
    records = []
    for index, item in enumerate(reactions, 1):
        if not isinstance(item, dict):
            raise ValueError("Each bolt reaction must be a dictionary.")
        axial = float(item.get("axial_n", 0.0))
        shear_u = float(item.get("shear_u_n", 0.0))
        shear_v = float(item.get("shear_v_n", 0.0))
        if not all(math.isfinite(value) for value in (axial, shear_u, shear_v)):
            raise ValueError("Bolt reactions must be finite.")
        tensile_force = preload + max(0.0, axial)
        shear_force = math.hypot(shear_u, shear_v)
        tensile_stress = tensile_force / tensile_area
        shear_stress = shear_force / shear_area
        equivalent = math.sqrt(tensile_stress ** 2 + 3.0 * shear_stress ** 2)
        proof_utilization = tensile_force / (proof * tensile_area / factor)
        equivalent_proof_utilization = equivalent / (proof / factor)
        yield_utilization = (None if yield_strength is None else
                            equivalent / (yield_strength / factor))
        records.append({
            "bolt_index": int(item.get("bolt_index", index)),
            "axial_reaction_n": axial,
            "preload_n": preload,
            "design_tensile_force_n": tensile_force,
            "shear_resultant_n": shear_force,
            "tensile_stress_mpa": tensile_stress,
            "shear_stress_mpa": shear_stress,
            "von_mises_equivalent_stress_mpa": equivalent,
            "proof_load_utilization": proof_utilization,
            "combined_proof_strength_utilization": equivalent_proof_utilization,
            "yield_strength_utilization": yield_utilization,
            "proof_check": "pass" if max(proof_utilization, equivalent_proof_utilization) <= 1.0 else "fail",
            "yield_check": ("not_assessed" if yield_utilization is None else
                            "pass" if yield_utilization <= 1.0 else "fail"),
        })
    max_proof = max(max(row["proof_load_utilization"],
                        row["combined_proof_strength_utilization"]) for row in records)
    max_yield = (None if yield_strength is None else
                 max(row["yield_strength_utilization"] for row in records))
    proof_pass = max_proof <= 1.0
    yield_pass = max_yield is None or max_yield <= 1.0
    return {
        "status": "preliminary_pass" if proof_pass and yield_pass else "preliminary_fail",
        "bolt_count": len(records),
        "areas_mm2": {"tensile_stress_area": tensile_area,
                      "shear_plane_area": shear_area},
        "material_strength_mpa": {"proof": proof, "yield": yield_strength},
        "preload_each_n": preload,
        "design_factor": factor,
        "maximum_proof_utilization": max_proof,
        "maximum_yield_utilization": max_yield,
        "bolt_results": records,
        "assumptions": [
            "Elastic bolt-group spring reactions are used as the external load distribution.",
            "All bolts use the same supplied preload and effective tensile/shear areas.",
            "Only positive axial reaction adds to preload; compression is not credited.",
            "Combined stress uses von Mises with the supplied shear-plane area.",
        ],
        "limitations": (
            "Preliminary fastener strength screening only. No joint separation/contact re-solve, "
            "prying, preload scatter or loss, thread stripping, bearing, fatigue, bolt bending, "
            "eccentric grip, corrosion, temperature derating, installation torque, or code-specific "
            "interaction equation is included. Verify the selected fastener standard, grip stack, "
            "thread engagement, shear-plane location, supplier proof data and governing design code."
        ),
    }


def create_slider_fastener_strength_object(doc, source_obj, result):
    """Persist the per-fastener strength screening linked to its bolt-group source."""
    import json
    if doc is None or source_obj is None:
        raise ValueError("Document and source bolt-group assessment are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldFastenerStrengthAssessment")
    obj.Label = "Slider fastener strength assessment"
    obj.addProperty("App::PropertyLink", "BoltGroupAssessment", "WaxMold Fastener Strength")
    obj.BoltGroupAssessment = source_obj
    for name, typ, value in (
            ("OverallStatus", "App::PropertyString", result["status"]),
            ("BoltCount", "App::PropertyInteger", result["bolt_count"]),
            ("MaximumProofUtilization", "App::PropertyFloat", result["maximum_proof_utilization"]),
            ("AssessmentJSON", "App::PropertyString", json.dumps(result, sort_keys=True)),
            ("AssessmentLimitations", "App::PropertyString", result["limitations"])):
        obj.addProperty(typ, name, "WaxMold Fastener Strength")
        setattr(obj, name, value)
    doc.recompute()
    return obj
