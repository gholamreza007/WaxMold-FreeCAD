"""Tests for overlap-volume conservative tetrahedral field remapping."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.conservative_tetra_remap import (
    tetrahedron_volume, tetrahedron_intersection_volume,
    conservative_remap_element_density, make_conservative_element_density_provider,
)
from WaxMold.msh_field_data import MshFieldDataset


class ConservativeTetraRemapTests(unittest.TestCase):
    def setUp(self):
        self.base = ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1))

    def test_intersection_identical_and_contained(self):
        inner = ((0.1, 0.1, 0.1), (0.2, 0.1, 0.1),
                 (0.1, 0.2, 0.1), (0.1, 0.1, 0.2))
        self.assertAlmostEqual(
            tetrahedron_intersection_volume(self.base, self.base), 1 / 6, places=12)
        self.assertAlmostEqual(
            tetrahedron_intersection_volume(self.base, inner),
            tetrahedron_volume(inner), places=12)

    def test_intersection_disjoint_and_face_touching(self):
        disjoint = tuple((x + 2, y, z) for x, y, z in self.base)
        touching = ((0, 0, 0), (0, 1, 0), (1, 0, 0), (0, 0, -1))
        self.assertEqual(tetrahedron_intersection_volume(self.base, disjoint), 0.0)
        self.assertEqual(tetrahedron_intersection_volume(self.base, touching), 0.0)

    def test_intersection_is_translation_invariant(self):
        shift = 1e8
        moved = tuple(tuple(v + shift for v in point) for point in self.base)
        self.assertAlmostEqual(
            tetrahedron_intersection_volume(moved, moved), 1 / 6, places=10)

    def _partition(self):
        nodes = {
            1: (0, 0, 0), 2: (1, 0, 0), 3: (0, 1, 0), 4: (0, 0, 1),
            5: (0.5, 0, 0), 6: (0.25, 0.25, 0.25),
        }
        old_elements = {1: (1, 5, 3, 4), 2: (5, 2, 3, 4)}
        new_elements = {
            10: (6, 2, 3, 4), 11: (1, 6, 3, 4),
            12: (1, 2, 6, 4), 13: (1, 2, 3, 6),
        }
        dataset = MshFieldDataset(
            "ElementData", ("MassDensity",), (0.0,), (0, 1, 2),
            {1: (2.0,), 2: (8.0,)})
        return nodes, old_elements, new_elements, dataset

    def test_piecewise_constant_density_is_conservatively_remapped(self):
        nodes, old_elements, new_elements, dataset = self._partition()
        report = conservative_remap_element_density(
            dataset, [1, 2], [10, 11, 12, 13],
            nodes, old_elements, nodes, new_elements)
        self.assertEqual(report.status, "conservative_remap_completed")
        self.assertEqual(report.positive_intersection_count, 6)
        self.assertAlmostEqual(report.source_region_volume, 1 / 6, places=12)
        self.assertAlmostEqual(report.replacement_region_volume, 1 / 6, places=12)
        self.assertAlmostEqual(report.component_source_integrals[0],
                               report.component_replacement_integrals[0], places=12)
        self.assertEqual(set(report.inserted_element_values), {10, 11, 12, 13})
        self.assertTrue(all(2.0 - 1e-10 <= value[0] <= 8.0 + 1e-10
                            for value in report.inserted_element_values.values()), repr(report.to_dict()))

    def test_incomplete_replacement_coverage_is_rejected(self):
        nodes, old_elements, _, dataset = self._partition()
        partial = {20: (1, 5, 3, 4)}
        with self.assertRaisesRegex(ValueError, "does not fully cover"):
            conservative_remap_element_density(
                dataset, [1, 2], [20], nodes, old_elements, nodes, partial)

    def test_overlapping_source_mesh_is_rejected(self):
        nodes, old_elements, new_elements, dataset = self._partition()
        overlapping = dict(old_elements)
        overlapping[3] = (1, 2, 3, 4)
        values = MshFieldDataset(
            "ElementData", ("rho",), (0.0,), (0, 1, 3),
            {1: (2.0,), 2: (8.0,), 3: (1.0,)})
        with self.assertRaisesRegex(ValueError, "Source repair region contains overlapping"):
            conservative_remap_element_density(
                values, [1, 2, 3], [10, 11, 12, 13],
                nodes, overlapping, nodes, new_elements)

    def test_quadratic_tetrahedra_are_not_silently_linearized(self):
        nodes, old_elements, new_elements, dataset = self._partition()
        quadratic = {1: old_elements[1] + (2, 3, 4, 5, 6, 1)}
        with self.assertRaisesRegex(NotImplementedError, "linear tetrahedra"):
            conservative_remap_element_density(
                dataset, [1], [10, 11, 12, 13],
                nodes, quadratic, nodes, new_elements)


    def test_provider_factory_supplies_complete_elementdata_transfer(self):
        nodes, old_elements, new_elements, dataset = self._partition()
        provider = make_conservative_element_density_provider([dataset.dataset_key])
        transfer = provider(
            datasets=[dataset], source_nodes=nodes, source_elements=old_elements,
            merged_nodes=nodes, merged_elements=new_elements,
            retained_element_tags=set(), inserted_element_tags=set(new_elements))
        self.assertEqual(set(transfer["inserted_element_values"]), {dataset.dataset_key})
        self.assertEqual(set(transfer["inserted_element_values"][dataset.dataset_key]), set(new_elements))
        report = transfer["conservative_remap_reports"][dataset.dataset_key]
        self.assertEqual(report["status"], "conservative_remap_completed")

    def test_provider_factory_refuses_unselected_datasets(self):
        nodes, old_elements, new_elements, dataset = self._partition()
        provider = make_conservative_element_density_provider(["wrong-key"])
        with self.assertRaisesRegex(ValueError, "exact dataset-key coverage"):
            provider(
                datasets=[dataset], source_nodes=nodes, source_elements=old_elements,
                merged_nodes=nodes, merged_elements=new_elements,
                retained_element_tags=set(), inserted_element_tags=set(new_elements))

    def test_invalid_component_vectors_are_rejected(self):
        nodes, old_elements, new_elements, _ = self._partition()
        bad = MshFieldDataset(
            "ElementData", ("rho",), (0.0,), (0, 1, 2),
            {1: (2.0,), 2: (8.0, 9.0)})
        with self.assertRaisesRegex(ValueError, "inconsistent components"):
            conservative_remap_element_density(
                bad, [1, 2], [10, 11, 12, 13],
                nodes, old_elements, nodes, new_elements)


if __name__ == "__main__":
    unittest.main()
