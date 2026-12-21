"""STEP export helpers for independent slider assembly components."""
import os


def collect_step_components(selected_objects):
    """Expand selected document groups into unique, valid solid leaf objects.

    The returned objects are the original document objects. No source Shape,
    Placement, visibility or group membership is changed.
    """
    components = []
    seen = set()

    def visit(obj):
        if obj is None:
            return
        name = getattr(obj, "Name", None)
        if name and name in seen:
            return
        if name:
            seen.add(name)
        children = getattr(obj, "Group", None)
        if children is not None:
            for child in children:
                visit(child)
            return
        if not hasattr(obj, "Shape"):
            return
        shape = obj.Shape
        if shape is None or shape.isNull() or not shape.isValid():
            raise ValueError("Selected component '{}' has invalid geometry.".format(
                getattr(obj, "Label", getattr(obj, "Name", "unnamed"))))
        if not shape.Solids:
            raise ValueError("Selected component '{}' does not contain a solid.".format(
                getattr(obj, "Label", getattr(obj, "Name", "unnamed"))))
        components.append(obj)

    for selected in selected_objects or []:
        visit(selected)
    if not components:
        raise ValueError("Select one or more solid components or assembly groups.")
    return components


def export_step_components(selected_objects, filepath):
    """Export selected solid components as separate STEP entities.

    Part.export receives the original objects as a list, preserving component
    separation in the STEP transfer. The destination is never silently
    overwritten by this helper; callers must confirm replacement first.
    """
    import Part

    path = os.path.abspath(os.path.expanduser(str(filepath)))
    if not path.lower().endswith((".step", ".stp")):
        raise ValueError("STEP filename must end in .step or .stp.")
    if os.path.exists(path):
        raise ValueError("Destination already exists; choose another name or remove it explicitly.")
    components = collect_step_components(selected_objects)
    Part.export(components, path)
    if not os.path.isfile(path) or os.path.getsize(path) <= 0:
        raise RuntimeError("STEP exporter did not create a non-empty file.")
    return path, components
