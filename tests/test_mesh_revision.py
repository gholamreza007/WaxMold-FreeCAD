"""Tests for append-only mesh revision history."""
import hashlib
import os
import sys
import tempfile
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.mesh_model import (
    MeshArtifact, MeshFormat, MeshQualityMetrics, MeshStatus, MeshTopology,
)
from WaxMold.mesh_revision import MeshRevisionHistory, sha256_file


def make_artifact(path, payload=b"mesh-revision-a"):
    with open(path, "wb") as stream:
        stream.write(payload)
    return MeshArtifact(
        name="Test mesh", topology=MeshTopology.TETRAHEDRAL,
        file_format=MeshFormat.GMSH_MSH, generator="Gmsh",
        generator_version="4.15", coordinate_unit="mm",
        source_geometry_refs=["Part.Cavity"], node_count=4, element_count=1,
        status=MeshStatus.VALIDATED, artifact_uri=path,
        checksum_sha256=hashlib.sha256(payload).hexdigest(),
        element_counts={"tetrahedron": 1},
        quality=MeshQualityMetrics(minimum_gmsh_sicn=0.8),
    )


class MeshRevisionHistoryTests(unittest.TestCase):
    def test_append_and_verify_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact_path = os.path.join(directory, "mesh-1.msh")
            artifact = make_artifact(artifact_path)
            history = MeshRevisionHistory(os.path.join(directory, "history.json"))
            revision = history.record(artifact, expected_current_revision=0,
                                      notes="Initial mesh")
            self.assertEqual(revision.revision, 1)
            self.assertEqual(history.current_revision(), 1)
            self.assertTrue(history.verify(1)["valid"])
            self.assertEqual(history.list_revisions()[0]["artifact_checksum_sha256"],
                             sha256_file(artifact_path))

    def test_optimistic_revision_conflict_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = make_artifact(os.path.join(directory, "mesh.msh"))
            history = MeshRevisionHistory(os.path.join(directory, "history.json"))
            history.record(artifact)
            with self.assertRaisesRegex(RuntimeError, "changed"):
                history.record(artifact, expected_current_revision=0)

    def test_artifact_checksum_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "mesh.msh")
            artifact = make_artifact(path)
            with open(path, "ab") as stream:
                stream.write(b"tamper")
            history = MeshRevisionHistory(os.path.join(directory, "history.json"))
            with self.assertRaisesRegex(ValueError, "checksum"):
                history.record(artifact)

    def test_rollback_appends_new_entry_without_rewriting_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            first_path = os.path.join(directory, "mesh-1.msh")
            second_path = os.path.join(directory, "mesh-2.msh")
            first = make_artifact(first_path, b"first")
            second = make_artifact(second_path, b"second")
            history = MeshRevisionHistory(os.path.join(directory, "history.json"))
            history.record(first)
            history.record(second)
            rollback = history.rollback(1, expected_current_revision=2)
            self.assertEqual(rollback["revision"], 3)
            self.assertEqual(rollback["parent_revision"], 2)
            self.assertEqual(rollback["operation"], "rollback")
            self.assertEqual(rollback["artifact_uri"], first_path)
            self.assertEqual(history.current_revision(), 3)
            self.assertEqual(len(history.list_revisions()), 3)
            self.assertTrue(history.verify(3)["valid"])

    def test_rollback_rejects_missing_or_corrupt_target(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "mesh.msh")
            artifact = make_artifact(path)
            history = MeshRevisionHistory(os.path.join(directory, "history.json"))
            history.record(artifact)
            with open(path, "ab") as stream:
                stream.write(b"changed")
            with self.assertRaisesRegex(ValueError, "checksum"):
                history.rollback(1)

    def test_compare_reports_raw_quality_and_size_deltas(self):
        with tempfile.TemporaryDirectory() as directory:
            first = make_artifact(os.path.join(directory, "mesh-1.msh"), b"first")
            second = make_artifact(os.path.join(directory, "mesh-2.msh"), b"second")
            second.node_count = 6
            second.element_count = 2
            second.element_counts = {"tetrahedron": 2}
            second.quality = MeshQualityMetrics(minimum_gmsh_sicn=0.9)
            history = MeshRevisionHistory(os.path.join(directory, "history.json"))
            history.record(first)
            history.record(second)
            comparison = history.compare(1, 2)
            self.assertEqual(comparison["node_count_delta"], 2)
            self.assertEqual(comparison["element_count_delta"], 1)
            self.assertAlmostEqual(
                comparison["quality_delta"]["minimum_gmsh_sicn"]["delta"], 0.1)
            self.assertFalse(comparison["same_artifact"])
            self.assertIn("no quality-improvement claim", comparison["interpretation"])

    def test_verify_detects_modified_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "mesh.msh")
            artifact = make_artifact(path)
            history = MeshRevisionHistory(os.path.join(directory, "history.json"))
            history.record(artifact)
            with open(path, "ab") as stream:
                stream.write(b"modified")
            result = history.verify(1)
            self.assertFalse(result["valid"])
            self.assertEqual(result["reason"], "checksum_mismatch")

    def test_invalid_parent_and_operation_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = make_artifact(os.path.join(directory, "mesh.msh"))
            history = MeshRevisionHistory(os.path.join(directory, "history.json"))
            with self.assertRaises(ValueError):
                history.record(artifact, parent_revision=1)
            with self.assertRaises(ValueError):
                history.record(artifact, operation="overwrite")

    def test_history_sequence_corruption_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "history.json")
            history = MeshRevisionHistory(path)
            with open(path, "w", encoding="utf-8") as stream:
                stream.write('{"schema_version":1,"current_revision":4,"revisions":[]}')
            with self.assertRaisesRegex(ValueError, "sequence"):
                history.current_revision()


if __name__ == "__main__":
    unittest.main()
