"""Tests for mesh artifact metadata and quality contracts."""
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.mesh_model import (
    MeshArtifact, MeshFormat, MeshQualityMetrics, MeshStatus, MeshTopology,
)


def artifact(**overrides):
    values = dict(
        name="Wax cavity mesh", topology=MeshTopology.TETRAHEDRAL,
        file_format=MeshFormat.GMSH_MSH, generator="Gmsh",
        generator_version="4.x", coordinate_unit="mm",
        source_geometry_refs=["Part.Cavity", "Part.Feed"],
        node_count=1000, element_count=5000, status=MeshStatus.VALIDATED,
        artifact_uri="project://meshes/wax-cavity.msh",
        checksum_sha256="a" * 64,
        element_counts={"tetrahedron": 5000},
        physical_groups={"inlet": ["Face12"], "wall": ["Face3", "Face4"]},
        quality=MeshQualityMetrics(minimum_jacobian=0.12,
            minimum_scaled_jacobian=0.18, maximum_aspect_ratio=8.5,
            maximum_skewness=0.72, minimum_orthogonal_quality=0.28,
            inverted_element_count=0, degenerate_element_count=0),
    )
    values.update(overrides)
    return MeshArtifact(**values)


class MeshModelTests(unittest.TestCase):
    def test_mesh_metadata_round_trip(self):
        restored = MeshArtifact.from_json(artifact().to_json())
        self.assertEqual(restored.topology, MeshTopology.TETRAHEDRAL)
        self.assertEqual(restored.element_count, 5000)
        self.assertEqual(restored.physical_groups["inlet"], ["Face12"])
        self.assertEqual(restored.quality.minimum_jacobian, 0.12)

    def test_generated_mesh_requires_artifact_and_counts(self):
        with self.assertRaises(ValueError):
            artifact(artifact_uri="")
        with self.assertRaises(ValueError):
            artifact(node_count=0)

    def test_validated_mesh_requires_quality_and_valid_topology(self):
        with self.assertRaises(ValueError):
            artifact(quality=None)
        with self.assertRaises(ValueError):
            artifact(quality=MeshQualityMetrics(inverted_element_count=1))

    def test_validated_mesh_rejects_isolated_nodes_and_nonmanifold_faces(self):
        with self.assertRaises(ValueError):
            artifact(quality=MeshQualityMetrics(isolated_node_count=1))
        with self.assertRaises(ValueError):
            artifact(quality=MeshQualityMetrics(nonmanifold_face_count=1))
    def test_quality_ranges_and_count_consistency(self):
        with self.assertRaises(ValueError):
            MeshQualityMetrics(maximum_skewness=1.2)
        with self.assertRaises(ValueError):
            MeshQualityMetrics(maximum_aspect_ratio=0.5)
        with self.assertRaises(ValueError):
            artifact(element_counts={"tetrahedron": 4000})
        with self.assertRaises(ValueError):
            MeshQualityMetrics(degenerate_element_count=-1)

    def test_checksum_and_geometry_reference_validation(self):
        with self.assertRaises(ValueError):
            artifact(checksum_sha256="not-a-checksum")
        with self.assertRaises(ValueError):
            artifact(source_geometry_refs=[])
        with self.assertRaises(ValueError):
            artifact(source_geometry_refs=["Face1", "Face1"])

    def test_requested_mesh_can_exist_before_artifact_generation(self):
        pending = artifact(status=MeshStatus.REQUESTED, artifact_uri="",
                           node_count=0, element_count=0, quality=None,
                           element_counts={})
        self.assertEqual(pending.status, MeshStatus.REQUESTED)


if __name__ == "__main__":
    unittest.main()
