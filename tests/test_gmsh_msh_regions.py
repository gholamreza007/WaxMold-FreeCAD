"""Tests for tetrahedron physical/geometrical region metadata."""
import os
import sys
import tempfile
import unittest

ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0,ROOT)

from WaxMold.gmsh_msh_regions import GmshMshRegionReader


MSH22="""$MeshFormat
2.2 0 8
$EndMeshFormat
$PhysicalNames
2
3 7 "Ceramic Shell"
3 8 "Wax Core"
$EndPhysicalNames
$Nodes
5
1 0 0 0
2 1 0 0
3 0 1 0
4 0 0 1
5 0 0 -1
$EndNodes
$Elements
2
101 4 2 7 9 1 2 3 4
102 4 2 8 10 1 3 2 5
$EndElements
"""

MSH41="""$MeshFormat
4.1 0 8
$EndMeshFormat
$PhysicalNames
1
3 5 "Ceramic Shell"
$EndPhysicalNames
$Entities
0 0 0 1
1 0 0 0 1 1 1 1 5 0
$EndEntities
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


class GmshMshRegionReaderTests(unittest.TestCase):
    def read_text(self,payload):
        with tempfile.NamedTemporaryFile("w",encoding="ascii",delete=False) as stream:
            stream.write(payload)
            path=stream.name
        try:
            return GmshMshRegionReader()(path)
        finally:
            os.unlink(path)

    def test_reads_msh22_physical_and_geometrical_tags(self):
        result=self.read_text(MSH22)
        self.assertEqual(result[101]["entity_tag"],9)
        self.assertEqual(result[101]["physical_tags"],(7,))
        self.assertEqual(result[101]["physical_names"],("Ceramic Shell",))
        self.assertEqual(result[102]["physical_names"],("Wax Core",))

    def test_reads_msh41_entity_physical_groups(self):
        result=self.read_text(MSH41)
        self.assertEqual(result[101]["entity_tag"],1)
        self.assertEqual(result[101]["physical_tags"],(5,))
        self.assertEqual(result[102]["physical_names"],("Ceramic Shell",))

    def test_rejects_missing_v4_entity_reference(self):
        with self.assertRaisesRegex(ValueError,"unknown volume entity"):
            self.read_text(MSH41.replace("3 1 4 2","3 99 4 2"))

    def test_rejects_duplicate_physical_name(self):
        payload=MSH22.replace('3 8 "Wax Core"','3 8 "Ceramic Shell"')
        with self.assertRaisesRegex(ValueError,"Duplicate MSH physical"):
            self.read_text(payload)

    def test_rejects_malformed_entity_physical_count(self):
        payload=MSH41.replace("1 0 0 0 1 1 1 1 5 0","1 0 0 0 1 1 1 2 5 0")
        with self.assertRaises(ValueError):
            self.read_text(payload)


if __name__=="__main__":
    unittest.main()
