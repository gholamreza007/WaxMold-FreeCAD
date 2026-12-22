"""Conservative, solver-neutral planning for local tetrahedral mesh repair.

This module identifies defect clusters, local neighborhoods and protected
interfaces. It intentionally does not mutate mesh connectivity or coordinates.
A downstream remesher must preserve the extracted interface and pass full
post-generation validation before a new revision can be accepted.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
from itertools import combinations


_FACE_CORNERS = ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))


@dataclass(frozen=True)
class MeshRepairZone:
    zone_id: int
    defect_element_tags: tuple
    affected_element_tags: tuple
    protected_interface_faces: tuple
    protected_interface_node_tags: tuple
    recommended_operations: tuple
    blocked_reasons: tuple

    def to_dict(self):
        return {
            "zone_id": self.zone_id,
            "defect_element_tags": list(self.defect_element_tags),
            "affected_element_tags": list(self.affected_element_tags),
            "protected_interface_faces": [list(face) for face in self.protected_interface_faces],
            "protected_interface_node_tags": list(self.protected_interface_node_tags),
            "recommended_operations": list(self.recommended_operations),
            "blocked_reasons": list(self.blocked_reasons),
        }


@dataclass(frozen=True)
class MeshRepairPlan:
    status: str
    planning_only: bool
    source_element_count: int
    defect_element_count: int
    zone_count: int
    zones: tuple
    warnings: tuple

    def to_dict(self):
        return {
            "status": self.status,
            "planning_only": self.planning_only,
            "source_element_count": self.source_element_count,
            "defect_element_count": self.defect_element_count,
            "zone_count": self.zone_count,
            "zones": [zone.to_dict() for zone in self.zones],
            "warnings": list(self.warnings),
        }


def _face_key(cell, face_indices):
    return tuple(sorted(cell[index] for index in face_indices))


def build_tetrahedral_adjacency(element_connectivity):
    """Build face-sharing adjacency; accepts 4- or 10-node tetrahedra."""
    cells = {}
    face_owners = defaultdict(list)
    for tag, raw in element_connectivity.items():
        tag = int(tag)
        cell = tuple(int(node) for node in raw)
        if tag <= 0 or len(cell) not in (4, 10) or len(set(cell[:4])) != 4:
            raise ValueError("Each element needs a positive tag and valid 4/10-node tetra connectivity.")
        if tag in cells:
            raise ValueError("Element tags must be unique.")
        cells[tag] = cell
        for face_indices in _FACE_CORNERS:
            face_owners[_face_key(cell, face_indices)].append(tag)
    adjacency = {tag: set() for tag in cells}
    nonmanifold_faces = []
    for face, owners in face_owners.items():
        if len(owners) == 2:
            a, b = owners
            adjacency[a].add(b)
            adjacency[b].add(a)
        elif len(owners) > 2:
            nonmanifold_faces.append(face)
    return (
        {tag: tuple(sorted(neighbors)) for tag, neighbors in adjacency.items()},
        {face: tuple(sorted(owners)) for face, owners in face_owners.items()},
        tuple(sorted(nonmanifold_faces)),
    )


def _connected_components(tags, adjacency):
    remaining = set(tags)
    components = []
    while remaining:
        seed = min(remaining)
        queue = deque([seed])
        remaining.remove(seed)
        component = []
        while queue:
            current = queue.popleft()
            component.append(current)
            for neighbor in adjacency[current]:
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    queue.append(neighbor)
        components.append(tuple(sorted(component)))
    return tuple(components)


def _expand_zone(seeds, adjacency, rings):
    selected = set(seeds)
    frontier = set(seeds)
    for _ in range(rings):
        next_frontier = {
            neighbor for tag in frontier for neighbor in adjacency[tag]
            if neighbor not in selected
        }
        selected.update(next_frontier)
        frontier = next_frontier
        if not frontier:
            break
    return selected


def plan_tetrahedral_repair(element_connectivity, defect_report,
                            neighborhood_rings=1):
    """Create local repair zones without changing source mesh data.

    Faces separating selected cells from unaffected cells become protected
    interfaces. Boundary faces and non-manifold interfaces are explicitly
    reported; geometry-conformance checks require a CAD-aware remesher and are
    not claimed here.
    """
    if isinstance(neighborhood_rings, bool) or not isinstance(neighborhood_rings, int) or neighborhood_rings < 0:
        raise ValueError("neighborhood_rings must be a non-negative integer.")
    if not isinstance(defect_report, dict):
        raise TypeError("defect_report must be a dictionary.")
    defects = defect_report.get("defects")
    if not isinstance(defects, list):
        raise ValueError("defect_report must contain a defects list.")
    adjacency, face_owners, nonmanifold_faces = build_tetrahedral_adjacency(
        element_connectivity)
    known_tags = set(adjacency)
    defect_by_tag = {}
    for defect in defects:
        tag = int(defect["element_tag"])
        if tag not in known_tags:
            raise ValueError("Defect report references an element absent from connectivity.")
        if tag in defect_by_tag:
            raise ValueError("Defect report contains duplicate element tags.")
        defect_by_tag[tag] = tuple(str(reason) for reason in defect.get("reasons", ()))
    if not defect_by_tag:
        return MeshRepairPlan(
            "no_repair_required", True, len(known_tags), 0, 0, (),
            ("No defects were supplied; source mesh was not modified.",),
        )

    components = _connected_components(defect_by_tag, adjacency)
    nonmanifold_set = set(nonmanifold_faces)
    zones = []
    for zone_index, component in enumerate(components, 1):
        affected = _expand_zone(component, adjacency, neighborhood_rings)
        interface_faces = []
        interface_nodes = set()
        blocked = set()
        operations = set()
        for face, owners in face_owners.items():
            selected_owners = [owner for owner in owners if owner in affected]
            outside_owners = [owner for owner in owners if owner not in affected]
            if selected_owners and outside_owners:
                interface_faces.append(face)
                interface_nodes.update(face)
            if len(owners) > 2 and selected_owners:
                blocked.add("nonmanifold_interface_requires_manual_review")
            if len(owners) == 1 and selected_owners:
                blocked.add("external_boundary_requires_geometry_conformance_check")
        for tag in component:
            reasons = set(defect_by_tag[tag])
            if reasons & {"inverted_orientation"}:
                operations.add("orientation_repair_candidate")
            if reasons & {"gmsh_sicn_below_threshold", "aspect_ratio_exceeded"}:
                operations.add("local_remesh_candidate")
            if reasons & {"degenerate_or_below_minimum_volume", "repeated_corner_node"}:
                operations.add("topology_reconstruction_candidate")
            if not reasons:
                operations.add("review_unclassified_defect")
        if nonmanifold_set:
            for face in nonmanifold_set:
                if any(owner in affected for owner in face_owners[face]):
                    blocked.add("nonmanifold_topology_in_repair_neighborhood")
        zones.append(MeshRepairZone(
            zone_index, tuple(component), tuple(sorted(affected)),
            tuple(sorted(interface_faces)), tuple(sorted(interface_nodes)),
            tuple(sorted(operations)), tuple(sorted(blocked)),
        ))
    warnings = [
        "Planning only: source mesh coordinates and connectivity were not modified.",
        "Protected interfaces must be preserved by any downstream remesher.",
        "Full geometry conformity and post-remesh quality validation are mandatory.",
    ]
    return MeshRepairPlan(
        "review_required", True, len(known_tags), len(defect_by_tag),
        len(zones), tuple(zones), tuple(warnings),
    )
