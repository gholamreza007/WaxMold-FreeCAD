"""Geometry-to-mesh adapter contracts and physical-region mapping.

These types define the information exchanged with a real meshing backend.
They do not interrogate FreeCAD B-reps or generate mesh elements.
"""
from dataclasses import dataclass, field
from enum import Enum
import json
import uuid

from .solver_interface import MeshSpecification

MESH_REQUEST_SCHEMA_VERSION = 1


class RegionRole(str, Enum):
    FLUID_VOLUME = "fluid_volume"
    INLET = "inlet"
    OUTLET = "outlet"
    WALL = "wall"
    INTERNAL_INTERFACE = "internal_interface"


def physical_region_dimension(role):
    """Return the CAD entity dimension required by a physical-region role."""
    role = role if isinstance(role, RegionRole) else RegionRole(role)
    if role == RegionRole.FLUID_VOLUME:
        return 3
    if role in (RegionRole.INLET, RegionRole.OUTLET, RegionRole.WALL,
                RegionRole.INTERNAL_INTERFACE):
        return 2
    raise ValueError("Unsupported physical region role: " + str(role))


class GeometryEntityKind(str, Enum):
    OBJECT = "object"
    FACE = "face"
    EDGE = "edge"
    SOLID = "solid"


@dataclass(frozen=True)
class GeometryEntityReference:
    document_ref: str
    object_ref: str
    entity_kind: GeometryEntityKind
    subelement_ref: str = ""

    def __post_init__(self):
        if not self.document_ref.strip() or not self.object_ref.strip():
            raise ValueError("Geometry reference requires document and object references.")
        kind = self.entity_kind if isinstance(self.entity_kind, GeometryEntityKind) else GeometryEntityKind(self.entity_kind)
        object.__setattr__(self, "entity_kind", kind)
        if kind in (GeometryEntityKind.FACE, GeometryEntityKind.EDGE) and not self.subelement_ref.strip():
            raise ValueError("Face/edge references require a stable subelement reference.")
        if kind in (GeometryEntityKind.OBJECT, GeometryEntityKind.SOLID) and self.subelement_ref:
            raise ValueError("Object/solid references must not carry a subelement reference.")

    def to_dict(self):
        return {"document_ref": self.document_ref, "object_ref": self.object_ref,
                "entity_kind": self.entity_kind.value,
                "subelement_ref": self.subelement_ref}

    @classmethod
    def from_dict(cls, data):
        return cls(data["document_ref"], data["object_ref"],
                   data["entity_kind"], data.get("subelement_ref", ""))


@dataclass
class PhysicalRegion:
    name: str
    role: RegionRole
    entities: list
    physical_group_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    boundary_condition_name: str = ""

    def __post_init__(self):
        if not self.name.strip() or not self.physical_group_id.strip():
            raise ValueError("Physical region name and stable group ID are required.")
        if not isinstance(self.role, RegionRole):
            self.role = RegionRole(self.role)
        self.entities = list(self.entities)
        if not self.entities or any(not isinstance(x, GeometryEntityReference) for x in self.entities):
            raise ValueError("Physical region requires geometry entity references.")
        if self.role in (RegionRole.INLET, RegionRole.OUTLET, RegionRole.WALL):
            if not self.boundary_condition_name.strip():
                raise ValueError("Boundary regions must identify their boundary-condition name.")
        elif self.boundary_condition_name:
            raise ValueError("Only boundary regions may reference a boundary condition.")

    def to_dict(self):
        return {"name": self.name, "role": self.role.value,
                "entities": [x.to_dict() for x in self.entities],
                "physical_group_id": self.physical_group_id,
                "boundary_condition_name": self.boundary_condition_name}

    @classmethod
    def from_dict(cls, data):
        return cls(data["name"], data["role"],
                   [GeometryEntityReference.from_dict(x) for x in data["entities"]],
                   data["physical_group_id"], data.get("boundary_condition_name", ""))


@dataclass
class MeshGenerationRequest:
    name: str
    analysis_request_id: str
    geometry_document_ref: str
    mesh_specification: MeshSpecification
    regions: list
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    revision: int = 1
    geometry_revision_ref: str = ""
    geometry_checksum_sha256: str = ""
    requested_output_format: str = "gmsh_msh"
    requested_topology: str = "tetrahedral"
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        for name in ("name", "analysis_request_id", "geometry_document_ref", "request_id"):
            if not str(getattr(self, name)).strip():
                raise ValueError(name + " is required.")
        if self.revision < 1:
            raise ValueError("Mesh request revision must be positive.")
        if not isinstance(self.mesh_specification, MeshSpecification):
            raise TypeError("Mesh specification is required.")
        self.regions = list(self.regions)
        if not self.regions or any(not isinstance(x, PhysicalRegion) for x in self.regions):
            raise ValueError("At least one physical region is required.")
        ids = [x.physical_group_id for x in self.regions]
        names = [x.name for x in self.regions]
        if len(ids) != len(set(ids)) or len(names) != len(set(names)):
            raise ValueError("Physical region names and IDs must be unique.")
        fluid = [x for x in self.regions if x.role == RegionRole.FLUID_VOLUME]
        if len(fluid) != 1:
            raise ValueError("Exactly one fluid-volume region is required for a wax-fill mesh.")
        for role in (RegionRole.INLET, RegionRole.OUTLET, RegionRole.WALL):
            if not any(x.role == role for x in self.regions):
                raise ValueError("Missing required physical region: " + role.value)
        for region in self.regions:
            if any(entity.document_ref != self.geometry_document_ref
                   for entity in region.entities):
                raise ValueError("All physical-region entities must belong to the declared geometry document.")
        boundary_names = [x.boundary_condition_name for x in self.regions
                          if x.boundary_condition_name]
        if len(boundary_names) != len(set(boundary_names)):
            raise ValueError("Each boundary condition must map to one physical region.")
        if self.geometry_checksum_sha256 and (
            len(self.geometry_checksum_sha256) != 64 or
            any(c not in "0123456789abcdefABCDEF" for c in self.geometry_checksum_sha256)
        ):
            raise ValueError("Geometry checksum must be a 64-character SHA-256 hex digest.")

    def to_dict(self):
        return {"schema_version": MESH_REQUEST_SCHEMA_VERSION,
                "request_id": self.request_id, "revision": self.revision,
                "name": self.name, "analysis_request_id": self.analysis_request_id,
                "geometry_document_ref": self.geometry_document_ref,
                "geometry_revision_ref": self.geometry_revision_ref,
                "geometry_checksum_sha256": self.geometry_checksum_sha256,
                "mesh_specification": self.mesh_specification.to_dict(),
                "regions": [x.to_dict() for x in self.regions],
                "requested_output_format": self.requested_output_format,
                "requested_topology": self.requested_topology,
                "metadata": dict(self.metadata)}

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=True, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != MESH_REQUEST_SCHEMA_VERSION:
            raise ValueError("Unsupported mesh-generation request schema version.")
        return cls(data["name"], data["analysis_request_id"],
                   data["geometry_document_ref"],
                   MeshSpecification.from_dict(data["mesh_specification"]),
                   [PhysicalRegion.from_dict(x) for x in data["regions"]],
                   data["request_id"], data["revision"],
                   data.get("geometry_revision_ref", ""),
                   data.get("geometry_checksum_sha256", ""),
                   data.get("requested_output_format", "gmsh_msh"),
                   data.get("requested_topology", "tetrahedral"),
                   data.get("metadata", {}))

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))
