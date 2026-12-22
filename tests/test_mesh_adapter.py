"""Tests for geometry-to-mesh request and physical-region mapping."""
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.solver_interface import MeshSpecification
from WaxMold.mesh_adapter import (
    GeometryEntityReference, GeometryEntityKind, MeshGenerationRequest,
    PhysicalRegion, RegionRole, physical_region_dimension,
)


def make_request():
    doc = "wax-project.FCStd"
    regions = [
        PhysicalRegion("Cavity volume", RegionRole.FLUID_VOLUME,
            [GeometryEntityReference(doc, "Cavity", GeometryEntityKind.SOLID)]),
        PhysicalRegion("Injection gate", RegionRole.INLET,
            [GeometryEntityReference(doc, "Gate", GeometryEntityKind.FACE, "Face12")],
            boundary_condition_name="Injection"),
        PhysicalRegion("Air vent", RegionRole.OUTLET,
            [GeometryEntityReference(doc, "Vent", GeometryEntityKind.FACE, "Face4")],
            boundary_condition_name="Vent"),
        PhysicalRegion("Mold contact", RegionRole.WALL,
            [GeometryEntityReference(doc, "Cavity", GeometryEntityKind.FACE, "Face1")],
            boundary_condition_name="Cavity wall"),
    ]
    return MeshGenerationRequest("Wax flow mesh", "analysis-01", doc,
        MeshSpecification(Quantity(1, "mm"), Quantity(0.1, "mm")),
        regions, geometry_revision_ref="rev-17", geometry_checksum_sha256="b" * 64)


class MeshAdapterContractTests(unittest.TestCase):
    def test_physical_region_dimensions_include_internal_interfaces(self):
        self.assertEqual(physical_region_dimension(RegionRole.FLUID_VOLUME),3)
        for role in (RegionRole.INLET,RegionRole.OUTLET,RegionRole.WALL,
                     RegionRole.INTERNAL_INTERFACE):
            self.assertEqual(physical_region_dimension(role),2)

    def test_request_round_trip(self):
        restored = MeshGenerationRequest.from_json(make_request().to_json())
        self.assertEqual(restored.regions[1].boundary_condition_name, "Injection")
        self.assertEqual(restored.regions[1].entities[0].subelement_ref, "Face12")
        self.assertEqual(restored.analysis_request_id, "analysis-01")

    def test_boundary_face_requires_subelement(self):
        with self.assertRaises(ValueError):
            GeometryEntityReference("doc.FCStd", "Part", GeometryEntityKind.FACE)

    def test_boundary_region_requires_condition_mapping(self):
        with self.assertRaises(ValueError):
            PhysicalRegion("Inlet", RegionRole.INLET, [
                GeometryEntityReference("doc.FCStd", "Part", "face", "Face1")])

    def test_exactly_one_fluid_region_and_required_boundary_roles(self):
        base = make_request()
        with self.assertRaises(ValueError):
            MeshGenerationRequest("No fluid", "a", "doc", base.mesh_specification,
                [r for r in base.regions if r.role != RegionRole.FLUID_VOLUME])
        with self.assertRaises(ValueError):
            MeshGenerationRequest("Two fluids", "a", "doc", base.mesh_specification,
                base.regions + [PhysicalRegion("Other fluid", RegionRole.FLUID_VOLUME,
                    [GeometryEntityReference("doc", "Other", "solid")])])

    def test_unique_region_names_ids_and_boundary_mappings(self):
        base = make_request()
        regions = list(base.regions)
        regions[-1] = PhysicalRegion("Wall duplicate", "wall",
            [GeometryEntityReference("doc", "Other", "face", "Face99")],
            boundary_condition_name="Vent")
        with self.assertRaises(ValueError):
            MeshGenerationRequest("Duplicate mapping", "a", "doc",
                                  base.mesh_specification, regions)

    def test_region_entities_must_belong_to_declared_document(self):
        base = make_request()
        regions = list(base.regions)
        regions[0] = PhysicalRegion("Cavity volume", RegionRole.FLUID_VOLUME,
            [GeometryEntityReference("other.FCStd", "Cavity", "solid")])
        with self.assertRaises(ValueError):
            MeshGenerationRequest("Wrong document", "a", "wax-project.FCStd",
                                  base.mesh_specification, regions)

    def test_geometry_checksum_validation(self):
        base = make_request()
        with self.assertRaises(ValueError):
            MeshGenerationRequest("Bad checksum", "a", "doc",
                base.mesh_specification, base.regions,
                geometry_checksum_sha256="bad")


if __name__ == "__main__":
    unittest.main()
