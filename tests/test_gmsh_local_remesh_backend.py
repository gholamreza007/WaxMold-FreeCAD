"""Contract tests for the Gmsh local remesh backend."""
import os
import sys
import unittest
import tempfile
from types import SimpleNamespace

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.gmsh_local_remesh_backend import GmshLocalRemeshBackend
from WaxMold.mesh_repair_contracts import (
    MeshRepairRequest,
    MeshRepairStatus,
    MeshRepairStrategy,
)


class FakeMesher:
    def __init__(self):
        self.calls = []

    def generate(self, surface, coordinates, output_uri, **kwargs):
        self.calls.append((surface, coordinates, output_uri, kwargs))
        return SimpleNamespace(
            output_mesh_uri=output_uri,
            output_mesh_checksum_sha256="b" * 64,
            tetrahedron_count=12,
            node_count=18,
            mesh_size_min=kwargs["mesh_size_min"],
            mesh_size_max=kwargs["mesh_size_max"],
            classification_angle_degrees=kwargs["classification_angle_degrees"],
            curve_angle_degrees=kwargs["curve_angle_degrees"],
            boundary_conformity_report={
                "passed": True,
                "expected_face_count": 8,
                "actual_boundary_face_count": 8,
            },
            warnings=("fake mesher warning",),
        )


class GmshLocalRemeshBackendTests(unittest.TestCase):
    def setUp(self):
        self.mesher = FakeMesher()
        self.preflight = SimpleNamespace(
            status="preflight_ready",
            coordinate_unit="mm",
            zones=({
                "zone_id": 1,
                "boundary": {
                    "external_faces": [],
                    "nonmanifold_faces": [],
                    "interior_interface_faces": [{"nodes": [1, 2, 3]}],
                },
                "oriented_surface": {
                    "status": "closed_oriented_surface",
                    "triangles": [[1, 3, 2], [1, 2, 4], [2, 3, 4], [3, 1, 4]],
                    "connected_components": [[0, 1, 2, 3]],
                },
                "boundary_node_coordinates": {
                    "1": [0, 0, 0],
                    "2": [1, 0, 0],
                    "3": [0, 1, 0],
                    "4": [0, 0, 1],
                },
            },),
            warnings=("preflight warning",),
        )
        self.gmsh = SimpleNamespace(__version__="test-gmsh")
        self.stitch_calls = []
        def fake_stitcher(*args, **kwargs):
            self.stitch_calls.append((args, kwargs))
            return SimpleNamespace(
                output_mesh_uri=args[2],
                output_mesh_checksum_sha256="d" * 64,
                to_dict=lambda: {"status": "stitched_unvalidated", "interface_face_count": 1},
                warnings=("fake stitch warning",),
            )
        self.backend = GmshLocalRemeshBackend(
            self.gmsh,
            mesher_factory=lambda gmsh: self.mesher,
            preflight_builder=lambda *args: self.preflight,
            stitcher=fake_stitcher,
        )
        self.request = MeshRepairRequest(
            request_id="gmsh-local-1",
            source_mesh_uri="/tmp/source.msh",
            source_mesh_checksum_sha256="a" * 64,
            source_geometry_refs=("Solid001",),
            plan={
                "planning_only": True,
                "zones": [{
                    "zone_id": 1,
                    "affected_element_tags": [10, 11],
                    "protected_interface_faces": [[1, 2, 3]],
                    "blocked_reasons": [],
                }],
            },
            strategy=MeshRepairStrategy.LOCAL_REMESH,
            output_mesh_uri="/tmp/replacement.msh",
            metadata={
                "diagnostics_uri": "/tmp/source.msh.diagnostics.json.gz",
                "diagnostics_checksum_sha256": "c" * 64,
                "mesh_size_min": 0.2,
                "mesh_size_max": 1.0,
            },
        )

    def test_supports_one_eligible_local_zone(self):
        self.assertTrue(self.backend.supports(self.request))

    def test_rejects_other_strategy(self):
        self.request = MeshRepairRequest(
            request_id="gmsh-local-2",
            source_mesh_uri="/tmp/source.msh",
            source_mesh_checksum_sha256="a" * 64,
            source_geometry_refs=("Solid001",),
            plan={"planning_only": True, "zones": [{
                "zone_id": 1, "affected_element_tags": [10],
                "protected_interface_faces": [], "blocked_reasons": [],
            }]},
            strategy=MeshRepairStrategy.ORIENTATION_ONLY,
            output_mesh_uri="/tmp/replacement.msh",
            metadata=self.request.metadata,
        )
        self.assertFalse(self.backend.supports(self.request))

    def test_rejects_blocked_or_multiple_zones(self):
        blocked = dict(self.request.plan["zones"][0], blocked_reasons=["manual"])
        self.request = MeshRepairRequest(
            request_id="gmsh-local-3",
            source_mesh_uri="/tmp/source.msh",
            source_mesh_checksum_sha256="a" * 64,
            source_geometry_refs=("Solid001",),
            plan={"planning_only": True, "zones": [blocked]},
            strategy=MeshRepairStrategy.LOCAL_REMESH,
            output_mesh_uri="/tmp/replacement.msh",
            metadata=self.request.metadata,
        )
        self.assertFalse(self.backend.supports(self.request))

    def test_rejects_missing_artifact_metadata(self):
        self.request = MeshRepairRequest(
            request_id="gmsh-local-4",
            source_mesh_uri="/tmp/source.msh",
            source_mesh_checksum_sha256="a" * 64,
            source_geometry_refs=("Solid001",),
            plan=self.request.plan,
            strategy=MeshRepairStrategy.LOCAL_REMESH,
            output_mesh_uri="/tmp/replacement.msh",
            metadata={},
        )
        self.assertFalse(self.backend.supports(self.request))

    def test_rejects_nonfinite_mesh_size_and_bad_sidecar_checksum(self):
        self.request.metadata["mesh_size_min"] = float("nan")
        self.assertFalse(self.backend.supports(self.request))
        self.request.metadata["mesh_size_min"] = 0.2
        self.request.metadata["diagnostics_checksum_sha256"] = "invalid"
        self.assertFalse(self.backend.supports(self.request))
    def test_returns_unvalidated_replacement_region_artifact(self):
        result = self.backend.repair(self.request)
        self.assertEqual(result.status, MeshRepairStatus.REPAIRED_UNVALIDATED)
        self.assertEqual(result.output_mesh_uri, self.request.output_mesh_uri)
        self.assertEqual(result.output_mesh_checksum_sha256, "d" * 64)
        self.assertEqual(result.validation_report["source_mesh_stitching"]["status"], "stitched_unvalidated")
        self.assertEqual(len(self.stitch_calls), 1)
        self.assertEqual(self.stitch_calls[0][0][0], self.request.source_mesh_uri)
        self.assertEqual(self.stitch_calls[0][0][2], self.request.output_mesh_uri)
        self.assertEqual(self.stitch_calls[0][0][3], [10, 11])
        self.assertEqual(self.stitch_calls[0][0][4], [[1, 2, 3]])
        self.assertEqual(result.modified_element_tags, (10, 11))
        self.assertEqual(result.preserved_interface_faces, ((1, 2, 3),))
        self.assertEqual(result.validation_report["geometry_deviation"], "not_measured")
        self.assertEqual(result.provenance["coordinate_unit"], "mm")
        self.assertEqual(len(self.mesher.calls), 1)

    def test_passes_cad_surface_and_tolerance_to_stitcher(self):
        self.request.metadata["maximum_cad_deviation"] = 0.05
        provider_calls = []
        def provider(request, preflight, zone):
            provider_calls.append((request, preflight, zone))
            return {
                "triangles": (((0,0,0), (1,0,0), (0,1,0)),),
                "coordinate_unit": "mm",
                "linear_deflection": 0.01,
            }
        backend = GmshLocalRemeshBackend(
            self.gmsh, mesher_factory=lambda gmsh: self.mesher,
            preflight_builder=lambda *args: self.preflight,
            stitcher=self.backend.stitcher, cad_surface_provider=provider)
        backend.repair(self.request)
        self.assertEqual(len(provider_calls), 1)
        kwargs = self.stitch_calls[-1][1]
        self.assertEqual(kwargs["maximum_cad_deviation"], 0.05)
        self.assertEqual(len(kwargs["cad_surface_triangles"]), 1)
    def test_rejects_preflight_unit_mismatch(self):
        self.preflight.coordinate_unit = "cm"
        with self.assertRaisesRegex(ValueError, "does not match diagnostics"):
            self.backend.repair(self.request)

    def test_rejects_zone_touching_source_external_boundary(self):
        zone = dict(self.preflight.zones[0])
        zone["boundary"] = {"external_faces": [[1, 2, 3]], "nonmanifold_faces": []}
        self.preflight.zones = (zone,)
        with self.assertRaisesRegex(NotImplementedError, "external boundary"):
            self.backend.repair(self.request)


if __name__ == "__main__":
    unittest.main()
