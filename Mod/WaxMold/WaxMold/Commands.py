"""GUI commands for the WaxMold workbench."""
import math
import FreeCAD as App
import FreeCADGui as Gui
from .analysis import analyze_shape, format_report
from .cam_planner import create_tool_definition, build_integrated_cam_plan, TOOL_KINDS
from .validation import validate_shape
from .draft_analysis import analyze_draft
from .parting import create_parting_plane, create_silhouette_candidates, propose_midplane
from .mold_blank import create_two_plate_blank
from .undercut_analysis import analyze_undercuts, create_undercut_region_objects
from .core_geometry import (create_planar_face_core, analyze_swept_envelope,
                            create_slider_guide_rods, create_slider_rear_retainer_plate, create_slider_carriage_plate,
                            create_slider_guide_bushings,
                            create_slider_stop_collars,
                            create_split_slider_stop_collars,
                            create_core_mount_carriage,
                            create_core_mount_flange,
                            create_core_mount_fasteners,
                            analyze_slider_assembly_motion,
                            analyze_slider_hardware_interference,
                            analyze_slider_guide_alignment,
                            analyze_core_mount_fastener_fit,
                            analyze_core_mount_socket_access,
                            analyze_assembly_service_sequence,
                            analyze_core_removal_serviceability,
                            analyze_planar_machining_access,
                            create_helical_flute_centerline_preview,
                            create_helical_fluted_cutter,
                            create_conservative_tool_collision_envelope,
                            create_conservative_tool_assembly_envelope,
                            analyze_tool_assembly_approach_sweep,
                            analyze_tool_assembly_polyline_sweep,
                            analyze_tool_assembly_pose_sequence,
                            analyze_tool_assembly_rotary_sweep,
                            analyze_helical_fluted_cutter,
                            analyze_planar_machining_directions,
                            analyze_cylindrical_machining_features,
                            analyze_narrow_machining_gaps,
                            analyze_internal_radius_candidates,
                            create_slider_motion_setup,
                            create_slider_assembly_snapshot,
                            create_slider_motion_state_snapshots,
                            create_slider_motion_preview)
from .machining_suite import analyze_comprehensive_machining
from .pull_direction import project_bbox_corners
from .step_export import export_step_components

try:
    from PySide import QtGui, QtCore
except ImportError:
    from PySide6 import QtWidgets as QtGui
    from PySide6 import QtCore


def _selected_part():
    selection = Gui.Selection.getSelection()
    if len(selection) != 1:
        raise ValueError("Please select exactly one object.")
    obj = selection[0]
    if not hasattr(obj, "Shape"):
        raise ValueError("Selected object does not contain a Part Shape.")
    return obj


def _ask_pull_direction():
    x, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Pull direction X:", 0.0, -1e6, 1e6, 3)
    if not ok:
        return None
    y, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Pull direction Y:", 0.0, -1e6, 1e6, 3)
    if not ok:
        return None
    z, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Pull direction Z:", 1.0, -1e6, 1e6, 3)
    if not ok:
        return None
    vector = App.Vector(x, y, z)
    if vector.Length <= 1e-9:
        raise ValueError("Pull direction cannot be the zero vector.")
    return vector


class AnalyzePatternCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Pattern", "ToolTip": "Analyze the selected pattern geometry", "Pixmap": ""}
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
        return {"MenuText": "Validate Shape", "ToolTip": "Run basic B-rep and solid checks", "Pixmap": ""}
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


class AnalyzeDraftCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Draft", "ToolTip": "Screen face orientation and low-draft candidates", "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            minimum, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Minimum draft angle (degrees):", 1.0, 0.0, 89.9, 1)
            if not ok:
                return
            result = analyze_draft(obj.Shape, direction, minimum)
            lines = ["WaxMold — Draft screening", "Object: {}".format(obj.Label),
                     "Faces checked: {}".format(result["face_count"]),
                     "Normal samples: {}".format(result.get("sample_count", "n/a")),
                     "Low-draft face indices: {}".format(", ".join(str(i) for i in result["low_draft_faces"]) or "None"),
                     "", result["note"]]
            QtGui.QMessageBox.information(None, "WaxMold — Draft", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold", str(exc))


class CreatePartingPlaneCommand:
    def GetResources(self):
        return {"MenuText": "Create Parting Plane Proposal", "ToolTip": "Create a reviewable bounding-box mid-projection plane", "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            projection = propose_midplane(obj.Shape, direction)
            projection_min, projection_max = projection["projection_min"], projection["projection_max"]
            projected_depth = projection_max - projection_min
            distance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Plane distance from pull-side minimum (mm):",
                projected_depth * 0.5, 0.001, max(projected_depth - 0.001, 0.002), 3)
            if not ok:
                return
            create_parting_plane(App.ActiveDocument, obj.Shape, direction,
                                 offset=projection_min + distance, source_pattern=obj)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(None, "WaxMold", "A user-positioned plane perpendicular to the pull direction was created. Its position is recorded in document properties. This is a planar proposal, not an optimized parting surface.")
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold", str(exc))


class CreateSilhouetteCandidatesCommand:
    def GetResources(self):
        return {"MenuText": "Find Silhouette Edge Candidates",
                "ToolTip": "Highlight B-rep edges classified from adjacent face normals",
                "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            result, details = create_silhouette_candidates(App.ActiveDocument, obj, direction)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Silhouette",
                "Candidate edges: {}\
\
These are B-rep edge candidates based on adjacent-face normals. Curved-face silhouette curves and an optimal parting line are not solved; inspect the highlighted edges.".format(len(details)))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Silhouette", str(exc))


class CreateMoldBlankCommand:
    def GetResources(self):
        return {"MenuText": "Create Experimental Mold Blank", "ToolTip": "Create a two-plate prototype normal to a chosen pull direction", "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            margin, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Local X/Y clearance / margin (mm):", 20.0, 0.1, 5000.0, 1)
            if not ok:
                return
            thickness, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Extra plate thickness beyond pattern (mm):", 20.0, 0.1, 5000.0, 1)
            if not ok:
                return
            projection = propose_midplane(obj.Shape, direction)
            projection_min, projection_max = projection["projection_min"], projection["projection_max"]
            pattern_depth = projection_max - projection_min
            split_distance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Split distance from pull-side minimum (mm):",
                pattern_depth * 0.5, 0.001, max(pattern_depth - 0.001, 0.002), 3)
            if not ok:
                return
            create_two_plate_blank(App.ActiveDocument, obj, direction, margin,
                                   thickness, 0.5, split_distance=split_distance)
            Gui.activeDocument().activeView().viewAxonometric()
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(None, "WaxMold", "Two mold halves created with separate pattern-half cuts. Split distance is measured from the minimum coordinate in the local pull frame. The plane remains perpendicular to the pull direction; inspect cavity continuity, clearances and mold opening.")
        except Exception as exc:
            QtGui.QMessageBox.critical(None, "WaxMold", str(exc))


class CreateMoldBlankFromPartingPlaneCommand:
    def GetResources(self):
        return {"MenuText": "Create Mold Blank from Parting Plane", "ToolTip": "Generate mold halves using a selected WaxMold parting-plane proposal", "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 2
    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            plane = next((item for item in selected if hasattr(item, "DistanceFromProjectionMinimum")), None)
            pattern = next((item for item in selected if item is not plane and hasattr(item, "Shape")), None)
            if plane is None or pattern is None:
                raise ValueError("Select exactly one pattern and one WaxMold parting-plane proposal.")
            direction = plane.PullDirection
            margin, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Local X/Y clearance / margin (mm):", 20.0, 0.1, 5000.0, 1)
            if not ok:
                return
            thickness, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Extra plate thickness beyond pattern (mm):", 20.0, 0.1, 5000.0, 1)
            if not ok:
                return
            create_two_plate_blank(App.ActiveDocument, pattern, direction, margin, thickness,
                                   parting_plane_obj=plane)
            Gui.activeDocument().activeView().viewAxonometric()
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(None, "WaxMold", "Mold halves generated using the selected parting-plane offset. The split is still planar and perpendicular to pull; inspect the result before use.")
        except Exception as exc:
            QtGui.QMessageBox.critical(None, "WaxMold", str(exc))


class AnalyzeUndercutsCommand:
    def GetResources(self):
        return {"MenuText": "Screen Potential Undercuts", "ToolTip": "Run directional ray-occlusion screening on the selected pattern", "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            divisions, ok = QtGui.QInputDialog.getInt(None, "WaxMold", "Samples per face axis:", 5, 2, 12, 1)
            if not ok:
                return
            result = analyze_undercuts(obj.Shape, direction, divisions)
            region_objects = []
            if result["potential_side_action_faces"]:
                region_objects = create_undercut_region_objects(App.ActiveDocument, obj, result)
                Gui.activeDocument().activeView().fitAll()
            faces = ", ".join(str(i) for i in result["potential_side_action_faces"]) or "None"
            report = ["WaxMold — Directional undercut screening", "Object: {}".format(obj.Label),
                      "Faces checked: {}".format(result["face_count"]),
                      "Ray samples: {}".format(result["sample_count"]),
                      "Potential side-action faces: {}".format(faces),
                      "Connected candidate regions: {}".format(len(region_objects))]
            for region in region_objects:
                vector = region.ProposedTravelDirection
                direction_text = ("({:.3f}, {:.3f}, {:.3f})".format(
                    vector.x, vector.y, vector.z)
                    if region.DirectionAssessment == "review-direction-only"
                    else "Not proposed")
                report.append(
                    "Region {}: faces [{}], area {:.3f} mm²; direction {}; status {}".format(
                        region.RegionId, region.CandidateFaceIndices, region.AreaMm2,
                        direction_text, region.DirectionAssessment))
            report.extend(["", result["note"]])
            QtGui.QMessageBox.information(None, "WaxMold — Undercut", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold", str(exc))


class CreatePlanarCoreCommand:
    def GetResources(self):
        return {"MenuText": "Create Core from Selected Face", "ToolTip": "Extrude a planar selected face into a core insert and travel envelope", "Pixmap": ""}
    def IsActive(self):
        if App.ActiveDocument is None:
            return False
        return any(getattr(item, "SubObjects", None) for item in Gui.Selection.getSelectionEx())
    def Activated(self):
        try:
            selected = Gui.Selection.getSelectionEx()
            if len(selected) != 1 or len(selected[0].SubObjects) != 1:
                raise ValueError("Select exactly one face (not the whole solid) in the 3D view.")
            entry = selected[0]
            face = entry.SubObjects[0]
            source = entry.Object
            if not hasattr(face, "Surface"):
                raise ValueError("The selected subelement is not a face.")
            direction = _ask_pull_direction()
            if direction is None:
                return
            depth, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Core insert depth (mm):", 20.0, 0.1, 5000.0, 2)
            if not ok:
                return
            travel, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Core retraction travel (mm):", 15.0, 0.1, 5000.0, 2)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Initial face clearance (mm):", 0.2, 0.0, 100.0, 3)
            if not ok:
                return
            core, envelope = create_planar_face_core(App.ActiveDocument, source, face, direction, depth, travel, clearance, source.Label)
            Gui.Selection.clearSelection()
            Gui.activeDocument().activeView().viewAxonometric()
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(None, "WaxMold", "Core insert and swept travel envelope created. This is a planar-prism proposal. Travel check: {}. Add shutoffs, guides and retainers before manufacture.".format(core.TravelCheck))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core", str(exc))




class AnalyzeCoreTravelCommand:
    def GetResources(self):
        return {"MenuText": "Check Core Travel vs Obstacles",
                "ToolTip": "Check a selected core travel envelope against selected obstacle solids",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            envelopes = [item for item in selected
                         if hasattr(item, "EnvelopeMeaning") and hasattr(item, "Shape")]
            if len(envelopes) != 1:
                raise ValueError("Select exactly one WaxMold core travel envelope and at least one obstacle solid.")
            envelope = envelopes[0]
            obstacles = [item for item in selected
                         if item is not envelope and hasattr(item, "Shape")]
            if not obstacles:
                raise ValueError("Select at least one obstacle solid in addition to the travel envelope.")
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Required minimum clearance (mm):",
                0.2, 0.0, 1000.0, 3)
            if not ok:
                return
            reports = analyze_swept_envelope(
                envelope.Shape, [(item.Label, item.Shape) for item in obstacles],
                clearance)
            lines = ["Core travel envelope: {}".format(envelope.Label),
                     "Required clearance: {:.3f} mm".format(clearance)]
            for item in reports:
                distance = ("unknown" if item["distance"] is None
                            else "{:.4f} mm".format(item["distance"]))
                lines.append("{}: {} | collision volume {:.6g} mm³ | distance {}".format(
                    item["label"], item["status"], item["collision_volume"], distance))
            lines.append("")
            lines.append("This check covers only the selected obstacle shapes and the stored swept envelope.")
            QtGui.QMessageBox.information(
                None, "WaxMold — Core travel check", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core travel", str(exc))




class CreateSliderGuideRodsCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Guide Rod Layout",
                "ToolTip": "Create conceptual guide-rod envelopes for a generated slider core",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            core = _selected_part()
            diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Guide rod diameter (mm):", 6.0, 0.1, 500.0, 2)
            if not ok:
                return
            margin, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Lateral clearance from core envelope (mm):",
                2.0, 0.01, 500.0, 2)
            if not ok:
                return
            engagement, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Guide engagement beyond core length (mm):",
                15.0, 0.1, 5000.0, 2)
            if not ok:
                return
            group, rods = create_slider_guide_rods(
                App.ActiveDocument, core, diameter, margin, engagement)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider guides",
                "Created {} conceptual guide-rod envelopes.\
{}\
These are layout references only; design mating bores, bushings, "
                "support plates and fasteners separately.".format(
                    len(rods), group.GuideStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Slider guides", str(exc))




class CreateSliderRearRetainerCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Rear Retainer Plate",
                "ToolTip": "Create a conceptual rear cross-plate for a slider guide layout",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "GuideAxis"):
                raise ValueError("Select exactly one WaxMold slider guide-rod layout group.")
            layout = selected[0]
            thickness, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Retainer plate thickness (mm):",
                10.0, 0.1, 1000.0, 2)
            if not ok:
                return
            side_margin, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Side margin beyond guide rods (mm):",
                5.0, 0.1, 1000.0, 2)
            if not ok:
                return
            vertical_margin, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Vertical margin around core (mm):",
                5.0, 0.1, 1000.0, 2)
            if not ok:
                return
            plate = create_slider_rear_retainer_plate(
                App.ActiveDocument, layout, thickness, side_margin, vertical_margin)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider retainer",
                "Created rear retainer plate: {:.2f} × {:.2f} × {:.2f} mm.\
{}"
                .format(plate.PlateWidth.Value, plate.PlateHeight.Value,
                        plate.PlateThickness.Value, plate.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Slider retainer", str(exc))


Gui.addCommand("WaxMold_CreateSliderRearRetainer", CreateSliderRearRetainerCommand())

Gui.addCommand("WaxMold_CreateSliderGuideRods", CreateSliderGuideRodsCommand())

Gui.addCommand("WaxMold_AnalyzeCoreTravel", AnalyzeCoreTravelCommand())

Gui.addCommand("WaxMold_CreatePlanarCore", CreatePlanarCoreCommand())
Gui.addCommand("WaxMold_AnalyzeUndercuts", AnalyzeUndercutsCommand())
Gui.addCommand("WaxMold_AnalyzePattern", AnalyzePatternCommand())
Gui.addCommand("WaxMold_ValidateShape", ValidateShapeCommand())
Gui.addCommand("WaxMold_AnalyzeDraft", AnalyzeDraftCommand())
Gui.addCommand("WaxMold_CreatePartingPlane", CreatePartingPlaneCommand())
Gui.addCommand("WaxMold_CreateSilhouetteCandidates", CreateSilhouetteCandidatesCommand())
Gui.addCommand("WaxMold_CreateMoldBlank", CreateMoldBlankCommand())
Gui.addCommand("WaxMold_CreateMoldBlankFromPartingPlane", CreateMoldBlankFromPartingPlaneCommand())


class CreateSliderCarriageCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Carriage Plate",
                "ToolTip": "Create a conceptual carriage plate with two guide bores",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "GuideAxis"):
                raise ValueError("Select exactly one WaxMold slider guide-rod layout group.")
            layout = selected[0]
            thickness, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Carriage plate thickness (mm):", 12.0, 0.1, 1000.0, 2)
            if not ok: return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Radial clearance around each guide rod (mm):",
                0.1, 0.0, 20.0, 3)
            if not ok: return
            side, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Side margin beyond guide bores (mm):", 5.0, 0.1, 1000.0, 2)
            if not ok: return
            vertical, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Vertical margin around core (mm):", 5.0, 0.1, 1000.0, 2)
            if not ok: return
            offset, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Axial offset beyond core end (mm):", 0.0, 0.0, 1000.0, 2)
            if not ok: return
            carriage = create_slider_carriage_plate(
                App.ActiveDocument, layout, thickness, clearance, side, vertical, offset)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider carriage",
                "Created carriage plate with {} guide bores. Bore diameter: {:.3f} mm.\
{}"
                .format(carriage.GuideBoreCount, carriage.BoreDiameter.Value,
                        carriage.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Slider carriage", str(exc))


Gui.addCommand("WaxMold_CreateSliderCarriage", CreateSliderCarriageCommand())


class CreateSliderGuideBushingsCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Guide Bushings",
                "ToolTip": "Create two conceptual plain bushings for the carriage guide bores",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "BoreDiameter"):
                raise ValueError("Select exactly one WaxMold slider carriage plate.")
            carriage = selected[0]
            inner_clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Radial running clearance to guide rod (mm):",
                0.05, 0.0, 10.0, 3)
            if not ok: return
            outer_clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Radial clearance to carriage bore (mm):",
                0.05, 0.0, 10.0, 3)
            if not ok: return
            extension, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Bushing extension beyond each plate face (mm):",
                0.0, 0.0, 500.0, 2)
            if not ok: return
            group, bushings = create_slider_guide_bushings(
                App.ActiveDocument, carriage, inner_clearance, outer_clearance, extension)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Guide bushings",
                "Created {} conceptual bushings.\
Inner diameter: {:.3f} mm\
Outer diameter: {:.3f} mm\
Length: {:.3f} mm\
{}"
                .format(len(bushings), group.BushingInnerDiameter.Value,
                        group.BushingOuterDiameter.Value, group.BushingLength.Value,
                        group.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Guide bushings", str(exc))


Gui.addCommand("WaxMold_CreateSliderGuideBushings", CreateSliderGuideBushingsCommand())


class CreateSliderStopCollarsCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Stroke Stop Collars",
                "ToolTip": "Create a pair of conceptual adjustable stop collars on slider guide rods",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "GuideAxis"):
                raise ValueError("Select exactly one WaxMold slider guide-rod layout group.")
            layout = selected[0]
            width, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Stop collar axial width (mm):", 8.0, 0.1, 1000.0, 2)
            if not ok: return
            wall, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Radial wall thickness (mm):", 3.0, 0.1, 500.0, 2)
            if not ok: return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Radial clearance to guide rod (mm):", 0.05, 0.0, 20.0, 3)
            if not ok: return
            offset, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Offset beyond full core stroke (mm):", 0.0, 0.0, 5000.0, 2)
            if not ok: return
            group, collars = create_slider_stop_collars(
                App.ActiveDocument, layout, width, wall, clearance, offset)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Stroke stops",
                "Created {} conceptual stop collars.\
Inner diameter: {:.3f} mm\
Outer diameter: {:.3f} mm\
{}"
                .format(len(collars), group.InnerDiameter.Value,
                        group.OuterDiameter.Value, group.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Stroke stops", str(exc))


Gui.addCommand("WaxMold_CreateSliderStopCollars", CreateSliderStopCollarsCommand())


class CreateSplitSliderStopCollarsCommand:
    def GetResources(self):
        return {"MenuText": "Create Split-Clamp Slider Stops",
                "ToolTip": "Create split stop collars with schematic clamp fasteners",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "GuideAxis"):
                raise ValueError("Select exactly one WaxMold slider guide-rod layout group.")
            layout = selected[0]
            specs = [
                ("Collar width (mm):", 8.0, 0.1, 1000.0, 2),
                ("Radial wall thickness (mm):", 3.0, 0.1, 500.0, 2),
                ("Radial rod clearance (mm):", 0.05, 0.0, 20.0, 3),
                ("Offset beyond full stroke (mm):", 0.0, 0.0, 5000.0, 2),
                ("Split slit width (mm):", 1.0, 0.1, 100.0, 2),
                ("Clamp lug thickness (mm):", 6.0, 0.1, 500.0, 2),
                ("Lug radial projection (mm):", 8.0, 0.1, 500.0, 2),
                ("Clamp bolt nominal diameter (mm):", 4.0, 0.5, 100.0, 2),
                ("Bolt-hole radial clearance (mm):", 0.2, 0.0, 10.0, 2),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Split clamp", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            group, collars, bolts = create_split_slider_stop_collars(
                App.ActiveDocument, layout, *values)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Split clamp",
                "Created {} split collars and {} schematic fasteners.\
{}"
                .format(len(collars), len(bolts), group.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Split clamp", str(exc))


Gui.addCommand("WaxMold_CreateSplitSliderStopCollars",
               CreateSplitSliderStopCollarsCommand())


class CreateCoreMountCarriageCommand:
    def GetResources(self):
        return {"MenuText": "Add Core-Mount Bolt Pattern",
                "ToolTip": "Create a derivative carriage with a four-hole core-mount pattern",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "GuideLayout"):
                raise ValueError("Select exactly one WaxMold slider carriage plate.")
            carriage = selected[0]
            specs = [
                ("Bolt nominal diameter (mm):", 5.0, 0.5, 100.0, 2),
                ("Radial hole clearance (mm):", 0.2, 0.0, 10.0, 2),
                ("Bolt pattern offset from core bounds (mm):", 5.0, 0.1, 500.0, 2),
                ("Minimum plate edge distance (mm):", 3.0, 0.1, 100.0, 2),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Core mount", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            result = create_core_mount_carriage(
                App.ActiveDocument, carriage, *values)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Core mount",
                "Created derivative carriage with {} through-holes.\
Hole diameter: {:.3f} mm\
{}"
                .format(result.BoltHoleCount, result.BoltHoleDiameter.Value,
                        result.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core mount", str(exc))


Gui.addCommand("WaxMold_CreateCoreMountCarriage",
               CreateCoreMountCarriageCommand())


class CreateCoreMountFlangeCommand:
    def GetResources(self):
        return {"MenuText": "Create Matching Core-Mount Flange",
                "ToolTip": "Create a frame flange with a bolt pattern matching the selected carriage",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "BoltHoleCenters"):
                raise ValueError("Select exactly one carriage with a core-mount bolt pattern.")
            specs = [
                ("Flange thickness (mm):", 8.0, 0.5, 500.0, 2),
                ("Core aperture clearance (mm):", 0.5, 0.0, 50.0, 2),
                ("Outer edge margin (mm):", 5.0, 0.1, 100.0, 2),
                ("Minimum material web (mm):", 1.5, 0.1, 100.0, 2),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Core flange", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            flange = create_core_mount_flange(App.ActiveDocument, selected[0], *values)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Core flange",
                "Created matching frame flange with {} holes.\
{}"
                .format(flange.BoltHoleCount, flange.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core flange", str(exc))


Gui.addCommand("WaxMold_CreateCoreMountFlange",
               CreateCoreMountFlangeCommand())


class CreateCoreMountFastenersCommand:
    def GetResources(self):
        return {"MenuText": "Create Core-Mount Bolts and Nuts",
                "ToolTip": "Create four schematic hex-head bolts and nuts for a matching flange/carriage pair",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            carriage = next((obj for obj in selected
                             if hasattr(obj, "BoltHoleCenters")), None)
            flange = next((obj for obj in selected
                           if hasattr(obj, "MountCarriage")), None)
            if carriage is None or flange is None:
                raise ValueError("Select exactly one core-mount carriage and its matching flange.")
            specs = [
                ("Hex-head height (mm):", 3.5, 0.5, 100.0, 2),
                ("Hex-head across flats (mm):", 8.0, 1.0, 200.0, 2),
                ("Nut height (mm):", 4.0, 0.5, 100.0, 2),
                ("Nut across flats (mm):", 8.0, 1.0, 200.0, 2),
                ("Nut axial clearance (mm):", 0.2, 0.0, 10.0, 2),
                ("Bolt protrusion beyond nut (mm):", 1.5, 0.0, 50.0, 2),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Core fasteners", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            group, bolts, nuts = create_core_mount_fasteners(
                App.ActiveDocument, carriage, flange, *values)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Core fasteners",
                "Created {} schematic bolts and {} nuts.\
{}"
                .format(len(bolts), len(nuts), group.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core fasteners", str(exc))


Gui.addCommand("WaxMold_CreateCoreMountFasteners",
               CreateCoreMountFastenersCommand())


class AnalyzeSliderAssemblyMotionCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Full Slider Motion",
                "ToolTip": "Check all moving assembly parts against the fixed frame at sampled stroke positions",
                "Pixmap": ""}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and len(selected) in (3, 4) and
                sum(1 for obj in selected if hasattr(obj, "Group") and not hasattr(obj, "HomePosition")) == 2 and
                sum(1 for obj in selected if hasattr(obj, "TravelDirection") and
                    hasattr(obj, "Travel")) == 1)

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            groups = [obj for obj in selected if hasattr(obj, "Group") and not hasattr(obj, "HomePosition")]
            cores = [obj for obj in selected if hasattr(obj, "TravelDirection") and
                     hasattr(obj, "Travel")]
            setups = [obj for obj in selected if hasattr(obj, "HomePosition") and
                      hasattr(obj, "WorkingPosition")]
            if len(groups) != 2 or len(cores) != 1 or len(setups) > 1:
                raise ValueError("Select two groups, one generated core and optionally one motion setup.")
            core = cores[0]
            moving_label, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Slider motion",
                "Choose the moving assembly group:",
                [group.Label for group in groups], 0, False)
            if not ok:
                return
            moving = next(group for group in groups if group.Label == moving_label)
            fixed = groups[1] if groups[0] == moving else groups[0]
            if not hasattr(moving, "CoreInsert"):
                moving.addProperty("App::PropertyLink", "CoreInsert", "WaxMold")
            moving.CoreInsert = core
            if core not in moving.Group:
                moving.addObject(core)
            samples, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Slider motion",
                "First-issue position refinement iterations:", 20, 1, 40, 1)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Slider motion",
                "Required minimum clearance (mm):", 0.0, 0.0, 100.0, 3)
            if not ok:
                return
            fixed_check, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Slider motion",
                "Stationary frame self-interference check:",
                ["Skip fixed/fixed pairs", "Also check fixed/fixed pairs"], 0, False)
            if not ok:
                return
            setup = setups[0] if setups else None
            result = analyze_slider_assembly_motion(
                App.ActiveDocument, moving, fixed, samples, clearance,
                motion_setup=setup,
                check_fixed_fixed=(fixed_check == "Also check fixed/fixed pairs"))
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider motion",
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Slider motion", str(exc))


Gui.addCommand("WaxMold_AnalyzeSliderAssemblyMotion",
               AnalyzeSliderAssemblyMotionCommand())


class CreateSliderMotionSetupCommand:
    def GetResources(self):
        return {"MenuText": "Configure Slider Home / Working Positions",
                "ToolTip": "Set mechanical travel limits and operating positions without moving the model",
                "Pixmap": ""}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) == 1 and hasattr(selected[0], "Travel")

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "Travel"):
                raise ValueError("Select exactly one generated WaxMold core.")
            core = selected[0]
            stroke = float(core.Travel.Value)
            specs = [
                ("Mechanical minimum (mm):", 0.0, 0.0, stroke),
                ("Mechanical maximum (mm):", stroke, 0.0, stroke),
                ("Home position (mm):", 0.0, 0.0, stroke),
                ("Working position (mm):", stroke, 0.0, stroke),
            ]
            values = []
            for label, default, minimum, maximum in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Motion setup", label,
                    default, minimum, maximum, 3)
                if not ok:
                    return
                values.append(value)
            setup = create_slider_motion_setup(
                App.ActiveDocument, core, values[2], values[3], values[0], values[1])
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Motion setup",
                "Motion range configured.\nHome: {:.3f} mm\nWorking: {:.3f} mm\nOperating travel: {:.3f} mm".format(
                    setup.HomePosition.Value, setup.WorkingPosition.Value,
                    setup.OperatingTravel.Value))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Motion setup", str(exc))


Gui.addCommand("WaxMold_CreateSliderMotionSetup",
               CreateSliderMotionSetupCommand())


class CreateSliderAssemblySnapshotCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Assembly / Exploded Snapshot",
                "ToolTip": "Create safe visual copies of selected slider components in assembled or exploded layout",
                "Pixmap": ""}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) >= 2 and all(
            hasattr(obj, "Shape") for obj in selected)

    def Activated(self):
        try:
            selected = [obj for obj in Gui.Selection.getSelection()
                        if hasattr(obj, "Shape")]
            if len(selected) < 2:
                raise ValueError("Select at least two slider components with Shape geometry.")
            mode, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Slider snapshot", "Snapshot layout:",
                ["assembled", "exploded"], 0, False)
            if not ok:
                return
            distance = 20.0
            if mode == "exploded":
                distance, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Exploded snapshot",
                    "Explode distance (mm):", 20.0, 0.1, 10000.0, 2)
                if not ok:
                    return
            group = create_slider_assembly_snapshot(
                App.ActiveDocument, selected, mode, distance)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider snapshot",
                "Created {} snapshot with {} component copies.\nSource components were not moved.".format(
                    mode, group.ComponentCount))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Slider snapshot", str(exc))


Gui.addCommand("WaxMold_CreateSliderAssemblySnapshot",
               CreateSliderAssemblySnapshotCommand())


class CreateSliderMotionStateSnapshotsCommand:
    def GetResources(self):
        return {"MenuText": "Create Closed / Open Slider States",
                "ToolTip": "Create static geometry snapshots of the configured home and working positions",
                "Pixmap": ""}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        groups = [obj for obj in selected if hasattr(obj, "Group") and
                  not hasattr(obj, "HomePosition")]
        cores = [obj for obj in selected if hasattr(obj, "TravelDirection") and
                 hasattr(obj, "Travel")]
        return App.ActiveDocument is not None and len(groups) == 2 and len(cores) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            groups = [obj for obj in selected if hasattr(obj, "Group") and
                      not hasattr(obj, "HomePosition")]
            cores = [obj for obj in selected if hasattr(obj, "TravelDirection") and
                     hasattr(obj, "Travel")]
            setups = [obj for obj in selected if hasattr(obj, "HomePosition") and
                      hasattr(obj, "WorkingPosition")]
            if len(groups) != 2 or len(cores) != 1 or len(setups) > 1:
                raise ValueError("Select two assembly groups, one core and optionally one motion setup.")
            moving_label, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Motion states", "Choose moving assembly:",
                [group.Label for group in groups], 0, False)
            if not ok:
                return
            moving = next(group for group in groups if group.Label == moving_label)
            fixed = groups[1] if groups[0] == moving else groups[0]
            setup = setups[0] if setups else None
            root = create_slider_motion_state_snapshots(
                App.ActiveDocument, moving, fixed, cores[0], setup)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Motion states",
                "Created closed and open state snapshots.\nHome: {:.3f} mm\nWorking: {:.3f} mm".format(
                    root.HomePosition.Value, root.WorkingPosition.Value))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Motion states", str(exc))


Gui.addCommand("WaxMold_CreateSliderMotionStates",
               CreateSliderMotionStateSnapshotsCommand())



class ExportSliderAssemblySTEPCommand:
    def GetResources(self):
        return {"MenuText": "Export Slider Assembly as STEP",
                "ToolTip": "Export selected slider components or groups as separate STEP solids",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            filename, selected_filter = QtGui.QFileDialog.getSaveFileName(
                None, "WaxMold — Export STEP", "SliderAssembly.step",
                "STEP files (*.step *.stp)")
            if isinstance(filename, (tuple, list)):
                filename = filename[0]
            if not filename:
                return
            if not filename.lower().endswith((".step", ".stp")):
                filename += ".step"
            path, components = export_step_components(selected, filename)
            QtGui.QMessageBox.information(
                None, "WaxMold — STEP export",
                "Exported {} independent solid components.\n{}".format(
                    len(components), path))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — STEP export", str(exc))


Gui.addCommand("WaxMold_ExportSliderAssemblySTEP",
               ExportSliderAssemblySTEPCommand())



class SliderLiveMotionPreviewCommand:
    def GetResources(self):
        return {"MenuText": "Live Slider Motion Preview",
                "ToolTip": "Animate display-only slider copies between configured home and working positions",
                "Pixmap": ""}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        groups = [obj for obj in selected if hasattr(obj, "Group") and
                  not hasattr(obj, "HomePosition")]
        cores = [obj for obj in selected if hasattr(obj, "TravelDirection") and
                 hasattr(obj, "Travel")]
        setups = [obj for obj in selected if hasattr(obj, "HomePosition") and
                  hasattr(obj, "WorkingPosition")]
        return (App.ActiveDocument is not None and len(groups) == 2 and
                len(cores) == 1 and len(setups) <= 1)

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            groups = [obj for obj in selected if hasattr(obj, "Group") and
                      not hasattr(obj, "HomePosition")]
            cores = [obj for obj in selected if hasattr(obj, "TravelDirection") and
                     hasattr(obj, "Travel")]
            setups = [obj for obj in selected if hasattr(obj, "HomePosition") and
                      hasattr(obj, "WorkingPosition")]
            if len(groups) != 2 or len(cores) != 1 or len(setups) > 1:
                raise ValueError("Select two assembly groups, one generated core and optionally one motion setup.")
            moving_label, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Live motion", "Choose the moving assembly:",
                [group.Label for group in groups], 0, False)
            if not ok:
                return
            moving = next(group for group in groups if group.Label == moving_label)
            fixed = groups[1] if groups[0] == moving else groups[0]
            preview = create_slider_motion_preview(
                App.ActiveDocument, moving, fixed, cores[0],
                setups[0] if setups else None)
            Gui.activeDocument().activeView().fitAll()
            dialog = _SliderMotionDialog(preview)
            if hasattr(dialog, "exec"):
                dialog.exec()
            else:
                dialog.exec_()
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Live motion", str(exc))


class _SliderMotionDialog(QtGui.QDialog):
    """Qt timer-driven animation of isolated display-copy objects."""

    def __init__(self, preview):
        super(_SliderMotionDialog, self).__init__()
        self.preview = preview
        self.doc = App.ActiveDocument
        self.home = float(preview.HomePosition.Value)
        self.working = float(preview.WorkingPosition.Value)
        self.position = self.home
        self.direction_sign = 1.0
        self.speed = 1.0
        self.display_parts = list(preview.Group)
        self.setWindowTitle("WaxMold — Slider motion preview")
        self.setMinimumWidth(360)

        layout = QtGui.QVBoxLayout(self)
        self.status = QtGui.QLabel()
        layout.addWidget(self.status)
        self.position_slider = QtGui.QSlider(QtCore.Qt.Horizontal)
        self.position_slider.setRange(0, 1000)
        self.position_slider.valueChanged.connect(self._scrub)
        layout.addWidget(self.position_slider)

        speed_row = QtGui.QHBoxLayout()
        speed_row.addWidget(QtGui.QLabel("Speed"))
        self.speed_slider = QtGui.QSlider(QtCore.Qt.Horizontal)
        self.speed_slider.setRange(1, 5)
        self.speed_slider.setValue(1)
        self.speed_slider.valueChanged.connect(self._set_speed)
        speed_row.addWidget(self.speed_slider)
        layout.addLayout(speed_row)

        controls = QtGui.QHBoxLayout()
        self.play_button = QtGui.QPushButton("Play")
        self.pause_button = QtGui.QPushButton("Pause")
        self.stop_button = QtGui.QPushButton("Stop / Home")
        controls.addWidget(self.play_button)
        controls.addWidget(self.pause_button)
        controls.addWidget(self.stop_button)
        layout.addLayout(controls)
        self.play_button.clicked.connect(self.play)
        self.pause_button.clicked.connect(self.pause)
        self.stop_button.clicked.connect(self.stop)

        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._tick)
        self._apply_position(self.home)

    def _apply_position(self, position):
        self.position = max(min(float(position), max(self.home, self.working)),
                            min(self.home, self.working))
        delta = self.position
        direction = self.preview.TravelDirection
        for part in self.display_parts:
            source = part.SourceComponent
            shape = source.Shape.copy()
            if part.MovesWithSlider and abs(delta) > 1e-12:
                shape.translate(direction * delta)
            part.Shape = shape
        self.preview.CurrentPosition = self.position
        span = self.working - self.home
        fraction = 0.0 if abs(span) < 1e-12 else (self.position - self.home) / span
        self.position_slider.blockSignals(True)
        self.position_slider.setValue(int(round(fraction * 1000.0)))
        self.position_slider.blockSignals(False)
        self.status.setText("Position: {:.3f} mm    Range: {:.3f} → {:.3f} mm".format(
            self.position, self.home, self.working))
        Gui.updateGui()

    def _scrub(self, value):
        self.pause()
        fraction = float(value) / 1000.0
        self._apply_position(self.home + (self.working - self.home) * fraction)

    def _set_speed(self, value):
        self.speed = float(value)

    def play(self):
        if not self.timer.isActive():
            if abs(self.position - self.working) < 1e-9:
                self.direction_sign = -1.0
            elif abs(self.position - self.home) < 1e-9:
                self.direction_sign = 1.0
            self.timer.start()

    def pause(self):
        self.timer.stop()

    def stop(self):
        self.timer.stop()
        self.direction_sign = 1.0
        self._apply_position(self.home)

    def _tick(self):
        span = abs(self.working - self.home)
        if span < 1e-9:
            self.pause()
            return
        step = span / 500.0 * self.speed * self.direction_sign
        next_position = self.position + step
        low, high = min(self.home, self.working), max(self.home, self.working)
        if next_position >= high:
            next_position = high
            self.direction_sign = -1.0
        elif next_position <= low:
            next_position = low
            self.direction_sign = 1.0
        self._apply_position(next_position)

    def closeEvent(self, event):
        self.timer.stop()
        super(_SliderMotionDialog, self).closeEvent(event)


class AnalyzeSliderHardwareInterferenceCommand:
    def GetResources(self):
        return {"MenuText": "Validate Slider Hardware Interference",
                "ToolTip": "Check selected slider hardware groups using recognized pair-specific guide fit clearances and a global fallback",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) < 2:
                raise ValueError("Select at least two slider hardware groups or solid components.")
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Hardware interference",
                "Required minimum pair separation (mm):", 0.0, 0.0, 1000.0, 3)
            if not ok:
                return
            result = analyze_slider_hardware_interference(
                App.ActiveDocument, selected, clearance)
            message = "\n".join(result.Report)
            summary = ("Status: {}\nComponents: {}\nPairs: {}\n"
                       "Collisions: {}\nClearance violations: {}\n"
                       "Unavailable checks: {}\nMinimum separation: {} mm").format(
                result.AnalysisStatus, result.ComponentCount, result.PairCount,
                result.CollisionPairCount, result.ClearanceViolationPairCount,
                result.UnavailablePairCount,
                "unavailable" if result.MinimumPairSeparation.Value < 0 else
                "{:.6f}".format(result.MinimumPairSeparation.Value))
            QtGui.QMessageBox.information(
                None, "WaxMold — Hardware interference",
                summary + "\n\n" + message)
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Hardware interference", str(exc))


class AnalyzeSliderGuideAlignmentCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Slider Guide Alignment",
                "ToolTip": "Check guide rod parallelism, centerline spacing and nominal rod geometry",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1:
                raise ValueError("Select one slider guide layout group.")
            angular, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Guide alignment",
                "Maximum angular deviation (degrees):", 0.1, 0.0, 10.0, 3)
            if not ok:
                return
            spacing, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Guide alignment",
                "Maximum centerline spacing error (mm):", 0.05, 0.0, 100.0, 3)
            if not ok:
                return
            result = analyze_slider_guide_alignment(
                App.ActiveDocument, selected[0], angular, spacing)
            QtGui.QMessageBox.information(
                None, "WaxMold — Guide alignment",
                "Status: {}\n\n".format(result.AnalysisStatus) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Guide alignment", str(exc))


class AnalyzeCoreMountFastenerFitCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Core-Mount Fastener Fit",
                "ToolTip": "Check bolt-hole geometry, shank clearance and nut-bore alignment",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 3

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 3:
                raise ValueError("Select core-mount carriage, matching flange and fastener group.")
            roles = {getattr(item, "ComponentRole", ""): item for item in selected}
            carriage = roles.get("core-mount-carriage")
            flange = roles.get("core-mount-flange")
            fasteners = next((item for item in selected
                              if hasattr(item, "NominalBoltDiameter") and
                              hasattr(item, "NutClearance")), None)
            if carriage is None or flange is None or fasteners is None:
                raise ValueError("Selection must contain one carriage, one flange and one fastener group.")
            angular, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Fastener fit",
                "Maximum axis angular error (degrees):", 0.1, 0.0, 10.0, 3)
            if not ok:
                return
            radial, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Fastener fit",
                "Maximum radial centerline error (mm):", 0.05, 0.0, 10.0, 3)
            if not ok:
                return
            result = analyze_core_mount_fastener_fit(
                App.ActiveDocument, carriage, flange, fasteners, angular, radial)
            QtGui.QMessageBox.information(
                None, "WaxMold — Fastener fit",
                "Status: {}\n\n".format(result.AnalysisStatus) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Fastener fit", str(exc))











class AnalyzeInternalRadiusCandidatesCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Internal Corner Radii",
                "ToolTip": "Screen concave partial cylindrical faces against cutter radius",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            source = _selected_part()
            diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Internal radii",
                "Cutter diameter (mm):", 6.0, 0.01, 500.0, 2)
            if not ok:
                return
            profile, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Internal radii",
                "Cutter profile:", ["flat", "ball", "bullnose"], 0, False)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Internal radii",
                "Radial clearance (mm):", 0.0, 0.0, 50.0, 2)
            if not ok:
                return
            corner = 0.0
            if profile == "bullnose":
                corner, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Internal radii",
                    "Bullnose corner radius (mm):", 1.0, 0.01,
                    diameter * 0.499, 2)
                if not ok:
                    return
            result = analyze_internal_radius_candidates(
                App.ActiveDocument, source, diameter, clearance,
                tool_profile=profile, corner_radius=corner)
            QtGui.QMessageBox.information(
                None, "WaxMold — Internal radii",
                "Status: {}\nCandidates: {}\nCorner fits: {}\nCorner radius too large: {}\nProfile: {}\n\n".format(
                    result.AnalysisStatus, result.CandidateCount,
                    result.CornerFitCount, result.ToolTooLargeCount,
                    result.ToolProfile) + "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Internal radii", str(exc))


Gui.addCommand("WaxMold_AnalyzeInternalRadiusCandidates",
               AnalyzeInternalRadiusCandidatesCommand())


class AnalyzeNarrowMachiningGapsCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Narrow Machining Gaps",
                "ToolTip": "Find opposing planar gaps narrower than the selected cutter",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            source = _selected_part()
            cutter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Narrow gaps",
                "Cutter diameter (mm):", 6.0, 0.01, 500.0, 2)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Narrow gaps",
                "Radial clearance (mm):", 0.0, 0.0, 50.0, 2)
            if not ok:
                return
            result = analyze_narrow_machining_gaps(
                App.ActiveDocument, source, cutter, clearance)
            QtGui.QMessageBox.information(
                None, "WaxMold — Narrow gaps",
                "Status: {}\nCandidate opposing-face pairs: {}\n\n".format(
                    result.AnalysisStatus, result.CandidatePairCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Narrow gaps", str(exc))


Gui.addCommand("WaxMold_AnalyzeNarrowMachiningGaps",
               AnalyzeNarrowMachiningGapsCommand())


class AnalyzeCylindricalMachiningFeaturesCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Cylindrical Machining Features",
                "ToolTip": "Find cylindrical faces and screen likely bore depth/diameter ratios",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            source = _selected_part()
            ratio, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Cylindrical features",
                "Deep-bore minimum length/diameter ratio:", 1.0, 0.0, 1000.0, 2)
            if not ok:
                return
            tool_dia, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Cylindrical features",
                "Cutter diameter for bore-fit check (mm; 0 disables):", 0.0, 0.0, 500.0, 2)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Cylindrical features",
                "Radial clearance (mm):", 0.0, 0.0, 50.0, 2)
            if not ok:
                return
            angle, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Cylindrical features",
                "Cylinder-normal angular tolerance (degrees):",
                5.0, 0.0, 89.0, 1)
            if not ok:
                return
            result = analyze_cylindrical_machining_features(
                App.ActiveDocument, source, ratio, angle,
                tool_dia if tool_dia > 0 else None, clearance)
            QtGui.QMessageBox.information(
                None, "WaxMold — Cylindrical features",
                "Status: {}\nCylindrical faces: {}\nProbable bores: {}\nDeep-bore candidates: {}\nBlind candidates: {}\nThrough candidates: {}\nTool too large: {}\nSkipped: {}\n\n".format(
                    result.AnalysisStatus, result.CylindricalFaceCount,
                    result.ProbableBoreCount, result.DeepBoreCandidateCount,
                    result.ProbableBlindHoleCount, result.ProbableThroughHoleCount,
                    result.ToolTooLargeBoreCount, result.SkippedFaceCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Cylindrical features", str(exc))


Gui.addCommand("WaxMold_AnalyzeCylindricalMachiningFeatures",
               AnalyzeCylindricalMachiningFeaturesCommand())


class AnalyzePlanarMachiningAccessCommand:
    def GetResources(self):
        return {"MenuText": "Screen Planar Machining Access",
                "ToolTip": "Screen planar faces for straight axial cutter access",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            source = next((item for item in selected if hasattr(item, "Shape")), None)
            if source is None:
                raise ValueError("Select a source solid and optional surrounding obstacle components/groups.")
            obstacles = [item for item in selected if item != source]
            x, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Tool approach X:", 0.0, -1e6, 1e6, 3)
            if not ok: return
            y, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Tool approach Y:", 0.0, -1e6, 1e6, 3)
            if not ok: return
            z, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Tool approach Z:", 1.0, -1e6, 1e6, 3)
            if not ok: return
            diameter, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Cutter diameter (mm):", 6.0, 0.1, 500.0, 2)
            if not ok: return
            reach, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Total exposed tool length (mm):", 30.0, 0.1, 5000.0, 2)
            if not ok: return
            flute_length, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Machining access",
                "Flute / cutting-edge length (mm; must not exceed exposed reach):",
                min(20.0, reach), 0.1, reach, 2)
            if not ok: return
            shank_diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Machining access",
                "Shank diameter (mm; 0 only when flute length equals exposed reach):",
                diameter, 0.0, 1000.0, 2)
            if not ok: return
            shank_clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Machining access", "Shank radial clearance (mm):",
                0.5, 0.0, 50.0, 2)
            if not ok: return
            shank_transition_length = 0.0
            if flute_length < reach:
                shank_transition_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Machining access",
                    "Conical transition length between flute and shank (mm):",
                    min(2.0, reach - flute_length), 0.0, reach - flute_length, 2)
                if not ok: return
            angle, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Face-normal angular tolerance (degrees):", 5.0, 0.0, 89.0, 1)
            if not ok: return
            clearance, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Radial tool-envelope clearance (mm):", 0.5, 0.0, 50.0, 2)
            if not ok: return
            neck_diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Machining access",
                "Neck diameter (mm; 0 disables):", 0.0, 0.0, 1000.0, 2)
            if not ok: return
            neck_length = 0.0
            neck_clearance = 0.5
            if neck_diameter > 0:
                neck_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Machining access",
                    "Neck length behind exposed cutter (mm):", 20.0, 0.1, 5000.0, 2)
                if not ok: return
                neck_clearance, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Machining access",
                    "Neck radial clearance (mm):", 0.5, 0.0, 50.0, 2)
                if not ok: return
                neck_transition_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Machining access",
                    "Neck-to-shank taper length (mm; 0 = straight neck):",
                    0.0, 0.0, neck_length, 2)
                if not ok: return
                relief_available_length = max(0.0, neck_length - neck_transition_length)
                neck_relief_diameter = neck_relief_length = 0.0
                neck_relief_blend_radius = 0.0
                neck_relief_offset = 0.0
                if relief_available_length > 0.01:
                    neck_relief_diameter, ok = QtGui.QInputDialog.getDouble(
                        None, "WaxMold — Machining access",
                        "Reduced neck-relief diameter (mm; 0 disables):",
                        0.0, 0.0, max(0.0, neck_diameter - 0.01), 2)
                    if not ok: return
                    if neck_relief_diameter > 0:
                        neck_relief_length, ok = QtGui.QInputDialog.getDouble(
                            None, "WaxMold — Machining access",
                            "Neck-relief axial length (mm):",
                            min(2.0, relief_available_length), 0.01,
                            relief_available_length, 2)
                        if not ok: return
                        neck_relief_offset, ok = QtGui.QInputDialog.getDouble(
                            None, "WaxMold — Machining access",
                            "Relief start offset from neck start (mm):",
                            max(0.0, relief_available_length - neck_relief_length),
                            0.0, max(0.0, relief_available_length - neck_relief_length), 2)
                        if not ok: return
                        relief_before = neck_relief_offset
                        relief_after = max(0.0, relief_available_length - neck_relief_offset - neck_relief_length)
                        blend_adjacent_candidates = [v for v in (relief_before, relief_after, neck_transition_length) if v > 0.01]
                        blend_adjacent_length = min(blend_adjacent_candidates) if blend_adjacent_candidates else 0.0
                        max_blend_radius = min(
                            0.5 * (neck_diameter - neck_relief_diameter),
                            0.5 * neck_relief_length,
                            blend_adjacent_length)
                        neck_relief_blend_radius, ok = QtGui.QInputDialog.getDouble(
                            None, "WaxMold — Machining access",
                            "Relief shoulder fillet radius (mm; 0 disables):",
                            min(0.2, max_blend_radius * 0.5),
                            0.0, max(0.0, max_blend_radius - 0.001), 2)
                        if not ok: return
            else:
                neck_transition_length = 0.0
                neck_relief_diameter = neck_relief_length = 0.0
                neck_relief_blend_radius = 0.0
                neck_relief_offset = 0.0
            holder_diameter, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Holder diameter (mm; 0 disables):", 0.0, 0.0, 1000.0, 2)
            if not ok: return
            holder_length = 0.0
            holder_clearance = 0.5
            if holder_diameter > 0:
                holder_length, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Holder length behind exposed cutter (mm):", 20.0, 0.1, 5000.0, 2)
                if not ok: return
                holder_clearance, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Holder radial clearance (mm):", 0.5, 0.0, 50.0, 2)
                if not ok: return
            profile, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Machining access", "Cutter profile:",
                ["flat", "ball", "bullnose"], 0, False)
            if not ok: return
            corner_radius = 0.0
            if profile == "bullnose":
                corner_radius, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Machining access", "Bullnose corner radius (mm):",
                    1.0, 0.01, diameter / 2.0 - 0.001, 2)
                if not ok: return
            result = analyze_planar_machining_access(
                App.ActiveDocument, source, App.Vector(x, y, z),
                diameter, reach, obstacles, angle, clearance,
                1e-7, holder_diameter, holder_length, holder_clearance,
                profile, corner_radius, neck_diameter, neck_length,
                neck_clearance, flute_length, shank_diameter, shank_clearance,
                shank_transition_length, neck_transition_length,
                neck_relief_diameter, neck_relief_length,
                neck_relief_blend_radius, neck_relief_offset)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Machining access",
                "Status: {}\\nFully accessible faces: {}\\nPartially accessible faces: {}\\nBlocked faces: {}\\nAccessible samples: {}/{}\\nShank-transition-blocked faces: {}\\nShank-blocked faces: {}\\nNeck-blocked faces: {}\\nHolder-blocked faces: {}\\nSkipped faces: {}\\n\\n".format(
                    result.AnalysisStatus, result.AccessibleFaceCount,
                    result.PartiallyAccessibleFaceCount, result.BlockedFaceCount,
                    result.AccessibleSampleCount, result.TestedSampleCount,
                    result.ShankTransitionBlockedFaceCount, result.ShankBlockedFaceCount,
                    result.NeckBlockedFaceCount,
                    result.HolderBlockedFaceCount, result.SkippedFaceCount) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Machining access", str(exc))


class AnalyzePlanarMachiningDirectionsCommand:
    def GetResources(self):
        return {"MenuText": "Compare Six Machining Directions",
                "ToolTip": "Compare cutter and holder access from the six principal axes",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            source = next((item for item in selected if hasattr(item, "Shape")), None)
            if source is None:
                raise ValueError("Select a source solid and optional surrounding obstacle components/groups.")
            obstacles = [item for item in selected if item != source]
            diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Cutter diameter (mm):",
                6.0, 0.1, 500.0, 2)
            if not ok: return
            reach, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Total exposed tool length (mm):",
                30.0, 0.1, 5000.0, 2)
            if not ok: return
            flute_length, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison",
                "Flute / cutting-edge length (mm; must not exceed exposed reach):",
                min(20.0, reach), 0.1, reach, 2)
            if not ok: return
            shank_diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison",
                "Shank diameter (mm; 0 only when flute length equals exposed reach):",
                diameter, 0.0, 1000.0, 2)
            if not ok: return
            shank_clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Shank radial clearance (mm):",
                0.5, 0.0, 50.0, 2)
            if not ok: return
            shank_transition_length = 0.0
            if flute_length < reach:
                shank_transition_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison",
                    "Conical transition length between flute and shank (mm):",
                    min(2.0, reach - flute_length), 0.0, reach - flute_length, 2)
                if not ok: return
            angle, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Face-normal angular tolerance (degrees):",
                5.0, 0.0, 89.0, 1)
            if not ok: return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Radial cutter clearance (mm):",
                0.5, 0.0, 50.0, 2)
            if not ok: return
            holder_diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Holder diameter (mm; 0 disables):",
                0.0, 0.0, 1000.0, 2)
            if not ok: return
            holder_length = holder_clearance = 0.0
            if holder_diameter > 0:
                holder_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison", "Holder length (mm):",
                    20.0, 0.1, 5000.0, 2)
                if not ok: return
                holder_clearance, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison", "Holder radial clearance (mm):",
                    0.5, 0.0, 50.0, 2)
                if not ok: return
            axes = [App.Vector(1, 0, 0), App.Vector(-1, 0, 0),
                    App.Vector(0, 1, 0), App.Vector(0, -1, 0),
                    App.Vector(0, 0, 1), App.Vector(0, 0, -1)]
            profile, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Direction comparison", "Cutter profile:",
                ["flat", "ball", "bullnose"], 0, False)
            if not ok: return
            corner_radius = 0.0
            if profile == "bullnose":
                corner_radius, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison", "Bullnose corner radius (mm):",
                    1.0, 0.01, diameter / 2.0 - 0.001, 2)
                if not ok: return
            neck_diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Neck diameter (mm; 0 disables):",
                0.0, 0.0, 1000.0, 2)
            if not ok: return
            neck_length = neck_clearance = 0.0
            if neck_diameter > 0:
                neck_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison", "Neck length behind exposed cutter (mm):",
                    20.0, 0.1, 5000.0, 2)
                if not ok: return
                neck_clearance, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison", "Neck radial clearance (mm):",
                    0.5, 0.0, 50.0, 2)
                if not ok: return
                neck_transition_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison",
                    "Neck-to-shank taper length (mm; 0 = straight neck):",
                    0.0, 0.0, neck_length, 2)
                if not ok: return
                relief_available_length = max(0.0, neck_length - neck_transition_length)
                neck_relief_diameter = neck_relief_length = 0.0
                neck_relief_blend_radius = 0.0
                if relief_available_length > 0.01:
                    neck_relief_diameter, ok = QtGui.QInputDialog.getDouble(
                        None, "WaxMold — Direction comparison",
                        "Reduced neck-relief diameter (mm; 0 disables):",
                        0.0, 0.0, max(0.0, neck_diameter - 0.01), 2)
                    if not ok: return
                    if neck_relief_diameter > 0:
                        neck_relief_length, ok = QtGui.QInputDialog.getDouble(
                            None, "WaxMold — Direction comparison",
                            "Neck-relief axial length (mm):",
                            min(2.0, relief_available_length), 0.01,
                            relief_available_length, 2)
                        if not ok: return
                        main_neck_length = max(
                            0.0, relief_available_length - neck_relief_length)
                        blend_adjacent_length = min(
                            main_neck_length if main_neck_length > 0.01 else neck_transition_length,
                            neck_transition_length if neck_transition_length > 0.01 else main_neck_length)
                        max_blend_radius = min(
                            0.5 * (neck_diameter - neck_relief_diameter),
                            0.5 * neck_relief_length,
                            blend_adjacent_length)
                        neck_relief_blend_radius, ok = QtGui.QInputDialog.getDouble(
                            None, "WaxMold — Direction comparison",
                            "Relief shoulder fillet radius (mm; 0 disables):",
                            min(0.2, max_blend_radius * 0.5),
                            0.0, max(0.0, max_blend_radius - 0.001), 2)
                        if not ok: return
            else:
                neck_transition_length = 0.0
                neck_relief_diameter = neck_relief_length = 0.0
                neck_relief_blend_radius = 0.0
            result = analyze_planar_machining_directions(
                App.ActiveDocument, source, axes, diameter, reach, obstacles,
                angle, clearance, holder_diameter, holder_length,
                holder_clearance, 1e-7, profile, corner_radius,
                neck_diameter, neck_length, neck_clearance,
                flute_length, shank_diameter, shank_clearance,
                shank_transition_length, neck_transition_length,
                neck_relief_diameter, neck_relief_length,
                neck_relief_blend_radius)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Direction comparison",
                "Status: {}\\nCandidate directions: {}\\nAccessible face results: {}\\nBlocked face results: {}\\nShank-transition-blocked results: {}\\nShank-blocked results: {}\\nNeck-blocked results: {}\\nHolder-blocked results: {}\\n\\n".format(
                    result.AnalysisStatus, result.CandidateDirectionCount,
                    result.AccessibleFaceCountTotal, result.BlockedFaceCountTotal,
                    result.ShankTransitionBlockedFaceCountTotal,
                    result.ShankBlockedFaceCountTotal,
                    result.NeckBlockedFaceCountTotal,
                    result.HolderBlockedFaceCountTotal) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Direction comparison", str(exc))


Gui.addCommand("WaxMold_CompareSixMachiningDirections",
               AnalyzePlanarMachiningDirectionsCommand())


Gui.addCommand("WaxMold_ScreenPlanarMachiningAccess",
               AnalyzePlanarMachiningAccessCommand())


class CreateHelicalFlutePreviewCommand:
    def GetResources(self):
        return {"MenuText": "Create Helical Flute Centerline Preview",
                "ToolTip": "Display helical flute reference curves for a machining report",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "PreviewSampleAvailable"):
                raise ValueError("Select one planar machining-access report.")
            report = selected[0]
            count, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Helical flute preview",
                "Number of flute reference curves:", 2, 1, 8)
            if not ok:
                return
            pitch, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Helical flute preview",
                "Helix pitch (mm per revolution):", 20.0, 0.1, 10000.0, 2)
            if not ok:
                return
            default_radius = 0.38 * report.ToolDiameter.Value
            radius, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Helical flute preview",
                "Centerline radius (mm):", default_radius,
                0.01, max(0.02, 0.499 * report.ToolDiameter.Value), 3)
            if not ok:
                return
            preview = create_helical_flute_centerline_preview(
                App.ActiveDocument, report, count, pitch, radius)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Helical flute preview",
                "Created {} helical reference curves.\n"
                "These are centerlines only, not flute grooves or cutting solids.\n"
                "Collision analysis still uses the conservative cutter envelope."
                .format(preview.FluteCount))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Helical flute preview", str(exc))


Gui.addCommand("WaxMold_CreateHelicalFlutePreview",
               CreateHelicalFlutePreviewCommand())


class CreateHelicalFlutedCutterCommand:
    def GetResources(self):
        return {"MenuText": "Create Approximate Helical-Fluted Cutter",
                "ToolTip": "Create a flat-end cutter B-rep with swept helical groove cuts",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "PreviewSampleAvailable"):
                raise ValueError("Select one planar machining-access report.")
            report = selected[0]
            count, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Helical cutter", "Number of helical flutes:", 2, 1, 8)
            if not ok: return
            pitch, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Helical cutter", "Helix pitch (mm per revolution):", 20.0, 0.1, 10000.0, 2)
            if not ok: return
            groove_radius, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Helical cutter", "Circular groove tool radius (mm):",
                max(0.05, 0.12 * report.ToolDiameter.Value), 0.01, 0.49 * report.ToolDiameter.Value, 3)
            if not ok: return
            groove_depth, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Helical cutter", "Approximate radial groove depth (mm):",
                max(0.05, 0.08 * report.ToolDiameter.Value), 0.01, 0.99 * report.ToolDiameter.Value, 3)
            if not ok: return
            cutter = create_helical_fluted_cutter(
                App.ActiveDocument, report, count, pitch, groove_radius, groove_depth)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Helical cutter",
                "Created an approximate single-solid cutter B-rep.\n"
                "This is a geometric concept, not a production tool model.\n"
                "Rake/relief faces, edge honing, runout and cutting loads are not modeled.")
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Helical cutter", str(exc))


Gui.addCommand("WaxMold_CreateHelicalFlutedCutter",
               CreateHelicalFlutedCutterCommand())


class AnalyzeHelicalFlutedCutterCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Helical-Fluted Cutter",
                "ToolTip": "Check B-rep integrity and volume removal of the approximate cutter",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            cutter = _selected_part()
            report = analyze_helical_fluted_cutter(App.ActiveDocument, cutter)
            QtGui.QMessageBox.information(
                None, "WaxMold — Cutter integrity",
                "Status: {}\\n".format(report.AnalysisStatus) +
                "Solids: {}\\n".format(report.SolidCount) +
                "Blank volume: {:.3f} mm³\\n".format(report.BlankVolume.Value) +
                "Actual volume: {:.3f} mm³\\n".format(report.ActualVolume.Value) +
                "Removed volume: {:.3f} mm³ ({:.2f}%)\\n\\n".format(
                    report.RemovedVolume.Value, 100.0 * report.RemovedVolumeFraction) +
                "\\n".join(report.Findings))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Cutter integrity", str(exc))


Gui.addCommand("WaxMold_AnalyzeHelicalFlutedCutter",
               AnalyzeHelicalFlutedCutterCommand())


class CreateConservativeToolEnvelopeCommand:
    def GetResources(self):
        return {"MenuText": "Create Conservative Tool Collision Envelope",
                "ToolTip": "Create a full-radius cutter envelope with radial clearance",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            report = _selected_part()
            envelope = create_conservative_tool_collision_envelope(
                App.ActiveDocument, report)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Collision envelope",
                "Created a separate conservative final-position envelope.\\n"
                "Full cutter radius plus radial clearance is retained; flute valleys are ignored.\\n"
                "Shank, neck, holder, spindle and swept toolpath are not included.")
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Collision envelope", str(exc))


Gui.addCommand("WaxMold_CreateConservativeToolEnvelope",
               CreateConservativeToolEnvelopeCommand())


class CreateConservativeToolAssemblyEnvelopeCommand:
    def GetResources(self):
        return {"MenuText": "Create Conservative Tool Assembly Envelope",
                "ToolTip": "Create a full-radius final-position envelope including cutter, shank, neck and holder",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            report = _selected_part()
            envelope = create_conservative_tool_assembly_envelope(
                App.ActiveDocument, report)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Tool assembly envelope",
                "Created a conservative final-position compound.\\n"
                "Cutter, optional transition, shank, full-diameter neck and holder are included.\\n"
                "Flute valleys and neck reliefs are filled. No spindle or swept toolpath is included.")
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Tool assembly envelope", str(exc))


Gui.addCommand("WaxMold_CreateConservativeToolAssemblyEnvelope",
               CreateConservativeToolAssemblyEnvelopeCommand())


class AnalyzeToolAssemblyApproachSweepCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Tool Assembly Approach Sweep",
                "ToolTip": "Check cutter, shank, neck and holder along a straight axial approach",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            envelope = next((item for item in selected
                             if hasattr(item, "MachiningReport") and
                             hasattr(item, "ComponentEnvelopeTypes")), None)
            if envelope is None:
                raise ValueError("Select a conservative tool assembly envelope and any additional obstacles.")
            obstacles = [item for item in selected if item != envelope]
            retract, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool approach sweep",
                "Retract distance before final position (mm):",
                25.0, 0.1, 10000.0, 2)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool approach sweep",
                "Required clearance (mm):", 0.0, 0.0, 1000.0, 3)
            if not ok:
                return
            result = analyze_tool_assembly_approach_sweep(
                App.ActiveDocument, envelope, obstacles, retract, clearance)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Tool approach sweep",
                "Status: {}\\n".format(result.AnalysisStatus) +
                "Collisions: {}\\n".format(result.CollisionCount) +
                "Clearance violations: {}\\n".format(result.ClearanceViolationCount) +
                "Incomplete checks: {}\\n\\n".format(result.UnavailableCheckCount) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Tool approach sweep", str(exc))


Gui.addCommand("WaxMold_AnalyzeToolAssemblyApproachSweep",
               AnalyzeToolAssemblyApproachSweepCommand())


class AnalyzeToolAssemblyPolylineFeedCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Tool Assembly Polyline Feed",
                "ToolTip": "Check cutter, shank, neck and holder along a connected feed wire, including discretized curves",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            envelope = next((item for item in selected
                             if hasattr(item, "MachiningReport") and
                             hasattr(item, "ComponentEnvelopeTypes")), None)
            path = next((item for item in selected
                         if item != envelope and hasattr(item, "Shape") and
                         len(getattr(item.Shape, "Wires", [])) == 1), None)
            if envelope is None or path is None:
                raise ValueError("Select one conservative tool assembly envelope and one open Part wire. Other selected solids are treated as obstacles.")
            obstacles = [item for item in selected if item not in (envelope, path)]
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Polyline feed sweep",
                "Required clearance (mm):", 0.0, 0.0, 1000.0, 3)
            if not ok:
                return
            deflection, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Polyline feed sweep",
                "Maximum curve chord deflection (mm):",
                0.25, 0.001, 100.0, 3)
            if not ok:
                return
            result = analyze_tool_assembly_polyline_sweep(
                App.ActiveDocument, envelope, path, obstacles, clearance,
                curve_deflection=deflection)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Polyline feed sweep",
                "Status: {}\\n".format(result.AnalysisStatus) +
                "Segments: {}\\n".format(result.SegmentCount) +
                "Path length: {:.3f} mm\\n".format(result.PathLength.Value) +
                "Collisions: {}\\n".format(result.CollisionCount) +
                "Clearance violations: {}\\n".format(result.ClearanceViolationCount) +
                "Incomplete checks: {}\\n\\n".format(result.UnavailableCheckCount) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Polyline feed sweep", str(exc))


Gui.addCommand("WaxMold_AnalyzeToolAssemblyPolylineFeed",
               AnalyzeToolAssemblyPolylineFeedCommand())



class AnalyzeToolAssemblyRotarySweepCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Tool Assembly Rotary Sweep",
                "ToolTip": "Check continuous rotation of the tool assembly about one fixed pivot and axis",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            envelope = next((item for item in selected
                             if hasattr(item, "MachiningReport") and
                             hasattr(item, "ComponentEnvelopeTypes")), None)
            if envelope is None:
                raise ValueError("Select a conservative tool assembly envelope and optional obstacles.")
            obstacles = [item for item in selected if item != envelope]
            values = []
            prompts = [("Pivot X (mm):", 0.0), ("Pivot Y (mm):", 0.0),
                       ("Pivot Z (mm):", 0.0), ("Axis X:", 0.0),
                       ("Axis Y:", 0.0), ("Axis Z:", 1.0),
                       ("Rotation angle (degrees):", 90.0)]
            for prompt, default in prompts:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Rotary sweep", prompt, default,
                    -100000.0, 100000.0, 4)
                if not ok:
                    return
                values.append(value)
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Rotary sweep", "Required clearance (mm):",
                0.0, 0.0, 1000.0, 3)
            if not ok:
                return
            pivot = App.Vector(*values[:3])
            axis = App.Vector(*values[3:6])
            result = analyze_tool_assembly_rotary_sweep(
                App.ActiveDocument, envelope, pivot, axis, values[6],
                obstacles, clearance)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Rotary sweep",
                "Status: {}\n".format(result.AnalysisStatus) +
                "Swept components: {}\n".format(result.SweptComponentCount) +
                "Collisions: {}\n".format(result.CollisionCount) +
                "Clearance violations: {}\n".format(result.ClearanceViolationCount) +
                "Unavailable checks: {}\n\n".format(result.UnavailableCheckCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Rotary sweep", str(exc))


Gui.addCommand("WaxMold_AnalyzeToolAssemblyRotarySweep",
               AnalyzeToolAssemblyRotarySweepCommand())




class AnalyzeToolAssemblyPoseSequenceCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Tool Assembly Pose Sequence",
                "ToolTip": "Check discrete tool positions and orientations against the source part and selected obstacles",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            envelope = next((item for item in selected
                             if hasattr(item, "MachiningReport") and
                             hasattr(item, "ComponentEnvelopeTypes")), None)
            if envelope is None:
                raise ValueError("Select a conservative tool assembly envelope and optional solid obstacles.")
            obstacles = [item for item in selected if item != envelope]
            text, ok = QtGui.QInputDialog.getMultiLineText(
                None, "WaxMold — Tool pose sequence",
                "One pose per line: dx,dy,dz,axisX,axisY,axisZ,angleDegrees\n"
                "Offsets are relative to the machining preview tip. Example:\n"
                "0,0,0,0,0,1,0\n"
                "0,0,5,0,1,0,15")
            if not ok:
                return
            poses = []
            for line_number, line in enumerate(str(text).splitlines(), 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                values = [float(value.strip()) for value in line.split(",")]
                if len(values) != 7:
                    raise ValueError("Line {} must contain exactly seven comma-separated numbers.".format(line_number))
                poses.append((App.Vector(*values[:3]), App.Vector(*values[3:6]), values[6]))
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool pose sequence",
                "Required clearance (mm):", 0.0, 0.0, 1000.0, 3)
            if not ok:
                return
            result = analyze_tool_assembly_pose_sequence(
                App.ActiveDocument, envelope, poses, obstacles, clearance)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Tool pose sequence",
                "Status: {}\n".format(result.AnalysisStatus) +
                "Poses: {}\n".format(result.PoseCount) +
                "Collisions: {}\n".format(result.CollisionCount) +
                "Clearance violations: {}\n".format(result.ClearanceViolationCount) +
                "Unavailable checks: {}\n\n".format(result.UnavailableCheckCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Tool pose sequence", str(exc))


Gui.addCommand("WaxMold_AnalyzeToolAssemblyPoseSequence",
               AnalyzeToolAssemblyPoseSequenceCommand())



class AnalyzeCoreRemovalServiceabilityCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Core Removal / Serviceability",
                "ToolTip": "Check a straight-line core extraction path after mount fasteners are removed",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            core = next((item for item in selected
                         if hasattr(item, "TravelDirection") and
                         hasattr(item, "Travel") and hasattr(item, "Shape")), None)
            if core is None:
                raise ValueError("Select a generated WaxMold core insert and any surrounding obstacles.")
            fasteners = next((item for item in selected
                              if hasattr(item, "NominalBoltDiameter") and
                              hasattr(item, "NutClearance")), None)
            obstacles = [item for item in selected if item not in (core, fasteners)]
            x, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Core removal", "Removal direction X:", 0.0, -1e6, 1e6, 3)
            if not ok:
                return
            y, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Core removal", "Removal direction Y:", 0.0, -1e6, 1e6, 3)
            if not ok:
                return
            z, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Core removal", "Removal direction Z:", 1.0, -1e6, 1e6, 3)
            if not ok:
                return
            distance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Core removal", "Extraction distance (mm):", 50.0, 0.1, 5000.0, 2)
            if not ok:
                return
            engagement, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Core removal", "Initial seated zone excluded (mm):", 1.0, 0.0, 500.0, 2)
            if not ok:
                return
            result = analyze_core_removal_serviceability(
                App.ActiveDocument, core, App.Vector(x, y, z),
                distance, obstacles, fasteners, engagement)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Core removal",
                "Status: {}\\n".format(result.AnalysisStatus) +
                "Blocked obstacles: {} / {}\\n\\n".format(
                    result.BlockedObstacleCount, result.ObstacleCount) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core removal", str(exc))


Gui.addCommand("WaxMold_AnalyzeCoreRemovalServiceability",
               AnalyzeCoreRemovalServiceabilityCommand())



class AnalyzeAssemblyServiceSequenceCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Assembly / Service Sequence",
                "ToolTip": "Check a selected installation order and reverse disassembly path",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) < 2:
                raise ValueError("Select at least two solid components in installation order.")
            answer = QtGui.QMessageBox.question(
                None, "WaxMold — Sequence order",
                "Use the current selection order as the installation order?\n"
                "Disassembly will be checked in reverse order.",
                QtGui.QMessageBox.Yes | QtGui.QMessageBox.No,
                QtGui.QMessageBox.Yes)
            if answer != QtGui.QMessageBox.Yes:
                return
            x, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Assembly path", "Approach direction X:", 0.0, -1e6, 1e6, 3)
            if not ok:
                return
            y, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Assembly path", "Approach direction Y:", 0.0, -1e6, 1e6, 3)
            if not ok:
                return
            z, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Assembly path", "Approach direction Z:", 1.0, -1e6, 1e6, 3)
            if not ok:
                return
            distance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Assembly path", "Approach distance (mm):", 50.0, 0.1, 5000.0, 2)
            if not ok:
                return
            engagement, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Assembly path", "Final engagement zone excluded (mm):", 2.0, 0.0, 500.0, 2)
            if not ok:
                return
            result = analyze_assembly_service_sequence(
                App.ActiveDocument, selected, App.Vector(x, y, z),
                distance, engagement)
            QtGui.QMessageBox.information(
                None, "WaxMold — Assembly / service sequence",
                "Status: {}\n".format(result.AnalysisStatus) +
                "Blocked steps: {} / {}\n\n".format(
                    result.BlockedStepCount, result.ComponentCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Assembly / service sequence", str(exc))


Gui.addCommand("WaxMold_AnalyzeAssemblyServiceSequence",
               AnalyzeAssemblyServiceSequenceCommand())


class AnalyzeCoreMountSocketAccessCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Core-Mount Socket Access",
                "ToolTip": "Check socket access envelopes around bolt heads and nuts",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 3

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            roles = {getattr(item, "ComponentRole", ""): item for item in selected}
            carriage = roles.get("core-mount-carriage")
            flange = roles.get("core-mount-flange")
            fasteners = next((item for item in selected
                              if hasattr(item, "NominalBoltDiameter") and
                              hasattr(item, "NutClearance")), None)
            if carriage is None or flange is None or fasteners is None:
                raise ValueError("Select carriage, matching flange and fastener group; optionally select surrounding obstacles.")
            obstacles = [item for item in selected
                         if item not in (carriage, flange, fasteners)]
            depth, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Socket access",
                "Axial socket approach depth (mm):", 15.0, 0.1, 500.0, 2)
            if not ok:
                return
            radial, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Socket access",
                "Radial clearance around fastener corners (mm):", 1.5, 0.0, 50.0, 2)
            if not ok:
                return
            wall, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Socket access",
                "Socket wall thickness (mm):", 2.5, 0.1, 30.0, 2)
            if not ok:
                return
            result = analyze_core_mount_socket_access(
                App.ActiveDocument, carriage, flange, fasteners,
                obstacles, depth, radial, wall)
            QtGui.QMessageBox.information(
                None, "WaxMold — Socket access",
                "Status: {}\n".format(result.AnalysisStatus) +
                "Blocked envelopes: {} / {}\n\n".format(
                    result.BlockedAccessCount, result.EnvelopeCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Socket access", str(exc))


Gui.addCommand("WaxMold_AnalyzeCoreMountSocketAccess",
               AnalyzeCoreMountSocketAccessCommand())


Gui.addCommand("WaxMold_AnalyzeCoreMountFastenerFit",
               AnalyzeCoreMountFastenerFitCommand())


Gui.addCommand("WaxMold_AnalyzeSliderGuideAlignment",
               AnalyzeSliderGuideAlignmentCommand())


Gui.addCommand("WaxMold_ValidateSliderHardwareInterference",
               AnalyzeSliderHardwareInterferenceCommand())


Gui.addCommand("WaxMold_LiveSliderMotionPreview",
               SliderLiveMotionPreviewCommand())


class RunComprehensiveMachiningAssessmentCommand:
    def GetResources(self):
        return {"MenuText": "Run Comprehensive Machining Assessment",
                "ToolTip": "Screen the part from a full-sphere field of tool directions and summarize machining features",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            source = next((item for item in selected if hasattr(item, "Shape")), None)
            if source is None:
                raise ValueError("Select one valid source solid and optional obstacle solids/groups.")
            obstacles = [item for item in selected if item != source]
            diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Comprehensive machining",
                "Cutter diameter (mm):", 6.0, 0.1, 500.0, 3)
            if not ok: return
            reach, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Comprehensive machining",
                "Total exposed tool reach (mm):", 30.0, 0.1, 5000.0, 3)
            if not ok: return
            samples, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Comprehensive machining",
                "Full-sphere direction samples (6–512):", 42, 6, 512, 1)
            if not ok: return
            angular, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Comprehensive machining",
                "Face-normal tolerance (degrees):", 5.0, 0.0, 89.0, 1)
            if not ok: return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Comprehensive machining",
                "Radial cutter clearance (mm):", 0.5, 0.0, 100.0, 3)
            if not ok: return
            profile, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Comprehensive machining",
                "Cutter profile:", ["flat", "ball", "bullnose"], 0, False)
            if not ok: return
            corner = 0.0
            if profile == "bullnose":
                corner, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Comprehensive machining",
                    "Bullnose corner radius (mm):", 1.0, 0.01,
                    diameter * 0.5 - 0.001, 3)
                if not ok: return
            result = analyze_comprehensive_machining(
                App.ActiveDocument, source, diameter, reach, samples,
                obstacles, angular, clearance, profile, corner)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Comprehensive machining",
                "Status: {}\\n".format(result.AnalysisStatus) +
                "Direction samples: {}\\n".format(result.DirectionSampleCount) +
                "Successful directions: {}\\n".format(result.SuccessfulDirectionCount) +
                "Best sampled axis: ({:.4f}, {:.4f}, {:.4f})\\n".format(
                    result.BestSampledDirection.x, result.BestSampledDirection.y,
                    result.BestSampledDirection.z) +
                "Cylindrical features: {}\\n".format(result.CylindricalFeatureCount) +
                "Narrow-gap candidates: {}\\n".format(result.NarrowGapCandidateCount) +
                "Internal-radius candidates: {}\\n\\n".format(
                    result.InternalRadiusCandidateCount) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Comprehensive machining", str(exc))


Gui.addCommand("WaxMold_RunComprehensiveMachiningAssessment",
               RunComprehensiveMachiningAssessmentCommand())


class CreateCAMToolDefinitionCommand:
    def GetResources(self):
        return {"MenuText": "Create CAM Tool Definition",
                "ToolTip": "Create a user-dimensioned WaxMold cutter-library entry",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        try:
            kind, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Tool library", "Tool type:",
                list(TOOL_KINDS), 0, False)
            if not ok: return
            diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool library", "Nominal diameter (mm):",
                6.0, 0.01, 500.0, 3)
            if not ok: return
            cutting, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool library", "Cutting length (mm):",
                20.0, 0.01, 5000.0, 3)
            if not ok: return
            reach, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool library", "Overall exposed reach (mm):",
                max(30.0, cutting), cutting, 10000.0, 3)
            if not ok: return
            shank, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool library", "Shank diameter (mm):",
                diameter, 0.01, 1000.0, 3)
            if not ok: return
            flutes, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Tool library", "Flute count (0 if not applicable):",
                4, 0, 32, 1)
            if not ok: return
            corner = 0.0
            if kind == "bullnose-endmill":
                corner, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Corner radius (mm):",
                    min(1.0, diameter * 0.2), 0.001, diameter * 0.5 - 0.001, 3)
                if not ok: return
            thread = ""
            thread_pitch = 0.0
            if kind == "tap":
                thread, ok = QtGui.QInputDialog.getText(
                    None, "WaxMold — Tool library", "Thread designation (e.g. M6x1):")
                if not ok: return
                thread_pitch, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Thread pitch (mm):",
                    1.0, 0.01, 20.0, 3)
                if not ok: return
            included_angle = point_angle = 0.0
            if kind in ("chamfer-mill", "dovetail"):
                included_angle, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Included angle (degrees):",
                    90.0 if kind == "chamfer-mill" else 60.0, 1.0, 179.0, 2)
                if not ok: return
            if kind in ("drill", "spot-drill"):
                point_angle, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Point angle (degrees):",
                    118.0 if kind == "drill" else 90.0, 1.0, 179.0, 2)
                if not ok: return
            neck_dia = neck_len = head_dia = head_len = 0.0
            if kind in ("lollipop", "t-slot", "dovetail"):
                head_dia, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Head / maximum cutting diameter (mm):",
                    diameter, diameter * 0.1, 1000.0, 3)
                if not ok: return
                diameter = head_dia
                neck_dia, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Neck diameter (mm):",
                    min(shank, head_dia * 0.5), 0.01, head_dia - 0.001, 3)
                if not ok: return
                neck_max = cutting
                if kind == "lollipop":
                    neck_max = cutting - head_dia * 0.5
                elif kind == "dovetail":
                    taper = ((head_dia - neck_dia) * 0.5 /
                             max(math.tan(math.radians(included_angle * 0.5)), 1e-8))
                    neck_max = cutting - taper
                elif kind == "t-slot":
                    neck_max = cutting - 0.01
                if neck_max <= 0.01:
                    raise ValueError("Selected head/angle leaves no valid neck length within the cutting length.")
                neck_len, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Neck length (mm):",
                    min(5.0, neck_max), 0.01, neck_max, 3)
                if not ok: return
                if kind == "t-slot":
                    head_len, ok = QtGui.QInputDialog.getDouble(
                        None, "WaxMold — Tool library", "Head thickness (mm):",
                        min(2.0, cutting - neck_len), 0.01, cutting - neck_len, 3)
                    if not ok: return
            holder_dia = holder_len = 0.0
            add_holder = QtGui.QMessageBox.question(
                None, "WaxMold — Tool library",
                "Add a simplified holder envelope?",
                QtGui.QMessageBox.Yes | QtGui.QMessageBox.No,
                QtGui.QMessageBox.No) == QtGui.QMessageBox.Yes
            if add_holder:
                holder_dia, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Holder diameter (mm):",
                    shank * 1.5, shank, 1000.0, 3)
                if not ok: return
                holder_len, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Holder length (mm):",
                    30.0, 0.1, 5000.0, 3)
                if not ok: return
            tool = create_tool_definition(
                App.ActiveDocument, "{} Ø{}".format(kind, diameter), kind,
                diameter, cutting, reach, shank, flutes, corner,
                holder_dia, holder_len, thread,
                included_angle=included_angle, point_angle=point_angle,
                neck_diameter=neck_dia, neck_length=neck_len,
                head_diameter=head_dia, head_length=head_len,
                thread_pitch=thread_pitch)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Tool library",
                "Tool definition created: {}\\nAll dimensions are user-entered; no vendor specification was assumed.".format(
                    tool.Label))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Tool library", str(exc))


Gui.addCommand("WaxMold_CreateCAMToolDefinition",
               CreateCAMToolDefinitionCommand())


class BuildIntegratedCAMPlanCommand:
    def GetResources(self):
        return {"MenuText": "Build Integrated CAM Plan",
                "ToolTip": "Select target solid first, then WaxMold tools and optional stock/obstacles; generate an integrated 3/5-axis CAM candidate plan",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = list(Gui.Selection.getSelection())
            source = next((item for item in selected
                           if hasattr(item, "Shape") and item.Shape.Solids and
                           not hasattr(item, "ToolKind")), None)
            if source is None:
                raise ValueError("Select the target solid, at least one WaxMold tool definition, and optionally stock/obstacles.")
            tools = [item for item in selected if hasattr(item, "ToolKind")]
            if not tools:
                raise ValueError("Select at least one tool created by Create CAM Tool Definition.")
            others = [item for item in selected if item != source and item not in tools]
            stock = None
            obstacles = list(others)
            if others and hasattr(others[0], "Shape") and others[0].Shape.Solids:
                use_stock = QtGui.QMessageBox.question(
                    None, "WaxMold — Integrated CAM",
                    "Treat the first additional solid as raw stock? Remaining selected objects will be treated as obstacles.",
                    QtGui.QMessageBox.Yes | QtGui.QMessageBox.No,
                    QtGui.QMessageBox.No) == QtGui.QMessageBox.Yes
                if use_stock:
                    stock = others[0]
                    obstacles = others[1:]
            mode, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Integrated CAM", "Axis strategy:",
                ["3-axis", "5-axis"], 0, False)
            if not ok: return
            fixed_axis = App.Vector(0, 0, 1)
            if mode == "3-axis":
                axis_name, ok = QtGui.QInputDialog.getItem(
                    None, "WaxMold — Integrated CAM", "Fixed tool axis:",
                    ["+Z", "-Z", "+X", "-X", "+Y", "-Y"], 0, False)
                if not ok: return
                fixed_axis = {
                    "+Z": App.Vector(0, 0, 1), "-Z": App.Vector(0, 0, -1),
                    "+X": App.Vector(1, 0, 0), "-X": App.Vector(-1, 0, 0),
                    "+Y": App.Vector(0, 1, 0), "-Y": App.Vector(0, -1, 0)
                }[axis_name]
            density, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Integrated CAM",
                "Surface sampling density (4–128):", 24, 4, 128, 1)
"""GUI commands for the WaxMold workbench."""
import math
import FreeCAD as App
import FreeCADGui as Gui
from .analysis import analyze_shape, format_report
from .cam_planner import create_tool_definition, build_integrated_cam_plan, TOOL_KINDS
from .validation import validate_shape
from .draft_analysis import analyze_draft
from .parting import create_parting_plane, create_silhouette_candidates, propose_midplane
from .mold_blank import create_two_plate_blank
from .undercut_analysis import analyze_undercuts, create_undercut_region_objects
from .core_geometry import (create_planar_face_core, analyze_swept_envelope,
                            create_slider_guide_rods, create_slider_rear_retainer_plate, create_slider_carriage_plate,
                            create_slider_guide_bushings,
                            create_slider_stop_collars,
                            create_split_slider_stop_collars,
                            create_core_mount_carriage,
                            create_core_mount_flange,
                            create_core_mount_fasteners,
                            analyze_slider_assembly_motion,
                            analyze_slider_hardware_interference,
                            analyze_slider_guide_alignment,
                            analyze_core_mount_fastener_fit,
                            analyze_core_mount_socket_access,
                            analyze_assembly_service_sequence,
                            analyze_core_removal_serviceability,
                            analyze_planar_machining_access,
                            create_helical_flute_centerline_preview,
                            create_helical_fluted_cutter,
                            create_conservative_tool_collision_envelope,
                            create_conservative_tool_assembly_envelope,
                            analyze_tool_assembly_approach_sweep,
                            analyze_tool_assembly_polyline_sweep,
                            analyze_tool_assembly_pose_sequence,
                            analyze_tool_assembly_rotary_sweep,
                            analyze_helical_fluted_cutter,
                            analyze_planar_machining_directions,
                            analyze_cylindrical_machining_features,
                            analyze_narrow_machining_gaps,
                            analyze_internal_radius_candidates,
                            create_slider_motion_setup,
                            create_slider_assembly_snapshot,
                            create_slider_motion_state_snapshots,
                            create_slider_motion_preview)
from .machining_suite import analyze_comprehensive_machining
from .pull_direction import project_bbox_corners
from .step_export import export_step_components

try:
    from PySide import QtGui, QtCore
except ImportError:
    from PySide6 import QtWidgets as QtGui
    from PySide6 import QtCore


def _selected_part():
    selection = Gui.Selection.getSelection()
    if len(selection) != 1:
        raise ValueError("Please select exactly one object.")
    obj = selection[0]
    if not hasattr(obj, "Shape"):
        raise ValueError("Selected object does not contain a Part Shape.")
    return obj


def _ask_pull_direction():
    x, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Pull direction X:", 0.0, -1e6, 1e6, 3)
    if not ok:
        return None
    y, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Pull direction Y:", 0.0, -1e6, 1e6, 3)
    if not ok:
        return None
    z, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Pull direction Z:", 1.0, -1e6, 1e6, 3)
    if not ok:
        return None
    vector = App.Vector(x, y, z)
    if vector.Length <= 1e-9:
        raise ValueError("Pull direction cannot be the zero vector.")
    return vector


class AnalyzePatternCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Pattern", "ToolTip": "Analyze the selected pattern geometry", "Pixmap": ""}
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
        return {"MenuText": "Validate Shape", "ToolTip": "Run basic B-rep and solid checks", "Pixmap": ""}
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


class AnalyzeDraftCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Draft", "ToolTip": "Screen face orientation and low-draft candidates", "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            minimum, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Minimum draft angle (degrees):", 1.0, 0.0, 89.9, 1)
            if not ok:
                return
            result = analyze_draft(obj.Shape, direction, minimum)
            lines = ["WaxMold — Draft screening", "Object: {}".format(obj.Label),
                     "Faces checked: {}".format(result["face_count"]),
                     "Normal samples: {}".format(result.get("sample_count", "n/a")),
                     "Low-draft face indices: {}".format(", ".join(str(i) for i in result["low_draft_faces"]) or "None"),
                     "", result["note"]]
            QtGui.QMessageBox.information(None, "WaxMold — Draft", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold", str(exc))


class CreatePartingPlaneCommand:
    def GetResources(self):
        return {"MenuText": "Create Parting Plane Proposal", "ToolTip": "Create a reviewable bounding-box mid-projection plane", "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            projection = propose_midplane(obj.Shape, direction)
            projection_min, projection_max = projection["projection_min"], projection["projection_max"]
            projected_depth = projection_max - projection_min
            distance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Plane distance from pull-side minimum (mm):",
                projected_depth * 0.5, 0.001, max(projected_depth - 0.001, 0.002), 3)
            if not ok:
                return
            create_parting_plane(App.ActiveDocument, obj.Shape, direction,
                                 offset=projection_min + distance, source_pattern=obj)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(None, "WaxMold", "A user-positioned plane perpendicular to the pull direction was created. Its position is recorded in document properties. This is a planar proposal, not an optimized parting surface.")
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold", str(exc))


class CreateSilhouetteCandidatesCommand:
    def GetResources(self):
        return {"MenuText": "Find Silhouette Edge Candidates",
                "ToolTip": "Highlight B-rep edges classified from adjacent face normals",
                "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            result, details = create_silhouette_candidates(App.ActiveDocument, obj, direction)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Silhouette",
                "Candidate edges: {}\
\
These are B-rep edge candidates based on adjacent-face normals. Curved-face silhouette curves and an optimal parting line are not solved; inspect the highlighted edges.".format(len(details)))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Silhouette", str(exc))


class CreateMoldBlankCommand:
    def GetResources(self):
        return {"MenuText": "Create Experimental Mold Blank", "ToolTip": "Create a two-plate prototype normal to a chosen pull direction", "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            margin, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Local X/Y clearance / margin (mm):", 20.0, 0.1, 5000.0, 1)
            if not ok:
                return
            thickness, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Extra plate thickness beyond pattern (mm):", 20.0, 0.1, 5000.0, 1)
            if not ok:
                return
            projection = propose_midplane(obj.Shape, direction)
            projection_min, projection_max = projection["projection_min"], projection["projection_max"]
            pattern_depth = projection_max - projection_min
            split_distance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Split distance from pull-side minimum (mm):",
                pattern_depth * 0.5, 0.001, max(pattern_depth - 0.001, 0.002), 3)
            if not ok:
                return
            create_two_plate_blank(App.ActiveDocument, obj, direction, margin,
                                   thickness, 0.5, split_distance=split_distance)
            Gui.activeDocument().activeView().viewAxonometric()
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(None, "WaxMold", "Two mold halves created with separate pattern-half cuts. Split distance is measured from the minimum coordinate in the local pull frame. The plane remains perpendicular to the pull direction; inspect cavity continuity, clearances and mold opening.")
        except Exception as exc:
            QtGui.QMessageBox.critical(None, "WaxMold", str(exc))


class CreateMoldBlankFromPartingPlaneCommand:
    def GetResources(self):
        return {"MenuText": "Create Mold Blank from Parting Plane", "ToolTip": "Generate mold halves using a selected WaxMold parting-plane proposal", "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 2
    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            plane = next((item for item in selected if hasattr(item, "DistanceFromProjectionMinimum")), None)
            pattern = next((item for item in selected if item is not plane and hasattr(item, "Shape")), None)
            if plane is None or pattern is None:
                raise ValueError("Select exactly one pattern and one WaxMold parting-plane proposal.")
            direction = plane.PullDirection
            margin, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Local X/Y clearance / margin (mm):", 20.0, 0.1, 5000.0, 1)
            if not ok:
                return
            thickness, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Extra plate thickness beyond pattern (mm):", 20.0, 0.1, 5000.0, 1)
            if not ok:
                return
            create_two_plate_blank(App.ActiveDocument, pattern, direction, margin, thickness,
                                   parting_plane_obj=plane)
            Gui.activeDocument().activeView().viewAxonometric()
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(None, "WaxMold", "Mold halves generated using the selected parting-plane offset. The split is still planar and perpendicular to pull; inspect the result before use.")
        except Exception as exc:
            QtGui.QMessageBox.critical(None, "WaxMold", str(exc))


class AnalyzeUndercutsCommand:
    def GetResources(self):
        return {"MenuText": "Screen Potential Undercuts", "ToolTip": "Run directional ray-occlusion screening on the selected pattern", "Pixmap": ""}
    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1
    def Activated(self):
        try:
            obj = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            divisions, ok = QtGui.QInputDialog.getInt(None, "WaxMold", "Samples per face axis:", 5, 2, 12, 1)
            if not ok:
                return
            result = analyze_undercuts(obj.Shape, direction, divisions)
            region_objects = []
            if result["potential_side_action_faces"]:
                region_objects = create_undercut_region_objects(App.ActiveDocument, obj, result)
                Gui.activeDocument().activeView().fitAll()
            faces = ", ".join(str(i) for i in result["potential_side_action_faces"]) or "None"
            report = ["WaxMold — Directional undercut screening", "Object: {}".format(obj.Label),
                      "Faces checked: {}".format(result["face_count"]),
                      "Ray samples: {}".format(result["sample_count"]),
                      "Potential side-action faces: {}".format(faces),
                      "Connected candidate regions: {}".format(len(region_objects))]
            for region in region_objects:
                vector = region.ProposedTravelDirection
                direction_text = ("({:.3f}, {:.3f}, {:.3f})".format(
                    vector.x, vector.y, vector.z)
                    if region.DirectionAssessment == "review-direction-only"
                    else "Not proposed")
                report.append(
                    "Region {}: faces [{}], area {:.3f} mm²; direction {}; status {}".format(
                        region.RegionId, region.CandidateFaceIndices, region.AreaMm2,
                        direction_text, region.DirectionAssessment))
            report.extend(["", result["note"]])
            QtGui.QMessageBox.information(None, "WaxMold — Undercut", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold", str(exc))


class CreatePlanarCoreCommand:
    def GetResources(self):
        return {"MenuText": "Create Core from Selected Face", "ToolTip": "Extrude a planar selected face into a core insert and travel envelope", "Pixmap": ""}
    def IsActive(self):
        if App.ActiveDocument is None:
            return False
        return any(getattr(item, "SubObjects", None) for item in Gui.Selection.getSelectionEx())
    def Activated(self):
        try:
            selected = Gui.Selection.getSelectionEx()
            if len(selected) != 1 or len(selected[0].SubObjects) != 1:
                raise ValueError("Select exactly one face (not the whole solid) in the 3D view.")
            entry = selected[0]
            face = entry.SubObjects[0]
            source = entry.Object
            if not hasattr(face, "Surface"):
                raise ValueError("The selected subelement is not a face.")
            direction = _ask_pull_direction()
            if direction is None:
                return
            depth, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Core insert depth (mm):", 20.0, 0.1, 5000.0, 2)
            if not ok:
                return
            travel, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Core retraction travel (mm):", 15.0, 0.1, 5000.0, 2)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(None, "WaxMold", "Initial face clearance (mm):", 0.2, 0.0, 100.0, 3)
            if not ok:
                return
            core, envelope = create_planar_face_core(App.ActiveDocument, source, face, direction, depth, travel, clearance, source.Label)
            Gui.Selection.clearSelection()
            Gui.activeDocument().activeView().viewAxonometric()
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(None, "WaxMold", "Core insert and swept travel envelope created. This is a planar-prism proposal. Travel check: {}. Add shutoffs, guides and retainers before manufacture.".format(core.TravelCheck))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core", str(exc))




class AnalyzeCoreTravelCommand:
    def GetResources(self):
        return {"MenuText": "Check Core Travel vs Obstacles",
                "ToolTip": "Check a selected core travel envelope against selected obstacle solids",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            envelopes = [item for item in selected
                         if hasattr(item, "EnvelopeMeaning") and hasattr(item, "Shape")]
            if len(envelopes) != 1:
                raise ValueError("Select exactly one WaxMold core travel envelope and at least one obstacle solid.")
            envelope = envelopes[0]
            obstacles = [item for item in selected
                         if item is not envelope and hasattr(item, "Shape")]
            if not obstacles:
                raise ValueError("Select at least one obstacle solid in addition to the travel envelope.")
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Required minimum clearance (mm):",
                0.2, 0.0, 1000.0, 3)
            if not ok:
                return
            reports = analyze_swept_envelope(
                envelope.Shape, [(item.Label, item.Shape) for item in obstacles],
                clearance)
            lines = ["Core travel envelope: {}".format(envelope.Label),
                     "Required clearance: {:.3f} mm".format(clearance)]
            for item in reports:
                distance = ("unknown" if item["distance"] is None
                            else "{:.4f} mm".format(item["distance"]))
                lines.append("{}: {} | collision volume {:.6g} mm³ | distance {}".format(
                    item["label"], item["status"], item["collision_volume"], distance))
            lines.append("")
            lines.append("This check covers only the selected obstacle shapes and the stored swept envelope.")
            QtGui.QMessageBox.information(
                None, "WaxMold — Core travel check", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core travel", str(exc))




class CreateSliderGuideRodsCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Guide Rod Layout",
                "ToolTip": "Create conceptual guide-rod envelopes for a generated slider core",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            core = _selected_part()
            diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Guide rod diameter (mm):", 6.0, 0.1, 500.0, 2)
            if not ok:
                return
            margin, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Lateral clearance from core envelope (mm):",
                2.0, 0.01, 500.0, 2)
            if not ok:
                return
            engagement, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Guide engagement beyond core length (mm):",
                15.0, 0.1, 5000.0, 2)
            if not ok:
                return
            group, rods = create_slider_guide_rods(
                App.ActiveDocument, core, diameter, margin, engagement)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider guides",
                "Created {} conceptual guide-rod envelopes.\
{}\
These are layout references only; design mating bores, bushings, "
                "support plates and fasteners separately.".format(
                    len(rods), group.GuideStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Slider guides", str(exc))




class CreateSliderRearRetainerCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Rear Retainer Plate",
                "ToolTip": "Create a conceptual rear cross-plate for a slider guide layout",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "GuideAxis"):
                raise ValueError("Select exactly one WaxMold slider guide-rod layout group.")
            layout = selected[0]
            thickness, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Retainer plate thickness (mm):",
                10.0, 0.1, 1000.0, 2)
            if not ok:
                return
            side_margin, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Side margin beyond guide rods (mm):",
                5.0, 0.1, 1000.0, 2)
            if not ok:
                return
            vertical_margin, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Vertical margin around core (mm):",
                5.0, 0.1, 1000.0, 2)
            if not ok:
                return
            plate = create_slider_rear_retainer_plate(
                App.ActiveDocument, layout, thickness, side_margin, vertical_margin)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider retainer",
                "Created rear retainer plate: {:.2f} × {:.2f} × {:.2f} mm.\
{}"
                .format(plate.PlateWidth.Value, plate.PlateHeight.Value,
                        plate.PlateThickness.Value, plate.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Slider retainer", str(exc))


Gui.addCommand("WaxMold_CreateSliderRearRetainer", CreateSliderRearRetainerCommand())

Gui.addCommand("WaxMold_CreateSliderGuideRods", CreateSliderGuideRodsCommand())

Gui.addCommand("WaxMold_AnalyzeCoreTravel", AnalyzeCoreTravelCommand())

Gui.addCommand("WaxMold_CreatePlanarCore", CreatePlanarCoreCommand())
Gui.addCommand("WaxMold_AnalyzeUndercuts", AnalyzeUndercutsCommand())
Gui.addCommand("WaxMold_AnalyzePattern", AnalyzePatternCommand())
Gui.addCommand("WaxMold_ValidateShape", ValidateShapeCommand())
Gui.addCommand("WaxMold_AnalyzeDraft", AnalyzeDraftCommand())
Gui.addCommand("WaxMold_CreatePartingPlane", CreatePartingPlaneCommand())
Gui.addCommand("WaxMold_CreateSilhouetteCandidates", CreateSilhouetteCandidatesCommand())
Gui.addCommand("WaxMold_CreateMoldBlank", CreateMoldBlankCommand())
Gui.addCommand("WaxMold_CreateMoldBlankFromPartingPlane", CreateMoldBlankFromPartingPlaneCommand())


class CreateSliderCarriageCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Carriage Plate",
                "ToolTip": "Create a conceptual carriage plate with two guide bores",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "GuideAxis"):
                raise ValueError("Select exactly one WaxMold slider guide-rod layout group.")
            layout = selected[0]
            thickness, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Carriage plate thickness (mm):", 12.0, 0.1, 1000.0, 2)
            if not ok: return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Radial clearance around each guide rod (mm):",
                0.1, 0.0, 20.0, 3)
            if not ok: return
            side, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Side margin beyond guide bores (mm):", 5.0, 0.1, 1000.0, 2)
            if not ok: return
            vertical, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Vertical margin around core (mm):", 5.0, 0.1, 1000.0, 2)
            if not ok: return
            offset, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Axial offset beyond core end (mm):", 0.0, 0.0, 1000.0, 2)
            if not ok: return
            carriage = create_slider_carriage_plate(
                App.ActiveDocument, layout, thickness, clearance, side, vertical, offset)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider carriage",
                "Created carriage plate with {} guide bores. Bore diameter: {:.3f} mm.\
{}"
                .format(carriage.GuideBoreCount, carriage.BoreDiameter.Value,
                        carriage.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Slider carriage", str(exc))


Gui.addCommand("WaxMold_CreateSliderCarriage", CreateSliderCarriageCommand())


class CreateSliderGuideBushingsCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Guide Bushings",
                "ToolTip": "Create two conceptual plain bushings for the carriage guide bores",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "BoreDiameter"):
                raise ValueError("Select exactly one WaxMold slider carriage plate.")
            carriage = selected[0]
            inner_clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Radial running clearance to guide rod (mm):",
                0.05, 0.0, 10.0, 3)
            if not ok: return
            outer_clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Radial clearance to carriage bore (mm):",
                0.05, 0.0, 10.0, 3)
            if not ok: return
            extension, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Bushing extension beyond each plate face (mm):",
                0.0, 0.0, 500.0, 2)
            if not ok: return
            group, bushings = create_slider_guide_bushings(
                App.ActiveDocument, carriage, inner_clearance, outer_clearance, extension)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Guide bushings",
                "Created {} conceptual bushings.\
Inner diameter: {:.3f} mm\
Outer diameter: {:.3f} mm\
Length: {:.3f} mm\
{}"
                .format(len(bushings), group.BushingInnerDiameter.Value,
                        group.BushingOuterDiameter.Value, group.BushingLength.Value,
                        group.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Guide bushings", str(exc))


Gui.addCommand("WaxMold_CreateSliderGuideBushings", CreateSliderGuideBushingsCommand())


class CreateSliderStopCollarsCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Stroke Stop Collars",
                "ToolTip": "Create a pair of conceptual adjustable stop collars on slider guide rods",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "GuideAxis"):
                raise ValueError("Select exactly one WaxMold slider guide-rod layout group.")
            layout = selected[0]
            width, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Stop collar axial width (mm):", 8.0, 0.1, 1000.0, 2)
            if not ok: return
            wall, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Radial wall thickness (mm):", 3.0, 0.1, 500.0, 2)
            if not ok: return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Radial clearance to guide rod (mm):", 0.05, 0.0, 20.0, 3)
            if not ok: return
            offset, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold", "Offset beyond full core stroke (mm):", 0.0, 0.0, 5000.0, 2)
            if not ok: return
            group, collars = create_slider_stop_collars(
                App.ActiveDocument, layout, width, wall, clearance, offset)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Stroke stops",
                "Created {} conceptual stop collars.\
Inner diameter: {:.3f} mm\
Outer diameter: {:.3f} mm\
{}"
                .format(len(collars), group.InnerDiameter.Value,
                        group.OuterDiameter.Value, group.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Stroke stops", str(exc))


Gui.addCommand("WaxMold_CreateSliderStopCollars", CreateSliderStopCollarsCommand())


class CreateSplitSliderStopCollarsCommand:
    def GetResources(self):
        return {"MenuText": "Create Split-Clamp Slider Stops",
                "ToolTip": "Create split stop collars with schematic clamp fasteners",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "GuideAxis"):
                raise ValueError("Select exactly one WaxMold slider guide-rod layout group.")
            layout = selected[0]
            specs = [
                ("Collar width (mm):", 8.0, 0.1, 1000.0, 2),
                ("Radial wall thickness (mm):", 3.0, 0.1, 500.0, 2),
                ("Radial rod clearance (mm):", 0.05, 0.0, 20.0, 3),
                ("Offset beyond full stroke (mm):", 0.0, 0.0, 5000.0, 2),
                ("Split slit width (mm):", 1.0, 0.1, 100.0, 2),
                ("Clamp lug thickness (mm):", 6.0, 0.1, 500.0, 2),
                ("Lug radial projection (mm):", 8.0, 0.1, 500.0, 2),
                ("Clamp bolt nominal diameter (mm):", 4.0, 0.5, 100.0, 2),
                ("Bolt-hole radial clearance (mm):", 0.2, 0.0, 10.0, 2),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Split clamp", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            group, collars, bolts = create_split_slider_stop_collars(
                App.ActiveDocument, layout, *values)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Split clamp",
                "Created {} split collars and {} schematic fasteners.\
{}"
                .format(len(collars), len(bolts), group.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Split clamp", str(exc))


Gui.addCommand("WaxMold_CreateSplitSliderStopCollars",
               CreateSplitSliderStopCollarsCommand())


class CreateCoreMountCarriageCommand:
    def GetResources(self):
        return {"MenuText": "Add Core-Mount Bolt Pattern",
                "ToolTip": "Create a derivative carriage with a four-hole core-mount pattern",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "GuideLayout"):
                raise ValueError("Select exactly one WaxMold slider carriage plate.")
            carriage = selected[0]
            specs = [
                ("Bolt nominal diameter (mm):", 5.0, 0.5, 100.0, 2),
                ("Radial hole clearance (mm):", 0.2, 0.0, 10.0, 2),
                ("Bolt pattern offset from core bounds (mm):", 5.0, 0.1, 500.0, 2),
                ("Minimum plate edge distance (mm):", 3.0, 0.1, 100.0, 2),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Core mount", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            result = create_core_mount_carriage(
                App.ActiveDocument, carriage, *values)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Core mount",
                "Created derivative carriage with {} through-holes.\
Hole diameter: {:.3f} mm\
{}"
                .format(result.BoltHoleCount, result.BoltHoleDiameter.Value,
                        result.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core mount", str(exc))


Gui.addCommand("WaxMold_CreateCoreMountCarriage",
               CreateCoreMountCarriageCommand())


class CreateCoreMountFlangeCommand:
    def GetResources(self):
        return {"MenuText": "Create Matching Core-Mount Flange",
                "ToolTip": "Create a frame flange with a bolt pattern matching the selected carriage",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "BoltHoleCenters"):
                raise ValueError("Select exactly one carriage with a core-mount bolt pattern.")
            specs = [
                ("Flange thickness (mm):", 8.0, 0.5, 500.0, 2),
                ("Core aperture clearance (mm):", 0.5, 0.0, 50.0, 2),
                ("Outer edge margin (mm):", 5.0, 0.1, 100.0, 2),
                ("Minimum material web (mm):", 1.5, 0.1, 100.0, 2),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Core flange", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            flange = create_core_mount_flange(App.ActiveDocument, selected[0], *values)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Core flange",
                "Created matching frame flange with {} holes.\
{}"
                .format(flange.BoltHoleCount, flange.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core flange", str(exc))


Gui.addCommand("WaxMold_CreateCoreMountFlange",
               CreateCoreMountFlangeCommand())


class CreateCoreMountFastenersCommand:
    def GetResources(self):
        return {"MenuText": "Create Core-Mount Bolts and Nuts",
                "ToolTip": "Create four schematic hex-head bolts and nuts for a matching flange/carriage pair",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            carriage = next((obj for obj in selected
                             if hasattr(obj, "BoltHoleCenters")), None)
            flange = next((obj for obj in selected
                           if hasattr(obj, "MountCarriage")), None)
            if carriage is None or flange is None:
                raise ValueError("Select exactly one core-mount carriage and its matching flange.")
            specs = [
                ("Hex-head height (mm):", 3.5, 0.5, 100.0, 2),
                ("Hex-head across flats (mm):", 8.0, 1.0, 200.0, 2),
                ("Nut height (mm):", 4.0, 0.5, 100.0, 2),
                ("Nut across flats (mm):", 8.0, 1.0, 200.0, 2),
                ("Nut axial clearance (mm):", 0.2, 0.0, 10.0, 2),
                ("Bolt protrusion beyond nut (mm):", 1.5, 0.0, 50.0, 2),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Core fasteners", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            group, bolts, nuts = create_core_mount_fasteners(
                App.ActiveDocument, carriage, flange, *values)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Core fasteners",
                "Created {} schematic bolts and {} nuts.\
{}"
                .format(len(bolts), len(nuts), group.DesignStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core fasteners", str(exc))


Gui.addCommand("WaxMold_CreateCoreMountFasteners",
               CreateCoreMountFastenersCommand())


class AnalyzeSliderAssemblyMotionCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Full Slider Motion",
                "ToolTip": "Check all moving assembly parts against the fixed frame at sampled stroke positions",
                "Pixmap": ""}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and len(selected) in (3, 4) and
                sum(1 for obj in selected if hasattr(obj, "Group") and not hasattr(obj, "HomePosition")) == 2 and
                sum(1 for obj in selected if hasattr(obj, "TravelDirection") and
                    hasattr(obj, "Travel")) == 1)

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            groups = [obj for obj in selected if hasattr(obj, "Group") and not hasattr(obj, "HomePosition")]
            cores = [obj for obj in selected if hasattr(obj, "TravelDirection") and
                     hasattr(obj, "Travel")]
            setups = [obj for obj in selected if hasattr(obj, "HomePosition") and
                      hasattr(obj, "WorkingPosition")]
            if len(groups) != 2 or len(cores) != 1 or len(setups) > 1:
                raise ValueError("Select two groups, one generated core and optionally one motion setup.")
            core = cores[0]
            moving_label, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Slider motion",
                "Choose the moving assembly group:",
                [group.Label for group in groups], 0, False)
            if not ok:
                return
            moving = next(group for group in groups if group.Label == moving_label)
            fixed = groups[1] if groups[0] == moving else groups[0]
            if not hasattr(moving, "CoreInsert"):
                moving.addProperty("App::PropertyLink", "CoreInsert", "WaxMold")
            moving.CoreInsert = core
            if core not in moving.Group:
                moving.addObject(core)
            samples, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Slider motion",
                "First-issue position refinement iterations:", 20, 1, 40, 1)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Slider motion",
                "Required minimum clearance (mm):", 0.0, 0.0, 100.0, 3)
            if not ok:
                return
            fixed_check, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Slider motion",
                "Stationary frame self-interference check:",
                ["Skip fixed/fixed pairs", "Also check fixed/fixed pairs"], 0, False)
            if not ok:
                return
            setup = setups[0] if setups else None
            result = analyze_slider_assembly_motion(
                App.ActiveDocument, moving, fixed, samples, clearance,
                motion_setup=setup,
                check_fixed_fixed=(fixed_check == "Also check fixed/fixed pairs"))
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider motion",
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Slider motion", str(exc))


Gui.addCommand("WaxMold_AnalyzeSliderAssemblyMotion",
               AnalyzeSliderAssemblyMotionCommand())


class CreateSliderMotionSetupCommand:
    def GetResources(self):
        return {"MenuText": "Configure Slider Home / Working Positions",
                "ToolTip": "Set mechanical travel limits and operating positions without moving the model",
                "Pixmap": ""}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) == 1 and hasattr(selected[0], "Travel")

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "Travel"):
                raise ValueError("Select exactly one generated WaxMold core.")
            core = selected[0]
            stroke = float(core.Travel.Value)
            specs = [
                ("Mechanical minimum (mm):", 0.0, 0.0, stroke),
                ("Mechanical maximum (mm):", stroke, 0.0, stroke),
                ("Home position (mm):", 0.0, 0.0, stroke),
                ("Working position (mm):", stroke, 0.0, stroke),
            ]
            values = []
            for label, default, minimum, maximum in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Motion setup", label,
                    default, minimum, maximum, 3)
                if not ok:
                    return
                values.append(value)
            setup = create_slider_motion_setup(
                App.ActiveDocument, core, values[2], values[3], values[0], values[1])
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Motion setup",
                "Motion range configured.\nHome: {:.3f} mm\nWorking: {:.3f} mm\nOperating travel: {:.3f} mm".format(
                    setup.HomePosition.Value, setup.WorkingPosition.Value,
                    setup.OperatingTravel.Value))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Motion setup", str(exc))


Gui.addCommand("WaxMold_CreateSliderMotionSetup",
               CreateSliderMotionSetupCommand())


class CreateSliderAssemblySnapshotCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Assembly / Exploded Snapshot",
                "ToolTip": "Create safe visual copies of selected slider components in assembled or exploded layout",
                "Pixmap": ""}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) >= 2 and all(
            hasattr(obj, "Shape") for obj in selected)

    def Activated(self):
        try:
            selected = [obj for obj in Gui.Selection.getSelection()
                        if hasattr(obj, "Shape")]
            if len(selected) < 2:
                raise ValueError("Select at least two slider components with Shape geometry.")
            mode, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Slider snapshot", "Snapshot layout:",
                ["assembled", "exploded"], 0, False)
            if not ok:
                return
            distance = 20.0
            if mode == "exploded":
                distance, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Exploded snapshot",
                    "Explode distance (mm):", 20.0, 0.1, 10000.0, 2)
                if not ok:
                    return
            group = create_slider_assembly_snapshot(
                App.ActiveDocument, selected, mode, distance)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider snapshot",
                "Created {} snapshot with {} component copies.\nSource components were not moved.".format(
                    mode, group.ComponentCount))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Slider snapshot", str(exc))


Gui.addCommand("WaxMold_CreateSliderAssemblySnapshot",
               CreateSliderAssemblySnapshotCommand())


class CreateSliderMotionStateSnapshotsCommand:
    def GetResources(self):
        return {"MenuText": "Create Closed / Open Slider States",
                "ToolTip": "Create static geometry snapshots of the configured home and working positions",
                "Pixmap": ""}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        groups = [obj for obj in selected if hasattr(obj, "Group") and
                  not hasattr(obj, "HomePosition")]
        cores = [obj for obj in selected if hasattr(obj, "TravelDirection") and
                 hasattr(obj, "Travel")]
        return App.ActiveDocument is not None and len(groups) == 2 and len(cores) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            groups = [obj for obj in selected if hasattr(obj, "Group") and
                      not hasattr(obj, "HomePosition")]
            cores = [obj for obj in selected if hasattr(obj, "TravelDirection") and
                     hasattr(obj, "Travel")]
            setups = [obj for obj in selected if hasattr(obj, "HomePosition") and
                      hasattr(obj, "WorkingPosition")]
            if len(groups) != 2 or len(cores) != 1 or len(setups) > 1:
                raise ValueError("Select two assembly groups, one core and optionally one motion setup.")
            moving_label, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Motion states", "Choose moving assembly:",
                [group.Label for group in groups], 0, False)
            if not ok:
                return
            moving = next(group for group in groups if group.Label == moving_label)
            fixed = groups[1] if groups[0] == moving else groups[0]
            setup = setups[0] if setups else None
            root = create_slider_motion_state_snapshots(
                App.ActiveDocument, moving, fixed, cores[0], setup)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Motion states",
                "Created closed and open state snapshots.\nHome: {:.3f} mm\nWorking: {:.3f} mm".format(
                    root.HomePosition.Value, root.WorkingPosition.Value))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Motion states", str(exc))


Gui.addCommand("WaxMold_CreateSliderMotionStates",
               CreateSliderMotionStateSnapshotsCommand())



class ExportSliderAssemblySTEPCommand:
    def GetResources(self):
        return {"MenuText": "Export Slider Assembly as STEP",
                "ToolTip": "Export selected slider components or groups as separate STEP solids",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            filename, selected_filter = QtGui.QFileDialog.getSaveFileName(
                None, "WaxMold — Export STEP", "SliderAssembly.step",
                "STEP files (*.step *.stp)")
            if isinstance(filename, (tuple, list)):
                filename = filename[0]
            if not filename:
                return
            if not filename.lower().endswith((".step", ".stp")):
                filename += ".step"
            path, components = export_step_components(selected, filename)
            QtGui.QMessageBox.information(
                None, "WaxMold — STEP export",
                "Exported {} independent solid components.\n{}".format(
                    len(components), path))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — STEP export", str(exc))


Gui.addCommand("WaxMold_ExportSliderAssemblySTEP",
               ExportSliderAssemblySTEPCommand())



class SliderLiveMotionPreviewCommand:
    def GetResources(self):
        return {"MenuText": "Live Slider Motion Preview",
                "ToolTip": "Animate display-only slider copies between configured home and working positions",
                "Pixmap": ""}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        groups = [obj for obj in selected if hasattr(obj, "Group") and
                  not hasattr(obj, "HomePosition")]
        cores = [obj for obj in selected if hasattr(obj, "TravelDirection") and
                 hasattr(obj, "Travel")]
        setups = [obj for obj in selected if hasattr(obj, "HomePosition") and
                  hasattr(obj, "WorkingPosition")]
        return (App.ActiveDocument is not None and len(groups) == 2 and
                len(cores) == 1 and len(setups) <= 1)

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            groups = [obj for obj in selected if hasattr(obj, "Group") and
                      not hasattr(obj, "HomePosition")]
            cores = [obj for obj in selected if hasattr(obj, "TravelDirection") and
                     hasattr(obj, "Travel")]
            setups = [obj for obj in selected if hasattr(obj, "HomePosition") and
                      hasattr(obj, "WorkingPosition")]
            if len(groups) != 2 or len(cores) != 1 or len(setups) > 1:
                raise ValueError("Select two assembly groups, one generated core and optionally one motion setup.")
            moving_label, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Live motion", "Choose the moving assembly:",
                [group.Label for group in groups], 0, False)
            if not ok:
                return
            moving = next(group for group in groups if group.Label == moving_label)
            fixed = groups[1] if groups[0] == moving else groups[0]
            preview = create_slider_motion_preview(
                App.ActiveDocument, moving, fixed, cores[0],
                setups[0] if setups else None)
            Gui.activeDocument().activeView().fitAll()
            dialog = _SliderMotionDialog(preview)
            if hasattr(dialog, "exec"):
                dialog.exec()
            else:
                dialog.exec_()
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Live motion", str(exc))


class _SliderMotionDialog(QtGui.QDialog):
    """Qt timer-driven animation of isolated display-copy objects."""

    def __init__(self, preview):
        super(_SliderMotionDialog, self).__init__()
        self.preview = preview
        self.doc = App.ActiveDocument
        self.home = float(preview.HomePosition.Value)
        self.working = float(preview.WorkingPosition.Value)
        self.position = self.home
        self.direction_sign = 1.0
        self.speed = 1.0
        self.display_parts = list(preview.Group)
        self.setWindowTitle("WaxMold — Slider motion preview")
        self.setMinimumWidth(360)

        layout = QtGui.QVBoxLayout(self)
        self.status = QtGui.QLabel()
        layout.addWidget(self.status)
        self.position_slider = QtGui.QSlider(QtCore.Qt.Horizontal)
        self.position_slider.setRange(0, 1000)
        self.position_slider.valueChanged.connect(self._scrub)
        layout.addWidget(self.position_slider)

        speed_row = QtGui.QHBoxLayout()
        speed_row.addWidget(QtGui.QLabel("Speed"))
        self.speed_slider = QtGui.QSlider(QtCore.Qt.Horizontal)
        self.speed_slider.setRange(1, 5)
        self.speed_slider.setValue(1)
        self.speed_slider.valueChanged.connect(self._set_speed)
        speed_row.addWidget(self.speed_slider)
        layout.addLayout(speed_row)

        controls = QtGui.QHBoxLayout()
        self.play_button = QtGui.QPushButton("Play")
        self.pause_button = QtGui.QPushButton("Pause")
        self.stop_button = QtGui.QPushButton("Stop / Home")
        controls.addWidget(self.play_button)
        controls.addWidget(self.pause_button)
        controls.addWidget(self.stop_button)
        layout.addLayout(controls)
        self.play_button.clicked.connect(self.play)
        self.pause_button.clicked.connect(self.pause)
        self.stop_button.clicked.connect(self.stop)

        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._tick)
        self._apply_position(self.home)

    def _apply_position(self, position):
        self.position = max(min(float(position), max(self.home, self.working)),
                            min(self.home, self.working))
        delta = self.position
        direction = self.preview.TravelDirection
        for part in self.display_parts:
            source = part.SourceComponent
            shape = source.Shape.copy()
            if part.MovesWithSlider and abs(delta) > 1e-12:
                shape.translate(direction * delta)
            part.Shape = shape
        self.preview.CurrentPosition = self.position
        span = self.working - self.home
        fraction = 0.0 if abs(span) < 1e-12 else (self.position - self.home) / span
        self.position_slider.blockSignals(True)
        self.position_slider.setValue(int(round(fraction * 1000.0)))
        self.position_slider.blockSignals(False)
        self.status.setText("Position: {:.3f} mm    Range: {:.3f} → {:.3f} mm".format(
            self.position, self.home, self.working))
        Gui.updateGui()

    def _scrub(self, value):
        self.pause()
        fraction = float(value) / 1000.0
        self._apply_position(self.home + (self.working - self.home) * fraction)

    def _set_speed(self, value):
        self.speed = float(value)

    def play(self):
        if not self.timer.isActive():
            if abs(self.position - self.working) < 1e-9:
                self.direction_sign = -1.0
            elif abs(self.position - self.home) < 1e-9:
                self.direction_sign = 1.0
            self.timer.start()

    def pause(self):
        self.timer.stop()

    def stop(self):
        self.timer.stop()
        self.direction_sign = 1.0
        self._apply_position(self.home)

    def _tick(self):
        span = abs(self.working - self.home)
        if span < 1e-9:
            self.pause()
            return
        step = span / 500.0 * self.speed * self.direction_sign
        next_position = self.position + step
        low, high = min(self.home, self.working), max(self.home, self.working)
        if next_position >= high:
            next_position = high
            self.direction_sign = -1.0
        elif next_position <= low:
            next_position = low
            self.direction_sign = 1.0
        self._apply_position(next_position)

    def closeEvent(self, event):
        self.timer.stop()
        super(_SliderMotionDialog, self).closeEvent(event)


class AnalyzeSliderHardwareInterferenceCommand:
    def GetResources(self):
        return {"MenuText": "Validate Slider Hardware Interference",
                "ToolTip": "Check selected slider hardware groups using recognized pair-specific guide fit clearances and a global fallback",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) < 2:
                raise ValueError("Select at least two slider hardware groups or solid components.")
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Hardware interference",
                "Required minimum pair separation (mm):", 0.0, 0.0, 1000.0, 3)
            if not ok:
                return
            result = analyze_slider_hardware_interference(
                App.ActiveDocument, selected, clearance)
            message = "\n".join(result.Report)
            summary = ("Status: {}\nComponents: {}\nPairs: {}\n"
                       "Collisions: {}\nClearance violations: {}\n"
                       "Unavailable checks: {}\nMinimum separation: {} mm").format(
                result.AnalysisStatus, result.ComponentCount, result.PairCount,
                result.CollisionPairCount, result.ClearanceViolationPairCount,
                result.UnavailablePairCount,
                "unavailable" if result.MinimumPairSeparation.Value < 0 else
                "{:.6f}".format(result.MinimumPairSeparation.Value))
            QtGui.QMessageBox.information(
                None, "WaxMold — Hardware interference",
                summary + "\n\n" + message)
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Hardware interference", str(exc))


class AnalyzeSliderGuideAlignmentCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Slider Guide Alignment",
                "ToolTip": "Check guide rod parallelism, centerline spacing and nominal rod geometry",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1:
                raise ValueError("Select one slider guide layout group.")
            angular, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Guide alignment",
                "Maximum angular deviation (degrees):", 0.1, 0.0, 10.0, 3)
            if not ok:
                return
            spacing, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Guide alignment",
                "Maximum centerline spacing error (mm):", 0.05, 0.0, 100.0, 3)
            if not ok:
                return
            result = analyze_slider_guide_alignment(
                App.ActiveDocument, selected[0], angular, spacing)
            QtGui.QMessageBox.information(
                None, "WaxMold — Guide alignment",
                "Status: {}\n\n".format(result.AnalysisStatus) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Guide alignment", str(exc))


class AnalyzeCoreMountFastenerFitCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Core-Mount Fastener Fit",
                "ToolTip": "Check bolt-hole geometry, shank clearance and nut-bore alignment",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 3

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 3:
                raise ValueError("Select core-mount carriage, matching flange and fastener group.")
            roles = {getattr(item, "ComponentRole", ""): item for item in selected}
            carriage = roles.get("core-mount-carriage")
            flange = roles.get("core-mount-flange")
            fasteners = next((item for item in selected
                              if hasattr(item, "NominalBoltDiameter") and
                              hasattr(item, "NutClearance")), None)
            if carriage is None or flange is None or fasteners is None:
                raise ValueError("Selection must contain one carriage, one flange and one fastener group.")
            angular, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Fastener fit",
                "Maximum axis angular error (degrees):", 0.1, 0.0, 10.0, 3)
            if not ok:
                return
            radial, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Fastener fit",
                "Maximum radial centerline error (mm):", 0.05, 0.0, 10.0, 3)
            if not ok:
                return
            result = analyze_core_mount_fastener_fit(
                App.ActiveDocument, carriage, flange, fasteners, angular, radial)
            QtGui.QMessageBox.information(
                None, "WaxMold — Fastener fit",
                "Status: {}\n\n".format(result.AnalysisStatus) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Fastener fit", str(exc))











class AnalyzeInternalRadiusCandidatesCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Internal Corner Radii",
                "ToolTip": "Screen concave partial cylindrical faces against cutter radius",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            source = _selected_part()
            diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Internal radii",
                "Cutter diameter (mm):", 6.0, 0.01, 500.0, 2)
            if not ok:
                return
            profile, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Internal radii",
                "Cutter profile:", ["flat", "ball", "bullnose"], 0, False)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Internal radii",
                "Radial clearance (mm):", 0.0, 0.0, 50.0, 2)
            if not ok:
                return
            corner = 0.0
            if profile == "bullnose":
                corner, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Internal radii",
                    "Bullnose corner radius (mm):", 1.0, 0.01,
                    diameter * 0.499, 2)
                if not ok:
                    return
            result = analyze_internal_radius_candidates(
                App.ActiveDocument, source, diameter, clearance,
                tool_profile=profile, corner_radius=corner)
            QtGui.QMessageBox.information(
                None, "WaxMold — Internal radii",
                "Status: {}\nCandidates: {}\nCorner fits: {}\nCorner radius too large: {}\nProfile: {}\n\n".format(
                    result.AnalysisStatus, result.CandidateCount,
                    result.CornerFitCount, result.ToolTooLargeCount,
                    result.ToolProfile) + "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Internal radii", str(exc))


Gui.addCommand("WaxMold_AnalyzeInternalRadiusCandidates",
               AnalyzeInternalRadiusCandidatesCommand())


class AnalyzeNarrowMachiningGapsCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Narrow Machining Gaps",
                "ToolTip": "Find opposing planar gaps narrower than the selected cutter",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            source = _selected_part()
            cutter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Narrow gaps",
                "Cutter diameter (mm):", 6.0, 0.01, 500.0, 2)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Narrow gaps",
                "Radial clearance (mm):", 0.0, 0.0, 50.0, 2)
            if not ok:
                return
            result = analyze_narrow_machining_gaps(
                App.ActiveDocument, source, cutter, clearance)
            QtGui.QMessageBox.information(
                None, "WaxMold — Narrow gaps",
                "Status: {}\nCandidate opposing-face pairs: {}\n\n".format(
                    result.AnalysisStatus, result.CandidatePairCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Narrow gaps", str(exc))


Gui.addCommand("WaxMold_AnalyzeNarrowMachiningGaps",
               AnalyzeNarrowMachiningGapsCommand())


class AnalyzeCylindricalMachiningFeaturesCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Cylindrical Machining Features",
                "ToolTip": "Find cylindrical faces and screen likely bore depth/diameter ratios",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            source = _selected_part()
            ratio, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Cylindrical features",
                "Deep-bore minimum length/diameter ratio:", 1.0, 0.0, 1000.0, 2)
            if not ok:
                return
            tool_dia, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Cylindrical features",
                "Cutter diameter for bore-fit check (mm; 0 disables):", 0.0, 0.0, 500.0, 2)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Cylindrical features",
                "Radial clearance (mm):", 0.0, 0.0, 50.0, 2)
            if not ok:
                return
            angle, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Cylindrical features",
                "Cylinder-normal angular tolerance (degrees):",
                5.0, 0.0, 89.0, 1)
            if not ok:
                return
            result = analyze_cylindrical_machining_features(
                App.ActiveDocument, source, ratio, angle,
                tool_dia if tool_dia > 0 else None, clearance)
            QtGui.QMessageBox.information(
                None, "WaxMold — Cylindrical features",
                "Status: {}\nCylindrical faces: {}\nProbable bores: {}\nDeep-bore candidates: {}\nBlind candidates: {}\nThrough candidates: {}\nTool too large: {}\nSkipped: {}\n\n".format(
                    result.AnalysisStatus, result.CylindricalFaceCount,
                    result.ProbableBoreCount, result.DeepBoreCandidateCount,
                    result.ProbableBlindHoleCount, result.ProbableThroughHoleCount,
                    result.ToolTooLargeBoreCount, result.SkippedFaceCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Cylindrical features", str(exc))


Gui.addCommand("WaxMold_AnalyzeCylindricalMachiningFeatures",
               AnalyzeCylindricalMachiningFeaturesCommand())


class AnalyzePlanarMachiningAccessCommand:
    def GetResources(self):
        return {"MenuText": "Screen Planar Machining Access",
                "ToolTip": "Screen planar faces for straight axial cutter access",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            source = next((item for item in selected if hasattr(item, "Shape")), None)
            if source is None:
                raise ValueError("Select a source solid and optional surrounding obstacle components/groups.")
            obstacles = [item for item in selected if item != source]
            x, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Tool approach X:", 0.0, -1e6, 1e6, 3)
            if not ok: return
            y, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Tool approach Y:", 0.0, -1e6, 1e6, 3)
            if not ok: return
            z, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Tool approach Z:", 1.0, -1e6, 1e6, 3)
            if not ok: return
            diameter, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Cutter diameter (mm):", 6.0, 0.1, 500.0, 2)
            if not ok: return
            reach, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Total exposed tool length (mm):", 30.0, 0.1, 5000.0, 2)
            if not ok: return
            flute_length, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Machining access",
                "Flute / cutting-edge length (mm; must not exceed exposed reach):",
                min(20.0, reach), 0.1, reach, 2)
            if not ok: return
            shank_diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Machining access",
                "Shank diameter (mm; 0 only when flute length equals exposed reach):",
                diameter, 0.0, 1000.0, 2)
            if not ok: return
            shank_clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Machining access", "Shank radial clearance (mm):",
                0.5, 0.0, 50.0, 2)
            if not ok: return
            shank_transition_length = 0.0
            if flute_length < reach:
                shank_transition_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Machining access",
                    "Conical transition length between flute and shank (mm):",
                    min(2.0, reach - flute_length), 0.0, reach - flute_length, 2)
                if not ok: return
            angle, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Face-normal angular tolerance (degrees):", 5.0, 0.0, 89.0, 1)
            if not ok: return
            clearance, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Radial tool-envelope clearance (mm):", 0.5, 0.0, 50.0, 2)
            if not ok: return
            neck_diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Machining access",
                "Neck diameter (mm; 0 disables):", 0.0, 0.0, 1000.0, 2)
            if not ok: return
            neck_length = 0.0
            neck_clearance = 0.5
            if neck_diameter > 0:
                neck_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Machining access",
                    "Neck length behind exposed cutter (mm):", 20.0, 0.1, 5000.0, 2)
                if not ok: return
                neck_clearance, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Machining access",
                    "Neck radial clearance (mm):", 0.5, 0.0, 50.0, 2)
                if not ok: return
                neck_transition_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Machining access",
                    "Neck-to-shank taper length (mm; 0 = straight neck):",
                    0.0, 0.0, neck_length, 2)
                if not ok: return
                relief_available_length = max(0.0, neck_length - neck_transition_length)
                neck_relief_diameter = neck_relief_length = 0.0
                neck_relief_blend_radius = 0.0
                neck_relief_offset = 0.0
                if relief_available_length > 0.01:
                    neck_relief_diameter, ok = QtGui.QInputDialog.getDouble(
                        None, "WaxMold — Machining access",
                        "Reduced neck-relief diameter (mm; 0 disables):",
                        0.0, 0.0, max(0.0, neck_diameter - 0.01), 2)
                    if not ok: return
                    if neck_relief_diameter > 0:
                        neck_relief_length, ok = QtGui.QInputDialog.getDouble(
                            None, "WaxMold — Machining access",
                            "Neck-relief axial length (mm):",
                            min(2.0, relief_available_length), 0.01,
                            relief_available_length, 2)
                        if not ok: return
                        neck_relief_offset, ok = QtGui.QInputDialog.getDouble(
                            None, "WaxMold — Machining access",
                            "Relief start offset from neck start (mm):",
                            max(0.0, relief_available_length - neck_relief_length),
                            0.0, max(0.0, relief_available_length - neck_relief_length), 2)
                        if not ok: return
                        relief_before = neck_relief_offset
                        relief_after = max(0.0, relief_available_length - neck_relief_offset - neck_relief_length)
                        blend_adjacent_candidates = [v for v in (relief_before, relief_after, neck_transition_length) if v > 0.01]
                        blend_adjacent_length = min(blend_adjacent_candidates) if blend_adjacent_candidates else 0.0
                        max_blend_radius = min(
                            0.5 * (neck_diameter - neck_relief_diameter),
                            0.5 * neck_relief_length,
                            blend_adjacent_length)
                        neck_relief_blend_radius, ok = QtGui.QInputDialog.getDouble(
                            None, "WaxMold — Machining access",
                            "Relief shoulder fillet radius (mm; 0 disables):",
                            min(0.2, max_blend_radius * 0.5),
                            0.0, max(0.0, max_blend_radius - 0.001), 2)
                        if not ok: return
            else:
                neck_transition_length = 0.0
                neck_relief_diameter = neck_relief_length = 0.0
                neck_relief_blend_radius = 0.0
                neck_relief_offset = 0.0
            holder_diameter, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Holder diameter (mm; 0 disables):", 0.0, 0.0, 1000.0, 2)
            if not ok: return
            holder_length = 0.0
            holder_clearance = 0.5
            if holder_diameter > 0:
                holder_length, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Holder length behind exposed cutter (mm):", 20.0, 0.1, 5000.0, 2)
                if not ok: return
                holder_clearance, ok = QtGui.QInputDialog.getDouble(None, "WaxMold — Machining access", "Holder radial clearance (mm):", 0.5, 0.0, 50.0, 2)
                if not ok: return
            profile, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Machining access", "Cutter profile:",
                ["flat", "ball", "bullnose"], 0, False)
            if not ok: return
            corner_radius = 0.0
            if profile == "bullnose":
                corner_radius, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Machining access", "Bullnose corner radius (mm):",
                    1.0, 0.01, diameter / 2.0 - 0.001, 2)
                if not ok: return
            result = analyze_planar_machining_access(
                App.ActiveDocument, source, App.Vector(x, y, z),
                diameter, reach, obstacles, angle, clearance,
                1e-7, holder_diameter, holder_length, holder_clearance,
                profile, corner_radius, neck_diameter, neck_length,
                neck_clearance, flute_length, shank_diameter, shank_clearance,
                shank_transition_length, neck_transition_length,
                neck_relief_diameter, neck_relief_length,
                neck_relief_blend_radius, neck_relief_offset)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Machining access",
                "Status: {}\\nFully accessible faces: {}\\nPartially accessible faces: {}\\nBlocked faces: {}\\nAccessible samples: {}/{}\\nShank-transition-blocked faces: {}\\nShank-blocked faces: {}\\nNeck-blocked faces: {}\\nHolder-blocked faces: {}\\nSkipped faces: {}\\n\\n".format(
                    result.AnalysisStatus, result.AccessibleFaceCount,
                    result.PartiallyAccessibleFaceCount, result.BlockedFaceCount,
                    result.AccessibleSampleCount, result.TestedSampleCount,
                    result.ShankTransitionBlockedFaceCount, result.ShankBlockedFaceCount,
                    result.NeckBlockedFaceCount,
                    result.HolderBlockedFaceCount, result.SkippedFaceCount) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Machining access", str(exc))


class AnalyzePlanarMachiningDirectionsCommand:
    def GetResources(self):
        return {"MenuText": "Compare Six Machining Directions",
                "ToolTip": "Compare cutter and holder access from the six principal axes",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            source = next((item for item in selected if hasattr(item, "Shape")), None)
            if source is None:
                raise ValueError("Select a source solid and optional surrounding obstacle components/groups.")
            obstacles = [item for item in selected if item != source]
            diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Cutter diameter (mm):",
                6.0, 0.1, 500.0, 2)
            if not ok: return
            reach, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Total exposed tool length (mm):",
                30.0, 0.1, 5000.0, 2)
            if not ok: return
            flute_length, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison",
                "Flute / cutting-edge length (mm; must not exceed exposed reach):",
                min(20.0, reach), 0.1, reach, 2)
            if not ok: return
            shank_diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison",
                "Shank diameter (mm; 0 only when flute length equals exposed reach):",
                diameter, 0.0, 1000.0, 2)
            if not ok: return
            shank_clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Shank radial clearance (mm):",
                0.5, 0.0, 50.0, 2)
            if not ok: return
            shank_transition_length = 0.0
            if flute_length < reach:
                shank_transition_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison",
                    "Conical transition length between flute and shank (mm):",
                    min(2.0, reach - flute_length), 0.0, reach - flute_length, 2)
                if not ok: return
            angle, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Face-normal angular tolerance (degrees):",
                5.0, 0.0, 89.0, 1)
            if not ok: return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Radial cutter clearance (mm):",
                0.5, 0.0, 50.0, 2)
            if not ok: return
            holder_diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Holder diameter (mm; 0 disables):",
                0.0, 0.0, 1000.0, 2)
            if not ok: return
            holder_length = holder_clearance = 0.0
            if holder_diameter > 0:
                holder_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison", "Holder length (mm):",
                    20.0, 0.1, 5000.0, 2)
                if not ok: return
                holder_clearance, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison", "Holder radial clearance (mm):",
                    0.5, 0.0, 50.0, 2)
                if not ok: return
            axes = [App.Vector(1, 0, 0), App.Vector(-1, 0, 0),
                    App.Vector(0, 1, 0), App.Vector(0, -1, 0),
                    App.Vector(0, 0, 1), App.Vector(0, 0, -1)]
            profile, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Direction comparison", "Cutter profile:",
                ["flat", "ball", "bullnose"], 0, False)
            if not ok: return
            corner_radius = 0.0
            if profile == "bullnose":
                corner_radius, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison", "Bullnose corner radius (mm):",
                    1.0, 0.01, diameter / 2.0 - 0.001, 2)
                if not ok: return
            neck_diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Direction comparison", "Neck diameter (mm; 0 disables):",
                0.0, 0.0, 1000.0, 2)
            if not ok: return
            neck_length = neck_clearance = 0.0
            if neck_diameter > 0:
                neck_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison", "Neck length behind exposed cutter (mm):",
                    20.0, 0.1, 5000.0, 2)
                if not ok: return
                neck_clearance, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison", "Neck radial clearance (mm):",
                    0.5, 0.0, 50.0, 2)
                if not ok: return
                neck_transition_length, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Direction comparison",
                    "Neck-to-shank taper length (mm; 0 = straight neck):",
                    0.0, 0.0, neck_length, 2)
                if not ok: return
                relief_available_length = max(0.0, neck_length - neck_transition_length)
                neck_relief_diameter = neck_relief_length = 0.0
                neck_relief_blend_radius = 0.0
                if relief_available_length > 0.01:
                    neck_relief_diameter, ok = QtGui.QInputDialog.getDouble(
                        None, "WaxMold — Direction comparison",
                        "Reduced neck-relief diameter (mm; 0 disables):",
                        0.0, 0.0, max(0.0, neck_diameter - 0.01), 2)
                    if not ok: return
                    if neck_relief_diameter > 0:
                        neck_relief_length, ok = QtGui.QInputDialog.getDouble(
                            None, "WaxMold — Direction comparison",
                            "Neck-relief axial length (mm):",
                            min(2.0, relief_available_length), 0.01,
                            relief_available_length, 2)
                        if not ok: return
                        main_neck_length = max(
                            0.0, relief_available_length - neck_relief_length)
                        blend_adjacent_length = min(
                            main_neck_length if main_neck_length > 0.01 else neck_transition_length,
                            neck_transition_length if neck_transition_length > 0.01 else main_neck_length)
                        max_blend_radius = min(
                            0.5 * (neck_diameter - neck_relief_diameter),
                            0.5 * neck_relief_length,
                            blend_adjacent_length)
                        neck_relief_blend_radius, ok = QtGui.QInputDialog.getDouble(
                            None, "WaxMold — Direction comparison",
                            "Relief shoulder fillet radius (mm; 0 disables):",
                            min(0.2, max_blend_radius * 0.5),
                            0.0, max(0.0, max_blend_radius - 0.001), 2)
                        if not ok: return
            else:
                neck_transition_length = 0.0
                neck_relief_diameter = neck_relief_length = 0.0
                neck_relief_blend_radius = 0.0
            result = analyze_planar_machining_directions(
                App.ActiveDocument, source, axes, diameter, reach, obstacles,
                angle, clearance, holder_diameter, holder_length,
                holder_clearance, 1e-7, profile, corner_radius,
                neck_diameter, neck_length, neck_clearance,
                flute_length, shank_diameter, shank_clearance,
                shank_transition_length, neck_transition_length,
                neck_relief_diameter, neck_relief_length,
                neck_relief_blend_radius)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Direction comparison",
                "Status: {}\\nCandidate directions: {}\\nAccessible face results: {}\\nBlocked face results: {}\\nShank-transition-blocked results: {}\\nShank-blocked results: {}\\nNeck-blocked results: {}\\nHolder-blocked results: {}\\n\\n".format(
                    result.AnalysisStatus, result.CandidateDirectionCount,
                    result.AccessibleFaceCountTotal, result.BlockedFaceCountTotal,
                    result.ShankTransitionBlockedFaceCountTotal,
                    result.ShankBlockedFaceCountTotal,
                    result.NeckBlockedFaceCountTotal,
                    result.HolderBlockedFaceCountTotal) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Direction comparison", str(exc))


Gui.addCommand("WaxMold_CompareSixMachiningDirections",
               AnalyzePlanarMachiningDirectionsCommand())


Gui.addCommand("WaxMold_ScreenPlanarMachiningAccess",
               AnalyzePlanarMachiningAccessCommand())


class CreateHelicalFlutePreviewCommand:
    def GetResources(self):
        return {"MenuText": "Create Helical Flute Centerline Preview",
                "ToolTip": "Display helical flute reference curves for a machining report",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "PreviewSampleAvailable"):
                raise ValueError("Select one planar machining-access report.")
            report = selected[0]
            count, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Helical flute preview",
                "Number of flute reference curves:", 2, 1, 8)
            if not ok:
                return
            pitch, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Helical flute preview",
                "Helix pitch (mm per revolution):", 20.0, 0.1, 10000.0, 2)
            if not ok:
                return
            default_radius = 0.38 * report.ToolDiameter.Value
            radius, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Helical flute preview",
                "Centerline radius (mm):", default_radius,
                0.01, max(0.02, 0.499 * report.ToolDiameter.Value), 3)
            if not ok:
                return
            preview = create_helical_flute_centerline_preview(
                App.ActiveDocument, report, count, pitch, radius)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Helical flute preview",
                "Created {} helical reference curves.\n"
                "These are centerlines only, not flute grooves or cutting solids.\n"
                "Collision analysis still uses the conservative cutter envelope."
                .format(preview.FluteCount))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Helical flute preview", str(exc))


Gui.addCommand("WaxMold_CreateHelicalFlutePreview",
               CreateHelicalFlutePreviewCommand())


class CreateHelicalFlutedCutterCommand:
    def GetResources(self):
        return {"MenuText": "Create Approximate Helical-Fluted Cutter",
                "ToolTip": "Create a flat-end cutter B-rep with swept helical groove cuts",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "PreviewSampleAvailable"):
                raise ValueError("Select one planar machining-access report.")
            report = selected[0]
            count, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Helical cutter", "Number of helical flutes:", 2, 1, 8)
            if not ok: return
            pitch, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Helical cutter", "Helix pitch (mm per revolution):", 20.0, 0.1, 10000.0, 2)
            if not ok: return
            groove_radius, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Helical cutter", "Circular groove tool radius (mm):",
                max(0.05, 0.12 * report.ToolDiameter.Value), 0.01, 0.49 * report.ToolDiameter.Value, 3)
            if not ok: return
            groove_depth, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Helical cutter", "Approximate radial groove depth (mm):",
                max(0.05, 0.08 * report.ToolDiameter.Value), 0.01, 0.99 * report.ToolDiameter.Value, 3)
            if not ok: return
            cutter = create_helical_fluted_cutter(
                App.ActiveDocument, report, count, pitch, groove_radius, groove_depth)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Helical cutter",
                "Created an approximate single-solid cutter B-rep.\n"
                "This is a geometric concept, not a production tool model.\n"
                "Rake/relief faces, edge honing, runout and cutting loads are not modeled.")
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Helical cutter", str(exc))


Gui.addCommand("WaxMold_CreateHelicalFlutedCutter",
               CreateHelicalFlutedCutterCommand())


class AnalyzeHelicalFlutedCutterCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Helical-Fluted Cutter",
                "ToolTip": "Check B-rep integrity and volume removal of the approximate cutter",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            cutter = _selected_part()
            report = analyze_helical_fluted_cutter(App.ActiveDocument, cutter)
            QtGui.QMessageBox.information(
                None, "WaxMold — Cutter integrity",
                "Status: {}\\n".format(report.AnalysisStatus) +
                "Solids: {}\\n".format(report.SolidCount) +
                "Blank volume: {:.3f} mm³\\n".format(report.BlankVolume.Value) +
                "Actual volume: {:.3f} mm³\\n".format(report.ActualVolume.Value) +
                "Removed volume: {:.3f} mm³ ({:.2f}%)\\n\\n".format(
                    report.RemovedVolume.Value, 100.0 * report.RemovedVolumeFraction) +
                "\\n".join(report.Findings))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Cutter integrity", str(exc))


Gui.addCommand("WaxMold_AnalyzeHelicalFlutedCutter",
               AnalyzeHelicalFlutedCutterCommand())


class CreateConservativeToolEnvelopeCommand:
    def GetResources(self):
        return {"MenuText": "Create Conservative Tool Collision Envelope",
                "ToolTip": "Create a full-radius cutter envelope with radial clearance",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            report = _selected_part()
            envelope = create_conservative_tool_collision_envelope(
                App.ActiveDocument, report)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Collision envelope",
                "Created a separate conservative final-position envelope.\\n"
                "Full cutter radius plus radial clearance is retained; flute valleys are ignored.\\n"
                "Shank, neck, holder, spindle and swept toolpath are not included.")
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Collision envelope", str(exc))


Gui.addCommand("WaxMold_CreateConservativeToolEnvelope",
               CreateConservativeToolEnvelopeCommand())


class CreateConservativeToolAssemblyEnvelopeCommand:
    def GetResources(self):
        return {"MenuText": "Create Conservative Tool Assembly Envelope",
                "ToolTip": "Create a full-radius final-position envelope including cutter, shank, neck and holder",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            report = _selected_part()
            envelope = create_conservative_tool_assembly_envelope(
                App.ActiveDocument, report)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Tool assembly envelope",
                "Created a conservative final-position compound.\\n"
                "Cutter, optional transition, shank, full-diameter neck and holder are included.\\n"
                "Flute valleys and neck reliefs are filled. No spindle or swept toolpath is included.")
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Tool assembly envelope", str(exc))


Gui.addCommand("WaxMold_CreateConservativeToolAssemblyEnvelope",
               CreateConservativeToolAssemblyEnvelopeCommand())


class AnalyzeToolAssemblyApproachSweepCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Tool Assembly Approach Sweep",
                "ToolTip": "Check cutter, shank, neck and holder along a straight axial approach",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            envelope = next((item for item in selected
                             if hasattr(item, "MachiningReport") and
                             hasattr(item, "ComponentEnvelopeTypes")), None)
            if envelope is None:
                raise ValueError("Select a conservative tool assembly envelope and any additional obstacles.")
            obstacles = [item for item in selected if item != envelope]
            retract, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool approach sweep",
                "Retract distance before final position (mm):",
                25.0, 0.1, 10000.0, 2)
            if not ok:
                return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool approach sweep",
                "Required clearance (mm):", 0.0, 0.0, 1000.0, 3)
            if not ok:
                return
            result = analyze_tool_assembly_approach_sweep(
                App.ActiveDocument, envelope, obstacles, retract, clearance)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Tool approach sweep",
                "Status: {}\\n".format(result.AnalysisStatus) +
                "Collisions: {}\\n".format(result.CollisionCount) +
                "Clearance violations: {}\\n".format(result.ClearanceViolationCount) +
                "Incomplete checks: {}\\n\\n".format(result.UnavailableCheckCount) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Tool approach sweep", str(exc))


Gui.addCommand("WaxMold_AnalyzeToolAssemblyApproachSweep",
               AnalyzeToolAssemblyApproachSweepCommand())


class AnalyzeToolAssemblyPolylineFeedCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Tool Assembly Polyline Feed",
                "ToolTip": "Check cutter, shank, neck and holder along a connected feed wire, including discretized curves",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            envelope = next((item for item in selected
                             if hasattr(item, "MachiningReport") and
                             hasattr(item, "ComponentEnvelopeTypes")), None)
            path = next((item for item in selected
                         if item != envelope and hasattr(item, "Shape") and
                         len(getattr(item.Shape, "Wires", [])) == 1), None)
            if envelope is None or path is None:
                raise ValueError("Select one conservative tool assembly envelope and one open Part wire. Other selected solids are treated as obstacles.")
            obstacles = [item for item in selected if item not in (envelope, path)]
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Polyline feed sweep",
                "Required clearance (mm):", 0.0, 0.0, 1000.0, 3)
            if not ok:
                return
            deflection, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Polyline feed sweep",
                "Maximum curve chord deflection (mm):",
                0.25, 0.001, 100.0, 3)
            if not ok:
                return
            result = analyze_tool_assembly_polyline_sweep(
                App.ActiveDocument, envelope, path, obstacles, clearance,
                curve_deflection=deflection)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Polyline feed sweep",
                "Status: {}\\n".format(result.AnalysisStatus) +
                "Segments: {}\\n".format(result.SegmentCount) +
                "Path length: {:.3f} mm\\n".format(result.PathLength.Value) +
                "Collisions: {}\\n".format(result.CollisionCount) +
                "Clearance violations: {}\\n".format(result.ClearanceViolationCount) +
                "Incomplete checks: {}\\n\\n".format(result.UnavailableCheckCount) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Polyline feed sweep", str(exc))


Gui.addCommand("WaxMold_AnalyzeToolAssemblyPolylineFeed",
               AnalyzeToolAssemblyPolylineFeedCommand())



class AnalyzeToolAssemblyRotarySweepCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Tool Assembly Rotary Sweep",
                "ToolTip": "Check continuous rotation of the tool assembly about one fixed pivot and axis",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            envelope = next((item for item in selected
                             if hasattr(item, "MachiningReport") and
                             hasattr(item, "ComponentEnvelopeTypes")), None)
            if envelope is None:
                raise ValueError("Select a conservative tool assembly envelope and optional obstacles.")
            obstacles = [item for item in selected if item != envelope]
            values = []
            prompts = [("Pivot X (mm):", 0.0), ("Pivot Y (mm):", 0.0),
                       ("Pivot Z (mm):", 0.0), ("Axis X:", 0.0),
                       ("Axis Y:", 0.0), ("Axis Z:", 1.0),
                       ("Rotation angle (degrees):", 90.0)]
            for prompt, default in prompts:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Rotary sweep", prompt, default,
                    -100000.0, 100000.0, 4)
                if not ok:
                    return
                values.append(value)
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Rotary sweep", "Required clearance (mm):",
                0.0, 0.0, 1000.0, 3)
            if not ok:
                return
            pivot = App.Vector(*values[:3])
            axis = App.Vector(*values[3:6])
            result = analyze_tool_assembly_rotary_sweep(
                App.ActiveDocument, envelope, pivot, axis, values[6],
                obstacles, clearance)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Rotary sweep",
                "Status: {}\n".format(result.AnalysisStatus) +
                "Swept components: {}\n".format(result.SweptComponentCount) +
                "Collisions: {}\n".format(result.CollisionCount) +
                "Clearance violations: {}\n".format(result.ClearanceViolationCount) +
                "Unavailable checks: {}\n\n".format(result.UnavailableCheckCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Rotary sweep", str(exc))


Gui.addCommand("WaxMold_AnalyzeToolAssemblyRotarySweep",
               AnalyzeToolAssemblyRotarySweepCommand())




class AnalyzeToolAssemblyPoseSequenceCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Tool Assembly Pose Sequence",
                "ToolTip": "Check discrete tool positions and orientations against the source part and selected obstacles",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            envelope = next((item for item in selected
                             if hasattr(item, "MachiningReport") and
                             hasattr(item, "ComponentEnvelopeTypes")), None)
            if envelope is None:
                raise ValueError("Select a conservative tool assembly envelope and optional solid obstacles.")
            obstacles = [item for item in selected if item != envelope]
            text, ok = QtGui.QInputDialog.getMultiLineText(
                None, "WaxMold — Tool pose sequence",
                "One pose per line: dx,dy,dz,axisX,axisY,axisZ,angleDegrees\n"
                "Offsets are relative to the machining preview tip. Example:\n"
                "0,0,0,0,0,1,0\n"
                "0,0,5,0,1,0,15")
            if not ok:
                return
            poses = []
            for line_number, line in enumerate(str(text).splitlines(), 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                values = [float(value.strip()) for value in line.split(",")]
                if len(values) != 7:
                    raise ValueError("Line {} must contain exactly seven comma-separated numbers.".format(line_number))
                poses.append((App.Vector(*values[:3]), App.Vector(*values[3:6]), values[6]))
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool pose sequence",
                "Required clearance (mm):", 0.0, 0.0, 1000.0, 3)
            if not ok:
                return
            result = analyze_tool_assembly_pose_sequence(
                App.ActiveDocument, envelope, poses, obstacles, clearance)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Tool pose sequence",
                "Status: {}\n".format(result.AnalysisStatus) +
                "Poses: {}\n".format(result.PoseCount) +
                "Collisions: {}\n".format(result.CollisionCount) +
                "Clearance violations: {}\n".format(result.ClearanceViolationCount) +
                "Unavailable checks: {}\n\n".format(result.UnavailableCheckCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Tool pose sequence", str(exc))


Gui.addCommand("WaxMold_AnalyzeToolAssemblyPoseSequence",
               AnalyzeToolAssemblyPoseSequenceCommand())



class AnalyzeCoreRemovalServiceabilityCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Core Removal / Serviceability",
                "ToolTip": "Check a straight-line core extraction path after mount fasteners are removed",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            core = next((item for item in selected
                         if hasattr(item, "TravelDirection") and
                         hasattr(item, "Travel") and hasattr(item, "Shape")), None)
            if core is None:
                raise ValueError("Select a generated WaxMold core insert and any surrounding obstacles.")
            fasteners = next((item for item in selected
                              if hasattr(item, "NominalBoltDiameter") and
                              hasattr(item, "NutClearance")), None)
            obstacles = [item for item in selected if item not in (core, fasteners)]
            x, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Core removal", "Removal direction X:", 0.0, -1e6, 1e6, 3)
            if not ok:
                return
            y, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Core removal", "Removal direction Y:", 0.0, -1e6, 1e6, 3)
            if not ok:
                return
            z, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Core removal", "Removal direction Z:", 1.0, -1e6, 1e6, 3)
            if not ok:
                return
            distance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Core removal", "Extraction distance (mm):", 50.0, 0.1, 5000.0, 2)
            if not ok:
                return
            engagement, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Core removal", "Initial seated zone excluded (mm):", 1.0, 0.0, 500.0, 2)
            if not ok:
                return
            result = analyze_core_removal_serviceability(
                App.ActiveDocument, core, App.Vector(x, y, z),
                distance, obstacles, fasteners, engagement)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Core removal",
                "Status: {}\\n".format(result.AnalysisStatus) +
                "Blocked obstacles: {} / {}\\n\\n".format(
                    result.BlockedObstacleCount, result.ObstacleCount) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core removal", str(exc))


Gui.addCommand("WaxMold_AnalyzeCoreRemovalServiceability",
               AnalyzeCoreRemovalServiceabilityCommand())



class AnalyzeAssemblyServiceSequenceCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Assembly / Service Sequence",
                "ToolTip": "Check a selected installation order and reverse disassembly path",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) < 2:
                raise ValueError("Select at least two solid components in installation order.")
            answer = QtGui.QMessageBox.question(
                None, "WaxMold — Sequence order",
                "Use the current selection order as the installation order?\n"
                "Disassembly will be checked in reverse order.",
                QtGui.QMessageBox.Yes | QtGui.QMessageBox.No,
                QtGui.QMessageBox.Yes)
            if answer != QtGui.QMessageBox.Yes:
                return
            x, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Assembly path", "Approach direction X:", 0.0, -1e6, 1e6, 3)
            if not ok:
                return
            y, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Assembly path", "Approach direction Y:", 0.0, -1e6, 1e6, 3)
            if not ok:
                return
            z, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Assembly path", "Approach direction Z:", 1.0, -1e6, 1e6, 3)
            if not ok:
                return
            distance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Assembly path", "Approach distance (mm):", 50.0, 0.1, 5000.0, 2)
            if not ok:
                return
            engagement, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Assembly path", "Final engagement zone excluded (mm):", 2.0, 0.0, 500.0, 2)
            if not ok:
                return
            result = analyze_assembly_service_sequence(
                App.ActiveDocument, selected, App.Vector(x, y, z),
                distance, engagement)
            QtGui.QMessageBox.information(
                None, "WaxMold — Assembly / service sequence",
                "Status: {}\n".format(result.AnalysisStatus) +
                "Blocked steps: {} / {}\n\n".format(
                    result.BlockedStepCount, result.ComponentCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Assembly / service sequence", str(exc))


Gui.addCommand("WaxMold_AnalyzeAssemblyServiceSequence",
               AnalyzeAssemblyServiceSequenceCommand())


class AnalyzeCoreMountSocketAccessCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Core-Mount Socket Access",
                "ToolTip": "Check socket access envelopes around bolt heads and nuts",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 3

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            roles = {getattr(item, "ComponentRole", ""): item for item in selected}
            carriage = roles.get("core-mount-carriage")
            flange = roles.get("core-mount-flange")
            fasteners = next((item for item in selected
                              if hasattr(item, "NominalBoltDiameter") and
                              hasattr(item, "NutClearance")), None)
            if carriage is None or flange is None or fasteners is None:
                raise ValueError("Select carriage, matching flange and fastener group; optionally select surrounding obstacles.")
            obstacles = [item for item in selected
                         if item not in (carriage, flange, fasteners)]
            depth, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Socket access",
                "Axial socket approach depth (mm):", 15.0, 0.1, 500.0, 2)
            if not ok:
                return
            radial, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Socket access",
                "Radial clearance around fastener corners (mm):", 1.5, 0.0, 50.0, 2)
            if not ok:
                return
            wall, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Socket access",
                "Socket wall thickness (mm):", 2.5, 0.1, 30.0, 2)
            if not ok:
                return
            result = analyze_core_mount_socket_access(
                App.ActiveDocument, carriage, flange, fasteners,
                obstacles, depth, radial, wall)
            QtGui.QMessageBox.information(
                None, "WaxMold — Socket access",
                "Status: {}\n".format(result.AnalysisStatus) +
                "Blocked envelopes: {} / {}\n\n".format(
                    result.BlockedAccessCount, result.EnvelopeCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Socket access", str(exc))


Gui.addCommand("WaxMold_AnalyzeCoreMountSocketAccess",
               AnalyzeCoreMountSocketAccessCommand())


Gui.addCommand("WaxMold_AnalyzeCoreMountFastenerFit",
               AnalyzeCoreMountFastenerFitCommand())


Gui.addCommand("WaxMold_AnalyzeSliderGuideAlignment",
               AnalyzeSliderGuideAlignmentCommand())


Gui.addCommand("WaxMold_ValidateSliderHardwareInterference",
               AnalyzeSliderHardwareInterferenceCommand())


Gui.addCommand("WaxMold_LiveSliderMotionPreview",
               SliderLiveMotionPreviewCommand())


class RunComprehensiveMachiningAssessmentCommand:
    def GetResources(self):
        return {"MenuText": "Run Comprehensive Machining Assessment",
                "ToolTip": "Screen the part from a full-sphere field of tool directions and summarize machining features",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 1

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            source = next((item for item in selected if hasattr(item, "Shape")), None)
            if source is None:
                raise ValueError("Select one valid source solid and optional obstacle solids/groups.")
            obstacles = [item for item in selected if item != source]
            diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Comprehensive machining",
                "Cutter diameter (mm):", 6.0, 0.1, 500.0, 3)
            if not ok: return
            reach, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Comprehensive machining",
                "Total exposed tool reach (mm):", 30.0, 0.1, 5000.0, 3)
            if not ok: return
            samples, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Comprehensive machining",
                "Full-sphere direction samples (6–512):", 42, 6, 512, 1)
            if not ok: return
            angular, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Comprehensive machining",
                "Face-normal tolerance (degrees):", 5.0, 0.0, 89.0, 1)
            if not ok: return
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Comprehensive machining",
                "Radial cutter clearance (mm):", 0.5, 0.0, 100.0, 3)
            if not ok: return
            profile, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Comprehensive machining",
                "Cutter profile:", ["flat", "ball", "bullnose"], 0, False)
            if not ok: return
            corner = 0.0
            if profile == "bullnose":
                corner, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Comprehensive machining",
                    "Bullnose corner radius (mm):", 1.0, 0.01,
                    diameter * 0.5 - 0.001, 3)
                if not ok: return
            result = analyze_comprehensive_machining(
                App.ActiveDocument, source, diameter, reach, samples,
                obstacles, angular, clearance, profile, corner)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Comprehensive machining",
                "Status: {}\\n".format(result.AnalysisStatus) +
                "Direction samples: {}\\n".format(result.DirectionSampleCount) +
                "Successful directions: {}\\n".format(result.SuccessfulDirectionCount) +
                "Best sampled axis: ({:.4f}, {:.4f}, {:.4f})\\n".format(
                    result.BestSampledDirection.x, result.BestSampledDirection.y,
                    result.BestSampledDirection.z) +
                "Cylindrical features: {}\\n".format(result.CylindricalFeatureCount) +
                "Narrow-gap candidates: {}\\n".format(result.NarrowGapCandidateCount) +
                "Internal-radius candidates: {}\\n\\n".format(
                    result.InternalRadiusCandidateCount) +
                "\\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Comprehensive machining", str(exc))


Gui.addCommand("WaxMold_RunComprehensiveMachiningAssessment",
               RunComprehensiveMachiningAssessmentCommand())


class CreateCAMToolDefinitionCommand:
    def GetResources(self):
        return {"MenuText": "Create CAM Tool Definition",
                "ToolTip": "Create a user-dimensioned WaxMold cutter-library entry",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        try:
            kind, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Tool library", "Tool type:",
                list(TOOL_KINDS), 0, False)
            if not ok: return
            diameter, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool library", "Nominal diameter (mm):",
                6.0, 0.01, 500.0, 3)
            if not ok: return
            cutting, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool library", "Cutting length (mm):",
                20.0, 0.01, 5000.0, 3)
            if not ok: return
            reach, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool library", "Overall exposed reach (mm):",
                max(30.0, cutting), cutting, 10000.0, 3)
            if not ok: return
            shank, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool library", "Shank diameter (mm):",
                diameter, 0.01, 1000.0, 3)
            if not ok: return
            flutes, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Tool library", "Flute count (0 if not applicable):",
                4, 0, 32, 1)
            if not ok: return
            corner = 0.0
            if kind == "bullnose-endmill":
                corner, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Corner radius (mm):",
                    min(1.0, diameter * 0.2), 0.001, diameter * 0.5 - 0.001, 3)
                if not ok: return
            thread = ""
            thread_pitch = 0.0
            if kind == "tap":
                thread, ok = QtGui.QInputDialog.getText(
                    None, "WaxMold — Tool library", "Thread designation (e.g. M6x1):")
                if not ok: return
                thread_pitch, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Thread pitch (mm):",
                    1.0, 0.01, 20.0, 3)
                if not ok: return
            included_angle = point_angle = 0.0
            if kind in ("chamfer-mill", "dovetail"):
                included_angle, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Included angle (degrees):",
                    90.0 if kind == "chamfer-mill" else 60.0, 1.0, 179.0, 2)
                if not ok: return
            if kind in ("drill", "spot-drill"):
                point_angle, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Point angle (degrees):",
                    118.0 if kind == "drill" else 90.0, 1.0, 179.0, 2)
                if not ok: return
            neck_dia = neck_len = head_dia = head_len = 0.0
            if kind in ("lollipop", "t-slot", "dovetail"):
                head_dia, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Head / maximum cutting diameter (mm):",
                    diameter, diameter * 0.1, 1000.0, 3)
                if not ok: return
                diameter = head_dia
                neck_dia, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Neck diameter (mm):",
                    min(shank, head_dia * 0.5), 0.01, head_dia - 0.001, 3)
                if not ok: return
                neck_max = cutting
                if kind == "lollipop":
                    neck_max = cutting - head_dia * 0.5
                elif kind == "dovetail":
                    taper = ((head_dia - neck_dia) * 0.5 /
                             max(math.tan(math.radians(included_angle * 0.5)), 1e-8))
                    neck_max = cutting - taper
                elif kind == "t-slot":
                    neck_max = cutting - 0.01
                if neck_max <= 0.01:
                    raise ValueError("Selected head/angle leaves no valid neck length within the cutting length.")
                neck_len, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Neck length (mm):",
                    min(5.0, neck_max), 0.01, neck_max, 3)
                if not ok: return
                if kind == "t-slot":
                    head_len, ok = QtGui.QInputDialog.getDouble(
                        None, "WaxMold — Tool library", "Head thickness (mm):",
                        min(2.0, cutting - neck_len), 0.01, cutting - neck_len, 3)
                    if not ok: return
            holder_dia = holder_len = 0.0
            add_holder = QtGui.QMessageBox.question(
                None, "WaxMold — Tool library",
                "Add a simplified holder envelope?",
                QtGui.QMessageBox.Yes | QtGui.QMessageBox.No,
                QtGui.QMessageBox.No) == QtGui.QMessageBox.Yes
            if add_holder:
                holder_dia, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Holder diameter (mm):",
                    shank * 1.5, shank, 1000.0, 3)
                if not ok: return
                holder_len, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Tool library", "Holder length (mm):",
                    30.0, 0.1, 5000.0, 3)
                if not ok: return
            tool = create_tool_definition(
                App.ActiveDocument, "{} Ø{}".format(kind, diameter), kind,
                diameter, cutting, reach, shank, flutes, corner,
                holder_dia, holder_len, thread,
                included_angle=included_angle, point_angle=point_angle,
                neck_diameter=neck_dia, neck_length=neck_len,
                head_diameter=head_dia, head_length=head_len,
                thread_pitch=thread_pitch)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Tool library",
                "Tool definition created: {}\\nAll dimensions are user-entered; no vendor specification was assumed.".format(
                    tool.Label))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Tool library", str(exc))


Gui.addCommand("WaxMold_CreateCAMToolDefinition",
               CreateCAMToolDefinitionCommand())


class BuildIntegratedCAMPlanCommand:
    def GetResources(self):
        return {"MenuText": "Build Integrated CAM Plan",
                "ToolTip": "Select target solid first, then WaxMold tools and optional stock/obstacles; generate an integrated 3/5-axis CAM candidate plan",
                "Pixmap": ""}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = list(Gui.Selection.getSelection())
            source = next((item for item in selected
                           if hasattr(item, "Shape") and item.Shape.Solids and
                           not hasattr(item, "ToolKind")), None)
            if source is None:
                raise ValueError("Select the target solid, at least one WaxMold tool definition, and optionally stock/obstacles.")
            tools = [item for item in selected if hasattr(item, "ToolKind")]
            if not tools:
                raise ValueError("Select at least one tool created by Create CAM Tool Definition.")
            others = [item for item in selected if item != source and item not in tools]
            stock = None
            obstacles = list(others)
            if others and hasattr(others[0], "Shape") and others[0].Shape.Solids:
                use_stock = QtGui.QMessageBox.question(
                    None, "WaxMold — Integrated CAM",
                    "Treat the first additional solid as raw stock? Remaining selected objects will be treated as obstacles.",
                    QtGui.QMessageBox.Yes | QtGui.QMessageBox.No,
                    QtGui.QMessageBox.No) == QtGui.QMessageBox.Yes
                if use_stock:
                    stock = others[0]
                    obstacles = others[1:]
            mode, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Integrated CAM", "Axis strategy:",
                ["3-axis", "5-axis"], 0, False)
            if not ok: return
            fixed_axis = App.Vector(0, 0, 1)
            if mode == "3-axis":
                axis_name, ok = QtGui.QInputDialog.getItem(
                    None, "WaxMold — Integrated CAM", "Fixed tool axis:",
                    ["+Z", "-Z", "+X", "-X", "+Y", "-Y"], 0, False)
                if not ok: return
                fixed_axis = {
                    "+Z": App.Vector(0, 0, 1), "-Z": App.Vector(0, 0, -1),
                    "+X": App.Vector(1, 0, 0), "-X": App.Vector(-1, 0, 0),
                    "+Y": App.Vector(0, 1, 0), "-Y": App.Vector(0, -1, 0)
                }[axis_name]
            density, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Integrated CAM",
                "Surface sampling density (4–128):", 24, 4, 128, 1)
            if not ok: return
            direction_samples, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Integrated CAM",
                "Full-sphere access directions (6–512):", 24, 6, 512, 1)
            if not ok: return
            semi_allowance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Integrated CAM",
                "Semi-finishing stock allowance (mm; 0 disables):",
                0.0, 0.0, 20.0, 3)
            if not ok: return
            result = build_integrated_cam_plan(
                App.ActiveDocument, source, tools, mode, fixed_axis,
                density, stock, obstacles, semi_finish_allowance=semi_allowance,
                direction_sample_count=direction_samples)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Integrated CAM",
                "Status: {}\\nAxis strategy: {}\\nSelected tools: {}\\nGenerated paths: {}\\nPath points: {}\\nSweep segments: {}\\n".format(
                    result.AnalysisStatus, result.AxisMode,
                    result.SelectedToolCount, result.GeneratedPathCount,
                    result.GeneratedPointCount, result.CutterSweepSegmentCount) +
                "Tool assembly checks: {}\\n".format(result.ToolAssemblyCollisionReport.AnalysisStatus) +
                "Inaccessible planar faces: {}\\n".format(result.InaccessibleFaceCount) +
                "Unclassified faces: {}\\n".format(result.UnclassifiedFaceCount) +
                "Inter-path travel reduction: {:.3f} mm\\n".format(
                    result.PathOptimizationReport.TravelReduction.Value) +
                "Remaining stock volume: {}\\n".format(
                    result.RemainingStockReport.RemainingVolume.Value
                    if result.RemainingStockReport else "not calculated — no stock selected") +
                "\\n".join(result.OperationRecommendations) +
                "\\n\\nLimitations:\\n" + "\\n".join(result.ScopeLimitations))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Integrated CAM", str(exc))


Gui.addCommand("WaxMold_BuildIntegratedCAMPlan",
               BuildIntegratedCAMPlanCommand())
