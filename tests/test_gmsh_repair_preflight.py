"""Tests for Gmsh local repair preflight."""
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.mesh_diagnostics_store import write_mesh_diagnostics
from WaxMold.gmsh_repair_preflight import prepare_gmsh_repair_preflight


class GmshRepairPreflightTests(unittest.TestCase):
    def setUp(self):
        self.connectivity = {
            10: (1, 2, 3, 4),
            20: (1, 3, 2, 5),
        }
        self.coordinates = {
            1: (0.0, 0.0, 0.0),
            2: (1.0, 0.0, 0.0),
            3: (0.0, 1.0, 0.0),
            4: (0.0, 0.0, 1.0),
            5: (0.0, 0.0, -1.0),
        }

    def _sidecar(self, directory):
        artifact = SimpleNamespace(
            mesh_id="mesh-001",
            checksum_sha256="a" * 64,
            coordinate_unit="mm",
        )
        report = SimpleNamespace(
            artifact=artifact,
            defect_report={"element_count": 2, "defective_element_count": 1},
            node_coordinates=self.coordinates,
            element_connectivity=self.connectivity,
        )
        path = os.path.join(directory, "mesh.diagnostics.json.gz")
        result = write_mesh_diagnostics(report, path)
        return path, result["checksum_sha256"]

    def test_preflight_extracts_zone_and_coordinates(self):
        with tempfile.TemporaryDirectory() as directory:
            path, sidecar_hash = self._sidecar(directory)
            plan = {
                "planning_only": True,
                "zones": [{
                    "zone_id": 1,
                    "affected_element_tags": [10],
                    "protected_interface_faces": [[1, 2, 3]],
                }],
            }
            result = prepare_gmsh_repair_preflight(
                path, sidecar_hash, "a" * 64, plan)
            self.assertEqual(result.status, "preflight_ready")
            zone = result.zones[0]
            self.assertEqual(zone["boundary"]["selected_element_tags"], [10])
            self.assertEqual(
                zone["boundary"]["interior_interface_faces"][0]["outside_element"], 20)
            self.assertEqual(
                zone["boundary_node_coordinates"]["1"], [0.0, 0.0, 0.0])
            self.assertEqual(
                zone["oriented_surface"]["status"], "closed_oriented_surface")
            self.assertEqual(len(zone["oriented_surface"]["triangles"]), 4)

    def test_rejects_wrong_mesh_checksum(self):
        with tempfile.TemporaryDirectory() as directory:
            path, sidecar_hash = self._sidecar(directory)
            with self.assertRaisesRegex(ValueError, "different mesh"):
                prepare_gmsh_repair_preflight(
                    path, sidecar_hash, "b" * 64,
                    {"planning_only": True, "zones": []})

    def test_rejects_plan_interface_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            path, sidecar_hash = self._sidecar(directory)
            plan = {
                "planning_only": True,
                "zones": [{
                    "zone_id": 1,
                    "affected_element_tags": [10],
                    "protected_interface_faces": [[1, 2, 4]],
                }],
            }
            with self.assertRaisesRegex(ValueError, "do not match"):
                prepare_gmsh_repair_preflight(
                    path, sidecar_hash, "a" * 64, plan)

    def test_rejects_overlapping_zones(self):
        with tempfile.TemporaryDirectory() as directory:
            path, sidecar_hash = self._sidecar(directory)
            plan = {
                "planning_only": True,
                "zones": [
                    {"zone_id": 1, "affected_element_tags": [10],
                     "protected_interface_faces": [[1, 2, 3]]},
                    {"zone_id": 2, "affected_element_tags": [10],
                     "protected_interface_faces": [[1, 2, 3]]},
                ],
            }
            with self.assertRaisesRegex(ValueError, "overlap"):
                prepare_gmsh_repair_preflight(
                    path, sidecar_hash, "a" * 64, plan)

    def test_rejects_untrusted_sidecar_checksum(self):
        with tempfile.TemporaryDirectory() as directory:
            path, _ = self._sidecar(directory)
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                prepare_gmsh_repair_preflight(
                    path, "0" * 64, "a" * 64,
                    {"planning_only": True, "zones": []})


if __name__ == "__main__":
    unittest.main()
