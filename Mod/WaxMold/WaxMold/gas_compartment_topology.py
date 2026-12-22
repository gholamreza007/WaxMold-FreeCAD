"""Topological partition of residual gas volume during network filling."""
from dataclasses import dataclass
import hashlib
import math

from .feed_network import FeedNetwork


@dataclass(frozen=True)
class GasCompartment:
    compartment_id: str
    node_ids: tuple
    front_vertices: tuple
    segment_ids: tuple
    segment_gas_volumes_m3: dict
    front_segment_ids: tuple
    vent_node_ids: tuple
    gas_volume_m3: float
    is_vented: bool

    @property
    def is_trapped(self):
        return not self.is_vented

    def to_dict(self):
        return {
            "compartment_id": self.compartment_id,
            "node_ids": list(self.node_ids),
            "front_vertices": [list(item) if isinstance(item, tuple) else item
                               for item in self.front_vertices],
            "segment_ids": list(self.segment_ids),
            "segment_gas_volumes_m3": dict(self.segment_gas_volumes_m3),
            "front_segment_ids": list(self.front_segment_ids),
            "vent_node_ids": list(self.vent_node_ids),
            "gas_volume_m3": self.gas_volume_m3,
            "is_vented": self.is_vented,
            "is_trapped": self.is_trapped,
        }


@dataclass(frozen=True)
class GasCompartmentTopology:
    compartments: tuple
    component_by_front: dict
    trapped_compartment_ids: tuple
    vented_compartment_ids: tuple
    total_residual_gas_volume_m3: float
    warnings: tuple

    def to_dict(self):
        return {
            "compartments": [item.to_dict() for item in self.compartments],
            "component_by_front": dict(self.component_by_front),
            "trapped_compartment_ids": list(self.trapped_compartment_ids),
            "vented_compartment_ids": list(self.vented_compartment_ids),
            "total_residual_gas_volume_m3": self.total_residual_gas_volume_m3,
            "warnings": list(self.warnings),
            "evidence": "feed_network_residual_gas_topology_screening_not_cavity_cfd",
        }


def analyze_gas_compartments(
        network, segment_fill_fractions, vent_node_ids,
        active_front_segment_ids=(), fraction_tolerance=1e-12,
        wet_node_ids=()):
    """Partition remaining gas volumes using filled/unfilled feed segments.

    A partially filled segment contributes only its dry downstream remainder:
    a synthetic front vertex is connected to the segment end node, not its
    liquid-side start node. An unfilled segment remains a dry edge between
    its endpoint nodes. Fully filled segments are removed from the gas graph.
    """
    if not isinstance(network, FeedNetwork):
        raise TypeError("network must be a FeedNetwork.")
    if set(segment_fill_fractions) != set(network.segments):
        raise ValueError("Fill-fraction map must cover every feed segment exactly.")
    tolerance = float(fraction_tolerance)
    if not math.isfinite(tolerance) or not 0 <= tolerance < 0.01:
        raise ValueError("fraction_tolerance must be finite and in [0, 0.01).")
    vents = set(vent_node_ids)
    wet_nodes = set(wet_node_ids)
    if any(node not in network.nodes for node in wet_nodes):
        raise ValueError("Wet-node topology references an unknown feed node.")
    if any(node not in network.nodes for node in vents):
        raise ValueError("Gas vent topology references an unknown feed node.")
    active = set(active_front_segment_ids)
    if any(sid not in network.segments for sid in active):
        raise ValueError("Active front references an unknown feed segment.")

    fractions = {}
    for sid, raw in segment_fill_fractions.items():
        segment = network.segments[sid]
        value = float(raw)
        if not math.isfinite(value) or value < -tolerance or value > 1.0 + tolerance:
            raise ValueError("Fill fractions must be finite and within [0, 1].")
        fractions[sid] = min(1.0, max(0.0, value))
        if sid in active and fractions[sid] >= 1.0 - tolerance:
            raise ValueError("A fully filled segment cannot have an active gas front.")
        if (segment.start_node_id in wet_nodes and sid not in active and
                fractions[sid] < 1.0 - tolerance):
            raise ValueError(
                "Every unfilled segment starting at a wet node must be declared active.")

    adjacency = {}
    vertex_nodes = {}
    vertex_segments = {}
    vertex_volumes = {}
    front_vertex_by_segment = {}
    for sid, segment in network.segments.items():
        fraction = fractions[sid]
        if fraction >= 1.0 - tolerance:
            continue
        if fraction <= tolerance and sid not in active:
            a = ("node", segment.start_node_id)
            b = (("sealed", sid) if segment.end_node_id in wet_nodes
                 else ("node", segment.end_node_id))
            vertex_nodes[a] = segment.start_node_id
            if b[0] == "node":
                vertex_nodes[b] = segment.end_node_id
            front_vertex = a
            dry_volume = segment.volume_m3
        else:
            # The wet-side start node must not connect gas pockets across a
            # liquid-filled junction. A front vertex represents the gas side.
            a = ("front", sid)
            b = (("sealed", sid) if segment.end_node_id in wet_nodes
                 else ("node", segment.end_node_id))
            if b[0] == "node":
                vertex_nodes[b] = segment.end_node_id
            front_vertex = a
            dry_volume = (1.0 - fraction) * segment.volume_m3
        adjacency.setdefault(a, set()).add(b)
        adjacency.setdefault(b, set()).add(a)
        vertex_segments.setdefault(a, set()).add(sid)
        vertex_segments.setdefault(b, set()).add(sid)
        vertex_volumes[sid] = dry_volume
        if sid in active:
            front_vertex_by_segment[sid] = front_vertex

    missing_fronts = active - set(front_vertex_by_segment)
    if missing_fronts:
        raise ValueError(
            "Active gas fronts are absent from residual gas topology: " +
            ", ".join(sorted(missing_fronts)))

    remaining = set(adjacency)
    components = []
    component_by_front = {}
    while remaining:
        seed = min(remaining, key=repr)
        remaining.remove(seed)
        vertices = {seed}
        stack = [seed]
        while stack:
            current = stack.pop()
            for neighbour in adjacency[current] & remaining:
                remaining.remove(neighbour)
                vertices.add(neighbour)
                stack.append(neighbour)
        segment_ids = set()
        for vertex in vertices:
            segment_ids.update(vertex_segments.get(vertex, ()))
        front_ids = sorted(
            sid for sid, vertex in front_vertex_by_segment.items()
            if vertex in vertices)
        node_ids = sorted(
            vertex_nodes[vertex] for vertex in vertices
            if vertex in vertex_nodes)
        component_vents = sorted((set(node_ids) & vents) - wet_nodes)
        volume = math.fsum(vertex_volumes[sid] for sid in segment_ids)
        identity = hashlib.sha256(
            "\n".join(sorted(repr(vertex) for vertex in vertices)).encode("utf-8")
        ).hexdigest()[:16]
        compartment_id = "GC-" + identity
        compartment = GasCompartment(
            compartment_id, tuple(node_ids),
            tuple(sorted((vertex for vertex in vertices
                          if vertex[0] == "front"), key=repr)),
            tuple(sorted(segment_ids)),
            {sid: vertex_volumes[sid] for sid in sorted(segment_ids)},
            tuple(front_ids), tuple(component_vents), volume, bool(component_vents))
        components.append(compartment)
        for sid in front_ids:
            component_by_front[sid] = compartment_id

    components.sort(key=lambda item: item.compartment_id)
    trapped = tuple(item.compartment_id for item in components if item.is_trapped)
    vented = tuple(item.compartment_id for item in components if item.is_vented)
    total_volume = math.fsum(item.gas_volume_m3 for item in components)
    return GasCompartmentTopology(
        tuple(components), component_by_front, trapped, vented, total_volume,
        (
            "Residual gas volume is estimated only from the supplied feed-network segment geometry.",
            "A partially filled segment contributes its dry downstream remainder; CAD cavity volume is not inferred.",
            "Wet endpoint nodes are treated as liquid seals; a gas vent node already wetted by wax is no longer an open gas outlet.",
            "Gas compartments are topological components only; pressure, temperature, gas mass and dynamic pocket merging are not solved here.",
            "A compartment without a declared vent node is classified as trapped and requires a separate compression model.",
        ),
    )
