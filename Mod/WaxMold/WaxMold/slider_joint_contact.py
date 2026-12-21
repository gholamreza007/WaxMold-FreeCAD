"""Preloaded bolted-joint load sharing and first-separation screening.

The model uses a rigid plate with normal bolt/member springs at arbitrary
in-plane coordinates. It solves the pre-separation linear system and reports
the first location where remaining member clamp force reaches zero.
"""
import json
import math

from .slider_assembly_stiffness import _solve_dense_system


def _positive(value, name):
    value = float(value)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("{} must be finite and positive.".format(name))
    return value


def _finite(value, name):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("{} must be finite.".format(name))
    return value


def analyze_preloaded_bolt_joint(
        bolt_positions_mm, preload_each_n, bolt_stiffness_each_n_mm,
        member_stiffness_each_n_mm, separating_force_n,
        separating_moment_n_mm=(0.0, 0.0),
        reference_point_mm=(0.0, 0.0)):
    """Analyze a preloaded joint under an out-of-plane separating wrench.

    Coordinates are (x, y) in mm. Positive force is tensile/separating.
    Moments are (Mx, My) in N*mm and act about the in-plane reference.
    Bolt and member stiffness may be scalars or per-bolt sequences.

    Load distribution is solved with three rigid-plate DOFs: normal translation
    and two rotations. Each bolt/member pair contributes the series stiffness
    kb*km/(kb+km). Bolt load increment is C*P_i and member clamp reduction is
    (1-C)*P_i, where C=kb/(kb+km). This is a linear, pre-separation solution.
    """
    positions = []
    for point in bolt_positions_mm:
        if len(point) != 2:
            raise ValueError("Each bolt position must contain x and y coordinates.")
        x, y = (_finite(point[0], "Bolt X"), _finite(point[1], "Bolt Y"))
        positions.append((x, y))
    count = len(positions)
    if count < 3:
        raise ValueError("At least three non-collinear bolt positions are required.")
    if len(set(positions)) < 3:
        raise ValueError("At least three unique bolt positions are required.")

    def expand(value, name):
        if isinstance(value, (list, tuple)):
            if len(value) != count:
                raise ValueError("{} must contain one value per bolt.".format(name))
            return [_positive(item, name) for item in value]
        return [_positive(value, name)] * count

    preload = expand(preload_each_n, "Bolt preload")
    kb = expand(bolt_stiffness_each_n_mm, "Bolt axial stiffness")
    km = expand(member_stiffness_each_n_mm, "Member compression stiffness")
    x0, y0 = (_finite(reference_point_mm[0], "Reference X"),
              _finite(reference_point_mm[1], "Reference Y"))
    local = [(x - x0, y - y0) for x, y in positions]
    if max(math.hypot(x, y) for x, y in local) <= 1e-12:
        raise ValueError("Bolt pattern must have a non-zero lever arm.")
    force = _finite(separating_force_n, "Separating force")
    mx, my = (_finite(separating_moment_n_mm[0], "Separating moment X"),
              _finite(separating_moment_n_mm[1], "Separating moment Y"))

    keq = [kb[i] * km[i] / (kb[i] + km[i]) for i in range(count)]
    # At bolt i, normal plate displacement is w + theta_x*y - theta_y*x.
    rows = [[1.0, y, -x] for x, y in local]
    stiffness = [[0.0] * 3 for _ in range(3)]
    for i in range(count):
        for r in range(3):
            for c in range(3):
                stiffness[r][c] += keq[i] * rows[i][r] * rows[i][c]
    displacement = _solve_dense_system(stiffness, [force, mx, my])
    residual = [
        sum(stiffness[r][c] * displacement[c] for c in range(3)) -
        (force, mx, my)[r] for r in range(3)
    ]

    records = []
    first_separation_ratio = None
    for i in range(count):
        local_load = keq[i] * sum(rows[i][j] * displacement[j] for j in range(3))
        fraction = kb[i] / (kb[i] + km[i])
        bolt_increment = fraction * local_load
        clamp_reduction = (1.0 - fraction) * local_load
        remaining_clamp = preload[i] - clamp_reduction
        ratio = (preload[i] / clamp_reduction
                 if clamp_reduction > 0.0 else math.inf)
        if math.isfinite(ratio):
            first_separation_ratio = (ratio if first_separation_ratio is None
                                      else min(first_separation_ratio, ratio))
        records.append({
            "bolt_index": i + 1,
            "position_mm": [positions[i][0], positions[i][1]],
            "initial_preload_n": preload[i],
            "bolt_stiffness_n_mm": kb[i],
            "member_stiffness_n_mm": km[i],
            "load_fraction": fraction,
            "external_local_separating_load_n": local_load,
            "bolt_load_increment_n": bolt_increment,
            "total_bolt_tension_n": preload[i] + bolt_increment,
            "member_clamp_reduction_n": clamp_reduction,
            "remaining_clamp_n": remaining_clamp,
            "separation_predicted": remaining_clamp <= 0.0,
            "separation_load_factor": ratio
        })
    separated = [item["bolt_index"] for item in records
                 if item["separation_predicted"]]
    status = ("separation_predicted_at_applied_load" if separated else
              "preloaded_contact_retained_at_applied_load")
    return {
        "status": status,
        "bolt_count": count,
        "separated_bolt_indices": separated,
        "first_separation_load_factor": first_separation_ratio,
        "generalized_displacement": {
            "normal_translation_mm": displacement[0],
            "rotation_x_rad": displacement[1],
            "rotation_y_rad": displacement[2]
        },
        "bolt_results": records,
        "equilibrium_residual": residual,
        "loads": {"separating_force_n": force,
                  "separating_moment_n_mm": [mx, my]},
        "assumptions": [
            "Rigid plate with small out-of-plane translation and rotations.",
            "Each bolt and its compressed member path are linear axial springs in series.",
            "The pre-separation load distribution is linear and all contacts are initially engaged.",
            "Bolt preload is uniform only when a scalar preload is supplied; per-bolt values are accepted.",
            "Applied separating wrench is distributed by the combined series stiffness at each bolt location."
        ],
        "limitations": (
            "First-separation screening only. Once any local clamp force reaches zero, "
            "the assumed full-contact stiffness distribution is no longer valid; a nonlinear "
            "contact re-solve is required for post-separation loads. Prying, plate flexibility, "
            "gasket behavior, embedment, thermal preload loss, bolt bending, thread stress, "
            "frictional slip, local bearing and fatigue are not modeled. Use measured or "
            "geometry-derived stiffness and verified installation preload."
        )
    }


def create_preloaded_joint_assessment_object(doc, guide_group, plate_obj, result):
    if doc is None or guide_group is None:
        raise ValueError("Document and slider guide layout are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldPreloadedJointAssessment")
    obj.Label = "Preloaded bolted-joint separation assessment"
    obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold Preloaded Joint")
    obj.GuideLayout = guide_group
    if plate_obj is not None:
        obj.addProperty("App::PropertyLink", "SupportPlate", "WaxMold Preloaded Joint")
        obj.SupportPlate = plate_obj
    obj.addProperty("App::PropertyInteger", "BoltCount", "WaxMold Preloaded Joint")
    obj.BoltCount = result["bolt_count"]
    obj.addProperty("App::PropertyString", "AnalysisStatus", "WaxMold Preloaded Joint")
    obj.AnalysisStatus = result["status"]
    obj.addProperty("App::PropertyIntegerList", "SeparatedBoltIndices", "WaxMold Preloaded Joint")
    obj.SeparatedBoltIndices = result["separated_bolt_indices"]
    obj.addProperty("App::PropertyFloat", "FirstSeparationLoadFactor", "WaxMold Preloaded Joint")
    factor = result["first_separation_load_factor"]
    obj.FirstSeparationLoadFactor = factor if factor is not None and math.isfinite(factor) else -1.0
    obj.addProperty("App::PropertyString", "AssessmentJSON", "WaxMold Preloaded Joint")
    obj.AssessmentJSON = json.dumps(result, sort_keys=True)
    obj.addProperty("App::PropertyString", "AssessmentLimitations", "WaxMold Preloaded Joint")
    obj.AssessmentLimitations = result["limitations"]
    doc.recompute()
    return obj
