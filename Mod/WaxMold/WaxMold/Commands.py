"""GUI commands for the WaxMold workbench."""
import json
import os
import math
import FreeCAD as App
import FreeCADGui as Gui

_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "Resources", "icons", "cimatron_style")
_TOOL_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "Resources", "icons", "tools")
from .analysis import analyze_shape, format_report
from .cam_planner import create_tool_definition, build_integrated_cam_plan, TOOL_KINDS
from .validation import validate_shape
from .draft_analysis import analyze_draft, create_draft_review_object
from .parting import (create_parting_plane, create_silhouette_candidates, propose_midplane,
                     create_manual_parting_plane_from_face, create_pattern_split_objects, create_parting_interface_preview)
from .mold_blank import create_two_plate_blank
from .multi_piece_mold import create_multi_piece_mold_body
from .parting_optimizer import rank_planar_parting_candidates
from .auto_pull_direction import (rank_pull_directions,
                                  create_pull_direction_ranking_object)
from .undercut_analysis import (analyze_undercuts, create_undercut_region_objects,
                                create_bidirectionally_blocked_review_object,
                                group_adjacent_candidate_faces, propose_side_action_directions,
                                create_side_action_envelope, create_side_action_insert_blank)
from .motion_analysis import (analyze_translation_motion,
                              analyze_polyline_motion)
from .opening_sequence import plan_mold_opening_sequence
from .opening_sequence import plan_mold_mechanism_sequence
from .opening_sequence import analyze_mold_mechanism_sequence_motion
from .opening_sequence import analyze_part_ejection_path
from .opening_sequence import estimate_part_ejection_stroke
from .opening_sequence import plan_side_action_release_sequence
from .opening_sequence import analyze_synchronized_motion_paths
from .opening_sequence import analyze_rigid_multiaxis_motion_paths
from .opening_sequence import analyze_time_synchronized_multiaxis_paths
from .slider_motion_profile import create_slider_motion_profile_object
from .slider_actuator_sizing import create_slider_actuator_sizing_object
from .slider_structural_assessment import assess_slider_guide_structure, create_slider_structural_assessment_object
from .slider_assembly_stiffness import (assess_slider_assembly_stiffness, create_slider_assembly_stiffness_object)
from .slider_assembly_stiffness import (analyze_bushing_support_rigidity, create_slider_support_rigidity_object)
from .slider_joint_contact import (analyze_preloaded_bolt_joint, analyze_nonlinear_preloaded_bolt_joint,
                                   create_preloaded_joint_assessment_object)
from .slider_flexible_joint import (analyze_flexible_preloaded_joint,
                                    create_flexible_joint_assessment_object)
from .slider_contact_mesh import (classify_contact_gap_samples, summarize_contact_gap_area, contact_gap_samples_csv, contact_gap_field_vtk, build_contact_springs_from_triangles,
                                  validate_contact_mesh_face_membership,
                                  validate_contact_mesh_boundary_correspondence,
                                  analyze_opposing_contact_meshes,
                                  plan_contact_gap_mesh_refinement,
                                  contact_gap_refinement_plan_csv,
                                  analyze_opposing_contact_meshes_adaptive,
                                  transform_contact_mesh_vertices,
                                  refine_contact_gap_samples_locally,
                                  local_contact_gap_refinement_csv,
                                  analyze_triangle_mesh_self_intersections,
                                  analyze_triangle_mesh_boundaries,
                                  match_shutoff_boundary_loops,
                                  analyze_shutoff_land_geometry,
                                  analyze_shutoff_land_mesh_continuity)
from .slider_joint_combined import (analyze_combined_slider_joint,
                                    create_combined_joint_assessment_object)
from .slider_plate_limit_states import (assess_bolted_plate_limit_states,
                                        assess_bolted_plate_complete_limit_states,
                                        create_plate_limit_state_assessment_object)
from .slider_fastener_strength import (assess_elastic_bolt_group_strength, create_slider_fastener_strength_object,
                                       assess_bolt_fatigue_miner, create_slider_fastener_fatigue_object)
from .slider_fastener_fatigue import (assess_bolt_fatigue_history,
                                      create_slider_fastener_fatigue_history_object)
from .slider_bolt_group import (rectangular_bolt_pattern, analyze_elastic_bolt_group,
                                create_bolt_group_assessment_object,
                                extract_bolt_hole_pattern,
                                group_bolt_hole_radius_bands)
from .slider_plate_bending import (analyze_simply_supported_plate,
                                   create_plate_bending_assessment_object,
                                   analyze_plate_with_bolt_springs,
                                   create_coupled_plate_bolt_assessment_object)
from .slider_thermal_analysis import (analyze_slider_thermal_expansion, create_slider_thermal_assessment_object)
from .slider_tolerance_analysis import (analyze_slider_clearance_tolerance, create_slider_tolerance_assessment_object)
from .core_geometry import (create_planar_face_core, analyze_swept_envelope,
                            create_slider_guide_rods, create_slider_rear_retainer_plate, create_slider_carriage_plate,
                            create_slider_guide_bushings, create_slider_guide_assembly,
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
        return {"MenuText": "Analyze Pattern", "ToolTip": "Analyze the selected pattern geometry", "Pixmap": os.path.join(_TOOL_ICON_DIR, "pattern-inspect.svg")}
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
        return {"MenuText": "Validate Shape", "ToolTip": "Run basic B-rep and solid checks", "Pixmap": os.path.join(_TOOL_ICON_DIR, "shape-validation.svg")}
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
        return {"MenuText": "Analyze Draft", "ToolTip": "Screen face orientation and low-draft candidates", "Pixmap": os.path.join(_TOOL_ICON_DIR, "draft-angle.svg")}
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
            review = create_draft_review_object(
                App.ActiveDocument, obj, result)
            lines = ["WaxMold — Draft screening", "Object: {}".format(obj.Label),
                     "Faces checked: {}".format(result["face_count"]),
                     "Normal samples: {}".format(result.get("sample_count", "n/a")),
                     "Low-draft face indices: {}".format(", ".join(str(i) for i in result["low_draft_faces"]) or "None"),
                     "Flagged full-face area: {:.3f} mm² ({:.1f}% of surface)".format(
                         result["low_draft_face_area_mm2"],
                         100.0 * result["low_draft_face_area_fraction"]),
                     "Review object: {}".format(review.Label if review else "No low-draft faces"),
                     "", result["note"]]
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(None, "WaxMold — Draft", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold", str(exc))


class CreatePartingPlaneCommand:
    def GetResources(self):
        return {"MenuText": "Create Parting Plane Proposal", "ToolTip": "Create a reviewable bounding-box mid-projection plane", "Pixmap": os.path.join(_TOOL_ICON_DIR, "parting-plane.svg")}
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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "silhouette-edges.svg")}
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
        return {"MenuText": "Create Experimental Mold Blank", "ToolTip": "Create a two-plate prototype normal to a chosen pull direction", "Pixmap": os.path.join(_TOOL_ICON_DIR, "mold-blank.svg")}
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
        return {"MenuText": "Create Mold Blank from Parting Plane", "ToolTip": "Generate mold halves using a selected WaxMold parting-plane proposal", "Pixmap": os.path.join(_TOOL_ICON_DIR, "parting-blank.svg")}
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
        return {"MenuText": "Screen Potential Undercuts", "ToolTip": "Run directional ray-occlusion screening on the selected pattern", "Pixmap": os.path.join(_TOOL_ICON_DIR, "undercut-rays.svg")}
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
            blocked_object = None
            if result.get("blocked_from_both_directions_faces"):
                blocked_object = create_bidirectionally_blocked_review_object(
                    App.ActiveDocument, obj, result)
            if region_objects or blocked_object:
                Gui.activeDocument().activeView().fitAll()
            faces = ", ".join(str(i) for i in result["potential_side_action_faces"]) or "None"
            blocked_faces = ", ".join(str(i) for i in result.get("blocked_from_both_directions_faces", [])) or "None"
            candidate_area = result.get("area_summary", {}).get("potential_side_action", 0.0)
            blocked_area = result.get("area_summary", {}).get("trapped_or_ambiguous", 0.0)
            report = ["WaxMold — Directional undercut screening", "Object: {}".format(obj.Label),
                      "Faces checked: {}".format(result["face_count"]),
                      "Ray samples: {}".format(result["sample_count"]),
                      "Potential side-action faces: {}".format(faces),
                      "Potential side-action sampled area: {:.3f} mm²".format(candidate_area),
                      "Faces blocked from both directions: {}".format(blocked_faces),
                      "Both-direction blocked sampled area: {:.3f} mm²".format(blocked_area),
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
        return {"MenuText": "Create Core from Selected Face", "ToolTip": "Extrude a planar selected face into a core insert and travel envelope", "Pixmap": os.path.join(_TOOL_ICON_DIR, "planar-core.svg")}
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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "core-travel.svg")}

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





class CreateSliderGuideAssemblyCommand:
    def GetResources(self):
        return {"MenuText": "Build Complete Slider Guide Assembly",
                "ToolTip": "Generate linked guide rods, carriage, bushings and rear retainer as one transactional assembly",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "guide-rods.svg")}

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) == 1 and all(
            hasattr(obj, "Shape") for obj in selected)

    def Activated(self):
        try:
            core = _selected_part()
            defaults = [6.0, 2.0, 15.0, 12.0, 0.1, 5.0, 5.0, 0.0,
                        0.05, 0.05, 0.0, 10.0, 5.0, 5.0]
            prompts = [
                "Guide rod diameter (mm)", "Lateral guide margin (mm)",
                "Guide engagement length (mm)", "Carriage plate thickness (mm)",
                "Radial clearance in carriage bores (mm)",
                "Carriage side margin (mm)", "Carriage vertical margin (mm)",
                "Carriage axial offset beyond core end (mm)",
                "Bushing inner radial clearance (mm)",
                "Bushing outer radial clearance (mm)",
                "Bushing extension beyond carriage faces (mm)",
                "Rear retainer thickness (mm)",
                "Rear retainer side margin (mm)",
                "Rear retainer vertical margin (mm)"]
            values = []
            for prompt, default in zip(prompts, defaults):
                minimum = 0.0 if "clearance" in prompt.lower() or "offset" in prompt.lower() or "extension" in prompt.lower() else 0.01
                value, accepted = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Complete slider guide assembly",
                    prompt + ":", default, minimum, 5000.0, 3)
                if not accepted:
                    return
                values.append(value)
            assembly, parts = create_slider_guide_assembly(
                App.ActiveDocument, core, *values)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider guide assembly",
                "Created linked slider guide assembly.\n"
                "Guide rods: {} | Bushings: {}\n"
                "Carriage bores: {}\nGuide alignment: {}\nBushing fit: {}\nFull-stroke motion: {}\n{}\n"
                "Conceptual packaging only: no load rating, fit certification, "
                "lubrication, fastener design or full-stroke clearance proof.".format(
                    len(parts["guide_rods"]), len(parts["bushings"]),
                    parts["carriage"].GuideBoreCount,
                    assembly.GuideAlignmentStatus, assembly.BushingFitStatus,
                    assembly.MotionAnalysisStatus, assembly.IntegrityStatus,
                    assembly.IntegrityReport.UnresolvedInterfaceCount, assembly.AssemblyStatus))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Slider guide assembly", str(exc))


Gui.addCommand("WaxMold_CreateSliderGuideAssembly",
               CreateSliderGuideAssemblyCommand())

class CreateSliderGuideRodsCommand:
    def GetResources(self):
        return {"MenuText": "Create Slider Guide Rod Layout",
                "ToolTip": "Create conceptual guide-rod envelopes for a generated slider core",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "guide-rods.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "rear-retainer.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "slider-carriage.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "guide-bushings.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "stroke-stops.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "split-clamp-stops.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "core-bolt-pattern.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "core-flange.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "core-fasteners.svg")}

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
                "ToolTip": "Check rigid moving-assembly solids against the fixed frame using exact linear swept volumes",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "slider-motion-analysis.svg")}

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


class AssessSliderStructuralCapacityCommand:
    def GetResources(self):
        return {
            "MenuText": "Assess Slider Structural Capacity",
            "ToolTip": "Screen guide-rod bending, deflection, bushing pressure and mounting-bolt stresses",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "slider-strength.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") and hasattr(obj, "GuideDiameter")
                    for obj in selected))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            guide = next((obj for obj in selected
                          if hasattr(obj, "GuideAxis") and hasattr(obj, "GuideDiameter")), None)
            carriage = next((obj for obj in selected
                             if hasattr(obj, "PlateThickness") and hasattr(obj, "GuideLayout")), None)
            if guide is None:
                raise ValueError("Select a WaxMold slider guide layout group.")
            if carriage is not None and getattr(carriage, "GuideLayout", None) != guide:
                raise ValueError("Selected carriage does not belong to the selected guide layout.")
            specifications = [
                ("Total transverse design load on guides (N):", 500.0, 0.0, 1e12, 3),
                ("Total axial design load on mounting bolts (N):", 1000.0, 0.0, 1e12, 3),
                ("Effective guide support span (mm):", float(guide.GuideLength.Value), 0.001, 1e9, 3),
                ("Guide rod diameter (mm):", float(guide.GuideDiameter.Value), 0.001, 1e6, 3),
                ("Guide material elastic modulus (GPa):", 200.0, 0.001, 1e6, 3),
                ("Guide material yield strength (MPa):", 250.0, 0.001, 1e9, 2),
                ("Bushing bearing length (mm):", 12.0, 0.001, 1e6, 3),
                ("Bushings per guide rod:", 2.0, 1.0, 1000000.0, 0),
                ("Number of load-sharing guide rods:", 2.0, 1.0, 1000000.0, 0),
                ("Mounting bolt nominal diameter (mm):", 5.0, 0.001, 1e6, 3),
                ("Number of load-sharing bolts:", 4.0, 1.0, 1000000.0, 0),
                ("Bolt material yield strength (MPa):", 640.0, 0.001, 1e9, 2),
                ("Design factor:", 2.0, 1.0, 100.0, 3),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specifications:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Structural assessment", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            limit, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Structural assessment",
                "Optional maximum guide deflection (mm; 0 disables check):",
                0.1, 0.0, 1e6, 4)
            if not ok:
                return
            pressure_rating, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Structural assessment",
                "Bushing allowable projected pressure (MPa; 0 disables check):",
                0.0, 0.0, 1e9, 3)
            if not ok:
                return
            sliding_speed, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Structural assessment",
                "Bushing sliding speed (mm/s):", 0.0, 0.0, 1e9, 3)
            if not ok:
                return
            pv_rating, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Structural assessment",
                "Bushing PV limit (MPa·m/s; 0 disables check):",
                0.0, 0.0, 1e9, 3)
            if not ok:
                return
            result = assess_slider_guide_structure(
                values[0], values[1], values[2], values[3], values[4],
                values[5], values[6], int(values[7]), int(values[8]),
                values[9], int(values[10]), values[11], values[12],
                None if limit == 0.0 else limit,
                None if pressure_rating == 0.0 else pressure_rating,
                sliding_speed,
                None if pv_rating == 0.0 else pv_rating)
            obj = create_slider_structural_assessment_object(
                App.ActiveDocument, guide, carriage, result)
            rods = result["guide_rods"]
            bushings = result["bushings"]
            bolts = result["fasteners"]
            report = [
                "PRELIMINARY STRUCTURAL SCREENING",
                "Guide layout: {}".format(guide.Label),
                "Assessment object: {}".format(obj.Name),
                "",
                "GUIDE RODS",
                "Bending stress: {:.3f} MPa".format(rods["maximum_bending_stress_mpa"]),
                "Midspan deflection: {:.4f} mm".format(rods["maximum_midspan_deflection_mm"]),
                "Stress utilization: {:.1%}".format(rods["utilization"]),
                "Strength screen: {}".format(rods["preliminary_strength_check"]),
                "Deflection screen: {}".format(rods["deflection_check"]),
                "",
                "BUSHINGS",
                "Projected bearing pressure: {:.3f} MPa".format(
                    bushings["projected_bearing_pressure_mpa"]),
                "Pressure rating check: {}".format(bushings["pressure_check"]),
                "PV value: {:.5f} MPa·m/s".format(bushings["pv_value_mpa_m_s"]),
                "PV rating check: {}".format(bushings["pv_check"]),
                "",
                "MOUNTING BOLTS",
                "Von Mises stress: {:.3f} MPa".format(bolts["von_mises_stress_mpa"]),
                "Stress utilization: {:.1%}".format(bolts["utilization"]),
                "Strength screen: {}".format(bolts["preliminary_strength_check"]),
                "",
                "OVERALL: {}".format(result["overall_status"]),
                "",
                result["limitations"],
            ]
            QtGui.QMessageBox.information(
                None, "WaxMold — Structural assessment", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Structural assessment", str(exc))


Gui.addCommand("WaxMold_AssessSliderStructuralCapacity",
               AssessSliderStructuralCapacityCommand())


class AssessSliderThermalExpansionCommand:
    def GetResources(self):
        return {
            "MenuText": "Assess Slider Thermal Expansion",
            "ToolTip": "Screen hot guide/bushing clearance, support pitch mismatch and core axial drift",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "thermal-expansion.svg")
        }

    def IsActive(self):
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") and hasattr(obj, "GuideDiameter")
                    for obj in Gui.Selection.getSelection()))

    def Activated(self):
        try:
            guide = next((obj for obj in Gui.Selection.getSelection()
                          if hasattr(obj, "GuideAxis") and hasattr(obj, "GuideDiameter")), None)
            if guide is None:
                raise ValueError("Select a WaxMold slider guide layout group.")
            specs = [
                ("Cold diametral guide/bushing clearance (mm):", 0.05, 0.0, 1e6, 5),
                ("Guide material CTE (µm/m/K):", 12.0, 0.0, 1e6, 4),
                ("Guide operating temperature (°C):", 60.0, -273.15, 1e6, 2),
                ("Bushing material CTE (µm/m/K):", 12.0, 0.0, 1e6, 4),
                ("Bushing operating temperature (°C):", 60.0, -273.15, 1e6, 2),
                ("Frame material CTE (µm/m/K):", 12.0, 0.0, 1e6, 4),
                ("Frame operating temperature (°C):", 40.0, -273.15, 1e6, 2),
                ("Common reference temperature (°C):", 20.0, -273.15, 1e6, 2),
                ("Minimum required hot running clearance (mm):", 0.01, 0.0, 1e6, 5),
                ("Guide support pitch (mm; 0 disables pitch check):", 0.0, 0.0, 1e9, 3),
            ]
            vals = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Thermal assessment", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                vals.append(value)
            result = analyze_slider_thermal_expansion(
                float(guide.GuideDiameter.Value), float(guide.GuideLength.Value),
                vals[0], vals[1], vals[2], vals[3], vals[4], vals[5], vals[6],
                vals[7], vals[9] if vals[9] > 0 else None,
                minimum_running_clearance_mm=vals[8])
            obj = create_slider_thermal_assessment_object(
                App.ActiveDocument, guide, result)
            c = result["clearance"]
            report = [
                "THERMAL EXPANSION / CLEARANCE SCREEN",
                "Guide layout: {}".format(guide.Label),
                "Assessment object: {}".format(obj.Name),
                "",
                "Cold diametral clearance: {:.6f} mm".format(c["cold_diametral_mm"]),
                "Hot diametral clearance: {:.6f} mm".format(c["hot_diametral_mm"]),
                "Clearance change: {:+.6f} mm".format(c["change_mm"]),
                "Required minimum: {:.6f} mm".format(c["minimum_running_mm"]),
                "Clearance status: {}".format(c["status"]),
                "Guide diameter growth: {:.6f} mm".format(result["guide"]["diameter_growth_mm"]),
                "Guide axial growth: {:.6f} mm".format(result["guide"]["axial_growth_mm"]),
                "Guide/frame axial growth difference: {:+.6f} mm".format(
                    result["frame"]["guide_frame_axial_growth_difference_mm"]),
            ]
            if result["support_pitch"] is not None:
                report.append("Support pitch differential: {:+.6f} mm".format(
                    result["support_pitch"]["differential_pitch_change_mm"]))
            report.extend(["", "OVERALL: {}".format(result["overall_status"]),
                           "", result["limitations"]])
            QtGui.QMessageBox.information(
                None, "WaxMold — Thermal assessment", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Thermal assessment", str(exc))


Gui.addCommand("WaxMold_AssessSliderThermalExpansion",
               AssessSliderThermalExpansionCommand())


class AssessSliderClearanceToleranceCommand:
    def GetResources(self):
        return {
            "MenuText": "Assess Slider Clearance Tolerances",
            "ToolTip": "Calculate worst-case and statistical guide/bushing clearance including optional thermal shift",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "clearance-tolerance.svg")
        }

    def IsActive(self):
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") and hasattr(obj, "GuideDiameter")
                    for obj in Gui.Selection.getSelection()))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            guide = next((obj for obj in selected
                          if hasattr(obj, "GuideAxis") and hasattr(obj, "GuideDiameter")), None)
            thermal = next((obj for obj in selected
                            if hasattr(obj, "AssessmentJSON") and hasattr(obj, "HotDiametralClearance")), None)
            structural = next((obj for obj in selected
                               if hasattr(obj, "AssessmentJSON") and hasattr(obj, "GuideRodDeflection")), None)
            support_rigidity = next((obj for obj in selected
                                     if hasattr(obj, "AssessmentJSON") and
                                     hasattr(obj, "MaxSupportRadialDisplacement")), None)
            if guide is None:
                raise ValueError("Select a slider guide layout and optionally one thermal and one structural/support-rigidity assessment object.")
            if sum(1 for obj in selected if hasattr(obj, "HotDiametralClearance")) > 1:
                raise ValueError("Select at most one thermal assessment object.")
            if sum(1 for obj in selected if hasattr(obj, "GuideRodDeflection")) > 1:
                raise ValueError("Select at most one structural assessment object.")
            if sum(1 for obj in selected if hasattr(obj, "MaxSupportRadialDisplacement")) > 1:
                raise ValueError("Select at most one 6-DOF support rigidity assessment object.")
            if structural is not None and support_rigidity is not None:
                raise ValueError(
                    "Select either the guide-rod structural assessment or the 6-DOF "
                    "support-rigidity assessment, not both. The latter replaces the "
                    "former as the guide elastic displacement input.")
            d = float(guide.GuideDiameter.Value)
            specs = [
                ("Nominal bushing bore diameter (mm):", d + 0.05, 0.001, 1e9, 5),
                ("Shaft upper deviation (mm; signed):", 0.0, -1e6, 1e6, 6),
                ("Shaft lower deviation (mm; signed):", -0.01, -1e6, 1e6, 6),
                ("Bore upper deviation (mm; signed):", 0.015, -1e6, 1e6, 6),
                ("Bore lower deviation (mm; signed):", 0.0, -1e6, 1e6, 6),
                ("Minimum required functional hot clearance (mm):", 0.01, 0.0, 1e6, 6),
                ("Tolerance half-width / sigma factor (commonly 3):", 3.0, 0.001, 1000.0, 4),
                ("Bushing bore form-error allowance (diametral mm):", 0.0, 0.0, 1000.0, 6),
                ("Shaft form-error allowance (diametral mm):", 0.0, 0.0, 1000.0, 6),
                ("Guide-axis offset at datum (radial mm):", 0.0, 0.0, 1000.0, 6),
                ("Angular misalignment (degrees):", 0.0, 0.0, 89.0, 5),
                ("Effective bushing bearing length (mm):", 20.0, 0.001, 1000000.0, 4),
            ]
            vals = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Clearance tolerances", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                vals.append(value)
            thermal_change = 0.0
            if thermal is not None:
                thermal_data = json.loads(thermal.AssessmentJSON)
                thermal_change = float(thermal_data["clearance"]["change_mm"])
            result = analyze_slider_clearance_tolerance(
                d, vals[0], vals[1], vals[2], vals[3], vals[4],
                vals[5], thermal_change, vals[6],
                bore_form_error_mm=vals[7],
                shaft_form_error_mm=vals[8],
                axis_offset_mm=vals[9],
                angular_misalignment_deg=vals[10],
                bushing_length_mm=vals[11],
                guide_elastic_deflection_mm=(
                    float(support_rigidity.MaxSupportRadialDisplacement.Value)
                    if support_rigidity is not None else
                    (float(structural.GuideRodDeflection.Value) if structural is not None else 0.0)))
            obj = create_slider_tolerance_assessment_object(
                App.ActiveDocument, guide, thermal, result, structural, support_rigidity)
            limits = result["limits"]
            stats = result["statistical_model"]
            report = [
                "SLIDER CLEARANCE TOLERANCE STACK",
                "Guide layout: {}".format(guide.Label),
                "Thermal assessment: {}".format(thermal.Label if thermal else "Not applied"),
                "Structural assessment: {}".format(structural.Label if structural else "Not applied"),
                "6-DOF support rigidity: {}".format(
                    support_rigidity.Label if support_rigidity else "Not applied"),
                "Assessment object: {}".format(obj.Name),
                "",
                "Nominal cold clearance: {:.6f} mm".format(
                    result["nominal"]["cold_clearance_mm"]),
                "Applied thermal clearance change: {:+.6f} mm".format(thermal_change),
                "Worst-case hot clearance: {:.6f} to {:.6f} mm".format(
                    limits["hot_minimum_clearance_mm"], limits["hot_maximum_clearance_mm"]),
                "Required minimum: {:.6f} mm".format(limits["required_minimum_clearance_mm"]),
                "Worst-case result: {}".format(limits["worst_case_status"]),
                "Geometric clearance penalty: {:.6f} mm".format(
                    result["geometric_clearance_budget"]["total_diametral_clearance_penalty_mm"]),
                "  Bore form allowance: {:.6f} mm".format(
                    result["geometric_clearance_budget"]["bore_form_error_allowance_mm"]),
                "  Shaft form allowance: {:.6f} mm".format(
                    result["geometric_clearance_budget"]["shaft_form_error_allowance_mm"]),
                "  Axis offset: {:.6f} mm".format(
                    result["geometric_clearance_budget"]["guide_axis_offset_mm"]),
                "  Guide elastic deflection: {:.6f} mm".format(
                    result["geometric_clearance_budget"]["guide_elastic_deflection_mm"]),
                "  Angular offset across bushing: {:.6f} mm".format(
                    result["geometric_clearance_budget"]["angular_offset_over_bushing_mm"]),
                "",
                "Clearance standard deviation (model): {:.6f} mm".format(
                    stats["clearance_sigma_mm"]),
                "Estimated probability of meeting minimum: {:.5%}".format(
                    100.0 * stats["probability_clearance_meets_minimum"]),
                "Estimated nonconformance probability: {:.5%}".format(
                    100.0 * stats["estimated_nonconformance_probability"]),
                "",
                "OVERALL: {}".format(result["overall_status"]),
                "",
                stats["assumption"],
                "",
                result["limitations"],
            ]
            QtGui.QMessageBox.information(
                None, "WaxMold — Clearance tolerance", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Clearance tolerance", str(exc))


Gui.addCommand("WaxMold_AssessSliderClearanceTolerances",
               AssessSliderClearanceToleranceCommand())


class CalculateSliderActuatorSizingCommand:
    def GetResources(self):
        return {
            "MenuText": "Calculate Slider Actuator Requirements",
            "ToolTip": "Estimate slider drive force, power, screw torque and ideal cylinder bore from a saved S-curve profile",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "actuator-sizing.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and len(selected) == 2 and
                any(hasattr(obj, "Travel") for obj in selected) and
                any(hasattr(obj, "ProfileJSON") for obj in selected))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            core = next((obj for obj in selected if hasattr(obj, "Travel")), None)
            profile = next((obj for obj in selected if hasattr(obj, "ProfileJSON")), None)
            if core is None or profile is None:
                raise ValueError("Select one slider core and its saved S-curve motion profile.")
            specifications = [
                ("Other moving assembly mass, excluding core (kg):", 2.0, 0.0, 1000000000.0, 4),
                ("Additional moving mass allowance (kg):", 0.0, 0.0, 1000000000.0, 4),
                ("Core material density (kg/m³):", 7800.0, 1.0, 300000.0, 2),
                ("Process resistance opposing motion (N):", 0.0, 0.0, 1000000000.0, 3),
                ("Estimated sliding friction coefficient:", 0.15, 0.0, 10.0, 4),
                ("Travel axis angle from horizontal (degrees):", 0.0, -90.0, 90.0, 3),
                ("Service factor:", 1.5, 1.0, 10.0, 3),
                ("Drive efficiency (0–1):", 0.9, 0.01, 1.0, 4),
                ("Screw lead (mm/revolution):", 5.0, 0.001, 1000.0, 3),
                ("Cylinder supply pressure (bar):", 6.0, 0.01, 1000.0, 3),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specifications:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Actuator sizing", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            obj, result = create_slider_actuator_sizing_object(
                App.ActiveDocument, core, profile,
                values[0], values[3], values[4], values[5],
                values[6], values[7], values[8], values[9],
                values[1], values[2])
            report = [
                "PRELIMINARY ACTUATOR SIZING",
                "Core: {}".format(core.Label),
                "Saved profile: {}".format(profile.Label),
                "Core geometry mass estimate: {:.4f} kg".format(result["moving_mass_kg"] - values[0] - values[1]),
                "Total moving mass: {:.4f} kg".format(result["moving_mass_kg"]),
                "Inertia force: {:.2f} N".format(result["inertia_force_n"]),
                "Process resistance: {:.2f} N".format(result["process_resistance_n"]),
                "Guide friction estimate: {:.2f} N".format(result["friction_force_n"]),
                "Gravity component: {:.2f} N".format(result["gravity_parallel_force_n"]),
                "Design linear force: {:.2f} N".format(result["required_linear_actuator_force_n"]),
                "Mechanical output power: {:.2f} W".format(result["mechanical_output_power_w"]),
                "Estimated drive input power: {:.2f} W".format(result["estimated_drive_input_power_w"]),
                "Screw output torque: {:.4f} N·m".format(result["screw"]["required_output_torque_nm"]),
                "Screw speed: {:.2f} rpm".format(result["screw"]["required_screw_speed_rpm"]),
                "Ideal cylinder bore: {:.2f} mm".format(result["pneumatic_cylinder"]["ideal_bore_mm"]),
                "",
                "Stored sizing object: {}".format(obj.Name),
                "",
                result["limitations"],
            ]
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Actuator sizing", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Actuator sizing", str(exc))


Gui.addCommand("WaxMold_CalculateSliderActuatorSizing",
               CalculateSliderActuatorSizingCommand())


class CreateSliderSCurveMotionProfileCommand:
    def GetResources(self):
        return {
            "MenuText": "Create Jerk-Limited S-Curve Motion Profile",
            "ToolTip": "Calculate and store a symmetric seven-phase jerk-limited motion profile for a selected slider core",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "s-curve-profile.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and len(selected) == 1 and
                hasattr(selected[0], "Travel"))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1 or not hasattr(selected[0], "Travel"):
                raise ValueError("Select exactly one generated WaxMold core.")
            core = selected[0]
            stroke = float(core.Travel.Value)
            if stroke <= 0:
                raise ValueError("The selected core must have a positive travel distance.")
            velocity, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — S-curve profile",
                "Maximum velocity (mm/s):", 50.0, 0.000001, 1000000000.0, 4)
            if not ok:
                return
            acceleration, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — S-curve profile",
                "Maximum acceleration (mm/s²):", 250.0, 0.000001, 1000000000.0, 4)
            if not ok:
                return
            jerk, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — S-curve profile",
                "Maximum jerk (mm/s³):", 2500.0, 0.000001, 1000000000.0, 4)
            if not ok:
                return
            obj, profile = create_slider_motion_profile_object(
                App.ActiveDocument, core, velocity, acceleration, jerk)
            Gui.activeDocument().activeView().fitAll()
            report = [
                "Jerk-limited S-curve profile created.",
                "Core: {}".format(core.Label),
                "Stroke: {:.6f} mm".format(profile["stroke"]),
                "Peak velocity: {:.6f} mm/s".format(profile["peak_velocity"]),
                "Peak acceleration: {:.6f} mm/s²".format(profile["peak_acceleration"]),
                "Peak jerk: {:.6f} mm/s³".format(profile["peak_jerk"]),
                "Total motion time: {:.6f} s".format(profile["total_time"]),
                "Acceleration ramp: {:.6f} s".format(profile["acceleration_ramp_time"]),
                "Constant acceleration: {:.6f} s".format(profile["constant_acceleration_time"]),
                "Constant velocity: {:.6f} s".format(profile["constant_velocity_time"]),
                "Profile phases: {}".format(profile["phase_count"]),
                "Stored object: {}".format(obj.Name),
                "",
                profile["limitations"],
            ]
            QtGui.QMessageBox.information(
                None, "WaxMold — S-curve profile", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — S-curve profile", str(exc))


Gui.addCommand("WaxMold_CreateSliderSCurveMotionProfile",
               CreateSliderSCurveMotionProfileCommand())


class CreateSliderMotionSetupCommand:
    def GetResources(self):
        return {"MenuText": "Configure Slider Home / Working Positions",
                "ToolTip": "Set mechanical travel limits and operating positions without moving the model",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "motion-setup.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "assembly-exploded.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "motion-states.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "step-export.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "live-motion.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "hardware-interference.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "guide-alignment.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "fastener-fit.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "corner-radii.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "narrow-gaps.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "cylindrical-features.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "planar-access.svg")}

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
                "Status: {}\nFully accessible faces: {}\nPartially accessible faces: {}\nBlocked faces: {}\nAccessible samples: {}/{}\nShank-transition-blocked faces: {}\nShank-blocked faces: {}\nNeck-blocked faces: {}\nHolder-blocked faces: {}\nSkipped faces: {}\n\n".format(
                    result.AnalysisStatus, result.AccessibleFaceCount,
                    result.PartiallyAccessibleFaceCount, result.BlockedFaceCount,
                    result.AccessibleSampleCount, result.TestedSampleCount,
                    result.ShankTransitionBlockedFaceCount, result.ShankBlockedFaceCount,
                    result.NeckBlockedFaceCount,
                    result.HolderBlockedFaceCount, result.SkippedFaceCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Machining access", str(exc))


class AnalyzePlanarMachiningDirectionsCommand:
    def GetResources(self):
        return {"MenuText": "Compare Six Machining Directions",
                "ToolTip": "Compare cutter and holder access from the six principal axes",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "machining-directions.svg")}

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
                "Status: {}\nCandidate directions: {}\nAccessible face results: {}\nBlocked face results: {}\nShank-transition-blocked results: {}\nShank-blocked results: {}\nNeck-blocked results: {}\nHolder-blocked results: {}\n\n".format(
                    result.AnalysisStatus, result.CandidateDirectionCount,
                    result.AccessibleFaceCountTotal, result.BlockedFaceCountTotal,
                    result.ShankTransitionBlockedFaceCountTotal,
                    result.ShankBlockedFaceCountTotal,
                    result.NeckBlockedFaceCountTotal,
                    result.HolderBlockedFaceCountTotal) +
                "\n".join(result.Report))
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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "helical-centerline.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "helical-cutter.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "cutter-analysis.svg")}

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            cutter = _selected_part()
            report = analyze_helical_fluted_cutter(App.ActiveDocument, cutter)
            QtGui.QMessageBox.information(
                None, "WaxMold — Cutter integrity",
                "Status: {}\n".format(report.AnalysisStatus) +
                "Solids: {}\n".format(report.SolidCount) +
                "Blank volume: {:.3f} mm³\n".format(report.BlankVolume.Value) +
                "Actual volume: {:.3f} mm³\n".format(report.ActualVolume.Value) +
                "Removed volume: {:.3f} mm³ ({:.2f}%)\n\n".format(
                    report.RemovedVolume.Value, 100.0 * report.RemovedVolumeFraction) +
                "\n".join(report.Findings))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Cutter integrity", str(exc))


Gui.addCommand("WaxMold_AnalyzeHelicalFlutedCutter",
               AnalyzeHelicalFlutedCutterCommand())


class CreateConservativeToolEnvelopeCommand:
    def GetResources(self):
        return {"MenuText": "Create Conservative Tool Collision Envelope",
                "ToolTip": "Create a full-radius cutter envelope with radial clearance",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "tool-collision-envelope.svg")}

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
                "Created a separate conservative final-position envelope.\n"
                "Full cutter radius plus radial clearance is retained; flute valleys are ignored.\n"
                "Shank, neck, holder, spindle and swept toolpath are not included.")
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Collision envelope", str(exc))


Gui.addCommand("WaxMold_CreateConservativeToolEnvelope",
               CreateConservativeToolEnvelopeCommand())


class CreateConservativeToolAssemblyEnvelopeCommand:
    def GetResources(self):
        return {"MenuText": "Create Conservative Tool Assembly Envelope",
                "ToolTip": "Create a full-radius final-position envelope including cutter, shank, neck and holder",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "tool-assembly-envelope.svg")}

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
                "Created a conservative final-position compound.\n"
                "Cutter, optional transition, shank, full-diameter neck and holder are included.\n"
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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "approach-sweep.svg")}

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
                "Status: {}\n".format(result.AnalysisStatus) +
                "Collisions: {}\n".format(result.CollisionCount) +
                "Clearance violations: {}\n".format(result.ClearanceViolationCount) +
                "Incomplete checks: {}\n\n".format(result.UnavailableCheckCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Tool approach sweep", str(exc))


Gui.addCommand("WaxMold_AnalyzeToolAssemblyApproachSweep",
               AnalyzeToolAssemblyApproachSweepCommand())


class AnalyzeToolAssemblyPolylineFeedCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Tool Assembly Polyline Feed",
                "ToolTip": "Check cutter, shank, neck and holder along a connected feed wire, including discretized curves",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "polyline-feed.svg")}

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
                "Status: {}\n".format(result.AnalysisStatus) +
                "Segments: {}\n".format(result.SegmentCount) +
                "Path length: {:.3f} mm\n".format(result.PathLength.Value) +
                "Collisions: {}\n".format(result.CollisionCount) +
                "Clearance violations: {}\n".format(result.ClearanceViolationCount) +
                "Incomplete checks: {}\n\n".format(result.UnavailableCheckCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Polyline feed sweep", str(exc))


Gui.addCommand("WaxMold_AnalyzeToolAssemblyPolylineFeed",
               AnalyzeToolAssemblyPolylineFeedCommand())



class AnalyzeToolAssemblyRotarySweepCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Tool Assembly Rotary Sweep",
                "ToolTip": "Check continuous rotation of the tool assembly about one fixed pivot and axis",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "rotary-sweep.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "pose-sequence.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "core-serviceability.svg")}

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
                "Status: {}\n".format(result.AnalysisStatus) +
                "Blocked obstacles: {} / {}\n\n".format(
                    result.BlockedObstacleCount, result.ObstacleCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Core removal", str(exc))


Gui.addCommand("WaxMold_AnalyzeCoreRemovalServiceability",
               AnalyzeCoreRemovalServiceabilityCommand())



class AnalyzeAssemblyServiceSequenceCommand:
    def GetResources(self):
        return {"MenuText": "Analyze Assembly / Service Sequence",
                "ToolTip": "Check a selected installation order and reverse disassembly path",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "assembly-service.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "socket-access.svg")}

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
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "machining-assessment.svg")}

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
                "Status: {}\n".format(result.AnalysisStatus) +
                "Direction samples: {}\n".format(result.DirectionSampleCount) +
                "Successful directions: {}\n".format(result.SuccessfulDirectionCount) +
                "Best sampled axis: ({:.4f}, {:.4f}, {:.4f})\n".format(
                    result.BestSampledDirection.x, result.BestSampledDirection.y,
                    result.BestSampledDirection.z) +
                "Cylindrical features: {}\n".format(result.CylindricalFeatureCount) +
                "Narrow-gap candidates: {}\n".format(result.NarrowGapCandidateCount) +
                "Internal-radius candidates: {}\n\n".format(
                    result.InternalRadiusCandidateCount) +
                "\n".join(result.Report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Comprehensive machining", str(exc))


Gui.addCommand("WaxMold_RunComprehensiveMachiningAssessment",
               RunComprehensiveMachiningAssessmentCommand())


class CreateCAMToolDefinitionCommand:
    def GetResources(self):
        return {"MenuText": "Create CAM Tool Definition",
                "ToolTip": "Create a user-dimensioned WaxMold cutter-library entry",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "cam-tool-definition.svg")}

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
            tool_number, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Tool library", "Tool number:", 1, 0, 9999, 1)
            if not ok: return
            stepover_fraction, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool library", "Stepover fraction of diameter:",
                0.35, 0.05, 0.9, 3)
            if not ok: return
            stepdown_fraction, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Tool library", "Stepdown fraction of cutting length:",
                0.5, 0.05, 0.9, 3)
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
                tool_number=tool_number,
                stepover_fraction=stepover_fraction,
                stepdown_fraction=stepdown_fraction,
                thread_pitch=thread_pitch)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Tool library",
                "Tool definition created: {}\nAll dimensions are user-entered; no vendor specification was assumed.".format(
                    tool.Label))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Tool library", str(exc))


Gui.addCommand("WaxMold_CreateCAMToolDefinition",
               CreateCAMToolDefinitionCommand())


class BuildIntegratedCAMPlanCommand:
    def GetResources(self):
        return {"MenuText": "Build Integrated CAM Plan",
                "ToolTip": "Select target solid first, then WaxMold tools and optional stock/obstacles; generate an integrated 3/5-axis CAM candidate plan",
                "Pixmap": os.path.join(_TOOL_ICON_DIR, "integrated-cam.svg")}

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
            thread_text, ok = QtGui.QInputDialog.getText(
                None, "WaxMold — Integrated CAM",
                "Optional tap assignments (faceIndex=thread; separated by semicolons; blank for none):",
                text="")
            if not ok: return
            thread_assignments = {}
            for entry in str(thread_text).split(";"):
                entry = entry.strip()
                if not entry:
                    continue
                if "=" not in entry:
                    raise ValueError("Thread assignment must use faceIndex=designation.")
                face_text, designation = entry.split("=", 1)
                face_index = int(face_text.strip())
                if face_index < 1 or not designation.strip():
                    raise ValueError("Thread assignment has an invalid face index or designation.")
                thread_assignments[face_index] = designation.strip()
            result = build_integrated_cam_plan(
                App.ActiveDocument, source, tools, mode, fixed_axis,
                density, stock, obstacles, semi_finish_allowance=semi_allowance,
                direction_sample_count=direction_samples,
                thread_assignments=thread_assignments)
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Integrated CAM",
                "Status: {}\nAxis strategy: {}\nSelected tools: {}\nGenerated paths: {}\nPath points: {}\nSweep segments: {}\nTap paths: {}\n".format(
                    result.AnalysisStatus, result.AxisMode,
                    result.SelectedToolCount, result.GeneratedPathCount,
                    result.GeneratedPointCount, result.CutterSweepSegmentCount,
                    result.TappingPathCount) +
                "Tool assembly checks: {}\n".format(result.ToolAssemblyCollisionReport.AnalysisStatus) +
                "Inaccessible planar faces: {}\n".format(result.InaccessibleFaceCount) +
                "Unclassified faces: {}\n".format(result.UnclassifiedFaceCount) +
                "Inter-path travel reduction: {:.3f} mm\n".format(
                    result.PathOptimizationReport.TravelReduction.Value) +
                "Remaining stock volume: {}\n".format(
                    result.RemainingStockReport.RemainingVolume.Value
                    if result.RemainingStockReport else "not calculated — no stock selected") +
                "\n".join(result.OperationRecommendations) +
                "\n\nLimitations:\n" + "\n".join(result.ScopeLimitations))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Integrated CAM", str(exc))


Gui.addCommand("WaxMold_BuildIntegratedCAMPlan",
               BuildIntegratedCAMPlanCommand())



class CreateMultiPieceMoldBodyCommand:
    def GetResources(self):
        return {
            "MenuText": "Create Multi-piece Main Mold Body",
            "ToolTip": "Partition the main mold stock using one or more selected WaxMold parting-plane proposals",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "multi-piece-mold.svg")
        }

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = list(Gui.Selection.getSelection())
            planes = [item for item in selected
                      if hasattr(item, "DistanceFromProjectionMinimum")
                      and hasattr(item, "PlanePoint")
                      and hasattr(item, "PullDirection")]
            if not planes:
                raise ValueError(
                    "Select one or more WaxMold parting-plane proposals and their source pattern."
                )
            pattern = planes[0].SourcePattern
            if pattern is None or not hasattr(pattern, "Shape"):
                raise ValueError("The selected parting proposals have no valid source pattern.")
            if any(item.SourcePattern != pattern for item in planes):
                raise ValueError("All selected parting proposals must reference the same pattern.")
            stock_candidates = [item for item in selected
                                if item is not pattern and item not in planes
                                and hasattr(item, "Shape") and item.Shape.Solids]
            choices = ["Rectangular", "Cylindrical", "Polygonal", "Custom"]
            stock_type, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Stock geometry",
                "Main mold stock shape:", choices, 0, False)
            if not ok:
                return
            stock_type = str(stock_type).lower()
            custom_stock = None
            polygon_sides = 6
            if stock_type == "custom":
                if len(stock_candidates) != 1:
                    raise ValueError(
                        "For Custom stock, select exactly one additional solid as the stock, "
                        "together with the pattern and parting proposals.")
                custom_stock = stock_candidates[0]
            elif stock_candidates:
                raise ValueError(
                    "An additional solid was selected. Select only the pattern and parting "
                    "proposals unless Custom stock is chosen.")
            if stock_type == "polygonal":
                polygon_sides, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Polygonal stock",
                    "Number of polygon sides:", 6, 3, 2147483647, 1)
                if not ok:
                    return
            direction = _ask_pull_direction()
            if direction is None:
                return
            margin, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Multi-piece body",
                "Stock margin around pattern (mm):", 20.0, 0.1, 1e9, 3)
            if not ok:
                return
            thickness, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Multi-piece body",
                "Extra stock thickness beyond pattern (mm):", 20.0, 0.1, 1e9, 3)
            if not ok:
                return
            group, pieces = create_multi_piece_mold_body(
                App.ActiveDocument, pattern, planes, direction,
                margin=margin, plate_extra=thickness,
                stock_type=stock_type, polygon_sides=polygon_sides,
                custom_stock=custom_stock)
            Gui.activeDocument().activeView().viewAxonometric()
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Multi-piece body",
                "Stock geometry: {}\n"
                "Stock bounding box (X/Y/Z): {:.3f} / {:.3f} / {:.3f} mm\n"
                "Stock volume: {:.3f} mm^3\n"
                "Generated main mold-body pieces: {}\n"
                "Selected parting planes: {}\n"
                "Effective stock splits: {}\n\n"
                "This is a planar partition prototype. Inspect piece connectivity, "
                "parting interfaces, cavity continuity, clearances and opening "
                "sequence before manufacturing.".format(
                    group.StockType, group.StockBoundingBoxX.Value,
                    group.StockBoundingBoxY.Value, group.StockBoundingBoxZ.Value,
                    group.StockVolume.Value, len(pieces), len(planes),
                    group.EffectiveStockSplitCount))
        except Exception as exc:
            QtGui.QMessageBox.critical(None, "WaxMold — Multi-piece body", str(exc))


Gui.addCommand("WaxMold_CreateMultiPieceMoldBody",
               CreateMultiPieceMoldBodyCommand())


class CreateManualPartingPlaneFromFaceCommand:
    def GetResources(self):
        return {
            "MenuText": "Create Manual Parting from Face",
            "ToolTip": "Select one planar face on the pattern to define a manual mold-body split plane",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "manual-parting-face.svg")
        }

    def IsActive(self):
        if App.ActiveDocument is None:
            return False
        try:
            selected = Gui.Selection.getSelectionEx()
            return (len(selected) == 1 and len(selected[0].SubObjects) == 1
                    and selected[0].SubObjects[0].ShapeType == "Face")
        except Exception:
            return False

    def Activated(self):
        try:
            selected = Gui.Selection.getSelectionEx()
            if len(selected) != 1 or len(selected[0].SubObjects) != 1:
                raise ValueError("Select exactly one planar face on the pattern.")
            entry = selected[0]
            face = entry.SubObjects[0]
            if face.ShapeType != "Face":
                raise ValueError("The selected sub-element is not a face.")
            source = entry.Object
            face_name = entry.SubElementNames[0] if entry.SubElementNames else "Face"
            digits = "".join(ch for ch in face_name if ch.isdigit())
            face_index = int(digits) if digits else 0
            plane = create_manual_parting_plane_from_face(
                App.ActiveDocument, source, face, face_index=face_index,
                label="Manual parting — {}".format(face_name))
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Manual parting",
                "Manual planar parting proposal created from {}.\n"
                "Select the pattern and this proposal (plus any other proposals) "
                "to generate a multi-piece main mold body. The selected face "
                "defines a plane; it does not yet create a curved split surface."
                .format(face_name))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Manual parting", str(exc))


Gui.addCommand("WaxMold_CreateManualPartingPlaneFromFace",
               CreateManualPartingPlaneFromFaceCommand())


class RankAutomaticPartingCandidatesCommand:
    def GetResources(self):
        return {
            "MenuText": "Rank Automatic Parting Candidates",
            "ToolTip": "Generate and rank planar split candidates along a chosen pull direction",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "parting-ranking.svg")
        }

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            source = _selected_part()
            direction = _ask_pull_direction()
            if direction is None:
                return
            count_text, ok = QtGui.QInputDialog.getText(
                None, "WaxMold — Automatic parting",
                "Number of planar candidates to evaluate (integer >= 1; no software ceiling):",
                text="9")
            if not ok:
                return
            count = int(str(count_text).strip())
            if count < 1:
                raise ValueError("Candidate count must be at least 1.")
            proposals, ranked = rank_planar_parting_candidates(
                App.ActiveDocument, source, direction, count)
            best = ranked[0]
            Gui.activeDocument().activeView().fitAll()
            lines = [
                "Candidates created: {}".format(len(proposals)),
                "Recommended proposal: RECOMMENDED — Auto planar candidate 01",
                "Use only the recommended proposal for the first two-piece test. "
                "Selecting several proposals in the multi-piece command deliberately "
                "creates additional main-body pieces.",
                "Volume balance ratio: {:.4f}".format(best["balance"]),
                "Section edge length: {:.3f} mm".format(best["section_length"]),
                "Score: {:.5f}".format(best["score"]),
                "",
                "Ranking uses volume balance and section-edge length only. "
                "It does not yet prove demolding, undercut-free opening, "
                "slider requirements or manufacturing suitability."
            ]
            QtGui.QMessageBox.information(
                None, "WaxMold — Automatic parting candidates",
                "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Automatic parting", str(exc))


Gui.addCommand("WaxMold_RankAutomaticPartingCandidates",
               RankAutomaticPartingCandidatesCommand())


class SplitPatternByPartingPlaneCommand:
    def GetResources(self):
        return {
            "MenuText": "Split Pattern by Parting Plane",
            "ToolTip": "Create two checked B-rep pattern regions from a selected planar proposal",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "parting-blank.svg")
        }

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            plane = next((item for item in selected
                          if hasattr(item, "PlanePoint") and
                          hasattr(item, "PullDirection")), None)
            pattern = next((item for item in selected
                            if item is not plane and hasattr(item, "Shape")), None)
            if plane is None or pattern is None:
                raise ValueError(
                    "Select exactly one pattern and one WaxMold planar parting proposal.")
            source = getattr(plane, "SourcePattern", None)
            if source is not None and source != pattern:
                raise ValueError("The selected parting proposal belongs to a different pattern.")
            objects, report = create_pattern_split_objects(
                App.ActiveDocument, pattern, plane.PlanePoint, plane.PullDirection,
                label_prefix=pattern.Label + " split")
            Gui.activeDocument().activeView().viewAxonometric()
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Pattern split",
                "Created two geometric pattern regions.\n"
                "Original volume: {:.6g} mm³\n"
                "A-side volume: {:.6g} mm³\n"
                "B-side volume: {:.6g} mm³\n"
                "Volume conservation error: {:.6g} mm³\n"
                "Parting contour: {:.6g} mm, {} edges, {} closed / {} open wires\n"
                "Shared boundary area: {:.6g} mm²; half-overlap: {:.6g} mm³\n\n"
                "This is a geometric plane split only; inspect shutoffs, "
                "parting interfaces, draft, opening motion and manufacturability."
                .format(report["original_volume"], report["lower_volume"],
                        report["upper_volume"], report["volume_error"],
                        report["interface"]["total_section_length"],
                        report["interface"]["edge_count"],
                        report["interface"]["closed_wire_count"],
                        report["interface"]["open_wire_count"],
                        report["shared_boundary_area"],
                        report["shared_boundary_volume"]))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Pattern split", str(exc))


Gui.addCommand("WaxMold_SplitPatternByPartingPlane",
               SplitPatternByPartingPlaneCommand())


class PreviewPartingInterfaceCommand:
    def GetResources(self):
        return {
            "MenuText": "Preview Parting Interface Contour",
            "ToolTip": "Measure and display the planar pattern/parting intersection contour",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "parting-blank.svg")
        }

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 2

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            plane = next((item for item in selected
                          if hasattr(item, "PlanePoint") and
                          hasattr(item, "PullDirection")), None)
            pattern = next((item for item in selected
                            if item is not plane and hasattr(item, "Shape")), None)
            if plane is None or pattern is None:
                raise ValueError("Select exactly one pattern and one planar parting proposal.")
            if getattr(plane, "SourcePattern", None) not in (None, pattern):
                raise ValueError("The parting proposal belongs to a different pattern.")
            contour, report = create_parting_interface_preview(
                App.ActiveDocument, pattern, plane.PlanePoint, plane.PullDirection,
                label=pattern.Label + " — parting contour")
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Parting contour",
                "Contour length: {:.6g} mm\n"
                "Edges: {}\nClosed wires: {}\nOpen wires: {}\n\n"
                "This preview is not a validated shutoff or seal surface.".format(
                    report["total_section_length"], report["edge_count"],
                    report["closed_wire_count"], report["open_wire_count"]))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Parting contour", str(exc))


Gui.addCommand("WaxMold_PreviewPartingInterface",
               PreviewPartingInterfaceCommand())



class RankAutomaticPullDirectionsCommand:
    def GetResources(self):
        return {
            "MenuText": "Rank Automatic Pull Directions",
            "ToolTip": "Evaluate world axes and normals from every planar and curved face without a fixed candidate cap",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "pull-direction-ranking.svg")
        }

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) == 1

    def Activated(self):
        try:
            source = _selected_part()
            if len(source.Shape.Solids) != 1:
                raise ValueError("Select one object containing exactly one solid.")
            samples_text, ok = QtGui.QInputDialog.getText(
                None, "WaxMold — Pull direction screening",
                "Surface samples per parameter axis (integer >= 2; no software ceiling):",
                text="5")
            if not ok:
                return
            samples = int(str(samples_text).strip())
            if samples < 2:
                raise ValueError("Surface samples per parameter axis must be at least 2.")
            ranked = rank_pull_directions(
                source.Shape, samples_per_axis=samples)
            best = ranked[0]
            ranking_object = create_pull_direction_ranking_object(
                App.ActiveDocument, source, ranked, samples)
            lines = [
                "Saved ranking object: {}".format(ranking_object.Label),
                "Candidate directions evaluated: {}".format(len(ranked)),
                "Pattern faces used to derive directions: {}".format(
                    best["face_count_used"]),
                "Surface samples per parameter axis: {}".format(samples),
                "",
            ]
            for item in ranked[:20]:
                direction = item["direction"]
                lines.append(
                    "#{:03d}  ({:.5f}, {:.5f}, {:.5f})  score {:.5f}  "
                    "flagged faces {}  flagged area {:.2f}%".format(
                        item["rank"], direction[0], direction[1], direction[2],
                        item["score"],
                        item["potential_side_action_face_count"],
                        item["potential_side_action_area_fraction"] * 100.0))
            lines.extend([
                "",
                "Best screening candidate: ({:.5f}, {:.5f}, {:.5f})".format(
                    best["direction"][0], best["direction"][1],
                    best["direction"][2]),
                "This is a directional visibility heuristic, not proof of mold "
                "release. Follow with parting topology, slider travel and full "
                "mold-opening collision checks."
            ])
            QtGui.QMessageBox.information(
                None, "WaxMold — Pull direction ranking", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Pull direction screening", str(exc))


Gui.addCommand("WaxMold_RankAutomaticPullDirections",
               RankAutomaticPullDirectionsCommand())



class AnalyzeMoldTranslationMotionCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Mold Piece Opening Motion",
            "ToolTip": "Sample a selected moving solid along a straight opening path against fixed mold obstacles",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "mold-opening-motion.svg")
        }

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = list(Gui.Selection.getSelection())
            moving = selected[0]
            if not hasattr(moving, "Shape") or not moving.Shape.Solids:
                raise ValueError(
                    "Select the moving mold piece first, followed by one or more fixed obstacle solids.")
            obstacles = [item for item in selected[1:]
                         if hasattr(item, "Shape") and item.Shape.Solids]
            if len(obstacles) != len(selected) - 1:
                raise ValueError("Every selected obstacle must contain solid geometry.")
            direction = _ask_pull_direction()
            if direction is None:
                return
            travel, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Opening motion",
                "Total translation distance (mm):", 50.0, 0.001, 1e9, 3)
            if not ok:
                return
            count_text, ok = QtGui.QInputDialog.getText(
                None, "WaxMold — Opening motion",
                "Number of motion intervals (integer >= 1; no software ceiling):",
                text="100")
            if not ok:
                return
            count = int(str(count_text).strip())
            if count < 1:
                raise ValueError("Motion interval count must be at least 1.")
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Opening motion",
                "Required clearance tolerance (mm):", 0.01, 0.0, 1000.0, 5)
            if not ok:
                return
            result = analyze_translation_motion(
                moving.Shape, [item.Shape for item in obstacles],
                direction, travel, count, clearance)
            lines = [
                "Moving piece: {}".format(moving.Label),
                "Fixed obstacles: {}".format(len(obstacles)),
                "Requested travel: {:.4f} mm".format(result["requested_travel_distance"]),
                "Evaluated positions: {}".format(result["evaluated_position_count"]),
                "Motion direction: ({:.5f}, {:.5f}, {:.5f})".format(
                    *result["direction"]),
                ""
            ]
            for entry, obstacle in zip(result["obstacles"], obstacles):
                lines.append(
                    "{} — {}".format(obstacle.Label, entry["assessment"]))
                lines.append(
                    "  First interference sample: {}".format(
                        "none" if entry["first_interference_sample_distance"] is None
                        else "{:.4f} mm".format(entry["first_interference_sample_distance"])))
                lines.append(
                    "  First clear sample: {}".format(
                        "none" if entry["first_clear_sample_distance"] is None
                        else "{:.4f} mm".format(entry["first_clear_sample_distance"])))
                lines.append(
                    "  Minimum sampled distance: {}".format(
                        "unavailable" if entry["minimum_sampled_distance"] is None
                        else "{:.6f} mm".format(entry["minimum_sampled_distance"])))
            lines.extend(["", result["assessment"]])
            QtGui.QMessageBox.information(
                None, "WaxMold — Opening motion analysis", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Opening motion analysis", str(exc))


Gui.addCommand("WaxMold_AnalyzeMoldTranslationMotion",
               AnalyzeMoldTranslationMotionCommand())


class AnalyzeMoldPolylineMotionCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Multi-stage Mold Opening Path",
            "ToolTip": "Analyze a piecewise-linear multi-direction opening path against fixed mold obstacles",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "multi-stage-opening.svg")
        }

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = list(Gui.Selection.getSelection())
            moving = selected[0]
            if not hasattr(moving, "Shape") or not moving.Shape.Solids:
                raise ValueError(
                    "Select the moving mold piece first, followed by one or more fixed obstacle solids.")
            obstacles = [item for item in selected[1:]
                         if hasattr(item, "Shape") and item.Shape.Solids]
            if len(obstacles) != len(selected) - 1:
                raise ValueError("Every selected obstacle must contain solid geometry.")

            path_text, ok = QtGui.QInputDialog.getMultiLineText(
                None, "WaxMold — Multi-stage opening path",
                "Enter incremental displacement vectors in mm, one segment per line. "
                "Use X,Y,Z; for example:\n0,0,25\n20,0,0\n0,15,0",
                "0,0,25\n20,0,0")
            if not ok:
                return
            vectors = []
            for line_number, line in enumerate(str(path_text).splitlines(), 1):
                line = line.strip()
                if not line:
                    continue
                parts = [part.strip() for part in line.replace(";", ",").split(",")]
                if len(parts) != 3:
                    raise ValueError(
                        "Path line {} must contain exactly three comma-separated values.".format(line_number))
                vectors.append(tuple(float(value) for value in parts))
            if not vectors:
                raise ValueError("Enter at least one path segment.")

            count_text, ok = QtGui.QInputDialog.getText(
                None, "WaxMold — Multi-stage opening path",
                "Number of intervals per segment (integer >= 1; no software ceiling):",
                text="100")
            if not ok:
                return
            count = int(str(count_text).strip())
            if count < 1:
                raise ValueError("Motion interval count must be at least 1.")
            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Multi-stage opening path",
                "Required clearance tolerance (mm):", 0.01, 0.0, 1000.0, 5)
            if not ok:
                return

            result = analyze_polyline_motion(
                moving.Shape, [item.Shape for item in obstacles],
                vectors, count, clearance)
            lines = [
                "Moving piece: {}".format(moving.Label),
                "Fixed obstacles: {}".format(len(obstacles)),
                "Path segments: {}".format(result["segment_count"]),
                "Total path length: {:.4f} mm".format(result["total_path_length"]),
                "Final offset: ({:.4f}, {:.4f}, {:.4f}) mm".format(
                    *result["final_offset"]),
                "Evaluated positions: {}".format(
                    result["evaluated_position_count_including_shared_segment_endpoints"]),
                "Sampled collision detected: {}".format(
                    "YES" if result["path_collision_detected_at_sample"] else "NO"),
            ]
            first = result["first_path_collision"]
            if first:
                lines.append(
                    "First sampled collision: segment {}, cumulative path {:.4f} mm".format(
                        first["segment_index"], first["cumulative_path_length"]))
            lines.append("")
            for segment in result["segments"]:
                lines.append(
                    "Segment {}: vector ({:.4f}, {:.4f}, {:.4f}), length {:.4f} mm".format(
                        segment["segment_index"], *segment["displacement"],
                        segment["length"]))
                for obstacle, item in zip(obstacles, segment["analysis"]["obstacles"]):
                    lines.append(
                        "  {}: {}".format(obstacle.Label, item["assessment"]))
            lines.extend(["", result["assessment"]])
            QtGui.QMessageBox.information(
                None, "WaxMold — Multi-stage opening path", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Multi-stage opening path", str(exc))


Gui.addCommand("WaxMold_AnalyzeMoldPolylineMotion",
               AnalyzeMoldPolylineMotionCommand())


class PlanMoldOpeningSequenceCommand:
    def GetResources(self):
        return {
            "MenuText": "Plan Mold Piece Opening Order",
            "ToolTip": "Infer a removable-first order from exact linear swept envelopes for each selected mold component",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "opening-order.svg")
        }

    def IsActive(self):
        return App.ActiveDocument is not None and len(Gui.Selection.getSelection()) >= 2

    def Activated(self):
        try:
            selected = list(Gui.Selection.getSelection())
            components = []
            motion_paths = {}
            seen = set()
            for obj in selected:
                if not hasattr(obj, "Shape") or not obj.Shape.Solids:
                    raise ValueError(
                        "Every selected component must contain valid solid geometry.")
                if obj.Name in seen:
                    continue
                seen.add(obj.Name)
                components.append((obj.Name, obj.Label, obj.Shape))
            if len(components) < 2:
                raise ValueError("Select at least two distinct mold components.")

            for unique_id, label, shape in components:
                default_path = "0,0,30"
                path_text, ok = QtGui.QInputDialog.getMultiLineText(
                    None, "WaxMold — Opening path: {}".format(label),
                    "Enter incremental displacement vectors in mm, one segment per line. "
                    "Use X,Y,Z. Example:\n0,0,25\n20,0,0",
                    default_path)
                if not ok:
                    return
                vectors = []
                for line_number, line in enumerate(str(path_text).splitlines(), 1):
                    line = line.strip()
                    if not line:
                        continue
                    parts = [part.strip() for part in line.replace(";", ",").split(",")]
                    if len(parts) != 3:
                        raise ValueError(
                            "{} — path line {} must contain exactly three comma-separated values.".format(
                                label, line_number))
                    vectors.append(tuple(float(value) for value in parts))
                if not vectors:
                    raise ValueError("A non-empty opening path is required for {}.".format(label))
                motion_paths[unique_id] = vectors

            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Opening sequence",
                "Required minimum clearance (mm):", 0.0, 0.0, 1000.0, 5)
            if not ok:
                return
            result = plan_mold_opening_sequence(
                components, motion_paths, required_clearance=clearance)

            lines = [
                "Opening sequence status: {}".format(result["status"]),
                "Components: {}".format(result["component_count"]),
                "Successfully ordered: {}".format(result["removed_component_count"]),
                "",
                "PROPOSED REMOVAL ORDER:"
            ]
            for item in result["opening_sequence"]:
                lines.append(
                    "{}. {} — path {:.3f} mm, {} segment(s)".format(
                        item["order"], item["component_label"],
                        item["path_length"], item["path_segment_count"]))
                if len(item["simultaneously_removable_choices"]) > 1:
                    lines.append(
                        "   Alternative choices at this stage: {}".format(
                            ", ".join(item["simultaneously_removable_choices"])))
            if result["unresolved_components"]:
                lines.extend(["", "UNRESOLVED COMPONENTS:"])
                for item in result["unresolved_components"]:
                    lines.append("• {}".format(item["component_label"]))
                if result["rounds"]:
                    last = result["rounds"][-1]
                    lines.append("")
                    lines.append("BLOCKERS / INCOMPLETE CHECKS:")
                    for assessment in last["candidate_assessments"]:
                        details = []
                        if assessment["blockers"]:
                            details.append("blocked by: " + ", ".join(assessment["blockers"]))
                        if assessment["unavailable_against"]:
                            details.append(
                                "geometry check unavailable against: " +
                                ", ".join(assessment["unavailable_against"]))
                        lines.append(
                            "{} — {}".format(
                                assessment["component_label"],
                                "; ".join(details) if details else assessment["status"]))
            graph = result["dependency_graph"]
            lines.extend(["", "OPENING DEPENDENCY GRAPH:"])
            lines.append("Prerequisite → dependent relationships: {}".format(
                len(graph["edges"])))
            for edge in graph["edges"]:
                lines.append("  {} must be removed before {}".format(
                    edge["from_label"], edge["to_label"]))
            if graph["uncertain_relations"]:
                lines.append("Uncertain geometric relationships: {}".format(
                    len(graph["uncertain_relations"])))
                for relation in graph["uncertain_relations"]:
                    lines.append("  {} ↔ {} — check unavailable".format(
                        relation["candidate_label"], relation["obstacle_label"]))
            lines.append("Dependency cycle detected: {}".format(
                "YES" if graph["cycle_detected"] else "NO"))
            if graph["cycle_involved_components"]:
                lines.append("Components involved in cyclic dependency:")
                for item in graph["cycle_involved_components"]:
                    lines.append("  {}".format(item["component_label"]))
            if graph["topological_layers"]:
                lines.append("Topological levels (independent groups):")
                for level, labels in enumerate(graph["topological_layers"], 1):
                    lines.append("  Level {}: {}".format(level, ", ".join(labels)))
            lines.extend(["", result["method"]])
            QtGui.QMessageBox.information(
                None, "WaxMold — Opening sequence", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Opening sequence", str(exc))


Gui.addCommand("WaxMold_PlanMoldOpeningSequence",
               PlanMoldOpeningSequenceCommand())

class PlanMechanismDependencySequenceCommand:
    def GetResources(self):
        return {
            "MenuText": "Plan Mechanism Dependency Stages",
            "ToolTip": "Build a dependency-ordered sequence for plates, sliders, lifters, cores and ejectors",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "opening-order.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) >= 1 and all(
            hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None
            for obj in selected)

    def Activated(self):
        try:
            selected = [obj for obj in Gui.Selection.getSelection()
                        if hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None]
            if not selected:
                raise ValueError("Select the mold mechanism components to schedule.")
            ids = [obj.Name for obj in selected]
            if len(set(ids)) != len(ids):
                raise ValueError("Selection contains duplicate component identifiers.")
            example_items = [
                {"id": ids[0], "label": selected[0].Label, "kind": "moving_platen",
                 "requires": []}
            ]
            if len(ids) > 1:
                example_items.append(
                    {"id": ids[1], "label": selected[1].Label,
                     "kind": "slider", "requires": [ids[0]]})
            example_items.extend(
                {"id": identifier, "label": obj.Label, "kind": "component",
                 "requires": []}
                for identifier, obj in zip(ids[len(example_items):],
                                            selected[len(example_items):]))
            example = json.dumps(example_items, ensure_ascii=False, indent=2)
            raw, ok = QtGui.QInputDialog.getMultiLineText(
                None, "WaxMold — Mechanism dependencies",
                "Edit one JSON object per selected component. IDs must match the selected "
                "FreeCAD object names. 'requires' lists prerequisite component IDs. "
                "Components in the same stage have no ordering dependency in this graph; "
                "this does not itself certify collision-free parallel movement.",
                example)
            if not ok:
                return
            definitions = json.loads(str(raw))
            if not isinstance(definitions, list):
                raise ValueError("Mechanism definition must be a JSON array.")
            defined_ids = [str(item.get("id", "")).strip()
                           for item in definitions if hasattr(item, "get")]
            if set(defined_ids) != set(ids) or len(defined_ids) != len(ids):
                raise ValueError("Provide exactly one definition for each selected object. "
                                 "IDs must match: " + ", ".join(ids))
            result = plan_mold_mechanism_sequence(definitions)
            doc = App.ActiveDocument
            group = doc.addObject("App::DocumentObjectGroup",
                                  "MechanismDependencySequence")
            group.Label = "Mechanism Dependency Sequence — {}".format(result["status"])
            props = [
                ("AnalysisStatus", "App::PropertyString", result["status"]),
                ("ComponentCount", "App::PropertyInteger", result["component_count"]),
                ("StageCount", "App::PropertyInteger", result["stage_count"]),
                ("MaximumParallelCapacity", "App::PropertyInteger", result["parallel_capacity"]),
                ("SequenceJSON", "App::PropertyString",
                 json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)),
                ("Method", "App::PropertyString", result["method"])
            ]
            for name, kind, value in props:
                group.addProperty(kind, name, "WaxMold")
                setattr(group, name, value)
            group.setEditorMode("SequenceJSON", 1)
            doc.recompute()
            lines = ["Status: {}".format(result["status"]),
                     "Components: {} | stages: {} | maximum logical parallel capacity: {}".format(
                         result["component_count"], result["stage_count"],
                         result["parallel_capacity"]), ""]
            for stage in result["stages"]:
                labels = ["{} [{}]".format(item["label"], item["kind"])
                          for item in stage["components"]]
                lines.append("Stage {}: {}".format(stage["stage"], ", ".join(labels)))
            lines.extend(["", result["method"],
                          "Persistent report: {}".format(group.Label)])
            QtGui.QMessageBox.information(
                None, "WaxMold — Mechanism dependency sequence", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Mechanism dependency sequence", str(exc))


class AnalyzeMoldMechanismSequenceMotionCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Complete Mechanism Sequence Motion",
            "ToolTip": "Check every dependency-ordered opening stage against the complete mold assembly",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "opening-order.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) >= 2 and all(
            hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None
            for obj in selected)

    def Activated(self):
        try:
            selected = [obj for obj in Gui.Selection.getSelection()
                        if hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None]
            if len(selected) < 2:
                raise ValueError("Select all mold mechanism solids, including fixed components.")
            ids = [obj.Name for obj in selected]
            if len(set(ids)) != len(ids):
                raise ValueError("Selection contains duplicate component identifiers.")
            component_data = [
                {"id": obj.Name, "label": obj.Label, "kind": "component", "requires": []}
                for obj in selected]
            definitions, ok = QtGui.QInputDialog.getMultiLineText(
                None, "WaxMold — Mechanism sequence definition",
                "Define dependency stages as JSON component objects. 'requires' contains "
                "prerequisite object names. Every selected object must appear exactly once.",
                json.dumps(component_data, ensure_ascii=False, indent=2))
            if not ok:
                return
            definitions = json.loads(str(definitions))
            if not isinstance(definitions, list):
                raise ValueError("Mechanism definition must be a JSON array.")
            plan = plan_mold_mechanism_sequence(definitions)
            stage_paths = []
            stage_durations = []
            for stage in plan["stages"]:
                stage_ids = [item["id"] for item in stage["components"]]
                if not any(item["kind"] != "fixed_plate" for item in stage["components"]):
                    stage_paths.append({})
                    stage_durations.append(1.0)
                    continue
                example_paths = {
                    identifier: [{"type": "translation", "vector": [0, 0, 10],
                                  "duration": 1.0}]
                    for identifier in stage_ids
                    if next(item for item in stage["components"]
                            if item["id"] == identifier)["kind"] != "fixed_plate"
                }
                raw, accepted = QtGui.QInputDialog.getMultiLineText(
                    None, "WaxMold — Stage {} motion paths".format(stage["stage"]),
                    "Enter JSON object mapping moving component IDs to arrays of timed "
                    "translation/rotation legs. Components not listed remain stationary. "
                    "All coordinates are in mm, durations in seconds, and rotation angles "
                    "in degrees. Use the complete world-coordinate motion from the current "
                    "stage-start pose. Example only — replace with measured design motion.",
                    json.dumps(example_paths, ensure_ascii=False, indent=2))
                if not accepted:
                    return
                paths = json.loads(str(raw))
                if not isinstance(paths, dict):
                    raise ValueError("Stage {} motion paths must be a JSON object.".format(
                        stage["stage"]))
                stage_paths.append(paths)
                duration, accepted = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Stage duration",
                    "Maximum stage duration (seconds); active paths may finish earlier:",
                    max([sum(float(leg["duration"]) for leg in legs)
                         for legs in paths.values()] or [1.0]),
                    0.001, 1e9, 3)
                if not accepted:
                    return
                stage_durations.append(duration)
            clearance, accepted = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Required clearance",
                "Required clearance between every pair of mold components (mm):",
                0.5, 0.0, 1e6, 4)
            if not accepted:
                return
            result = analyze_mold_mechanism_sequence_motion(
                [(obj.Name, obj.Label, obj.Shape) for obj in selected],
                plan, stage_paths, stage_durations,
                required_clearance=clearance)
            doc = App.ActiveDocument
            group = doc.addObject("App::DocumentObjectGroup",
                                  "MechanismSequenceMotionReview")
            group.Label = "Mechanism Sequence Motion — {}".format(result["status"])
            properties = [
                ("AnalysisStatus", "App::PropertyString", result["status"]),
                ("PlannedStageCount", "App::PropertyInteger", result["planned_stage_count"]),
                ("AnalyzedStageCount", "App::PropertyInteger", result["analyzed_stage_count"]),
                ("ComponentCount", "App::PropertyInteger", result["component_count"]),
                ("GeometryEvaluations", "App::PropertyInteger",
                 result["total_geometry_evaluations"]),
                ("AnalysisJSON", "App::PropertyString",
                 json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)),
                ("Method", "App::PropertyString", result["method"])
            ]
            for name, prop_type, value in properties:
                group.addProperty(prop_type, name, "WaxMold")
                setattr(group, name, value)
            group.setEditorMode("AnalysisJSON", 1)
            doc.recompute()
            lines = ["Overall: {}".format(result["status"]),
                     "Stages analyzed: {}/{}".format(
                         result["analyzed_stage_count"], result["planned_stage_count"]),
                     "Geometry evaluations: {}".format(result["total_geometry_evaluations"])]
            for report in result["stage_reports"]:
                lines.append("Stage {}: {} | moving: {} | evaluations: {}".format(
                    report["stage"], report["analysis"]["status"],
                    ", ".join(report["moving_component_ids"]),
                    report["analysis"]["total_geometry_evaluations"]))
            lines.extend(["", result["method"], "Persistent report: {}".format(group.Name)])
            QtGui.QMessageBox.information(
                None, "WaxMold — Complete sequence motion", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Complete sequence motion", str(exc))


Gui.addCommand("WaxMold_AnalyzeMoldMechanismSequenceMotion",
               AnalyzeMoldMechanismSequenceMotionCommand())


class AnalyzePartEjectionPathCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Part Ejection Path",
            "ToolTip": "Check a wax/casting part's straight ejection stroke against all selected opened-mold solids",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "mold-opening-motion.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) >= 2 and all(
            hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None
            for obj in selected)

    def Activated(self):
        try:
            selected = [obj for obj in Gui.Selection.getSelection()
                        if hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None]
            if len(selected) < 2:
                raise ValueError("Select the part and every relevant opened-mold obstacle solid.")
            ids = [obj.Name for obj in selected]
            if len(set(ids)) != len(ids):
                raise ValueError("Selection contains duplicate object identifiers.")
            labels = ["{} ({})".format(obj.Label, obj.Name) for obj in selected]
            chosen, accepted = QtGui.QInputDialog.getItem(
                None, "WaxMold — Ejected part", "Select the wax/casting part:",
                labels, 0, False)
            if not accepted:
                return
            part_index = labels.index(str(chosen))
            part_id = selected[part_index].Name
            direction_text, accepted = QtGui.QInputDialog.getText(
                None, "WaxMold — Ejection direction",
                "Direction vector in world coordinates (example: 0,0,1):",
                text="0,0,1")
            if not accepted:
                return
            direction = [float(value.strip()) for value in str(direction_text).split(",")]
            if len(direction) != 3:
                raise ValueError("Ejection direction must contain exactly three comma-separated values.")
            duration, accepted = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Ejection duration", "Ejection duration (seconds):",
                1.0, 0.001, 1e7, 3)
            if not accepted:
                return
            clearance, accepted = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Required clearance",
                "Minimum part-to-obstacle clearance (mm):",
                0.5, 0.0, 1e6, 4)
            if not accepted:
                return
            components = [(obj.Name, obj.Label, obj.Shape) for obj in selected]
            estimate = estimate_part_ejection_stroke(
                components, part_id, direction, required_clearance=clearance)
            stroke, accepted = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Ejection stroke",
                "Ejection stroke (mm); AABB estimate: {:.3f}".format(
                    estimate["suggested_stroke_mm"]),
                max(0.001, estimate["suggested_stroke_mm"]), 0.001, 1e7, 3)
            if not accepted:
                return
            result = analyze_part_ejection_path(
                components, part_id, direction, stroke, duration,
                required_clearance=clearance)
            doc = App.ActiveDocument
            group = doc.addObject("App::DocumentObjectGroup", "PartEjectionPathReview")
            group.Label = "Part Ejection Path — {}".format(result["status"])
            properties = [
                ("AnalysisStatus", "App::PropertyString", result["status"]),
                ("PartObject", "App::PropertyString", result["part_id"]),
                ("StrokeMM", "App::PropertyFloat", result["stroke_mm"]),
                ("SuggestedStrokeMM", "App::PropertyFloat",
                 result["stroke_estimate"]["suggested_stroke_mm"]),
                ("DurationSeconds", "App::PropertyFloat", result["duration_seconds"]),
                ("RequiredClearanceMM", "App::PropertyFloat", clearance),
                ("GeometryEvaluations", "App::PropertyInteger",
                 result["analysis"]["total_geometry_evaluations"]),
                ("AnalysisJSON", "App::PropertyString",
                 json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)),
                ("Method", "App::PropertyString", result["method"])
            ]
            for name, prop_type, value in properties:
                group.addProperty(prop_type, name, "WaxMold")
                setattr(group, name, value)
            group.setEditorMode("AnalysisJSON", 1)
            doc.recompute()
            QtGui.QMessageBox.information(
                None, "WaxMold — Part ejection path",
                "Status: {}\nPart: {}\nStroke: {:.3f} mm\n"
                "Geometry evaluations: {}\n\n{}\n\nPersistent report: {}".format(
                    result["status"], result["part_id"], result["stroke_mm"],
                    result["analysis"]["total_geometry_evaluations"],
                    result["method"], group.Name))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Part ejection path", str(exc))


class CreateSideActionEnvelopesCommand:
    def GetResources(self):
        return {
            "MenuText": "Generate Side-Action Envelopes",
            "ToolTip": "Create preliminary 3D packaging envelopes for connected undercut regions",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "opening-order.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) == 1 and all(
            hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None
            for obj in selected)

    def Activated(self):
        try:
            selected = [obj for obj in Gui.Selection.getSelection()
                        if hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None]
            if len(selected) != 1:
                raise ValueError("Select exactly one valid single-solid pattern.")
            source = selected[0]
            if source.Shape.isNull() or not source.Shape.isValid() or len(source.Shape.Solids) != 1:
                raise ValueError("Side-action envelope generation requires one valid pattern solid.")
            direction_text, accepted = QtGui.QInputDialog.getText(
                None, "WaxMold — Main pull direction",
                "Main mold pull direction in world coordinates:", text="0,0,1")
            if not accepted:
                return
            pull = [float(value.strip()) for value in str(direction_text).split(",")]
            if len(pull) != 3:
                raise ValueError("Pull direction must contain exactly three comma-separated values.")
            result = analyze_undercuts(source.Shape, pull)
            regions = group_adjacent_candidate_faces(source.Shape, result)
            if not regions:
                raise ValueError("No connected potential side-action regions were identified.")
            proposals = propose_side_action_directions(source.Shape, regions, pull)
            eligible = [item for item in proposals if item["status"] == "review-direction-only"]
            if not eligible:
                raise ValueError("No region has a sufficiently coherent lateral direction. Review the undercut face groups manually.")
            padding, accepted = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Envelope padding",
                "Lateral packaging allowance on each side (mm):", 3.0, 0.1, 1000.0, 2)
            if not accepted:
                return
            extension, accepted = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Axial envelope extension",
                "Extra length beyond the candidate region at each end (mm):", 5.0, 0.0, 1000.0, 2)
            if not accepted:
                return
            doc = App.ActiveDocument
            created = []
            failures = []
            proposal_by_region = {item["region_id"]: item for item in eligible}
            for region in regions:
                proposal = proposal_by_region.get(region["region_id"])
                if proposal is None:
                    failures.append("Region {}: {}".format(
                        region["region_id"], next(item["status"] for item in proposals
                                                   if item["region_id"] == region["region_id"])))
                    continue
                try:
                    obj = create_side_action_envelope(
                        doc, source, region, proposal["direction"],
                        lateral_padding=padding, axial_extension=extension)
                    obj.addProperty("App::PropertyFloat", "DirectionCoherence", "WaxMold")
                    obj.DirectionCoherence = proposal["coherence"]
                    obj.addProperty("App::PropertyFloat", "MeanLateralNormalComponent", "WaxMold")
                    obj.MeanLateralNormalComponent = proposal["mean_lateral_component"]
                    created.append(obj)
                except Exception as exc:
                    failures.append("Region {}: {}".format(region["region_id"], exc))
            if not created:
                raise RuntimeError("No side-action envelopes were created.\n" + "\n".join(failures))
            lines = ["Created {} preliminary envelope(s).".format(len(created)),
                     "Candidate regions: {}".format(len(regions)),
                     "Lateral padding: {:.2f} mm | axial extension: {:.2f} mm".format(padding, extension),
                     "", "These are packaging envelopes only, not finished slider/core solids."]
            if failures:
                lines.extend(["", "Regions requiring manual review:"] + failures)
            lines.append("Inspect envelope-to-pattern overlap, neighboring components, guide space and full motion before detailed slider design.")
            QtGui.QMessageBox.information(
                None, "WaxMold — Side-action envelope generation", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Side-action envelope generation", str(exc))


Gui.addCommand("WaxMold_CreateSideActionEnvelopes",
               CreateSideActionEnvelopesCommand())

class CreateSideActionInsertBlanksCommand:
    def GetResources(self):
        return {
            "MenuText": "Generate Boolean-Matched Slider Inserts",
            "ToolTip": "Create preliminary slider insert blanks with a local Boolean impression of the pattern",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "opening-order.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) == 1 and all(
            hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None
            for obj in selected)

    def Activated(self):
        try:
            selected = [obj for obj in Gui.Selection.getSelection()
                        if hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None]
            if len(selected) != 1:
                raise ValueError("Select exactly one pattern solid.")
            source = selected[0]
            if source.Shape.isNull() or not source.Shape.isValid() or len(source.Shape.Solids) != 1:
                raise ValueError("Slider insert generation requires one valid pattern solid.")
            direction_text, accepted = QtGui.QInputDialog.getText(
                None, "WaxMold — Main pull direction",
                "Main mold pull direction in world coordinates:", text="0,0,1")
            if not accepted:
                return
            pull = [float(value.strip()) for value in str(direction_text).split(",")]
            if len(pull) != 3:
                raise ValueError("Pull direction must contain exactly three comma-separated values.")
            result = analyze_undercuts(source.Shape, pull)
            regions = group_adjacent_candidate_faces(source.Shape, result)
            if not regions:
                raise ValueError("No potential side-action regions were identified.")
            proposals = propose_side_action_directions(source.Shape, regions, pull)
            eligible = [item for item in proposals if item["status"] == "review-direction-only"]
            if not eligible:
                raise ValueError("No region has a coherent lateral direction. Review candidate normals manually.")
            padding, accepted = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Slider insert stock",
                "Lateral stock allowance on each side (mm):", 3.0, 0.1, 1000.0, 2)
            if not accepted:
                return
            depth, accepted = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Insert depth",
                "Stock depth into the pattern along the inward direction (mm):", 15.0, 0.1, 5000.0, 2)
            if not accepted:
                return
            backing, accepted = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Backing thickness",
                "Stock thickness outward of the candidate face (mm):", 12.0, 0.1, 2000.0, 2)
            if not accepted:
                return
            travel, accepted = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Slider stroke",
                "Provisional slider travel / stroke (mm):", 15.0, 0.1, 5000.0, 2)
            if not accepted:
                return
            created = []
            failures = []
            proposal_by_region = {item["region_id"]: item for item in eligible}
            for region in regions:
                proposal = proposal_by_region.get(region["region_id"])
                if proposal is None:
                    failures.append("Region {}: direction status {}".format(
                        region["region_id"], next(item["status"] for item in proposals
                                                   if item["region_id"] == region["region_id"])))
                    continue
                try:
                    obj = create_side_action_insert_blank(
                        App.ActiveDocument, source, region, proposal["direction"],
                        lateral_padding=padding, insert_depth=depth,
                        backing_thickness=backing, travel=travel)
                    created.append(obj)
                except Exception as exc:
                    failures.append("Region {}: {}".format(region["region_id"], exc))
            if not created:
                raise RuntimeError("No insert blanks were created.\n" + "\n".join(failures))
            lines = ["Created {} preliminary insert blank(s).".format(len(created)),
                     "Candidate regions: {}".format(len(regions)),
                     "Padding: {:.2f} mm | inward depth: {:.2f} mm | outward backing: {:.2f} mm | stroke: {:.2f} mm".format(
                         padding, depth, backing, travel),
                     "", "Each blank has a local Boolean impression subtracted from the pattern.",
                     "This is not a finished slider or validated shutoff/motion design."]
            if failures:
                lines.extend(["", "Manual review / generation failures:"] + failures)
            lines.append("Check contact boundaries, shutoff, neighboring mold parts, guide layout and the full swept travel before manufacturing.")
            QtGui.QMessageBox.information(
                None, "WaxMold — Slider insert generation", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Slider insert generation", str(exc))


Gui.addCommand("WaxMold_CreateSideActionInsertBlanks",
               CreateSideActionInsertBlanksCommand())

class PlanSideActionReleaseSequenceCommand:
    def GetResources(self):
        return {
            "MenuText": "Plan Side-Action Release Order",
            "ToolTip": "Map sampled undercut candidates to slider/lifter actions and order them before part ejection",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "opening-order.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) == 1 and all(
            hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None
            for obj in selected)

    def Activated(self):
        try:
            selected = [obj for obj in Gui.Selection.getSelection()
                        if hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None]
            if len(selected) != 1:
                raise ValueError("Select exactly one single-solid pattern for undercut screening.")
            source = selected[0]
            direction_text, accepted = QtGui.QInputDialog.getText(
                None, "WaxMold — Main pull direction",
                "Main mold pull direction in world coordinates:", text="0,0,1")
            if not accepted:
                return
            direction = [float(value.strip()) for value in str(direction_text).split(",")]
            if len(direction) != 3:
                raise ValueError("Pull direction must contain exactly three comma-separated values.")
            result = analyze_undercuts(source.Shape, direction)
            candidates = result["potential_side_action_faces"]
            if not candidates:
                raise ValueError("No potential side-action faces were flagged by the directional screening.")
            default_actions = [{
                "id": "Slider_A", "label": "Slider A", "kind": "slider",
                "face_indices": candidates, "requires": []
            }]
            raw, accepted = QtGui.QInputDialog.getMultiLineText(
                None, "WaxMold — Face-to-mechanism mapping",
                "Assign every candidate face exactly once. Edit JSON side-action entries; "
                "requires lists prerequisite action IDs. Candidate face indices: {}. "
                "These are heuristic visibility candidates, not proven slider requirements.".format(
                    ", ".join(str(value) for value in candidates)),
                json.dumps(default_actions, ensure_ascii=False, indent=2))
            if not accepted:
                return
            actions = json.loads(str(raw))
            if not isinstance(actions, list):
                raise ValueError("Side-action definitions must be a JSON array.")
            ejection_id, accepted = QtGui.QInputDialog.getText(
                None, "WaxMold — Final ejection action",
                "ID for final part-ejection action:", text="Part_Ejection")
            if not accepted:
                return
            ejection_id = str(ejection_id).strip()
            plan = plan_side_action_release_sequence(
                result, actions, ejection_action={
                    "id": ejection_id, "label": "Part ejection", "kind": "part_ejection"})
            doc = App.ActiveDocument
            group = doc.addObject("App::DocumentObjectGroup", "SideActionReleasePlan")
            group.Label = "Side-Action Release Plan — {}".format(plan["status"])
            properties = [
                ("SourcePattern", "App::PropertyLink", source),
                ("AnalysisStatus", "App::PropertyString", plan["status"]),
                ("CandidateFaceCount", "App::PropertyInteger", plan["candidate_face_count"]),
                ("SideActionCount", "App::PropertyInteger", len(actions)),
                ("BlockedBothFaceCount", "App::PropertyInteger", len(plan["blocked_from_both_directions_faces"])),
                ("BlockedBothFaces", "App::PropertyString",
                 ", ".join(str(value) for value in plan["blocked_from_both_directions_faces"])),
                ("ReleasePlanJSON", "App::PropertyString",
                 json.dumps({"undercut_analysis": result, "release_plan": plan},
                            ensure_ascii=False, sort_keys=True, indent=2)),
                ("Method", "App::PropertyString", plan["method"])
            ]
            for name, prop_type, value in properties:
                group.addProperty(prop_type, name, "WaxMold")
                setattr(group, name, value)
            group.setEditorMode("ReleasePlanJSON", 1)
            doc.recompute()
            lines = ["Status: {}".format(plan["status"]),
                     "Candidate faces: {} | side actions: {}".format(
                         plan["candidate_face_count"], len(actions))]
            for stage in plan["sequence_plan"]["stages"]:
                labels = ["{} [{}]".format(item["label"], item["kind"])
                          for item in stage["components"]]
                lines.append("Stage {}: {}".format(stage["stage"], ", ".join(labels)))
            if plan["blocked_faces_require_manual_review"]:
                lines.extend(["", "WARNING: faces blocked from both sampled pull directions "
                              "require manual topology/release review: {}".format(
                                  ", ".join(str(value) for value in plan["blocked_from_both_directions_faces"]))])
            lines.extend(["", plan["method"], "Persistent report: {}".format(group.Name)])
            QtGui.QMessageBox.information(
                None, "WaxMold — Side-action release plan", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Side-action release plan", str(exc))


Gui.addCommand("WaxMold_PlanSideActionReleaseSequence",
               PlanSideActionReleaseSequenceCommand())

Gui.addCommand("WaxMold_AnalyzePartEjectionPath",
               AnalyzePartEjectionPathCommand())


Gui.addCommand("WaxMold_PlanMechanismDependencySequence",
               PlanMechanismDependencySequenceCommand())


class AnalyzeTimeSynchronizedMultiAxisMotionCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Timed Multi-Axis Motion",
            "ToolTip": "Evaluate multiple rigid component paths at shared timestamps",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "slider-motion-analysis.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) >= 2 and all(
            hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None
            for obj in selected)

    def Activated(self):
        try:
            components = []
            motion_paths = {}
            seen = set()
            for obj in list(Gui.Selection.getSelection()):
                if obj.Name in seen:
                    continue
                if not hasattr(obj, "Shape") or not obj.Shape.Solids or not obj.Shape.isValid():
                    raise ValueError("Every selected component must contain valid solid geometry.")
                seen.add(obj.Name)
                components.append((obj.Name, obj.Label, obj.Shape))
            if len(components) < 2:
                raise ValueError("Select at least two distinct solid components.")

            example = (
                '[{"type":"translation","vector":[0,0,20],"duration":2.0,'
                '"profile":"trapezoidal","max_speed":15,"max_acceleration":30,'
                '"max_deceleration":30},\n'
                ' {"type":"rotation","pivot":[0,0,0],"axis":[0,1,0],'
                '"angle_degrees":45,"duration":1.0}]')
            for unique_id, label, shape in components:
                raw, ok = QtGui.QInputDialog.getMultiLineText(
                    None, "WaxMold — Timed path: {}".format(label),
                    "Enter a JSON array of ordered motion legs.\n"
                    "Translation: type, vector [x,y,z], duration (seconds).\n"
                    "Rotation: type, pivot [x,y,z], axis [x,y,z], angle_degrees, duration.\n"
                    "Optional profile: trapezoidal + max_speed, max_acceleration, max_deceleration.\n"
                    "Limits use mm/s and mm/s² for translation, degrees/s and degrees/s² for rotation.\n"
                    "Linear motion is the default; trapezoidal legs start and finish at rest.\n"
                    "Coordinates and translations are mm; angles are degrees.\n"
                    "Components are synchronized from t=0; shorter paths hold their final pose.\n"
                    "Example:", example)
                if not ok:
                    return
                legs = json.loads(str(raw))
                if not isinstance(legs, list) or not legs:
                    raise ValueError("Path for {} must be a non-empty JSON array.".format(label))
                motion_paths[unique_id] = legs

            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Timed motion",
                "Required minimum clearance (mm):", 0.0, 0.0, 1e6, 4)
            if not ok:
                return
            phase_step, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Timed motion",
                "Maximum normalized time step (0.02 = 2%):", 0.02, 0.001, 1.0, 3)
            if not ok:
                return
            result = analyze_time_synchronized_multiaxis_paths(
                components, motion_paths, required_clearance=clearance,
                max_phase_step=phase_step)
            doc = App.ActiveDocument
            group = doc.addObject("App::DocumentObjectGroup", "TimedMultiAxisMotionReview")
            group.Label = "Timed Multi-Axis Motion Review — {}".format(result["status"])
            properties = [
                ("AnalysisStatus", "App::PropertyString", result["status"]),
                ("ComponentCount", "App::PropertyInteger", result["component_count"]),
                ("PairCount", "App::PropertyInteger", result["pair_count"]),
                ("SampleCount", "App::PropertyInteger", result["sample_count"]),
                ("TotalDuration", "App::PropertyFloat", result["total_duration_seconds"]),
                ("RequiredClearance", "App::PropertyLength", clearance),
                ("AnalysisJSON", "App::PropertyString", json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)),
                ("Method", "App::PropertyString", result["method"]),
            ]
            for name, kind, value in properties:
                group.addProperty(kind, name, "WaxMold")
                setattr(group, name, value)
            group.setEditorMode("AnalysisJSON", 1)
            doc.recompute()
            lines = [
                "Overall status: {}".format(result["status"]),
                "Components: {} | Pair checks: {}".format(result["component_count"], result["pair_count"]),
                "Base samples: {} | Geometry evaluations: {} | Total time: {:.4f} s".format(
                    result["sample_count"], result["total_geometry_evaluations"],
                    result["total_duration_seconds"]),
                "Required clearance: {:.4f} mm".format(clearance), ""
            ]
            for pair in result["pairwise_checks"]:
                lines.append("{} ↔ {}: {} | min sampled distance: {}".format(
                    pair["first_label"], pair["second_label"], pair["status"],
                    "unavailable" if pair["minimum_sampled_distance"] is None else
                    "{:.6g} mm".format(pair["minimum_sampled_distance"])))
            lines.extend(["", result["method"], "", "Persistent report: {}".format(group.Label)])
            QtGui.QMessageBox.information(
                None, "WaxMold — Timed multi-axis motion", "\\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Timed multi-axis motion", str(exc))


Gui.addCommand("WaxMold_AnalyzeTimeSynchronizedMultiAxisMotion",
               AnalyzeTimeSynchronizedMultiAxisMotionCommand())


class AnalyzeRigidMultiAxisMotionCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Multi-Axis Mold Motion",
            "ToolTip": "Screen sequential rigid translation and fixed-axis rotary motion paths",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "slider-motion-analysis.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) >= 2 and all(
            hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None
            for obj in selected)

    def Activated(self):
        try:
            selected = list(Gui.Selection.getSelection())
            components = []
            motion_paths = {}
            seen = set()
            for obj in selected:
                if obj.Name in seen:
                    continue
                if not hasattr(obj, "Shape") or not obj.Shape.Solids or not obj.Shape.isValid():
                    raise ValueError("Every selected component must contain valid solid geometry.")
                seen.add(obj.Name)
                components.append((obj.Name, obj.Label, obj.Shape))
            if len(components) < 2:
                raise ValueError("Select at least two distinct solid components.")

            example = '[{"type":"translation","vector":[0,0,20]},\n' + \
                      ' {"type":"rotation","pivot":[0,0,0],"axis":[0,1,0],"angle_degrees":45}]'
            for unique_id, label, shape in components:
                raw, ok = QtGui.QInputDialog.getMultiLineText(
                    None, "WaxMold — Multi-axis path: {}".format(label),
                    "Enter an ordered JSON array of translation/rotation legs.\n"
                    "Translation: {type: translation, vector: [x,y,z]}\n"
                    "Rotation: {type: rotation, pivot: [x,y,z], axis: [x,y,z], angle_degrees: signed_angle}\n"
                    "Angles are degrees; coordinates and translations are mm.\n"
                    "Example:", example)
                if not ok:
                    return
                legs = json.loads(str(raw))
                if not isinstance(legs, list) or not legs:
                    raise ValueError("Path for {} must be a non-empty JSON array.".format(label))
                motion_paths[unique_id] = legs

            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Multi-axis motion",
                "Required minimum path-envelope clearance (mm):", 0.0, 0.0, 1e6, 4)
            if not ok:
                return
            result = analyze_rigid_multiaxis_motion_paths(
                components, motion_paths, required_clearance=clearance)
            doc = App.ActiveDocument
            group = doc.addObject("App::DocumentObjectGroup", "MultiAxisMotionReview")
            group.Label = "Multi-Axis Motion Review — {}".format(result["status"])
            properties = [
                ("AnalysisStatus", "App::PropertyString", result["status"]),
                ("ComponentCount", "App::PropertyInteger", result["component_count"]),
                ("PairCount", "App::PropertyInteger", result["pair_count"]),
                ("RequiredClearance", "App::PropertyLength", clearance),
                ("AnalysisJSON", "App::PropertyString", json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)),
                ("Method", "App::PropertyString", result["method"]),
            ]
            for name, kind, value in properties:
                group.addProperty(kind, name, "WaxMold")
                setattr(group, name, value)
            group.setEditorMode("AnalysisJSON", 1)
            doc.recompute()
            lines = ["Overall status: {}".format(result["status"]),
                     "Components: {} | Pair checks: {}".format(result["component_count"], result["pair_count"]),
                     "Required clearance: {:.4f} mm".format(clearance), ""]
            for pair in result["pairwise_checks"]:
                lines.append("{} ↔ {}: {} (overlap: {})".format(
                    pair["first_label"], pair["second_label"], pair["status"],
                    "unavailable" if pair["overlap_volume"] is None else
                    "{:.6g} mm³".format(pair["overlap_volume"])))
            lines.extend(["", result["method"], "", "Persistent report: {}".format(group.Label)])
            QtGui.QMessageBox.information(
                None, "WaxMold — Multi-axis motion", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Multi-axis motion", str(exc))


Gui.addCommand("WaxMold_AnalyzeRigidMultiAxisMotion",
               AnalyzeRigidMultiAxisMotionCommand())

class AnalyzeSynchronizedSliderMotionCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Synchronized Multi-Slider Motion",
            "ToolTip": "Check pairwise collisions across synchronized rigid linear slider paths",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "slider-motion-analysis.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return App.ActiveDocument is not None and len(selected) >= 2 and all(
            hasattr(obj, "Shape") and getattr(obj, "Shape", None) is not None
            for obj in selected)

    def Activated(self):
        try:
            selected = list(Gui.Selection.getSelection())
            components = []
            motion_paths = {}
            seen = set()
            for obj in selected:
                if obj.Name in seen:
                    continue
                if not hasattr(obj, "Shape") or not obj.Shape.Solids:
                    raise ValueError("Every selected slider component must contain solid geometry.")
                if not obj.Shape.isValid():
                    raise ValueError("Selected component '{}' has invalid B-rep geometry.".format(obj.Label))
                seen.add(obj.Name)
                components.append((obj.Name, obj.Label, obj.Shape))
            if len(components) < 2:
                raise ValueError("Select at least two distinct slider components.")

            for unique_id, label, shape in components:
                path_text, ok = QtGui.QInputDialog.getMultiLineText(
                    None, "WaxMold — Synchronized path: {}".format(label),
                    "Incremental displacement vectors in mm, one X,Y,Z vector per line.\n"
                    "All path legs are assumed to occupy equal fractions of motion time.\n"
                    "Example:\n0,0,25\n20,0,0", "0,0,30")
                if not ok:
                    return
                vectors = []
                for line_number, line in enumerate(str(path_text).splitlines(), 1):
                    line = line.strip()
                    if not line:
                        continue
                    parts = [part.strip() for part in line.replace(";", ",").split(",")]
                    if len(parts) != 3:
                        raise ValueError("{} path line {} must contain exactly three comma-separated values.".format(label, line_number))
                    vector = tuple(float(value) for value in parts)
                    if not all(math.isfinite(value) for value in vector):
                        raise ValueError("{} path line {} contains a non-finite value.".format(label, line_number))
                    vectors.append(vector)
                if not vectors:
                    raise ValueError("A non-empty motion path is required for {}.".format(label))
                motion_paths[unique_id] = vectors

            clearance, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Synchronized motion",
                "Required minimum clearance (mm):", 0.0, 0.0, 1e6, 4)
            if not ok:
                return
            result = analyze_synchronized_motion_paths(
                components, motion_paths, required_clearance=clearance)

            doc = App.ActiveDocument
            group = doc.addObject("App::DocumentObjectGroup", "SynchronizedMotionReview")
            group.Label = "Synchronized Slider Motion Review — {}".format(result["status"])
            group.addProperty("App::PropertyString", "AnalysisStatus", "WaxMold")
            group.addProperty("App::PropertyInteger", "ComponentCount", "WaxMold")
            group.addProperty("App::PropertyInteger", "PairCount", "WaxMold")
            group.addProperty("App::PropertyLength", "RequiredClearance", "WaxMold")
            group.addProperty("App::PropertyString", "TimingAssumption", "WaxMold")
            group.addProperty("App::PropertyString", "Method", "WaxMold")
            group.addProperty("App::PropertyString", "AnalysisJSON", "WaxMold")
            group.AnalysisStatus = result["status"]
            group.ComponentCount = result["component_count"]
            group.PairCount = result["pair_count"]
            group.RequiredClearance = clearance
            group.TimingAssumption = result["timing_assumption"]
            group.Method = result["method"]
            group.AnalysisJSON = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)
            group.setEditorMode("AnalysisJSON", 1)
            doc.recompute()

            lines = [
                "Overall status: {}".format(result["status"]),
                "Moving components: {}".format(result["component_count"]),
                "Pairwise checks: {}".format(result["pair_count"]),
                "Required clearance: {:.4f} mm".format(clearance),
                "",
            ]
            for pair in result["pairwise_checks"]:
                lines.append("{} ↔ {}: {} (minimum separation: {})".format(
                    pair["first_label"], pair["second_label"], pair["status"],
                    "unavailable" if pair["minimum_separation"] is None else
                    "{:.6g} mm".format(pair["minimum_separation"])))
            lines.extend(["", result["timing_assumption"], result["method"],
                          "", "Persistent report: {}".format(group.Label)])
            Gui.activeDocument().activeView().fitAll()
            QtGui.QMessageBox.information(
                None, "WaxMold — Synchronized slider motion", "\n".join(lines))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Synchronized slider motion", str(exc))


Gui.addCommand("WaxMold_AnalyzeSynchronizedSliderMotion",
               AnalyzeSynchronizedSliderMotionCommand())


class AssessSliderAssemblyStiffnessCommand:
    def GetResources(self):
        return {
            "MenuText": "Assess Complete Slider Assembly Stiffness",
            "ToolTip": "Estimate combined guide, support plate, bushing and bolt compliance",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "slider-stiffness.svg")
        }

    def IsActive(self):
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") and hasattr(obj, "GuideDiameter")
                    for obj in Gui.Selection.getSelection()))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            guide = next((obj for obj in selected
                          if hasattr(obj, "GuideAxis") and hasattr(obj, "GuideDiameter")), None)
            structural = next((obj for obj in selected
                               if hasattr(obj, "GuideRodDeflection") and hasattr(obj, "AssessmentJSON")), None)
            if guide is None:
                raise ValueError("Select a slider guide layout.")
            specs = [
                ("Total transverse load (N):", 500.0, 0.0, 1e12, 2),
                ("Total axial load (N):", 1000.0, 0.0, 1e12, 2),
                ("Guide support span (mm):", float(guide.GuideLength.Value), 0.001, 1e9, 3),
                ("Guide diameter (mm):", float(guide.GuideDiameter.Value), 0.001, 1e6, 3),
                ("Guide elastic modulus (GPa):", 200.0, 0.001, 1e6, 3),
                ("Number of guide rods:", 2.0, 1.0, 1000000.0, 0),
                ("Support plate effective span (mm):", 100.0, 0.001, 1e9, 3),
                ("Support plate effective width (mm):", 80.0, 0.001, 1e9, 3),
                ("Support plate thickness (mm):", 20.0, 0.001, 1e6, 3),
                ("Support plate elastic modulus (GPa):", 200.0, 0.001, 1e6, 3),
                ("Total number of load-sharing bushings:", 4.0, 1.0, 1000000.0, 0),
                ("Bushing outer diameter (mm):", 20.0, 0.001, 1e6, 3),
                ("Bushing effective compression length (mm):", 12.0, 0.001, 1e6, 3),
                ("Bushing effective compression modulus (GPa):", 5.0, 0.001, 1e6, 3),
                ("Number of load-sharing mounting bolts:", 4.0, 1.0, 1000000.0, 0),
                ("Bolt nominal diameter (mm):", 8.0, 0.001, 1e6, 3),
                ("Bolt grip length (mm):", 25.0, 0.001, 1e6, 3),
                ("Bolt elastic modulus (GPa):", 200.0, 0.001, 1e6, 3),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Assembly stiffness", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            result = assess_slider_assembly_stiffness(
                values[0], values[1], values[2], values[3], values[4],
                int(values[5]), values[6], values[7], values[8], values[9],
                int(values[10]), values[11], values[12], values[13],
                int(values[14]), values[15], values[16], values[17])
            obj = create_slider_assembly_stiffness_object(
                App.ActiveDocument, guide, structural, result)
            report = [
                "FIRST-ORDER SLIDER ASSEMBLY COMPLIANCE",
                "Guide layout: {}".format(guide.Label),
                "Structural assessment linked: {}".format("Yes" if structural else "No"),
                "Assessment object: {}".format(obj.Name),
                "",
                "Transverse deflection: {:.6f} mm".format(result["transverse_deflection_mm"]),
                "Axial deflection: {:.6f} mm".format(result["axial_deflection_mm"]),
                "Resultant displacement estimate: {:.6f} mm".format(
                    result["combined_resultant_deflection_mm"]),
                "",
                "COMPONENT DEFLECTION CONTRIBUTIONS",
            ]
            for key, label in (
                ("guide_rods", "Guide rods"),
                ("support_plate", "Support plate"),
                ("bushings", "Bushings"),
                ("mounting_bolts", "Mounting bolts (axial)"),
            ):
                item = result["component_stiffness"][key]
                report.append("{}: {:.6f} mm; stiffness {:.3f} N/m".format(
                    label, item["deflection_mm"], item["stiffness_n_m"]))
            report.extend(["", result["limitations"]])
            QtGui.QMessageBox.information(
                None, "WaxMold — Assembly stiffness", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Assembly stiffness", str(exc))


Gui.addCommand("WaxMold_AssessSliderAssemblyStiffness",
               AssessSliderAssemblyStiffnessCommand())


class AnalyzeSliderBushingSupportRigidityCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Slider Support Rigidity (5 constrained DOF)",
            "ToolTip": "Solve two transverse translations and three rotations; axial translation remains free",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "bushing-rigidity.svg")
        }

    def IsActive(self):
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") and hasattr(obj, "GuideCenterlineSpacing")
                    for obj in Gui.Selection.getSelection()))

    def Activated(self):
        try:
            guide = next((obj for obj in Gui.Selection.getSelection()
                          if hasattr(obj, "GuideAxis") and hasattr(obj, "GuideCenterlineSpacing")), None)
            if guide is None:
                raise ValueError("Select a slider guide layout.")
            axis = guide.GuideAxis
            axis_vector = App.Vector(axis.x, axis.y, axis.z)
            if axis_vector.Length <= 1e-12:
                raise ValueError("The selected guide axis is invalid.")
            axis_vector.normalize()
            trial = App.Vector(1, 0, 0) if abs(axis_vector.x) < 0.8 else App.Vector(0, 1, 0)
            e1 = trial - axis_vector * trial.dot(axis_vector)
            e1.normalize()
            e2 = axis_vector.cross(e1)
            lateral_spacing, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — 5-DOF support rigidity",
                "Distance between guide centerlines (mm):",
                float(guide.GuideCenterlineSpacing.Value), 0.001, 1e9, 3)
            if not ok:
                return
            bearing_spacing, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — 6-DOF support rigidity",
                "Distance between front and rear bushing centers along guide axis (mm):",
                max(1.0, float(guide.GuideLength.Value) * 0.5), 0.001, 1e9, 3)
            if not ok:
                return
            radial_k_default, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — 6-DOF support rigidity",
                "Default radial stiffness per bushing (N/mm; use measured/catalog value):",
                10000.0, 0.001, 1e12, 3)
            if not ok:
                return
            radial_stiffnesses = []
            for support_index in range(4):
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — 6-DOF support rigidity",
                    "Radial stiffness of bushing {} (N/mm):".format(support_index + 1),
                    radial_k_default, 0.001, 1e12, 3)
                if not ok:
                    return
                radial_stiffnesses.append(value)
            labels = [
                ("Applied force X (N):", 0.0),
                ("Applied force Y (N):", 500.0),
                ("Applied force Z (N):", 0.0),
                ("Load application offset X from carriage reference (mm):", 0.0),
                ("Load application offset Y from carriage reference (mm):", 0.0),
                ("Load application offset Z from carriage reference (mm):", 0.0),
                ("Additional applied couple X (N·m):", 0.0),
                ("Additional applied couple Y (N·m):", 0.0),
                ("Additional applied couple Z (N·m):", 0.0),
            ]
            loads = []
            for label, default in labels:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — 6-DOF support rigidity",
                    label, default, -1e12, 1e12, 4)
                if not ok:
                    return
                loads.append(value)
            force_vector = App.Vector(loads[0], loads[1], loads[2])
            offset_vector = App.Vector(loads[3], loads[4], loads[5]) / 1000.0
            eccentric_moment = offset_vector.cross(force_vector)
            applied_moment = (
                eccentric_moment.x + loads[6],
                eccentric_moment.y + loads[7],
                eccentric_moment.z + loads[8])
            core = getattr(guide, "CoreInsert", None)
            if core is not None and hasattr(core, "Shape") and not core.Shape.isNull():
                reference = core.Shape.BoundBox.Center
            else:
                reference = App.Vector(0, 0, 0)
            positions = []
            for side in (-0.5, 0.5):
                for end in (-0.5, 0.5):
                    point = (reference + e1 * (side * lateral_spacing) +
                             axis_vector * (end * bearing_spacing))
                    positions.append((point.x, point.y, point.z))
            result = analyze_bushing_support_rigidity(
                positions,
                (axis_vector.x, axis_vector.y, axis_vector.z),
                radial_stiffnesses, loads[:3], applied_moment,
                (reference.x, reference.y, reference.z))
            obj = create_slider_support_rigidity_object(
                App.ActiveDocument, guide, result)
            report = [
                "RIGID-CARRIAGE / RADIAL-BUSHING SUPPORT MODEL — FIVE CONSTRAINED DOF",
                "Support count: {}".format(result["support_count"]),
                "Mean radial stiffness per bushing: {:.3f} N/mm".format(
                    result["radial_stiffness_each_n_mm"]),
                "Individual bushing stiffnesses: {}".format(
                    ", ".join("{:.3f}".format(v)
                              for v in result["radial_stiffness_by_support_n_mm"])),
                "Eccentric force moment X/Y/Z: {:.4f}, {:.4f}, {:.4f} N·m".format(
                    eccentric_moment.x, eccentric_moment.y, eccentric_moment.z),
                "Total applied moment X/Y/Z: {:.4f}, {:.4f}, {:.4f} N·m".format(
                    *applied_moment),
                "",
                "Translation X/Y/Z: {:.6f}, {:.6f}, {:.6f} mm".format(
                    *result["translation_mm"]),
                "Translation magnitude: {:.6f} mm".format(
                    result["translation_magnitude_mm"]),
                "Rotation X/Y/Z: {:.6f}, {:.6f}, {:.6f} mrad".format(
                    *result["rotation_mrad"]),
                "Rotation magnitude: {:.6f} mrad".format(
                    result["rotation_magnitude_mrad"]),
                "Maximum radial displacement at bushing centers: {:.6f} mm".format(
                    result["max_support_radial_displacement_mm"]),
                "",
                "Assessment object: {}".format(obj.Name),
                result["limitations"],
            ]
            QtGui.QMessageBox.information(
                None, "WaxMold — 6-DOF support rigidity", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — 6-DOF support rigidity", str(exc))


Gui.addCommand("WaxMold_AnalyzeSliderBushingSupportRigidity",
               AnalyzeSliderBushingSupportRigidityCommand())


class AnalyzeSliderBoltGroupCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Slider Plate Bolt Group (6-DOF)",
            "ToolTip": "Solve elastic axial and shear load distribution across a plate bolt pattern",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "bolt-group.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") for obj in selected) and
                any(obj is not None and hasattr(obj, "Shape") and
                    not obj.Shape.isNull() for obj in selected))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            guide = next((obj for obj in selected if hasattr(obj, "GuideAxis")), None)
            plate = next((obj for obj in selected
                          if obj is not guide and hasattr(obj, "Shape") and
                          not obj.Shape.isNull()), None)
            if guide is None or plate is None:
                raise ValueError("Select a slider guide layout and the support/carriage plate.")
            normal = App.Vector(guide.GuideAxis.x, guide.GuideAxis.y, guide.GuideAxis.z)
            if normal.Length <= 1e-12:
                raise ValueError("The guide axis cannot define the plate normal.")
            normal.normalize()
            trial = App.Vector(1, 0, 0) if abs(normal.x) < 0.8 else App.Vector(0, 1, 0)
            u = trial - normal * trial.dot(normal)
            u.normalize()
            v = normal.cross(u)
            box = plate.Shape.BoundBox
            center = box.Center
            corners = [
                App.Vector(x, y, z)
                for x in (box.XMin, box.XMax)
                for y in (box.YMin, box.YMax)
                for z in (box.ZMin, box.ZMax)]
            projected_u = [(point - center).dot(u) for point in corners]
            projected_v = [(point - center).dot(v) for point in corners]
            default_width = max(projected_u) - min(projected_u)
            default_height = max(projected_v) - min(projected_v)
            width, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Bolt group",
                "Bolt-pattern width along plate axis U (mm):",
                max(1.0, default_width * 0.7), 0.001, 1e9, 3)
            if not ok:
                return
            height, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Bolt group",
                "Bolt-pattern height along plate axis V (mm):",
                max(1.0, default_height * 0.7), 0.001, 1e9, 3)
            if not ok:
                return
            columns, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Bolt group", "Bolt columns:", 2, 2, 1000, 1)
            if not ok:
                return
            rows, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Bolt group", "Bolt rows:", 2, 2, 1000, 1)
            if not ok:
                return
            axial_k, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Bolt group",
                "Axial stiffness per bolt (N/mm; derive from actual grip stack):",
                50000.0, 0.001, 1e12, 3)
            if not ok:
                return
            shear_k, ok = QtGui.QInputDialog.getDouble(
                None, "WaxMold — Bolt group",
                "Shear stiffness per bolt (N/mm; derive from actual joint):",
                30000.0, 0.001, 1e12, 3)
            if not ok:
                return
            prompts = [
                ("Applied force X (N):", 0.0),
                ("Applied force Y (N):", 500.0),
                ("Applied force Z (N):", 0.0),
                ("Load offset X from plate center (mm):", 0.0),
                ("Load offset Y from plate center (mm):", 0.0),
                ("Load offset Z from plate center (mm):", 0.0),
                ("Additional couple X (N·m):", 0.0),
                ("Additional couple Y (N·m):", 0.0),
                ("Additional couple Z (N·m):", 0.0),
            ]
            values = []
            for label, default in prompts:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Bolt group", label,
                    default, -1e12, 1e12, 4)
                if not ok:
                    return
                values.append(value)
            force = App.Vector(values[0], values[1], values[2])
            offset = App.Vector(values[3], values[4], values[5]) / 1000.0
            eccentric = offset.cross(force)
            moment = (eccentric.x + values[6],
                      eccentric.y + values[7],
                      eccentric.z + values[8])
            pattern = rectangular_bolt_pattern(width, height, columns, rows)
            positions = []
            for local_u, local_v in pattern:
                point = center + u * local_u + v * local_v
                positions.append((point.x, point.y, point.z))
            result = analyze_elastic_bolt_group(
                positions, (normal.x, normal.y, normal.z),
                axial_k, shear_k, values[:3], moment,
                (center.x, center.y, center.z))
            obj = create_bolt_group_assessment_object(
                App.ActiveDocument, guide, plate, result)
            report = [
                "RIGID-PLATE ELASTIC BOLT-GROUP MODEL — 6 DOF",
                "Plate: {}".format(plate.Label),
                "Bolt count: {}".format(result["bolt_count"]),
                "Axial stiffness per bolt: {:.3f} N/mm".format(
                    result["axial_stiffness_each_n_mm"]),
                "Shear stiffness per bolt: {:.3f} N/mm".format(
                    result["shear_stiffness_each_n_mm"]),
                "Eccentric moment X/Y/Z: {:.4f}, {:.4f}, {:.4f} N·m".format(
                    eccentric.x, eccentric.y, eccentric.z),
                "Total moment X/Y/Z: {:.4f}, {:.4f}, {:.4f} N·m".format(*moment),
                "",
                "Plate translation X/Y/Z: {:.6f}, {:.6f}, {:.6f} mm".format(
                    *result["translation_mm"]),
                "Plate rotation X/Y/Z: {:.6f}, {:.6f}, {:.6f} mrad".format(
                    *result["rotation_mrad"]),
                "Maximum bolt resultant reaction: {:.3f} N".format(
                    result["maximum_bolt_resultant_n"]),
                "Numerical characteristic length: {:.3f} mm".format(
                    result["characteristic_length_mm"]),
                "",
                "Assessment object: {}".format(obj.Name),
                result["limitations"],
            ]
            for item in result["bolt_reactions"]:
                report.append(
                    "Bolt {}: axial {:.2f} N; shear U {:.2f} N; shear V {:.2f} N; resultant {:.2f} N".format(
                        item["bolt_index"] + 1, item["axial_n"],
                        item["shear_u_n"], item["shear_v_n"], item["resultant_n"]))
            QtGui.QMessageBox.information(
                None, "WaxMold — Bolt group", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Bolt group", str(exc))


class AnalyzePreloadedSliderJointCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Preloaded Joint Separation",
            "ToolTip": "Estimate bolt/member load sharing and first local clamp-loss threshold",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "joint-separation.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") for obj in selected) and
                any(obj is not None and hasattr(obj, "Shape") and
                    not obj.Shape.isNull() for obj in selected))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            guide = next((obj for obj in selected if hasattr(obj, "GuideAxis")), None)
            plate = next((obj for obj in selected
                          if obj is not guide and hasattr(obj, "Shape") and
                          not obj.Shape.isNull()), None)
            if guide is None or plate is None:
                raise ValueError("Select a slider guide layout and its support/carriage plate.")
            normal = App.Vector(guide.GuideAxis.x, guide.GuideAxis.y, guide.GuideAxis.z)
            if normal.Length <= 1e-12:
                raise ValueError("GuideAxis must be non-zero.")
            normal.normalize()
            trial = App.Vector(1, 0, 0) if abs(normal.x) < 0.8 else App.Vector(0, 1, 0)
            axis_u = trial - normal * trial.dot(normal)
            axis_u.normalize()
            axis_v = normal.cross(axis_u)
            center = plate.Shape.BoundBox.Center
            corners = [App.Vector(x, y, z)
                       for x in (plate.Shape.BoundBox.XMin, plate.Shape.BoundBox.XMax)
                       for y in (plate.Shape.BoundBox.YMin, plate.Shape.BoundBox.YMax)
                       for z in (plate.Shape.BoundBox.ZMin, plate.Shape.BoundBox.ZMax)]
            width_default = (max((p-center).dot(axis_u) for p in corners) -
                             min((p-center).dot(axis_u) for p in corners)) * 0.7
            height_default = (max((p-center).dot(axis_v) for p in corners) -
                              min((p-center).dot(axis_v) for p in corners)) * 0.7

            def ask(label, default, minimum=-1e12, maximum=1e12, decimals=4):
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Preloaded joint", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    raise RuntimeError("cancelled")
                return value

            def ask_int(label, default, minimum, maximum):
                value, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Preloaded joint", label,
                    default, minimum, maximum, 1)
                if not ok:
                    raise RuntimeError("cancelled")
                return value

            width = ask("Bolt-pattern width along U (mm):", max(1.0, width_default), 0.001)
            height = ask("Bolt-pattern height along V (mm):", max(1.0, height_default), 0.001)
            columns = ask_int("Bolt columns:", 2, 2, 1000)
            rows = ask_int("Bolt rows:", 2, 2, 1000)
            preload = ask("Installed preload per bolt (N):", 10000.0, 0.001)
            bolt_k = ask("Axial bolt stiffness per bolt (N/mm):", 50000.0, 0.001)
            member_k = ask("Compressed-member stiffness per bolt (N/mm):", 150000.0, 0.001)
            force = ask("Separating force along plate normal (N):", 1000.0)
            mx = ask("Separating moment about local U (N·mm):", 0.0)
            my = ask("Separating moment about local V (N·mm):", 0.0)
            pattern = rectangular_bolt_pattern(width, height, columns, rows)
            local_positions = pattern
            result = analyze_nonlinear_preloaded_bolt_joint(
                local_positions, preload, bolt_k, member_k, force, (mx, my))
            obj = create_preloaded_joint_assessment_object(
                App.ActiveDocument, guide, plate, result)
            report = [
                "NONLINEAR RIGID-PLATE JOINT CONTACT MODEL",
                "Plate: {}".format(plate.Label),
                "Bolt count: {}".format(result["bolt_count"]),
                "Status: {}".format(result["status"]),
                "Applied separating force: {:.3f} N".format(force),
                "Applied local moments U/V: {:.3f}, {:.3f} N·mm".format(mx, my),
                "First-separation load factor: {}".format(
                    "not reached" if result["first_separation_load_factor"] is None
                    else "{:.6g}".format(result["first_separation_load_factor"])),
                "Assessment object: {}".format(obj.Name),
                ""
            ]
            for item in result["bolt_results"]:
                report.append(
                    "Bolt {0}: preload {1:.2f} N; increment {2:.2f} N; "
                    "tension {3:.2f} N; remaining clamp {4:.2f} N; {5}".format(
                        item["bolt_index"], item["initial_preload_n"],
                        item["bolt_load_increment_n"], item["bolt_tension_n"],
                        item["member_clamp_n"],
                        "SEPARATED" if not item["member_contact_active"] else "contact retained"))
            report.append(result["limitations"])
            QtGui.QMessageBox.information(
                None, "WaxMold — Preloaded joint", "\n".join(report))
        except RuntimeError as exc:
            if str(exc) != "cancelled":
                QtGui.QMessageBox.warning(None, "WaxMold — Preloaded joint", str(exc))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Preloaded joint", str(exc))


Gui.addCommand("WaxMold_AnalyzePreloadedSliderJoint",
               AnalyzePreloadedSliderJointCommand())


Gui.addCommand("WaxMold_AnalyzeSliderBoltGroup",
               AnalyzeSliderBoltGroupCommand())


class AssessSliderPlateBendingCommand:
    def GetResources(self):
        return {
            "MenuText": "Assess Slider Support Plate Bending",
            "ToolTip": "Navier-series thin-plate bending and surface-stress screening under a finite load patch",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "plate-bending.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") for obj in selected) and
                any(obj is not None and hasattr(obj, "Shape") and
                    not obj.Shape.isNull() for obj in selected))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            guide = next((obj for obj in selected if hasattr(obj, "GuideAxis")), None)
            plate = next((obj for obj in selected
                          if obj is not guide and hasattr(obj, "Shape") and
                          not obj.Shape.isNull()), None)
            if guide is None or plate is None:
                raise ValueError("Select a slider guide layout and the support/carriage plate.")
            normal = App.Vector(guide.GuideAxis.x, guide.GuideAxis.y, guide.GuideAxis.z)
            if normal.Length <= 1e-12:
                raise ValueError("The guide axis cannot define the plate normal.")
            normal.normalize()
            trial = App.Vector(1, 0, 0) if abs(normal.x) < 0.8 else App.Vector(0, 1, 0)
            axis_u = trial - normal * trial.dot(normal)
            axis_u.normalize()
            axis_v = normal.cross(axis_u)
            box = plate.Shape.BoundBox
            center = box.Center
            vertices = list(plate.Shape.Vertexes)
            if not vertices:
                raise ValueError("The selected plate has no accessible vertices.")
            local_u = [(vertex.Point - center).dot(axis_u) for vertex in vertices]
            local_v = [(vertex.Point - center).dot(axis_v) for vertex in vertices]
            local_n = [(vertex.Point - center).dot(normal) for vertex in vertices]
            length_x = max(local_u) - min(local_u)
            length_y = max(local_v) - min(local_v)
            thickness = max(local_n) - min(local_n)
            if min(length_x, length_y, thickness) <= 1e-6:
                raise ValueError("Could not derive positive plate dimensions from its CAD vertices.")
            specs = [
                ("Effective plate X span (mm):", length_x, 0.001, 1e9, 3),
                ("Effective plate Y span (mm):", length_y, 0.001, 1e9, 3),
                ("Plate thickness (mm):", thickness, 0.001, 1e6, 3),
                ("Elastic modulus (GPa):", 200.0, 0.001, 1e6, 3),
                ("Poisson ratio:", 0.30, 0.001, 0.499, 4),
                ("Total transverse load (N; signed):", 500.0, -1e12, 1e12, 3),
                ("Load patch X width (mm):", max(0.1, length_x * 0.2), 0.001, 1e9, 3),
                ("Load patch Y width (mm):", max(0.1, length_y * 0.2), 0.001, 1e9, 3),
                ("Load patch center X from plate edge (mm):", length_x * 0.5, 0.0, 1e9, 3),
                ("Load patch center Y from plate edge (mm):", length_y * 0.5, 0.0, 1e9, 3),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Plate bending", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            terms_x, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Plate bending",
                "Navier series terms along X:", 40, 1, 2147483647, 1)
            if not ok:
                return
            terms_y, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Plate bending",
                "Navier series terms along Y:", 40, 1, 2147483647, 1)
            if not ok:
                return
            grid, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Plate bending",
                "Evaluation grid points per axis:", 21, 3, 10001, 1)
            if not ok:
                return
            result = analyze_simply_supported_plate(
                values[0], values[1], values[2], values[3], values[4],
                values[5], values[6], values[7], values[8], values[9],
                terms_x, terms_y, grid)
            obj = create_plate_bending_assessment_object(
                App.ActiveDocument, guide, plate, result)
            report = [
                "SIMPLY SUPPORTED RECTANGULAR PLATE — NAVIER SERIES",
                "CAD plate: {}".format(plate.Label),
                "Effective dimensions X/Y/thickness: {:.3f} / {:.3f} / {:.3f} mm".format(
                    values[0], values[1], values[2]),
                "Material E / Poisson ratio: {:.3f} GPa / {:.4f}".format(
                    values[3], values[4]),
                "Applied load: {:.3f} N".format(values[5]),
                "Finite patch: {:.3f} × {:.3f} mm at ({:.3f}, {:.3f}) mm".format(
                    values[6], values[7], values[8], values[9]),
                "Series terms X/Y: {} / {}; evaluation grid: {} × {}".format(
                    terms_x, terms_y, grid, grid),
                "",
                "Maximum absolute deflection: {:.6f} mm".format(
                    result["maximum_absolute_deflection_mm"]),
                "Deflection location: X {:.3f}, Y {:.3f} mm".format(
                    *result["maximum_deflection_location_mm"]),
                "Maximum surface von Mises stress: {:.3f} MPa".format(
                    result["maximum_von_mises_surface_stress_mpa"]),
                "Stress location: X {:.3f}, Y {:.3f} mm".format(
                    *result["maximum_stress_location_mm"]),
                "Maximum |Mx| / |My| / |Mxy|: {:.3f} / {:.3f} / {:.3f} N·m/m".format(
                    result["maximum_abs_moment_x_n_m_per_m"],
                    result["maximum_abs_moment_y_n_m_per_m"],
                    result["maximum_abs_twisting_moment_n_m_per_m"]),
                "",
                "Assessment object: {}".format(obj.Name),
                result["limitations"],
            ]
            QtGui.QMessageBox.information(
                None, "WaxMold — Plate bending", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Plate bending", str(exc))


Gui.addCommand("WaxMold_AssessSliderPlateBending",
               AssessSliderPlateBendingCommand())


class AnalyzeCoupledSliderPlateBoltCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Coupled Flexible Plate + Bolt Springs",
            "ToolTip": "Coupled Navier plate bending and discrete axial bolt spring reactions",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "plate-bolt-coupling.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") for obj in selected) and
                any(obj is not None and hasattr(obj, "Shape") and
                    not obj.Shape.isNull() for obj in selected))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            guide = next((obj for obj in selected if hasattr(obj, "GuideAxis")), None)
            plate = next((obj for obj in selected
                          if obj is not guide and hasattr(obj, "Shape") and
                          not obj.Shape.isNull()), None)
            if guide is None or plate is None:
                raise ValueError("Select a slider guide layout and its support/carriage plate.")
            normal = App.Vector(guide.GuideAxis.x, guide.GuideAxis.y, guide.GuideAxis.z)
            if normal.Length <= 1e-12:
                raise ValueError("The guide axis cannot define the plate normal.")
            normal.normalize()
            trial = App.Vector(1, 0, 0) if abs(normal.x) < 0.8 else App.Vector(0, 1, 0)
            axis_u = trial - normal * trial.dot(normal)
            axis_u.normalize()
            axis_v = normal.cross(axis_u)
            center = plate.Shape.BoundBox.Center
            vertices = list(plate.Shape.Vertexes)
            if not vertices:
                raise ValueError("The selected plate has no accessible vertices.")
            us = [(vertex.Point - center).dot(axis_u) for vertex in vertices]
            vs = [(vertex.Point - center).dot(axis_v) for vertex in vertices]
            ns = [(vertex.Point - center).dot(normal) for vertex in vertices]
            default_x = max(us) - min(us)
            default_y = max(vs) - min(vs)
            default_t = max(ns) - min(ns)
            specs = [
                ("Effective plate X span (mm):", default_x, 0.001, 1e9, 3),
                ("Effective plate Y span (mm):", default_y, 0.001, 1e9, 3),
                ("Plate thickness (mm):", default_t, 0.001, 1e6, 3),
                ("Elastic modulus (GPa):", 200.0, 0.001, 1e6, 3),
                ("Poisson ratio:", 0.30, 0.001, 0.499, 4),
                ("Total transverse load (N; signed):", 500.0, -1e12, 1e12, 3),
                ("Load patch X width (mm):", max(0.1, default_x * 0.2), 0.001, 1e9, 3),
                ("Load patch Y width (mm):", max(0.1, default_y * 0.2), 0.001, 1e9, 3),
                ("Load patch center X from plate edge (mm):", default_x * 0.5, 0.0, 1e9, 3),
                ("Load patch center Y from plate edge (mm):", default_y * 0.5, 0.0, 1e9, 3),
                ("Bolt axial stiffness each (N/mm):", 50000.0, 0.001, 1e12, 3),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Coupled plate/bolt", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            detected_holes = None
            use_detected = QtGui.QMessageBox.question(
                None, "WaxMold — Bolt locations",
                "Detect bolt-hole centers from cylindrical faces in the selected CAD plate?",
                QtGui.QMessageBox.Yes | QtGui.QMessageBox.No,
                QtGui.QMessageBox.Yes) == QtGui.QMessageBox.Yes
            if use_detected:
                min_diameter, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Hole detection",
                    "Minimum hole diameter (mm):", 2.0, 0.01, 1e6, 3)
                if not ok:
                    return
                max_diameter, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Hole detection",
                    "Maximum hole diameter (mm):", 30.0, min_diameter, 1e6, 3)
                if not ok:
                    return
                origin = center + axis_u * min(us) + axis_v * min(vs)
                raw_holes = extract_bolt_hole_pattern(
                    plate.Shape, origin, axis_u, axis_v, normal,
                    min_diameter * 0.5, max_diameter * 0.5,
                    plate_thickness_mm=values[2])
                if not raw_holes:
                    raise ValueError(
                        "No cylindrical hole candidates matched the diameter range and plate-normal direction.")
                detected_holes = group_bolt_hole_radius_bands(raw_holes)
                bolt_positions = [(item["x_mm"], item["y_mm"]) for item in detected_holes]
                hole_lines = ["Detected cylindrical hole candidates:"]
                for index, item in enumerate(detected_holes):
                    state = ("through-coverage candidate"
                             if item["selected_through_candidate"] is True
                             else "partial/blind candidate"
                             if item["selected_through_candidate"] is False
                             else "coverage unknown")
                    diameters = ", ".join(
                        "{:.3f}".format(candidate["radius_mm"] * 2.0)
                        for candidate in item["radius_candidates"])
                    hole_lines.append(
                        "{}. X={:.3f}, Y={:.3f} mm; diameters=[{}]; selected Ø{:.3f}; {}".format(
                            index + 1, item["x_mm"], item["y_mm"], diameters,
                            item["selected_radius_mm"] * 2.0, state))
                hole_lines.append(
                    "Confirm that these are the intended fastener axes before continuing.")
                QtGui.QMessageBox.information(
                    None, "WaxMold — Hole detection review", "\n".join(hole_lines))
            else:
                pattern_width, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Bolt pattern",
                    "Bolt pattern width X (mm):", default_x * 0.7, 0.001, default_x, 3)
                if not ok:
                    return
                pattern_height, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Bolt pattern",
                    "Bolt pattern height Y (mm):", default_y * 0.7, 0.001, default_y, 3)
                if not ok:
                    return
                columns, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Coupled plate/bolt", "Bolt columns:", 2, 1, 2147483647, 1)
                if not ok:
                    return
                rows, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Coupled plate/bolt", "Bolt rows:", 2, 1, 2147483647, 1)
                if not ok:
                    return
                if pattern_width >= values[0] or pattern_height >= values[1]:
                    raise ValueError("Bolt pattern dimensions must be smaller than plate dimensions.")
                bolt_positions = [
                    (values[0] * 0.5 + (column / float(max(columns - 1, 1)) - 0.5) * pattern_width,
                     values[1] * 0.5 + (row / float(max(rows - 1, 1)) - 0.5) * pattern_height)
                    for row in range(rows) for column in range(columns)]
            terms_x, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Coupled plate/bolt",
                "Navier modes along X:", 12, 1, 2147483647, 1)
            if not ok:
                return
            terms_y, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Coupled plate/bolt",
                "Navier modes along Y:", 12, 1, 2147483647, 1)
            if not ok:
                return
            grid, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Coupled plate/bolt",
                "Evaluation grid points per axis:", 31, 3, 2147483647, 1)
            if not ok:
                return
            result = analyze_plate_with_bolt_springs(
                values[0], values[1], values[2], values[3], values[4],
                values[5], values[6], values[7], bolt_positions, values[10],
                values[8], values[9], terms_x, terms_y, grid)
            if detected_holes is not None:
                result["cad_hole_detection"] = {
                    "method": "cylindrical face axis and axial coverage screening",
                    "candidate_count": len(detected_holes),
                    "candidates": detected_holes,
                    "warning": (
                        "Candidates require visual confirmation. Axial surface coverage "
                        "does not prove a clear through passage, thread condition, or bolt fit."
                    )
                }
            obj = create_coupled_plate_bolt_assessment_object(
                App.ActiveDocument, guide, plate, result)
            report = [
                "COUPLED FLEXIBLE PLATE + DISCRETE BOLT SPRINGS",
                "Plate: {}".format(plate.Label),
                "Effective X/Y/thickness: {:.3f} / {:.3f} / {:.3f} mm".format(
                    values[0], values[1], values[2]),
                "Material E / nu: {:.3f} GPa / {:.4f}".format(values[3], values[4]),
                "Applied patch load: {:.3f} N".format(values[5]),
                "Bolt locations: {} ({})".format(
                    len(bolt_positions), "detected CAD holes" if use_detected else "manual rectangular pattern"),
                "Axial stiffness each: {:.3f} N/mm".format(values[10]),
                "Navier modes: {} × {}; grid: {} × {}".format(
                    terms_x, terms_y, grid, grid),
                "",
                "Maximum plate deflection: {:.6f} mm".format(
                    result["maximum_absolute_deflection_mm"]),
                "Maximum surface von Mises stress: {:.3f} MPa".format(
                    result["maximum_surface_von_mises_stress_mpa"]),
                "Total signed restoring reaction from bolt springs: {:.3f} N".format(
                    result["total_bolt_restoring_reaction_n"]),
                "Generalized equilibrium residual: {:.6e}".format(
                    result["generalized_equilibrium_residual_max"]),
                "",
                "Assessment object: {}".format(obj.Name),
                result["limitations"],
            ]
            for bolt in result["bolt_springs"]:
                report.append(
                    "Bolt {} at ({:.2f}, {:.2f}) mm: deflection {:.6f} mm; restoring reaction {:.2f} N".format(
                        bolt["index"] + 1, bolt["position_mm"][0],
                        bolt["position_mm"][1], bolt["plate_deflection_mm"],
                        bolt["restoring_reaction_n"]))
            QtGui.QMessageBox.information(
                None, "WaxMold — Coupled plate/bolt", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(
                None, "WaxMold — Coupled plate/bolt", str(exc))


Gui.addCommand("WaxMold_AnalyzeCoupledSliderPlateBolt",
               AnalyzeCoupledSliderPlateBoltCommand())


class AnalyzeFlexiblePreloadedJointCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Flexible Preloaded Joint Contact",
            "ToolTip": "Couple nonlinear bolt/member contact with flexible support-plate bending",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "flexible-joint-contact.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") for obj in selected) and
                any(obj is not None and hasattr(obj, "Shape") and
                    not obj.Shape.isNull() for obj in selected))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            guide = next((obj for obj in selected if hasattr(obj, "GuideAxis")), None)
            plate = next((obj for obj in selected
                          if obj is not guide and hasattr(obj, "Shape") and
                          not obj.Shape.isNull()), None)
            if guide is None or plate is None:
                raise ValueError("Select a slider guide layout and its support/carriage plate.")
            normal = App.Vector(guide.GuideAxis.x, guide.GuideAxis.y, guide.GuideAxis.z)
            if normal.Length <= 1e-12:
                raise ValueError("Guide axis cannot define the plate normal.")
            normal.normalize()
            trial = App.Vector(1, 0, 0) if abs(normal.x) < 0.8 else App.Vector(0, 1, 0)
            axis_u = trial - normal * trial.dot(normal)
            axis_u.normalize()
            axis_v = normal.cross(axis_u)
            center = plate.Shape.BoundBox.Center
            vertices = list(plate.Shape.Vertexes)
            if not vertices:
                raise ValueError("Selected plate has no accessible vertices.")
            us = [(v.Point-center).dot(axis_u) for v in vertices]
            vs = [(v.Point-center).dot(axis_v) for v in vertices]
            ns = [(v.Point-center).dot(normal) for v in vertices]
            lx, ly, thickness = max(us)-min(us), max(vs)-min(vs), max(ns)-min(ns)
            specs = [
                ("Effective plate X span (mm):", lx, 0.001, 1e9, 3),
                ("Effective plate Y span (mm):", ly, 0.001, 1e9, 3),
                ("Plate thickness (mm):", thickness, 0.001, 1e6, 3),
                ("Elastic modulus (GPa):", 200.0, 0.001, 1e6, 3),
                ("Poisson ratio:", 0.30, 0.001, 0.499, 4),
                ("Separating load (N):", 1000.0, -1e12, 1e12, 3),
                ("Load patch X width (mm):", max(0.1, lx*0.2), 0.001, 1e9, 3),
                ("Load patch Y width (mm):", max(0.1, ly*0.2), 0.001, 1e9, 3),
                ("Patch center X from plate edge (mm):", lx*0.5, 0.0, 1e9, 3),
                ("Patch center Y from plate edge (mm):", ly*0.5, 0.0, 1e9, 3),
                ("Bolt pattern width X (mm):", lx*0.7, 0.001, max(lx, 0.002), 3),
                ("Bolt pattern height Y (mm):", ly*0.7, 0.001, max(ly, 0.002), 3),
                ("Preload per bolt (N):", 10000.0, 0.001, 1e12, 3),
                ("Bolt axial stiffness per bolt (N/mm):", 50000.0, 0.001, 1e12, 3),
                ("Member compression stiffness per bolt (N/mm):", 200000.0, 0.001, 1e12, 3),
            ]
            values = []
            for label, default, minimum, maximum, decimals in specs:
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Flexible joint contact", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    return
                values.append(value)
            source, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Flexible joint",
                "Bolt positions:", ["Extract cylindrical holes from CAD",
                                    "Generate rectangular bolt pattern"], 0, False)
            if not ok:
                return
            bolt_positions = []
            bolt_source_description = ""
            if source == "Extract cylindrical holes from CAD":
                rmin, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Hole extraction",
                    "Minimum hole radius (mm):", 2.0, 0.001, 1e6, 3)
                if not ok:
                    return
                rmax, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Hole extraction",
                    "Maximum hole radius (mm):", 25.0, rmin, 1e6, 3)
                if not ok:
                    return
                raw_holes = extract_bolt_hole_pattern(
                    plate.Shape, center, axis_u, axis_v, normal,
                    rmin, rmax, plate_thickness_mm=thickness)
                hole_axes = group_bolt_hole_radius_bands(raw_holes)
                valid_axes = [
                    item for item in hole_axes
                    if -lx*0.5 < item["x_mm"] < lx*0.5 and
                       -ly*0.5 < item["y_mm"] < ly*0.5]
                if not valid_axes:
                    raise ValueError(
                        "No cylindrical hole axes were detected inside the plate. "
                        "Check radius limits and plate orientation, or use a rectangular pattern.")
                lines = ["Detected fastener axes (coordinates relative to plate center):"]
                for index, item in enumerate(valid_axes):
                    through = item["selected_through_candidate"]
                    lines.append(
                        "{}: X={:.3f}, Y={:.3f} mm; selected radius={:.3f} mm; through={}".format(
                            index+1, item["x_mm"], item["y_mm"],
                            item["selected_radius_mm"],
                            "yes" if through is True else
                            "no" if through is False else "not determined"))
                lines.append(
                    "Geometric through classification is only a screening result; "
                    "verify every axis and fastener passage in CAD.")
                QtGui.QMessageBox.information(
                    None, "WaxMold — Extracted bolt holes", "\n".join(lines))
                answer = QtGui.QMessageBox.question(
                    None, "WaxMold — Confirm bolt positions",
                    "Use all {} detected hole axes for this analysis?".format(len(valid_axes)),
                    QtGui.QMessageBox.Yes | QtGui.QMessageBox.No,
                    QtGui.QMessageBox.Yes)
                if answer != QtGui.QMessageBox.Yes:
                    return
                bolt_positions = [
                    (item["x_mm"]+values[0]*0.5, item["y_mm"]+values[1]*0.5)
                    for item in valid_axes]
                bolt_source_description = "CAD-extracted cylindrical hole axes; user-confirmed"
            else:
                columns, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Flexible joint", "Bolt columns:", 2, 1, 2147483647, 1)
                if not ok:
                    return
                rows, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Flexible joint", "Bolt rows:", 2, 1, 2147483647, 1)
                if not ok:
                    return
                if columns*rows < 1 or values[10] >= values[0] or values[11] >= values[1]:
                    raise ValueError("Bolt pattern dimensions must be smaller than plate dimensions.")
                bolt_positions = [
                    (values[0]*0.5+(col/float(max(columns-1, 1))-0.5)*values[10],
                     values[1]*0.5+(row/float(max(rows-1, 1))-0.5)*values[11])
                    for row in range(rows) for col in range(columns)]
                bolt_source_description = "Generated rectangular pattern: {} columns × {} rows".format(
                    columns, rows)
            terms_x, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Flexible joint", "Navier modes along X:", 12, 1, 2147483647, 1)
            if not ok:
                return
            terms_y, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Flexible joint", "Navier modes along Y:", 12, 1, 2147483647, 1)
            if not ok:
                return
            grid, ok = QtGui.QInputDialog.getInt(
                None, "WaxMold — Flexible joint", "Deflection grid points per axis:", 31, 3, 2147483647, 1)
            if not ok:
                return
            contact_mode, ok = QtGui.QInputDialog.getItem(
                None, "WaxMold — Flexible joint contact",
                "Member contact representation:",
                ["Legacy contact springs colocated with bolts",
                 "Discrete distributed compression-spring grid",
                 "Area-weighted contact foundation grid",
                 "Triangulated CAD contact face"], 3, False)
            if not ok:
                return
            contact_options = {}
            contact_description = "Contact springs colocated with bolt axes"
            if contact_mode == "Discrete distributed compression-spring grid":
                contact_columns, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Distributed contact", "Contact grid columns:",
                    3, 2, 100, 1)
                if not ok:
                    return
                contact_rows, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Distributed contact", "Contact grid rows:",
                    3, 2, 100, 1)
                if not ok:
                    return
                contact_count = contact_columns * contact_rows
                contact_positions = [
                    (values[0] * (col + 1.0) / (contact_columns + 1.0),
                     values[1] * (row + 1.0) / (contact_rows + 1.0))
                    for row in range(contact_rows) for col in range(contact_columns)]
                default_contact_preload = values[12] * len(bolt_positions) / contact_count
                contact_preload, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Distributed contact",
                    "Initial clamp force per contact node (N):",
                    default_contact_preload, 0.001, 1e12, 3)
                if not ok:
                    return
                default_contact_stiffness = values[14] * len(bolt_positions) / contact_count
                contact_stiffness, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Distributed contact",
                    "Compression stiffness per contact node (N/mm):",
                    default_contact_stiffness, 0.001, 1e12, 3)
                if not ok:
                    return
                contact_options = {
                    "contact_positions_mm": contact_positions,
                    "contact_preload_n": contact_preload,
                    "contact_stiffness_n_mm": contact_stiffness
                }
                contact_description = (
                    "Discrete distributed contact grid: {} columns × {} rows; "
                    "{} nodes; {:.3f} N/node; {:.3f} N/mm/node".format(
                        contact_columns, contact_rows, contact_count,
                        contact_preload, contact_stiffness))
            elif contact_mode == "Area-weighted contact foundation grid":
                contact_columns, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Area-weighted contact", "Contact grid columns:",
                    5, 2, 100, 1)
                if not ok:
                    return
                contact_rows, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Area-weighted contact", "Contact grid rows:",
                    5, 2, 100, 1)
                if not ok:
                    return
                footprint_x, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Contact footprint", "Contact footprint width X (mm):",
                    values[0]*0.8, 0.001, values[0], 3)
                if not ok:
                    return
                footprint_y, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Contact footprint", "Contact footprint width Y (mm):",
                    values[1]*0.8, 0.001, values[1], 3)
                if not ok:
                    return
                center_x, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Contact footprint", "Contact footprint center X (mm):",
                    values[0]*0.5, footprint_x*0.5, values[0]-footprint_x*0.5, 3)
                if not ok:
                    return
                center_y, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Contact footprint", "Contact footprint center Y (mm):",
                    values[1]*0.5, footprint_y*0.5, values[1]-footprint_y*0.5, 3)
                if not ok:
                    return
                contact_count = contact_columns * contact_rows
                cell_area = footprint_x * footprint_y / float(contact_count)
                contact_positions = [
                    (center_x-footprint_x*0.5+(col+0.5)*footprint_x/contact_columns,
                     center_y-footprint_y*0.5+(row+0.5)*footprint_y/contact_rows)
                    for row in range(contact_rows) for col in range(contact_columns)]
                default_pressure = values[12] * len(bolt_positions) / (
                    footprint_x * footprint_y)
                contact_pressure, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Area-weighted contact",
                    "Initial contact preload pressure (MPa):",
                    default_pressure, 0.000001, 1e9, 6)
                if not ok:
                    return
                default_foundation = values[14] * len(bolt_positions) / (
                    footprint_x * footprint_y)
                foundation_stiffness, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Area-weighted contact",
                    "Normal foundation stiffness (N/mm³):",
                    default_foundation, 0.000000001, 1e12, 9)
                if not ok:
                    return
                contact_options = {
                    "contact_positions_mm": contact_positions,
                    "contact_tributary_areas_mm2": cell_area,
                    "contact_preload_pressure_mpa": contact_pressure,
                    "contact_foundation_stiffness_n_mm3": foundation_stiffness
                }
                contact_description = (
                    "Area-weighted foundation grid: {} × {} nodes over {:.3f} × {:.3f} mm; "
                    "center ({:.3f}, {:.3f}) mm; {:.3f} mm²/node; "
                    "preload {:.6g} MPa; stiffness {:.6g} N/mm³".format(
                        contact_columns, contact_rows, footprint_x, footprint_y,
                        center_x, center_y, cell_area, contact_pressure,
                        foundation_stiffness))
            elif contact_mode == "Triangulated CAD contact face":
                face_matches = []
                for selection_item in Gui.Selection.getSelectionEx():
                    if selection_item.Object is plate:
                        for subobject in selection_item.SubObjects:
                            if hasattr(subobject, "tessellate") and hasattr(subobject, "Surface"):
                                face_matches.append(subobject)
                if len(face_matches) != 1:
                    raise ValueError(
                        "Select exactly one planar contact face on the support plate "
                        "together with the guide layout and plate object.")
                mesh_deflection, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Contact face mesh",
                    "Surface tessellation deflection (mm):", 0.5, 0.001, 100.0, 3)
                if not ok:
                    return
                contact_face = face_matches[0]
                mesh_vertices, mesh_triangles = contact_face.tessellate(mesh_deflection)
                face_points = [App.Vector(point.x, point.y, point.z)
                               for point in mesh_vertices]
                if not mesh_triangles:
                    raise ValueError("Selected contact face produced no triangles.")
                face_membership = validate_contact_mesh_face_membership(
                    [(point.x, point.y, point.z) for point in face_points],
                    mesh_triangles,
                    lambda xyz: contact_face.isInside(
                        App.Vector(xyz[0], xyz[1], xyz[2]),
                        max(1e-6, mesh_deflection*0.1), True),
                    tolerance_mm=max(1e-6, mesh_deflection*0.1))
                projected_n = [(point-center).dot(normal) for point in face_points]
                face_plane = sum(projected_n)/float(len(projected_n))
                origin = (center + axis_u*min(us) + axis_v*min(vs) +
                          normal*face_plane)
                mesh = build_contact_springs_from_triangles(
                    [(point.x, point.y, point.z) for point in face_points],
                    mesh_triangles,
                    (origin.x, origin.y, origin.z),
                    (axis_u.x, axis_u.y, axis_u.z),
                    (axis_v.x, axis_v.y, axis_v.z),
                    (normal.x, normal.y, normal.z),
                    lx, ly, coplanarity_tolerance_mm=max(0.05, mesh_deflection*0.25),
                    reference_surface_area_mm2=float(contact_face.Area),
                    area_relative_tolerance=0.02)
                cad_boundary_polylines = []
                for edge in contact_face.Edges:
                    edge_points = edge.discretize(Deflection=mesh_deflection)
                    if len(edge_points) >= 2:
                        cad_boundary_polylines.append(
                            [(point.x, point.y, point.z) for point in edge_points])
                boundary_check = validate_contact_mesh_boundary_correspondence(
                    mesh["boundary_segments_world_mm"], cad_boundary_polylines,
                    tolerance_mm=max(0.02, mesh_deflection*1.25))
                if not boundary_check["boundary_correspondence_passed"]:
                    raise ValueError(
                        "Triangulated mesh boundary does not match the selected CAD face "
                        "boundary within tolerance ({:.4f} mm). Maximum sampled deviation: "
                        "{:.4f} mm.".format(
                            boundary_check["boundary_tolerance_mm"],
                            boundary_check["maximum_sampled_boundary_deviation_mm"]))

                contact_pressure, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — CAD contact foundation",
                    "Initial contact preload pressure (MPa):",
                    values[12]*len(bolt_positions)/mesh["total_contact_area_mm2"],
                    0.000001, 1e9, 6)
                if not ok:
                    return
                foundation_stiffness, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — CAD contact foundation",
                    "Normal foundation stiffness (N/mm³):",
                    values[14]*len(bolt_positions)/mesh["total_contact_area_mm2"],
                    0.000000001, 1e12, 9)
                if not ok:
                    return
                contact_options = {
                    "contact_positions_mm": mesh["contact_positions_mm"],
                    "contact_tributary_areas_mm2": mesh["contact_tributary_areas_mm2"],
                    "contact_preload_pressure_mpa": contact_pressure,
                    "contact_foundation_stiffness_n_mm3": foundation_stiffness
                }
                contact_description = (
                    "CAD triangulated face: {} triangles; total area {:.3f} mm²; "
                    "CAD area error {:+.4f}%; boundary edges {}; components {}; "
                    "max aspect ratio {:.3f}; deflection {:.3f} mm; "
                    "preload {:.6g} MPa; stiffness {:.6g} N/mm³{}".format(
                        mesh["triangle_count"], mesh["total_contact_area_mm2"],
                        mesh["area_error_percent"], mesh["boundary_edge_count"],
                        mesh["connected_component_count"],
                        mesh["maximum_triangle_aspect_ratio"], mesh_deflection,
                        contact_pressure, foundation_stiffness,
                        " — WARNING: disconnected contact islands"
                        if mesh["connected_component_count"] > 1 else ""))
            result = analyze_flexible_preloaded_joint(
                values[0], values[1], values[2], values[3], values[4],
                values[5], values[6], values[7], bolt_positions,
                values[12], values[13], values[14], values[8], values[9],
                terms_x, terms_y, grid, **contact_options)
            if contact_mode == "Triangulated CAD contact face":
                # Persist mesh provenance/quality without duplicating the full
                # per-triangle solver arrays in the document's JSON report.
                result["contact_mesh"] = {
                    key: mesh[key] for key in (
                        "triangle_count", "total_contact_area_mm2",
                        "reference_surface_area_mm2", "area_error_percent",
                        "boundary_edge_count", "overlap_candidate_pairs_checked",
                        "boundary_status", "connected_component_count",
                        "minimum_triangle_area_mm2", "maximum_triangle_area_mm2",
                        "maximum_triangle_aspect_ratio", "triangle_winding",
                        "triangle_winding_consistent", "area_method")
                }
                result["contact_mesh"].update(face_membership)
                result["contact_mesh"].update(boundary_check)
                result["contact_mesh"]["tessellation_deflection_mm"] = mesh_deflection
                result["contact_mesh"]["preload_pressure_mpa"] = contact_pressure
                result["contact_mesh"]["foundation_stiffness_n_mm3"] = foundation_stiffness
                result["contact_mesh"]["selected_face_area_mm2"] = float(contact_face.Area)
                result["limitations"] += (
                    " CAD contact face mesh is a lumped spring approximation; "
                    "sampled trimmed-face membership is not an exact coverage proof; "
                    "mating-surface correspondence still requires independent verification.")
            obj = create_flexible_joint_assessment_object(
                App.ActiveDocument, guide, plate, result)
            report = [
                "NONLINEAR FLEXIBLE PLATE + PRELOADED JOINT CONTACT",
                "Plate: {}; effective X/Y/thickness: {:.3f}/{:.3f}/{:.3f} mm".format(
                    plate.Label, values[0], values[1], values[2]),
                "Load: {:.3f} N; bolt axes: {}".format(
                    values[5], len(bolt_positions)),
                "Bolt position source: {}".format(bolt_source_description),
                "Contact model: {}".format(contact_description),
                "Preload/bolt stiffness/reference member stiffness: {:.2f}/{:.2f}/{:.2f}".format(
                    values[12], values[13], values[14]),
                "Navier modes: {} × {}; grid: {} × {}".format(terms_x, terms_y, grid, grid),
                "",
                "Maximum absolute plate deflection: {:.6f} mm at {}".format(
                    result["maximum_absolute_deflection_mm"],
                    result["maximum_deflection_location_mm"]),
                "Peak surface von Mises bending stress: {:.3f} MPa at {}".format(
                    result["maximum_surface_von_mises_mpa"],
                    result["maximum_surface_von_mises_location_mm"]),
                "Peak |Mx| / |My| / |Mxy|: {:.3f} / {:.3f} / {:.3f} N/m".format(
                    result["maximum_absolute_bending_moments_n_per_m"]["Mx"],
                    result["maximum_absolute_bending_moments_n_per_m"]["My"],
                    result["maximum_absolute_bending_moments_n_per_m"]["Mxy"]),
                "Separated contact node indices: {}".format(
                    result["separated_contact_indices"] or "None"),
                "Total initial contact clamp: {:.3f} N; tributary area: {}".format(
                    result["total_initial_contact_clamp_n"],
                    "{:.3f} mm²".format(result["total_contact_tributary_area_mm2"])
                    if result["total_contact_tributary_area_mm2"] is not None
                    else "not supplied"),
                "First separation load factor: {}".format(
                    result["first_separation_load_factor"]),
                "Equilibrium residual: {:.6e}; Newton iterations: {}".format(
                    result["generalized_equilibrium_residual_max"],
                    result["newton_iterations"]),
                "Assessment object: {}".format(obj.Name),
                result["limitations"]
            ]
            for item in result["bolt_results"]:
                report.append(
                    "Bolt {}: opening {:.6f} mm; tension {:.2f} N{}".format(
                        item["index"], item["plate_opening_mm"], item["bolt_tension_n"],
                        "; legacy clamp {:.2f} N; {}".format(
                            item["member_clamp_n"],
                            "SEPARATED" if item["separated"] else "contact")
                        if "member_clamp_n" in item else ""))
            if result.get("contact_results"):
                for item in result["contact_results"]:
                    report.append(
                        "Contact {} at {}: opening {:.6f} mm; clamp {:.2f} N; {}".format(
                            item["index"], item["position_mm"], item["plate_opening_mm"],
                            item["member_clamp_n"],
                            "SEPARATED" if item["separated"] else "engaged"))
            QtGui.QMessageBox.information(
                None, "WaxMold — Flexible joint contact", "\n".join(report))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Flexible joint contact", str(exc))


Gui.addCommand("WaxMold_AnalyzeFlexiblePreloadedJoint",
               AnalyzeFlexiblePreloadedJointCommand())



class AnalyzeCombinedSliderJointCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Combined Plate and Bolt Joint",
            "ToolTip": "Combined flexible axial contact, plate bending and elastic bolt shear screening",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "combined-joint.svg")
        }

    def IsActive(self):
        selected = Gui.Selection.getSelection()
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "GuideAxis") for obj in selected) and
                any(obj is not None and hasattr(obj, "Shape") and
                    not obj.Shape.isNull() for obj in selected))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            guide = next((obj for obj in selected if hasattr(obj, "GuideAxis")), None)
            plate = next((obj for obj in selected
                          if obj is not guide and hasattr(obj, "Shape") and
                          not obj.Shape.isNull()), None)
            if guide is None or plate is None:
                raise ValueError("Select one slider guide layout and its support plate.")
            normal = App.Vector(guide.GuideAxis.x, guide.GuideAxis.y, guide.GuideAxis.z)
            if normal.Length <= 1e-12:
                raise ValueError("GuideAxis must be non-zero.")
            normal.normalize()
            trial = App.Vector(1, 0, 0) if abs(normal.x) < 0.8 else App.Vector(0, 1, 0)
            axis_u = trial - normal * trial.dot(normal)
            axis_u.normalize()
            axis_v = normal.cross(axis_u)
            center = plate.Shape.BoundBox.Center
            vertices = list(plate.Shape.Vertexes)
            if not vertices:
                raise ValueError("The selected plate has no accessible vertices.")
            rel = [v.Point-center for v in vertices]
            us = [p.dot(axis_u) for p in rel]
            vs = [p.dot(axis_v) for p in rel]
            ns = [p.dot(normal) for p in rel]
            lx, ly, thickness = max(us)-min(us), max(vs)-min(vs), max(ns)-min(ns)
            if min(lx, ly, thickness) <= 1e-6:
                raise ValueError("Could not derive valid plate dimensions from CAD geometry.")

            def ask(label, default, minimum=-1e12, maximum=1e12, decimals=3):
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Combined joint", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    raise RuntimeError("cancelled")
                return value

            def ask_int(label, default, minimum, maximum):
                value, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Combined joint", label,
                    default, minimum, maximum, 1)
                if not ok:
                    raise RuntimeError("cancelled")
                return value

            width = ask("Effective plate X span (mm):", lx, 0.001)
            height = ask("Effective plate Y span (mm):", ly, 0.001)
            thick = ask("Plate thickness (mm):", thickness, 0.001)
            modulus = ask("Elastic modulus (GPa):", 200.0, 0.001)
            poisson = ask("Poisson ratio:", 0.30, 0.001, 0.499, 4)
            patch_x = ask("Uniform load patch width X (mm):", max(0.1, width*0.2), 0.001)
            patch_y = ask("Uniform load patch width Y (mm):", max(0.1, height*0.2), 0.001)
            columns = ask_int("Bolt columns:", 2, 2, 2147483647)
            rows = ask_int("Bolt rows:", 2, 2, 2147483647)
            pattern_w = ask("Bolt pattern width (mm):", width*0.7, 0.001, width)
            pattern_h = ask("Bolt pattern height (mm):", height*0.7, 0.001, height)
            preload = ask("Preload per bolt (N):", 10000.0, 0.001)
            axial_k = ask("Axial stiffness per bolt (N/mm):", 50000.0, 0.001)
            member_k = ask("Member compression stiffness per bolt (N/mm):", 200000.0, 0.001)
            shear_k = ask("Shear stiffness per bolt (N/mm):", 50000.0, 0.001)
            fx = ask("Applied force X world (N):", 0.0)
            fy = ask("Applied force Y world (N):", 0.0)
            fz = ask("Applied force Z world (N):", 1000.0)
            mx = ask("Applied moment X world (N·m):", 0.0)
            my = ask("Applied moment Y world (N·m):", 0.0)
            mz = ask("Applied moment Z world (N·m):", 0.0)
            terms_x = ask_int("Navier modes along X:", 12, 1, 2147483647)
            terms_y = ask_int("Navier modes along Y:", 12, 1, 2147483647)
            grid = ask_int("Stress/deflection grid points per axis:", 31, 3, 2147483647)

            pattern = rectangular_bolt_pattern(pattern_w, pattern_h, columns, rows)
            local_positions = [(x+width*0.5, y+height*0.5) for x, y in pattern]
            world_positions = []
            for x, y in local_positions:
                point = center + axis_u*(x-width*0.5) + axis_v*(y-height*0.5)
                world_positions.append((point.x, point.y, point.z))
            result = analyze_combined_slider_joint(
                width, height, thick, modulus, poisson, patch_x, patch_y,
                local_positions, world_positions,
                (normal.x, normal.y, normal.z), (fx, fy, fz), (mx, my, mz),
                preload, axial_k, member_k, shear_k,
                series_terms_x=terms_x, series_terms_y=terms_y,
                evaluation_grid=grid,
                reference_point_mm=(center.x, center.y, center.z))
            obj = create_combined_joint_assessment_object(
                App.ActiveDocument, guide, plate, result)
            report = [
                "COMBINED FLEXIBLE PLATE + BOLT GROUP SCREENING",
                "Plate: {}".format(plate.Label),
                "Bolt count: {} ({} columns × {} rows)".format(len(pattern), columns, rows),
                "World force (N): {}".format((fx, fy, fz)),
                "World moment (N·m): {}".format((mx, my, mz)),
                "Normal opening load: {:.3f} N".format(
                    result["applied_wrench"]["normal_opening_load_n"]),
                "Equivalent pressure-patch center (mm): {}".format(
                    result["applied_wrench"]["equivalent_patch_center_mm"]),
                "Peak plate von Mises bending stress: {:.3f} MPa".format(
                    result["axial_flexible_contact"]["maximum_surface_von_mises_mpa"]),
                "Maximum plate deflection: {:.6f} mm".format(
                    result["axial_flexible_contact"]["maximum_absolute_deflection_mm"]),
                "Maximum combined bolt force resultant: {:.3f} N".format(
                    result["maximum_combined_force_resultant_n"]),
                "Assessment object: {}".format(obj.Name),
                result["limitations"]
            ]
            for item in result["per_bolt_combined"]:
                report.append(
                    "Bolt {}: tension {:.2f} N; shear {:.2f} N; resultant {:.2f} N; {}".format(
                        item["bolt_index"], item["axial_tension_n"],
                        item["shear_resultant_n"], item["combined_force_resultant_n"],
                        "CONTACT SEPARATED" if item["contact_separated"] else "contact retained"))
            QtGui.QMessageBox.information(
                None, "WaxMold — Combined joint", "\n".join(report))
        except RuntimeError as exc:
            if str(exc) != "cancelled":
                QtGui.QMessageBox.warning(None, "WaxMold — Combined joint", str(exc))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Combined joint", str(exc))


Gui.addCommand("WaxMold_AnalyzeCombinedSliderJoint",
               AnalyzeCombinedSliderJointCommand())





class AssessBoltedPlateLimitStatesCommand:
    def GetResources(self):
        return {
            "MenuText": "Assess Bolted Plate Limit States",
            "ToolTip": "Screen net-section tension, bolt-hole bearing and edge tear-out",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "plate-limit-states.svg")
        }

    def IsActive(self):
        return (App.ActiveDocument is not None and
                any(hasattr(obj, "AssessmentJSON") and
                    "per_bolt_combined" in str(obj.AssessmentJSON)
                    for obj in Gui.Selection.getSelection()))

    def Activated(self):
        try:
            sources = [obj for obj in Gui.Selection.getSelection()
                       if hasattr(obj, "AssessmentJSON") and
                       "per_bolt_combined" in str(obj.AssessmentJSON)]
            if len(sources) != 1:
                raise ValueError("Select exactly one combined slider-joint assessment object.")
            source = sources[0]
            combined = json.loads(source.AssessmentJSON)
            bolts = combined.get("per_bolt_combined", [])
            if not bolts:
                raise ValueError("The source assessment contains no per-bolt combined results.")

            def ask(label, default, minimum=0.001, maximum=1e12, decimals=3):
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Plate limit states", label,
                    default, minimum, maximum, decimals)
                if not ok:
                    raise RuntimeError("cancelled")
                return value

            def ask_int(label, default, minimum=1, maximum=2147483647):
                value, ok = QtGui.QInputDialog.getInt(
                    None, "WaxMold — Plate limit states", label,
                    default, minimum, maximum, 1)
                if not ok:
                    raise RuntimeError("cancelled")
                return value

            width = ask("Plate width at critical section (mm):", 100.0)
            thickness = ask("Plate thickness (mm):", 10.0)
            hole = ask("Hole diameter (mm):", 10.5)
            count = ask_int("Number of holes crossing critical net section:", 2)
            edge = ask("Hole-center to free-edge distance (mm):", 20.0)
            fy = ask("Plate material yield strength (MPa):", 250.0)
            fu = ask("Plate material ultimate strength (MPa):", 400.0)
            factor = ask("Screening safety factor:", 1.5)
            block_agv = ask("Block-shear gross shear area Agv (mm²), from selected tear path:", 400.0)
            block_anv = ask("Block-shear net shear area Anv (mm²):", 300.0)
            block_ant = ask("Block-shear net tension area Ant (mm²):", 120.0)
            bolt_at = ask("Bolt tensile stress area (mm²; use thread tensile area):", 58.0)
            bolt_av = ask("Effective bolt shear area across active shear planes (mm²):", 78.5)
            bolt_fy = ask("Bolt material yield strength (MPa):", 640.0)
            bolt_fu = ask("Bolt material ultimate strength (MPa):", 800.0)
            washer_d = ask("Washer or bolt-head effective bearing diameter (mm):", 18.0)
            thread_area = ask("Effective engaged-thread stripping shear area (mm²):", 90.0)
            thread_fu = ask("Internal threaded-member ultimate strength (MPa):", 400.0)
            plate_tension = ask("Applied in-plane tensile force carried by plate (N; exclude bolt preload):", 10000.0, 0.0)
            plate_shear = ask("Applied in-plane shear force carried by plate (N):", 10000.0, 0.0)
            result = assess_bolted_plate_complete_limit_states(
                bolts, width, thickness, hole, count, edge, fy, fu,
                block_agv, block_anv, block_ant, bolt_at, bolt_av,
                bolt_fy, bolt_fu, washer_d, thread_area, thread_fu, factor,
                plate_tension, plate_shear)
            obj = create_plate_limit_state_assessment_object(
                App.ActiveDocument, source, result)
            report = [
                "BOLTED PLATE LIMIT-STATE SCREENING",
                "Source: {}".format(source.Label),
                "Overall: {}".format(result["overall_status"]),
                "Net-section stress: {:.3f} MPa".format(
                    result["net_section"]["net_section_stress_mpa"]),
                "Gross-section yield utilization: {:.3f}".format(
                    result["net_section"]["gross_section_yield_utilization"]),
                "Net-section rupture screening utilization: {:.3f}".format(
                    result["net_section"]["rupture_screen_utilization"]),
                "Maximum bearing utilization: {:.3f}".format(
                    result["maximum_bearing_utilization"]),
                "Maximum edge tear-out utilization: {:.3f}".format(
                    result["maximum_edge_tearout_utilization"]),
                "Block shear utilization: {:.3f}".format(result["block_shear"]["utilization"]),
                "Hole elastic Kt: {:.3f}".format(result["finite_width_hole_stress_concentration"]["elastic_stress_concentration_factor"]),
                "Peak bolt tension/shear interaction: {:.3f}".format(result["maximum_bolt_tension_shear_interaction"]),
                "Peak bolt rupture interaction: {:.3f}".format(result["maximum_bolt_rupture_interaction"]),
                "Bolt shear rupture utilization: {:.3f}".format(result["maximum_bolt_shear_rupture_utilization"]),
                "Thread stripping utilization: {:.3f}".format(result["maximum_thread_stripping_utilization"]),
                "Plate pull-through utilization: {:.3f}".format(result["maximum_plate_pullthrough_utilization"]),
                "Washer bearing utilization: {:.3f}".format(result["maximum_washer_bearing_utilization"]),
                "Assessment object: {}".format(obj.Name),
                result["limitations"]
            ]
            for check, passed in result["checks"].items():
                report.append("{}: {}".format(check, "PASS" if passed else "REVIEW"))
            QtGui.QMessageBox.information(
                None, "WaxMold — Plate limit states", "\n".join(report))
        except RuntimeError as exc:
            if str(exc) != "cancelled":
                QtGui.QMessageBox.warning(None, "WaxMold — Plate limit states", str(exc))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Plate limit states", str(exc))


Gui.addCommand("WaxMold_AssessBoltedPlateLimitStates",
               AssessBoltedPlateLimitStatesCommand())




from .freecad_mesh_defects import create_mesh_defect_visualization
from .mesh_diagnostics_store import read_mesh_diagnostics


class VisualizeMeshDefectsCommand:
    def GetResources(self):
        return {
            "MenuText": "Visualize Mesh Defects",
            "ToolTip": "Create selectable highlight geometry from a localized mesh defect report",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "mesh-quality.svg")
        }

    def IsActive(self):
        if App.ActiveDocument is None or len(Gui.Selection.getSelection()) != 1:
            return False
        source = Gui.Selection.getSelection()[0]
        return (hasattr(source, "DiagnosticsURI") or
                all(hasattr(source, prop) for prop in (
                    "DefectReportJSON", "NodeCoordinatesJSON",
                    "ElementConnectivityJSON")))

    def Activated(self):
        try:
            selected = Gui.Selection.getSelection()
            if len(selected) != 1:
                raise ValueError("Select one mesh result object.")
            source = selected[0]
            if hasattr(source, "DiagnosticsURI"):
                payload = read_mesh_diagnostics(
                    source.DiagnosticsURI,
                    expected_checksum=getattr(source, "DiagnosticsChecksum", ""),
                    expected_mesh_checksum=getattr(source, "MeshChecksum", ""),
                )
                report = payload["defect_report"]
                nodes_raw = payload["node_coordinates"]
                connectivity_raw = payload["element_connectivity"]
                unit = payload["coordinate_unit"]
            else:
                required = ("DefectReportJSON", "NodeCoordinatesJSON",
                            "ElementConnectivityJSON")
                missing = [name for name in required if not hasattr(source, name)]
                if missing:
                    raise ValueError(
                        "Selected object has neither a valid diagnostics sidecar "
                        "reference nor legacy embedded data: " + ", ".join(missing))
                report = json.loads(source.DefectReportJSON)
                nodes_raw = json.loads(source.NodeCoordinatesJSON)
                connectivity_raw = json.loads(source.ElementConnectivityJSON)
                unit = getattr(source, "CoordinateUnit", "mm")
            nodes = {int(tag): tuple(values) for tag, values in nodes_raw.items()}
            connectivity = {int(tag): tuple(values)
                            for tag, values in connectivity_raw.items()}
            group, objects = create_mesh_defect_visualization(
                App.ActiveDocument, source, report, nodes, connectivity, unit)
            Gui.activeDocument().activeView().fitAll()
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(group)
            QtGui.QMessageBox.information(
                None, "WaxMold — Mesh defects",
                "Created {} selectable defect objects.\n"
                "Source mesh was not modified.\n"
                "Select a highlighted element to inspect its stored tag, "
                "reasons and quality metrics.".format(len(objects)))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Mesh defects", str(exc))


Gui.addCommand("WaxMold_VisualizeMeshDefects", VisualizeMeshDefectsCommand())


class AssessSliderFastenerStrengthCommand:
    def GetResources(self):
        return {"MenuText": "Assess Slider Fastener Strength",
                "ToolTip": "Check per-bolt proof load and combined tension/shear from a bolt-group assessment"}

    def IsActive(self):
        return App.ActiveDocument is not None and any(
            hasattr(obj, "AssessmentJSON") and "bolt_reactions" in str(obj.AssessmentJSON)
            for obj in Gui.Selection.getSelection())

    def Activated(self):
        try:
            sources = [obj for obj in Gui.Selection.getSelection()
                       if hasattr(obj, "AssessmentJSON") and "bolt_reactions" in str(obj.AssessmentJSON)]
            if len(sources) != 1:
                raise ValueError("Select exactly one elastic bolt-group assessment object.")
            source = sources[0]
            data = json.loads(source.AssessmentJSON)
            def ask(label, default, minimum=0.001):
                value, ok = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Fastener strength", label, default, minimum, 1e12, 4)
                if not ok:
                    raise RuntimeError("cancelled")
                return value
            tensile_area = ask("Fastener tensile stress area (mm²):", 14.2)
            shear_area = ask("Effective shear-plane area per bolt (mm²):", 19.6)
            proof = ask("Fastener proof strength (MPa):", 600.0)
            use_yield = QtGui.QMessageBox.question(
                None, "Yield check", "Also assess combined stress against yield strength?",
                QtGui.QMessageBox.Yes | QtGui.QMessageBox.No, QtGui.QMessageBox.Yes)
            yield_strength = ask("Fastener yield strength (MPa):", 640.0) if use_yield == QtGui.QMessageBox.Yes else None
            preload = ask("Installed preload per bolt (N):", 0.0, 0.0)
            factor = ask("Design factor:", 1.5)
            result = assess_elastic_bolt_group_strength(
                data, tensile_area, shear_area, proof, yield_strength, preload, factor)
            report_obj = create_slider_fastener_strength_object(App.ActiveDocument, source, result)
            lines = ["Status: {}".format(result["status"]),
                     "Bolts: {}".format(result["bolt_count"]),
                     "Maximum proof utilization: {:.3f}".format(result["maximum_proof_utilization"]),
                     "Assessment: {}".format(report_obj.Name), result["limitations"]]
            for item in result["bolt_results"]:
                lines.append("Bolt {}: tension {:.1f} N; shear {:.1f} N; von Mises {:.1f} MPa; proof utilization {:.3f}; {}".format(
                    item["bolt_index"], item["design_tensile_force_n"], item["shear_resultant_n"],
                    item["von_mises_equivalent_stress_mpa"], item["combined_proof_strength_utilization"], item["proof_check"]))
            QtGui.QMessageBox.information(None, "WaxMold — Fastener strength", "\n".join(lines))
        except RuntimeError as exc:
            if str(exc) != "cancelled":
                QtGui.QMessageBox.warning(None, "WaxMold — Fastener strength", str(exc))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Fastener strength", str(exc))


Gui.addCommand("WaxMold_AssessSliderFastenerStrength", AssessSliderFastenerStrengthCommand())


class AssessSliderFastenerFatigueCommand:
    def GetResources(self):
        return {"MenuText": "Assess Slider Fastener Fatigue",
                "ToolTip": "Estimate bolt fatigue damage from user-supplied stress-cycle bins using Goodman, Basquin and Miner screening"}

    def IsActive(self):
        return App.ActiveDocument is not None and any(
            hasattr(obj, "AssessmentJSON") and "bolt_results" in str(obj.AssessmentJSON)
            for obj in Gui.Selection.getSelection())

    def Activated(self):
        try:
            sources = [obj for obj in Gui.Selection.getSelection()
                       if hasattr(obj, "AssessmentJSON") and "bolt_results" in str(obj.AssessmentJSON)]
            if len(sources) != 1:
                raise ValueError("Select exactly one slider fastener strength assessment.")
            source = sources[0]
            cycle_json, ok = QtGui.QInputDialog.getMultiLineText(
                None, "WaxMold — Fatigue history",
                "Cycle bins JSON: [{\"stress_range_mpa\": 80, \"mean_stress_mpa\": 60, \"count\": 100000}]",
                "[{\"stress_range_mpa\": 80, \"mean_stress_mpa\": 60, \"count\": 100000}]")
            if not ok:
                return
            bins = json.loads(cycle_json)
            def ask(label, default):
                value, accepted = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Fatigue material", label, default, 0.001, 1e12, 4)
                if not accepted:
                    raise RuntimeError("cancelled")
                return value
            sref = ask("Fatigue strength at reference cycles (MPa):", 250.0)
            nref = ask("Reference cycles:", 1e6)
            exponent = ask("Basquin exponent:", 5.0)
            ultimate = ask("Ultimate tensile strength (MPa):", 800.0)
            factor = ask("Fatigue design factor:", 1.5)
            result = assess_bolt_fatigue_miner(bins, sref, nref, exponent, ultimate, factor)
            report = create_slider_fastener_fatigue_object(App.ActiveDocument, source, result)
            QtGui.QMessageBox.information(
                None, "WaxMold — Fatigue assessment",
                "Status: {}\nMiner damage: {:.6g}\nCycle bins: {}\nReport: {}\n\n{}".format(
                    result["status"], result["total_miner_damage"], result["cycle_bin_count"],
                    report.Name, result["limitations"]))
        except RuntimeError as exc:
            if str(exc) != "cancelled":
                QtGui.QMessageBox.warning(None, "WaxMold — Fatigue assessment", str(exc))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Fatigue assessment", str(exc))


Gui.addCommand("WaxMold_AssessSliderFastenerFatigue", AssessSliderFastenerFatigueCommand())

class AssessSliderFastenerFatigueHistoryCommand:
    def GetResources(self):
        return {"MenuText": "Assess Bolt Fatigue From Force History",
                "ToolTip": "Rainflow-count an ordered per-bolt force history and assess local fatigue using supplied Kf/Kfs factors"}

    def IsActive(self):
        return App.ActiveDocument is not None and any(
            hasattr(obj, "AssessmentJSON") and "bolt_results" in str(obj.AssessmentJSON)
            for obj in Gui.Selection.getSelection())

    def Activated(self):
        try:
            sources = [obj for obj in Gui.Selection.getSelection()
                       if hasattr(obj, "AssessmentJSON") and "bolt_results" in str(obj.AssessmentJSON)]
            if len(sources) != 1:
                raise ValueError("Select exactly one slider fastener strength assessment.")
            source = sources[0]
            payload, ok = QtGui.QInputDialog.getMultiLineText(
                None, "WaxMold — Bolt force history",
                "Ordered samples JSON for one bolt: [{\"bolt_index\":1,\"axial_force_n\":0,\"shear_u_n\":0,\"shear_v_n\":0}, ...]",
                "[{\"bolt_index\":1,\"axial_force_n\":0,\"shear_u_n\":0,\"shear_v_n\":0},{\"bolt_index\":1,\"axial_force_n\":1000,\"shear_u_n\":0,\"shear_v_n\":0},{\"bolt_index\":1,\"axial_force_n\":0,\"shear_u_n\":0,\"shear_v_n\":0}]")
            if not ok:
                return
            samples = json.loads(payload)
            def ask(label, default, minimum=0.001):
                value, accepted = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Fatigue history", label, default, minimum, 1e12, 5)
                if not accepted:
                    raise RuntimeError("cancelled")
                return value
            bolt_index = int(ask("Bolt index (as numbered in history):", 1, 1))
            tensile_area = ask("Fastener tensile stress area (mm²):", 14.2)
            shear_area = ask("Effective shear-plane area (mm²):", 19.6)
            preload = ask("Installed preload (N):", 0.0, 0.0)
            kf = ask("Axial fatigue stress concentration factor Kf:", 1.0)
            kfs = ask("Shear fatigue stress concentration factor Kfs:", 1.0)
            sref = ask("Fatigue strength at reference cycles (MPa):", 250.0)
            nref = ask("Reference cycles:", 1e6)
            exponent = ask("Basquin exponent:", 5.0)
            ultimate = ask("Ultimate tensile strength (MPa):", 800.0)
            factor = ask("Fatigue design factor:", 1.5)
            result = assess_bolt_fatigue_history(
                samples, bolt_index, tensile_area, shear_area, preload, kf, kfs,
                sref, nref, exponent, ultimate, factor)
            report = create_slider_fastener_fatigue_history_object(
                App.ActiveDocument, source, result)
            QtGui.QMessageBox.information(
                None, "WaxMold — Rainflow fatigue",
                "Status: {}\\nBolt: {}\\nRainflow cycles: {}\\nMiner damage: {:.6g}\\nReport: {}\\n\\n{}".format(
                    result["status"], bolt_index, len(result["rainflow_cycles"]),
                    result["fatigue_assessment"]["total_miner_damage"], report.Name,
                    result["limitations"]))
        except RuntimeError as exc:
            if str(exc) != "cancelled":
                QtGui.QMessageBox.warning(None, "WaxMold — Rainflow fatigue", str(exc))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Rainflow fatigue", str(exc))


Gui.addCommand("WaxMold_AssessSliderFastenerFatigueHistory", AssessSliderFastenerFatigueHistoryCommand())

class AnalyzeOpposingContactFacesCommand:
    def GetResources(self):
        return {
            "MenuText": "Analyze Opposing Contact Faces",
            "ToolTip": "Compare two selected triangulated CAD faces for sampled gap, interference and lateral mismatch",
            "Pixmap": os.path.join(_TOOL_ICON_DIR, "shape-validation.svg")
        }

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        try:
            selected_faces = []
            for selection_item in Gui.Selection.getSelectionEx():
                selected_object = selection_item.Object
                placement = getattr(selected_object, "Placement", App.Placement())
                for subobject in selection_item.SubObjects:
                    if hasattr(subobject, "tessellate") and hasattr(subobject, "Surface"):
                        selected_faces.append((subobject, placement, selected_object))
            if len(selected_faces) != 2:
                raise ValueError("Select exactly two CAD faces (Ctrl-click both faces).")
            (first_face, first_placement, first_object), (second_face, second_placement, second_object) = selected_faces
            def ask(label, default, minimum, maximum, decimals=4):
                value, accepted = QtGui.QInputDialog.getDouble(
                    None, "WaxMold — Opposing contact faces", label,
                    default, minimum, maximum, decimals)
                if not accepted:
                    raise RuntimeError("cancelled")
                return value
            default_normal = (0.0, 0.0, 1.0)
            surface = first_face.Surface
            if hasattr(surface, "Axis"):
                axis = first_placement.Rotation.multVec(surface.Axis)
                if axis.Length > 1e-9:
                    default_normal = (axis.x/axis.Length, axis.y/axis.Length, axis.z/axis.Length)
            nx = ask("Reference normal X (first face toward second):", default_normal[0], -1e6, 1e6, 6)
            ny = ask("Reference normal Y:", default_normal[1], -1e6, 1e6, 6)
            nz = ask("Reference normal Z:", default_normal[2], -1e6, 1e6, 6)
            normal_length = math.sqrt(nx*nx+ny*ny+nz*nz)
            if normal_length <= 1e-9:
                raise ValueError("Reference normal cannot be zero.")
            normal = (nx/normal_length, ny/normal_length, nz/normal_length)
            deflection = ask("Mesh tessellation deflection (mm):", 0.25, 0.001, 100.0, 3)
            maximum_gap = ask("Maximum absolute normal gap (mm):", 0.1, 0.0, 1e6, 4)
            maximum_lateral = ask("Maximum lateral nearest-point offset (mm):", 0.1, 0.0, 1e6, 4)
            default_gap_residual = max(0.001, maximum_gap*0.1)
            default_lateral_residual = max(0.001, maximum_lateral*0.1)
            gap_residual_tolerance = ask(
                "Maximum gap interpolation residual for adaptive CAD re-tessellation (mm):",
                default_gap_residual, 0.0, 1e6, 5)
            lateral_residual_tolerance = ask(
                "Maximum lateral interpolation residual for adaptive CAD re-tessellation (mm):",
                default_lateral_residual, 0.0, 1e6, 5)
            maximum_refinement_passes, accepted = QtGui.QInputDialog.getInt(
                None, "WaxMold — Adaptive contact mesh",
                "Maximum additional CAD re-tessellation passes (0–5):",
                2, 0, 5, 1)
            if not accepted:
                raise RuntimeError("cancelled")
            def tessellate_face(face, placement, current_deflection):
                vertices, triangles = face.tessellate(current_deflection)
                local_vertices = [(point.x, point.y, point.z) for point in vertices]
                def map_local_point(xyz):
                    mapped = placement.multVec(App.Vector(*xyz))
                    return (mapped.x, mapped.y, mapped.z)
                transformed = transform_contact_mesh_vertices(
                    local_vertices, triangles, map_local_point)
                return transformed["vertices_world_mm"], transformed["triangles"]
            adaptive_analysis = analyze_opposing_contact_meshes_adaptive(
                lambda current_deflection: tessellate_face(first_face, first_placement, current_deflection),
                lambda current_deflection: tessellate_face(second_face, second_placement, current_deflection),
                deflection, normal, maximum_gap, maximum_lateral,
                gap_residual_tolerance, lateral_residual_tolerance,
                maximum_refinement_passes=maximum_refinement_passes)
            result = adaptive_analysis["result"]
            refinement_plan = adaptive_analysis["refinement_plan"]
            final_deflection = adaptive_analysis["final_deflection_mm"]
            first_final_vertices, first_final_triangles = tessellate_face(
                first_face, first_placement, final_deflection)
            second_final_vertices, second_final_triangles = tessellate_face(
                second_face, second_placement, final_deflection)
            candidate_budget, accepted = QtGui.QInputDialog.getInt(
                None, "WaxMold — Mesh topology screening",
                "Maximum AABB candidate pairs per face for self-intersection screening:",
                200000, 1000, 2000000, 10000)
            if not accepted:
                raise RuntimeError("cancelled")
            first_self_intersection = analyze_triangle_mesh_self_intersections(
                first_final_vertices, first_final_triangles,
                maximum_candidate_pairs=candidate_budget)
            second_self_intersection = analyze_triangle_mesh_self_intersections(
                second_final_vertices, second_final_triangles,
                maximum_candidate_pairs=candidate_budget)
            first_boundary_analysis = analyze_triangle_mesh_boundaries(
                first_final_vertices, first_final_triangles)
            second_boundary_analysis = analyze_triangle_mesh_boundaries(
                second_final_vertices, second_final_triangles)
            shutoff_boundary_matching = match_shutoff_boundary_loops(
                first_boundary_analysis, second_boundary_analysis, normal,
                maximum_lateral_deviation_mm=maximum_lateral,
                maximum_normal_gap_mm=maximum_gap)
            minimum_land_width = ask(
                "Minimum shut-off land width for screening (mm):", 1.0, 0.0, 1e6, 3)
            def assess_face_lands(boundary_analysis, face_label,
                                  face_vertices, face_triangles):
                loops = boundary_analysis["closed_loops"]
                assessments, rejected_pairs = [], []
                for inner_index, inner_loop in enumerate(loops):
                    for outer_index, outer_loop in enumerate(loops):
                        if inner_index == outer_index:
                            continue
                        try:
                            assessment = analyze_shutoff_land_geometry(
                                inner_loop, outer_loop, normal,
                                planarity_tolerance_mm=max(0.01, final_deflection),
                                minimum_land_width_mm=minimum_land_width,
                                samples_per_edge=8)
                        except ValueError as exc:
                            rejected_pairs.append({
                                "inner_loop_index": inner_index,
                                "outer_loop_index": outer_index, "reason": str(exc)})
                            continue
                        continuity = analyze_shutoff_land_mesh_continuity(
                            face_vertices, face_triangles, boundary_analysis,
                            inner_loop, outer_loop, normal,
                            assessment["projected_land_area_mm2"],
                            planarity_tolerance_mm=max(0.01, final_deflection),
                            area_relative_tolerance=0.02)
                        assessments.append({
                            "face": face_label, "inner_loop_index": inner_index,
                            "outer_loop_index": outer_index,
                            "assessment": assessment,
                            "mesh_continuity": continuity})
                unique = {}
                for item in assessments:
                    key = tuple(sorted((item["inner_loop_index"], item["outer_loop_index"])))
                    if key not in unique:
                        unique[key] = item
                return {"assessments": list(unique.values()),
                        "rejected_candidate_pairs": rejected_pairs,
                        "closed_loop_count": len(loops),
                        "minimum_land_width_mm": minimum_land_width,
                        "method": "planar_nested_polygon_loop_pair_screen",
                        "is_exact_brep_analysis": False,
                        "mesh_continuity_method": "indexed_annular_boundary_edge_correspondence_projected_area_and_sweep_line_triangle_overlap_screen"}
            first_land_assessment = assess_face_lands(
                first_boundary_analysis, "first_face",
                first_final_vertices, first_final_triangles)
            second_land_assessment = assess_face_lands(
                second_boundary_analysis, "second_face",
                second_final_vertices, second_final_triangles)
            local_refinement = None
            if refinement_plan["flagged_triangle_count"]:
                answer = QtGui.QMessageBox.question(
                    None, "WaxMold — Local contact diagnostics",
                    "The refinement planner flagged {} source triangles. Run local "
                    "subdivision sampling against the opposing original mesh?".format(
                        refinement_plan["flagged_triangle_count"]),
                    QtGui.QMessageBox.Yes | QtGui.QMessageBox.No,
                    QtGui.QMessageBox.Yes)
                if answer == QtGui.QMessageBox.Yes:
                    local_level, accepted = QtGui.QInputDialog.getInt(
                        None, "WaxMold — Local contact diagnostics",
                        "Maximum local subdivision level (1–3):", 2, 1, 3, 1)
                    if not accepted:
                        raise RuntimeError("cancelled")
                    local_budget, accepted = QtGui.QInputDialog.getInt(
                        None, "WaxMold — Local contact diagnostics",
                        "Maximum generated child triangles:", 4000, 4, 20000, 100)
                    if not accepted:
                        raise RuntimeError("cancelled")
                    selected_recommendations = []
                    remaining_budget = local_budget
                    for recommendation in refinement_plan["recommendations"]:
                        level = min(recommendation["recommended_refinement_levels"],
                                    local_level)
                        cost = 4 ** level
                        if cost <= remaining_budget:
                            selected_recommendations.append(dict(
                                recommendation, recommended_refinement_levels=level))
                            remaining_budget -= cost
                    selected_plan = dict(
                        refinement_plan, recommendations=selected_recommendations)
                    local_refinement = refine_contact_gap_samples_locally(
                        result["gap_samples"], selected_plan,
                        maximum_generated_triangles=local_budget,
                        maximum_level=local_level,
                        maximum_absolute_gap_mm=maximum_gap,
                        maximum_lateral_offset_mm=maximum_lateral)
                    local_refinement["flagged_triangles_not_sampled"] = (
                        refinement_plan["flagged_triangle_count"] -
                        len(selected_recommendations))
            sample_groups = classify_contact_gap_samples(
                result["gap_samples"], maximum_gap, maximum_lateral)
            area_statistics = summarize_contact_gap_area(
                result["gap_samples"], maximum_gap, maximum_lateral)
            doc = App.ActiveDocument
            review_group = doc.addObject("App::DocumentObjectGroup", "ContactGapMap")
            review_group.Label = "WaxMold — Contact Gap Map"
            review_group.addProperty("App::PropertyString", "AnalysisStatus", "WaxMold")
            review_group.AnalysisStatus = result["surface_pair_status"]
            review_group.addProperty("App::PropertyString", "SelfIntersectionStatus", "WaxMold")
            self_intersection_count = (
                first_self_intersection["intersection_count"] +
                second_self_intersection["intersection_count"])
            review_group.SelfIntersectionStatus = (
                "self_intersections_detected" if self_intersection_count
                else "no_non_adjacent_intersections_detected")
            review_group.addProperty("App::PropertyString", "AnalysisMetadataJSON", "WaxMold")
            review_group.AnalysisMetadataJSON = json.dumps({
                "maximum_absolute_gap_mm": maximum_gap,
                "maximum_lateral_offset_mm": maximum_lateral,
                "reference_normal_world": list(normal),
                "selected_face_owners": [
                    {
                        "object_name": first_object.Name,
                        "object_label": first_object.Label,
                        "placement_base_mm": [first_placement.Base.x, first_placement.Base.y, first_placement.Base.z],
                        "placement_rotation_quaternion": list(first_placement.Rotation.Q)
                    },
                    {
                        "object_name": second_object.Name,
                        "object_label": second_object.Label,
                        "placement_base_mm": [second_placement.Base.x, second_placement.Base.y, second_placement.Base.z],
                        "placement_rotation_quaternion": list(second_placement.Rotation.Q)
                    }
                ],
                "mesh_coordinate_space": "world",
                "object_placement_applied_once": True,
                "tessellation_deflection_mm": adaptive_analysis["final_deflection_mm"],
                "sample_count": result["sample_count"],
                "classification_counts": {key: len(value) for key, value in sample_groups.items()},
                "area_statistics": area_statistics,
                "refinement_plan": refinement_plan,
                "local_mesh_diagnostic_refinement": (
                    None if local_refinement is None else {
                        key: value for key, value in local_refinement.items()
                        if key != "refined_samples"
                    }),
                "adaptive_retessellation": {key: value for key, value in adaptive_analysis.items() if key not in ("result", "refinement_plan")},
                "mesh_self_intersection_screening": {
                    "method": "sweep_aabb_broad_phase_3d_triangle_sat",
                    "maximum_candidate_pairs_per_face": candidate_budget,
                    "first_face": first_self_intersection,
                    "second_face": second_self_intersection,
                    "total_non_adjacent_intersections": self_intersection_count,
                    "is_exact_brep_proof": False
                },
                "boundary_loop_analysis": {
                    "first_face": first_boundary_analysis,
                    "second_face": second_boundary_analysis,
                    "method": "indexed_boundary_edge_graph_and_newell_polygon_area",
                    "is_exact_brep_boundary_proof": False
                },
                "shutoff_boundary_matching": shutoff_boundary_matching,
                "shutoff_land_assessment": {
                    "first_face": first_land_assessment,
                    "second_face": second_land_assessment,
                    "minimum_land_width_mm": minimum_land_width,
                    "is_exact_brep_analysis": False
                },
                "nearest_search_method": result["nearest_search_method"],
                "normal_ray_search_method": result["normal_ray_search_method"],
                "normal_ray_hit_count": result["normal_ray_hit_count"],
                "normal_ray_fallback_count": result["normal_ray_fallback_count"],
                "normal_ray_multiple_hit_sample_count": result["normal_ray_multiple_hit_sample_count"],
                "normal_ray_intersection_total_count": result["normal_ray_intersection_total_count"],
                "surface_pair_is_exact_proof": False
            }, sort_keys=True)
            created_map_objects = []
            try:
                import Points
                styles = {
                    "interference": ("Interference — red", (0.9, 0.08, 0.08)),
                    "within_tolerance": ("Within tolerance — green", (0.1, 0.75, 0.2)),
                    "excessive_gap": ("Excessive gap — amber", (1.0, 0.55, 0.05)),
                    "lateral_mismatch": ("Lateral mismatch — magenta", (0.75, 0.15, 0.8))
                }
                for category, points in sample_groups.items():
                    if not points:
                        continue
                    feature = doc.addObject("Points::Feature", "GapMap_" + category)
                    created_map_objects.append(feature.Name)
                    feature.Label = "Gap map — {} ({} samples)".format(styles[category][0], len(points))
                    feature.Points = Points.Points([App.Vector(*point) for point in points])
                    feature.ViewObject.PointColor = styles[category][1]
                    feature.ViewObject.PointSize = 7.0
                    review_group.addObject(feature)

                land_point_groups = {
                    "below_minimum": ("Shut-off land below minimum width — red", (0.95, 0.05, 0.05), []),
                    "at_or_above_minimum": ("Shut-off land at/above minimum width — green", (0.05, 0.8, 0.15), [])
                }
                for face_assessment in (first_land_assessment, second_land_assessment):
                    for candidate in face_assessment["assessments"]:
                        assessment = candidate["assessment"]
                        threshold = assessment["minimum_land_width_mm"]
                        for sample in assessment["width_samples"]:
                            category = ("below_minimum"
                                        if sample["width_mm"] < threshold
                                        else "at_or_above_minimum")
                            land_point_groups[category][2].append(
                                sample["source_point_world_mm"])
                for category, (label, color, points) in land_point_groups.items():
                    if not points:
                        continue
                    feature = doc.addObject(
                        "Points::Feature", "ShutoffLand_" + category)
                    created_map_objects.append(feature.Name)
                    feature.Label = "{} ({} samples)".format(label, len(points))
                    feature.Points = Points.Points(
                        [App.Vector(*point) for point in points])
                    feature.ViewObject.PointColor = color
                    feature.ViewObject.PointSize = 9.0
                    review_group.addObject(feature)
            except Exception:
                for object_name in reversed(created_map_objects):
                    if doc.getObject(object_name):
                        doc.removeObject(object_name)
                if doc.getObject(review_group.Name):
                    doc.removeObject(review_group.Name)
                raise
            doc.recompute()
            Gui.activeDocument().activeView().fitAll()
            lines = [
                "Status: {}".format(result["surface_pair_status"]),
                "Samples: {} ({} per triangle)".format(
                    result["sample_count"], result["samples_per_triangle"]),
                "Interpolated area classification (%): {}".format(
                    {key: round(value, 3) for key, value in
                     result["interpolated_area_statistics"]["classification_interpolated_area_percent"].items()}),
                "Area method: piecewise-linear barycentric clipping (not exact CAD surface classification)",
                "Adaptive CAD re-tessellation: {} after {} pass(es); final deflection {:.6g} mm".format(
                    adaptive_analysis["status"], len(adaptive_analysis["history"])-1,
                    adaptive_analysis["final_deflection_mm"]),
                "Refinement plan: {} ({} flagged triangles of {})".format(
                    refinement_plan["status"], refinement_plan["flagged_triangle_count"],
                    refinement_plan["triangle_count_analyzed"]),
                "Local diagnostic subdivision: {}".format(
                    "not requested" if local_refinement is None else
                    "{} child triangles / {} samples; {} flagged triangles deferred".format(
                        local_refinement["generated_triangle_count"],
                        local_refinement["refined_sample_count"],
                        local_refinement["flagged_triangles_not_sampled"])),
                "Adaptive pass history: {}".format(adaptive_analysis["history"]),
                "Refinement residual limits — gap / lateral: {:.6g} / {:.6g} mm".format(
                    gap_residual_tolerance, lateral_residual_tolerance),
                "Maximum interpolation residuals — gap / lateral: {:.6g} / {:.6g} mm".format(
                    result["interpolated_area_statistics"]["maximum_gap_interpolation_residual_mm"],
                    result["interpolated_area_statistics"]["maximum_lateral_interpolation_residual_mm"]),
                "Signed gap min / mean / max: {:.6f} / {:.6f} / {:.6f} mm".format(
                    result["minimum_signed_gap_mm"], result["mean_signed_gap_mm"],
                    result["maximum_signed_gap_mm"]),
                "Gap spread: {:.6f} mm".format(result["signed_gap_spread_mm"]),
                "95th percentile absolute gap: {:.6f} mm".format(result["p95_absolute_gap_mm"]),
                "Minimum-gap sample location: {}".format(result["minimum_gap_sample"]["source_point_world_mm"]),
                "Maximum-gap sample location: {}".format(result["maximum_gap_sample"]["source_point_world_mm"]),
                "Maximum nearest-surface distance: {:.6f} mm".format(
                    result["maximum_nearest_surface_distance_mm"]),
                "BVH triangle tests: {} (node visits: {})".format(
                    result["bvh_triangle_tests"], result["bvh_node_visits"]),
                "Normal-ray hit samples: {} | fallback samples: {}".format(
                    result["normal_ray_hit_count"], result["normal_ray_fallback_count"]),
                "Multiple-hit samples: {} | total distinct ray intersections: {}".format(
                    result["normal_ray_multiple_hit_sample_count"],
                    result["normal_ray_intersection_total_count"]),
                "All distinct ray intersections are retained per sample; closest absolute hit defines the primary gap.",
                "Nearest-projection fallback samples are tagged individually.",
                "Mesh self-intersections — first / second face: {} / {} (candidate pairs: {} / {})".format(
                    first_self_intersection["intersection_count"],
                    second_self_intersection["intersection_count"],
                    first_self_intersection["candidate_pair_count"],
                    second_self_intersection["candidate_pair_count"]),
                "Mesh self-intersection status: {}".format(
                    "WARNING — non-adjacent triangle intersections detected"
                    if self_intersection_count else "no non-adjacent intersections detected"),
                "Mesh self-intersection method: 3D triangle SAT after AABB sweep; indexed neighbours excluded.",
                "Mesh topology screen is tessellation-based, not an exact B-rep proof.",
                "Boundary loops — first / second face: {} / {}".format(
                    first_boundary_analysis["closed_loop_count"],
                    second_boundary_analysis["closed_loop_count"]),
                "Boundary status — first / second face: {} / {}".format(
                    first_boundary_analysis["status"], second_boundary_analysis["status"]),
                "Closed boundary perimeter — first / second: {:.6f} / {:.6f} mm".format(
                    first_boundary_analysis["total_closed_loop_perimeter_mm"],
                    second_boundary_analysis["total_closed_loop_perimeter_mm"]),
                "Boundary loops support shut-off review; nesting and exact CAD wire topology are not proven.",
                "Shut-off loop matching: {} ({} matched; {} mismatched; unmatched first / second: {} / {})".format(
                    shutoff_boundary_matching["status"],
                    shutoff_boundary_matching["matched_loop_count"],
                    shutoff_boundary_matching["boundary_mismatch_count"],
                    len(shutoff_boundary_matching["unmatched_first_loop_indices"]),
                    len(shutoff_boundary_matching["unmatched_second_loop_indices"])),
                "Maximum matched-loop lateral / normal deviation: {} / {} mm".format(
                    max((item["maximum_lateral_deviation_mm"]
                         for item in shutoff_boundary_matching["matches"]), default=0.0),
                    max((item["maximum_absolute_normal_gap_mm"]
                         for item in shutoff_boundary_matching["matches"]), default=0.0)),
                "Loop matching uses a global minimum-cost assignment over sampled contours; it is not exact CAD wire correspondence.",
                "Shut-off land candidates — first / second face: {} / {}".format(
                    len(first_land_assessment["assessments"]),
                    len(second_land_assessment["assessments"])),
                "Minimum sampled land width — first / second face: {} / {} mm".format(
                    min((item["assessment"]["minimum_sampled_width_mm"] for item in first_land_assessment["assessments"]), default=float("nan")),
                    min((item["assessment"]["minimum_sampled_width_mm"] for item in second_land_assessment["assessments"]), default=float("nan"))),
                "Width-qualified boundary length (mm), first / second face: {}".format(
                    [[{
                        "inner_mm": item["assessment"]["boundary_length_diagnostics"]["inner"]["width_qualified_length_mm"],
                        "outer_mm": item["assessment"]["boundary_length_diagnostics"]["outer"]["width_qualified_length_mm"],
                        "conservative_mm": item["assessment"]["conservative_width_qualified_boundary_length_mm"],
                        "deficient_sections": item["assessment"]["width_deficient_section_count"]
                    } for item in face_assessment["assessments"]]
                     for face_assessment in (first_land_assessment, second_land_assessment)]),
                "Deficient shut-off sections are discrete sampled runs; green/red points are classified individually by the configured width threshold.",
                "These are width-qualified boundary lengths, not actual sealing/contact lengths or leak-tightness predictions.",
                "Shut-off land mesh continuity — first / second face: {}".format(
                    [[{
                        "status": item["mesh_continuity"]["status"],
                        "overlap_pairs": item["mesh_continuity"]["projected_overlap_pair_count"],
                        "overlap_area_mm2": item["mesh_continuity"]["total_pairwise_projected_overlap_area_mm2"],
                        "relative_area_error": item["mesh_continuity"]["relative_projected_area_error"]
                    } for item in face_assessment["assessments"]]
                     for face_assessment in (first_land_assessment, second_land_assessment)]),
                "Projected facet overlap is checked with an X-sweep broad phase; zero detected overlap plus boundary topology and area agreement is still a tessellation screen, not exact CAD coverage.",
                "Maximum lateral offset: {:.6f} mm".format(
                    result["maximum_lateral_offset_mm"]),
                "Initial / final tessellation deflection: {:.4f} / {:.4f} mm".format(deflection, adaptive_analysis["final_deflection_mm"]),
                "Reference normal: ({:.5f}, {:.5f}, {:.5f})".format(*normal),
                "Adaptive mode re-tessellates the original selected CAD faces; it does not subdivide the old mesh.",
                adaptive_analysis["limitations"],
                "Sampled screening only — not exact intersection or contact FEA.",
                result["limitations"]
            ]
            message = "\n".join(lines)
            export_filters = (
                "VTK surface field (*.vtk);;CSV samples (*.csv);;Refinement plan CSV (*.csv)"
                + (";;Local refinement samples CSV (*.csv)" if local_refinement is not None else ""))
            export_filename, selected_filter = QtGui.QFileDialog.getSaveFileName(
                None, "WaxMold — Export contact gap field or samples",
                "ContactGapField.vtk", export_filters)
            if isinstance(export_filename, (tuple, list)):
                export_filename = export_filename[0]
            if export_filename:
                if export_filename.lower().endswith(".vtk") or "VTK" in str(selected_filter):
                    if not export_filename.lower().endswith(".vtk"):
                        export_filename += ".vtk"
                    field = contact_gap_field_vtk(result["gap_samples"])
                    with open(export_filename, "w", encoding="utf-8", newline="") as field_file:
                        field_file.write(field["vtk_text"])
                    lines.extend([
                        "VTK field exported: {}".format(export_filename),
                        "Field triangles / points: {} / {}".format(
                            field["triangle_count"], field["point_count"]),
                        "Maximum gap interpolation residual: {:.6g} mm".format(
                            field["maximum_gap_interpolation_residual_mm"]),
                        "Maximum lateral interpolation residual: {:.6g} mm".format(
                            field["maximum_lateral_interpolation_residual_mm"]),
                        "Piecewise-linear approximation; residual checks are not guaranteed error bounds."
                    ])
                elif "Local refinement samples CSV" in str(selected_filter):
                    if local_refinement is None:
                        raise ValueError("No local refinement samples are available to export.")
                    if not export_filename.lower().endswith(".csv"):
                        export_filename += ".csv"
                    local_csv = local_contact_gap_refinement_csv(local_refinement)
                    with open(export_filename, "w", encoding="utf-8", newline="") as local_file:
                        local_file.write(local_csv)
                    lines.append("Local refinement samples CSV exported: {}".format(export_filename))
                elif "Refinement plan CSV" in str(selected_filter):
                    if not export_filename.lower().endswith(".csv"):
                        export_filename += ".csv"
                    plan_csv = contact_gap_refinement_plan_csv(refinement_plan)
                    with open(export_filename, "w", encoding="utf-8", newline="") as plan_file:
                        plan_file.write(plan_csv)
                    lines.append("Refinement plan CSV exported: {}".format(export_filename))
                else:
                    if not export_filename.lower().endswith(".csv"):
                        export_filename += ".csv"
                    csv_content = contact_gap_samples_csv(
                        result["gap_samples"], maximum_gap, maximum_lateral)
                    with open(export_filename, "w", encoding="utf-8", newline="") as csv_file:
                        csv_file.write(csv_content)
                    lines.append("CSV sample data exported: {}".format(export_filename))
                message = "\\n".join(lines)
            if result["surface_pair_passed"]:
                QtGui.QMessageBox.information(None, "WaxMold — Contact surface pair", message)
            else:
                QtGui.QMessageBox.warning(None, "WaxMold — Contact surface pair", message)
        except RuntimeError as exc:
            if str(exc) != "cancelled":
                QtGui.QMessageBox.warning(None, "WaxMold — Contact surface pair", str(exc))
        except Exception as exc:
            QtGui.QMessageBox.warning(None, "WaxMold — Contact surface pair", str(exc))


Gui.addCommand("WaxMold_AnalyzeOpposingContactFaces", AnalyzeOpposingContactFacesCommand())
