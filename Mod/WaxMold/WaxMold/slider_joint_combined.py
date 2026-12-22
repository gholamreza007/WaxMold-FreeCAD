"""Combined screening report for flexible axial contact and elastic bolt shear.

The axial plate/contact and rigid-plate bolt shear solvers remain deliberately
decoupled. The applied wrench is transformed into a plate-local frame; its
normal force and in-plane overturning moments are represented by an equivalent
shift of the finite pressure patch. In-plane force and the complete wrench are
also passed to the elastic six-DOF bolt-group model. This is not a monolithic
3D contact/friction FEA solver.
"""
import json
import math

from .slider_flexible_joint import analyze_flexible_preloaded_joint
from .slider_bolt_group import analyze_elastic_bolt_group


def _dot(a, b):
    return sum(float(a[i]) * float(b[i]) for i in range(3))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1],
            a[2]*b[0]-a[0]*b[2],
            a[0]*b[1]-a[1]*b[0])


def _unit(value, name):
    if len(value) != 3:
        raise ValueError("{} must have three components.".format(name))
    vector = tuple(float(x) for x in value)
    if not all(math.isfinite(x) for x in vector):
        raise ValueError("{} must be finite.".format(name))
    length = math.sqrt(_dot(vector, vector))
    if length <= 1e-12:
        raise ValueError("{} must be non-zero.".format(name))
    return tuple(x/length for x in vector)


def analyze_combined_slider_joint(
        length_x_mm, length_y_mm, thickness_mm, elastic_modulus_gpa,
        poisson_ratio, patch_width_x_mm, patch_width_y_mm,
        bolt_positions_local_mm, bolt_positions_world_mm, plate_normal,
        force_n, moment_n_m, preload_each_n, bolt_axial_stiffness_n_mm,
        member_stiffness_each_n_mm, bolt_shear_stiffness_n_mm,
        patch_center_x_mm=None, patch_center_y_mm=None,
        series_terms_x=12, series_terms_y=12, evaluation_grid=31,
        reference_point_mm=(0.0, 0.0, 0.0)):
    """Combine axial flexible contact and in-plane elastic bolt-group screening.

    Local bolt coordinates are measured from the lower-left corner of the
    effective rectangular plate. World coordinates are absolute mm. Force is
    N and moment is N*m about reference_point_mm.
    """
    normal = _unit(plate_normal, "Plate normal")
    force = tuple(float(x) for x in force_n)
    moment = tuple(float(x) for x in moment_n_m)
    reference = tuple(float(x) for x in reference_point_mm)
    if len(force) != 3 or len(moment) != 3 or len(reference) != 3:
        raise ValueError("Force, moment and reference point must have three components.")
    if not all(math.isfinite(x) for x in force+moment+reference):
        raise ValueError("Applied wrench and reference point must be finite.")
    trial = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.8 else (0.0, 1.0, 0.0)
    projection = _dot(trial, normal)
    axis_u = _unit(tuple(trial[i]-projection*normal[i] for i in range(3)), "Plate X axis")
    axis_v = _unit(_cross(normal, axis_u), "Plate Y axis")
    normal_load = _dot(force, normal)
    local_mx = _dot(moment, axis_u)
    local_my = _dot(moment, axis_v)
    if normal_load <= 0.0:
        raise ValueError("The normal force must be positive/opening for flexible contact analysis.")
    cx = float(length_x_mm)*0.5 if patch_center_x_mm is None else float(patch_center_x_mm)
    cy = float(length_y_mm)*0.5 if patch_center_y_mm is None else float(patch_center_y_mm)
    # Equivalent pressure-patch centroid preserving the applied overturning moments.
    cx += local_my / normal_load * 1000.0
    cy -= local_mx / normal_load * 1000.0
    axial = analyze_flexible_preloaded_joint(
        length_x_mm, length_y_mm, thickness_mm, elastic_modulus_gpa,
        poisson_ratio, normal_load, patch_width_x_mm, patch_width_y_mm,
        bolt_positions_local_mm, preload_each_n, bolt_axial_stiffness_n_mm,
        member_stiffness_each_n_mm, cx, cy,
        series_terms_x, series_terms_y, evaluation_grid)
    shear = analyze_elastic_bolt_group(
        bolt_positions_world_mm, normal, bolt_axial_stiffness_n_mm,
        bolt_shear_stiffness_n_mm, force, moment, reference)
    if len(axial["bolt_results"]) != len(shear["bolt_reactions"]):
        raise ValueError("Local and world bolt position lists must have identical ordering and count.")
    bolts = []
    for normal_result, shear_result in zip(axial["bolt_results"], shear["bolt_reactions"]):
        tension = normal_result["bolt_tension_n"]
        shear_u = shear_result["shear_u_n"]
        shear_v = shear_result["shear_v_n"]
        shear_magnitude = math.hypot(shear_u, shear_v)
        bolts.append({
            "bolt_index": normal_result["index"],
            "axial_tension_n": tension,
            "shear_u_n": shear_u,
            "shear_v_n": shear_v,
            "shear_resultant_n": shear_magnitude,
            "combined_force_resultant_n": math.sqrt(tension*tension+shear_magnitude*shear_magnitude),
            "member_clamp_n": normal_result["member_clamp_n"],
            "contact_separated": normal_result["separated"]
        })
    limitations = (
        "Decoupled engineering screening only: axial flexible plate/contact and rigid-plate "
        "linear bolt shear are solved independently. Overturning moments are represented in "
        "the plate model by shifting the equivalent uniform pressure patch centroid; the "
        "complete wrench is independently applied to the shear-group model. No frictional "
        "coupling, redistribution of shear after contact separation, prying/contact pressure, "
        "local hole bearing, bolt bending, thread stress area, preload loss, nonlinear shear, "
        "or monolithic 3D contact is solved. Combined force resultant is not a bolt strength "
        "criterion. Validate with detailed contact FEA and applicable fastener design rules."
    )
    return {
        "model": "Decoupled flexible axial contact + elastic six-DOF bolt-group shear screening",
        "local_frame": {"normal": list(normal), "axis_u": list(axis_u), "axis_v": list(axis_v)},
        "applied_wrench": {"force_n": list(force), "moment_n_m": list(moment),
                           "normal_opening_load_n": normal_load,
                           "equivalent_patch_center_mm": [cx, cy]},
        "axial_flexible_contact": axial,
        "elastic_bolt_group": shear,
        "per_bolt_combined": bolts,
        "maximum_combined_force_resultant_n": max(item["combined_force_resultant_n"] for item in bolts),
        "limitations": limitations
    }


def create_combined_joint_assessment_object(doc, guide_group, plate_obj, result):
    if doc is None or guide_group is None or plate_obj is None:
        raise ValueError("Document, guide layout and support plate are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldCombinedJointAssessment")
    obj.Label = "Combined slider plate and bolt-group screening assessment"
    obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold Combined Joint")
    obj.GuideLayout = guide_group
    obj.addProperty("App::PropertyLink", "SupportPlate", "WaxMold Combined Joint")
    obj.SupportPlate = plate_obj
    obj.addProperty("App::PropertyFloat", "MaximumCombinedBoltForce", "WaxMold Combined Joint")
    obj.MaximumCombinedBoltForce = result["maximum_combined_force_resultant_n"]
    obj.addProperty("App::PropertyInteger", "SeparatedContactCount", "WaxMold Combined Joint")
    obj.SeparatedContactCount = len(result["axial_flexible_contact"]["separated_bolt_indices"])
    obj.addProperty("App::PropertyString", "AssessmentJSON", "WaxMold Combined Joint")
    obj.AssessmentJSON = json.dumps(result, sort_keys=True)
    obj.addProperty("App::PropertyString", "AssessmentLimitations", "WaxMold Combined Joint")
    obj.AssessmentLimitations = result["limitations"]
    doc.recompute()
    return obj
