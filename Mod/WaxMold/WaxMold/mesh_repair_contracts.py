"""Stable contracts for solver-neutral mesh repair backends.

The contracts describe repair intent and evidence. They do not implement a
mesh mutation algorithm; backend output must be independently validated.
"""
from dataclasses import dataclass, field
from enum import Enum
import math


class MeshRepairStrategy(str, Enum):
    ORIENTATION_ONLY = "orientation_only"
    LOCAL_REMESH = "local_remesh"
    TOPOLOGY_RECONSTRUCTION = "topology_reconstruction"
    AUTO_CONSERVATIVE = "auto_conservative"


class MeshRepairStatus(str, Enum):
    PLANNED = "planned"
    REPAIRED_UNVALIDATED = "repaired_unvalidated"
    VALIDATED = "validated"
    REJECTED = "rejected"
    FAILED = "failed"
    UNSUPPORTED = "unsupported"


def _sha256(value, label):
    value = str(value or "").lower()
    if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError(label + " must be a 64-character SHA-256 digest.")
    return value


def _finite_positive(value, label, allow_zero=False):
    value = float(value)
    if not math.isfinite(value) or (value < 0 if allow_zero else value <= 0):
        raise ValueError(label + " must be finite and " +
                         ("non-negative." if allow_zero else "positive."))
    return value


@dataclass(frozen=True)
class MeshRepairRequest:
    request_id: str
    source_mesh_uri: str
    source_mesh_checksum_sha256: str
    source_geometry_refs: tuple
    plan: dict
    strategy: MeshRepairStrategy = MeshRepairStrategy.AUTO_CONSERVATIVE
    preserve_external_boundary: bool = True
    preserve_region_interfaces: bool = True
    maximum_boundary_deviation: float = 0.01
    coordinate_unit: str = "mm"
    neighborhood_rings: int = 1
    maximum_zone_elements: int = 100000
    output_mesh_uri: str = ""
    validation_criteria: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        if not str(self.request_id).strip():
            raise ValueError("request_id is required.")
        if not str(self.source_mesh_uri).strip():
            raise ValueError("source_mesh_uri is required.")
        object.__setattr__(self, "source_mesh_checksum_sha256",
                           _sha256(self.source_mesh_checksum_sha256,
                                   "source_mesh_checksum_sha256"))
        refs = tuple(str(ref).strip() for ref in self.source_geometry_refs)
        if not refs or any(not ref for ref in refs) or len(set(refs)) != len(refs):
            raise ValueError("Unique source geometry references are required.")
        object.__setattr__(self, "source_geometry_refs", refs)
        strategy = self.strategy if isinstance(self.strategy, MeshRepairStrategy) else MeshRepairStrategy(self.strategy)
        object.__setattr__(self, "strategy", strategy)
        if self.coordinate_unit not in ("m", "cm", "mm", "um", "in"):
            raise ValueError("Unsupported coordinate length unit.")
        if isinstance(self.neighborhood_rings, bool) or not isinstance(self.neighborhood_rings, int) or self.neighborhood_rings < 0:
            raise ValueError("neighborhood_rings must be a non-negative integer.")
        if isinstance(self.maximum_zone_elements, bool) or not isinstance(self.maximum_zone_elements, int) or self.maximum_zone_elements < 1:
            raise ValueError("maximum_zone_elements must be a positive integer.")
        object.__setattr__(self, "maximum_boundary_deviation",
                           _finite_positive(self.maximum_boundary_deviation,
                                            "maximum_boundary_deviation", True))
        if not isinstance(self.plan, dict) or self.plan.get("planning_only") is not True:
            raise ValueError("A serialized planning-only MeshRepairPlan is required.")
        zones = self.plan.get("zones")
        if not isinstance(zones, list):
            raise ValueError("Repair plan must contain serialized zones.")
        for zone in zones:
            tags = zone.get("affected_element_tags", [])
            if not isinstance(tags, list) or len(tags) > self.maximum_zone_elements:
                raise ValueError("Repair zone exceeds maximum_zone_elements or is malformed.")
            if self.preserve_region_interfaces and not isinstance(zone.get("protected_interface_faces"), list):
                raise ValueError("Protected interface faces are required.")
        if not isinstance(self.validation_criteria, dict):
            raise TypeError("validation_criteria must be a dictionary.")
        if not isinstance(self.metadata, dict):
            raise TypeError("metadata must be a dictionary.")

    def to_dict(self):
        return {
            "request_id": self.request_id,
            "source_mesh_uri": self.source_mesh_uri,
            "source_mesh_checksum_sha256": self.source_mesh_checksum_sha256,
            "source_geometry_refs": list(self.source_geometry_refs),
            "plan": self.plan,
            "strategy": self.strategy.value,
            "preserve_external_boundary": self.preserve_external_boundary,
            "preserve_region_interfaces": self.preserve_region_interfaces,
            "maximum_boundary_deviation": self.maximum_boundary_deviation,
            "coordinate_unit": self.coordinate_unit,
            "neighborhood_rings": self.neighborhood_rings,
            "maximum_zone_elements": self.maximum_zone_elements,
            "output_mesh_uri": self.output_mesh_uri,
            "validation_criteria": dict(self.validation_criteria),
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class MeshRepairResult:
    request_id: str
    status: MeshRepairStatus
    source_mesh_checksum_sha256: str
    backend_name: str
    backend_version: str
    output_mesh_uri: str = ""
    output_mesh_checksum_sha256: str = ""
    modified_element_tags: tuple = ()
    preserved_interface_faces: tuple = ()
    boundary_deviation_maximum: float = None
    quality_before: dict = field(default_factory=dict)
    quality_after: dict = field(default_factory=dict)
    validation_report: dict = field(default_factory=dict)
    warnings: tuple = ()
    provenance: dict = field(default_factory=dict)

    def __post_init__(self):
        if not str(self.request_id).strip() or not str(self.backend_name).strip() or not str(self.backend_version).strip():
            raise ValueError("Request ID and backend identity are required.")
        status = self.status if isinstance(self.status, MeshRepairStatus) else MeshRepairStatus(self.status)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "source_mesh_checksum_sha256",
                           _sha256(self.source_mesh_checksum_sha256,
                                   "source_mesh_checksum_sha256"))
        if self.output_mesh_checksum_sha256:
            object.__setattr__(self, "output_mesh_checksum_sha256",
                               _sha256(self.output_mesh_checksum_sha256,
                                       "output_mesh_checksum_sha256"))
        if status in (MeshRepairStatus.REPAIRED_UNVALIDATED, MeshRepairStatus.VALIDATED):
            if not self.output_mesh_uri or not self.output_mesh_checksum_sha256:
                raise ValueError("A repaired result requires an output artifact and checksum.")
        if status == MeshRepairStatus.VALIDATED:
            if not self.validation_report.get("passed", False):
                raise ValueError("Validated status requires a passing validation report.")
            if self.boundary_deviation_maximum is None:
                raise ValueError("Validated status requires measured boundary deviation.")
        if self.boundary_deviation_maximum is not None:
            value = float(self.boundary_deviation_maximum)
            if not math.isfinite(value) or value < 0:
                raise ValueError("Boundary deviation must be finite and non-negative.")
            object.__setattr__(self, "boundary_deviation_maximum", value)
        for name in ("quality_before", "quality_after", "validation_report", "provenance"):
            if not isinstance(getattr(self, name), dict):
                raise TypeError(name + " must be a dictionary.")

    def to_dict(self):
        return {
            "request_id": self.request_id,
            "status": self.status.value,
            "source_mesh_checksum_sha256": self.source_mesh_checksum_sha256,
            "backend_name": self.backend_name,
            "backend_version": self.backend_version,
            "output_mesh_uri": self.output_mesh_uri,
            "output_mesh_checksum_sha256": self.output_mesh_checksum_sha256,
            "modified_element_tags": list(self.modified_element_tags),
            "preserved_interface_faces": [list(face) for face in self.preserved_interface_faces],
            "boundary_deviation_maximum": self.boundary_deviation_maximum,
            "quality_before": dict(self.quality_before),
            "quality_after": dict(self.quality_after),
            "validation_report": dict(self.validation_report),
            "warnings": list(self.warnings),
            "provenance": dict(self.provenance),
        }


class MeshRepairBackend:
    """Backend interface. Implementations must never overwrite the source mesh."""

    name = "abstract"
    version = "0"

    def supports(self, request):
        raise NotImplementedError

    def repair(self, request):
        raise NotImplementedError


class MeshRepairCoordinator:
    """Execute a backend under immutable-source and independent-evidence gates."""

    def __init__(self, connectivity_reader=None):
        """Use a real MSH parser by default; allow alternate format adapters.

        Any injected reader must parse the written output artifact, not
        backend-supplied connectivity or validation metadata.
        """
        if connectivity_reader is None:
            from .gmsh_msh_reader import GmshMshConnectivityReader
            connectivity_reader = GmshMshConnectivityReader()
        if not callable(connectivity_reader):
            raise TypeError("connectivity_reader must be callable.")
        self.connectivity_reader = connectivity_reader

    @staticmethod
    def _file_sha256(path):
        import hashlib
        digest = hashlib.sha256()
        with open(path, "rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def execute(self, request, backend):
        import os
        if not isinstance(request, MeshRepairRequest):
            raise TypeError("request must be MeshRepairRequest.")
        if not isinstance(backend, MeshRepairBackend):
            raise TypeError("backend must implement MeshRepairBackend.")
        source_path = os.path.abspath(request.source_mesh_uri)
        if not os.path.isfile(source_path):
            raise FileNotFoundError(source_path)
        source_before = self._file_sha256(source_path)
        if source_before != request.source_mesh_checksum_sha256:
            raise ValueError("Source mesh checksum does not match repair request.")
        try:
            supported = backend.supports(request)
        finally:
            if self._file_sha256(source_path) != source_before:
                raise RuntimeError("Backend supports() modified the immutable source mesh.")
        if not supported:
            return MeshRepairResult(
                request.request_id, MeshRepairStatus.UNSUPPORTED,
                source_before, backend.name, backend.version,
                warnings=("Backend does not support this repair request.",),
            )
        try:
            result = backend.repair(request)
        finally:
            if self._file_sha256(source_path) != source_before:
                raise RuntimeError("Repair backend modified the immutable source mesh.")
        if not isinstance(result, MeshRepairResult):
            raise TypeError("Backend must return MeshRepairResult.")
        if result.request_id != request.request_id:
            raise ValueError("Backend result request_id does not match request.")
        if result.source_mesh_checksum_sha256 != source_before:
            raise ValueError("Backend result references a different source mesh.")
        if request.output_mesh_uri:
            if not result.output_mesh_uri:
                raise ValueError("Backend omitted the requested output mesh artifact.")
            if os.path.abspath(result.output_mesh_uri) != os.path.abspath(request.output_mesh_uri):
                raise ValueError("Backend output URI does not match the requested output artifact URI.")
        if result.output_mesh_uri:
            output_path = os.path.abspath(result.output_mesh_uri)
            if output_path == source_path:
                raise ValueError("Repair output must never overwrite the source mesh.")
            if result.status in (MeshRepairStatus.REPAIRED_UNVALIDATED, MeshRepairStatus.VALIDATED):
                if not os.path.isfile(output_path):
                    raise FileNotFoundError(output_path)
                actual_output = self._file_sha256(output_path)
                if actual_output != result.output_mesh_checksum_sha256:
                    raise ValueError("Output mesh checksum does not match backend result.")
        if result.status == MeshRepairStatus.VALIDATED:
            if result.boundary_deviation_maximum > request.maximum_boundary_deviation:
                raise ValueError("Validated result exceeds requested boundary deviation.")
            expected_faces = {
                tuple(sorted(face))
                for zone in request.plan["zones"]
                for face in zone.get("protected_interface_faces", [])
            } if request.preserve_region_interfaces else set()
            actual_faces = {
                tuple(sorted(face)) for face in result.preserved_interface_faces
            }
            if expected_faces != actual_faces:
                raise ValueError("Validated result does not prove preservation of every protected interface face.")
            from .mesh_repair_validation import validate_replacement_region_boundary
            independent_connectivity = self.connectivity_reader(output_path)
            if not isinstance(independent_connectivity, dict):
                raise TypeError("Independent connectivity reader must return an element mapping.")
            protected_faces = [
                face for zone in request.plan["zones"]
                for face in zone.get("protected_interface_faces", [])
            ] if request.preserve_region_interfaces else []
            independent_report = validate_replacement_region_boundary(
                independent_connectivity, protected_faces)
            if not independent_report.passed:
                raise ValueError("Independent replacement-boundary validation failed: " +
                                 ", ".join(independent_report.warnings))
        return result
