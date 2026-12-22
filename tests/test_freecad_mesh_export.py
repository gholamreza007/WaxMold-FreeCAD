"""Tests for exporting referenced FreeCAD geometry to STEP."""
import hashlib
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
from WaxMold.mesh_adapter import GeometryEntityReference, MeshGenerationRequest, PhysicalRegion
from WaxMold.freecad_mesh_export import export_mesh_geometry


class Shape:
    Faces = [object()]
    Solids = [object()]
    def isNull(self):
        return False
    def isValid(self):
        return True


class Obj:
    def __init__(self):
        self.Shape = Shape()


class Doc:
    def __init__(self):
        self.objects = {"Cavity": Obj(), "Gate": Obj(), "Vent": Obj()}
    def getObject(self, name):
        return self.objects.get(name)


class PartStub:
    def __init__(self, payload=b"STEP fixture"):
        self.payload = payload
        self.exported = None
    def export(self, objects, path):
        self.exported = list(objects)
        with open(path, "wb") as stream:
            stream.write(self.payload)


def make_request(checksum=""):
    doc = "model.FCStd"
    return MeshGenerationRequest("Export test", "analysis", doc,
        MeshSpecification(Quantity(1, "mm"), Quantity(0.1, "mm")),
        [
            PhysicalRegion("Fluid", "fluid_volume",
                [GeometryEntityReference(doc, "Cavity", "solid")]),
            PhysicalRegion("Inlet", "inlet",
                [GeometryEntityReference(doc, "Gate", "face", "Face1")],
                boundary_condition_name="Injection"),
            PhysicalRegion("Outlet", "outlet",
                [GeometryEntityReference(doc, "Vent", "face", "Face1")],
                boundary_condition_name="Vent"),
            PhysicalRegion("Wall", "wall",
                [GeometryEntityReference(doc, "Cavity", "face", "Face1")],
                boundary_condition_name="Wall"),
        ], geometry_checksum_sha256=checksum)


class FreeCADMeshExportTests(unittest.TestCase):
    def test_exports_unique_referenced_objects_and_hashes_file(self):
        part = PartStub()
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "mesh-input.step")
            report = export_mesh_geometry(Doc(), make_request(), path, part_module=part)
            self.assertEqual(report.exported_object_names, ("Cavity", "Gate", "Vent"))
            self.assertEqual(len(part.exported), 3)
            self.assertEqual(report.sha256, hashlib.sha256(part.payload).hexdigest())
            self.assertEqual(report.byte_count, len(part.payload))

    def test_missing_referenced_object_is_rejected(self):
        doc = Doc()
        del doc.objects["Gate"]
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                export_mesh_geometry(doc, make_request(),
                    os.path.join(directory, "x.step"), part_module=PartStub())

    def test_stale_face_reference_is_rejected(self):
        request = make_request()
        regions = list(request.regions)
        regions[1] = PhysicalRegion("Inlet", "inlet",
            [GeometryEntityReference("model.FCStd", "Gate", "face", "Face9")],
            boundary_condition_name="Injection")
        stale = MeshGenerationRequest("Stale", "analysis", "model.FCStd",
            request.mesh_specification, regions)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                export_mesh_geometry(Doc(), stale,
                    os.path.join(directory, "x.step"), part_module=PartStub())

    def test_checksum_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                export_mesh_geometry(Doc(), make_request("0" * 64),
                    os.path.join(directory, "x.step"), part_module=PartStub())

    def test_existing_output_requires_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "x.step")
            open(path, "w").close()
            with self.assertRaises(FileExistsError):
                export_mesh_geometry(Doc(), make_request(), path, part_module=PartStub())


if __name__ == "__main__":
    unittest.main()
