"""Tests for named MSH surface regions and thermal contact face pairing."""
import os
import sys
import tempfile
import unittest

ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0,ROOT)

from WaxMold.gmsh_msh_surface_regions import (
    GmshMshSurfaceRegionReader, resolve_contact_surface_pairs,
    resolve_contact_surface_pairs_from_msh)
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


PERFECT_MSH="""$MeshFormat
2.2 0 8
$EndMeshFormat
$PhysicalNames
4
2 11 "Wax Perfect Contact"
2 12 "Ceramic Perfect Contact"
3 21 "Wax"
3 22 "Ceramic"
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
4
101 2 2 11 31 1 2 3
102 2 2 12 32 1 2 3
201 4 2 21 41 1 2 3 4
202 4 2 22 42 1 3 2 5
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

    def write_fixture(self, payload=MSH22):
        stream=tempfile.NamedTemporaryFile("w",encoding="ascii",delete=False)
        stream.write(payload)
        stream.close()
        self.addCleanup(lambda: os.path.exists(stream.name) and os.unlink(stream.name))
        return stream.name

    def test_msh_contact_resolution_validates_volume_boundary_ownership(self):
        path=self.write_fixture()
        interface=ThermalContactInterface(
            "wax-ceramic","wax-region","ceramic-region",Quantity(1e-8,"m"),
            conductance=Quantity(250,"W/(m2.K)"),
            side_a_surface_group="Wax Contact",
            side_b_surface_group="Ceramic Contact")
        result=resolve_contact_surface_pairs_from_msh(
            path,[interface],
            {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},
            {"Wax":"wax-region","Ceramic":"ceramic-region"},"m")
        self.assertEqual(result["audit"]["status"],
                         "contact_surface_volume_ownership_validated")
        self.assertEqual(result["audit"]["validated_contact_triangle_count"],2)
        self.assertEqual(len(result["contacts"]),1)

    def test_msh41_contact_resolution_validates_volume_boundary_ownership(self):
        path=self.write_fixture(MSH41)
        interface=ThermalContactInterface(
            "wax-ceramic","wax-region","ceramic-region",Quantity(1e-8,"m"),
            conductance=Quantity(250,"W/(m2.K)"),
            side_a_surface_group="Wax Contact",
            side_b_surface_group="Ceramic Contact")
        result=resolve_contact_surface_pairs_from_msh(
            path,[interface],
            {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},
            {"Wax":"wax-region","Ceramic":"ceramic-region"},"m")
        self.assertEqual(result["audit"]["status"],
                         "contact_surface_volume_ownership_validated")

    def test_msh_contact_resolution_rejects_coincident_surface_not_in_volume_mesh(self):
        payload=MSH22.replace("$Nodes\n8\n","$Nodes\n11\n")
        payload=payload.replace(
            "8 0 0 -1\n$EndNodes",
            "8 0 0 -1\n9 0 0 0\n10 1 0 0\n11 0 1 0\n$EndNodes")
        payload=payload.replace("101 2 2 11 31 1 2 3",
                                "101 2 2 11 31 9 10 11")
        path=self.write_fixture(payload)
        interface=ThermalContactInterface(
            "wax-ceramic","wax-region","ceramic-region",Quantity(1e-8,"m"),
            conductance=Quantity(250,"W/(m2.K)"),
            side_a_surface_group="Wax Contact",
            side_b_surface_group="Ceramic Contact")
        with self.assertRaisesRegex(ValueError,"external face of exactly one tetrahedron"):
            resolve_contact_surface_pairs_from_msh(
                path,[interface],
                {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},
                {"Wax":"wax-region","Ceramic":"ceramic-region"},"m")

    def test_msh_contact_resolution_rejects_wrong_volume_ownership(self):
        path=self.write_fixture()
        interface=ThermalContactInterface(
            "wax-ceramic","wax-region","ceramic-region",Quantity(1e-8,"m"),
            conductance=Quantity(250,"W/(m2.K)"),
            side_a_surface_group="Wax Contact",
            side_b_surface_group="Ceramic Contact")
        with self.assertRaisesRegex(ValueError,"external face of exactly one tetrahedron"):
            resolve_contact_surface_pairs_from_msh(
                path,[interface],
                {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},
                {"Wax":"wrong-region","Ceramic":"ceramic-region"},"m")

    def test_msh_contact_resolution_checks_request_mesh_checksum(self):
        path=self.write_fixture()
        interface=ThermalContactInterface(
            "wax-ceramic","wax-region","ceramic-region",Quantity(1e-8,"m"),
            conductance=Quantity(250,"W/(m2.K)"),
            side_a_surface_group="Wax Contact",
            side_b_surface_group="Ceramic Contact")
        with self.assertRaisesRegex(ValueError,"checksum"):
            resolve_contact_surface_pairs_from_msh(
                path,[interface],
                {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},
                {"Wax":"wax-region","Ceramic":"ceramic-region"},"m",
                expected_mesh_checksum_sha256="0"*64)

    def test_perfect_bonded_contact_requires_shared_nodes_and_two_region_owners(self):
        path=self.write_fixture(PERFECT_MSH)
        interface=ThermalContactInterface(
            "wax-ceramic-perfect","wax-region","ceramic-region",Quantity(1e-8,"m"),
            side_a_surface_group="Wax Perfect Contact",
            side_b_surface_group="Ceramic Perfect Contact",
            contact_mode="perfect_bonded")
        result=resolve_contact_surface_pairs_from_msh(
            path,[interface],
            {"Wax Perfect Contact":"wax-region",
             "Ceramic Perfect Contact":"ceramic-region"},
            {"Wax":"wax-region","Ceramic":"ceramic-region"},"m")
        self.assertEqual(result["contacts"][0]["contact_mode"],"perfect_bonded")
        self.assertEqual(set(result["contacts"][0]["face_a"]),
                         set(result["contacts"][0]["face_b"]))
        self.assertIsNone(result["contacts"][0]["conductance"])
        self.assertEqual(result["audit"]["validated_contact_triangle_count"],2)

    def test_perfect_bonded_contact_rejects_duplicate_interface_nodes(self):
        path=self.write_fixture(MSH22)
        interface=ThermalContactInterface(
            "wax-ceramic-perfect","wax-region","ceramic-region",Quantity(1e-8,"m"),
            side_a_surface_group="Wax Contact",
            side_b_surface_group="Ceramic Contact",
            contact_mode="perfect_bonded")
        with self.assertRaisesRegex(ValueError,"shared-node"):
            resolve_contact_surface_pairs_from_msh(
                path,[interface],
                {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},
                {"Wax":"wax-region","Ceramic":"ceramic-region"},"m")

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
        data=self.load(MSH22.replace("7 0 1 0","7 0 1 0.000005"))
        interface=self.interface(1e-8)
        mapping={"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"}
        result=resolve_contact_surface_pairs(data,[interface],mapping,"mm")
        self.assertEqual(len(result),1)
        with self.assertRaisesRegex(ValueError,"exactly one coincident"):
            resolve_contact_surface_pairs(data,[interface],mapping,"m")

    def test_rejects_noncoincident_contact_triangles(self):
        data=self.load(MSH22.replace("7 0 1 0","7 0 1 0.01"))
        with self.assertRaisesRegex(ValueError,"exactly one coincident"):
            resolve_contact_surface_pairs(
                data,[self.interface()],
                {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},"m")

    def test_rejects_quadrilateral_in_named_contact_surface(self):
        payload=MSH22.replace("$Elements\n4\n","$Elements\n5\n")
        payload=payload.replace(
            "201 4 2 21 41 1 2 3 4",
            "103 3 2 11 31 1 2 3 4\n201 4 2 21 41 1 2 3 4")
        with self.assertRaisesRegex(NotImplementedError,"linear 3-node triangles"):
            self.load(payload)

    def test_explicit_group_map_supports_multiple_contact_patches_between_same_regions(self):
        data={"coordinates":{
            1:(0,0,0),2:(1,0,0),3:(0,1,0),4:(0,0,0),5:(1,0,0),6:(0,1,0),
            7:(0,0,1),8:(1,0,1),9:(0,1,1),10:(0,0,1),11:(1,0,1),12:(0,1,1)},
            "groups":{
                "Wax patch 1":[{"element_tag":101,"nodes":(1,2,3)}],
                "Ceramic patch 1":[{"element_tag":102,"nodes":(4,5,6)}],
                "Wax patch 2":[{"element_tag":103,"nodes":(7,8,9)}],
                "Ceramic patch 2":[{"element_tag":104,"nodes":(10,11,12)}]}}
        first=self.interface()
        second=ThermalContactInterface(
            "wax-ceramic-2","wax-region","ceramic-region",Quantity(1e-8,"m"),
            conductance=Quantity(300.0,"W/(m2.K)"))
        mapping={"Wax patch 1":"wax-region","Ceramic patch 1":"ceramic-region",
                 "Wax patch 2":"wax-region","Ceramic patch 2":"ceramic-region"}
        with self.assertRaisesRegex(ValueError,"contact_surface_group_map"):
            resolve_contact_surface_pairs(data,[first,second],mapping,"m")
        result=resolve_contact_surface_pairs(data,[first,second],mapping,"m",
            contact_surface_group_map={
                "wax-ceramic":{"side_a":"Wax patch 1","side_b":"Ceramic patch 1"},
                "wax-ceramic-2":{"side_a":"Wax patch 2","side_b":"Ceramic patch 2"}})
        self.assertEqual(len(result),2)
        self.assertEqual(result[0]["surface_group_a"],"Wax patch 1")
        self.assertEqual(result[1]["surface_group_b"],"Ceramic patch 2")

    def test_contact_interface_uses_persisted_surface_group_names(self):
        data={"coordinates":{1:(0,0,0),2:(1,0,0),3:(0,1,0),
                             4:(0,0,0),5:(1,0,0),6:(0,1,0)},
              "groups":{"Wax Contact":[{"element_tag":11,"nodes":(1,2,3)}],
                        "Ceramic Contact":[{"element_tag":12,"nodes":(4,5,6)}]}}
        interface=ThermalContactInterface(
            "wax-ceramic","wax-region","ceramic-region",Quantity(1e-8,"m"),
            conductance=Quantity(250,"W/(m2.K)"),
            side_a_surface_group="Wax Contact",
            side_b_surface_group="Ceramic Contact")
        result=resolve_contact_surface_pairs(data,[interface],
            {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},"m")
        self.assertEqual(result[0]["surface_group_a"],"Wax Contact")
        self.assertEqual(result[0]["surface_group_b"],"Ceramic Contact")

    def test_rejects_duplicate_surface_triangle(self):
        payload=MSH22.replace(
            "$Elements\n4\n101 2 2 11 31 1 2 3",
            "$Elements\n5\n101 2 2 11 31 1 2 3")
        payload=payload.replace(
            "102 2 2 12 32 5 6 7",
            "103 2 2 11 31 1 2 3\n102 2 2 12 32 5 6 7")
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
        duplicate=ThermalContactInterface(
            "wax-ceramic-duplicate","wax-region","ceramic-region",Quantity(1e-8,"m"),
            conductance=Quantity(250.0,"W/(m2.K)"))
        with self.assertRaisesRegex(ValueError,"Duplicate contact"):
            resolve_contact_surface_pairs(
                data,[self.interface(),duplicate],
                {"Wax Contact":"wax-region","Ceramic Contact":"ceramic-region"},"m")


if __name__=="__main__":
    unittest.main()
