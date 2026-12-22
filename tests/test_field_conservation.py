"""Tests for explicit conservative field-integral balance contracts."""
import os, sys, unittest
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from WaxMold.field_conservation import FieldConservationSpec, audit_field_conservation
from WaxMold.msh_field_data import MshFieldDataset


class FieldConservationTests(unittest.TestCase):
    def setUp(self):
        self.spec = FieldConservationSpec("dataset-A", "mass", "kg", "solver cell integration",
                                          absolute_tolerance=1e-10, relative_tolerance=1e-8)

    def payload(self, source=None, replacement=None, components=1):
        return {"dataset-A": {
            "component_count": components,
            "source_element_integrals": source if source is not None else {1: (2.0,), 2: (3.0,)},
            "replacement_element_integrals": replacement if replacement is not None else {10: (1.5,), 11: (3.5,)},
        }}

    def test_balanced_scalar_integral_passes(self):
        result = audit_field_conservation([self.spec], [1, 2], [10, 11], self.payload())
        self.assertEqual(result[0]["status"], "balance_passed")
        self.assertEqual(result[0]["source_total"], [5.0])
        self.assertEqual(result[0]["replacement_total"], [5.0])

    def test_balanced_vector_integral_passes_componentwise(self):
        payload = self.payload({1: (2, 4), 2: (3, 6)}, {10: (5, 10)}, 2)
        result = audit_field_conservation([self.spec], [1, 2], [10], payload)
        self.assertEqual(result[0]["source_total"], [5.0, 10.0])

    def test_imbalance_fails_closed(self):
        payload = self.payload(replacement={10: (1.5,), 11: (3.6,)})
        with self.assertRaisesRegex(ValueError, "failed integral balance"):
            audit_field_conservation([self.spec], [1, 2], [10, 11], payload)

    def test_exact_source_and_replacement_coverage_required(self):
        payload = self.payload(source={1: (5.0,)})
        with self.assertRaisesRegex(ValueError, "exactly cover"):
            audit_field_conservation([self.spec], [1, 2], [10, 11], payload)

    def test_nonfinite_integrals_rejected(self):
        payload = self.payload(source={1: (float("nan"),), 2: (3.0,)})
        with self.assertRaisesRegex(ValueError, "non-finite"):
            audit_field_conservation([self.spec], [1, 2], [10, 11], payload)

    def test_missing_dataset_or_extra_dataset_rejected(self):
        with self.assertRaisesRegex(ValueError, "exactly match"):
            audit_field_conservation([self.spec], [1, 2], [10, 11], {})

    def test_missing_spec_does_not_claim_conservation(self):
        self.assertEqual(audit_field_conservation([], [1], [10], {}), ())
        with self.assertRaisesRegex(ValueError, "without declared"):
            audit_field_conservation([], [1], [10], {"dataset-A": {}})

    def test_invalid_component_count_rejected(self):
        payload = self.payload(components=0)
        with self.assertRaisesRegex(ValueError, "component_count"):
            audit_field_conservation([self.spec], [1, 2], [10, 11], payload)


    def test_builtin_element_density_integrates_tetra_volume_independently(self):
        source_nodes = {
            1: (0, 0, 0), 2: (1, 0, 0), 3: (0, 1, 0), 4: (0, 0, 1),
        }
        merged_nodes = dict(source_nodes)
        merged_nodes[99] = (0.25, 0.25, 0.25)
        source_elements = {1: (1, 2, 3, 4)}
        replacement_elements = {
            10: (99, 2, 3, 4), 11: (1, 99, 3, 4),
            12: (1, 2, 99, 4), 13: (1, 2, 3, 99),
        }
        source_field = MshFieldDataset("ElementData", ("Density",), (0.0,), (0, 1, 1), {1: (5.0,)})
        merged_field = MshFieldDataset("ElementData", ("Density",), (0.0,), (0, 1, 4),
                                       {10: (5.0,), 11: (5.0,), 12: (5.0,), 13: (5.0,)})
        spec = FieldConservationSpec(
            source_field.dataset_key, "mass", "kg", "element_constant_volume_density")
        result = audit_field_conservation(
            [spec], [1], [10, 11, 12, 13], {},
            source_datasets=[source_field], merged_datasets=[merged_field],
            source_nodes=source_nodes, source_elements=source_elements,
            merged_nodes=merged_nodes, merged_elements=replacement_elements,
            coordinate_unit="mm")
        self.assertEqual(result[0]["evidence_level"], "independent_element_constant_volume_integration")
        self.assertAlmostEqual(result[0]["source_total"][0], result[0]["replacement_total"][0], places=20)

    def test_builtin_element_density_rejects_nonconservative_refinement(self):
        source_nodes = {
            1: (0, 0, 0), 2: (1, 0, 0), 3: (0, 1, 0), 4: (0, 0, 1),
        }
        merged_nodes = dict(source_nodes)
        merged_nodes[99] = (0.25, 0.25, 0.25)
        source_elements = {1: (1, 2, 3, 4)}
        replacement_elements = {
            10: (99, 2, 3, 4), 11: (1, 99, 3, 4),
            12: (1, 2, 99, 4), 13: (1, 2, 3, 99),
        }
        source_field = MshFieldDataset("ElementData", ("Density",), (0.0,), (0, 1, 1), {1: (5.0,)})
        merged_field = MshFieldDataset("ElementData", ("Density",), (0.0,), (0, 1, 4),
                                       {10: (6.0,), 11: (6.0,), 12: (6.0,), 13: (6.0,)})
        spec = FieldConservationSpec(
            source_field.dataset_key, "mass", "kg", "element_constant_volume_density")
        with self.assertRaisesRegex(ValueError, "failed integral balance"):
            audit_field_conservation(
                [spec], [1], [10, 11, 12, 13], {},
                source_datasets=[source_field], merged_datasets=[merged_field],
                source_nodes=source_nodes, source_elements=source_elements,
                merged_nodes=merged_nodes, merged_elements=replacement_elements,
                coordinate_unit="mm")

    def test_duplicate_spec_and_bad_tolerance_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            audit_field_conservation([self.spec, self.spec], [1, 2], [10, 11], self.payload())
        with self.assertRaisesRegex(ValueError, "non-negative"):
            FieldConservationSpec("x", "energy", "J", "method", relative_tolerance=-1)


if __name__ == "__main__": unittest.main()