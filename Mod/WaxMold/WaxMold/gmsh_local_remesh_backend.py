"""Gmsh backend that produces an isolated replacement-region mesh artifact.

This backend deliberately stops at REPAIRED_UNVALIDATED. It does not stitch
the replacement cells into the source mesh or claim CAD boundary conformity.
"""
import math

from .gmsh_discrete_volume_mesher import GmshDiscreteVolumeMesher
from .gmsh_repair_preflight import prepare_gmsh_repair_preflight
from .mesh_repair_contracts import (
    MeshRepairBackend,
    MeshRepairResult,
    MeshRepairStatus,
    MeshRepairStrategy,
)


class GmshLocalRemeshBackend(MeshRepairBackend):
    """Generate a replacement-region mesh for one eligible repair zone."""

    name = "gmsh_local_remesh"
    version = "0.1"

    def __init__(self, gmsh_module, mesher_factory=GmshDiscreteVolumeMesher,
                 preflight_builder=prepare_gmsh_repair_preflight):
        if gmsh_module is None:
            raise TypeError("A Gmsh module/API instance is required.")
        if not callable(mesher_factory) or not callable(preflight_builder):
            raise TypeError("Mesher factory and preflight builder must be callable.")
        self.gmsh = gmsh_module
        self.mesher_factory = mesher_factory
        self.preflight_builder = preflight_builder

    @staticmethod
    def _metadata(request):
        metadata = request.metadata
        required = (
            "diagnostics_uri",
            "diagnostics_checksum_sha256",
            "mesh_size_min",
            "mesh_size_max",
        )
        if any(key not in metadata for key in required):
            return None
        if not str(metadata["diagnostics_uri"]).strip():
            return None
        checksum = str(metadata["diagnostics_checksum_sha256"]).lower()
        if len(checksum) != 64 or any(c not in "0123456789abcdef" for c in checksum):
            return None
        try:
            minimum = float(metadata["mesh_size_min"])
            maximum = float(metadata["mesh_size_max"])
        except (TypeError, ValueError):
            return None
        if (not math.isfinite(minimum) or not math.isfinite(maximum)
                or minimum <= 0 or maximum < minimum):
            return None
        return metadata

    def supports(self, request):
        if request.strategy != MeshRepairStrategy.LOCAL_REMESH:
            return False
        if not request.output_mesh_uri or not self._metadata(request):
            return False
        zones = request.plan.get("zones", [])
        if len(zones) != 1:
            return False
        zone = zones[0]
        if zone.get("blocked_reasons"):
            return False
        if not zone.get("affected_element_tags"):
            return False
        if request.preserve_external_boundary is False:
            # This backend has no independent CAD-boundary projection path.
            return False
        return True

    def repair(self, request):
        metadata = self._metadata(request)
        if metadata is None:
            raise ValueError("Gmsh local remesh metadata is incomplete.")
        if len(request.plan.get("zones", [])) != 1:
            raise NotImplementedError(
                "The first Gmsh local remesher supports exactly one repair zone.")

        preflight = self.preflight_builder(
            metadata["diagnostics_uri"],
            metadata["diagnostics_checksum_sha256"],
            request.source_mesh_checksum_sha256,
            request.plan,
        )
        if preflight.status != "preflight_ready":
            raise ValueError("Gmsh repair preflight did not reach preflight_ready.")
        if preflight.coordinate_unit != request.coordinate_unit:
            raise ValueError(
                "Repair request coordinate unit does not match diagnostics sidecar.")

        zone = preflight.zones[0]
        if zone.get("boundary", {}).get("external_faces"):
            raise NotImplementedError(
                "A repair zone touching the source external boundary needs CAD projection.")
        if zone.get("boundary", {}).get("nonmanifold_faces"):
            raise ValueError("A nonmanifold repair boundary cannot be remeshed automatically.")

        mesher = self.mesher_factory(self.gmsh)
        generated = mesher.generate(
            zone["oriented_surface"],
            zone["boundary_node_coordinates"],
            request.output_mesh_uri,
            mesh_size_min=metadata["mesh_size_min"],
            mesh_size_max=metadata["mesh_size_max"],
            coordinate_unit=preflight.coordinate_unit,
            classification_angle_degrees=metadata.get(
                "classification_angle_degrees", 40.0),
            curve_angle_degrees=metadata.get("curve_angle_degrees", 180.0),
        )

        plan_zone = request.plan["zones"][0]
        interfaces = tuple(
            tuple(int(node) for node in face)
            for face in plan_zone.get("protected_interface_faces", [])
        )
        return MeshRepairResult(
            request.request_id,
            MeshRepairStatus.REPAIRED_UNVALIDATED,
            request.source_mesh_checksum_sha256,
            self.name,
            self.version,
            output_mesh_uri=generated.output_mesh_uri,
            output_mesh_checksum_sha256=generated.output_mesh_checksum_sha256,
            modified_element_tags=tuple(
                int(tag) for tag in plan_zone["affected_element_tags"]),
            preserved_interface_faces=interfaces,
            validation_report={
                "replacement_boundary_topology": generated.boundary_conformity_report,
                "replacement_tetrahedron_count": generated.tetrahedron_count,
                "replacement_node_count": generated.node_count,
                "geometry_deviation": "not_measured",
                "source_mesh_stitching": "not_performed",
            },
            warnings=tuple(preflight.warnings) + tuple(generated.warnings) + (
                "Output is a replacement-region artifact, not a merged full source mesh.",
                "CAD projection, geometric boundary deviation, element quality and stitching are not validated.",
            ),
            provenance={
                "diagnostics_uri": metadata["diagnostics_uri"],
                "diagnostics_checksum_sha256": metadata["diagnostics_checksum_sha256"],
                "coordinate_unit": preflight.coordinate_unit,
                "mesh_size_min": generated.mesh_size_min,
                "mesh_size_max": generated.mesh_size_max,
                "classification_angle_degrees": generated.classification_angle_degrees,
                "curve_angle_degrees": generated.curve_angle_degrees,
                "gmsh_version": str(getattr(self.gmsh, "__version__", "unknown")),
            },
        )
