"""Tests for Gmsh-native mesh replacement preserving model metadata."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.gmsh_mesh_artifact import write_tetra_mesh, read_tetra_mesh
from WaxMold.gmsh_native_mesh_stitch import stitch_with_gmsh
from WaxMold.field_conservation import FieldConservationSpec
from WaxMold.msh_field_data import read_msh_field_data


class FakeSession:
    def __init__(self, gmsh, name=None):
        self.gmsh = gmsh
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False


class FakeMesh:
    def __init__(self, gmsh):
        self.gmsh = gmsh
    def getNodes(self, *args):
        tags = sorted(self.gmsh.nodes)
        coords = [v for tag in tags for v in self.gmsh.nodes[tag]]
        return tags, coords, []
    def getElements(self, dim, entity):
        if dim == 3:
            tags = sorted(self.gmsh.elements)
            if entity >= 0:
                tags = [tag for tag in tags if self.gmsh.entity_by_element[tag] == entity]
            return ([4], [[tag for tag in tags]],
                    [[node for tag in tags for node in self.gmsh.elements[tag]]])
        entries = self.gmsh.lower_elements.get((dim, entity), {})
        if not entries:
            return [], [], []
        kind = next(iter(entries.values()))[0]
        tags = sorted(entries)
        return ([kind], [tags], [[node for tag in tags for node in entries[tag][1]]])
    def getElementsForPhysicalGroup(self, dim, tag):
        entities = self.gmsh.model.getEntitiesForPhysicalGroup(dim, tag)
        element_types, element_tags, node_tags = [], [], []
        for entity in entities:
            kinds, tags, nodes = self.getElements(dim, entity)
            element_types.extend(kinds); element_tags.extend(tags); node_tags.extend(nodes)
        return element_types, element_tags, node_tags
    def getMaxElementTag(self):
        return max(self.gmsh.elements, default=0)
    def addNodes(self, dim, entity, tags, coords):
        for i, tag in enumerate(tags):
            self.gmsh.nodes[int(tag)] = tuple(float(v) for v in coords[3*i:3*i+3])
    def removeElements(self, dim, entity, tags):
        for tag in tags:
            self.gmsh.elements.pop(int(tag))
            self.gmsh.entity_by_element.pop(int(tag))
    def addElements(self, dim, entity, kinds, tag_blocks, node_blocks):
        for kind, tags, flat in zip(kinds, tag_blocks, node_blocks):
            if kind != 4:
                raise AssertionError("test fake only supports linear tetrahedra")
            for i, tag in enumerate(tags):
                self.gmsh.elements[int(tag)] = tuple(
                    int(v) for v in flat[4*i:4*i+4])
                self.gmsh.entity_by_element[int(tag)] = int(entity)
    def reclassifyNodes(self):
        return None


class FakeModel:
    def __init__(self, gmsh):
        self.gmsh = gmsh
        self.mesh = FakeMesh(gmsh)
    def getEntities(self, dim):
        return {1: [(1, 8)], 2: [(2, 9)], 3: [(3, 5)]}.get(dim, [])
    def getPhysicalGroups(self):
        return [(2, 6), (3, 7)]
    def getPhysicalName(self, dim, tag):
        return "SurfaceBoundary" if dim == 2 else "MeltVolume"
    def getEntitiesForPhysicalGroup(self, dim, tag):
        return [9] if dim == 2 else [5]


class FakeOption:
    def __init__(self):
        self.values = {"Mesh.MshFileVersion": 2.2, "Mesh.Binary": 0.0}
    def getNumber(self, name):
        return self.values[name]
    def setNumber(self, name, value):
        self.values[name] = float(value)


class FakeGmsh:
    __version__ = "fake"
    def __init__(self, nodes, elements):
        self.nodes = dict(nodes)
        self.elements = dict(elements)
        self.entity_by_element = {tag: 5 for tag in elements}
        self.lower_elements = {
            (1, 8): {301: (1, (1, 2))},
            (2, 9): {300: (2, (1, 2, 3))},
        }
        self.model = FakeModel(self)
        self.option = FakeOption()
    def open(self, path):
        return None
    def write(self, path):
        write_tetra_mesh(path, self.nodes, self.elements)


class GmshNativeMeshStitchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.source = os.path.join(self.temp.name, "source.msh")
        self.replacement = os.path.join(self.temp.name, "replacement.msh")
        self.output = os.path.join(self.temp.name, "stitched.msh")
        self.nodes = {
            1: (0, 0, 0), 2: (1, 0, 0), 3: (0, 1, 0),
            4: (0, 0, 1), 6: (0, 0, -1),
        }
        self.elements = {100: (1, 2, 3, 4), 101: (1, 3, 2, 6)}
        write_tetra_mesh(self.source, self.nodes, self.elements)
        self.shell = [(1, 3, 2), (1, 2, 4), (2, 3, 4), (3, 1, 4)]
        self.interfaces = [(1, 2, 3)]
        self.gmsh = FakeGmsh(self.nodes, self.elements)
        self.write_replacement()

    def tearDown(self):
        self.temp.cleanup()

    def write_replacement(self, refined=False):
        if refined:
            nodes = {
                1: self.nodes[1], 2: self.nodes[2], 3: self.nodes[3],
                4: self.nodes[4], 99: (0.25, 0.25, 0.25),
            }
            elements = {
                200: (99, 2, 3, 4), 201: (1, 99, 3, 4),
                202: (1, 2, 99, 4), 203: (1, 2, 3, 99),
            }
        else:
            nodes = {tag: self.nodes[tag] for tag in (1, 2, 3, 4)}
            elements = {200: (1, 2, 3, 4)}
        write_tetra_mesh(self.replacement, nodes, elements)

    def stitch(self):
        return stitch_with_gmsh(
            self.gmsh, self.source, self.replacement, self.output,
            [100], self.interfaces, self.shell, 1e-9,
            session_factory=FakeSession)

    def test_preserves_physical_group_manifest_and_retained_elements(self):
        report = self.stitch()
        result = read_tetra_mesh(self.output)
        self.assertEqual(report.status, "stitched_unvalidated")
        self.assertEqual(report.physical_groups_before, report.physical_groups_after)
        self.assertEqual(report.non_volume_elements_before, report.non_volume_elements_after)
        self.assertEqual(report.physical_group_elements_before, report.physical_group_elements_after)
        self.assertEqual(len(report.non_volume_elements_before), 2)
        self.assertEqual(result.elements[101], self.elements[101])
        self.assertNotIn(100, result.elements)
        self.assertEqual(report.merged_element_count, 2)
        self.assertGreater(report.minimum_replacement_volume, 0.0)
        self.assertEqual(report.replacement_inverted_element_count, 0)
        self.assertEqual(report.replacement_degenerate_element_count, 0)
        self.assertEqual(report.replacement_overlap_pair_count, 0)
        self.assertIsNone(report.cad_surface_deviation)
        self.assertIsNone(report.cad_deviation_limit)

    def test_adds_and_remaps_replacement_interior_nodes(self):
        os.remove(self.replacement)
        self.write_replacement(refined=True)
        report = self.stitch()
        result = read_tetra_mesh(self.output)
        self.assertEqual(report.inserted_node_count, 1)
        self.assertIn(7, result.nodes)
        self.assertNotIn(99, result.nodes)
        self.assertEqual(report.replacement_element_count, 4)
        self.assertEqual(report.merged_element_count, 5)
        self.assertGreater(report.maximum_replacement_aspect_ratio, 0.0)

    def _append_field_sections(self):
        with open(self.source, "a", encoding="ascii") as stream:
            stream.write("\n$NodeData\n1\n\"Temperature\"\n1\n0.0\n3\n0\n1\n5\n")
            stream.write("1 100\n2 110\n3 120\n4 130\n6 90\n$EndNodeData\n")
            stream.write("$ElementData\n1\n\"Pressure\"\n1\n0.0\n3\n0\n1\n2\n")
            stream.write("100 5.0\n101 6.0\n$EndElementData\n")
            stream.write("$ElementNodeData\n1\n\"Stress\"\n1\n0.0\n3\n0\n3\n2\n")
            stream.write("100 4 1 0 0 0 1 0 0 0 1 1 1 1\n")
            stream.write("101 4 2 0 0 0 2 0 0 0 2 2 2 2\n$EndElementNodeData\n")

    def test_field_data_requires_explicit_transfer_provider(self):
        self._append_field_sections()
        with self.assertRaisesRegex(ValueError, "explicit transfer provider"):
            self.stitch()
        self.assertFalse(os.path.exists(self.output))

    def test_field_data_is_preserved_and_new_entity_values_are_explicit(self):
        self._append_field_sections()
        os.remove(self.replacement)
        self.write_replacement(refined=True)
        def provider(**kwargs):
            self.assertEqual(len(kwargs["inserted_node_tags"]), 1)
            self.assertEqual(len(kwargs["inserted_element_tags"]), 4)
            return {
                "inserted_node_values": {
                    "Temperature": {tag: (140.0,) for tag in kwargs["inserted_node_tags"]}
                },
                "inserted_element_values": {
                    "Pressure": {tag: (7.0,) for tag in kwargs["inserted_element_tags"]}
                },
                "inserted_element_node_values": {
                    next(item.dataset_key for item in kwargs["datasets"]
                         if item.section == "ElementNodeData"): {
                        tag: tuple((float(index + 1), 0.0, 0.0)
                                   for index in range(len(kwargs["merged_elements"][tag])))
                        for tag in kwargs["inserted_element_tags"]
                    }
                },
            }
        report = stitch_with_gmsh(
            self.gmsh, self.source, self.replacement, self.output,
            [100], self.interfaces, self.shell, 1e-9,
            field_data_provider=provider, session_factory=FakeSession)
        from WaxMold.msh_field_data import read_msh_field_data
        fields = read_msh_field_data(self.output)
        self.assertEqual(fields[0].values[1], (100.0,))
        inserted_node = next(tag for tag in fields[0].values if tag not in self.nodes)
        self.assertEqual(fields[0].values[inserted_node], (140.0,))
        self.assertNotIn(100, fields[1].values)
        self.assertEqual(fields[1].values[101], (6.0,))
        inserted_elements = set(fields[1].values) - {101}
        self.assertEqual(len(inserted_elements), 4)
        self.assertTrue(all(fields[1].values[tag] == (7.0,) for tag in inserted_elements))
        stress = next(item for item in fields if item.section == 'ElementNodeData')
        self.assertNotIn(100, stress.values)
        self.assertEqual(stress.values[101][0], (2.0, 0.0, 0.0))
        self.assertEqual(len(stress.values), 5)
        self.assertEqual(len(report.field_data_manifest), 3)


    def test_conservative_integral_balance_is_reported(self):
        self._append_field_sections()
        os.remove(self.replacement)
        self.write_replacement(refined=True)
        def provider(**kwargs):
            pressure = next(item for item in kwargs["datasets"] if item.name == "Pressure")
            return {
                "inserted_node_values": {"Temperature": {tag: (140.0,) for tag in kwargs["inserted_node_tags"]}},
                "inserted_element_values": {"Pressure": {tag: (7.0,) for tag in kwargs["inserted_element_tags"]}},
                "inserted_element_node_values": {
                    next(item.dataset_key for item in kwargs["datasets"] if item.section == "ElementNodeData"): {
                        tag: tuple((1.0, 0.0, 0.0) for _ in kwargs["merged_elements"][tag])
                        for tag in kwargs["inserted_element_tags"]
                    }
                },
                "conservation_integrals": {
                    pressure.dataset_key: {
                        "component_count": 1,
                        "source_element_integrals": {100: (5.0,)},
                        "replacement_element_integrals": {
                            tag: (5.0 / len(kwargs["inserted_element_tags"]),)
                            for tag in kwargs["inserted_element_tags"]
                        },
                    }
                },
            }
        spec = FieldConservationSpec(
            next(item.dataset_key for item in read_msh_field_data(self.source) if item.name == "Pressure"),
            "mass", "kg", "integrated solver cell mass")
        report = stitch_with_gmsh(
            self.gmsh, self.source, self.replacement, self.output,
            [100], self.interfaces, self.shell, 1e-9,
            field_data_provider=provider, conservation_specs=[spec],
            session_factory=FakeSession)
        self.assertEqual(len(report.field_conservation_audit), 1)
        self.assertEqual(report.field_conservation_audit[0]["status"], "balance_passed")
        self.assertEqual(report.field_conservation_audit[0]["source_total"], [5.0])

    def test_failed_conservative_balance_prevents_output_publication(self):
        self._append_field_sections()
        os.remove(self.replacement)
        self.write_replacement(refined=True)
        def provider(**kwargs):
            pressure = next(item for item in kwargs["datasets"] if item.name == "Pressure")
            return {
                "inserted_node_values": {"Temperature": {tag: (140.0,) for tag in kwargs["inserted_node_tags"]}},
                "inserted_element_values": {"Pressure": {tag: (7.0,) for tag in kwargs["inserted_element_tags"]}},
                "inserted_element_node_values": {
                    next(item.dataset_key for item in kwargs["datasets"] if item.section == "ElementNodeData"): {
                        tag: tuple((1.0, 0.0, 0.0) for _ in kwargs["merged_elements"][tag])
                        for tag in kwargs["inserted_element_tags"]
                    }
                },
                "conservation_integrals": {
                    pressure.dataset_key: {
                        "component_count": 1,
                        "source_element_integrals": {100: (5.0,)},
                        "replacement_element_integrals": {
                            tag: (5.1 / len(kwargs["inserted_element_tags"]),)
                            for tag in kwargs["inserted_element_tags"]
                        },
                    }
                },
            }
        spec = FieldConservationSpec(
            next(item.dataset_key for item in read_msh_field_data(self.source) if item.name == "Pressure"),
            "mass", "kg", "integrated solver cell mass")
        with self.assertRaisesRegex(ValueError, "failed integral balance"):
            stitch_with_gmsh(
                self.gmsh, self.source, self.replacement, self.output,
                [100], self.interfaces, self.shell, 1e-9,
                field_data_provider=provider, conservation_specs=[spec],
                session_factory=FakeSession)
        self.assertFalse(os.path.exists(self.output))


    def test_native_stitch_uses_independent_element_density_integration(self):
        self._append_field_sections()
        os.remove(self.replacement)
        self.write_replacement(refined=True)
        def provider(**kwargs):
            return {
                "inserted_node_values": {"Temperature": {tag: (140.0,) for tag in kwargs["inserted_node_tags"]}},
                "inserted_element_values": {"Pressure": {tag: (5.0,) for tag in kwargs["inserted_element_tags"]}},
                "inserted_element_node_values": {
                    next(item.dataset_key for item in kwargs["datasets"] if item.section == "ElementNodeData"): {
                        tag: tuple((1.0, 0.0, 0.0) for _ in kwargs["merged_elements"][tag])
                        for tag in kwargs["inserted_element_tags"]
                    }
                },
            }
        pressure_key = next(item.dataset_key for item in read_msh_field_data(self.source)
                            if item.name == "Pressure")
        spec = FieldConservationSpec(
            pressure_key, "mass", "kg", "element_constant_volume_density")
        report = stitch_with_gmsh(
            self.gmsh, self.source, self.replacement, self.output,
            [100], self.interfaces, self.shell, 1e-9,
            field_data_provider=provider, conservation_specs=[spec],
            session_factory=FakeSession)
        audit = report.field_conservation_audit[0]
        self.assertEqual(audit["evidence_level"], "independent_element_constant_volume_integration")
        self.assertEqual(audit["status"], "balance_passed")
        self.assertAlmostEqual(audit["source_total"][0], audit["replacement_total"][0], places=20)

    def test_source_file_remains_unchanged(self):
        before = open(self.source, "rb").read()
        self.stitch()
        self.assertEqual(open(self.source, "rb").read(), before)

    def test_gmsh_options_are_restored(self):
        self.stitch()
        self.assertEqual(self.gmsh.option.values["Mesh.MshFileVersion"], 2.2)
        self.assertEqual(self.gmsh.option.values["Mesh.Binary"], 0.0)

    def test_rejects_bad_shell_coordinate(self):
        nodes = {1: self.nodes[1], 2: (1.01, 0, 0),
                 3: self.nodes[3], 4: self.nodes[4]}
        os.remove(self.replacement)
        write_tetra_mesh(self.replacement, nodes, {200: (1, 2, 3, 4)})
        with self.assertRaisesRegex(ValueError, "coordinate mismatch"):
            self.stitch()
        self.assertFalse(os.path.exists(self.output))

    def test_rejects_inverted_replacement_tetrahedron(self):
        os.remove(self.replacement)
        write_tetra_mesh(
            self.replacement,
            {1: self.nodes[1], 2: self.nodes[2],
             3: self.nodes[3], 4: self.nodes[4]},
            {200: (1, 3, 2, 4)},
        )
        with self.assertRaisesRegex(ValueError, "inverted or degenerate"):
            self.stitch()
        self.assertFalse(os.path.exists(self.output))

    def test_rejects_geometrically_overlapping_replacement_region(self):
        os.remove(self.replacement)
        nodes = {
            1: self.nodes[1], 2: self.nodes[2], 3: self.nodes[3],
            4: self.nodes[4], 99: (0.25, 0.25, -0.25),
        }
        elements = {
            200: (99, 2, 3, 4),
            201: (1, 99, 3, 4),
            202: (1, 2, 99, 4),
            203: (1, 3, 2, 99),
        }
        write_tetra_mesh(self.replacement, nodes, elements)
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.stitch()
        self.assertFalse(os.path.exists(self.output))

    def test_rejects_configured_maximum_aspect_ratio(self):
        with self.assertRaisesRegex(ValueError, "inverted or degenerate"):
            stitch_with_gmsh(
                self.gmsh, self.source, self.replacement, self.output,
                [100], self.interfaces, self.shell, 1e-9,
                maximum_replacement_aspect_ratio=1.0,
                session_factory=FakeSession)
        self.assertFalse(os.path.exists(self.output))

    def test_rejects_configured_minimum_volume(self):
        with self.assertRaisesRegex(ValueError, "inverted or degenerate"):
            stitch_with_gmsh(
                self.gmsh, self.source, self.replacement, self.output,
                [100], self.interfaces, self.shell, 1e-9,
                minimum_replacement_volume=0.2,
                session_factory=FakeSession)
        self.assertFalse(os.path.exists(self.output))
    def _source_external_surface(self, z_offset=0.0):
        local = ((0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3))
        incidence = {}
        for cell in self.elements.values():
            for indices in local:
                face = tuple(cell[i] for i in indices)
                incidence.setdefault(tuple(sorted(face)), []).append(face)
        result = []
        for owners in incidence.values():
            if len(owners) == 1:
                result.append(tuple(
                    (self.nodes[tag][0], self.nodes[tag][1], self.nodes[tag][2] + z_offset)
                    for tag in owners[0]))
        return result

    def test_measures_global_cad_surface_deviation(self):
        report = stitch_with_gmsh(
            self.gmsh, self.source, self.replacement, self.output,
            [100], self.interfaces, self.shell, 1e-9,
            cad_surface_triangles=self._source_external_surface(),
            maximum_cad_deviation=0.0, session_factory=FakeSession)
        self.assertIsNotNone(report.cad_surface_deviation)
        self.assertEqual(report.cad_surface_deviation["symmetric_sampled_maximum"], 0.0)
        self.assertTrue(report.cad_surface_deviation["passed"])

    def test_rejects_global_cad_surface_deviation_over_limit(self):
        with self.assertRaisesRegex(ValueError, "exceeds CAD deviation limit"):
            stitch_with_gmsh(
                self.gmsh, self.source, self.replacement, self.output,
                [100], self.interfaces, self.shell, 1e-9,
                cad_surface_triangles=self._source_external_surface(0.2),
                maximum_cad_deviation=0.05, session_factory=FakeSession)
        self.assertFalse(os.path.exists(self.output))
    def test_rejects_unknown_coordinate_unit(self):
        with self.assertRaisesRegex(ValueError, "coordinate length unit"):
            stitch_with_gmsh(
                self.gmsh, self.source, self.replacement, self.output,
                [100], self.interfaces, self.shell, 1e-9,
                coordinate_unit="furlong", session_factory=FakeSession)

    def test_rejects_output_overwrite(self):
        with open(self.output, "w", encoding="ascii") as stream:
            stream.write("occupied")
        with self.assertRaises(FileExistsError):
            self.stitch()


    def test_native_stitch_accepts_composite_mixed_field_provider(self):
        self._append_field_sections()
        os.remove(self.replacement)
        self.write_replacement(refined=True)
        from WaxMold.composite_field_provider import make_composite_field_provider
        from WaxMold.msh_field_data import read_msh_field_data
        datasets = read_msh_field_data(self.source)
        node_key = next(item.dataset_key for item in datasets if item.section == "NodeData")
        density_key = next(item.dataset_key for item in datasets if item.section == "ElementData")
        local_key = next(item.dataset_key for item in datasets if item.section == "ElementNodeData")
        def local_transfer(dataset, **kwargs):
            return {tag: tuple((float(index + 1), 0.0, 0.0)
                               for index in range(len(kwargs["merged_elements"][tag])))
                    for tag in kwargs["inserted_element_tags"]}
        provider = make_composite_field_provider(
            nodal_dataset_keys=[node_key],
            conservative_density_dataset_keys=[density_key],
            element_node_transfer={local_key: local_transfer})
        report = stitch_with_gmsh(
            self.gmsh, self.source, self.replacement, self.output,
            [100], self.interfaces, self.shell, 1e-9,
            field_data_provider=provider, session_factory=FakeSession)
        merged = read_msh_field_data(self.output)
        self.assertEqual(len(merged), 3)
        self.assertEqual(len(report.nodal_interpolation_reports), 1)
        self.assertEqual(len(report.field_remap_reports), 1)
        self.assertEqual(set(merged[0].values) & set(read_tetra_mesh(self.output).nodes),
                         set(read_tetra_mesh(self.output).nodes))
        self.assertEqual(len(merged[1].values), 5)
        self.assertEqual(len(merged[2].values), 5)


if __name__ == "__main__":
    unittest.main()
