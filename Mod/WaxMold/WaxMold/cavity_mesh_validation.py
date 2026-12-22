"""Independent geometric audit of a tetrahedral cavity mesh against CAD B-rep volume.

This module validates a mesh artifact's geometric volume and closed-manifold
topology. It does not establish CAD surface conformity or filling physics.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class CavityMeshVolumeAudit:
    cad_volume_m3: float
    mesh_volume_m3: float
    absolute_error_m3: float
    relative_error: float
    allowed_error_m3: float
    tetrahedron_count: int
    node_count: int
    boundary_face_count: int
    connected_component_count: int
    inverted_tetrahedron_count: int
    status: str = "volume_within_tolerance"
    evidence: str = "tetrahedral_volume_and_closed_topology_audit_not_cad_surface_validation"

    def to_dict(self):
        return {
            "cad_volume_m3": self.cad_volume_m3,
            "mesh_volume_m3": self.mesh_volume_m3,
            "absolute_error_m3": self.absolute_error_m3,
            "relative_error": self.relative_error,
            "allowed_error_m3": self.allowed_error_m3,
            "tetrahedron_count": self.tetrahedron_count,
            "node_count": self.node_count,
            "boundary_face_count": self.boundary_face_count,
            "connected_component_count": self.connected_component_count,
            "inverted_tetrahedron_count": self.inverted_tetrahedron_count,
            "status": self.status,
            "evidence": self.evidence,
        }


def _positive_tag(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(label + " must be a positive integer.")
    return value


def _tetra_signed_six_volume(a, b, c, d):
    ab = tuple(b[i] - a[i] for i in range(3))
    ac = tuple(c[i] - a[i] for i in range(3))
    ad = tuple(d[i] - a[i] for i in range(3))
    cross = (
        ac[1] * ad[2] - ac[2] * ad[1],
        ac[2] * ad[0] - ac[0] * ad[2],
        ac[0] * ad[1] - ac[1] * ad[0],
    )
    return math.fsum(ab[i] * cross[i] for i in range(3))


def audit_cavity_mesh_volume(cad_volume_m3, node_coordinates,
                             tetrahedron_connectivity,
                             relative_tolerance=1e-3,
                             absolute_tolerance_m3=0.0,
                             require_closed_manifold=True):
    """Compare a linear tetra mesh volume with an independently measured CAD volume.

    node_coordinates: {positive_node_tag: (x, y, z)} in metres.
    tetrahedron_connectivity: {positive_element_tag: (n1, n2, n3, n4)}.
    The routine rejects unused nodes, duplicate cells, degenerate cells,
    missing node references and non-manifold faces. A closed cavity mesh
    must have exactly two incident tetrahedra on every triangular face.
    """
    cad_volume = float(cad_volume_m3)
    rel_tol = float(relative_tolerance)
    abs_tol = float(absolute_tolerance_m3)
    if not math.isfinite(cad_volume) or cad_volume <= 0:
        raise ValueError("CAD cavity volume must be finite and positive.")
    if not math.isfinite(rel_tol) or rel_tol < 0:
        raise ValueError("Relative tolerance must be finite and non-negative.")
    if not math.isfinite(abs_tol) or abs_tol < 0:
        raise ValueError("Absolute tolerance must be finite and non-negative.")
    if not isinstance(node_coordinates, dict) or not node_coordinates:
        raise ValueError("A non-empty node-coordinate mapping is required.")
    if not isinstance(tetrahedron_connectivity, dict) or not tetrahedron_connectivity:
        raise ValueError("A non-empty tetrahedron mapping is required.")

    nodes = {}
    for raw_tag, raw_point in node_coordinates.items():
        tag = _positive_tag(raw_tag, "Node tag")
        if tag in nodes:
            raise ValueError("Duplicate normalized node tag.")
        point = tuple(float(v) for v in raw_point)
        if len(point) != 3 or not all(math.isfinite(v) for v in point):
            raise ValueError("Every node must have three finite coordinates in metres.")
        nodes[tag] = point

    cells = {}
    canonical_cells = set()
    used_nodes = set()
    face_owners = {}
    adjacency = {}
    signed_volumes = []
    inverted = 0
    for raw_tag, raw_cell in tetrahedron_connectivity.items():
        tag = _positive_tag(raw_tag, "Element tag")
        if tag in cells:
            raise ValueError("Duplicate normalized element tag.")
        cell = tuple(_positive_tag(v, "Tetrahedron node tag")
                     for v in raw_cell)
        if len(cell) != 4 or len(set(cell)) != 4:
            raise ValueError("Only four-node linear tetrahedra are supported.")
        if any(v not in nodes for v in cell):
            raise ValueError("Tetrahedron references a missing node.")
        canonical = tuple(sorted(cell))
        if canonical in canonical_cells:
            raise ValueError("Duplicate tetrahedron connectivity.")
        canonical_cells.add(canonical)
        cells[tag] = cell
        used_nodes.update(cell)
        a, b, c, d = (nodes[v] for v in cell)
        six_volume = _tetra_signed_six_volume(a, b, c, d)
        scale = max(math.dist(a, b), math.dist(a, c), math.dist(a, d),
                    math.dist(b, c), math.dist(b, d), math.dist(c, d))
        if not math.isfinite(six_volume) or scale <= 0 or abs(six_volume) <= 1e-14 * scale ** 3:
            raise ValueError("Degenerate tetrahedron detected.")
        if six_volume < 0:
            inverted += 1
        signed_volumes.append(abs(six_volume) / 6.0)
        adjacency[tag] = set()
        for face in ((cell[1], cell[2], cell[3]),
                     (cell[0], cell[3], cell[2]),
                     (cell[0], cell[1], cell[3]),
                     (cell[0], cell[2], cell[1])):
            key = tuple(sorted(face))
            face_owners.setdefault(key, []).append(tag)
            if len(face_owners[key]) > 2:
                raise ValueError("Non-manifold tetrahedral face detected.")

    if used_nodes != set(nodes):
        raise ValueError("Mesh contains unused nodes.")
    boundary_faces = [face for face, owners in face_owners.items()
                      if len(owners) == 1]
    if require_closed_manifold:
        boundary_edge_counts = {}
        for face in boundary_faces:
            for edge in ((face[0], face[1]), (face[1], face[2]),
                         (face[2], face[0])):
                key = tuple(sorted(edge))
                boundary_edge_counts[key] = boundary_edge_counts.get(key, 0) + 1
        invalid_edges = [edge for edge, count in boundary_edge_counts.items()
                         if count != 2]
        if invalid_edges:
            raise ValueError("Cavity boundary is open or non-manifold: each boundary edge must have two owners.")
    for owners in face_owners.values():
        if len(owners) == 2:
            adjacency[owners[0]].add(owners[1])
            adjacency[owners[1]].add(owners[0])

    remaining = set(cells)
    components = 0
    while remaining:
        components += 1
        seed = remaining.pop()
        stack = [seed]
        while stack:
            current = stack.pop()
            for neighbour in adjacency[current] & remaining:
                remaining.remove(neighbour)
                stack.append(neighbour)

    mesh_volume = math.fsum(signed_volumes)
    error = abs(mesh_volume - cad_volume)
    allowed = abs_tol + rel_tol * cad_volume
    relative_error = error / cad_volume
    if error > allowed:
        raise ValueError(
            "Cavity mesh volume mismatch: error {:.12g} m^3 exceeds {:.12g} m^3.".format(
                error, allowed))
    return CavityMeshVolumeAudit(
        cad_volume_m3=cad_volume,
        mesh_volume_m3=mesh_volume,
        absolute_error_m3=error,
        relative_error=relative_error,
        allowed_error_m3=allowed,
        tetrahedron_count=len(cells),
        node_count=len(nodes),
        boundary_face_count=len(boundary_faces),
        connected_component_count=components,
        inverted_tetrahedron_count=inverted,
    )
