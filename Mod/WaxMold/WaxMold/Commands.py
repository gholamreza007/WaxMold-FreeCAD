"""GUI commands for the initial WaxMold workbench."""
import FreeCAD as App
import FreeCADGui as Gui
from .analysis import analyze_shape, format_report
from .validation import validate_shape
from .mold_blank import create_two_plate_blank

try:
    from PySide import QtGui
except ImportError:
    from PySide6 import QtWidgets as QtGui


def _selected_part():
    selection = Gui.Selection.getSelection()
    if len(selection) != 1:
        raise ValueError("Please select exactly one object.")
    obj = selection[0]
    if not hasattr(obj, "Shape"):
        raise ValueError("Selected object does not contain a Part Shape.")
    return obj


class AnalyzePatternCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Pattern",
                "ToolTip": "Analyze the selected pattern geometry",
                "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            report = format_report(obj.Label, analyze_shape(obj.Shape))
            QtGui.QMessageBox.information(None, "WaxMold — Analysis", report)
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold", str(exc))


class ValidateShapeCommand:
    def GetResources(self):
        return {"MenuText": "Validate Shape",
                "ToolTip": "Run basic B-rep and solid checks",
                "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            result = validate_shape(obj.Shape)
            lines = ["WaxMold — Validation", "Object: {}".format(obj.Label)]
            lines += ["ERROR: " + x for x in result["issues"]]
            lines += ["WARNING: " + x for x in result["warnings"]]
            QtGui.QMessageBox.information(None, "WaxMold — Validation", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold", str(exc))


class CreateMoldBlankCommand:
    def GetResources(self):
        return {"MenuText": "Create Experimental Mold Blank",
                "ToolTip": "Create a simple two-plate blank by global Z split",
                "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            margin, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "XY clearance / margin (mm):", 20.0, 0.1, 5000.0, 1)
            if not ok:
                return
            thickness, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Extra plate thickness beyond pattern (mm):", 20.0, 0.1, 5000.0, 1)
            if not ok:
                return
            group, lower, upper = create_two_plate_blank(
                App.ActiveDocument, obj, margin, thickness)
            Gui.activeDocument().activeView().viewAxonometric()
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold",
                "Experimental plates created. This result is not a production-ready mold.\n"
                "Review the split, cavity, clearances and all Boolean faces before use.")
        except Exception as exc:
            QtGui.QMessageBox.critical(None, "WaxMold", str(exc))


Gui.addCommand("WaxMold_AnalyzePattern", AnalyzePatternCommand())
Gui.addCommand("WaxMold_ValidateShape", ValidateShapeCommand())
Gui.addCommand("WaxMold_CreateMoldBlank", CreateMoldBlankCommand())
