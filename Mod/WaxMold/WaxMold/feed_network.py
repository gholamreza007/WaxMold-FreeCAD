"""Parametric wax-feed network contract and geometric screening metrics.

This module is independent of FreeCAD geometry and can be used by CAD adapters,
meshing tools and external CAE solvers. It computes exact segment lengths and
cross-section volumes for the supported idealized sections; it does not predict
pressure loss, flow fronts or thermal behaviour.
"""
from dataclasses import dataclass, field
from enum import Enum
import json
import math
import uuid

from .units import Quantity

FEED_NETWORK_SCHEMA_VERSION = 1
_EPS = 1e-12


class FeedComponentType(str, Enum):
    SPRUE = "sprue"
    RUNNER = "runner"
    GATE = "gate"
    VENT = "vent"
    MANIFOLD = "manifold"
    CUSTOM = "custom"


class CrossSectionType(str, Enum):
    CIRCULAR = "circular"
    RECTANGULAR = "rectangular"
    TRAPEZOIDAL = "trapezoidal"


@dataclass(frozen=True)
class FeedNode:
    name: str
    position: tuple
    node_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    role: str = "junction"

    def __post_init__(self):
        if not str(self.name).strip() or len(self.position) != 3:
            raise ValueError("Feed node requires a name and 3D position.")
        coords = tuple(float(v) for v in self.position)
        if not all(math.isfinite(v) for v in coords):
            raise ValueError("Feed node coordinates must be finite.")
        if not str(self.node_id).strip():
            raise ValueError("Feed node ID is required.")
        object.__setattr__(self, "position", coords)

    def to_dict(self):
        return {"node_id": self.node_id, "name": self.name,
                "position": list(self.position), "role": self.role}

    @classmethod
    def from_dict(cls, data):
        return cls(data["name"], tuple(data["position"]),
                   data["node_id"], data.get("role", "junction"))


@dataclass(frozen=True)
class FeedCrossSection:
    section_type: CrossSectionType
    dimensions: dict
    orientation_deg: float = 0.0

    def __post_init__(self):
        kind = (self.section_type if isinstance(self.section_type, CrossSectionType)
                else CrossSectionType(self.section_type))
        object.__setattr__(self, "section_type", kind)
        required = {
            CrossSectionType.CIRCULAR: {"diameter"},
            CrossSectionType.RECTANGULAR: {"width", "height"},
            CrossSectionType.TRAPEZOIDAL: {"top_width", "bottom_width", "height"},
        }[kind]
        if set(self.dimensions) != required:
            raise ValueError("{} section requires exactly {}".format(
                kind.value, ", ".join(sorted(required))))
        normalized = {}
        for key, value in self.dimensions.items():
            if not isinstance(value, Quantity) or value.dimension != "length":
                raise TypeError("Cross-section dimensions must be length Quantities.")
            if value.base_value <= 0:
                raise ValueError("Cross-section dimensions must be positive.")
            normalized[key] = value
        angle = float(self.orientation_deg)
        if not math.isfinite(angle):
            raise ValueError("Section orientation must be finite.")
        object.__setattr__(self, "dimensions", normalized)
        object.__setattr__(self, "orientation_deg", angle)

    @property
    def area_m2(self):
        d = {key: value.to("m").value for key, value in self.dimensions.items()}
        if self.section_type == CrossSectionType.CIRCULAR:
            return math.pi * d["diameter"] ** 2 / 4.0
        if self.section_type == CrossSectionType.RECTANGULAR:
            return d["width"] * d["height"]
        return (d["top_width"] + d["bottom_width"]) * d["height"] / 2.0

    @property
    def wetted_perimeter_m(self):
        d = {key: value.to("m").value for key, value in self.dimensions.items()}
        if self.section_type == CrossSectionType.CIRCULAR:
            return math.pi * d["diameter"]
        if self.section_type == CrossSectionType.RECTANGULAR:
            return 2.0 * (d["width"] + d["height"])
        side = math.hypot(d["height"], (d["bottom_width"] - d["top_width"]) / 2.0)
        return d["top_width"] + d["bottom_width"] + 2.0 * side

    @property
    def hydraulic_diameter_m(self):
        return 4.0 * self.area_m2 / self.wetted_perimeter_m

    def to_dict(self):
        return {
            "section_type": self.section_type.value,
            "dimensions": {key: value.to_dict()
                           for key, value in self.dimensions.items()},
            "orientation_deg": self.orientation_deg,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(data["section_type"],
                   {key: Quantity.from_dict(value)
                    for key, value in data["dimensions"].items()},
                   data.get("orientation_deg", 0.0))


@dataclass
class FeedSegment:
    name: str
    component_type: FeedComponentType
    start_node_id: str
    end_node_id: str
    centerline: list
    sections: list
    segment_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    notes: str = ""
    coordinate_unit: str = "mm"

    def __post_init__(self):
        if not str(self.name).strip():
            raise ValueError("Feed segment name is required.")
        if not isinstance(self.component_type, FeedComponentType):
            self.component_type = FeedComponentType(self.component_type)
        if not self.start_node_id or not self.end_node_id:
            raise ValueError("Feed segment must identify start and end nodes.")
        if self.start_node_id == self.end_node_id:
            raise ValueError("Feed segment cannot start and end at the same node.")
        self.centerline = [tuple(float(v) for v in point)
                           for point in self.centerline]
        if len(self.centerline) < 2 or any(len(point) != 3 for point in self.centerline):
            raise ValueError("Centerline requires at least two 3D points.")
        if not all(math.isfinite(v) for point in self.centerline for v in point):
            raise ValueError("Centerline coordinates must be finite.")
        if not self.sections or any(not isinstance(s, FeedCrossSection)
                                    for s in self.sections):
            raise ValueError("At least one valid cross-section is required.")
        if len(self.sections) not in (1, len(self.centerline)):
            raise ValueError("Use one constant section or one section per centerline point.")
        if not self.segment_id:
            raise ValueError("Feed segment ID is required.")
        if Quantity(1, self.coordinate_unit).dimension != "length":
            raise ValueError("Feed centerline coordinate unit must be a length.")

    @property
    def length_m(self):
        raw_length = sum(math.dist(a, b) for a, b in zip(
            self.centerline, self.centerline[1:]))
        return Quantity(raw_length, self.coordinate_unit).to("m").value

    @property
    def volume_m3(self):
        if len(self.sections) == 1:
            return self.sections[0].area_m2 * self.length_m
        total = 0.0
        for index, (a, b) in enumerate(zip(self.centerline, self.centerline[1:])):
            raw_length = math.dist(a, b)
            length = Quantity(raw_length, self.coordinate_unit).to("m").value
            area_a = self.sections[index].area_m2
            area_b = self.sections[index + 1].area_m2
            total += length * (area_a + area_b) / 2.0
        return total

    def to_dict(self):
        return {
            "segment_id": self.segment_id, "name": self.name,
            "component_type": self.component_type.value,
            "start_node_id": self.start_node_id, "end_node_id": self.end_node_id,
            "centerline": [list(point) for point in self.centerline],
            "sections": [section.to_dict() for section in self.sections],
            "notes": self.notes, "coordinate_unit": self.coordinate_unit,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            name=data["name"], component_type=data["component_type"],
            start_node_id=data["start_node_id"], end_node_id=data["end_node_id"],
            centerline=data["centerline"],
            sections=[FeedCrossSection.from_dict(item)
                      for item in data["sections"]],
            segment_id=data["segment_id"], notes=data.get("notes", ""),
            coordinate_unit=data.get("coordinate_unit", "mm"),
        )


class FeedNetwork:
    """Directed graph of connected sprue/runner/gate/vent geometry."""

    def __init__(self, name, nodes=None, segments=None, network_id=None,
                 revision=1, metadata=None, coordinate_unit="mm"):
        self.name = str(name)
        self.network_id = network_id or str(uuid.uuid4())
        self.revision = int(revision)
        node_list = list(nodes or [])
        segment_list = list(segments or [])
        self.nodes = {node.node_id: node for node in node_list}
        self.segments = {segment.segment_id: segment
                         for segment in segment_list}
        if len(self.nodes) != len(node_list):
            raise ValueError("Duplicate feed node IDs.")
        if len(self.segments) != len(segment_list):
            raise ValueError("Duplicate feed segment IDs.")
        self.coordinate_unit = str(coordinate_unit)
        if Quantity(1, self.coordinate_unit).dimension != "length":
            raise ValueError("Network coordinate unit must be a length.")
        self.metadata = dict(metadata or {})
        if not self.name.strip() or not self.network_id or self.revision < 1:
            raise ValueError("Network identity, name and positive revision are required.")
        self.validate()

    def validate(self):
        if len(self.nodes) != len(set(self.nodes)) or len(self.segments) != len(set(self.segments)):
            raise ValueError("Duplicate feed network IDs.")
        for segment in self.segments.values():
            if segment.coordinate_unit != self.coordinate_unit:
                raise ValueError("Segment and network coordinate units must match.")
            if segment.start_node_id not in self.nodes or segment.end_node_id not in self.nodes:
                raise ValueError("Feed segment references an unknown node.")
            start = self.nodes[segment.start_node_id].position
            end = self.nodes[segment.end_node_id].position
            if math.dist(segment.centerline[0], start) > 1e-6:
                raise ValueError("Centerline start does not coincide with start node.")
            if math.dist(segment.centerline[-1], end) > 1e-6:
                raise ValueError("Centerline end does not coincide with end node.")
        return True

    def validate_flow_topology(self, require_sprue_gate=True):
        """Validate directed reachability from Sprue inlets to Gate outlets."""
        if not self.segments:
            raise ValueError("Feed network contains no segments.")
        incoming = {node_id: [] for node_id in self.nodes}
        outgoing = {node_id: [] for node_id in self.nodes}
        sprues = [segment for segment in self.segments.values()
                  if segment.component_type == FeedComponentType.SPRUE]
        gates = [segment for segment in self.segments.values()
                 if segment.component_type == FeedComponentType.GATE]
        if require_sprue_gate and (not sprues or not gates):
            raise ValueError("Feed topology requires at least one Sprue and one Gate.")
        for segment in self.segments.values():
            outgoing[segment.start_node_id].append(segment)
            incoming[segment.end_node_id].append(segment)
        roots = {segment.start_node_id for segment in sprues}
        if any(incoming[node_id] for node_id in roots):
            raise ValueError("A Sprue inlet cannot have an upstream feed segment.")
        reached = set(roots)
        pending = list(roots)
        while pending:
            node_id = pending.pop()
            for segment in outgoing[node_id]:
                if segment.end_node_id not in reached:
                    reached.add(segment.end_node_id)
                    pending.append(segment.end_node_id)
        unreachable = sorted(set(self.nodes)-reached)
        if unreachable:
            raise ValueError("Nodes are not directionally reachable from a Sprue inlet: " + ", ".join(unreachable))
        for gate in gates:
            if gate.end_node_id not in self.nodes or outgoing[gate.end_node_id]:
                raise ValueError("Each Gate must terminate at a cavity/outlet node with no downstream feed segment.")
        return {"sprue_inlet_node_ids": sorted(roots),
                "gate_outlet_node_ids": sorted(gate.end_node_id for gate in gates),
                "reachable_node_count": len(reached)}

    def add_node(self, node):
        if node.node_id in self.nodes:
            raise ValueError("Feed node ID already exists.")
        self.nodes[node.node_id] = node
        self.revision += 1

    def add_segment(self, segment):
        if segment.segment_id in self.segments:
            raise ValueError("Feed segment ID already exists.")
        if segment.start_node_id not in self.nodes or segment.end_node_id not in self.nodes:
            raise ValueError("Add both endpoint nodes before the segment.")
        self.segments[segment.segment_id] = segment
        try:
            self.validate()
        except Exception:
            del self.segments[segment.segment_id]
            raise
        self.revision += 1

    def remove_node(self, node_id):
        if node_id not in self.nodes:
            raise KeyError(node_id)
        attached = [s.segment_id for s in self.segments.values()
                    if node_id in (s.start_node_id, s.end_node_id)]
        if attached:
            raise ValueError("Cannot remove a node used by segments: " +
                             ", ".join(attached))
        del self.nodes[node_id]
        self.revision += 1

    @property
    def total_volume_m3(self):
        return sum(segment.volume_m3 for segment in self.segments.values())

    @property
    def total_length_m(self):
        return sum(segment.length_m for segment in self.segments.values())

    @property
    def component_volumes_m3(self):
        result = {}
        for segment in self.segments.values():
            key = segment.component_type.value
            result[key] = result.get(key, 0.0) + segment.volume_m3
        return result

    def connected_components(self):
        adjacency = {node_id: set() for node_id in self.nodes}
        for segment in self.segments.values():
            adjacency[segment.start_node_id].add(segment.end_node_id)
            adjacency[segment.end_node_id].add(segment.start_node_id)
        remaining = set(adjacency)
        components = []
        while remaining:
            seed = remaining.pop()
            found = {seed}
            stack = [seed]
            while stack:
                current = stack.pop()
                for neighbour in adjacency[current] & remaining:
                    remaining.remove(neighbour)
                    found.add(neighbour)
                    stack.append(neighbour)
            components.append(found)
        return components

    def audit(self):
        self.validate()
        isolated = sorted(node_id for node_id in self.nodes
                          if not any(node_id in (s.start_node_id, s.end_node_id)
                                     for s in self.segments.values()))
        disconnected = len(self.connected_components()) > 1
        return {
            "valid": True,
            "node_count": len(self.nodes),
            "segment_count": len(self.segments),
            "isolated_node_ids": isolated,
            "disconnected": disconnected,
            "total_length_m": self.total_length_m,
            "total_volume_m3": self.total_volume_m3,
            "component_volumes_m3": self.component_volumes_m3,
        }

    def to_dict(self):
        return {
            "schema_version": FEED_NETWORK_SCHEMA_VERSION,
            "network_id": self.network_id, "revision": self.revision,
            "name": self.name, "coordinate_unit": self.coordinate_unit,
            "nodes": [node.to_dict() for node in self.nodes.values()],
            "segments": [segment.to_dict() for segment in self.segments.values()],
            "metadata": self.metadata,
        }

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=True, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != FEED_NETWORK_SCHEMA_VERSION:
            raise ValueError("Unsupported feed-network schema version.")
        return cls(
            data["name"],
            nodes=[FeedNode.from_dict(item) for item in data.get("nodes", [])],
            segments=[FeedSegment.from_dict(item) for item in data.get("segments", [])],
            network_id=data["network_id"], revision=data["revision"],
            metadata=data.get("metadata", {}),
            coordinate_unit=data.get("coordinate_unit", "mm"),
        )

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))
