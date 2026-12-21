"""Parametric wax-feed component geometry helpers."""
import FreeCAD as App
import Part


def make_cylindrical_feed(doc, name, radius, length, base_point, direction,
                          component_type="Sprue"):
    """Create a standalone cylindrical feed component for layout planning."""
    radius = float(radius)
    length = float(length)
    axis = App.Vector(direction.x, direction.y, direction.z)
    if radius <= 0 or length <= 0:
        raise ValueError("Feed radius and length must be greater than zero.")
    if axis.Length <= 1e-9:
        raise ValueError("Feed direction must be non-zero.")
    if component_type not in ("Sprue", "Runner", "Gate", "Vent"):
        raise ValueError("Unsupported feed component type.")
    axis.normalize()
    shape = Part.makeCylinder(radius, length, base_point, axis)
    obj = doc.addObject("Part::Feature", "WaxMold" + component_type)
    obj.Label = "{} — {}".format(component_type, name)
    obj.Shape = shape
    obj.addProperty("App::PropertyString", "ComponentType", "WaxMold")
    obj.ComponentType = component_type
    obj.addProperty("App::PropertyLength", "NominalRadius", "WaxMold")
    obj.NominalRadius = radius
    obj.addProperty("App::PropertyLength", "NominalLength", "WaxMold")
    obj.NominalLength = length
    obj.addProperty("App::PropertyVector", "AxisDirection", "WaxMold")
    obj.AxisDirection = axis
    return obj
