"""Engineering estimates for linear slider actuator sizing.

All calculations use SI internally. This is a preliminary actuator sizing
model, not a structural, fatigue, bearing-life, buckling, or safety certification.
"""
import math
import json


GRAVITY = 9.80665


def _positive(value, name, allow_zero=False):
    number = float(value)
    if not math.isfinite(number) or (number < 0.0 if allow_zero else number <= 0.0):
        qualifier = "non-negative" if allow_zero else "positive"
        raise ValueError("{} must be finite and {}.".format(name, qualifier))
    return number


def calculate_slider_actuator_requirements(
        moving_mass_kg, peak_acceleration_mm_s2, peak_velocity_mm_s,
        process_resistance_n=0.0, friction_coefficient=0.0,
        travel_axis_angle_deg=0.0, service_factor=1.5,
        drive_efficiency=0.9, screw_lead_mm=5.0,
        cylinder_pressure_bar=6.0):
    """Calculate conservative linear drive force, power, screw and cylinder estimates.

    travel_axis_angle_deg is measured from horizontal; positive/negative
    orientation is treated conservatively by taking the magnitude of gravity.
    Process resistance is a user-supplied opposing force in newtons.
    """
    mass = _positive(moving_mass_kg, "Moving mass")
    acceleration = _positive(peak_acceleration_mm_s2, "Peak acceleration", True) / 1000.0
    velocity = _positive(peak_velocity_mm_s, "Peak velocity", True) / 1000.0
    process = _positive(process_resistance_n, "Process resistance", True)
    friction = _positive(friction_coefficient, "Friction coefficient", True)
    angle = float(travel_axis_angle_deg)
    if not math.isfinite(angle) or angle < -90.0 or angle > 90.0:
        raise ValueError("Travel-axis angle must be between -90 and 90 degrees.")
    factor = _positive(service_factor, "Service factor")
    efficiency = _positive(drive_efficiency, "Drive efficiency")
    if efficiency > 1.0:
        raise ValueError("Drive efficiency must not exceed 1.0.")
    lead_mm = _positive(screw_lead_mm, "Screw lead")
    pressure_bar = _positive(cylinder_pressure_bar, "Cylinder pressure")

    angle_rad = math.radians(angle)
    gravity_parallel = mass * GRAVITY * abs(math.sin(angle_rad))
    normal_load = mass * GRAVITY * abs(math.cos(angle_rad))
    friction_force = friction * normal_load
    inertia_force = mass * acceleration
    base_force = inertia_force + process + friction_force + gravity_parallel
    design_force = base_force * factor
    mechanical_power = design_force * velocity
    input_power = mechanical_power / efficiency if velocity > 0.0 else 0.0

    lead_m = lead_mm / 1000.0
    screw_torque = design_force * lead_m / (2.0 * math.pi * efficiency)
    screw_rpm = velocity / lead_m * 60.0
    pressure_pa = pressure_bar * 100000.0
    cylinder_bore_m = math.sqrt(4.0 * design_force / (math.pi * pressure_pa))
    cylinder_bore_mm = cylinder_bore_m * 1000.0

    return {
        "moving_mass_kg": mass,
        "peak_acceleration_m_s2": acceleration,
        "peak_velocity_m_s": velocity,
        "inertia_force_n": inertia_force,
        "process_resistance_n": process,
        "gravity_parallel_force_n": gravity_parallel,
        "normal_load_n": normal_load,
        "friction_force_n": friction_force,
        "unfactored_linear_force_n": base_force,
        "service_factor": factor,
        "required_linear_actuator_force_n": design_force,
        "mechanical_output_power_w": mechanical_power,
        "estimated_drive_input_power_w": input_power,
        "screw": {
            "lead_mm_per_revolution": lead_mm,
            "required_output_torque_nm": screw_torque,
            "required_screw_speed_rpm": screw_rpm,
            "note": "Torque estimate excludes screw preload, seal drag, support-bearing losses and critical-speed limits."
        },
        "pneumatic_cylinder": {
            "supply_pressure_bar": pressure_bar,
            "ideal_bore_mm": cylinder_bore_mm,
            "note": "Ideal extension-force bore; excludes return pressure, pressure drop, seal friction and rod-side area."
        },
        "assumptions": {
            "gravity": GRAVITY,
            "travel_axis_angle_definition": "degrees from horizontal",
            "friction_model": "Coulomb friction using the gravity-normal component only",
            "process_force_direction": "user-supplied force assumed to oppose motion",
            "service_factor_application": "multiplies the sum of inertial, process, friction and gravity loads",
        },
        "limitations": (
            "Preliminary actuator sizing only. Does not certify slider plates, guide rods, "
            "bushings, fasteners, core mounts, buckling, bending, contact stress, fatigue, "
            "thermal expansion, dynamic impact, motor/drive selection, or machine safety. "
            "Actual force and friction must be measured or independently validated."
        ),
    }


def create_slider_actuator_sizing_object(doc, core_obj, profile_obj,
                                         moving_mass_kg, process_resistance_n,
                                         friction_coefficient, travel_axis_angle_deg,
                                         service_factor, drive_efficiency,
                                         screw_lead_mm, cylinder_pressure_bar,
                                         additional_mass_kg=0.0,
                                         core_density_kg_m3=7800.0):
    """Create a persistent sizing report linked to the selected core and profile."""
    if doc is None or core_obj is None or not hasattr(core_obj, "Shape"):
        raise ValueError("A document and slider core with a valid shape are required.")
    shape = core_obj.Shape
    if shape.isNull() or not shape.isValid() or not shape.Solids:
        raise ValueError("Selected core must contain valid solid geometry.")
    extra_mass = _positive(additional_mass_kg, "Additional moving mass", True)
    density = _positive(core_density_kg_m3, "Core material density")
    geometry_mass = float(shape.Volume) * 1e-9 * density
    entered_mass = _positive(moving_mass_kg, "Moving mass", True)
    mass = geometry_mass + entered_mass + extra_mass

    if profile_obj is None:
        raise ValueError("A saved S-curve motion profile is required.")
    try:
        profile_data = json.loads(profile_obj.ProfileJSON)
        acceleration = float(profile_data["peak_acceleration"])
        velocity = float(profile_data["peak_velocity"])
    except Exception as exc:
        raise ValueError("Selected motion profile has invalid or missing profile data: {}".format(exc))
    if getattr(profile_obj, "CoreInsert", None) != core_obj:
        raise ValueError("The selected motion profile belongs to a different core.")

    result = calculate_slider_actuator_requirements(
        mass, acceleration, velocity, process_resistance_n,
        friction_coefficient, travel_axis_angle_deg, service_factor,
        drive_efficiency, screw_lead_mm, cylinder_pressure_bar)

    obj = doc.addObject("App::DocumentObjectGroup", "WaxMoldSliderActuatorSizing")
    obj.Label = "Slider actuator sizing — {}".format(core_obj.Label)
    properties = (
        ("CoreInsert", "App::PropertyLink", core_obj),
        ("MotionProfile", "App::PropertyLink", profile_obj),
        ("CoreGeometryMass", "App::PropertyFloat", geometry_mass),
        ("AdditionalMovingMass", "App::PropertyFloat", entered_mass + extra_mass),
        ("TotalMovingMass", "App::PropertyFloat", mass),
        ("RequiredLinearForce", "App::PropertyFloat", result["required_linear_actuator_force_n"]),
        ("MechanicalOutputPower", "App::PropertyFloat", result["mechanical_output_power_w"]),
        ("EstimatedDriveInputPower", "App::PropertyFloat", result["estimated_drive_input_power_w"]),
        ("ScrewOutputTorque", "App::PropertyFloat", result["screw"]["required_output_torque_nm"]),
        ("ScrewSpeed", "App::PropertyFloat", result["screw"]["required_screw_speed_rpm"]),
        ("IdealCylinderBore", "App::PropertyLength", result["pneumatic_cylinder"]["ideal_bore_mm"]),
        ("SizingReportJSON", "App::PropertyString", json.dumps(result, sort_keys=True)),
        ("SizingLimitations", "App::PropertyString", result["limitations"]),
    )
    for name, property_type, value in properties:
        obj.addProperty(property_type, name, "WaxMold Actuator Sizing")
        setattr(obj, name, value)
    doc.recompute()
    return obj, result
