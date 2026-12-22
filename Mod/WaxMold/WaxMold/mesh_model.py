"""Mesh artifact metadata and quality contracts for WaxMold CAE.

This module records externally/generated mesh artifacts and validates their
metadata. It does not generate or repair finite-element meshes.
"""
from dataclasses import dataclass, field
from enum import Enum
import json
import math
import uuid


MESH_SCHEMA_VERSION = 1


class MeshTopology(str, Enum):
    TETRAHEDRAL = "tetrahedral"
    HEXAHEDRAL = "hexahedral"
    POLYHEDRAL = "polyhedral"
    MIXED = "mixed"
    SURFACE_TRIANGLE = "surface_triangle"
    SURFACE_QUAD = "surface_quad"


class MeshFormat(str, Enum):
    GMSH_MSH = "gmsh_msh"
    MED = "med"
    UNV = "unv"
    VTK = "vtk"
    CGNS = "cgns"
    NETGEN = "netgen"
    OTHER = "other"


class MeshStatus(str, Enum):
    REQUESTED = "requested"
    GENERATED = "generated"
    VALIDATED = "validated"
    REJECTED = "rejected"


@dataclass(frozen=True)
class MeshQualityMetrics:
    minimum_jacobian: float = None
    minimum_scaled_jacobian: float = None
    maximum_aspect_ratio: float = None
    maximum_skewness: float = None
    minimum_orthogonal_quality: float = None
    minimum_element_quality: float = None
    maximum_element_quality: float = None
    minimum_gmsh_sicn: float = None
    boundary_face_count: int = 0
    nonmanifold_face_count: int = 0
    inverted_element_count: int = 0
    degenerate_element_count: int = 0
    duplicate_element_count: int = 0
    isolated_node_count: int = 0
    boundary_edge_count: int = 0
    nonmanifold_edge_count: int = 0

    def __post_init__(self):
        for name in ("minimum_jacobian", "minimum_scaled_jacobian",
                     "maximum_aspect_ratio", "maximum_skewness",
                     "minimum_orthogonal_quality", "minimum_element_quality",
                     "maximum_element_quality"):
            value = getattr(self, name)
            if value is not None and not math.isfinite(float(value)):
                raise ValueError(name + " must be finite when supplied.")
        for name in ("minimum_orthogonal_quality",
                     "minimum_element_quality", "maximum_element_quality"):
            value = getattr(self, name)
            if value is not None and not 0.0 <= value <= 1.0:
                raise ValueError(name + " must be in [0, 1].")
        if self.minimum_gmsh_sicn is not None and not -1.0 <= self.minimum_gmsh_sicn <= 1.0:
            raise ValueError("Minimum Gmsh SICN must be in [-1, 1].")
        if self.minimum_scaled_jacobian is not None and not -1.0 <= self.minimum_scaled_jacobian <= 1.0:
            raise ValueError("Minimum scaled Jacobian must be in [-1, 1].")
        if self.maximum_aspect_ratio is not None and self.maximum_aspect_ratio < 1.0:
            raise ValueError("Maximum aspect ratio cannot be less than one.")
        if self.maximum_skewness is not None and not 0.0 <= self.maximum_skewness <= 1.0:
            raise ValueError("Maximum skewness must be in [0, 1].")
        if (self.minimum_element_quality is not None and
                self.maximum_element_quality is not None and
                self.minimum_element_quality > self.maximum_element_quality):
            raise ValueError("Minimum element quality exceeds maximum.")
        for name in ("inverted_element_count", "degenerate_element_count",
                     "duplicate_element_count", "isolated_node_count",
                     "boundary_edge_count", "nonmanifold_edge_count",
                     "boundary_face_count", "nonmanifold_face_count"):
            value = getattr(self, name)
            if isinstance(value, bool) or int(value) != value or value < 0:
                raise ValueError(name + " must be a non-negative integer.")

    def to_dict(self):
        return {name: getattr(self, name) for name in self.__dataclass_fields__}

    @classmethod
    def from_dict(cls, data):
        return cls(**data)


@dataclass
class MeshArtifact:
    name: str
    topology: MeshTopology
    file_format: MeshFormat
    generator: str
    generator_version: str
    coordinate_unit: str
    source_geometry_refs: list
    node_count: int
    element_count: int
    status: MeshStatus = MeshStatus.GENERATED
    artifact_uri: str = ""
    checksum_sha256: str = ""
    element_counts: dict = field(default_factory=dict)
    physical_groups: dict = field(default_factory=dict)
    quality: MeshQualityMetrics = None
    mesh_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    revision: int = 1
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        for name in ("name", "generator", "generator_version", "coordinate_unit", "mesh_id"):
            if not str(getattr(self, name)).strip():
                raise ValueError(name + " is required.")
        if not isinstance(self.topology, MeshTopology):
            self.topology = MeshTopology(self.topology)
        if not isinstance(self.file_format, MeshFormat):
            self.file_format = MeshFormat(self.file_format)
        if not isinstance(self.status, MeshStatus):
            self.status = MeshStatus(self.status)
        if self.coordinate_unit not in ("m", "cm", "mm", "um", "in"):
            raise ValueError("Unsupported mesh coordinate length unit.")
        self.source_geometry_refs = list(self.source_geometry_refs)
        if not self.source_geometry_refs or any(not str(x).strip() for x in self.source_geometry_refs):
            raise ValueError("Mesh must identify at least one source geometry reference.")
        if len(self.source_geometry_refs) != len(set(self.source_geometry_refs)):
            raise ValueError("Source geometry references must be unique.")
        for name in ("node_count", "element_count", "revision"):
            value = getattr(self, name)
            if isinstance(value, bool) or int(value) != value or value < (1 if name == "revision" else 0):
                raise ValueError(name + " must be a valid non-negative count / positive revision.")
        if self.status in (MeshStatus.GENERATED, MeshStatus.VALIDATED):
            if self.node_count < 1 or self.element_count < 1:
                raise ValueError("Generated meshes require non-zero node and element counts.")
            if not self.artifact_uri.strip():
                raise ValueError("Generated meshes require an artifact URI.")
        if self.checksum_sha256 and (
            len(self.checksum_sha256) != 64 or
            any(c not in "0123456789abcdefABCDEF" for c in self.checksum_sha256)
        ):
            raise ValueError("Mesh checksum must be a 64-character SHA-256 hex digest.")
        self.element_counts = {str(k): int(v) for k, v in self.element_counts.items()}
        if any(v < 0 for v in self.element_counts.values()):
            raise ValueError("Element type counts cannot be negative.")
        if self.element_counts and sum(self.element_counts.values()) != self.element_count:
            raise ValueError("Element type counts must sum to total element count.")
        self.physical_groups = {str(k): list(v) for k, v in self.physical_groups.items()}
        if any(not key.strip() or not values or any(not str(v).strip() for v in values)
               for key, values in self.physical_groups.items()):
            raise ValueError("Physical groups require names and non-empty entity references.")
        if self.quality is not None and not isinstance(self.quality, MeshQualityMetrics):
            raise TypeError("quality must be MeshQualityMetrics.")
        if self.status == MeshStatus.VALIDATED:
            if self.quality is None:
                raise ValueError("Validated mesh requires quality metrics.")
            if (self.quality.inverted_element_count or
                self.quality.degenerate_element_count or
                self.quality.duplicate_element_count or
                self.quality.isolated_node_count or
                self.quality.nonmanifold_edge_count or
                self.quality.nonmanifold_face_count):
                raise ValueError("Mesh with known invalid topology cannot be marked validated.")
            if self.quality.minimum_jacobian is not None and self.quality.minimum_jacobian <= 0:
                raise ValueError("Validated mesh must have positive minimum Jacobian.")

    def to_dict(self):
        return {
            "schema_version": MESH_SCHEMA_VERSION,
            "mesh_id": self.mesh_id, "revision": self.revision,
            "name": self.name, "topology": self.topology.value,
            "file_format": self.file_format.value, "generator": self.generator,
            "generator_version": self.generator_version,
            "coordinate_unit": self.coordinate_unit,
            "source_geometry_refs": list(self.source_geometry_refs),
            "node_count": self.node_count, "element_count": self.element_count,
            "status": self.status.value, "artifact_uri": self.artifact_uri,
            "checksum_sha256": self.checksum_sha256,
            "element_counts": dict(self.element_counts),
            "physical_groups": {k: list(v) for k, v in self.physical_groups.items()},
            "quality": self.quality.to_dict() if self.quality else None,
            "metadata": dict(self.metadata),
        }

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=True, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != MESH_SCHEMA_VERSION:
            raise ValueError("Unsupported mesh schema version.")
        return cls(
            name=data["name"], topology=data["topology"],
            file_format=data["file_format"], generator=data["generator"],
            generator_version=data["generator_version"],
            coordinate_unit=data["coordinate_unit"],
            source_geometry_refs=data["source_geometry_refs"],
            node_count=data["node_count"], element_count=data["element_count"],
            status=data["status"], artifact_uri=data.get("artifact_uri", ""),
            checksum_sha256=data.get("checksum_sha256", ""),
            element_counts=data.get("element_counts", {}),
            physical_groups=data.get("physical_groups", {}),
            quality=MeshQualityMetrics.from_dict(data["quality"])
                if data.get("quality") else None,
            mesh_id=data["mesh_id"], revision=data["revision"],
            metadata=data.get("metadata", {}),
        )

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))
