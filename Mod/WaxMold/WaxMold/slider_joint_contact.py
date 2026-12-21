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
    and two rotations. Bolt tension and compressed-member reaction act in
    parallel against joint opening, so local tangent stiffness is kb+km.
    Bolt load increment is C*P_i and member clamp reduction is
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

    # Bolt tension and member compression act in parallel against joint
    # opening. Their combined tangent stiffness governs load distribution.
    k_total = [kb[i] + km[i] for i in range(count)]
    # At bolt i, normal plate displacement is w + theta_x*y - theta_y*x.
    rows = [[1.0, y, -x] for x, y in local]
    stiffness = [[0.0] * 3 for _ in range(3)]
    for i in range(count):
        for r in range(3):
            for c in range(3):
                stiffness[r][c] += k_total[i] * rows[i][r] * rows[i][c]
    displacement = _solve_dense_system(stiffness, [force, mx, my])
    residual = [
        sum(stiffness[r][c] * displacement[c] for c in range(3)) -
        (force, mx, my)[r] for r in range(3)
    ]

    records = []
    first_separation_ratio = None
    for i in range(count):
        local_load = k_total[i] * sum(rows[i][j] * displacement[j] for j in range(3))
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
            "Bolt tension and member compression act as parallel restoring springs against joint opening.",
            "The pre-separation load distribution is linear and all contacts are initially engaged.",
            "Bolt preload is uniform only when a scalar preload is supplied; per-bolt values are accepted.",
            "Applied separating wrench is distributed by the combined bolt-plus-member tangent stiffness at each bolt location."
        ],
        "limitations": (
            "Linear pre-separation screening only. Once any local clamp force reaches zero, "
            "the assumed full-contact stiffness distribution is no longer valid; a nonlinear "
            "contact re-solve is required for post-separation loads. Prying, plate flexibility, "
            "gasket behavior, embedment, thermal preload loss, bolt bending, thread stress, "
            "frictional slip, local bearing and fatigue are not modeled. Use measured or "
            "geometry-derived stiffness and verified installation preload."
        )
    }



def _joint_response_at_load(positions, preload, kb, km, load_vector,
                            reference_point=(0.0, 0.0), tolerance=1e-9,
                            max_iterations=100):
    """Solve the rigid-plate unilateral-contact equilibrium by active-set Newton."""
    x0, y0 = reference_point
    rows = [[1.0, y - y0, -(x - x0)] for x, y in positions]
    q = [0.0, 0.0, 0.0]
    scale = max(1.0, max(abs(value) for value in load_vector))
    target = tolerance * scale
    for iteration in range(1, max_iterations + 1):
        residual = [-float(value) for value in load_vector]
        tangent = [[0.0] * 3 for _ in range(3)]
        states = []
        for i, row in enumerate(rows):
            delta = sum(row[j] * q[j] for j in range(3))
            bolt_tension = max(0.0, preload[i] + kb[i] * delta)
            member_clamp = max(0.0, preload[i] - km[i] * delta)
            internal = bolt_tension - member_clamp
            bolt_active = bolt_tension > 0.0
            member_active = member_clamp > 0.0
            local_tangent = ((kb[i] if bolt_active else 0.0) +
                             (km[i] if member_active else 0.0))
            states.append((delta, bolt_tension, member_clamp,
                           bolt_active, member_active, local_tangent))
            for r in range(3):
                residual[r] += internal * row[r]
                for c in range(3):
                    tangent[r][c] += local_tangent * row[r] * row[c]
        norm = max(abs(value) for value in residual)
        if norm <= target:
            return q, states, norm, iteration
        try:
            correction = _solve_dense_system(tangent, [-value for value in residual])
        except Exception as exc:
            raise ValueError(
                "Nonlinear joint tangent is singular; check bolt layout and active contacts: {}".format(exc))
        # Backtracking prevents an active-set transition from increasing imbalance.
        accepted = False
        step = 1.0
        for _ in range(30):
            trial = [q[j] + step * correction[j] for j in range(3)]
            trial_residual = [-float(value) for value in load_vector]
            for i, row in enumerate(rows):
                delta = sum(row[j] * trial[j] for j in range(3))
                bolt_tension = max(0.0, preload[i] + kb[i] * delta)
                member_clamp = max(0.0, preload[i] - km[i] * delta)
                internal = bolt_tension - member_clamp
                for r in range(3):
                    trial_residual[r] += internal * row[r]
            if max(abs(value) for value in trial_residual) < norm or step <= 1.0 / (2 ** 29):
                q = trial
                accepted = True
                break
            step *= 0.5
        if not accepted:
            raise ValueError("Nonlinear joint equilibrium did not converge during line search.")
    raise ValueError("Nonlinear joint equilibrium exceeded {} iterations.".format(max_iterations))


def analyze_nonlinear_preloaded_bolt_joint(
        bolt_positions_mm, preload_each_n, bolt_stiffness_each_n_mm,
        member_stiffness_each_n_mm, separating_force_n,
        separating_moment_n_mm=(0.0, 0.0),
        reference_point_mm=(0.0, 0.0), equilibrium_tolerance=1e-9):
    """Solve preloaded joint equilibrium with unilateral member contact.

    The rigid plate has three normal DOFs. Bolt tension cannot become negative;
    compressed-member reaction cannot become tensile and is released at zero.
    The solver iterates active contacts, allowing load redistribution after
    local separation. It does not model plate bending or prying.
    """
    positions = []
    for point in bolt_positions_mm:
        if len(point) != 2:
            raise ValueError("Each bolt position must contain x and y coordinates.")
        positions.append((_finite(point[0], "Bolt X"),
                          _finite(point[1], "Bolt Y")))
    count = len(positions)
    if count < 3 or len(set(positions)) < 3:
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
    force = _finite(separating_force_n, "Separating force")
    mx, my = (_finite(separating_moment_n_mm[0], "Separating moment X"),
              _finite(separating_moment_n_mm[1], "Separating moment Y"))
    tolerance = _positive(equilibrium_tolerance, "Equilibrium tolerance")
    load_vector = (force, mx, my)
    q, states, residual, iterations = _joint_response_at_load(
        positions, preload, kb, km, load_vector, (x0, y0), tolerance)
    bolt_results = []
    separated = []
    for i, state in enumerate(states):
        delta, bolt_tension, clamp, bolt_active, member_active, tangent = state
        if clamp <= tolerance * max(1.0, preload[i]):
            separated.append(i + 1)
        bolt_results.append({
            "bolt_index": i + 1,
            "position_mm": list(positions[i]),
            "local_opening_mm": delta,
            "initial_preload_n": preload[i],
            "bolt_tension_n": bolt_tension,
            "bolt_load_increment_n": bolt_tension - preload[i],
            "member_clamp_n": clamp,
            "member_contact_active": member_active,
            "bolt_tension_active": bolt_active,
            "bolt_stiffness_n_mm": kb[i],
            "member_stiffness_n_mm": km[i],
            "local_tangent_stiffness_n_mm": tangent
        })
    status = ("post_separation_equilibrium" if separated else
              "preloaded_contact_retained")
    # Find the first loss of clamp along proportional loading from zero to
    # the requested wrench. This is a path-dependent threshold, not a proof
    # for arbitrary non-proportional loading histories.
    critical_factor = None
    if separated:
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            _, mid_states, _, _ = _joint_response_at_load(
                positions, preload, kb, km,
                tuple(mid * value for value in load_vector), (x0, y0), tolerance)
            if any(state[2] <= tolerance * max(1.0, preload[i])
                   for i, state in enumerate(mid_states)):
                hi = mid
            else:
                lo = mid
        critical_factor = hi
    return {
        "model": "Rigid-plate nonlinear active-set equilibrium with unilateral member contact and tension-only bolts",
        "status": status,
        "bolt_count": count,
        "separated_bolt_indices": separated,
        "first_separation_load_factor": critical_factor,
        "generalized_displacement": {
            "normal_translation_mm": q[0],
            "rotation_x_rad": q[1],
            "rotation_y_rad": q[2]
        },
        "bolt_results": bolt_results,
        "equilibrium_residual_max": residual,
        "newton_iterations": iterations,
        "loads": {"separating_force_n": force,
                  "separating_moment_n_mm": [mx, my]},
        "limitations": (
            "Nonlinear rigid-plate screening only. Local member contact is compression-only and "
            "bolt tension is tension-only; contact is redistributed after separation. The plate "
            "remains rigid, so plate bending, prying action, local contact pressure distribution, "
            "gasket nonlinearities, embedment, thermal preload loss, bolt bending, thread stress, "
            "frictional slip, bearing, fatigue and plasticity are not modeled. The separation "
            "factor follows proportional ramping of the supplied wrench. Validate stiffness and "
            "preload from geometry, material data and installation measurements; use contact FEA "
            "for final design release."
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
