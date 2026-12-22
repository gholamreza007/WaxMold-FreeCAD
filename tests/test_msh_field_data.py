"""Tests for explicit MSH nodal/element field-data preservation."""
import os, sys, tempfile, unittest
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from WaxMold.msh_field_data import (read_msh_field_data, merge_msh_field_data,
    replace_msh_field_sections, validate_element_node_data_connectivity)

FIXTURE = """$MeshFormat
2.2 0 8
$EndMeshFormat
$Nodes
4
1 0 0 0
2 1 0 0
3 0 1 0
4 0 0 1
$EndNodes
$Elements
1
10 4 0 1 2 3 4
$EndElements
$NodeData
1
"Temperature"
1
0.0
3
0
1
4
1 100
2 110
3 120
4 130
$EndNodeData
$ElementData
1
"Pressure"
1
0.0
3
0
1
1
10 5.5
$EndElementData
"""

class MshFieldDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "fields.msh")
        with open(self.path, "w", encoding="ascii") as stream: stream.write(FIXTURE)
        self.datasets = read_msh_field_data(self.path)

    def tearDown(self): self.tmp.cleanup()

    def test_reads_node_and_element_datasets(self):
        self.assertEqual([x.name for x in self.datasets], ["Temperature", "Pressure"])
        self.assertEqual(self.datasets[0].values[4], (130.0,))
        self.assertEqual(self.datasets[1].values[10], (5.5,))

    def test_merges_retained_values_and_explicit_new_values(self):
        merged = merge_msh_field_data(
            self.datasets, [1,2,3,4], [11],
            inserted_node_values={"Temperature": {5:(140,)}},
            inserted_element_values={"Pressure": {20:(6.5,)}},
            required_inserted_node_tags=[5], required_inserted_element_tags=[20])
        self.assertEqual(merged[0].values, {1:(100.0,),2:(110.0,),3:(120.0,),4:(130.0,),5:(140.0,)})
        self.assertEqual(merged[1].values, {20:(6.5,)})

    def test_missing_transfer_provider_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing explicit"):
            merge_msh_field_data(self.datasets, [1,2,3,4], [11])

    def test_incomplete_inserted_entity_mapping_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "exactly cover"):
            merge_msh_field_data(self.datasets, [1,2,3,4], [11],
                inserted_node_values={"Temperature": {5:(140,)}},
                inserted_element_values={"Pressure": {20:(6.5,)}},
                required_inserted_node_tags=[5,6], required_inserted_element_tags=[20])

    def test_invalid_component_count_and_nonfinite_values_rejected(self):
        with self.assertRaises(ValueError):
            merge_msh_field_data(self.datasets, [1,2,3,4], [11],
                inserted_node_values={"Temperature": {5:(1,2)}},
                inserted_element_values={"Pressure": {20:(6.5,)}},
                required_inserted_node_tags=[5], required_inserted_element_tags=[20])

    def test_writes_merged_sections_and_keeps_mesh_sections(self):
        merged = merge_msh_field_data(
            self.datasets, [1,2,3,4], [11],
            inserted_node_values={"Temperature": {5:(140,)}},
            inserted_element_values={"Pressure": {20:(6.5,)}},
            required_inserted_node_tags=[5], required_inserted_element_tags=[20])
        replace_msh_field_sections(self.path, merged)
        with open(self.path, encoding="ascii") as stream: text = stream.read()
        self.assertIn("$Nodes", text)
        self.assertIn("$Elements", text)
        reread = read_msh_field_data(self.path)
        self.assertEqual(reread[0].values[5], (140.0,))
        self.assertEqual(reread[1].values[20], (6.5,))


    def test_same_name_across_time_steps_has_distinct_identity_and_transfer(self):
        with open(self.path, "a", encoding="ascii") as stream:
            stream.write(
                '$NodeData\n1\n"Temperature"\n1\n1.0\n3\n1\n1\n4\n'
                '1 200\n2 210\n3 220\n4 230\n$EndNodeData\n')
        datasets = read_msh_field_data(self.path)
        temperature = [item for item in datasets if item.name == "Temperature"]
        self.assertEqual(len(temperature), 2)
        self.assertNotEqual(temperature[0].dataset_key, temperature[1].dataset_key)
        self.assertEqual([item.time_step_index for item in temperature], [0, 1])
        self.assertEqual([item.time_value for item in temperature], [0.0, 1.0])
        merged = merge_msh_field_data(
            datasets, [1, 2, 3, 4], [10],
            inserted_node_values={
                temperature[0].dataset_key: {5: (140,)},
                temperature[1].dataset_key: {5: (240,)},
            },
            inserted_element_values={"Pressure": {20: (6.5,)}},
            required_inserted_node_tags=[5],
            required_inserted_element_tags=[20])
        self.assertEqual(merged[0].values[5], (140.0,))
        self.assertEqual(merged[2].values[5], (240.0,))
        self.assertEqual(merged[0].time_step_index, 0)
        self.assertEqual(merged[2].time_step_index, 1)

    def test_duplicate_dataset_names_require_dataset_key(self):
        with open(self.path, "a", encoding="ascii") as stream:
            stream.write(
                '$NodeData\n1\n"Temperature"\n1\n1.0\n3\n1\n1\n4\n'
                '1 200\n2 210\n3 220\n4 230\n$EndNodeData\n')
        datasets = read_msh_field_data(self.path)
        with self.assertRaisesRegex(ValueError, "dataset key"):
            merge_msh_field_data(
                datasets, [1, 2, 3, 4], [10],
                inserted_node_values={"Temperature": {5: (140,)}},
                inserted_element_values={"Pressure": {20: (6.5,)}},
                required_inserted_node_tags=[5],
                required_inserted_element_tags=[20])


    def test_reads_merges_and_writes_element_node_data(self):
        with open(self.path, "a", encoding="ascii") as stream:
            stream.write(
                '$ElementNodeData\n1\n"StressAtNodes"\n1\n0.0\n3\n0\n3\n1\n'
                '10 4 1 0 0 0 1 0 0 0 1 0 0 0 1\n$EndElementNodeData\n')
        datasets = read_msh_field_data(self.path)
        field = next(item for item in datasets if item.section == "ElementNodeData")
        self.assertEqual(len(field.values[10]), 4)
        self.assertEqual(field.values[10][1], (1.0, 0.0, 0.0))
        merged = merge_msh_field_data(
            datasets, [1, 2, 3, 4], [10],
            inserted_node_values={"Temperature": {5: (140,)}},
            inserted_element_values={"Pressure": {20: (6.5,)}},
            required_inserted_node_tags=[5],
            required_inserted_element_tags=[20],
            inserted_element_node_values={
                field.dataset_key: {
                    20: ((2, 0, 0), (0, 2, 0), (0, 0, 2), (2, 2, 2))
                }
            },
            required_inserted_element_node_tags=[20])
        node_field = next(item for item in merged if item.section == "ElementNodeData")
        self.assertEqual(node_field.values[20][3], (2.0, 2.0, 2.0))
        replace_msh_field_sections(self.path, merged)
        reread = read_msh_field_data(self.path)
        roundtrip = next(item for item in reread if item.section == "ElementNodeData")
        self.assertEqual(roundtrip.values[10], field.values[10])
        self.assertEqual(roundtrip.values[20], node_field.values[20])

    def test_element_node_data_rejects_bad_local_node_count(self):
        with open(self.path, "a", encoding="ascii") as stream:
            stream.write(
                '$ElementNodeData\n1\n"Bad"\n1\n0.0\n3\n0\n3\n1\n'
                '10 4 1 2 3\n$EndElementNodeData\n')
        with self.assertRaisesRegex(ValueError, "nodal value count"):
            read_msh_field_data(self.path)

    def test_element_node_data_requires_explicit_values_for_new_elements(self):
        with open(self.path, "a", encoding="ascii") as stream:
            stream.write(
                '$ElementNodeData\n1\n"StressAtNodes"\n1\n0.0\n3\n0\n3\n1\n'
                '10 4 1 0 0 0 1 0 0 0 1 0 0 0 1\n$EndElementNodeData\n')
        datasets = read_msh_field_data(self.path)
        with self.assertRaisesRegex(ValueError, "Missing explicit"):
            merge_msh_field_data(
                datasets, [1, 2, 3, 4], [10],
                inserted_node_values={"Temperature": {5: (140,)}},
                inserted_element_values={"Pressure": {20: (6.5,)}},
                required_inserted_node_tags=[5],
                required_inserted_element_tags=[20],
                inserted_element_node_values={},
                required_inserted_element_node_tags=[20])


    def test_element_node_data_connectivity_must_match_local_nodes(self):
        with open(self.path, "a", encoding="ascii") as stream:
            stream.write(
                '$ElementNodeData\n1\n"StressAtNodes"\n1\n0.0\n3\n0\n3\n1\n'
                '10 4 1 0 0 0 1 0 0 0 1 0 0 0 1\n$EndElementNodeData\n')
        datasets = read_msh_field_data(self.path)
        self.assertTrue(validate_element_node_data_connectivity(
            datasets, {10: (1, 2, 3, 4)}))
        with self.assertRaisesRegex(ValueError, "local-node count"):
            validate_element_node_data_connectivity(datasets, {10: (1, 2, 3)})
        with self.assertRaisesRegex(ValueError, "outside the supplied"):
            validate_element_node_data_connectivity(datasets, {11: (1, 2, 3, 4)})

    def test_empty_element_node_data_section_is_recognized(self):
        with open(self.path, "a", encoding="ascii") as stream:
            stream.write("$ElementNodeData\n0\n0\n3\n0\n1\n0\n$EndElementNodeData\n")
        datasets = read_msh_field_data(self.path)
        self.assertEqual(datasets[-1].section, "ElementNodeData")
        self.assertEqual(datasets[-1].values, {})

if __name__ == "__main__": unittest.main()
