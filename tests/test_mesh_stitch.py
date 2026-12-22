"""Tests for conservative replacement-region mesh stitching."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.gmsh_mesh_artifact import write_tetra_mesh, read_tetra_mesh
from WaxMold.mesh_stitch import stitch_replacement_region


class MeshStitchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.source = os.path.join(self.temp.name, "source.msh")
        self.replacement = os.path.join(self.temp.name, "replacement.msh")
        self.output = os.path.join(self.temp.name, "merged.msh")
        self.source_nodes = {
            1: (0, 0, 0), 2: (1, 0, 0), 3: (0, 1, 0),
            4: (0, 0, 1), 6: (0, 0, -1),
        }
        self.source_elements = {
            100: (1, 2, 3, 4),
            101: (1, 3, 2, 6),
        }
        write_tetra_mesh(self.source, self.source_nodes, self.source_elements)
        self.shell = [
            (1, 3, 2), (1, 2, 4), (2, 3, 4), (3, 1, 4),
        ]
        self.interfaces = [(1, 2, 3)]

    def tearDown(self):
        self.temp.cleanup()

    def write_replacement(self, refined=False):
        if not refined:
            nodes = {k: self.source_nodes[k] for k in (1, 2, 3, 4)}
            elements = {200: (1, 2, 3, 4)}
        else:
            nodes = {
                1: self.source_nodes[1], 2: self.source_nodes[2],
                3: self.source_nodes[3], 4: self.source_nodes[4],
                5: (0.25, 0.25, 0.25),
            }
            elements = {
                200: (5, 2, 3, 4),
                201: (1, 5, 3, 4),
                202: (1, 2, 5, 4),
                203: (1, 2, 3, 5),
            }
        write_tetra_mesh(self.replacement, nodes, elements)

    def stitch(self, tolerance=1e-9):
        return stitch_replacement_region(
            self.source, self.replacement, self.output,
            [100], self.interfaces, self.shell, tolerance)

    def test_stitches_replacement_and_preserves_retained_elements(self):
        self.write_replacement()
        report = self.stitch()
        merged = read_tetra_mesh(self.output)
        self.assertEqual(report.status, "stitched_unvalidated")
        self.assertEqual(report.removed_element_count, 1)
        self.assertEqual(report.replacement_element_count, 1)
        self.assertEqual(report.merged_element_count, 2)
        self.assertIn(101, merged.elements)
        self.assertNotIn(100, merged.elements)
        self.assertEqual(report.interface_face_count, 1)

    def test_remaps_replacement_interior_node_tags(self):
        self.write_replacement(refined=True)
        report = self.stitch()
        merged = read_tetra_mesh(self.output)
        self.assertEqual(report.replacement_element_count, 4)
        self.assertEqual(report.merged_element_count, 5)
        self.assertEqual(report.remapped_replacement_node_count, 1)
        self.assertIn(7, merged.nodes)
        self.assertNotIn(5, merged.nodes)

    def test_source_file_is_not_modified(self):
        self.write_replacement()
        before = open(self.source, "rb").read()
        self.stitch()
        self.assertEqual(open(self.source, "rb").read(), before)

    def test_refuses_coordinate_mismatch_on_shell(self):
        nodes = {1: (0, 0, 0), 2: (1.01, 0, 0), 3: (0, 1, 0), 4: (0, 0, 1)}
        write_tetra_mesh(self.replacement, nodes, {200: (1, 2, 3, 4)})
        with self.assertRaisesRegex(ValueError, "coordinate mismatch"):
            self.stitch()
        self.assertFalse(os.path.exists(self.output))

    def test_refuses_missing_affected_source_element(self):
        self.write_replacement()
        with self.assertRaisesRegex(ValueError, "absent from source"):
            stitch_replacement_region(
                self.source, self.replacement, self.output,
                [999], self.interfaces, self.shell)
        self.assertFalse(os.path.exists(self.output))

    def test_refuses_wrong_interface_owner_pattern(self):
        self.write_replacement()
        with self.assertRaisesRegex(ValueError, "separate exactly one"):
            stitch_replacement_region(
                self.source, self.replacement, self.output,
                [100, 101], self.interfaces, self.shell)
        self.assertFalse(os.path.exists(self.output))

    def test_refuses_shell_boundary_mismatch(self):
        self.write_replacement()
        with self.assertRaisesRegex(ValueError, "boundary does not exactly match"):
            stitch_replacement_region(
                self.source, self.replacement, self.output,
                [100], self.interfaces, self.shell[:-1])
        self.assertFalse(os.path.exists(self.output))

    def test_refuses_overwrite_and_input_alias(self):
        self.write_replacement()
        with open(self.output, "w", encoding="ascii") as stream:
            stream.write("existing")
        with self.assertRaises(FileExistsError):
            self.stitch()
        with self.assertRaisesRegex(ValueError, "distinct file"):
            stitch_replacement_region(
                self.source, self.replacement, self.source,
                [100], self.interfaces, self.shell)

    def test_refuses_to_drop_source_physical_groups(self):
        self.write_replacement()
        data = open(self.source, encoding="ascii").read()
        data = data.replace("$Nodes", "$PhysicalNames\\n1\\n2 1 \\"Wall\\"\\n$EndPhysicalNames\\n$Nodes")
        with open(self.source, "w", encoding="ascii") as stream:
            stream.write(data)
        with self.assertRaisesRegex(NotImplementedError, "physical groups"):
            self.stitch()
        self.assertFalse(os.path.exists(self.output))
    def test_rejects_negative_coordinate_tolerance(self):
        self.write_replacement()
        with self.assertRaisesRegex(ValueError, "coordinate_tolerance"):
            self.stitch(-1)


if __name__ == "__main__":
    unittest.main()
