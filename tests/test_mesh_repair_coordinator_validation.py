"""Coordinator tests for independent replacement connectivity validation."""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.mesh_repair_contracts import (
    MeshRepairBackend, MeshRepairCoordinator, MeshRepairRequest,
    MeshRepairResult, MeshRepairStatus,
)


class FixtureBackend(MeshRepairBackend):
    name = "fixture"
    version = "1"

    def __init__(self, output, connectivity=None):
        self.output = output
        self.connectivity = connectivity

    def supports(self, request):
        return True

    def repair(self, request):
        self.output.write_text("""$MeshFormat
2.2 0 8
$EndMeshFormat
$Nodes
4
1 0 0 0
2 1 0 0
3 0 1 0
4 0 0 1
$EndNodes
$Elements
1
100 4 0 1 2 3 4
$EndElements
""", encoding="ascii")
        digest = hashlib.sha256(self.output.read_bytes()).hexdigest()
        return MeshRepairResult(
            request.request_id, MeshRepairStatus.VALIDATED,
            request.source_mesh_checksum_sha256, self.name, self.version,
            output_mesh_uri=str(self.output),
            output_mesh_checksum_sha256=digest,
            preserved_interface_faces=((3, 2, 1),),
            boundary_deviation_maximum=0.001,
            validation_report={"passed": True},
        )


class MeshRepairCoordinatorValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.source = self.directory / "source.msh"
        self.output = self.directory / "replacement.msh"
        self.source.write_bytes(b"source artifact")
        self.digest = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.request = MeshRepairRequest(
            request_id="independent-validation",
            source_mesh_uri=str(self.source),
            source_mesh_checksum_sha256=self.digest,
            source_geometry_refs=("Part001",),
            plan={
                "planning_only": True,
                "zones": [{
                    "zone_id": 1,
                    "affected_element_tags": [1],
                    "protected_interface_faces": [[1, 2, 3]],
                }],
            },
            output_mesh_uri=str(self.output),
        )

    def tearDown(self):
        self.temp.cleanup()

    def backend(self, connectivity=None):
        return FixtureBackend(self.output, connectivity)

    def test_default_reader_parses_real_msh_artifact(self):
        result = MeshRepairCoordinator().execute(self.request, self.backend())
        self.assertEqual(result.status, MeshRepairStatus.VALIDATED)

    def test_custom_reader_can_validate_an_alternate_artifact_contract(self):
        coordinator = MeshRepairCoordinator(
            connectivity_reader=lambda path: {100: (1, 2, 3, 4)})
        result = coordinator.execute(self.request, self.backend())
        self.assertEqual(result.status, MeshRepairStatus.VALIDATED)

    def test_rejects_backend_claim_when_independent_mesh_loses_interface(self):
        coordinator = MeshRepairCoordinator(
            connectivity_reader=lambda path: {100: (1, 2, 4, 5)})
        with self.assertRaisesRegex(ValueError, "Independent replacement-boundary validation failed"):
            coordinator.execute(self.request, self.backend())

    def test_rejects_nonmanifold_output_from_independent_reader(self):
        cells = {
            100: (1, 2, 3, 4),
            101: (1, 3, 2, 5),
            102: (1, 2, 3, 6),
        }
        coordinator = MeshRepairCoordinator(connectivity_reader=lambda path: cells)
        with self.assertRaisesRegex(ValueError, "nonmanifold_faces"):
            coordinator.execute(self.request, self.backend())

    def test_rejects_backend_output_path_different_from_requested_path(self):
        alternate = self.directory / "alternate.msh"
        class WrongPathBackend(FixtureBackend):
            def repair(inner, request):
                inner.output = alternate
                return super(WrongPathBackend, inner).repair(request)
        with self.assertRaisesRegex(ValueError, "does not match the requested output"):
            MeshRepairCoordinator().execute(
                self.request, WrongPathBackend(self.output))
    def test_supports_callback_cannot_mutate_source(self):
        class MutatingSupportBackend(FixtureBackend):
            def supports(inner, request):
                Path(request.source_mesh_uri).write_bytes(b"tampered")
                return True

        with self.assertRaisesRegex(RuntimeError, r"supports\(\) modified"):
            MeshRepairCoordinator(connectivity_reader=lambda path: {}).execute(
                self.request, MutatingSupportBackend(self.output))


if __name__ == "__main__":
    unittest.main()
