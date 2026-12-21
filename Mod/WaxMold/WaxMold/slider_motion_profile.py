"""Jerk-limited rest-to-rest slider motion profile planning.

The planner creates a symmetric seven-phase S-curve (or the mathematically
reduced triangular/trapezoidal-acceleration cases) for a single linear axis.
It is a kinematic planning tool; it does not estimate load, motor torque,
friction, compliance, or controller tracking error.
"""
import math
import json
import FreeCAD as App


def _finite_positive(value, label):
    result = float(value)
    if not math.isfinite(result) or result <= 0.0:
        raise ValueError("{} must be a finite positive value.".format(label))
    return result


def _integrate_phase(position, velocity, acceleration, jerk, duration):
    t = float(duration)
    end_position = (position + velocity * t +
                    0.5 * acceleration * t * t +
                    jerk * t * t * t / 6.0)
    end_velocity = velocity + acceleration * t + 0.5 * jerk * t * t
    end_acceleration = acceleration + jerk * t
    return end_position, end_velocity, end_acceleration


def plan_s_curve_motion(stroke, maximum_velocity, maximum_acceleration,
                        maximum_jerk, position_tolerance=1e-9):
    """Plan a symmetric, jerk-limited, rest-to-rest translation.

    Units must be consistent (e.g. mm, s, mm/s, mm/s^2, mm/s^3).
    Returns seven phase records with exact constant-jerk integration.
    """
    distance = _finite_positive(stroke, "Stroke")
    vmax = _finite_positive(maximum_velocity, "Maximum velocity")
    amax = _finite_positive(maximum_acceleration, "Maximum acceleration")
    jmax = _finite_positive(maximum_jerk, "Maximum jerk")
    tolerance = float(position_tolerance)
    if not math.isfinite(tolerance) or tolerance < 0.0:
        raise ValueError("Position tolerance must be finite and non-negative.")

    tj_at_amax = amax / jmax
    velocity_at_amax = amax * tj_at_amax
    if vmax < velocity_at_amax:
        tj_at_vmax = math.sqrt(vmax / jmax)
        ta_at_vmax = 0.0
    else:
        tj_at_vmax = tj_at_amax
        ta_at_vmax = vmax / amax - tj_at_amax
    distance_at_vmax = vmax * (2.0 * tj_at_vmax + ta_at_vmax)

    if distance >= distance_at_vmax:
        tj = tj_at_vmax
        ta = ta_at_vmax
        tv = (distance - distance_at_vmax) / vmax
        peak_velocity = vmax
    else:
        tv = 0.0
        q_accel = distance * jmax * jmax / (amax * amax * amax)
        if vmax >= velocity_at_amax and q_accel >= 2.0:
            tj = tj_at_amax
            ratio = (-3.0 + math.sqrt(1.0 + 4.0 * q_accel)) / 2.0
            ta = tj * ratio
            peak_velocity = amax * (tj + ta)
        else:
            tj = (distance / (2.0 * jmax)) ** (1.0 / 3.0)
            ta = 0.0
            peak_velocity = jmax * tj * tj

    durations = (tj, ta, tj, tv, tj, ta, tj)
    jerks = (jmax, 0.0, -jmax, 0.0, -jmax, 0.0, jmax)
    labels = (
        "positive_jerk", "constant_acceleration", "negative_jerk",
        "constant_velocity", "negative_jerk_deceleration",
        "constant_deceleration", "positive_jerk_deceleration",
    )
    position = velocity = acceleration = elapsed = 0.0
    phases = []
    for index, (label, duration, jerk) in enumerate(
            zip(labels, durations, jerks), 1):
        end_position, end_velocity, end_acceleration = _integrate_phase(
            position, velocity, acceleration, jerk, duration)
        phases.append({
            "phase": index,
            "label": label,
            "start_time": elapsed,
            "duration": duration,
            "end_time": elapsed + duration,
            "jerk": jerk,
            "start_position": position,
            "end_position": end_position,
            "start_velocity": velocity,
            "end_velocity": end_velocity,
            "start_acceleration": acceleration,
            "end_acceleration": end_acceleration,
        })
        position, velocity, acceleration = (
            end_position, end_velocity, end_acceleration)
        elapsed += duration

    position_error = position - distance
    if abs(position_error) > max(tolerance, distance * 1e-9):
        raise ArithmeticError(
            "S-curve integration failed closure tolerance: {:.12g}.".format(
                position_error))
    if abs(velocity) > max(1e-9, vmax * 1e-9) or abs(acceleration) > max(
            1e-9, amax * 1e-9):
        raise ArithmeticError("S-curve does not finish at rest.")

    return {
        "profile_type": "symmetric_seven_phase_jerk_limited_s_curve",
        "stroke": distance,
        "maximum_velocity_limit": vmax,
        "maximum_acceleration_limit": amax,
        "maximum_jerk_limit": jmax,
        "peak_velocity": peak_velocity,
        "peak_acceleration": jmax * tj,
        "peak_jerk": jmax,
        "acceleration_ramp_time": tj,
        "constant_acceleration_time": ta,
        "constant_velocity_time": tv,
        "total_time": elapsed,
        "position_closure_error": position_error,
        "final_velocity": velocity,
        "final_acceleration": acceleration,
        "phase_count": len(phases),
        "phases": phases,
        "units": "consistent user-supplied units",
        "limitations": (
            "Kinematic profile only. No load, force, torque, friction, "
            "thermal growth, structural compliance, actuator sizing, "
            "controller bandwidth, or tracking error is modeled."
        ),
    }


def sample_s_curve_profile(profile, samples_per_phase=20):
    """Return time/position/velocity/acceleration samples for plotting/export."""
    count = int(samples_per_phase)
    if count < 1:
        raise ValueError("At least one interval per phase is required.")
    samples = []
    for phase in profile["phases"]:
        duration = phase["duration"]
        if duration <= 0.0:
            continue
        for index in range(count + 1):
            if samples and index == 0:
                continue
            local_time = duration * index / float(count)
            position, velocity, acceleration = _integrate_phase(
                phase["start_position"], phase["start_velocity"],
                phase["start_acceleration"], phase["jerk"], local_time)
            samples.append({
                "time": phase["start_time"] + local_time,
                "position": position,
                "velocity": velocity,
                "acceleration": acceleration,
                "jerk": phase["jerk"],
                "phase": phase["phase"],
            })
    return samples


def create_slider_motion_profile_object(doc, core, maximum_velocity,
                                         maximum_acceleration, maximum_jerk):
    """Persist a calculated S-curve profile as a linked FreeCAD document object."""
    if doc is None or core is None or not hasattr(core, "Travel"):
        raise ValueError("A document and generated WaxMold core are required.")
    profile = plan_s_curve_motion(
        float(core.Travel.Value), maximum_velocity,
        maximum_acceleration, maximum_jerk)
    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderMotionProfile")
    obj.Label = "Jerk-limited motion profile - {}".format(core.Label)
    properties = (
        ("CoreInsert", "App::PropertyLink", core),
        ("Stroke", "App::PropertyLength", profile["stroke"]),
        ("MaximumVelocityLimit", "App::PropertyFloat", profile["maximum_velocity_limit"]),
        ("MaximumAccelerationLimit", "App::PropertyFloat", profile["maximum_acceleration_limit"]),
        ("MaximumJerkLimit", "App::PropertyFloat", profile["maximum_jerk_limit"]),
        ("PeakVelocity", "App::PropertyFloat", profile["peak_velocity"]),
        ("PeakAcceleration", "App::PropertyFloat", profile["peak_acceleration"]),
        ("PeakJerk", "App::PropertyFloat", profile["peak_jerk"]),
        ("AccelerationRampTime", "App::PropertyFloat", profile["acceleration_ramp_time"]),
        ("ConstantAccelerationTime", "App::PropertyFloat", profile["constant_acceleration_time"]),
        ("ConstantVelocityTime", "App::PropertyFloat", profile["constant_velocity_time"]),
        ("TotalMotionTime", "App::PropertyFloat", profile["total_time"]),
        ("PhaseCount", "App::PropertyInteger", profile["phase_count"]),
        ("PositionClosureError", "App::PropertyFloat", profile["position_closure_error"]),
        ("ProfileJSON", "App::PropertyString", json.dumps(profile, sort_keys=True)),
        ("ProfileLimitations", "App::PropertyString", profile["limitations"]),
    )
    for name, property_type, value in properties:
        obj.addProperty(property_type, name, "WaxMold Motion Profile")
        setattr(obj, name, value)
    doc.recompute()
    return obj, profile
