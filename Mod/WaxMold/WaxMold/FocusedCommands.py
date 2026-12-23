"""Focused GUI commands: mold construction, feed channels and vent primitives."""
import os
import json
import FreeCAD as App
import FreeCADGui as Gui
from .analysis import analyze_shape, format_report
from .validation import validate_shape
from .draft_analysis import analyze_draft
from .parting import (create_parting_plane, create_silhouette_candidates,
                      propose_midplane, create_manual_parting_plane_from_face)
from .mold_blank import create_two_plate_blank
from .multi_piece_mold import create_multi_piece_mold_body
from .feed_system import make_cylindrical_feed
from .parting_optimizer import rank_planar_parting_candidates
from .undercut_analysis import analyze_undercuts, create_undercut_region_objects
from .step_export import export_step_components
from .feed_cad import (create_feed_network_feature, build_feed_network_shape, network_from_json,
                      create_vent_groove, vent_spec_from_json)
from .vent_screening import screen_shape_air_traps

_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "Resources", "icons", "tools")
try:
    from PySide import QtGui
except ImportError:
    from PySide6 import QtWidgets as QtGui


def _selected_part():
    selected = Gui.Selection.getSelection()
    if len(selected) != 1 or not hasattr(selected[0], "Shape"):
        raise ValueError("Select exactly one Part object containing a Shape.")
    return selected[0]


def _pull_direction():
    values = []
    for axis, default in (("X", 0.0), ("Y", 0.0), ("Z", 1.0)):
        value, ok = QtGui.QInputDialog.getDouble(None, "WaxMold",
            "Pull direction {}:".format(axis), default, -1e6, 1e6, 5)
        if not ok:
            return None
        values.append(value)
    vector = App.Vector(*values)
    if vector.Length <= 1e-9:
        raise ValueError("Pull direction cannot be zero.")
    return vector


def _number(label, default, minimum=0.001, maximum=1e9, decimals=3):
    value, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", label,
                                             default, minimum, maximum, decimals)
    if not ok:
        return None
    return value


def _report(title, lines):
    QtGui.QMessageBox.information(None, title, "\\n".join(lines))


class _Command:
    def IsActive(self):
        return App.ActiveDocument is not None

    def _run(self, callback):
        try:
            callback()
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold", str(exc))


class AnalyzePattern(_Command):
    def GetResources(self):
        return {"MenuText": "Inspect Pattern", "ToolTip": "Inspect selected pattern geometry", "Pixmap": os.path.join(_ROOT, "pattern-inspect.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        def run():
            obj = _selected_part()
            _report("WaxMold — Pattern", format_report(obj.Label, analyze_shape(obj.Shape)).splitlines())
        self._run(run)


class ValidatePattern(_Command):
    def GetResources(self):
        return {"MenuText": "Validate Pattern", "ToolTip": "Check B-rep validity and solid structure", "Pixmap": os.path.join(_ROOT, "shape-validation.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        def run():
            result = validate_shape(_selected_part().Shape)
            _report("WaxMold — Shape validation", ["Errors:"] + result["issues"] + ["Warnings:"] + result["warnings"] )
        self._run(run)


class AnalyzeDraft(_Command):
    def GetResources(self):
        return {"MenuText": "Draft Screening", "ToolTip": "Screen pattern faces for low draft", "Pixmap": os.path.join(_ROOT, "draft-angle.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        def run():
            obj = _selected_part()
            axis = _pull_direction()
            if axis is None: return
            minimum = _number("Minimum draft angle (degrees):", 1.0, 0.0, 89.9, 2)
            if minimum is None: return
            result = analyze_draft(obj.Shape, axis, minimum)
            _report("WaxMold — Draft screening", ["Faces: {}".format(result["face_count"]),
                "Low-draft face indices: {}".format(result["low_draft_faces"]), result["note"]])
        self._run(run)


class CreatePartingPlane(_Command):
    def GetResources(self):
        return {"MenuText": "Create Parting Plane", "ToolTip": "Create a user-positioned planar parting proposal", "Pixmap": os.path.join(_ROOT, "parting-plane.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        def run():
            obj = _selected_part(); axis = _pull_direction()
            if axis is None: return
            proposal = propose_midplane(obj.Shape, axis)
            low, high = proposal["projection_min"], proposal["projection_max"]
            offset = _number("Split offset from pull-side minimum (mm):", (high-low)*0.5, 0.001, high-low-0.001, 3)
            if offset is None: return
            create_parting_plane(App.ActiveDocument, obj.Shape, axis, offset=low+offset, source_pattern=obj)
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
        self._run(run)


class CreateManualPartingFace(_Command):
    def GetResources(self):
        return {"MenuText": "Use Selected Planar Face as Parting", "ToolTip": "Create a planar parting proposal from a selected pattern face", "Pixmap": os.path.join(_ROOT, "manual-parting-face.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and any(getattr(x, "SubObjects", None) for x in Gui.Selection.getSelectionEx())
    def Activated(self):
        def run():
            entries = Gui.Selection.getSelectionEx()
            if len(entries) != 1 or len(entries[0].SubObjects) != 1:
                raise ValueError("Select exactly one planar face in the 3D view.")
            entry = entries[0]; face = entry.SubObjects[0]
            index = int(entry.SubElementNames[0][4:]) - 1 if entry.SubElementNames and entry.SubElementNames[0].startswith("Face") else 0
            create_manual_parting_plane_from_face(App.ActiveDocument, entry.Object, face, face_index=index)
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
        self._run(run)


class FindSilhouette(_Command):
    def GetResources(self):
        return {"MenuText": "Find Parting Edge Candidates", "ToolTip": "Highlight edge-based parting candidates for review", "Pixmap": os.path.join(_ROOT, "silhouette-edges.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        def run():
            obj = _selected_part(); axis = _pull_direction()
            if axis is None: return
            _, details = create_silhouette_candidates(App.ActiveDocument, obj, axis)
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
            _report("WaxMold — Parting candidates", ["Candidate edges: {}".format(len(details)), "Screening only; review the highlighted edges and resulting split."])
        self._run(run)


class CreateTwoHalfMold(_Command):
    def GetResources(self):
        return {"MenuText": "Create Two-Half Mold Blank", "ToolTip": "Generate two mold halves around the selected pattern", "Pixmap": os.path.join(_ROOT, "mold-blank.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        def run():
            obj = _selected_part(); axis = _pull_direction()
            if axis is None: return
            margin = _number("Mold stock side margin (mm):", 20.0)
            if margin is None: return
            extra = _number("Extra stock thickness at each end (mm):", 20.0)
            if extra is None: return
            proposal = propose_midplane(obj.Shape, axis); depth = proposal["projection_max"]-proposal["projection_min"]
            split = _number("Split distance from pull-side minimum (mm):", depth*0.5, 0.001, depth-0.001)
            if split is None: return
            create_two_plate_blank(App.ActiveDocument, obj, axis, margin, extra, split_distance=split)
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().viewAxonometric(); Gui.activeDocument().activeView().fitAll()
        self._run(run)


class CreateMultiPieceMold(_Command):
    def GetResources(self):
        return {"MenuText": "Create Multi-Piece Mold", "ToolTip": "Partition mold stock using selected parting-plane proposals", "Pixmap": os.path.join(_ROOT, "multi-piece-mold.svg")}
    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) >= 2
    def Activated(self):
        def run():
            selected = Gui.Selection.getSelection()
            patterns = [x for x in selected if hasattr(x, "Shape") and len(x.Shape.Solids) == 1]
            planes = [x for x in selected if hasattr(x, "PlanePoint") and hasattr(x, "PullDirection")]
            if len(patterns) != 1 or not planes:
                raise ValueError("Select one pattern solid and one or more WaxMold parting-plane proposals.")
            axis = _pull_direction()
            if axis is None: return
            margin = _number("Mold stock side margin (mm):", 20.0)
            if margin is None: return
            extra = _number("Extra stock thickness (mm):", 20.0)
            if extra is None: return
            create_multi_piece_mold_body(App.ActiveDocument, patterns[0], planes, axis, margin, extra)
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
        self._run(run)


class CreateFeedPrimitive(_Command):
    def GetResources(self):
        return {"MenuText": "Create Sprue / Runner / Gate / Vent Segment", "ToolTip": "Create a parametric straight cylindrical feed or vent segment", "Pixmap": os.path.join(_ROOT, "polyline-feed.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None
    def Activated(self):
        def run():
            kind, ok = QtGui.QInputDialog.getItem(None, "WaxMold", "Component type:", ["Sprue", "Runner", "Gate", "Vent"], 1, False)
            if not ok: return
            radius = _number("Radius (mm):", 2.0)
            if radius is None: return
            length = _number("Length (mm):", 30.0)
            if length is None: return
            values = []
            for label, default in (("Base X (mm):",0.0),("Base Y (mm):",0.0),("Base Z (mm):",0.0),("Direction X:",0.0),("Direction Y:",0.0),("Direction Z:",1.0)):
                value = _number(label, default, -1e9, 1e9, 4)
                if value is None: return
                values.append(value)
            point = App.Vector(*values[:3]); direction = App.Vector(*values[3:])
            obj = make_cylindrical_feed(App.ActiveDocument, kind, radius, length, point, direction, kind)
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
            _report("WaxMold — Feed component", ["Created: {}".format(obj.Label), "This is a straight primitive only; connected curved route editing is a planned active-scope feature."])
        self._run(run)



class CreateConnectedFeedNetwork(_Command):
    def GetResources(self):
        return {"MenuText": "Create Connected Sprue / Runner / Gate Network", "ToolTip": "Create a connected curved/branched parametric feed network from editable JSON", "Pixmap": os.path.join(_ROOT, "polyline-feed.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None
    def Activated(self):
        def run():
            template = {
                "schema_version": 1, "network_id": "replace-with-unique-id", "revision": 1,
                "name": "Wax feed network", "coordinate_unit": "mm",
                "nodes": [
                    {"node_id": "sprue_in", "name": "Sprue inlet", "position": [0, 0, 0], "role": "inlet"},
                    {"node_id": "junction_1", "name": "Runner junction", "position": [0, 0, 30], "role": "junction"},
                    {"node_id": "gate_1", "name": "Gate 1", "position": [25, 0, 30], "role": "outlet"},
                    {"node_id": "gate_2", "name": "Gate 2", "position": [-25, 0, 30], "role": "outlet"},
                    {"node_id": "cavity_1", "name": "Cavity connection 1", "position": [35, 0, 30], "role": "cavity"},
                    {"node_id": "cavity_2", "name": "Cavity connection 2", "position": [-35, 0, 30], "role": "cavity"}
                ],
                "segments": [
                    {"segment_id": "sprue_1", "name": "Main sprue", "component_type": "sprue", "start_node_id": "sprue_in", "end_node_id": "junction_1", "centerline": [[0,0,0],[0,0,30]], "sections": [{"section_type": "circular", "dimensions": {"diameter": {"value": 8, "unit": "mm"}}}], "coordinate_unit": "mm"},
                    {"segment_id": "runner_1", "name": "Main runner", "component_type": "runner", "start_node_id": "junction_1", "end_node_id": "gate_1", "centerline": [[0,0,30],[10,0,30],[25,0,30]], "sections": [{"section_type": "circular", "dimensions": {"diameter": {"value": 6, "unit": "mm"}}}], "coordinate_unit": "mm"},
                    {"segment_id": "runner_2", "name": "Branch runner", "component_type": "runner", "start_node_id": "junction_1", "end_node_id": "gate_2", "centerline": [[0,0,30],[-10,0,30],[-25,0,30]], "sections": [{"section_type": "circular", "dimensions": {"diameter": {"value": 6, "unit": "mm"}}}], "coordinate_unit": "mm"},
                    {"segment_id": "gate_1_seg", "name": "Gate 1", "component_type": "gate", "start_node_id": "gate_1", "end_node_id": "cavity_1", "centerline": [[25,0,30],[35,0,30]], "sections": [{"section_type": "circular", "dimensions": {"diameter": {"value": 3, "unit": "mm"}}}], "coordinate_unit": "mm"},
                    {"segment_id": "gate_2_seg", "name": "Gate 2", "component_type": "gate", "start_node_id": "gate_2", "end_node_id": "cavity_2", "centerline": [[-25,0,30],[-35,0,30]], "sections": [{"section_type": "circular", "dimensions": {"diameter": {"value": 3, "unit": "mm"}}}], "coordinate_unit": "mm"}
                ]
            }
            raw, ok = QtGui.QInputDialog.getMultiLineText(None, "WaxMold — Feed network JSON", "Edit the complete network definition (mm coordinates; one Sprue and at least one Gate required):", json.dumps(template, indent=2))
            if not ok: return
            network = network_from_json(raw)
            selected = Gui.Selection.getSelection()
            if len(selected) > 2:
                raise ValueError("Select no object, one mold half, or two objects in order: mold half then cavity/pattern reference.")
            target = selected[0] if selected else None
            cavity = selected[1] if len(selected) == 2 else None
            obj = create_feed_network_feature(App.ActiveDocument, network, target_mold_object=target, cavity_object=cavity)
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
            audit = network.audit()
            _report("WaxMold — Connected feed network", ["Created: {}".format(obj.Label), "Nodes: {}".format(audit["node_count"]), "Segments: {}".format(audit["segment_count"]), "Route length: {:.3f} mm".format(audit["total_length_m"]*1000), "Theoretical section volume: {:.3f} mm³".format(audit["total_volume_m3"]*1e9), "CAD: one fused valid solid.", "Output mode: {}".format("subtractive mold channels; original mold preserved" if target else "standalone positive feed solid"), "Review branch bulbs, cavity intersections, wall clearances and process sizing before manufacture."])
        self._run(run)


class RebuildConnectedFeedNetwork(_Command):
    def GetResources(self):
        return {"MenuText": "Rebuild Selected Feed Network", "ToolTip": "Rebuild CAD from the selected editable NetworkJSON definition", "Pixmap": os.path.join(_ROOT, "polyline-feed.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1 and hasattr(Gui.Selection.getSelection()[0], "NetworkJSON") and hasattr(Gui.Selection.getSelection()[0], "SegmentCount")
    def Activated(self):
        def run():
            obj = Gui.Selection.getSelection()[0]
            network = network_from_json(str(obj.NetworkJSON))
            obj.touch()
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
        self._run(run)


class CreateVentGroove(_Command):
    def GetResources(self):
        return {"MenuText": "Create Vent Groove in Mold Half", "ToolTip": "Sweep a rectangular vent channel and cut it into the selected mold half", "Pixmap": os.path.join(_ROOT, "polyline-feed.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1 and hasattr(Gui.Selection.getSelection()[0], "Shape")
    def Activated(self):
        def run():
            template = {"name": "Vent 1", "points": [[0,0,0],[10,0,0],[20,5,0]], "surface_normal": [0,0,1], "width_mm": 0.8, "depth_mm": 0.15, "outlet_reaches_exterior": False, "boundary_tolerance_mm": 0.2}
            raw, ok = QtGui.QInputDialog.getMultiLineText(None, "WaxMold — Vent route JSON", "Edit the vent centerline in mm. Set outlet_reaches_exterior=true only after confirming the last point reaches the outside edge of this mold half:", json.dumps(template, indent=2))
            if not ok: return
            spec = vent_spec_from_json(raw)
            selected = Gui.Selection.getSelection()
            if len(selected) > 2:
                raise ValueError("Select the mold half, and optionally the cavity/pattern reference as the second object.")
            cavity = selected[1] if len(selected) == 2 else None
            obj, cutter = create_vent_groove(App.ActiveDocument, selected[0], spec["points"], spec["surface_normal"], spec["width_mm"], spec["depth_mm"], spec.get("outlet_reaches_exterior", False), spec.get("boundary_tolerance_mm", 0.2), spec.get("name", "Air vent"), cavity_object=cavity)
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
            _report("WaxMold — Vent groove", ["Created: {}".format(obj.Label), "Removed volume: {:.6f} mm³".format(float(obj.RemovedVolume.Value)), "Outlet edge distance: {:.4f} mm".format(float(obj.OutletEdgeDistance.Value)), "Source mold was not modified.", "This geometric check does not prove air evacuation or process adequacy."])
        self._run(run)


class ScreenLikelyAirTraps(_Command):
    def GetResources(self):
        return {"MenuText": "Screen Likely Air-Trap High Points", "ToolTip": "Rank upward-facing high-point faces as vent-location screening candidates", "Pixmap": os.path.join(_ROOT, "undercut-rays.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1 and hasattr(Gui.Selection.getSelection()[0], "Shape")
    def Activated(self):
        def run():
            obj = _selected_part()
            axis = _pull_direction()
            if axis is None: return
            count, ok = QtGui.QInputDialog.getInt(None, "WaxMold", "Maximum high-point candidates:", 20, 1, 200, 1)
            if not ok: return
            group, ranked = screen_shape_air_traps(App.ActiveDocument, obj, (axis.x, axis.y, axis.z), count)
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
            _report("WaxMold — Air-trap screening", ["Candidates: {}".format(len(ranked)), "Markers: {}".format(group.Label), "These are geometric high-point candidates only. They are not predictions of trapped air; inspect the actual fill direction, cavity, parting surface and vent outlet."])
        self._run(run)

class CreateAutoPartingCandidates(_Command):
    def GetResources(self):
        return {"MenuText": "Rank Automatic Parting Candidates", "ToolTip": "Generate and rank planar split candidates for review", "Pixmap": os.path.join(_ROOT, "parting-ranking.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        def run():
            obj = _selected_part(); axis = _pull_direction()
            if axis is None: return
            count, ok = QtGui.QInputDialog.getInt(None, "WaxMold", "Number of planar candidates:",  9, 1, 200, 1)
            if not ok: return
            created, ranked = rank_planar_parting_candidates(App.ActiveDocument, obj, axis, count)
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
            _report("WaxMold — Parting ranking", ["Candidates generated: {}".format(len(created)), "Best screening score: {:.5f}".format(ranked[0]["score"]), "Ranking is heuristic; inspect each proposal."])
        self._run(run)


class AnalyzePatternUndercuts(_Command):
    def GetResources(self):
        return {"MenuText": "Screen Potential Undercuts", "ToolTip": "Flag potential side-action regions for mold review", "Pixmap": os.path.join(_ROOT, "undercut-rays.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        def run():
            obj = _selected_part(); axis = _pull_direction()
            if axis is None: return
            divisions, ok = QtGui.QInputDialog.getInt(None, "WaxMold", "Samples per face axis:", 5, 2, 15, 1)
            if not ok: return
            result = analyze_undercuts(obj.Shape, axis, divisions)
            created = create_undercut_region_objects(App.ActiveDocument, obj, result) if result["potential_side_action_faces"] else []
            App.ActiveDocument.recompute(); Gui.activeDocument().activeView().fitAll()
            _report("WaxMold — Undercut screening", ["Potential faces: {}".format(result["potential_side_action_faces"]), "Connected review regions: {}".format(len(created)), result["note"]])
        self._run(run)


class ExportSelectedSTEP(_Command):
    def GetResources(self):
        return {"MenuText": "Export Selected Mold / Feed Components to STEP", "ToolTip": "Export selected solid components without overwriting an existing file", "Pixmap": os.path.join(_ROOT, "step-export.svg")}
    def IsActive(self):
        return App.ActiveDocument is not None and bool(Gui.Selection.getSelection())
    def Activated(self):
        def run():
            path, _ = QtGui.QFileDialog.getSaveFileName(None, "Export WaxMold components", "", "STEP files (*.step *.stp)")
            if not path: return
            if not path.lower().endswith((".step", ".stp")): path += ".step"
            output, objects = export_step_components(Gui.Selection.getSelection(), path)
            _report("WaxMold — STEP export", ["Exported {} solid component(s).".format(len(objects)), output])
        self._run(run)


for name, command in [
    ("WaxMold_InspectPattern", AnalyzePattern()),
    ("WaxMold_ValidatePattern", ValidatePattern()),
    ("WaxMold_AnalyzeDraft", AnalyzeDraft()),
    ("WaxMold_CreatePartingPlane", CreatePartingPlane()),
    ("WaxMold_CreateManualPartingFace", CreateManualPartingFace()),
    ("WaxMold_FindSilhouette", FindSilhouette()),
    ("WaxMold_RankPartingCandidates", CreateAutoPartingCandidates()),
    ("WaxMold_ScreenUndercuts", AnalyzePatternUndercuts()),
    ("WaxMold_CreateTwoHalfMold", CreateTwoHalfMold()),
    ("WaxMold_CreateMultiPieceMold", CreateMultiPieceMold()),
    ("WaxMold_CreateFeedPrimitive", CreateFeedPrimitive()),
    ("WaxMold_CreateFeedNetwork", CreateConnectedFeedNetwork()),
    ("WaxMold_RebuildFeedNetwork", RebuildConnectedFeedNetwork()),
    ("WaxMold_CreateVentGroove", CreateVentGroove()),
    ("WaxMold_ScreenAirTraps", ScreenLikelyAirTraps()),
    ("WaxMold_ExportSTEP", ExportSelectedSTEP()),
]:
    Gui.addCommand(name, command)

