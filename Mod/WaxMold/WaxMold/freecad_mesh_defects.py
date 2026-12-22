"""FreeCAD visualization adapter for localized tetrahedral mesh defects.

The adapter creates selectable diagnostic face compounds. It never edits the
source mesh and deliberately avoids claiming a repaired or re-meshed result.
"""
import json


def _tetra_surface(points, Part, App):
    faces = []
    for indices in ((0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3)):
        vertices = [App.Vector(*points[index]) for index in indices]
        wire = Part.makePolygon(vertices + [vertices[0]])
        faces.append(Part.Face(wire))
    return Part.makeCompound(faces)


def create_mesh_defect_visualization(document, source_object, defect_report,
                                     node_coordinates, element_connectivity,
                                     coordinate_unit="mm"):
    """Create one selectable FreeCAD object per defective element.

    defect_report is a MeshDefectReport or its to_dict() result.
    element_connectivity maps integer element tags to node-tag sequences.
    Coordinates must already be in the source object's world coordinate frame.
    """
    if document is None or source_object is None:
        raise ValueError("A document and source object are required.")
    if not coordinate_unit or not str(coordinate_unit).strip():
        raise ValueError("An explicit coordinate unit is required.")
    report = (defect_report.to_dict() if hasattr(defect_report, "to_dict")
              else defect_report)
    if not isinstance(report, dict) or "defects" not in report:
        raise TypeError("defect_report must be a MeshDefectReport or report dictionary.")

    import FreeCAD as App
    import Part

    group = document.addObject("App::DocumentObjectGroup", "MeshDefectReview")
    group.Label = "Mesh Defect Review — {}".format(source_object.Label)
    group.addProperty("App::PropertyLink", "SourceMesh", "WaxMold")
    group.SourceMesh = source_object
    group.addProperty("App::PropertyString", "CoordinateUnit", "WaxMold")
    group.CoordinateUnit = str(coordinate_unit)
    group.addProperty("App::PropertyInteger", "DefectCount", "WaxMold")
    group.DefectCount = len(report["defects"])
    group.addProperty("App::PropertyString", "ReportJSON", "WaxMold")
    group.ReportJSON = json.dumps(report, sort_keys=True)

    created = []
    try:
        for defect in report["defects"]:
            tag = int(defect["element_tag"])
            cell = element_connectivity.get(tag)
            if cell is None or len(cell) not in (4, 10):
                raise ValueError("Missing or unsupported connectivity for element {}.".format(tag))
            corner_tags = [int(value) for value in cell[:4]]
            try:
                points = [tuple(float(v) for v in node_coordinates[node])
                          for node in corner_tags]
            except KeyError as exc:
                raise ValueError("Missing node coordinate for element {}: {}".format(tag, exc))
            if any(len(point) != 3 for point in points):
                raise ValueError("Node coordinates must be 3D.")
            shape = _tetra_surface(points, Part, App)
            obj = document.addObject("Part::Feature", "DefectElement{}".format(tag))
            obj.Label = "Defect Element {} — {}".format(
                tag, ", ".join(defect.get("reasons", [])))
            obj.Shape = shape
            obj.addProperty("App::PropertyInteger", "ElementTag", "WaxMold")
            obj.ElementTag = tag
            obj.addProperty("App::PropertyString", "DefectReasons", "WaxMold")
            obj.DefectReasons = json.dumps(defect.get("reasons", []))
            obj.addProperty("App::PropertyString", "DefectMetricsJSON", "WaxMold")
            obj.DefectMetricsJSON = json.dumps(defect, sort_keys=True)
            obj.addProperty("App::PropertyLink", "SourceMesh", "WaxMold")
            obj.SourceMesh = source_object
            group.addObject(obj)
            if hasattr(obj, "ViewObject"):
                obj.ViewObject.ShapeColor = (1.0, 0.12, 0.08)
                obj.ViewObject.LineColor = (0.35, 0.02, 0.02)
                obj.ViewObject.Transparency = 12
                obj.ViewObject.DisplayMode = "Flat Lines"
            created.append(obj)
        if hasattr(group, "ViewObject"):
            group.ViewObject.Visibility = True
        document.recompute()
        return group, created
    except Exception:
        for obj in reversed(created):
            try:
                document.removeObject(obj.Name)
            except Exception:
                pass
        try:
            document.removeObject(group.Name)
        except Exception:
            pass
        raise
