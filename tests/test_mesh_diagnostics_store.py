"""Tests for compressed, checksummed mesh diagnostics sidecars."""
import gzip
import hashlib
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.mesh_diagnostics_store import (
    read_mesh_diagnostics, write_mesh_diagnostics,
)


def fake_report():
    artifact = SimpleNamespace(
        mesh_id="mesh-123",
        checksum_sha256="a" * 64,
        coordinate_unit="mm",
    )
    return SimpleNamespace(
        artifact=artifact,
        defect_report={
            "element_count": 1,
            "defective_element_count": 1,
            "defects": [{"element_tag": 42, "reasons": ["low_quality"]}],
        },
        node_coordinates={
            1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0),
            3: (0.0, 1.0, 0.0), 4: (0.0, 0.0, 1.0),
        },
        element_connectivity={42: (1, 2, 3, 4)},
    )


class MeshDiagnosticsStoreTests(unittest.TestCase):
    def test_round_trip_and_deterministic_checksum(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "mesh.diagnostics.json.gz")
            first = write_mesh_diagnostics(fake_report(), path)
            payload = read_mesh_diagnostics(
                path, first["checksum_sha256"], "a" * 64)
            self.assertEqual(payload["mesh_id"], "mesh-123")
            self.assertEqual(payload["defect_report"]["defects"][0]["element_tag"], 42)
            self.assertEqual(payload["node_coordinates"]["1"], [0.0, 0.0, 0.0])
            self.assertEqual(payload["element_connectivity"]["42"], [1, 2, 3, 4])
            second = write_mesh_diagnostics(fake_report(), path)
            self.assertEqual(first["checksum_sha256"], second["checksum_sha256"])

    def test_sidecar_checksum_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "mesh.gz")
            write_mesh_diagnostics(fake_report(), path)
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                read_mesh_diagnostics(path, "0" * 64)

    def test_expected_sidecar_checksum_is_mandatory(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "mesh.gz")
            write_mesh_diagnostics(fake_report(), path)
            with self.assertRaisesRegex(ValueError, "checksum is required"):
                read_mesh_diagnostics(path)

    def test_mesh_artifact_checksum_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "mesh.gz")
            info = write_mesh_diagnostics(fake_report(), path)
            with self.assertRaisesRegex(ValueError, "different mesh"):
                read_mesh_diagnostics(path, info["checksum_sha256"], "b" * 64)

    def test_corrupt_payload_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "mesh.gz")
            with open(path, "wb") as stream:
                stream.write(b"not-gzip")
            with self.assertRaisesRegex(ValueError, "corrupt or unreadable"):
                read_mesh_diagnostics(path, hashlib.sha256(b"not-gzip").hexdigest())

    def test_missing_sidecar_is_rejected(self):
        with self.assertRaises(FileNotFoundError):
            read_mesh_diagnostics("/missing/waxmold-sidecar.gz")

    def test_empty_path_is_rejected(self):
        with self.assertRaises(ValueError):
            write_mesh_diagnostics(fake_report(), "")


if __name__ == "__main__":
    unittest.main()
