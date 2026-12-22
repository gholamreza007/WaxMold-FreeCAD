"""Tests for solver-neutral mesh repair contracts."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.mesh_repair_contracts import (
    MeshRepairBackend, MeshRepairRequest, MeshRepairResult,
    MeshRepairStatus, MeshRepairStrategy,
)


class MeshRepairContractTests(unittest.TestCase):
    def setUp(self):
        self.digest = "a" * 64
        self.plan = {
            "planning_only": True,
            "zones": [{
                "zone_id": 1,
                "affected_element_tags": [10, 11],
                "protected_interface_faces": [[1, 2, 3]],
            }],
        }

    def request(self, **changes):
        values = dict(
            request_id="repair-001",
            source_mesh_uri="/work/source.msh",
            source_mesh_checksum_sha256=self.digest,
            source_geometry_refs=("Part001",),
            plan=self.plan,
            strategy=MeshRepairStrategy.AUTO_CONSERVATIVE,
        )
        values.update(changes)
        return MeshRepairRequest(**values)

    def test_request_serializes_solver_neutral_intent(self):
        request = self.request()
        data = request.to_dict()
        self.assertEqual(data["strategy"], "auto_conservative")
        self.assertEqual(data["source_geometry_refs"], ["Part001"])
        self.assertTrue(data["preserve_region_interfaces"])

    def test_request_rejects_invalid_checksum(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.request(source_mesh_checksum_sha256="bad")

    def test_request_requires_planning_only_plan(self):
        with self.assertRaisesRegex(ValueError, "planning-only"):
            self.request(plan={"planning_only": False, "zones": []})

    def test_request_enforces_zone_size_limit(self):
        with self.assertRaisesRegex(ValueError, "maximum_zone_elements"):
            self.request(maximum_zone_elements=1)

    def test_request_requires_interface_faces_when_preserving(self):
        plan = {"planning_only": True, "zones": [{"affected_element_tags": [1]}]}
        with self.assertRaisesRegex(ValueError, "Protected interface"):
            self.request(plan=plan)

    def test_validated_result_requires_artifact_checksum_and_evidence(self):
        with self.assertRaisesRegex(ValueError, "output artifact"):
            MeshRepairResult(
                "repair-001", MeshRepairStatus.VALIDATED, self.digest,
                "test", "1", validation_report={"passed": True},
                boundary_deviation_maximum=0.0,
            )

    def test_validated_result_requires_passing_report(self):
        with self.assertRaisesRegex(ValueError, "passing"):
            MeshRepairResult(
                "repair-001", MeshRepairStatus.VALIDATED, self.digest,
                "test", "1", output_mesh_uri="/work/repaired.msh",
                output_mesh_checksum_sha256="b" * 64,
                validation_report={"passed": False},
                boundary_deviation_maximum=0.0,
            )

    def test_validated_result_requires_boundary_measurement(self):
        with self.assertRaisesRegex(ValueError, "boundary deviation"):
            MeshRepairResult(
                "repair-001", MeshRepairStatus.VALIDATED, self.digest,
                "test", "1", output_mesh_uri="/work/repaired.msh",
                output_mesh_checksum_sha256="b" * 64,
                validation_report={"passed": True},
            )

    def test_repaired_unvalidated_result_keeps_validation_claim_separate(self):
        result = MeshRepairResult(
            "repair-001", MeshRepairStatus.REPAIRED_UNVALIDATED, self.digest,
            "test", "1", output_mesh_uri="/work/repaired.msh",
            output_mesh_checksum_sha256="b" * 64,
        )
        self.assertEqual(result.status.value, "repaired_unvalidated")

    def test_backend_interface_is_explicit(self):
        backend = MeshRepairBackend()
        with self.assertRaises(NotImplementedError):
            backend.supports(self.request())
        with self.assertRaises(NotImplementedError):
            backend.repair(self.request())


if __name__ == "__main__":
    unittest.main()


    def test_coordinator_verifies_artifact_hashes_and_preserved_interfaces(self):
        import hashlib
        import tempfile
        from pathlib import Path
        from WaxMold.mesh_repair_contracts import MeshRepairCoordinator

        class PassingBackend(MeshRepairBackend):
            name = "test-backend"
            version = "1"

            def supports(self, request):
                return True

            def repair(self, request):
                output.write_bytes(b"repaired mesh")
                digest = hashlib.sha256(output.read_bytes()).hexdigest()
                return MeshRepairResult(
                    request.request_id, MeshRepairStatus.VALIDATED,
                    request.source_mesh_checksum_sha256, self.name, self.version,
                    output_mesh_uri=str(output),
                    output_mesh_checksum_sha256=digest,
                    preserved_interface_faces=((3, 2, 1),),
                    boundary_deviation_maximum=0.001,
                    validation_report={"passed": True},
                )

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.msh"
            output = Path(directory) / "repaired.msh"
            source.write_bytes(b"source mesh")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            request = self.request(
                source_mesh_uri=str(source),
                source_mesh_checksum_sha256=digest,
                output_mesh_uri=str(output),
                maximum_boundary_deviation=0.01,
            )
            result = MeshRepairCoordinator().execute(request, PassingBackend())
            self.assertEqual(result.status, MeshRepairStatus.VALIDATED)

    def test_coordinator_rejects_source_mesh_mutation(self):
        import hashlib
        import tempfile
        from pathlib import Path
        from WaxMold.mesh_repair_contracts import MeshRepairCoordinator

        class MutatingBackend(MeshRepairBackend):
            name = "mutator"
            version = "1"

            def supports(self, request):
                return True

            def repair(self, request):
                Path(request.source_mesh_uri).write_bytes(b"tampered")
                raise RuntimeError("backend failed")

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.msh"
            source.write_bytes(b"source")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            request = self.request(source_mesh_uri=str(source),
                                   source_mesh_checksum_sha256=digest)
            with self.assertRaisesRegex(RuntimeError, "immutable source"):
                MeshRepairCoordinator().execute(request, MutatingBackend())

    def test_coordinator_rejects_output_overwrite_of_source(self):
        import hashlib
        import tempfile
        from pathlib import Path
        from WaxMold.mesh_repair_contracts import MeshRepairCoordinator

        class OverwriteBackend(MeshRepairBackend):
            name = "overwrite"
            version = "1"

            def supports(self, request):
                return True

            def repair(self, request):
                return MeshRepairResult(
                    request.request_id, MeshRepairStatus.REPAIRED_UNVALIDATED,
                    request.source_mesh_checksum_sha256, self.name, self.version,
                    output_mesh_uri=request.source_mesh_uri,
                    output_mesh_checksum_sha256=request.source_mesh_checksum_sha256,
                )

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.msh"
            source.write_bytes(b"source")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            request = self.request(source_mesh_uri=str(source),
                                   source_mesh_checksum_sha256=digest)
            with self.assertRaisesRegex(ValueError, "overwrite"):
                MeshRepairCoordinator().execute(request, OverwriteBackend())
