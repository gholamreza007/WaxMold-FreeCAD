"""Tests for the Gmsh backend using a deterministic API test double."""
import os
import sys
import tempfile
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.solver_interface import MeshSpecification
from WaxMold.mesh_adapter import (
    GeometryEntityReference, MeshGenerationRequest, PhysicalRegion, RegionRole,
)
from WaxMold.gmsh_backend import GmshMeshGenerator
from WaxMold.mesh_diagnostics_store import read_mesh_diagnostics


class FakeField:
    def __init__(self):
        self.next_id = 1
        self.fields = {}
        self.background = None
    def add(self, kind):
        field_id = self.next_id
        self.next_id += 1
        self.fields[field_id] = {"kind": kind, "numbers": {}, "lists": {}}
        return field_id
    def setNumbers(self, field_id, name, values):
        self.fields[field_id]["lists"][name] = list(values)
    def setNumber(self, field_id, name, value):
        self.fields[field_id]["numbers"][name] = value
    def setAsBackgroundMesh(self, field_id):
        self.background = field_id


class FakeMesh:
    def __init__(self):
        self.field = FakeField()
    def generate(self, dimension):
        assert dimension == 3

    def setOrder(self, order):
        self.order = order

    def getNodes(self):
        return list(range(1, 6)), [
            0,0,0, 1,0,0, 0,1,0, 0,0,1, 0,0,-1
        ], []

    def getElements(self, dimension):
        return [4], [[101, 102]], [[1, 2, 3, 4, 1, 3, 2, 5]]

    def getElementProperties(self, element_type):
        return ("Tetrahedron 4", 3, 1, 4, [], 4)

    def getElementQualities(self, tags, method):
        assert method == "minSICN"
        return [0.45, 0.62][:len(tags)]


class FakeModel:
    def __init__(self):
        self.mesh = FakeMesh()
        self.groups = []
        self.entities = {2: [(2, 11), (2, 12), (2, 13), (2, 14)], 3: [(3, 21)]}

    def getEntities(self, dimension):
        return self.entities[dimension]

    def addPhysicalGroup(self, dimension, tags):
        self.groups.append((dimension, tags))
        return 100 + len(self.groups)

    def setPhysicalName(self, dimension, tag, name):
        pass


class FakeOption:
    def setNumber(self, name, value):
        pass

    def getString(self, name):
        return "test-gmsh-1.0"


class FakeGmsh:
    def __init__(self):
        self.initialized = False
        self.model = FakeModel()
        self.option = FakeOption()
        self.opened = None
        self.written = None

    def isInitialized(self):
        return self.initialized

    def initialize(self):
        self.initialized = True

    def finalize(self):
        self.initialized = False

    def clear(self):
        pass

    def open(self, path):
        self.opened = path

    def write(self, path):
        self.written = path
        with open(path, "wb") as stream:
            stream.write(b"fake-msh-data")


def make_request(boundary_layers=0, local_refinement=False, internal_interface=False):
    doc = "geometry.step"
    regions = [
        PhysicalRegion("Fluid", RegionRole.FLUID_VOLUME,
            [GeometryEntityReference(doc, "Cavity", "solid")]),
        PhysicalRegion("Inlet", RegionRole.INLET,
            [GeometryEntityReference(doc, "Gate", "face", "Face1")],
            boundary_condition_name="Injection"),
        PhysicalRegion("Outlet", RegionRole.OUTLET,
            [GeometryEntityReference(doc, "Vent", "face", "Face2")],
            boundary_condition_name="Vent"),
        PhysicalRegion("Wall", RegionRole.WALL,
            [GeometryEntityReference(doc, "Cavity", "face", "Face3")],
            boundary_condition_name="Wall"),
    ]
    if internal_interface:
        regions.append(PhysicalRegion("Wax ceramic contact", RegionRole.INTERNAL_INTERFACE,
            [GeometryEntityReference(doc, "Cavity", "face", "Face4")]))
    spec = MeshSpecification(
        Quantity(1, "mm"), Quantity(0.1, "mm"),
        boundary_layer_count=boundary_layers,
        local_refinement_size=Quantity(0.2, "mm") if local_refinement else None,
        local_refinement_distance=Quantity(2.0, "mm") if local_refinement else None,
    )
    return MeshGenerationRequest("Test fill", "analysis-1", doc, spec, regions)


class GmshBackendTests(unittest.TestCase):
    def test_generates_artifact_and_closes_owned_session(self):
        gmsh = FakeGmsh()
        generator = GmshMeshGenerator(gmsh)
        with tempfile.TemporaryDirectory() as directory:
            geometry = os.path.join(directory, "geometry.step")
            output = os.path.join(directory, "mesh.msh")
            with open(geometry, "w") as stream:
                stream.write("STEP")
            request = make_request()
            resolved = {"Fluid": [21], "Inlet": [11],
                        "Outlet": [12], "Wall": [13]}
            report = generator.generate(request, geometry, output,
                lambda api, req: resolved, "mm")
            self.assertEqual(report.artifact.node_count, 5)
            self.assertEqual(report.artifact.element_count, 2)
            self.assertEqual(report.artifact.quality.minimum_gmsh_sicn, 0.45)
            self.assertEqual(report.artifact.quality.boundary_face_count, 6)
            self.assertGreater(report.artifact.quality.maximum_aspect_ratio, 1.0)
            self.assertEqual(report.artifact.status.value, "validated")
            self.assertIn("geometry_quality", report.artifact.metadata)
            self.assertEqual(report.defect_report["element_count"], 2)
            self.assertEqual(report.defect_report["defective_element_count"], 0)
            self.assertEqual(set(report.element_connectivity), {101, 102})
            self.assertEqual(len(report.node_coordinates), 5)
            self.assertEqual(report.element_connectivity[101], (1, 2, 3, 4))
            self.assertEqual(report.physical_group_manifest["Fluid"]["role"], "fluid_volume")
            self.assertEqual(report.physical_group_manifest["Fluid"]["dimension"], 3)
            self.assertEqual(report.physical_group_manifest["Fluid"]["entity_tags"], [21])
            self.assertEqual(report.physical_group_manifest["Fluid"]["gmsh_physical_tag"],
                             report.physical_group_tags["Fluid"])
            self.assertEqual(report.artifact.metadata["physical_group_manifest"],
                             report.physical_group_manifest)
            self.assertIn("defect_report", report.artifact.metadata)
            self.assertTrue(os.path.isfile(report.diagnostics_uri))
            sidecar = read_mesh_diagnostics(
                report.diagnostics_uri, report.diagnostics_checksum_sha256,
                report.artifact.checksum_sha256)
            self.assertEqual(sidecar["defect_report"]["element_count"], 2)
            self.assertEqual(sidecar["element_connectivity"]["101"], [1, 2, 3, 4])
            self.assertTrue(report.artifact.metadata["mesh_validation"]["passed"])
            self.assertIn("growth_rate", report.artifact.metadata["unapplied_controls"])
            self.assertEqual(len(report.artifact.checksum_sha256), 64)
            self.assertFalse(gmsh.initialized)

    def test_preserves_existing_gmsh_session(self):
        gmsh = FakeGmsh()
        gmsh.initialize()
        with tempfile.TemporaryDirectory() as directory:
            geometry = os.path.join(directory, "g.step")
            output = os.path.join(directory, "m.msh")
            open(geometry, "w").close()
            GmshMeshGenerator(gmsh).generate(
                make_request(), geometry, output,
                lambda api, req: {"Fluid": [21], "Inlet": [11],
                                   "Outlet": [12], "Wall": [13]}, "mm")
        self.assertTrue(gmsh.initialized)

    def test_missing_region_mapping_is_rejected(self):
        gmsh = FakeGmsh()
        with tempfile.TemporaryDirectory() as directory:
            geometry = os.path.join(directory, "g.step")
            output = os.path.join(directory, "m.msh")
            open(geometry, "w").close()
            with self.assertRaises(ValueError):
                GmshMeshGenerator(gmsh).generate(
                    make_request(), geometry, output,
                    lambda api, req: {"Fluid": [21]}, "mm")

    def test_unresolved_entity_tag_is_rejected(self):
        gmsh = FakeGmsh()
        with tempfile.TemporaryDirectory() as directory:
            geometry = os.path.join(directory, "g.step")
            output = os.path.join(directory, "m.msh")
            open(geometry, "w").close()
            with self.assertRaises(ValueError):
                GmshMeshGenerator(gmsh).generate(
                    make_request(), geometry, output,
                    lambda api, req: {"Fluid": [999], "Inlet": [11],
                                      "Outlet": [12], "Wall": [13]}, "mm")

    def test_boundary_layer_not_silently_ignored(self):
        gmsh = FakeGmsh()
        with tempfile.TemporaryDirectory() as directory:
            geometry = os.path.join(directory, "g.step")
            output = os.path.join(directory, "m.msh")
            open(geometry, "w").close()
            with self.assertRaises(NotImplementedError):
                GmshMeshGenerator(gmsh).generate(
                    make_request(2), geometry, output, lambda api, req: {}, "mm")

    def test_local_refinement_creates_distance_threshold_background_field(self):
        gmsh = FakeGmsh()
        with tempfile.TemporaryDirectory() as directory:
            geometry = os.path.join(directory, "g.step")
            output = os.path.join(directory, "m.msh")
            open(geometry, "w").close()
            report = GmshMeshGenerator(gmsh).generate(
                make_request(local_refinement=True), geometry, output,
                lambda api, req: {"Fluid": [21], "Inlet": [11],
                                  "Outlet": [12], "Wall": [13]}, "mm")
            fields = gmsh.model.mesh.field.fields
            self.assertEqual(len(fields), 2)
            self.assertEqual(fields[1]["kind"], "Distance")
            self.assertEqual(fields[1]["lists"]["FacesList"], [11, 12])
            self.assertEqual(fields[2]["kind"], "Threshold")
            self.assertEqual(fields[2]["numbers"]["SizeMin"], 0.2)
            self.assertEqual(fields[2]["numbers"]["SizeMax"], 1.0)
            self.assertEqual(fields[2]["numbers"]["DistMax"], 2.0)
            self.assertEqual(gmsh.model.mesh.field.background, 2)
            self.assertTrue(report.artifact.metadata["local_refinement_applied"])

    def test_internal_interface_is_registered_as_surface_physical_group(self):
        gmsh = FakeGmsh()
        with tempfile.TemporaryDirectory() as directory:
            geometry = os.path.join(directory, "g.step")
            output = os.path.join(directory, "m.msh")
            open(geometry, "w").close()
            req = make_request(internal_interface=True)
            resolved = {"Fluid": [21], "Inlet": [11], "Outlet": [12],
                        "Wall": [13], "Wax ceramic contact": [14]}
            report = GmshMeshGenerator(gmsh).generate(
                req, geometry, output, lambda api, request: resolved, "mm")
        self.assertIn((2, [14]), gmsh.model.groups)
        self.assertEqual(report.physical_group_manifest["Wax ceramic contact"]["role"],
                         "internal_interface")
        self.assertEqual(report.physical_group_manifest["Wax ceramic contact"]["dimension"], 2)

    def test_resolver_must_return_exact_region_name_set(self):
        gmsh = FakeGmsh()
        with tempfile.TemporaryDirectory() as directory:
            geometry = os.path.join(directory, "g.step")
            output = os.path.join(directory, "m.msh")
            open(geometry, "w").close()
            with self.assertRaisesRegex(ValueError, "exactly match"):
                GmshMeshGenerator(gmsh).generate(
                    make_request(), geometry, output,
                    lambda api, req: {"Fluid": [21], "Inlet": [11],
                        "Outlet": [12], "Wall": [13], "Unknown": [14]}, "mm")

    def test_duplicate_entity_tags_are_not_silently_deduplicated(self):
        gmsh = FakeGmsh()
        with tempfile.TemporaryDirectory() as directory:
            geometry = os.path.join(directory, "g.step")
            output = os.path.join(directory, "m.msh")
            open(geometry, "w").close()
            with self.assertRaisesRegex(ValueError, "unique within a region"):
                GmshMeshGenerator(gmsh).generate(
                    make_request(), geometry, output,
                    lambda api, req: {"Fluid": [21], "Inlet": [11,11],
                        "Outlet": [12], "Wall": [13]}, "mm")

    def test_existing_output_requires_overwrite(self):
        gmsh = FakeGmsh()
        with tempfile.TemporaryDirectory() as directory:
            geometry = os.path.join(directory, "g.step")
            output = os.path.join(directory, "m.msh")
            open(geometry, "w").close()
            open(output, "w").close()
            with self.assertRaises(FileExistsError):
                GmshMeshGenerator(gmsh).generate(
                    make_request(), geometry, output, lambda api, req: {}, "mm")


if __name__ == "__main__":
    unittest.main()
