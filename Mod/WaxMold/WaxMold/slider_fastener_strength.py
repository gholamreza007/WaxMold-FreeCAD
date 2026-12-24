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


def assess_bolt_fatigue_miner(cycle_bins, fatigue_strength_ref_mpa,
                              reference_cycles, basquin_exponent,
                              ultimate_strength_mpa, design_factor=1.5,
                              endurance_limit_mpa=None):
    """Estimate variable-amplitude high-cycle fatigue using Goodman + Miner.

    Each cycle bin is {stress_range_mpa, mean_stress_mpa, count}. Stress
    quantities must already include the relevant local stress concentration
    and thread/root geometry effects; this function does not derive them.
    Basquin relation: Sa = Sref * (N/Nref)**(-1/m).
    """
    if not isinstance(cycle_bins, list) or not cycle_bins:
        raise ValueError("At least one stress-cycle bin is required.")
    sref = _finite_positive(fatigue_strength_ref_mpa, "Reference fatigue strength")
    nref = _finite_positive(reference_cycles, "Reference cycle count")
    exponent = _finite_positive(basquin_exponent, "Basquin exponent")
    ultimate = _finite_positive(ultimate_strength_mpa, "Ultimate tensile strength")
    factor = _finite_positive(design_factor, "Design factor")
    endurance = (None if endurance_limit_mpa is None else
                 _finite_nonnegative(endurance_limit_mpa, "Endurance limit"))
    results = []
    total_damage = 0.0
    for index, item in enumerate(cycle_bins, 1):
        if not isinstance(item, dict):
            raise ValueError("Each cycle bin must be a dictionary.")
        stress_range = _finite_nonnegative(item.get("stress_range_mpa"), "Stress range")
        mean = float(item.get("mean_stress_mpa", 0.0))
        count = _finite_nonnegative(item.get("count"), "Cycle count")
        if not math.isfinite(mean):
            raise ValueError("Mean stress must be finite.")
        amplitude = 0.5 * stress_range
        denominator = 1.0 - max(0.0, mean) / ultimate
        if denominator <= 0.0:
            raise ValueError("A cycle mean stress reaches or exceeds ultimate tensile strength.")
        goodman_amplitude = amplitude / denominator
        design_amplitude = goodman_amplitude * factor
        if endurance is not None and design_amplitude <= endurance:
            allowable_cycles = float("inf")
            damage = 0.0
            regime = "below-supplied-endurance-limit"
        elif goodman_amplitude <= 0.0:
            allowable_cycles = float("inf")
            damage = 0.0
            regime = "zero-alternating-stress"
        else:
            allowable_cycles = nref * (sref / design_amplitude) ** exponent
            damage = (0.0 if allowable_cycles == float("inf") else
                      count / allowable_cycles)
            regime = "basquin-finite-life"
        total_damage += damage
        results.append({
            "bin_index": index,
            "stress_range_mpa": stress_range,
            "mean_stress_mpa": mean,
            "alternating_stress_mpa": amplitude,
            "goodman_corrected_amplitude_mpa": goodman_amplitude,
            "design_amplitude_mpa": design_amplitude,
            "applied_cycles": count,
            "allowable_cycles": allowable_cycles,
            "miner_damage": damage,
            "regime": regime,
        })
    return {
        "status": "preliminary_pass" if total_damage <= 1.0 else "preliminary_fail",
        "method": "linear Miner damage with tensile-mean Goodman correction and Basquin S-N curve",
        "total_miner_damage": total_damage,
        "damage_margin": 1.0 - total_damage,
        "cycle_bin_count": len(results),
        "design_factor": factor,
        "material_fatigue_inputs": {
            "reference_fatigue_strength_mpa": sref,
            "reference_cycles": nref,
            "basquin_exponent": exponent,
            "ultimate_strength_mpa": ultimate,
            "endurance_limit_mpa": endurance,
        },
        "cycle_results": results,
        "limitations": (
            "Preliminary fatigue screening only. Cycle bins must be derived from a valid local stress history; "
            "no rainflow counting, transient FEA, notch/thread-root stress concentration, bolt bending, "
            "fretting, corrosion fatigue, preload relaxation, mean-stress relaxation, multiaxial critical-plane "
            "assessment, variable-amplitude sequence effects, temperature correction, or validated material "
            "S-N scatter is included. Miner damage and Goodman correction are empirical approximations; "
            "use test data and the governing fastener fatigue design standard for final design."
        ),
    }


def create_slider_fastener_fatigue_object(doc, source_obj, result):
    """Persist a fatigue screening result and retain its fastener-strength source."""
    import json
    if doc is None or source_obj is None:
        raise ValueError("Document and source fastener assessment are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldFastenerFatigueAssessment")
    obj.Label = "Slider fastener fatigue assessment"
    obj.addProperty("App::PropertyLink", "FastenerStrengthAssessment", "WaxMold Fastener Fatigue")
    obj.FastenerStrengthAssessment = source_obj
    for name, typ, value in (
            ("OverallStatus", "App::PropertyString", result["status"]),
            ("TotalMinerDamage", "App::PropertyFloat", result["total_miner_damage"]),
            ("CycleBinCount", "App::PropertyInteger", result["cycle_bin_count"]),
            ("AssessmentJSON", "App::PropertyString", json.dumps(result, sort_keys=True)),
            ("AssessmentLimitations", "App::PropertyString", result["limitations"])):
        obj.addProperty(typ, name, "WaxMold Fastener Fatigue")
        setattr(obj, name, value)
    doc.recompute()
    return obj
