"""Gmsh backend that produces an isolated replacement-region mesh artifact.

This backend deliberately stops at REPAIRED_UNVALIDATED. It does not stitch
the replacement cells into the source mesh or claim CAD boundary conformity.
"""
import math
import os
import tempfile

from .gmsh_discrete_volume_mesher import GmshDiscreteVolumeMesher
from .gmsh_repair_preflight import prepare_gmsh_repair_preflight
from .gmsh_native_mesh_stitch import stitch_with_gmsh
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
                 preflight_builder=prepare_gmsh_repair_preflight,
                 stitcher=None, cad_surface_provider=None):
        if gmsh_module is None:
            raise TypeError("A Gmsh module/API instance is required.")
        if (not callable(mesher_factory) or not callable(preflight_builder)
                or (stitcher is not None and not callable(stitcher))
                or (cad_surface_provider is not None and not callable(cad_surface_provider))):
            raise TypeError("Mesher factory, preflight builder and optional stitcher must be callable.")
        self.gmsh = gmsh_module
        self.mesher_factory = mesher_factory
        self.preflight_builder = preflight_builder
        self.stitcher = stitcher
        self.cad_surface_provider = cad_surface_provider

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
        output_directory = os.path.dirname(os.path.abspath(request.output_mesh_uri))
        if not os.path.isdir(output_directory):
            raise FileNotFoundError(output_directory)
        fd, replacement_uri = tempfile.mkstemp(
            prefix=".waxmold-replacement-", suffix=".msh", dir=output_directory)
        os.close(fd)
        os.remove(replacement_uri)
        try:
            generated = mesher.generate(
                zone["oriented_surface"],
                zone["boundary_node_coordinates"],
                replacement_uri,
                mesh_size_min=metadata["mesh_size_min"],
                mesh_size_max=metadata["mesh_size_max"],
                coordinate_unit=preflight.coordinate_unit,
                classification_angle_degrees=metadata.get(
                    "classification_angle_degrees", 40.0),
                curve_angle_degrees=metadata.get("curve_angle_degrees", 180.0),
            )
            plan_zone = request.plan["zones"][0]
            interface_faces = [
                item["nodes"] for item in zone["boundary"]["interior_interface_faces"]
            ]
            stitcher = self.stitcher or (
                lambda *args, **kwargs: stitch_with_gmsh(self.gmsh, *args, **kwargs))
            cad_surface = None
            if self.cad_surface_provider is not None:
                cad_surface = self.cad_surface_provider(request, preflight, zone)
                if not isinstance(cad_surface, dict) or not cad_surface.get("triangles"):
                    raise ValueError("CAD surface provider must return a non-empty triangles collection.")
                if cad_surface.get("coordinate_unit") != preflight.coordinate_unit:
                    raise ValueError("CAD surface tessellation coordinate unit does not match mesh coordinates.")
                if "maximum_cad_deviation" not in metadata:
                    raise ValueError("CAD surface validation requires maximum_cad_deviation metadata.")
            stitch_kwargs = {
                "coordinate_tolerance": metadata.get("coordinate_tolerance", request.maximum_boundary_deviation),
                "coordinate_unit": preflight.coordinate_unit,
                "minimum_replacement_volume": metadata.get("minimum_replacement_volume", 0.0),
                "maximum_replacement_aspect_ratio": metadata.get("maximum_replacement_aspect_ratio"),
            }
            if cad_surface is not None:
                stitch_kwargs["cad_surface_triangles"] = cad_surface["triangles"]
                stitch_kwargs["maximum_cad_deviation"] = metadata["maximum_cad_deviation"]
            stitched = stitcher(
                request.source_mesh_uri, generated.output_mesh_uri,
                request.output_mesh_uri,
                plan_zone["affected_element_tags"],
                interface_faces, zone["oriented_surface"]["triangles"],
                **stitch_kwargs,
            )
        finally:
            if os.path.exists(replacement_uri):
                os.remove(replacement_uri)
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
            output_mesh_uri=stitched.output_mesh_uri,
            output_mesh_checksum_sha256=stitched.output_mesh_checksum_sha256,
            modified_element_tags=tuple(
                int(tag) for tag in plan_zone["affected_element_tags"]),
            preserved_interface_faces=interfaces,
            validation_report={
                "replacement_boundary_topology": generated.boundary_conformity_report,
                "replacement_tetrahedron_count": generated.tetrahedron_count,
                "replacement_node_count": generated.node_count,
                "geometry_deviation": (stitched.cad_surface_deviation
                                     if getattr(stitched, "cad_surface_deviation", None) is not None
                                     else "not_measured"),
                "source_mesh_stitching": stitched.to_dict(),
            },
            warnings=tuple(preflight.warnings) + tuple(generated.warnings) + tuple(stitched.warnings) + (
                "The merged mesh remains REPAIRED_UNVALIDATED; live Gmsh runtime compatibility and solver-level engineering validity are not established.",
                ("CAD surface deviation was not measured because no CAD surface provider was configured."
                 if cad_surface is None else
                 "CAD surface deviation was checked against a FreeCAD tessellated approximation; tessellation deflection is not a certified Hausdorff error bound."),
            ),
            provenance={
                "diagnostics_uri": metadata["diagnostics_uri"],
                "diagnostics_checksum_sha256": metadata["diagnostics_checksum_sha256"],
                "coordinate_unit": preflight.coordinate_unit,
                "mesh_size_min": generated.mesh_size_min,
                "mesh_size_max": generated.mesh_size_max,
                "classification_angle_degrees": generated.classification_angle_degrees,
                "curve_angle_degrees": generated.curve_angle_degrees,
                "gmsh_version": str(getattr(self.gmsh, "__version__", "unknown")),\n                "cad_surface_tessellation_deflection": (cad_surface.get("linear_deflection") if cad_surface else None),
            },
        )
