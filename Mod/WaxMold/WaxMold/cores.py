"""Core/side-action planning data structures.

This module deliberately records design intent without pretending to infer
moving-core geometry automatically.
"""
import FreeCAD as App


def validate_core_spec(name, travel, direction, clearance=0.2):
    label = str(name).strip()
    if not label:
        raise ValueError("Core name cannot be empty.")
    vector = App.Vector(direction.x, direction.y, direction.z)
    if vector.Length <= 1e-9:
        raise ValueError("Core travel direction must be non-zero.")
    vector.normalize()
    travel = float(travel)
    clearance = float(clearance)
    if travel <= 0:
        raise ValueError("Core travel must be greater than zero.")
    if clearance < 0:
        raise ValueError("Clearance cannot be negative.")
    return {"name": label, "travel": travel, "direction": vector,
            "clearance": clearance}


def add_core_plan_object(doc, spec, action_type="SideCore"):
    if action_type not in ("SideCore", "Slider", "Lifter", "MovingCore"):
        raise ValueError("Unsupported core action type.")
    obj = doc.addObject("App::FeaturePython", "WaxMold" + action_type)
    obj.Label = "{} — {}".format(action_type, spec["name"])
    obj.addProperty("App::PropertyString", "ActionType", "WaxMold")
    obj.ActionType = action_type
    obj.addProperty("App::PropertyLength", "Travel", "WaxMold")
    obj.Travel = spec["travel"]
    obj.addProperty("App::PropertyVector", "TravelDirection", "WaxMold")
    obj.TravelDirection = spec["direction"]
    obj.addProperty("App::PropertyLength", "Clearance", "WaxMold")
    obj.Clearance = spec["clearance"]
    obj.addProperty("App::PropertyString", "PlanningStatus", "WaxMold")
    obj.PlanningStatus = "Planning placeholder — geometry and collision checks pending"
    return obj
