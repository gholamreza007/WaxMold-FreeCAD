"""Tests for composite mixed-association MSH field transfer."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.composite_field_provider import make_composite_field_provider
from WaxMold.msh_field_data import MshFieldDataset


class CompositeFieldProviderTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {
            1: (0, 0, 0), 2: (1, 0, 0), 3: (0, 1, 0),
            4: (0, 0, 1), 5: (0.5, 0, 0), 7: (0.25, 0.25, 0.25),
        }
        self.old = {1: (1, 5, 3, 4), 2: (5, 2, 3, 4)}
        self.new = {
            10: (7, 2, 3, 4), 11: (1, 7, 3, 4),
            12: (1, 2, 7, 4), 13: (1, 2, 3, 7),
        }
        self.node = MshFieldDataset("NodeData", ("Temperature",), (0.0,), (0, 1, 5), {
            1: (10.0,), 2: (20.0,), 3: (30.0,), 4: (40.0,), 5: (15.0,),
        })
        self.density = MshFieldDataset("ElementData", ("Density",), (0.0,), (0, 1, 2), {
            1: (2.0,), 2: (8.0,),
        })
        self.local = MshFieldDataset("ElementNodeData", ("LocalStress",), (0.0,), (0, 1, 2), {
            1: ((1.0,), (2.0,), (3.0,), (4.0,)),
            2: ((5.0,), (6.0,), (7.0,), (8.0,)),
        })
        self.context = {
            "datasets": (self.node, self.density, self.local),
            "source_nodes": self.nodes, "source_elements": self.old,
            "merged_nodes": self.nodes, "merged_elements": self.new,
            "retained_node_tags": {1, 2, 3, 4, 5},
            "retained_element_tags": set(),
            "inserted_node_tags": {7}, "inserted_element_tags": set(self.new),
            "coordinate_unit": "mm",
        }

    def test_composes_nodal_density_and_custom_element_node_transfer(self):
        def local_transfer(dataset, **kwargs):
            self.assertEqual(dataset.dataset_key, self.local.dataset_key)
            return {tag: tuple((float(i + 1),) for i in range(4))
                    for tag in kwargs["inserted_element_tags"]}
        provider = make_composite_field_provider(
            nodal_dataset_keys=[self.node.dataset_key],
            conservative_density_dataset_keys=[self.density.dataset_key],
            element_node_transfer={self.local.dataset_key: local_transfer})
        result = provider(**self.context)
        self.assertEqual(set(result["inserted_node_values"]), {self.node.dataset_key})
        self.assertEqual(set(result["inserted_element_values"]), {self.density.dataset_key})
        self.assertEqual(set(result["inserted_element_node_values"]), {self.local.dataset_key})
        self.assertEqual(set(result["inserted_node_values"][self.node.dataset_key]), {7})
        self.assertEqual(set(result["inserted_element_values"][self.density.dataset_key]), set(self.new))
        self.assertEqual(set(result["inserted_element_node_values"][self.local.dataset_key]), set(self.new))
        self.assertEqual(result["nodal_interpolation_reports"][self.node.dataset_key]["status"],
                         "linear_nodal_interpolation_completed")
        self.assertEqual(result["conservative_remap_reports"][self.density.dataset_key]["status"],
                         "conservative_remap_completed")

    def test_rejects_unhandled_source_dataset(self):
        provider = make_composite_field_provider(nodal_dataset_keys=[self.node.dataset_key])
        with self.assertRaisesRegex(ValueError, "coverage mismatch"):
            provider(**self.context)

    def test_rejects_association_operator_mismatch(self):
        provider = make_composite_field_provider(nodal_dataset_keys=[self.density.dataset_key])
        context = dict(self.context, datasets=(self.density,))
        with self.assertRaisesRegex(ValueError, "must identify NodeData"):
            provider(**context)

    def test_rejects_missing_element_node_transfer(self):
        provider = make_composite_field_provider(
            nodal_dataset_keys=[self.node.dataset_key],
            conservative_density_dataset_keys=[self.density.dataset_key])
        with self.assertRaisesRegex(ValueError, "coverage mismatch"):
            provider(**self.context)

    def test_rejects_element_node_callback_with_incomplete_tags(self):
        provider = make_composite_field_provider(
            nodal_dataset_keys=[self.node.dataset_key],
            conservative_density_dataset_keys=[self.density.dataset_key],
            element_node_transfer={self.local.dataset_key: lambda **kwargs: {10: ((1.0,),)}})
        with self.assertRaisesRegex(ValueError, "exactly cover inserted element tags"):
            provider(**self.context)

    def test_rejects_duplicate_operator_assignment(self):
        with self.assertRaisesRegex(ValueError, "two transfer operators"):
            make_composite_field_provider(
                nodal_dataset_keys=[self.node.dataset_key],
                conservative_density_dataset_keys=[self.node.dataset_key])


    def test_composes_consistent_l2_projection_for_selected_nodedata(self):
        from WaxMold.nodal_l2_projection import project_nodal_l2
        nodes = {1:(0,0,0), 2:(1,0,0), 3:(0,1,0), 4:(0,0,1), 7:(0.25,0.25,0.25)}
        source = MshFieldDataset("NodeData", ("AffineL2",), (0.0,), (0,1,4), {
            1:(2.0,), 2:(5.0,), 3:(-2.0,), 4:(7.0,),
        })
        source_cells = {100:(1,2,3,4)}
        target_cells = {
            10:(7,2,3,4), 11:(1,7,3,4),
            12:(1,2,7,4), 13:(1,2,3,7),
        }
        provider = make_composite_field_provider(l2_projection_dataset_keys=[source.dataset_key])
        result = provider(
            datasets=[source], source_nodes=nodes, source_elements=source_cells,
            merged_nodes=nodes, merged_elements=target_cells,
            retained_node_tags={1,2,3,4}, inserted_node_tags={7},
            retained_element_tags=set(), inserted_element_tags=set(target_cells),
            coordinate_unit="mm")
        self.assertAlmostEqual(result["inserted_node_values"][source.dataset_key][7][0], 3.0, places=10)
        self.assertEqual(result["nodal_l2_projection_reports"][source.dataset_key]["status"],
                         "consistent_l2_projection_completed")


if __name__ == "__main__":
    unittest.main()
