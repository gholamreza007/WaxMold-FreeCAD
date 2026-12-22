"""Tests for piecewise-linear continuous NodeData interpolation."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.linear_nodal_remap import (
    tetrahedron_barycentric_coordinates,
    interpolate_nodal_dataset,
    make_linear_nodal_field_provider,
)
from WaxMold.msh_field_data import MshFieldDataset


class LinearNodalRemapTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {
            1: (0.0, 0.0, 0.0),
            2: (1.0, 0.0, 0.0),
            3: (0.0, 1.0, 0.0),
            4: (0.0, 0.0, 1.0),
        }
        self.elements = {10: (1, 2, 3, 4)}
        self.targets = {20: (0.2, 0.3, 0.1), 21: (0.1, 0.1, 0.1)}

    def _dataset(self):
        values = {}
        for tag, (x, y, z) in self.nodes.items():
            f = 2.0 + 3.0*x - 4.0*y + 5.0*z
            values[tag] = (f, 2*f, -f, f + 7.0)
        return MshFieldDataset(
            "NodeData", ("AffineVectorTensor",), (0.0,), (0, 4, 4), values)

    def test_barycentric_coordinates_reconstruct_affine_point(self):
        point = (0.2, 0.3, 0.1)
        weights = tetrahedron_barycentric_coordinates(
            point, tuple(self.nodes[i] for i in (1, 2, 3, 4)))
        reconstructed = tuple(
            sum(weights[j] * self.nodes[j+1][axis] for j in range(4))
            for axis in range(3))
        for actual, expected in zip(reconstructed, point):
            self.assertAlmostEqual(actual, expected, places=12)
        self.assertAlmostEqual(sum(weights), 1.0, places=12)

    def test_affine_vector_and_tensor_components_interpolate_exactly(self):
        dataset = self._dataset()
        values, report = interpolate_nodal_dataset(
            dataset, [20, 21], self.nodes, self.elements, self.targets)
        for tag, (x, y, z) in self.targets.items():
            f = 2.0 + 3.0*x - 4.0*y + 5.0*z
            self.assertEqual(len(values[tag]), 4)
            for actual, expected in zip(values[tag], (f, 2*f, -f, f+7.0)):
                self.assertAlmostEqual(actual, expected, places=12)
        self.assertEqual(report.status, "linear_nodal_interpolation_completed")
        self.assertEqual(report.component_count, 4)

    def test_target_outside_source_coverage_is_rejected(self):
        dataset = self._dataset()
        with self.assertRaisesRegex(ValueError, "outside the source"):
            interpolate_nodal_dataset(
                dataset, [30], self.nodes, self.elements,
                {30: (0.8, 0.8, 0.8)})

    def test_shared_interface_with_inconsistent_values_is_rejected(self):
        nodes = {
            1: (0, 0, 0), 2: (1, 0, 0), 3: (0, 1, 0), 4: (0, 0, 1),
            5: (0, 0, -1),
            6: (0, 0, 0), 7: (1, 0, 0), 8: (0, 1, 0),
        }
        elements = {1: (1, 2, 3, 4), 2: (6, 8, 7, 5)}
        field = {
            1: (0.0,), 2: (0.0,), 3: (0.0,), 4: (0.0,),
            6: (10.0,), 7: (10.0,), 8: (10.0,), 5: (10.0,),
        }
        dataset = MshFieldDataset(
            "NodeData", ("discontinuous",), (0.0,), (0, 1, 8), field)
        with self.assertRaisesRegex(ValueError, "discontinuous or ambiguous"):
            interpolate_nodal_dataset(
                dataset, [20], nodes, elements, {20: (0.2, 0.2, 0.0)},
                value_tolerance=1e-12)

    def test_provider_factory_supplies_exact_new_node_values(self):
        dataset = self._dataset()
        provider = make_linear_nodal_field_provider([dataset.dataset_key])
        result = provider(
            datasets=[dataset], source_nodes=self.nodes,
            source_elements=self.elements, merged_nodes=self.targets,
            merged_elements={}, retained_node_tags=set(),
            inserted_node_tags=set(self.targets), inserted_element_tags=set())
        self.assertEqual(set(result["inserted_node_values"]), {dataset.dataset_key})
        self.assertEqual(set(result["inserted_node_values"][dataset.dataset_key]), {20, 21})
        self.assertEqual(
            result["nodal_interpolation_reports"][dataset.dataset_key]["evidence_level"],
            "piecewise_linear_nodal_interpolation_not_conservative")

    def test_provider_refuses_mixed_or_unselected_associations(self):
        dataset = self._dataset()
        element_dataset = MshFieldDataset(
            "ElementData", ("density",), (0.0,), (0, 1, 1), {10: (1.0,)})
        provider = make_linear_nodal_field_provider(
            [dataset.dataset_key, element_dataset.dataset_key])
        with self.assertRaisesRegex(NotImplementedError, "NodeData only"):
            provider(
                datasets=[dataset, element_dataset], source_nodes=self.nodes,
                source_elements=self.elements, merged_nodes=self.targets,
                merged_elements={}, retained_node_tags=set(),
                inserted_node_tags=set(self.targets), inserted_element_tags=set())

    def test_quadratic_source_tetrahedron_is_rejected(self):
        dataset = self._dataset()
        quadratic = {10: self.elements[10] + (5, 6, 7, 8, 9, 10)}
        with self.assertRaisesRegex(NotImplementedError, "four-node"):
            interpolate_nodal_dataset(
                dataset, [20], self.nodes, quadratic, self.targets)


if __name__ == "__main__":
    unittest.main()
