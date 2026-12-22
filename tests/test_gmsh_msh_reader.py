"""Tests for the independent ASCII Gmsh MSH connectivity reader."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.gmsh_msh_reader import GmshMshConnectivityReader


MSH22 = """$MeshFormat
2.2 0 8
$EndMeshFormat
$Nodes
10
1 0 0 0
2 1 0 0
3 0 1 0
4 0 0 1
5 0 0 -1
6 0.5 0 0
7 0.5 0.5 0
8 0 0.5 0
9 0 0 0.5
10 0 0 -0.5
$EndNodes
$Elements
3
1 2 0 1 2 3
101 4 2 7 9 1 2 3 4
102 11 0 1 2 3 4 5 6 7 8 9 10
$EndElements
"""

MSH41 = """$MeshFormat
4.1 0 8
$EndMeshFormat
$Nodes
1 5 1 5
3 1 0 5
1 2 3 4 5
0 0 0
1 0 0
0 1 0
0 0 1
0 0 -1
$EndNodes
$Elements
1 2 101 102
3 1 4 2
101 1 2 3 4
102 1 3 2 5
$EndElements
"""


class GmshMshReaderTests(unittest.TestCase):
    def read_text(self, payload):
        with tempfile.NamedTemporaryFile("w", encoding="ascii", delete=False) as stream:
            stream.write(payload)
            path = stream.name
        try:
            return GmshMshConnectivityReader()(path)
        finally:
            os.unlink(path)

    def test_reads_msh_22_linear_and_quadratic_tetrahedra(self):
        result = self.read_text(MSH22)
        self.assertEqual(result[101], (1, 2, 3, 4))
        self.assertEqual(result[102], (1, 2, 3, 4, 5, 6, 7, 8, 9, 10))
        self.assertEqual(len(result), 2)

    def test_reads_msh_41_node_and_element_blocks(self):
        result = self.read_text(MSH41)
        self.assertEqual(result, {
            101: (1, 2, 3, 4),
            102: (1, 3, 2, 5),
        })

    def test_rejects_binary_file(self):
        payload = MSH22.replace("2.2 0 8", "2.2 1 8")
        with self.assertRaisesRegex(NotImplementedError, "Binary"):
            self.read_text(payload)

    def test_rejects_missing_node_reference(self):
        payload = MSH22.replace("101 4 2 7 9 1 2 3 4",
                                "101 4 2 7 9 1 2 3 99")
        with self.assertRaisesRegex(ValueError, "absent from MSH Nodes"):
            self.read_text(payload)

    def test_rejects_duplicate_node_tag(self):
        payload = MSH22.replace("5\n1 0 0 0", "5\n1 0 0 0")
        payload = payload.replace("2 1 0 0", "1 1 0 0")
        with self.assertRaisesRegex(ValueError, "duplicate MSH node"):
            self.read_text(payload)

    def test_rejects_malformed_element_count(self):
        payload = MSH22.replace("$Elements\n3", "$Elements\n4")
        with self.assertRaisesRegex(ValueError, "element count"):
            self.read_text(payload)

    def test_rejects_missing_required_section(self):
        with self.assertRaisesRegex(ValueError, "Nodes"):
            self.read_text(MSH22.replace(MSH22[MSH22.index("$Nodes"):MSH22.index("$EndNodes")+10], ""))

    def test_rejects_unknown_msh_version(self):
        payload = MSH22.replace("2.2 0 8", "1.0 0 8")
        with self.assertRaisesRegex(NotImplementedError, "Only Gmsh"):
            self.read_text(payload)


if __name__ == "__main__":
    unittest.main()
