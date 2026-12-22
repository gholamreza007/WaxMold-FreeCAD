"""Tests for consistent L2 projection of continuous P1 nodal fields."""
import os
import sys
import unittest
import math

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.nodal_l2_projection import project_nodal_l2, make_nodal_l2_projection_provider
from WaxMold.msh_field_data import MshFieldDataset


class NodalL2ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {1:(0,0,0), 2:(1,0,0), 3:(0,1,0), 4:(0,0,1)}
        self.elements = {10:(1,2,3,4)}
        self.targets = {**self.nodes, 5:(0.25,0.25,0.25)}
        self.refined = {
            20:(5,2,3,4), 21:(1,5,3,4),
            22:(1,2,5,4), 23:(1,2,3,5),
        }

    def dataset(self):
        values = {}
        for tag, (x,y,z) in self.nodes.items():
            f = 2.0 + 3*x - 4*y + 5*z
            values[tag] = (f, 2*f)
        return MshFieldDataset("NodeData", ("Affine",), (0.0,), (0,2,4), values)

    def test_projection_reproduces_affine_field_exactly_on_refinement(self):
        values, report = project_nodal_l2(
            self.dataset(), [5], self.nodes, self.elements, self.targets, self.refined,
            constrained_node_tags=[1,2,3,4])
        x,y,z = self.targets[5]
        expected = 2.0 + 3*x - 4*y + 5*z
        self.assertAlmostEqual(values[5][0], expected, places=10)
        self.assertAlmostEqual(values[5][1], 2*expected, places=10)
        self.assertEqual(report.status, "consistent_l2_projection_completed")
        self.assertGreater(report.intersection_pair_count, 0)
        self.assertLessEqual(report.maximum_intersection_volume_relative_error, 1e-8)
        self.assertLess(report.relative_linear_residual, 1e-10)
        self.assertLess(report.relative_l2_error_by_component[0], 1e-10)
        self.assertLess(report.maximum_constrained_boundary_error, 1e-12)
        self.assertEqual(report.overshoot_node_count, 0)
        self.assertLess(report.relative_l2_error_by_component[0], 1e-10)
        self.assertLess(report.maximum_constrained_boundary_error, 1e-12)
        self.assertEqual(report.overshoot_node_count, 0)

    def test_solver_residual_is_relative_for_small_magnitude_fields(self):
        base = self.dataset()
        scaled = MshFieldDataset(
            "NodeData", ("tiny",), base.real_tags, base.integer_tags,
            {tag: tuple(value * 1e-20 for value in vector)
             for tag, vector in base.values.items()})
        values, report = project_nodal_l2(
            scaled, [5], self.nodes, self.elements, self.targets, self.refined,
            constrained_node_tags=[1,2,3,4])
        expected = 2.0 + 3*0.25 - 4*0.25 + 5*0.25
        self.assertAlmostEqual(values[5][0] / 1e-20, expected, places=9)
        self.assertLess(report.relative_linear_residual, 1e-10)

    def test_constant_field_is_preserved(self):
        base = self.dataset()
        constant = MshFieldDataset("NodeData", ("constant",), (0.0,), (0,1,4),
                                   {tag:(7.5,) for tag in self.nodes})
        values, _ = project_nodal_l2(
            constant, [5], self.nodes, self.elements, self.targets, self.refined,
            constrained_node_tags=[1,2,3,4])
        self.assertAlmostEqual(values[5][0], 7.5, places=11)

    def test_projection_crosses_multiple_source_cell_interfaces(self):
        source_nodes = {**self.nodes, 5:(0.25,0.25,0.25)}
        source_elements = {
            10:(5,2,3,4), 11:(1,5,3,4),
            12:(1,2,5,4), 13:(1,2,3,5),
        }
        target_nodes = {**self.nodes, 6:(0.2,0.2,0.2)}
        target_elements = {
            20:(6,2,3,4), 21:(1,6,3,4),
            22:(1,2,6,4), 23:(1,2,3,6),
        }
        source_values = {}
        for tag, (x,y,z) in source_nodes.items():
            source_values[tag] = (2.0 + 3*x - 4*y + 5*z,)
        source_values[5] = (18.0,)  # continuous but non-affine piecewise-linear peak
        field = MshFieldDataset("NodeData", ("crossing",), (0.0,), (0,1,5), source_values)
        values, report = project_nodal_l2(
            field, [6], source_nodes, source_elements, target_nodes, target_elements,
            constrained_node_tags=[1,2,3,4])
        self.assertTrue(math.isfinite(values[6][0]))
        self.assertEqual(report.status, "consistent_l2_projection_completed")
        self.assertGreater(report.relative_l2_error_by_component[0], 0.0)
        self.assertGreater(report.maximum_nodal_projection_error, 0.0)
        self.assertLess(report.maximum_constrained_boundary_error, 1e-10)
    def test_rejects_target_region_outside_source_coverage(self):
        source_nodes = {**self.nodes, 5:(0,0,-1), 6:(0.5,0,0)}
        source_elements = {10:(1,2,3,4), 11:(1,3,2,5)}
        field = MshFieldDataset("NodeData", ("u",), (0.0,), (0,1,5),
                                {tag:(float(tag),) for tag in source_nodes})
        target_nodes = {**source_nodes, 7:(0.2,0.2,0.2)}
        target_elements = {20:(7,1,2,5)}
        with self.assertRaisesRegex(ValueError, "fully cover"):
            project_nodal_l2(field, [7], source_nodes, source_elements,
                             target_nodes, target_elements, constrained_node_tags=[1,2,5])

    def test_rejects_positive_volume_overlap_in_source_region(self):
        elements = {10:(1,2,3,4), 11:(1,2,3,4)}
        with self.assertRaisesRegex(ValueError, "Source repair region contains"):
            project_nodal_l2(self.dataset(), [5], self.nodes, elements,
                             self.targets, self.refined, constrained_node_tags=[1,2,3,4])

    def test_rejects_positive_volume_overlap_in_target_region(self):
        targets = {20:self.refined[20], 21:self.refined[20]}
        with self.assertRaisesRegex(ValueError, "Target repair region contains"):
            project_nodal_l2(self.dataset(), [5], self.nodes, self.elements,
                             self.targets, targets, constrained_node_tags=[2,3,4])
    def test_rejects_quadratic_target_cells(self):
        with self.assertRaisesRegex(ValueError, "linear four-node"):
            project_nodal_l2(self.dataset(), [5], self.nodes, self.elements,
                             self.targets, {20:self.refined[20]+(1,2,3,4,5,6)})

    def test_provider_returns_projected_inserted_node_values(self):
        dataset = self.dataset()
        provider = make_nodal_l2_projection_provider([dataset.dataset_key])
        result = provider(datasets=[dataset], source_nodes=self.nodes,
                          source_elements=self.elements, merged_nodes=self.targets,
                          merged_elements=self.refined, retained_node_tags={1,2,3,4},
                          inserted_node_tags={5})
        self.assertEqual(set(result["inserted_node_values"][dataset.dataset_key]), {5})
        self.assertEqual(result["nodal_l2_projection_reports"][dataset.dataset_key]["status"],
                         "consistent_l2_projection_completed")


if __name__ == "__main__":
    unittest.main()
