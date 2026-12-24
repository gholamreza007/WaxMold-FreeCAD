"""Flexible-plate bolted-joint contact analysis using a Navier modal basis.

Kirchhoff-Love thin plate, four simply-supported edges, discrete tension-only
bolts and compression-only member-contact springs. This is a screening model,
not a general contact finite-element solver.
"""
import json
import math


def _positive(value, name):
    value = float(value)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("{} must be finite and positive.".format(name))
    return value


def _solve_dense(matrix, vector):
    n = len(vector)
    a = [list(map(float, row)) + [float(vector[i])] for i, row in enumerate(matrix)]
    if len(matrix) != n or any(len(row) != n for row in matrix):
        raise ValueError("Reduced stiffness matrix must be square.")
    scales = [max(abs(v) for v in row[:n]) for row in a]
    if any(v == 0.0 or not math.isfinite(v) for v in scales):
        raise ValueError("Reduced stiffness matrix has a zero or non-finite row.")
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]) / scales[r])
        if abs(a[pivot][col]) <= 1e-13 * scales[pivot]:
            raise ValueError("Reduced contact system is singular or ill-conditioned.")
        a[col], a[pivot] = a[pivot], a[col]
        scales[col], scales[pivot] = scales[pivot], scales[col]
        divisor = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= divisor
        for row in range(n):
            if row == col:
                continue
            factor = a[row][col]
            for j in range(col, n + 1):
                a[row][j] -= factor * a[col][j]
    result = [a[i][n] for i in range(n)]
    if not all(math.isfinite(v) for v in result):
        raise ValueError("Reduced contact solution is non-finite.")
    return result


def _expand_stiffness(value, count, name):
    if isinstance(value, (list, tuple)):
        if len(value) != count:
            raise ValueError("{} must contain one value per bolt.".format(name))
        return [_positive(v, name) * 1000.0 for v in value]
    return [_positive(value, name) * 1000.0] * count


def _woodbury_solve(diagonal, basis, active_k, rhs):
    """Solve (diag(diagonal) + B.T diag(active_k) B)x=rhs in bolt space."""
    invd = [1.0 / v for v in diagonal]
    base = [invd[i] * rhs[i] for i in range(len(rhs))]
    active = [i for i, k in enumerate(active_k) if k > 0.0]
    if not active:
        return base
    count = len(active)
    mode_count = len(rhs)
    if count > mode_count:
        # For dense contact meshes, solve in modal space rather than building
        # a much larger contact-space Woodbury system.
        matrix = [[diagonal[i] if i == j else 0.0
                   for j in range(mode_count)] for i in range(mode_count)]
        for contact_index in active:
            row = basis[contact_index]
            stiffness = active_k[contact_index]
            for i in range(mode_count):
                weighted = stiffness * row[i]
                for j in range(mode_count):
                    matrix[i][j] += weighted * row[j]
        return _solve_dense(matrix, rhs)
    reduced = [[0.0] * count for _ in range(count)]
    reduced_rhs = [0.0] * count
    for ai, i in enumerate(active):
        bi = basis[i]
        reduced[ai][ai] = 1.0 / active_k[i]
        reduced_rhs[ai] = sum(bi[j] * base[j] for j in range(len(rhs)))
        for aj in range(ai + 1):
            bj = basis[active[aj]]
            value = sum(bi[j] * bj[j] * invd[j] for j in range(len(rhs)))
            reduced[ai][aj] += value
            if ai != aj:
                reduced[aj][ai] += value
    multipliers = _solve_dense(reduced, reduced_rhs)
    return [
        base[j] - invd[j] * sum(
            basis[active[ai]][j] * multipliers[ai] for ai in range(count))
        for j in range(len(rhs))
    ]


def analyze_flexible_preloaded_joint(
        length_x_mm, length_y_mm, thickness_mm, elastic_modulus_gpa,
        poisson_ratio, total_separating_load_n, patch_width_x_mm,
        patch_width_y_mm, bolt_positions_mm, preload_each_n,
        bolt_stiffness_each_n_mm, member_stiffness_each_n_mm,
        patch_center_x_mm=None, patch_center_y_mm=None,
        series_terms_x=12, series_terms_y=12, evaluation_grid=31,
        equilibrium_tolerance=1e-9, max_iterations=100,
        contact_positions_mm=None, contact_preload_n=None,
        contact_stiffness_n_mm=None, contact_tributary_areas_mm2=None,
        contact_preload_pressure_mpa=None,
        contact_foundation_stiffness_n_mm3=None):
    """Solve nonlinear plate/bolt/contact equilibrium.

    Coordinates are measured from the lower-left plate corner in mm.
    Positive load opens the joint. Stiffness inputs are N/mm; plate material
    modulus is GPa. Bolts are tension-only springs. Compression-only member
    contact springs may be distributed over independent coordinates; when
    omitted, the legacy colocated bolt/contact spring model is retained.
    """
    a = _positive(length_x_mm, "Plate X length") * 1e-3
    b = _positive(length_y_mm, "Plate Y length") * 1e-3
    t = _positive(thickness_mm, "Plate thickness") * 1e-3
    e = _positive(elastic_modulus_gpa, "Elastic modulus") * 1e9
    nu = float(poisson_ratio)
    if not math.isfinite(nu) or not 0.0 < nu < 0.5:
        raise ValueError("Poisson ratio must be between zero and 0.5.")
    load = float(total_separating_load_n)
    if not math.isfinite(load):
        raise ValueError("Separating load must be finite.")
    px = _positive(patch_width_x_mm, "Patch X width") * 1e-3
    py = _positive(patch_width_y_mm, "Patch Y width") * 1e-3
    cx = a * 0.5 if patch_center_x_mm is None else float(patch_center_x_mm) * 1e-3
    cy = b * 0.5 if patch_center_y_mm is None else float(patch_center_y_mm) * 1e-3
    x1, x2, y1, y2 = cx-px*0.5, cx+px*0.5, cy-py*0.5, cy+py*0.5
    tol = 1e-10 * max(a, b, 1.0)
    if x1 < -tol or x2 > a+tol or y1 < -tol or y2 > b+tol:
        raise ValueError("Load patch must lie entirely inside plate boundaries.")
    mx, ny, grid = int(series_terms_x), int(series_terms_y), int(evaluation_grid)
    if mx < 1 or ny < 1 or grid < 3:
        raise ValueError("Series terms must be positive and grid must be at least three.")
    positions = []
    for point in bolt_positions_mm:
        if len(point) != 2:
            raise ValueError("Each bolt coordinate must be an (x, y) pair.")
        x, y = float(point[0])*1e-3, float(point[1])*1e-3
        if not math.isfinite(x) or not math.isfinite(y) or not (0.0 < x < a and 0.0 < y < b):
            raise ValueError("Every bolt must lie strictly inside the plate.")
        positions.append((x, y))
    count_bolts = len(positions)
    if count_bolts < 1:
        raise ValueError("At least one bolt is required.")
    def expand(value, name):
        if isinstance(value, (list, tuple)):
            if len(value) != count_bolts:
                raise ValueError("{} must contain one value per bolt.".format(name))
            return [_positive(v, name) for v in value]
        return [_positive(value, name)] * count_bolts
    preload = expand(preload_each_n, "Bolt preload")
    kb = _expand_stiffness(bolt_stiffness_each_n_mm, count_bolts, "Bolt stiffness")
    if contact_positions_mm is None:
        contact_positions = list(positions)
        contact_preload = list(preload)
        contact_k = _expand_stiffness(member_stiffness_each_n_mm, count_bolts,
                                      "Member stiffness")
        contact_areas = [None] * count_bolts
        contact_pressures = [None] * count_bolts
        foundation = [None] * count_bolts
        contact_mode = "colocated_bolt_springs"
    else:
        contact_positions = []
        for point in contact_positions_mm:
            if len(point) != 2:
                raise ValueError("Each contact coordinate must be an (x, y) pair.")
            x, y = float(point[0])*1e-3, float(point[1])*1e-3
            if (not math.isfinite(x) or not math.isfinite(y) or
                    not (0.0 < x < a and 0.0 < y < b)):
                raise ValueError("Every contact spring must lie strictly inside the plate.")
            contact_positions.append((x, y))
        if not contact_positions:
            raise ValueError("At least one distributed contact spring is required.")
        area_inputs = (contact_tributary_areas_mm2 is not None or
                       contact_preload_pressure_mpa is not None or
                       contact_foundation_stiffness_n_mm3 is not None)
        if area_inputs:
            if (contact_tributary_areas_mm2 is None or
                    contact_preload_pressure_mpa is None or
                    contact_foundation_stiffness_n_mm3 is None):
                raise ValueError(
                    "Area-based contact requires tributary areas, preload pressure, "
                    "and foundation stiffness per unit area.")
            if contact_preload_n is not None or contact_stiffness_n_mm is not None:
                raise ValueError(
                    "Do not mix area-based contact properties with per-node force/stiffness.")
            if isinstance(contact_tributary_areas_mm2, (list, tuple)):
                if len(contact_tributary_areas_mm2) != len(contact_positions):
                    raise ValueError("Tributary areas must contain one value per contact spring.")
                contact_areas = [_positive(v, "Contact tributary area")
                                 for v in contact_tributary_areas_mm2]
            else:
                contact_areas = [_positive(contact_tributary_areas_mm2,
                                           "Contact tributary area")] * len(contact_positions)
            if isinstance(contact_preload_pressure_mpa, (list, tuple)):
                if len(contact_preload_pressure_mpa) != len(contact_positions):
                    raise ValueError("Preload pressure must contain one value per contact spring.")
                contact_pressures = [_positive(v, "Contact preload pressure")
                                      for v in contact_preload_pressure_mpa]
            else:
                contact_pressures = [_positive(contact_preload_pressure_mpa,
                                                "Contact preload pressure")] * len(contact_positions)
            if isinstance(contact_foundation_stiffness_n_mm3, (list, tuple)):
                if len(contact_foundation_stiffness_n_mm3) != len(contact_positions):
                    raise ValueError("Foundation stiffness must contain one value per contact spring.")
                foundation = [_positive(v, "Contact foundation stiffness")
                              for v in contact_foundation_stiffness_n_mm3]
            else:
                foundation = [_positive(contact_foundation_stiffness_n_mm3,
                                        "Contact foundation stiffness")] * len(contact_positions)
            contact_preload = [p*a_area for p, a_area in zip(contact_pressures, contact_areas)]
            contact_k = [k*a_area*1000.0 for k, a_area in zip(foundation, contact_areas)]
            contact_mode = "area_weighted_distributed_compression_springs"
        else:
            if contact_preload_n is None or contact_stiffness_n_mm is None:
                raise ValueError("Distributed contact requires preload and stiffness inputs.")
            if isinstance(contact_preload_n, (list, tuple)):
                if len(contact_preload_n) != len(contact_positions):
                    raise ValueError("Contact preload must contain one value per contact spring.")
                contact_preload = [_positive(v, "Contact preload") for v in contact_preload_n]
            else:
                contact_preload = [_positive(contact_preload_n, "Contact preload")] * len(contact_positions)
            if isinstance(contact_stiffness_n_mm, (list, tuple)):
                if len(contact_stiffness_n_mm) != len(contact_positions):
                    raise ValueError("Contact stiffness must contain one value per contact spring.")
                contact_k = [_positive(v, "Contact stiffness") * 1000.0
                             for v in contact_stiffness_n_mm]
            else:
                contact_k = [_positive(contact_stiffness_n_mm, "Contact stiffness") * 1000.0] * len(contact_positions)
            contact_areas = [None] * len(contact_positions)
            contact_pressures = [None] * len(contact_positions)
            foundation = [None] * len(contact_positions)
            contact_mode = "independent_distributed_compression_springs"

    d = e*t**3/(12.0*(1.0-nu*nu))
    pressure = (load/(px*py))
    modes = []
    for m in range(1, mx+1):
        alpha = m*math.pi/a
        sx = (math.cos(alpha*x1)-math.cos(alpha*x2))/alpha
        for n in range(1, ny+1):
            beta = n*math.pi/b
            sy = (math.cos(beta*y1)-math.cos(beta*y2))/beta
            modal_load = pressure*sx*sy
            modal_k = d*(alpha*alpha+beta*beta)**2*a*b/4.0
            modes.append((m, n, alpha, beta, modal_k, modal_load))
    diagonal = [item[4] for item in modes]
    force = [item[5] for item in modes]
    bolt_basis = [[math.sin(mode[2]*x)*math.sin(mode[3]*y)
                   for mode in modes] for x, y in positions]
    contact_basis = [[math.sin(mode[2]*x)*math.sin(mode[3]*y)
                      for mode in modes] for x, y in contact_positions]
    # One low-rank tangent update contains independent bolt and contact nodes.
    basis = bolt_basis + contact_basis
    tolerance_force = _positive(equilibrium_tolerance, "Equilibrium tolerance") * max(
        1.0, max([abs(v) for v in force] + [abs(load)]))

    def response(load_factor, initial=None):
        target = [v*load_factor for v in force]
        q = [0.0]*len(modes) if initial is None else list(initial)
        for iteration in range(1, int(max_iterations)+1):
            residual = [diagonal[j]*q[j]-target[j] for j in range(len(modes))]
            tangent_k = []
            bolt_states = []
            contact_states = []
            for i in range(count_bolts):
                delta = sum(bolt_basis[i][j]*q[j] for j in range(len(modes)))
                tension = max(0.0, preload[i]+kb[i]*delta)
                tangent_k.append(kb[i] if tension > 0.0 else 0.0)
                bolt_states.append((delta, tension, tension > 0.0))
                for j in range(len(modes)):
                    residual[j] += bolt_basis[i][j]*tension
            for i in range(len(contact_positions)):
                delta = sum(contact_basis[i][j]*q[j] for j in range(len(modes)))
                clamp = max(0.0, contact_preload[i]-contact_k[i]*delta)
                tangent_k.append(contact_k[i] if clamp > 0.0 else 0.0)
                contact_states.append((delta, clamp, clamp > 0.0))
                for j in range(len(modes)):
                    residual[j] -= contact_basis[i][j]*clamp
            norm = max(abs(v) for v in residual)
            if norm <= tolerance_force:
                return q, bolt_states, contact_states, norm, iteration
            correction = _woodbury_solve(diagonal, basis, tangent_k,
                                         [-v for v in residual])
            accepted = False
            step = 1.0
            for _ in range(32):
                trial = [q[j]+step*correction[j] for j in range(len(modes))]
                trial_residual = [diagonal[j]*trial[j]-target[j]
                                  for j in range(len(modes))]
                for i in range(count_bolts):
                    delta = sum(bolt_basis[i][j]*trial[j] for j in range(len(modes)))
                    tension = max(0.0, preload[i]+kb[i]*delta)
                    for j in range(len(modes)):
                        trial_residual[j] += bolt_basis[i][j]*tension
                for i in range(len(contact_positions)):
                    delta = sum(contact_basis[i][j]*trial[j] for j in range(len(modes)))
                    clamp = max(0.0, contact_preload[i]-contact_k[i]*delta)
                    for j in range(len(modes)):
                        trial_residual[j] -= contact_basis[i][j]*clamp
                trial_norm = max(abs(v) for v in trial_residual)
                if trial_norm < norm or step <= 2.0**-31:
                    q = trial
                    accepted = True
                    break
                step *= 0.5
            if not accepted:
                raise ValueError("Flexible joint Newton line search failed to reduce residual.")
        raise ValueError("Flexible joint equilibrium exceeded {} iterations.".format(max_iterations))

    q, bolt_states, contact_states, residual, iterations = response(1.0)
    first_sep = None
    if any(not state[2] for state in contact_states):
        low, high = 0.0, 1.0
        for _ in range(60):
            mid = 0.5*(low+high)
            _, _, mid_contacts, _, _ = response(mid)
            if any(not state[2] for state in mid_contacts):
                high = mid
            else:
                low = mid
        first_sep = high
    bolt_results = []
    for i, state in enumerate(bolt_states):
        delta, tension, bolt_active = state
        bolt_results.append({
            "index": i+1, "position_mm": [positions[i][0]*1000.0, positions[i][1]*1000.0],
            "plate_opening_mm": delta*1000.0, "initial_preload_n": preload[i],
            "bolt_tension_n": tension, "bolt_tension_active": bolt_active
        })
        if contact_mode == "colocated_bolt_springs":
            _, legacy_clamp, legacy_active = contact_states[i]
            bolt_results[-1]["member_clamp_n"] = legacy_clamp
            bolt_results[-1]["member_contact_active"] = legacy_active
            bolt_results[-1]["separated"] = not legacy_active
    contact_results = []
    for i, state in enumerate(contact_states):
        delta, clamp, contact_active = state
        contact_results.append({
            "index": i+1,
            "position_mm": [contact_positions[i][0]*1000.0,
                            contact_positions[i][1]*1000.0],
            "plate_opening_mm": delta*1000.0,
            "initial_preload_n": contact_preload[i],
            "tributary_area_mm2": contact_areas[i],
            "initial_preload_pressure_mpa": contact_pressures[i],
            "foundation_stiffness_n_mm3": foundation[i],
            "member_clamp_n": clamp,
            "member_contact_active": contact_active,
            "separated": not contact_active
        })
    x_values = [a*i/float(grid-1) for i in range(grid)]
    y_values = [b*i/float(grid-1) for i in range(grid)]
    max_w = 0.0
    max_loc = (0.0, 0.0)
    max_sigma_vm = 0.0
    max_sigma_loc = (0.0, 0.0)
    max_abs_moments = {"Mx": 0.0, "My": 0.0, "Mxy": 0.0}
    max_moments = {"Mx_n": 0.0, "My_n": 0.0, "Mxy_n": 0.0}
    max_moment_loc = (0.0, 0.0)
    for x in x_values:
        for y in y_values:
            w = 0.0
            w_xx = 0.0
            w_yy = 0.0
            w_xy = 0.0
            for j, mode in enumerate(modes):
                m, n, alpha, beta = mode[0], mode[1], mode[2], mode[3]
                sx, sy = math.sin(alpha*x), math.sin(beta*y)
                cx_mode, cy_mode = math.cos(alpha*x), math.cos(beta*y)
                w += q[j]*sx*sy
                w_xx -= q[j]*alpha*alpha*sx*sy
                w_yy -= q[j]*beta*beta*sx*sy
                w_xy += q[j]*alpha*beta*cx_mode*cy_mode
            if abs(w) > max_w:
                max_w, max_loc = abs(w), (x, y)
            mx_n = -d*(w_xx+nu*w_yy)
            my_n = -d*(w_yy+nu*w_xx)
            mxy_n = -d*(1.0-nu)*w_xy
            for key, value in (("Mx", mx_n), ("My", my_n), ("Mxy", mxy_n)):
                max_abs_moments[key] = max(max_abs_moments[key], abs(value))
            if max(abs(mx_n), abs(my_n), abs(mxy_n)) > max(
                    abs(max_moments["Mx_n"]), abs(max_moments["My_n"]),
                    abs(max_moments["Mxy_n"])):
                max_moments = {"Mx_n": mx_n, "My_n": my_n, "Mxy_n": mxy_n}
                max_moment_loc = (x, y)
            sigma_x = 6.0*mx_n/(t*t)
            sigma_y = 6.0*my_n/(t*t)
            tau_xy = 6.0*mxy_n/(t*t)
            sigma_vm = math.sqrt(max(
                0.0, sigma_x*sigma_x-sigma_x*sigma_y+
                sigma_y*sigma_y+3.0*tau_xy*tau_xy))
            if sigma_vm > max_sigma_vm:
                max_sigma_vm = sigma_vm
                max_sigma_loc = (x, y)
    separated = [item["index"] for item in contact_results if item["separated"]]
    separated_bolts = [
        item["index"] for item in bolt_results
        if item.get("separated", False)]
    total_contact_area = (
        sum(contact_areas) if contact_areas and contact_areas[0] is not None else None)
    total_initial_clamp = sum(contact_preload)
    return {
        "model": "Nonlinear Kirchhoff-Love SSSS plate with Navier modes, discrete tension-only bolts and independently distributed compression-only contact springs",
        "status": ("post_separation_equilibrium" if separated else "all_member_contacts_engaged"),
        "plate": {"length_x_mm": a*1000.0, "length_y_mm": b*1000.0,
                  "thickness_mm": t*1000.0, "elastic_modulus_gpa": e/1e9,
                  "poisson_ratio": nu, "flexural_rigidity_n_m": d},
        "load": {"total_separating_load_n": load, "patch_width_x_mm": px*1000.0,
                 "patch_width_y_mm": py*1000.0, "patch_center_x_mm": cx*1000.0,
                 "patch_center_y_mm": cy*1000.0, "uniform_pressure_mpa": pressure/1e6},
        "series": {"terms_x": mx, "terms_y": ny, "mode_count": len(modes),
                   "evaluation_grid": grid},
        "bolt_count": count_bolts,
        "separated_bolt_indices": separated_bolts,
        "separated_contact_indices": separated,
        "first_separation_load_factor": first_sep,
        "total_initial_contact_clamp_n": total_initial_clamp,
        "total_contact_tributary_area_mm2": total_contact_area,
        "bolt_results": bolt_results,
        "contact_model": contact_mode,
        "contact_spring_count": len(contact_results),
        "contact_results": contact_results,
        "maximum_absolute_deflection_mm": max_w*1000.0,
        "maximum_deflection_location_mm": [max_loc[0]*1000.0, max_loc[1]*1000.0],
        "maximum_surface_von_mises_mpa": max_sigma_vm/1e6,
        "maximum_surface_von_mises_location_mm": [max_sigma_loc[0]*1000.0, max_sigma_loc[1]*1000.0],
        "maximum_absolute_bending_moments_n_per_m": max_abs_moments,
        "bending_moments_at_reported_location_n_per_m": max_moments,
        "bending_moment_location_mm": [max_moment_loc[0]*1000.0, max_moment_loc[1]*1000.0],
        "stress_model": "Kirchhoff-Love surface bending stress from modal curvatures; grid-sampled",
        "generalized_equilibrium_residual_max": residual,
        "newton_iterations": iterations,
        "limitations": (
            "Nonlinear modal screening model, not full 3D contact FEA. Assumes a homogeneous "
            "isotropic thin Kirchhoff-Love plate, small deflection, ideal simply-supported "
            "edges, uniform finite rectangular pressure patch, and discrete normal springs. "
            "Bolt tension is tension-only; member contact is represented by discrete "
            "compression-only springs that may be placed independently of bolt coordinates. "
            "This is a nodal spring-foundation approximation, not a continuous contact-pressure "
            "solution. In area-weighted mode each node's spring force and tangent stiffness "
            "are scaled by its supplied tributary area, preload pressure and foundation stiffness; "
            "the constitutive response is still lumped at nodes. Contact grid density and "
            "stiffness calibration require convergence checks. "
            "No local contact-pressure field, prying/contact stress, local hole bearing, bolt bending, "
            "frictional slip, shear transfer, gasket, preload scatter/relaxation, thermal "
            "gradients, plasticity, fatigue, ribs, welds or large-deflection effects. "
            "Check modal/grid convergence and validate real boundary conditions before design release."
        )
    }


def create_flexible_joint_assessment_object(doc, guide_group, plate_obj, result):
    if doc is None or guide_group is None or plate_obj is None:
        raise ValueError("Document, guide layout and plate object are required.")
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldFlexibleJointAssessment")
    obj.Label = "Flexible preloaded joint contact assessment"
    obj.addProperty("App::PropertyLink", "GuideLayout", "WaxMold Flexible Joint")
    obj.GuideLayout = guide_group
    obj.addProperty("App::PropertyLink", "SupportPlate", "WaxMold Flexible Joint")
    obj.SupportPlate = plate_obj
    obj.addProperty("App::PropertyLength", "MaximumDeflection", "WaxMold Flexible Joint")
    obj.MaximumDeflection = result["maximum_absolute_deflection_mm"]
    obj.addProperty("App::PropertyInteger", "SeparatedBoltCount", "WaxMold Flexible Joint")
    obj.SeparatedBoltCount = len(result["separated_bolt_indices"])
    obj.addProperty("App::PropertyString", "AssessmentJSON", "WaxMold Flexible Joint")
    obj.AssessmentJSON = json.dumps(result, sort_keys=True)
    obj.addProperty("App::PropertyString", "AssessmentLimitations", "WaxMold Flexible Joint")
    obj.AssessmentLimitations = result["limitations"]
    doc.recompute()
    return obj
