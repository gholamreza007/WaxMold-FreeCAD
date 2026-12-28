import math
import csv
import io
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.slider_contact_mesh import (_build_triangle_bvh, _ray_triangle_bvh,
                                           _minimum_cost_rectangular_assignment,
                                           analyze_triangle_mesh_self_intersections,
                                           analyze_triangle_mesh_boundaries,
                                           analyze_shutoff_land_mesh_continuity,
                                           match_shutoff_boundary_loops,
                                           build_contact_springs_from_triangles,
                                           validate_contact_mesh_face_membership,
                                           validate_contact_mesh_boundary_correspondence,
                                           analyze_opposing_contact_meshes,
                                           classify_contact_gap_samples,
                                           summarize_contact_gap_area,
                                           contact_gap_samples_csv,
                                           contact_gap_field_vtk,
                                           summarize_contact_gap_interpolated_area,
                                           plan_contact_gap_mesh_refinement,
                                           contact_gap_refinement_plan_csv,
                                           analyze_opposing_contact_meshes_adaptive,
                                           refine_contact_gap_samples_locally,
                                           local_contact_gap_refinement_csv,
                                           transform_contact_mesh_vertices,
                                           analyze_flexible_joint_with_contact_mesh)
from WaxMold.slider_flexible_joint import _woodbury_solve, _solve_dense


class ContactSurfaceMeshTests(unittest.TestCase):
    def build(self, vertices, triangles, **kwargs):
        options = dict(origin_world_mm=(0, 0, 0), axis_u=(1, 0, 0),
                       axis_v=(0, 1, 0), normal=(0, 0, 1),
                       plate_length_x_mm=10, plate_length_y_mm=10)
        options.update(kwargs)
        return build_contact_springs_from_triangles(vertices, triangles, **options)

    def test_gap_samples_are_classified_by_configured_tolerances(self):
        samples = [
            {"signed_gap_mm": -0.2, "lateral_offset_mm": 0.0, "source_point_world_mm": (0, 0, 0)},
            {"signed_gap_mm": 0.05, "lateral_offset_mm": 0.0, "source_point_world_mm": (1, 0, 0)},
            {"signed_gap_mm": 0.3, "lateral_offset_mm": 0.0, "source_point_world_mm": (2, 0, 0)},
            {"signed_gap_mm": 0.0, "lateral_offset_mm": 0.2, "source_point_world_mm": (3, 0, 0)}]
        groups = classify_contact_gap_samples(samples, 0.1, 0.1)
        self.assertEqual(len(groups["interference"]), 1)
        self.assertEqual(len(groups["within_tolerance"]), 1)
        self.assertEqual(len(groups["excessive_gap"]), 1)
        self.assertEqual(len(groups["lateral_mismatch"]), 1)

    def test_gap_sample_lateral_mismatch_takes_precedence(self):
        samples = [{"signed_gap_mm": -1.0, "lateral_offset_mm": 0.5,
                    "source_point_world_mm": (0, 0, 0)}]
        groups = classify_contact_gap_samples(samples, 0.1, 0.1)
        self.assertEqual(len(groups["lateral_mismatch"]), 1)
        self.assertEqual(len(groups["interference"]), 0)

    def test_gap_sample_classifier_rejects_invalid_records_and_tolerances(self):
        with self.assertRaises(ValueError):
            classify_contact_gap_samples([{"signed_gap_mm": float("nan"),
                "lateral_offset_mm": 0.0, "source_point_world_mm": (0, 0, 0)}], 0.1, 0.1)
        with self.assertRaises(ValueError):
            classify_contact_gap_samples([], -0.1, 0.1)

    def test_two_triangles_recover_square_area_and_centroids(self):
        result = self.build([(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
                            [(0, 1, 2), (0, 2, 3)])
        self.assertEqual(result["triangle_count"], 2)
        self.assertAlmostEqual(result["total_contact_area_mm2"], 100.0)
        self.assertEqual(result["contact_positions_mm"],
                         [(20.0/3.0, 10.0/3.0), (10.0/3.0, 20.0/3.0)])
        self.assertEqual(result["contact_tributary_areas_mm2"], [50.0, 50.0])

    def test_true_three_dimensional_triangle_area_is_used(self):
        result = self.build([(0, 0, 0), (10, 0, 0), (0, 10, 10)],
                            [(0, 1, 2)], normal=(0, -1/math.sqrt(2), 1/math.sqrt(2)),
                            axis_v=(0, 1/math.sqrt(2), 1/math.sqrt(2)),
                            origin_world_mm=(0, 0, 0), plate_length_x_mm=10,
                            plate_length_y_mm=math.sqrt(200))
        self.assertAlmostEqual(result["total_contact_area_mm2"], 50.0*math.sqrt(2))

    def test_rotated_local_frame_projects_centroids(self):
        result = self.build([(0, 0, 0), (0, 10, 0), (-10, 10, 0), (-10, 0, 0)],
                            [(0, 1, 2), (0, 2, 3)],
                            origin_world_mm=(0, 0, 0), axis_u=(0, 1, 0),
                            axis_v=(-1, 0, 0), normal=(0, 0, 1))
        self.assertAlmostEqual(result["contact_positions_mm"][0][0], 20.0/3.0)
        self.assertAlmostEqual(result["contact_positions_mm"][0][1], 10.0/3.0)



    def test_global_loop_assignment_avoids_greedy_pairing_failure(self):
        # Greedy takes 1.0 first and is then forced to take 100.0.
        # The global assignment instead chooses 2.0 + 1.1.
        self.assertEqual(
            _minimum_cost_rectangular_assignment([[1.0, 2.0], [1.1, 100.0]]),
            [(0, 1), (1, 0)])

    def test_global_assignment_handles_rectangular_matrices(self):
        self.assertEqual(
            _minimum_cost_rectangular_assignment(
                [[8.0, 1.0, 4.0], [2.0, 7.0, 3.0]]),
            [(0, 1), (1, 0)])
        self.assertEqual(
            _minimum_cost_rectangular_assignment(
                [[8.0, 2.0], [1.0, 7.0], [4.0, 3.0]]),
            [(0, 1), (1, 0)])

    def test_global_assignment_rejects_invalid_cost_matrices(self):
        for matrix in ([[1.0], [1.0, 2.0]], [[float("nan")]], [[]]):
            with self.assertRaises(ValueError):
                _minimum_cost_rectangular_assignment(matrix)

    def test_shutoff_loop_matching_accepts_same_contour_with_normal_gap(self):
        first = analyze_triangle_mesh_boundaries(
            [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)],
            [(0, 1, 2), (0, 2, 3)])
        second = analyze_triangle_mesh_boundaries(
            [(0, 0, 0.2), (1, 0, 0.2), (1, 1, 0.2), (0, 1, 0.2)],
            [(0, 1, 2), (0, 2, 3)])
        result = match_shutoff_boundary_loops(
            first, second, (0, 0, 1),
            maximum_lateral_deviation_mm=0.01,
            maximum_normal_gap_mm=0.25)
        self.assertEqual(result["status"],
                         "all_boundary_loops_matched_within_tolerance")
        self.assertEqual(result["matched_loop_count"], 1)
        self.assertAlmostEqual(
            result["matches"][0]["maximum_lateral_deviation_mm"], 0.0)
        self.assertAlmostEqual(
            result["matches"][0]["maximum_absolute_normal_gap_mm"], 0.2)

    def test_shutoff_loop_matching_flags_contour_offset_and_unmatched_loops(self):
        first = analyze_triangle_mesh_boundaries(
            [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
             (3, 0, 0), (4, 0, 0), (3, 1, 0)],
            [(0, 1, 2), (0, 2, 3), (4, 5, 6)])
        second = analyze_triangle_mesh_boundaries(
            [(0.1, 0, 0.2), (1.1, 0, 0.2), (1.1, 1, 0.2), (0.1, 1, 0.2)],
            [(0, 1, 2), (0, 2, 3)])
        result = match_shutoff_boundary_loops(
            first, second, (0, 0, 1),
            maximum_lateral_deviation_mm=0.05,
            maximum_normal_gap_mm=0.25)
        self.assertEqual(result["status"], "unmatched_boundary_loops")
        self.assertEqual(result["matched_loop_count"], 1)
        self.assertEqual(result["boundary_mismatch_count"], 1)
        self.assertEqual(result["unmatched_first_loop_indices"], [1])

    def test_shutoff_loop_matching_rejects_invalid_tolerances_and_normal(self):
        empty = {"closed_loops": []}
        self.assertEqual(
            match_shutoff_boundary_loops(empty, empty, (0, 0, 1))["status"],
            "no_closed_boundary_loops")
        one_side = {"closed_loops": [{
            "points_world_mm": [(0, 0, 0), (1, 0, 0), (0, 1, 0)],
            "closed": True, "perimeter_mm": 3.41421356237}]}
        unmatched = match_shutoff_boundary_loops(
            one_side, empty, (0, 0, 1))
        self.assertEqual(unmatched["status"], "unmatched_boundary_loops")
        self.assertEqual(unmatched["unmatched_first_loop_indices"], [0])
        with self.assertRaises(ValueError):
            match_shutoff_boundary_loops(empty, empty, (0, 0, 2))
        with self.assertRaises(ValueError):
            match_shutoff_boundary_loops(
                empty, empty, (0, 0, 1), maximum_lateral_deviation_mm=-1.0)

    def test_mesh_boundary_analyzer_extracts_closed_square_loop(self):
        vertices = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
        result = analyze_triangle_mesh_boundaries(
            vertices, [(0, 1, 2), (0, 2, 3)])
        self.assertEqual(result["status"], "closed_boundary_loops")
        self.assertEqual(result["closed_loop_count"], 1)
        self.assertEqual(result["open_chain_count"], 0)
        self.assertAlmostEqual(result["closed_loops"][0]["perimeter_mm"], 4.0)
        self.assertAlmostEqual(
            result["closed_loops"][0]["enclosed_polygon_area_mm2"], 1.0)
        self.assertTrue(result["closed_loops"][0]["planarity_within_tolerance"])

    def test_mesh_boundary_analyzer_reports_multiple_components(self):
        vertices = [
            (0, 0, 0), (1, 0, 0), (0, 1, 0),
            (3, 0, 0), (4, 0, 0), (3, 1, 0)]
        result = analyze_triangle_mesh_boundaries(
            vertices, [(0, 1, 2), (3, 4, 5)])
        self.assertEqual(result["closed_loop_count"], 2)
        self.assertAlmostEqual(result["total_closed_loop_perimeter_mm"],
                               2*(2.0+math.sqrt(2.0)))

    def test_mesh_boundary_analyzer_flags_branching_vertex(self):
        vertices = [
            (0, 0, 0), (1, 0, 0), (0, 1, 0),
            (-1, 0, 0), (0, -1, 0)]
        result = analyze_triangle_mesh_boundaries(
            vertices, [(0, 1, 2), (0, 3, 4)])
        self.assertEqual(result["status"], "nonmanifold_edges_or_boundary_branches")
        self.assertIn(0, result["branch_vertex_indices"])

    def test_mesh_boundary_analyzer_validates_tolerance_and_geometry(self):
        with self.assertRaises(ValueError):
            analyze_triangle_mesh_boundaries(
                [(0, 0, 0), (1, 0, 0), (0, 1, 0)],
                [(0, 1, 2)], planarity_tolerance_mm=-1.0)
        with self.assertRaises(ValueError):
            analyze_triangle_mesh_boundaries(
                [(0, 0, 0), (1, 0, 0), (0, 1, 0)],
                [(0, 1, 8)])

    def test_mesh_self_intersection_detects_non_adjacent_crossing_triangles(self):
        vertices = [
            (0, 0, 0), (1, 0, 0), (0, 1, 0),
            (0.25, -0.2, -1), (0.25, 0.8, 1), (0.25, 0.8, -1)]
        result = analyze_triangle_mesh_self_intersections(
            vertices, [(0, 1, 2), (3, 4, 5)])
        self.assertEqual(result["intersection_count"], 1)
        self.assertEqual(result["status"], "self_intersections_detected")
        self.assertEqual(
            result["intersections"][0]["classification"],
            "non_adjacent_triangle_intersection")

    def test_mesh_self_intersection_detects_coplanar_overlap(self):
        vertices = [
            (0, 0, 0), (2, 0, 0), (0, 2, 0),
            (0.2, 0.2, 0), (1.2, 0.2, 0), (0.2, 1.2, 0)]
        result = analyze_triangle_mesh_self_intersections(
            vertices, [(0, 1, 2), (3, 4, 5)])
        self.assertEqual(result["intersection_count"], 1)

    def test_mesh_self_intersection_excludes_expected_topological_neighbours(self):
        vertices = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
        triangles = [(0, 1, 2), (0, 2, 3)]
        result = analyze_triangle_mesh_self_intersections(vertices, triangles)
        self.assertEqual(result["intersection_count"], 0)
        self.assertEqual(result["topological_neighbour_contact_count"], 0)
        included = analyze_triangle_mesh_self_intersections(
            vertices, triangles, include_topological_neighbors=True)
        self.assertEqual(included["intersection_count"], 0)
        self.assertEqual(included["topological_neighbour_contact_count"], 1)

    def test_mesh_self_intersection_rejects_pair_budget_and_invalid_input(self):
        vertices = [
            (0, 0, 0), (1, 0, 0), (0, 1, 0),
            (0, 0, 0), (1, 0, 0), (0, 1, 0)]
        with self.assertRaises(ValueError):
            analyze_triangle_mesh_self_intersections(
                vertices, [(0, 1, 2), (3, 4, 5)],
                maximum_candidate_pairs=0)
        expanded_vertices = vertices + [
            (0, 0, 0), (1, 0, 0), (0, 1, 0)]
        with self.assertRaises(ValueError):
            analyze_triangle_mesh_self_intersections(
                expanded_vertices, [(0, 1, 2), (3, 4, 5), (6, 7, 8)],
                maximum_candidate_pairs=1)

    def test_opposing_parallel_meshes_report_uniform_gap(self):
        first_vertices = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]
        second_vertices = [(0, 0, 0.2), (10, 0, 0.2),
                           (10, 10, 0.2), (0, 10, 0.2)]
        triangles = [(0, 1, 2), (0, 2, 3)]
        result = analyze_opposing_contact_meshes(
            first_vertices, triangles, second_vertices, triangles,
            (0, 0, 1), maximum_gap_mm=0.25, maximum_lateral_offset_mm=0.01)
        self.assertTrue(result["surface_pair_passed"])
        self.assertAlmostEqual(result["minimum_signed_gap_mm"], 0.2)
        self.assertAlmostEqual(result["maximum_signed_gap_mm"], 0.2)
        self.assertAlmostEqual(result["maximum_lateral_offset_mm"], 0.0)
        self.assertFalse(result["surface_pair_is_exact_proof"])

    def test_bidirectional_normal_ray_reports_normal_distance_on_tilted_face(self):
        source = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        target = [(-10, -10, 0), (10, -10, 2), (0, 10, 1)]
        result = analyze_opposing_contact_meshes(
            source, [(0, 1, 2)], target, [(0, 1, 2)],
            (0, 0, 1), maximum_gap_mm=1.1,
            maximum_lateral_offset_mm=0.01)
        first_samples = [row for row in result["gap_samples"]
                         if row["source_face"] == "first"]
        self.assertTrue(all(row["normal_ray_hit"] for row in first_samples))
        self.assertTrue(all(row["gap_measurement_method"] ==
                            "bidirectional_normal_ray_intersection"
                            for row in first_samples))
        self.assertAlmostEqual(first_samples[0]["signed_gap_mm"], 1.0, places=8)
        self.assertGreater(
            first_samples[0]["nearest_point_lateral_offset_mm"], 0.01)
        self.assertAlmostEqual(first_samples[0]["lateral_offset_mm"], 0.0)

    def test_normal_ray_miss_is_explicitly_tagged_as_nearest_projection_fallback(self):
        first = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        second = [(3, 0, 0.2), (4, 0, 0.2), (3, 1, 0.2)]
        result = analyze_opposing_contact_meshes(
            first, [(0, 1, 2)], second, [(0, 1, 2)],
            (0, 0, 1), maximum_gap_mm=0.3,
            maximum_lateral_offset_mm=5.0)
        first_samples = [row for row in result["gap_samples"]
                         if row["source_face"] == "first"]
        self.assertTrue(all(not row["normal_ray_hit"] for row in first_samples))
        self.assertTrue(all(row["gap_measurement_method"] ==
                            "nearest_point_projection_fallback_no_normal_ray_hit"
                            for row in first_samples))
        self.assertGreater(result["normal_ray_fallback_count"], 0)
        self.assertGreater(result["maximum_lateral_offset_mm"], 1.0)

    def test_normal_ray_reports_multiple_distinct_surface_layers(self):
        first = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        second = [
            (0, 0, 1), (1, 0, 1), (0, 1, 1),
            (0, 0, 2), (1, 0, 2), (0, 1, 2)]
        result = analyze_opposing_contact_meshes(
            first, [(0, 1, 2)], second, [(0, 1, 2), (3, 4, 5)],
            (0, 0, 1), maximum_gap_mm=2.1,
            maximum_lateral_offset_mm=0.01)
        first_samples = [row for row in result["gap_samples"]
                         if row["source_face"] == "first"]
        self.assertTrue(all(row["normal_ray_intersection_count"] == 2
                            for row in first_samples))
        self.assertTrue(all(row["normal_ray_multiple_hits"] for row in first_samples))
        self.assertAlmostEqual(first_samples[0]["normal_ray_intersections"][0]["signed_gap_mm"], 1.0)
        self.assertAlmostEqual(first_samples[0]["normal_ray_intersections"][1]["signed_gap_mm"], 2.0)
        self.assertEqual(result["normal_ray_multiple_hit_sample_count"], 7)
        self.assertGreater(result["normal_ray_intersection_total_count"], result["sample_count"])

    def test_ray_bvh_finds_nearest_forward_hit_and_rejects_behind_ray(self):
        triangles = [
            ((0, 0, 2), (1, 0, 2), (0, 1, 2)),
            ((0, 0, -1), (1, 0, -1), (0, 1, -1))]
        tree = _build_triangle_bvh(triangles, leaf_size=1)
        hit, parameter, _, tested = _ray_triangle_bvh(
            (0.2, 0.2, 0), (0, 0, 1), tree)
        self.assertEqual(hit, (0.2, 0.2, 2.0))
        self.assertAlmostEqual(parameter, 2.0)
        self.assertGreater(tested, 0)

    def test_gap_area_statistics_weight_unequal_triangles_by_area(self):
        samples = [
            {"signed_gap_mm": 0.2, "lateral_offset_mm": 0.0,
             "source_point_world_mm": (0, 0, 0),
             "source_triangle_area_mm2": 10.0},
            {"signed_gap_mm": -0.2, "lateral_offset_mm": 0.0,
             "source_point_world_mm": (1, 0, 0),
             "source_triangle_area_mm2": 30.0},
        ]
        result = summarize_contact_gap_area(samples, 0.1, 0.1)
        self.assertAlmostEqual(result["total_sampled_face_area_mm2"], 40.0/7.0)
        self.assertAlmostEqual(
            result["classification_sampled_area_percent"]["excessive_gap"], 25.0)
        self.assertAlmostEqual(
            result["classification_sampled_area_percent"]["interference"], 75.0)
        self.assertAlmostEqual(result["area_weighted_mean_signed_gap_mm"], -0.1)
        self.assertFalse(result["area_statistics_are_continuous_surface_proof"])

    def test_gap_area_statistics_reject_missing_or_invalid_triangle_area(self):
        with self.assertRaises(ValueError):
            summarize_contact_gap_area(
                [{"signed_gap_mm": 0.0, "lateral_offset_mm": 0.0,
                  "source_point_world_mm": (0, 0, 0)}], 0.1, 0.1)
        with self.assertRaises(ValueError):
            summarize_contact_gap_area(
                [{"signed_gap_mm": 0.0, "lateral_offset_mm": 0.0,
                  "source_point_world_mm": (0, 0, 0),
                  "source_triangle_area_mm2": 0.0}], 0.1, 0.1)

    def test_local_contact_refinement_resamples_flagged_triangles(self):
        first_vertices = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        second_vertices = [(0, 0, 0.2), (1, 0, 0.2), (0, 1, 0.2)]
        result = analyze_opposing_contact_meshes(
            first_vertices, [(0, 1, 2)], second_vertices, [(0, 1, 2)],
            (0, 0, 1), maximum_gap_mm=0.1, maximum_lateral_offset_mm=0.1)
        plan = {"recommendations": [{
            "source_face": "first", "source_triangle_index": 0,
            "recommended_refinement_levels": 1
        }]}
        refined = refine_contact_gap_samples_locally(
            result["gap_samples"], plan, maximum_generated_triangles=4)
        self.assertEqual(refined["status"], "locally_resampled")
        self.assertEqual(refined["generated_triangle_count"], 4)
        self.assertEqual(refined["refined_sample_count"], 28)
        self.assertEqual(refined["normal_ray_hit_count"], 28)
        self.assertEqual(refined["normal_ray_fallback_count"], 0)
        self.assertTrue(all(abs(row["signed_gap_mm"]-0.2) < 1e-12
                            for row in refined["refined_samples"]))
        self.assertTrue(all(row["source_face"] == "first"
                            for row in refined["refined_samples"]))
        self.assertTrue(all(row["normal_ray_hit"] for row in refined["refined_samples"]))
        self.assertTrue(all(row["gap_measurement_method"] ==
                            "bidirectional_normal_ray_intersection"
                            for row in refined["refined_samples"]))
        self.assertFalse(refined["cad_curvature_recovered"])

    def test_local_contact_refinement_csv_exports_sample_coordinates_and_metrics(self):
        analysis = analyze_opposing_contact_meshes(
            [(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)],
            [(0, 0, 0.2), (1, 0, 0.2), (0, 1, 0.2)], [(0, 1, 2)],
            (0, 0, 1))
        local = refine_contact_gap_samples_locally(
            analysis["gap_samples"], {"recommendations": [{
                "source_face": "first", "source_triangle_index": 0,
                "recommended_refinement_levels": 1
            }]}, maximum_generated_triangles=4)
        content = local_contact_gap_refinement_csv(local)
        rows = list(csv.reader(io.StringIO(content)))
        self.assertEqual(len(rows), 29)
        self.assertEqual(rows[0][0], "source_face")
        self.assertEqual(rows[1][0], "first")
        self.assertAlmostEqual(float(rows[1][14]), 0.2)
        self.assertEqual(rows[1][17], "excessive_gap")
        self.assertEqual(rows[0][18], "nearest_point_projection_signed_gap_mm")
        self.assertEqual(rows[1][20], "True")
        self.assertEqual(rows[1][24], "bidirectional_normal_ray_intersection")
        self.assertEqual(rows[1][25], "1")
        self.assertEqual(rows[1][26], "False")
        self.assertIn('"signed_gap_mm":0.2', rows[1][27])
        with self.assertRaises(ValueError):
            local_contact_gap_refinement_csv({"refined_samples": [{"source_face": "first"}]})

    def test_local_contact_refinement_enforces_budget_and_plan_references(self):
        result = analyze_opposing_contact_meshes(
            [(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)],
            [(0, 0, 0.2), (1, 0, 0.2), (0, 1, 0.2)], [(0, 1, 2)],
            (0, 0, 1))
        plan = {"recommendations": [{
            "source_face": "first", "source_triangle_index": 0,
            "recommended_refinement_levels": 2
        }]}
        with self.assertRaises(ValueError):
            refine_contact_gap_samples_locally(result["gap_samples"], plan,
                                                maximum_generated_triangles=15)
        with self.assertRaises(ValueError):
            refine_contact_gap_samples_locally(result["gap_samples"],
                {"recommendations": [{"source_face": "first",
                 "source_triangle_index": 99, "recommended_refinement_levels": 1}]})

    def test_opposing_meshes_detect_interference(self):
        first = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        second = [(0, 0, -0.2), (1, 0, -0.2), (0, 1, -0.2)]
        result = analyze_opposing_contact_meshes(
            first, [(0, 1, 2)], second, [(0, 1, 2)],
            (0, 0, 1), maximum_gap_mm=0.05, maximum_lateral_offset_mm=0.01)
        self.assertFalse(result["surface_pair_passed"])
        self.assertLess(result["minimum_signed_gap_mm"], 0.0)

    def test_opposing_meshes_detect_lateral_mismatch(self):
        first = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        second = [(2, 0, 0.01), (3, 0, 0.01), (2, 1, 0.01)]
        result = analyze_opposing_contact_meshes(
            first, [(0, 1, 2)], second, [(0, 1, 2)],
            (0, 0, 1), maximum_gap_mm=0.1, maximum_lateral_offset_mm=0.05)
        self.assertFalse(result["surface_pair_passed"])
        self.assertGreater(result["maximum_lateral_offset_mm"], 0.05)


    def test_opposing_mesh_screening_enforces_triangle_work_limit(self):
        vertices = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        with self.assertRaises(ValueError):
            analyze_opposing_contact_meshes(
                vertices, [(0, 1, 2)],
                [(0, 0, 0.1), (1, 0, 0.1), (0, 1, 0.1)],
                [(0, 1, 2)], (0, 0, 1), maximum_triangles_per_face=0)

    def test_opposing_surface_bvh_matches_brute_force_and_returns_gap_map(self):
        first = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]
        second = [(0, 0, 0.2), (10, 0, 0.2), (10, 10, 0.2), (0, 10, 0.2)]
        triangles = [(0, 1, 2), (0, 2, 3)]
        result = analyze_opposing_contact_meshes(
            first, triangles, second, triangles, (0, 0, 1),
            maximum_gap_mm=0.25, maximum_lateral_offset_mm=0.01)
        self.assertEqual(result["nearest_search_method"], "median_split_aabb_bvh")
        self.assertEqual(len(result["gap_samples"]), result["sample_count"])
        self.assertGreater(result["bvh_node_visits"], 0)
        self.assertGreater(result["bvh_triangle_tests"], 0)
        self.assertAlmostEqual(result["p95_absolute_gap_mm"], 0.2)
        self.assertAlmostEqual(
            result["area_statistics"]["total_sampled_face_area_mm2"], 200.0)
        self.assertAlmostEqual(
            result["area_statistics"]["classification_sampled_area_percent"]["within_tolerance"], 100.0)
        self.assertIn("source_point_world_mm", result["minimum_gap_sample"])
        for sample in result["gap_samples"]:
            self.assertAlmostEqual(sample["signed_gap_mm"], 0.2)
            self.assertEqual(len(sample["source_point_world_mm"]), 3)
            self.assertEqual(len(sample["nearest_point_world_mm"]), 3)

    def test_gap_samples_csv_contains_reproducible_numeric_rows_and_categories(self):
        import csv
        import io
        result = analyze_opposing_contact_meshes(
            [(0, 0, 0), (2, 0, 0), (0, 2, 0)], [(0, 1, 2)],
            [(0, 0, 0.2), (2, 0, 0.2), (0, 2, 0.2)], [(0, 1, 2)],
            (0, 0, 1), maximum_gap_mm=0.1, maximum_lateral_offset_mm=0.01)
        content = contact_gap_samples_csv(result["gap_samples"], 0.1, 0.01)
        rows = list(csv.DictReader(io.StringIO(content)))
        self.assertEqual(len(rows), result["sample_count"])
        self.assertEqual({row["source_face"] for row in rows}, {"first", "second"})
        self.assertTrue(all(row["classification"] == "excessive_gap" for row in rows))
        self.assertAlmostEqual(float(rows[0]["sample_area_attribution_mm2"]), 2.0/7.0)
        self.assertEqual(rows[0]["source_x_mm"], "0")

    def test_gap_samples_csv_rejects_malformed_records(self):
        with self.assertRaises(ValueError):
            contact_gap_samples_csv([{"source_triangle_area_mm2": -1}], 0.1, 0.1)



    def _synthetic_gap_samples(self, gaps, lateral):
        return [{
            "source_face": "first", "source_triangle_index": 0,
            "sample_index": index, "source_triangle_area_mm2": 6.0,
            "signed_gap_mm": gaps[index], "lateral_offset_mm": lateral[index],
            "nearest_distance_mm": abs(gaps[index])
        } for index in range(7)]

    def test_interpolated_area_clipping_handles_uniform_categories(self):
        within = self._synthetic_gap_samples([0.0]*7, [0.0]*7)
        excessive = self._synthetic_gap_samples([1.0]*7, [0.0]*7)
        interference = self._synthetic_gap_samples([-1.0]*7, [0.0]*7)
        lateral = self._synthetic_gap_samples([0.0]*7, [1.0]*7)
        for samples, expected in (
                (within, "within_tolerance"),
                (excessive, "excessive_gap"),
                (interference, "interference"),
                (lateral, "lateral_mismatch")):
            result = summarize_contact_gap_interpolated_area(samples, 0.2, 0.2)
            self.assertAlmostEqual(
                result["classification_interpolated_area_percent"][expected], 100.0)
            self.assertAlmostEqual(
                sum(result["classification_interpolated_area_percent"].values()), 100.0)

    def test_interpolated_area_clipping_partitions_mixed_linear_field(self):
        gaps = [-1.0, 1.0, 0.0, 0.0, 0.5, -0.5, 0.0]
        lateral = [0.0]*7
        result = summarize_contact_gap_interpolated_area(
            self._synthetic_gap_samples(gaps, lateral), 0.5, 0.1)
        percentages = result["classification_interpolated_area_percent"]
        self.assertAlmostEqual(sum(percentages.values()), 100.0, places=7)
        self.assertGreater(percentages["interference"], 0.0)
        self.assertGreater(percentages["excessive_gap"], 0.0)
        self.assertGreater(percentages["within_tolerance"], 0.0)
        self.assertEqual(
            result["area_partition_method"],
            "piecewise_linear_barycentric_half_plane_clipping")

    def test_interpolated_area_lateral_mismatch_has_precedence(self):
        gaps = [-1.0]*7
        lateral = [0.0, 1.0, 0.0, 0.5, 0.5, 0.0, 1.0/3.0]
        result = summarize_contact_gap_interpolated_area(
            self._synthetic_gap_samples(gaps, lateral), 0.2, 0.5)
        percentages = result["classification_interpolated_area_percent"]
        self.assertGreater(percentages["lateral_mismatch"], 0.0)
        self.assertLess(percentages["interference"], 100.0)
        self.assertAlmostEqual(sum(percentages.values()), 100.0, places=7)


    def test_interpolated_area_rejects_invalid_sample_identity(self):
        samples = self._synthetic_gap_samples([0.0]*7, [0.0]*7)
        samples[0]["source_face"] = "unknown"
        with self.assertRaises(ValueError):
            summarize_contact_gap_interpolated_area(samples, 0.2, 0.2)
        samples = self._synthetic_gap_samples([0.0]*7, [0.0]*7)
        samples[0]["source_triangle_index"] = 1.5
        with self.assertRaises(ValueError):
            summarize_contact_gap_interpolated_area(samples, 0.2, 0.2)

    def test_interpolated_area_rejects_incomplete_and_invalid_samples(self):
        samples = self._synthetic_gap_samples([0.0]*7, [0.0]*7)
        with self.assertRaises(ValueError):
            summarize_contact_gap_interpolated_area(samples[:-1], 0.2, 0.2)
        bad = [dict(row) for row in samples]
        bad[0]["source_triangle_area_mm2"] = 0.0
        with self.assertRaises(ValueError):
            summarize_contact_gap_interpolated_area(bad, 0.2, 0.2)

    def test_piecewise_linear_vtk_field_exports_triangles_and_interpolation_residuals(self):
        result = analyze_opposing_contact_meshes(
            [(0, 0, 0), (2, 0, 0), (0, 2, 0)], [(0, 1, 2)],
            [(0, 0, 0.2), (2, 0, 0.2), (0, 2, 0.2)], [(0, 1, 2)],
            (0, 0, 1), maximum_gap_mm=0.1, maximum_lateral_offset_mm=0.01)
        field = contact_gap_field_vtk(result["gap_samples"])
        vtk = field["vtk_text"]
        self.assertEqual(field["point_count"], 6)
        self.assertEqual(field["triangle_count"], 2)
        self.assertIn("DATASET POLYDATA", vtk)
        self.assertIn("SCALARS signed_gap_mm double 1", vtk)
        self.assertIn("SCALARS gap_midpoint_centroid_max_abs_residual_mm double 1", vtk)
        self.assertAlmostEqual(field["maximum_gap_interpolation_residual_mm"], 0.0)
        self.assertAlmostEqual(field["maximum_lateral_interpolation_residual_mm"], 0.0)
        self.assertFalse(field["field_is_exact_contact_solution"])

    def test_piecewise_linear_vtk_field_reports_nonlinear_sample_residual(self):
        result = analyze_opposing_contact_meshes(
            [(0, 0, 0), (2, 0, 0), (0, 2, 0)], [(0, 1, 2)],
            [(0, 0, 0.2), (2, 0, 0.2), (0, 2, 0.2)], [(0, 1, 2)],
            (0, 0, 1), maximum_gap_mm=0.1, maximum_lateral_offset_mm=0.01)
        samples = result["gap_samples"]
        samples[3]["signed_gap_mm"] += 0.05
        field = contact_gap_field_vtk(samples)
        self.assertAlmostEqual(field["maximum_gap_interpolation_residual_mm"], 0.05)

    def test_piecewise_linear_vtk_field_rejects_incomplete_or_duplicate_samples(self):
        result = analyze_opposing_contact_meshes(
            [(0, 0, 0), (2, 0, 0), (0, 2, 0)], [(0, 1, 2)],
            [(0, 0, 0.2), (2, 0, 0.2), (0, 2, 0.2)], [(0, 1, 2)],
            (0, 0, 1))
        samples = result["gap_samples"]
        with self.assertRaises(ValueError):
            contact_gap_field_vtk(samples[:-1])
        with self.assertRaises(ValueError):
            contact_gap_field_vtk(samples + [dict(samples[0])])

    def test_bvh_nearest_triangle_matches_brute_force_on_separated_triangles(self):
        from WaxMold.slider_contact_mesh import (_build_triangle_bvh, _nearest_triangle_bvh, _closest_point_on_triangle, _norm, _sub)
        triangles = [
            ((0, 0, 0), (1, 0, 0), (0, 1, 0)),
            ((5, 0, 0), (6, 0, 0), (5, 1, 0)),
            ((0, 5, 0), (1, 5, 0), (0, 6, 0)),
            ((5, 5, 0), (6, 5, 0), (5, 6, 0))]
        point = (4.8, 4.9, 0.4)
        tree = _build_triangle_bvh(triangles, leaf_size=1)
        nearest, distance, _, _ = _nearest_triangle_bvh(point, tree)
        brute = min((_closest_point_on_triangle(point, *tri) for tri in triangles),
                    key=lambda candidate: _norm(_sub(point, candidate)))
        self.assertAlmostEqual(distance, _norm(_sub(point, brute)))
        for actual, expected in zip(nearest, brute):
            self.assertAlmostEqual(actual, expected)
    def test_opposing_meshes_validate_inputs(self):
        with self.assertRaises(ValueError):
            analyze_opposing_contact_meshes(
                [(0, 0, 0)], [(0, 0, 0)], [(0, 0, 1)], [(0, 0, 0)],
                (0, 0, 2))

    def test_mesh_boundary_matches_cad_polyline_within_tolerance(self):
        mesh = self.build(
            [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
            [(0, 1, 2), (0, 2, 3)])
        cad_wire = [[(0, 0, 0), (10, 0, 0), (10, 10, 0),
                     (0, 10, 0), (0, 0, 0)]]
        result = validate_contact_mesh_boundary_correspondence(
            mesh["boundary_segments_world_mm"], cad_wire, tolerance_mm=1e-6)
        self.assertTrue(result["boundary_correspondence_passed"])
        self.assertAlmostEqual(result["mesh_boundary_length_mm"], 40.0)
        self.assertAlmostEqual(result["cad_boundary_length_mm"], 40.0)
        self.assertFalse(result["boundary_correspondence_is_exact_proof"])

    def test_mesh_boundary_detects_missing_cad_boundary_region(self):
        mesh = self.build(
            [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
            [(0, 1, 2), (0, 2, 3)])
        incomplete_wire = [[(0, 0, 0), (10, 0, 0), (10, 10, 0)]]
        result = validate_contact_mesh_boundary_correspondence(
            mesh["boundary_segments_world_mm"], incomplete_wire, tolerance_mm=0.1)
        self.assertFalse(result["boundary_correspondence_passed"])
        self.assertGreater(result["maximum_sampled_boundary_deviation_mm"], 0.1)

    def test_boundary_correspondence_rejects_invalid_tolerance(self):
        with self.assertRaises(ValueError):
            validate_contact_mesh_boundary_correspondence(
                [[(0, 0, 0), (1, 0, 0)]], [[(0, 0, 0), (1, 0, 0)]],
                tolerance_mm=0.0)

    def test_face_membership_checks_vertices_edges_and_centroids(self):
        vertices = [(0, 0, 0), (10, 0, 0), (0, 10, 0)]
        checked = []
        result = validate_contact_mesh_face_membership(
            vertices, [(0, 1, 2)],
            lambda point: checked.append(point) or True, tolerance_mm=0.001)
        self.assertEqual(result["face_membership_sample_count"], 13)
        self.assertEqual(len(checked), 13)
        self.assertFalse(result["face_membership_is_exact_proof"])

    def test_face_membership_rejects_triangle_outside_trimmed_face(self):
        vertices = [(0, 0, 0), (10, 0, 0), (0, 10, 0)]
        def inside(point):
            return point[0] + point[1] <= 8.0
        with self.assertRaisesRegex(ValueError, "outside the selected trimmed CAD face"):
            validate_contact_mesh_face_membership(vertices, [(0, 1, 2)], inside)

    def test_face_membership_reports_callback_failures(self):
        with self.assertRaisesRegex(ValueError, "classification failed"):
            validate_contact_mesh_face_membership(
                [(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)],
                lambda point: (_ for _ in ()).throw(RuntimeError("mock failure")))

    def test_rejects_nonplanar_contact_mesh(self):
        with self.assertRaises(ValueError):
            self.build([(1, 1, 0), (9, 1, 0), (5, 9, 0.2)], [(0, 1, 2)])

    def test_rejects_invalid_frame(self):
        with self.assertRaises(ValueError):
            self.build([(1, 1, 0), (9, 1, 0), (5, 9, 0)], [(0, 1, 2)],
                       axis_u=(2, 0, 0))

    def test_rejects_degenerate_and_invalid_triangles(self):
        vertices = [(1, 1, 0), (5, 5, 0), (9, 9, 0)]
        with self.assertRaises(ValueError):
            self.build(vertices, [(0, 1, 2)])
        with self.assertRaises(ValueError):
            self.build(vertices, [(0, 1, 8)])

    def test_rejects_triangle_centroid_outside_plate(self):
        with self.assertRaises(ValueError):
            self.build([(-5, 1, 0), (-2, 1, 0), (-3, 4, 0)], [(0, 1, 2)])

    def test_reference_face_area_is_checked_and_reported(self):
        result = self.build(
            [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
            [(0, 1, 2), (0, 2, 3)], reference_surface_area_mm2=100.0)
        self.assertEqual(result["reference_surface_area_mm2"], 100.0)
        self.assertAlmostEqual(result["area_error_percent"], 0.0)

    def test_rejects_mesh_that_does_not_cover_reference_face_area(self):
        with self.assertRaises(ValueError):
            self.build(
                [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
                [(0, 1, 2), (0, 2, 3)],
                reference_surface_area_mm2=90.0, area_relative_tolerance=0.02)

    def test_rejects_invalid_reference_area_tolerance(self):
        with self.assertRaises(ValueError):
            self.build([(1, 1, 0), (9, 1, 0), (5, 9, 0)], [(0, 1, 2)],
                       area_relative_tolerance=-0.1)

    def test_rejects_positive_area_overlap_between_distinct_facets(self):
        vertices = [(0, 0, 0), (7, 0, 0), (0, 7, 0),
                    (2, 2, 0), (9, 2, 0), (2, 9, 0)]
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.build(vertices, [(0, 1, 2), (3, 4, 5)])

    def test_allows_triangles_that_only_share_an_edge(self):
        result = self.build(
            [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
            [(0, 1, 2), (0, 2, 3)])
        self.assertEqual(result["triangle_count"], 2)

    def test_rejects_mixed_triangle_winding(self):
        vertices = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]
        with self.assertRaisesRegex(ValueError, "inconsistent triangle winding"):
            self.build(vertices, [(0, 1, 2), (0, 3, 2)])

    def test_accepts_consistent_globally_reversed_winding(self):
        result = self.build(
            [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
            [(2, 1, 0), (3, 2, 0)])
        self.assertEqual(result["triangle_winding"], "negative")
        self.assertTrue(result["triangle_winding_consistent"])

    def test_rejects_duplicate_facets_even_with_reversed_winding(self):
        vertices = [(1, 1, 0), (9, 1, 0), (5, 9, 0)]
        with self.assertRaises(ValueError):
            self.build(vertices, [(0, 1, 2), (2, 1, 0)])

    def test_rejects_nonmanifold_edge_shared_by_three_facets(self):
        vertices = [(1, 1, 0), (9, 1, 0), (5, 9, 0),
                    (5, 2, 0), (5, 8, 0)]
        with self.assertRaises(ValueError):
            self.build(vertices, [(0, 1, 2), (1, 0, 3), (0, 1, 4)])

    def test_rejects_fractional_triangle_indices(self):
        with self.assertRaises(ValueError):
            self.build([(1, 1, 0), (9, 1, 0), (5, 9, 0)], [(0, 1.5, 2)])

    def test_reports_boundary_components_and_triangle_quality(self):
        vertices = [(1, 1, 0), (4, 1, 0), (2.5, 3.598076211, 0),
                    (6, 6, 0), (9, 6, 0), (7.5, 8.598076211, 0)]
        result = self.build(vertices, [(0, 1, 2), (3, 4, 5)])
        self.assertEqual(result["boundary_edge_count"], 6)
        self.assertEqual(result["boundary_status"], "open_boundary_edges_present")
        self.assertEqual(result["connected_component_count"], 2)
        self.assertAlmostEqual(result["maximum_triangle_aspect_ratio"], 1.0, places=6)
        self.assertGreater(result["minimum_triangle_area_mm2"], 0.0)
        self.assertAlmostEqual(result["maximum_triangle_area_mm2"], 3.897114317, places=6)

    def test_dense_mesh_tangent_uses_modal_space_and_matches_direct_solution(self):
        diagonal = [2.0, 3.0]
        basis = [[1.0, 0.0], [0.0, 1.0], [1.0, 1.0],
                 [1.0, -1.0], [0.5, 0.3]]
        stiffness = [1.0, 2.0, 3.0, 4.0, 5.0]
        rhs = [3.0, 4.0]
        matrix = [[2.0, 0.0], [0.0, 3.0]]
        for row, k in zip(basis, stiffness):
            for i in range(2):
                for j in range(2):
                    matrix[i][j] += k*row[i]*row[j]
        expected = _solve_dense(matrix, rhs)
        actual = _woodbury_solve(diagonal, basis, stiffness, rhs)
        for a, b in zip(actual, expected):
            self.assertAlmostEqual(a, b, places=12)

    def test_mesh_adapter_runs_flexible_joint_solver_and_records_mesh(self):
        solver = dict(
            length_x_mm=10.0, length_y_mm=10.0, thickness_mm=2.0,
            elastic_modulus_gpa=200.0, poisson_ratio=0.3,
            total_separating_load_n=100.0, patch_width_x_mm=2.0,
            patch_width_y_mm=2.0,
            bolt_positions_mm=[(2, 2), (8, 2), (8, 8), (2, 8)],
            preload_each_n=1000.0, bolt_stiffness_each_n_mm=10000.0,
            member_stiffness_each_n_mm=20000.0,
            series_terms_x=6, series_terms_y=6, evaluation_grid=7)
        result = analyze_flexible_joint_with_contact_mesh(
            [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
            [(0, 1, 2), (0, 2, 3)], (0, 0, 0), (1, 0, 0),
            (0, 1, 0), (0, 0, 1), 10, 10, 0.5, 0.02, solver)
        self.assertEqual(result["contact_model"],
                         "area_weighted_distributed_compression_springs")
        self.assertEqual(result["contact_mesh"]["triangle_count"], 2)
        self.assertAlmostEqual(result["contact_mesh"]["total_contact_area_mm2"], 100.0)
        self.assertEqual(result["contact_spring_count"], 2)


    def test_refinement_planner_leaves_uniform_linear_triangle_unchanged(self):
        samples = self._synthetic_gap_samples([0.05]*7, [0.02]*7)
        result = plan_contact_gap_mesh_refinement(samples, 0.2, 0.1, 0.001, 0.001)
        self.assertEqual(result["status"], "no_refinement_flagged")
        self.assertEqual(result["flagged_triangle_count"], 0)
        self.assertFalse(result["is_geometry_refined"])

    def test_refinement_planner_flags_gap_nonlinearity_and_boundary_crossing(self):
        gaps = [0.0, 0.0, 0.0, 0.4, 0.0, 0.0, 0.2]
        samples = self._synthetic_gap_samples(gaps, [0.0]*7)
        result = plan_contact_gap_mesh_refinement(
            samples, 0.1, 0.1, 0.05, 0.05)
        self.assertEqual(result["flagged_triangle_count"], 1)
        reasons = result["recommendations"][0]["reasons"]
        self.assertIn("gap_nonlinearity", reasons)
        self.assertIn("classification_boundary_crossing", reasons)
        self.assertGreaterEqual(
            result["recommendations"][0]["recommended_refinement_levels"], 1)

    def test_refinement_planner_ranks_faces_and_rejects_incomplete_samples(self):
        first = self._synthetic_gap_samples([0.0, 0.0, 0.0, 0.3, 0.0, 0.0, 0.1], [0.0]*7)
        second = [dict(row, source_face="second", source_triangle_index=2)
                  for row in self._synthetic_gap_samples(
                      [0.0, 0.0, 0.0, 0.8, 0.0, 0.0, 0.2], [0.0]*7)]
        result = plan_contact_gap_mesh_refinement(
            first+second, 0.1, 0.1, 0.02, 0.02)
        self.assertEqual(result["recommendations"][0]["source_face"], "second")
        with self.assertRaises(ValueError):
            plan_contact_gap_mesh_refinement(first[:-1], 0.1, 0.1, 0.02, 0.02)

    def test_refinement_planner_validates_limits_and_budget(self):
        samples = self._synthetic_gap_samples([0.0, 0.0, 0.0, 0.4, 0.0, 0.0, 0.2], [0.0]*7)
        with self.assertRaises(ValueError):
            plan_contact_gap_mesh_refinement(samples, -0.1, 0.1, 0.01, 0.01)
        with self.assertRaises(ValueError):
            plan_contact_gap_mesh_refinement(samples, 0.1, 0.1, 0.01, 0.01,
                                             maximum_flagged_triangles=0)


    def test_refinement_plan_csv_exports_ranked_recommendations(self):
        samples = self._synthetic_gap_samples(
            [0.0, 0.0, 0.0, 0.4, 0.0, 0.0, 0.2], [0.0]*7)
        plan = plan_contact_gap_mesh_refinement(
            samples, 0.1, 0.1, 0.05, 0.05)
        content = contact_gap_refinement_plan_csv(plan)
        import csv
        import io
        rows = list(csv.DictReader(io.StringIO(content)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_face"], "first")
        self.assertEqual(rows[0]["source_triangle_index"], "0")
        self.assertIn("gap_nonlinearity", rows[0]["reasons"])

    def test_refinement_plan_csv_rejects_duplicate_or_invalid_rows(self):
        plan = {"recommendations": [
            {"source_face": "first", "source_triangle_index": 0,
             "maximum_gap_residual_mm": 0.1, "maximum_lateral_residual_mm": 0.0,
             "priority_score": 2.0, "recommended_refinement_levels": 2,
             "reasons": ["gap_nonlinearity"]},
            {"source_face": "first", "source_triangle_index": 0,
             "maximum_gap_residual_mm": 0.1, "maximum_lateral_residual_mm": 0.0,
             "priority_score": 2.0, "recommended_refinement_levels": 2,
             "reasons": ["gap_nonlinearity"]}]}
        with self.assertRaises(ValueError):
            contact_gap_refinement_plan_csv(plan)
        with self.assertRaises(ValueError):
            contact_gap_refinement_plan_csv({"recommendations": [
                {"source_face": "first", "source_triangle_index": 0,
                 "maximum_gap_residual_mm": float("nan"),
                 "maximum_lateral_residual_mm": 0.0, "priority_score": 1.0,
                 "recommended_refinement_levels": 1, "reasons": ["bad"]}]})


    def test_adaptive_cad_retessellation_converges_after_refinement(self):
        source_vertices = [(0, 0, 0), (10, 0, 0), (0, 10, 0)]
        source_triangles = [(0, 1, 2)]
        calls = []
        def source_tessellator(deflection):
            calls.append(("source", deflection))
            return source_vertices, source_triangles
        def opposing_tessellator(deflection):
            calls.append(("opposing", deflection))
            if deflection > 0.15:
                return ([(2, 2, 1), (3, 2, 1), (2, 3, 1)], [(0, 1, 2)])
            return ([(0, 0, 1), (10, 0, 1), (0, 10, 1)], [(0, 1, 2)])
        result = analyze_opposing_contact_meshes_adaptive(
            source_tessellator, opposing_tessellator, 0.2, (0, 0, 1),
            maximum_gap_mm=2.0, maximum_lateral_offset_mm=2.0,
            gap_residual_tolerance_mm=0.001,
            lateral_residual_tolerance_mm=0.001,
            maximum_refinement_passes=3)
        self.assertTrue(result["converged"])
        self.assertEqual(result["status"], "converged")
        self.assertEqual(len(result["history"]), 3)
        self.assertAlmostEqual(result["history"][0]["tessellation_deflection_mm"], 0.2)
        self.assertAlmostEqual(result["history"][1]["tessellation_deflection_mm"], 0.1)
        self.assertAlmostEqual(result["history"][2]["tessellation_deflection_mm"], 0.05)
        self.assertTrue(result["history"][2]["inter_pass_metrics_stable"])
        self.assertEqual(len(calls), 6)
        self.assertEqual(result["method"],
                         "iterative_original_cad_face_retessellation_with_residual_and_interpass_checks")

    def test_adaptive_cad_retessellation_reports_iteration_limit(self):
        vertices = [(0, 0, 0), (10, 0, 0), (0, 10, 0)]
        triangles = [(0, 1, 2)]
        source = lambda deflection: (vertices, triangles)
        target = lambda deflection: ([(2, 2, 1), (3, 2, 1), (2, 3, 1)], triangles)
        result = analyze_opposing_contact_meshes_adaptive(
            source, target, 0.2, (0, 0, 1), maximum_gap_mm=2.0,
            maximum_lateral_offset_mm=2.0, gap_residual_tolerance_mm=0.0,
            lateral_residual_tolerance_mm=0.0, maximum_refinement_passes=1)
        self.assertFalse(result["converged"])
        self.assertEqual(result["status"], "maximum_refinement_passes_reached")
        self.assertEqual(len(result["history"]), 2)

    def test_adaptive_cad_retessellation_validates_controls_and_callbacks(self):
        vertices = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        triangles = [(0, 1, 2)]
        tessellator = lambda deflection: (vertices, triangles)
        with self.assertRaises(ValueError):
            analyze_opposing_contact_meshes_adaptive(
                tessellator, tessellator, 0.1, (0, 0, 1),
                deflection_reduction_factor=1.0)
        with self.assertRaises(ValueError):
            analyze_opposing_contact_meshes_adaptive(
                tessellator, tessellator, 0.1, (0, 0, 1),
                maximum_refinement_passes=9)
        with self.assertRaises(ValueError):
            analyze_opposing_contact_meshes_adaptive(
                tessellator, None, 0.1, (0, 0, 1))
        with self.assertRaises(ValueError):
            analyze_opposing_contact_meshes_adaptive(
                lambda deflection: (_ for _ in ()).throw(RuntimeError("CAD failure")),
                tessellator, 0.1, (0, 0, 1))


    def test_adaptive_cad_retessellation_requires_interpass_comparison(self):
        vertices = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        triangles = [(0, 1, 2)]
        tessellator = lambda deflection: (vertices, triangles)
        result = analyze_opposing_contact_meshes_adaptive(
            tessellator, lambda d: ([(0, 0, 1), (1, 0, 1), (0, 1, 1)], triangles),
            0.1, (0, 0, 1), maximum_gap_mm=2.0, maximum_lateral_offset_mm=1.0,
            maximum_refinement_passes=0)
        self.assertFalse(result["converged"])
        self.assertEqual(result["status"], "insufficient_passes_for_comparison")
        self.assertIsNone(result["history"][0]["maximum_gap_metric_change_mm"])

    def test_adaptive_cad_retessellation_validates_area_stability_tolerance(self):
        vertices = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        triangles = [(0, 1, 2)]
        tessellator = lambda deflection: (vertices, triangles)
        with self.assertRaises(ValueError):
            analyze_opposing_contact_meshes_adaptive(
                tessellator, tessellator, 0.1, (0, 0, 1),
                area_fraction_change_tolerance_percentage_points=-1.0)


    def test_contact_mesh_object_placement_transform_preserves_topology(self):
        vertices = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        result = transform_contact_mesh_vertices(
            vertices, [(0, 1, 2)],
            lambda point: (point[0]+10, point[1]-3, point[2]+5))
        self.assertEqual(result["vertices_world_mm"],
                         [(10.0, -3.0, 5.0), (11.0, -3.0, 5.0),
                          (10.0, -2.0, 5.0)])
        self.assertEqual(result["triangles"], [(0, 1, 2)])
        self.assertEqual(result["coordinate_space"], "world")
        self.assertTrue(result["placement_transform_applied"])

    def test_contact_mesh_object_placement_transform_rejects_invalid_data(self):
        with self.assertRaises(ValueError):
            transform_contact_mesh_vertices([(0, 0, 0)], [(0, 1, 2)], lambda p: p)
        with self.assertRaises(ValueError):
            transform_contact_mesh_vertices([(0, 0, 0)], [], lambda p: p)
        with self.assertRaises(ValueError):
            transform_contact_mesh_vertices([(0, 0, 0)], [(0, 0, 0)], lambda p: p)
        with self.assertRaises(ValueError):
            transform_contact_mesh_vertices([(0, 0, 0)], [(0, 0, 0)],
                                            lambda p: (float("nan"), 0, 0))
        with self.assertRaises(ValueError):
            transform_contact_mesh_vertices([(0, 0, 0)], [(0, 0, 0)],
                                            lambda p: (_ for _ in ()).throw(RuntimeError("bad")))


    def test_shutoff_land_reports_nested_loop_width_and_area(self):
        from WaxMold.slider_contact_mesh import analyze_shutoff_land_geometry
        def loop(points):
            perimeter = sum(math.dist(points[i], points[(i+1) % len(points)])
                            for i in range(len(points)))
            return {"closed": True, "points_world_mm": points,
                    "perimeter_mm": perimeter}
        outer = loop([(0,0,0), (10,0,0), (10,10,0), (0,10,0)])
        inner = loop([(2,2,0), (8,2,0), (8,8,0), (2,8,0)])
        result = analyze_shutoff_land_geometry(inner, outer, (0,0,1),
                                                minimum_land_width_mm=1.5)
        self.assertEqual(result["status"], "geometry_within_configured_width")
        self.assertAlmostEqual(result["minimum_sampled_width_mm"], 2.0)
        self.assertAlmostEqual(result["projected_land_area_mm2"], 64.0)
        self.assertGreater(result["width_sample_count"], 0)
        self.assertFalse(result["is_continuous_minimum_width_proof"])

    def test_shutoff_land_reports_width_qualified_length_and_deficient_sections(self):
        from WaxMold.slider_contact_mesh import analyze_shutoff_land_geometry
        def loop(points):
            perimeter = sum(math.dist(points[i], points[(i+1) % len(points)])
                            for i in range(len(points)))
            return {"closed": True, "points_world_mm": points,
                    "perimeter_mm": perimeter}
        outer = loop([(0,0,0), (10,0,0), (10,10,0), (0,10,0)])
        inner = loop([(1,1,0), (9,1,0), (9,8,0), (1,8,0)])
        result = analyze_shutoff_land_geometry(
            inner, outer, (0,0,1), minimum_land_width_mm=1.5,
            samples_per_edge=4)
        inner_stats = result["boundary_length_diagnostics"]["inner"]
        outer_stats = result["boundary_length_diagnostics"]["outer"]
        self.assertAlmostEqual(inner_stats["total_boundary_length_mm"], 30.0)
        self.assertAlmostEqual(inner_stats["width_qualified_length_mm"], 6.0)
        self.assertAlmostEqual(inner_stats["width_deficient_length_mm"], 24.0)
        self.assertEqual(inner_stats["deficient_section_count"], 1)
        self.assertAlmostEqual(outer_stats["width_qualified_length_mm"], 12.5)
        self.assertAlmostEqual(
            result["conservative_width_qualified_boundary_length_mm"], 6.0)
        self.assertEqual(result["width_deficient_section_count"], 2)
        section = result["width_deficient_sections"][0]
        self.assertGreater(section["length_mm"], 0.0)
        self.assertLess(section["minimum_sampled_width_mm"], 1.5)
        self.assertFalse(inner_stats["is_continuous_length_proof"])

    def test_shutoff_land_detects_narrow_width_and_rejects_non_nested_loops(self):
        from WaxMold.slider_contact_mesh import analyze_shutoff_land_geometry
        def loop(points):
            return {"closed": True, "points_world_mm": points,
                    "perimeter_mm": 1.0}
        outer = loop([(0,0,0), (10,0,0), (10,10,0), (0,10,0)])
        narrow = loop([(1,1,0), (9,1,0), (9,9,0), (1,9,0)])
        result = analyze_shutoff_land_geometry(narrow, outer, (0,0,1),
                                                minimum_land_width_mm=1.5)
        self.assertEqual(result["status"], "minimum_width_below_configured_limit")
        outside = loop([(11,1,0), (12,1,0), (12,2,0), (11,2,0)])
        with self.assertRaises(ValueError):
            analyze_shutoff_land_geometry(outside, outer, (0,0,1))

    def test_shutoff_land_rejects_crossing_and_nonplanar_boundaries(self):
        from WaxMold.slider_contact_mesh import analyze_shutoff_land_geometry
        def loop(points):
            return {"closed": True, "points_world_mm": points,
                    "perimeter_mm": 1.0}
        outer = loop([(0,0,0), (10,0,0), (10,10,0), (0,10,0)])
        crossing = loop([(2,2,0), (12,2,0), (8,8,0), (2,8,0)])
        with self.assertRaises(ValueError):
            analyze_shutoff_land_geometry(crossing, outer, (0,0,1))
        nonplanar = loop([(2,2,0), (8,2,0), (8,8,0.2), (2,8,0)])
        with self.assertRaises(ValueError):
            analyze_shutoff_land_geometry(nonplanar, outer, (0,0,1),
                                          planarity_tolerance_mm=0.05)

    def test_shutoff_land_rejects_invalid_sampling_and_normal(self):
        from WaxMold.slider_contact_mesh import analyze_shutoff_land_geometry
        def loop(points):
            return {"closed": True, "points_world_mm": points,
                    "perimeter_mm": 1.0}
        outer = loop([(0,0,0), (10,0,0), (10,10,0), (0,10,0)])
        inner = loop([(2,2,0), (8,2,0), (8,8,0), (2,8,0)])
        with self.assertRaises(ValueError):
            analyze_shutoff_land_geometry(inner, outer, (0,0,2))
        with self.assertRaises(ValueError):
            analyze_shutoff_land_geometry(inner, outer, (0,0,1),
                                          samples_per_edge=0)


    def test_shutoff_land_exposes_world_coordinates_for_width_map(self):
        from WaxMold.slider_contact_mesh import analyze_shutoff_land_geometry
        def loop(points):
            return {"closed": True, "points_world_mm": points,
                    "perimeter_mm": 1.0}
        outer = loop([(0,0,0), (10,0,0), (10,10,0), (0,10,0)])
        inner = loop([(2,2,0), (8,2,0), (8,8,0), (2,8,0)])
        result = analyze_shutoff_land_geometry(
            inner, outer, (0,0,1), minimum_land_width_mm=2.0,
            samples_per_edge=4)
        self.assertEqual(result["width_sample_count"], 32)
        self.assertEqual(len(result["width_samples"]), 32)
        self.assertTrue(all(sample["width_mm"] >= 0.0
                            for sample in result["width_samples"]))
        self.assertTrue(all(len(sample["source_point_world_mm"]) == 3
                            for sample in result["width_samples"]))
        self.assertTrue(all(len(sample["nearest_opposing_boundary_point_world_mm"]) == 3
                            for sample in result["width_samples"]))
        self.assertTrue(all(abs(sample["source_point_world_mm"][2]) < 1e-12
                            for sample in result["width_samples"]))


    def test_shutoff_land_mesh_continuity_accepts_connected_annulus(self):
        vertices = [(0,0,0), (10,0,0), (10,10,0), (0,10,0),
                    (2,2,0), (8,2,0), (8,8,0), (2,8,0)]
        triangles = [(0,1,5), (0,5,4), (1,2,6), (1,6,5),
                     (2,3,7), (2,7,6), (3,0,4), (3,4,7)]
        boundary = analyze_triangle_mesh_boundaries(vertices, triangles)
        self.assertEqual(boundary["closed_loop_count"], 2)
        outer = max(boundary["closed_loops"],
                    key=lambda item: item["enclosed_polygon_area_mm2"])
        inner = min(boundary["closed_loops"],
                    key=lambda item: item["enclosed_polygon_area_mm2"])
        result = analyze_shutoff_land_mesh_continuity(
            vertices, triangles, boundary, inner, outer, (0,0,1), 64.0)
        self.assertEqual(result["status"], "annular_mesh_screen_pass")
        self.assertEqual(result["connected_component_count"], 1)
        self.assertTrue(result["selected_inner_outer_loops_match_mesh_boundary"])
        self.assertAlmostEqual(result["projected_triangle_area_mm2"], 64.0)
        self.assertEqual(result["projected_overlap_pair_count"], 0)
        self.assertEqual(result["projected_triangle_overlap_status"],
                         "no_positive_area_overlap_detected")

    def test_shutoff_land_mesh_continuity_detects_projected_overlap(self):
        vertices = [(0,0,0), (10,0,0), (10,10,0), (0,10,0),
                    (2,2,0), (8,2,0), (8,8,0), (2,8,0),
                    (0,0,0), (10,0,0), (10,10,0)]
        triangles = [(0,1,5), (0,5,4), (1,2,6), (1,6,5),
                     (2,3,7), (2,7,6), (3,0,4), (3,4,7),
                     (8,9,10)]
        boundary = analyze_triangle_mesh_boundaries(vertices, triangles)
        outer = max(boundary["closed_loops"],
                    key=lambda item: item["enclosed_polygon_area_mm2"])
        inner = min(boundary["closed_loops"],
                    key=lambda item: item["enclosed_polygon_area_mm2"])
        result = analyze_shutoff_land_mesh_continuity(
            vertices, triangles, boundary, inner, outer, (0,0,1), 64.0)
        self.assertGreater(result["projected_overlap_pair_count"], 0)
        self.assertEqual(result["projected_triangle_overlap_status"],
                         "positive_area_overlap_detected")
        self.assertGreater(result["total_pairwise_projected_overlap_area_mm2"], 0.0)

    def test_shutoff_land_mesh_continuity_requires_exact_boundary_edges(self):
        vertices = [(0,0,0), (10,0,0), (10,10,0), (0,10,0),
                    (2,2,0), (8,2,0), (8,8,0), (2,8,0)]
        triangles = [(0,1,5), (0,5,4), (1,2,6), (1,6,5),
                     (2,3,7), (2,7,6), (3,0,4), (3,4,7)]
        boundary = analyze_triangle_mesh_boundaries(vertices, triangles)
        outer = max(boundary["closed_loops"],
                    key=lambda item: item["enclosed_polygon_area_mm2"])
        inner = min(boundary["closed_loops"],
                    key=lambda item: item["enclosed_polygon_area_mm2"])
        forged_inner = dict(inner)
        ids = list(inner["vertex_indices"])
        forged_inner["vertex_indices"] = [ids[0], ids[2], ids[1], *ids[3:]]
        result = analyze_shutoff_land_mesh_continuity(
            vertices, triangles, boundary, forged_inner, outer, (0,0,1), 64.0)
        self.assertTrue(result["selected_inner_outer_loops_match_mesh_boundary"])
        self.assertFalse(result["selected_loop_edge_sets_match_mesh_boundary"])
        self.assertEqual(result["status"], "unexpected_boundary_topology")

    def test_shutoff_land_mesh_continuity_detects_area_mismatch(self):
        vertices = [(0,0,0), (10,0,0), (10,10,0), (0,10,0),
                    (2,2,0), (8,2,0), (8,8,0), (2,8,0)]
        triangles = [(0,1,5), (0,5,4), (1,2,6), (1,6,5),
                     (2,3,7), (2,7,6), (3,0,4), (3,4,7)]
        boundary = analyze_triangle_mesh_boundaries(vertices, triangles)
        outer = max(boundary["closed_loops"],
                    key=lambda item: item["enclosed_polygon_area_mm2"])
        inner = min(boundary["closed_loops"],
                    key=lambda item: item["enclosed_polygon_area_mm2"])
        result = analyze_shutoff_land_mesh_continuity(
            vertices, triangles, boundary, inner, outer, (0,0,1), 60.0,
            area_relative_tolerance=0.02)
        self.assertEqual(result["status"], "mesh_area_mismatch")
        self.assertAlmostEqual(result["relative_projected_area_error"], 4.0/60.0)

    def test_shutoff_land_mesh_continuity_detects_disconnected_component(self):
        vertices = [(0,0,0), (10,0,0), (10,10,0), (0,10,0),
                    (2,2,0), (8,2,0), (8,8,0), (2,8,0),
                    (20,20,0), (21,20,0), (20,21,0)]
        triangles = [(0,1,5), (0,5,4), (1,2,6), (1,6,5),
                     (2,3,7), (2,7,6), (3,0,4), (3,4,7),
                     (8,9,10)]
        boundary = analyze_triangle_mesh_boundaries(vertices, triangles)
        outer = max(boundary["closed_loops"],
                    key=lambda item: item["enclosed_polygon_area_mm2"])
        inner = min(boundary["closed_loops"],
                    key=lambda item: item["enclosed_polygon_area_mm2"])
        result = analyze_shutoff_land_mesh_continuity(
            vertices, triangles, boundary, inner, outer, (0,0,1), 64.0)
        self.assertEqual(result["status"], "disconnected_mesh")
        self.assertEqual(result["connected_component_count"], 2)


if __name__ == "__main__":
    unittest.main()