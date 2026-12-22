"""Tests for coordinate-preserving MSH artifact I/O."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.gmsh_mesh_artifact import read_tetra_mesh, write_tetra_mesh


class GmshMeshArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.temp.name, "mesh.msh")

    def tearDown(self):
        self.temp.cleanup()

    def test_msh22_round_trip_preserves_coordinates_and_cells(self):
        nodes = {
            1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0),
            3: (0.0, 1.0, 0.0), 4: (0.0, 0.0, 1.0),
        }
        elements = {20: (1, 2, 3, 4)}
        write_tetra_mesh(self.path, nodes, elements)
        result = read_tetra_mesh(self.path)
        self.assertEqual(result.nodes, nodes)
        self.assertEqual(result.elements, elements)
        self.assertEqual(result.version, "2.2")

    def test_reads_msh41_node_coordinates_and_tetrahedra(self):
        fixture = """$MeshFormat
4.1 0 8
$EndMeshFormat
$Nodes
1 4 1 4
3 1 0 4
1 2 3 4
0 0 0
1 0 0
0 1 0
0 0 1
$EndNodes
$Elements
1 1 200 200
3 1 4 1
200 1 2 3 4
$EndElements
"""
        with open(self.path, "w", encoding="ascii") as stream:
            stream.write(fixture)
        result = read_tetra_mesh(self.path)
        self.assertEqual(result.nodes[4], (0.0, 0.0, 1.0))
        self.assertEqual(result.elements[200], (1, 2, 3, 4))

    def test_rejects_missing_node_reference(self):
        write_tetra_mesh(self.path, {
            1: (0, 0, 0), 2: (1, 0, 0), 3: (0, 1, 0), 4: (0, 0, 1),
        }, {1: (1, 2, 3, 4)})
        data = open(self.path, encoding="ascii").read().replace("1 2 3 4", "1 2 3 9")
        with open(self.path, "w", encoding="ascii") as stream:
            stream.write(data)
        with self.assertRaisesRegex(ValueError, "node reference"):
            read_tetra_mesh(self.path)

    def test_rejects_empty_mesh_writer_input(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            write_tetra_mesh(self.path, {}, {})


if __name__ == "__main__":
    unittest.main()
