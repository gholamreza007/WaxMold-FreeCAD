"""Tests for named MSH surface regions and thermal contact face pairing."""
import os
import sys
import tempfile
import unittest

ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0,ROOT)

from WaxMold.gmsh_msh_surface_regions import (
    GmshMshSurfaceRegionReader, resolve_contact_surface_pairs)
from WaxMold.thermal_analysis_contract import ThermalContactInterface
from WaxMold.units import Quantity


MSH22="""$MeshFormat
2.2 0 8
$EndMeshFormat
$PhysicalNames
4
2 11 "Wax Contact"
2 12 "Ceramic Contact"
3 21 "Wax"
3 22 "Ceramic"
$EndPhysicalNames
$Nodes
8
1 0 0 0
2 1 0 0
3 0 1 0
4 0 0 1
5 0 0 0
6 1 0 0
7 0 1 0
8 0 0 -1
$EndNodes
$Elements
4
101 2 2 11 31 1 2 3
102 2 2 12 32 5 6 7
201 4 2 21 41 1 2 3 4
202 4 2 22 42 5 7 6 8
$EndElements
"""

MSH41="""$MeshFormat
4.1 0 8
$EndMeshFormat
$PhysicalNames
4
2 11 "Wax Contact"
2 12 "Ceramic Contact"
3 21 "Wax"
3 22 "Ceramic"
$EndPhysicalNames
$Entities
0 0 2 2
1 0 0 0 1 1 0 1 11 0
2 0 0 0 1 1 0 1 12 0
3 0 0 0 1 1 1 1 21 0
4 0 0 -1 1 1 0 1 22 0
$EndEntities
$Nodes
1 8 1 8
3 3 0 8
1 2 3 4 5 6 7 8
0 0 0
1 0 0
0 1 0
0 0 1
0 0 0
1 0 0
0 1 0
0 0 -1
$EndNodes
$Elements
4 4 101 202
2 1 2 1
101 1 2 3
2 2 2 1
102 5 6 7
3 3 4 1
201 1 2 3 4
3 4 4 1
202 5 7 6 8
$EndElements
"""


class GmshSurfaceRegionTests(unittest.TestCase):
    def load(self, payload=MSH22):
        with tempfile.NamedTemporaryFile("w", encoding="ascii", delete=False) as stream:
            stream.write(payload)
            path=stream.name
        try:
            return GmshMshSurfaceRegionReader()(path)
        finally:
            os.unlink(path)

    def interface(self, tolerance=1e-8):
        return ThermalContactInterface(
            "wax-ceramic", "wax-region", "ceramic-region",
            Quantity(tolerance, "m"),
            conductance=Quantity(250.0, "W/(m2.K)"))

    def test_reads_named_linear_surface_groups_and_coordinates(self):
        data=self.load()
        self.assertEqual(data["groups"]["Wax Contact"][0]["nodes"],(1,2,3))
        self.assertEqual(data["groups"]["Ceramic Contact"][0]["nodes"],(5,6,7))
        self.assertEqual(data["coordinates"][7],(0.0,1.0,0.0))

    def test_reads_msh41_surface_entities_and_physical_groups(self):
        data=self.load(MSH41)
        self.assertEqual(data["groups"]["Wax Contact"][0]["entity_tag"],1)
        self.assertEqual(data["groups"]["Ceramic Contact"][0]["physical_tags"],(12,))
        self.assertEqual(data["coordinates"][8],(0.0,0.0,-1.0))

    def test_resolves_duplicate_node_contact_triangles(self):
        data=self.load()
        result=resolve_contact_surface_pairs(
            data,[self.interface()],
            {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},"m")
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["face_a"],(1,2,3))
        self.assertEqual(result[0]["face_b"],(5,6,7))
        self.assertEqual(result[0]["element_tag_a"],101)
        self.assertEqual(result[0]["element_tag_b"],102)
        self.assertAlmostEqual(result[0]["conductance"].base_value,250.0)

    def test_coordinate_unit_conversion_is_applied(self):
        data=self.load()
        interface=self.interface(1e-8)
        result=resolve_contact_surface_pairs(
            data,[interface],
            {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},"mm")
        self.assertEqual(len(result),1)

    def test_rejects_noncoincident_contact_triangles(self):
        data=self.load(MSH22.replace("7 0 1 0","7 0 1 0.01"))
        with self.assertRaisesRegex(ValueError,"exactly one coincident"):
            resolve_contact_surface_pairs(
                data,[self.interface()],
                {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},"m")

    def test_rejects_duplicate_surface_triangle(self):
        payload=MSH22.replace(
            "$Elements\\n4\\n101 2 2 11 31 1 2 3",
            "$Elements\\n5\\n101 2 2 11 31 1 2 3")
        payload=payload.replace(
            "102 2 2 12 32 5 6 7",
            "103 2 2 11 31 1 2 3\\n102 2 2 12 32 5 6 7")
        with self.assertRaisesRegex(ValueError,"duplicate or invalid triangles"):
            self.load(payload)

    def test_rejects_duplicate_element_tag(self):
        payload=MSH22.replace("102 2 2 12 32 5 6 7",
                              "101 2 2 12 32 5 6 7")
        with self.assertRaisesRegex(ValueError,"duplicate MSH element tag"):
            self.load(payload)

    def test_rejects_missing_surface_group(self):
        data=self.load()
        with self.assertRaisesRegex(ValueError,"absent"):
            resolve_contact_surface_pairs(
                data,[self.interface()],
                {"Wax Contact":"wax-region","Missing":"ceramic-region"},"m")

    def test_rejects_multiple_physical_names_for_one_contact_side(self):
        data=self.load()
        with self.assertRaisesRegex(ValueError,"exactly one"):
            resolve_contact_surface_pairs(
                data,[self.interface()],
                {"Wax Contact":"wax-region","Wax Contact Alias":"wax-region",
                 "Ceramic Contact":"ceramic-region"},"m")

    def test_contact_model_must_be_resolved(self):
        data=self.load()
        model_interface=ThermalContactInterface(
            "wax-ceramic","wax-region","ceramic-region",Quantity(1e-8,"m"),
            conductance_model_id="missing-model")
        with self.assertRaisesRegex(KeyError,"Missing contact conductance model"):
            resolve_contact_surface_pairs(
                data,[model_interface],
                {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},"m")

    def test_rejects_duplicate_contact_pair(self):
        data=self.load()
        with self.assertRaisesRegex(ValueError,"Duplicate contact"):
            resolve_contact_surface_pairs(
                data,[self.interface(),self.interface()],
                {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},"m")


if __name__=="__main__":
    unittest.main()
