"""Build and validate an oriented triangular boundary for a repair region.

The first implementation is intentionally limited to linear tetrahedra.
Quadratic faces require curved high-order surface reconstruction and are
rejected rather than flattened silently.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
import math


_FACE_TEMPLATES = ((1, 2, 3), (0, 3, 2), (0, 1, 3), (0, 2, 1))


@dataclass(frozen=True)
class RepairSurface:
    triangles: tuple
    boundary_kind: tuple
    connected_components: tuple
    signed_volume: float
    minimum_triangle_area: float
    edge_count: int
    status: str
    warnings: tuple

    def to_dict(self):
        return {
            "triangles": [list(face) for face in self.triangles],
            "boundary_kind": list(self.boundary_kind),
            "connected_components": [list(component) for component in self.connected_components],
            "signed_volume": self.signed_volume,
            "minimum_triangle_area": self.minimum_triangle_area,
            "edge_count": self.edge_count,
            "status": self.status,
            "warnings": list(self.warnings),
        }


def _sub(a, b):
    return tuple(a[i] - b[i] for i in range(3))


def _dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _tet_signed_six_volume(points):
    return _dot(_sub(points[1], points[0]),
                _cross(_sub(points[2], points[0]),
                       _sub(points[3], points[0])))


def _orient_outward(face, tetra_points):
    p0, p1, p2 = (tetra_points_by_tag[t] for t in face)
    normal = _cross(_sub(p1, p0), _sub(p2, p0))
    face_center = tuple((p0[i] + p1[i] + p2[i]) / 3.0 for i in range(3))
    cell_center = tuple(sum(point[i] for point in tetra_points) / 4.0
                        for i in range(3))
    if _dot(normal, _sub(face_center, cell_center)) < 0:
        return (face[0], face[2], face[1])
    return face


def build_repair_surface(element_connectivity, node_coordinates,
                         selected_element_tags, area_tolerance=1e-14):
    """Create an outward-oriented, closed triangular surface of selected cells."""
    if not isinstance(element_connectivity, dict) or not isinstance(node_coordinates, dict):
        raise TypeError("Connectivity and node coordinates must be dictionaries.")
    selected = {int(tag) for tag in selected_element_tags}
    if not selected:
        raise ValueError("At least one selected element is required.")
    tolerance = float(area_tolerance)
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("area_tolerance must be finite and non-negative.")
    cells = {}
    face_owners = defaultdict(list)
    for raw_tag, raw_nodes in element_connectivity.items():
        tag = int(raw_tag)
        nodes = tuple(int(node) for node in raw_nodes)
        if len(nodes) != 4:
            if len(nodes) == 10:
                raise NotImplementedError(
                    "Quadratic tetrahedra require high-order surface reconstruction."
                )
            raise ValueError("Only 4-node linear tetrahedra are supported.")
        if tag <= 0 or len(set(nodes)) != 4:
            raise ValueError("Invalid tetrahedron tag or repeated corner node.")
        if any(node not in node_coordinates for node in nodes):
            raise ValueError("Tetrahedron references a missing node coordinate.")
        points = [tuple(float(v) for v in node_coordinates[node]) for node in nodes]
        if any(len(point) != 3 or any(not math.isfinite(v) for v in point)
               for point in points):
            raise ValueError("Node coordinates must be finite 3D points.")
        if abs(_tet_signed_six_volume(points)) <= tolerance:
            raise ValueError("Degenerate tetrahedron prevents boundary orientation.")
        cells[tag] = (nodes, points)
        for local_face in _FACE_TEMPLATES:
            key = tuple(sorted(nodes[index] for index in local_face))
            face_owners[key].append((tag, tuple(nodes[index] for index in local_face)))
    missing = selected - set(cells)
    if missing:
        raise ValueError("Selected element tags are absent: " + repr(sorted(missing)))

    triangles = []
    kinds = []
    for key, owners in face_owners.items():
        inside = [(tag, face) for tag, face in owners if tag in selected]
        outside = [(tag, face) for tag, face in owners if tag not in selected]
        if len(owners) > 2 and inside:
            raise ValueError("Repair boundary touches a non-manifold face: " + repr(key))
        if len(inside) == 1 and len(outside) <= 1:
            owner, local_face = inside[0]
            _, tetra_points = cells[owner]
            # Use coordinate lookup by node tag for the orientation test.
            tetra_points_by_tag = {
                node: tuple(float(v) for v in node_coordinates[node])
                for node in cells[owner][0]
            }
            p0, p1, p2 = (tetra_points_by_tag[t] for t in local_face)
            normal = _cross(_sub(p1, p0), _sub(p2, p0))
            face_center = tuple((p0[i] + p1[i] + p2[i]) / 3.0 for i in range(3))
            cell_center = tuple(sum(point[i] for point in tetra_points) / 4.0
                                for i in range(3))
            if _dot(normal, _sub(face_center, cell_center)) < 0:
                local_face = (local_face[0], local_face[2], local_face[1])
            triangles.append(local_face)
            kinds.append("interface" if outside else "external")
    if not triangles:
        raise ValueError("Selected region produced no boundary triangles.")

    edge_owners = defaultdict(list)
    for face_index, tri in enumerate(triangles):
        a, b, c = tri
        for start, end in ((a, b), (b, c), (c, a)):
            edge_owners[tuple(sorted((start, end)))].append(
                (face_index, start, end))
    bad_edges = {
        edge: owners for edge, owners in edge_owners.items()
        if len(owners) != 2 or owners[0][1:] != owners[1][1:][::-1]
    }
    if bad_edges:
        raise ValueError(
            "Repair boundary is not a closed consistently oriented 2-manifold; "
            "invalid edge count=" + str(len(bad_edges))
        )

    face_adjacency = {i: set() for i in range(len(triangles))}
    for owners in edge_owners.values():
        a, b = owners[0][0], owners[1][0]
        face_adjacency[a].add(b)
        face_adjacency[b].add(a)
    remaining = set(face_adjacency)
    components = []
    while remaining:
        seed = min(remaining)
        remaining.remove(seed)
        queue = deque([seed])
        component = []
        while queue:
            current = queue.popleft()
            component.append(current)
            for neighbor in face_adjacency[current]:
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    queue.append(neighbor)
        components.append(tuple(sorted(component)))

    twice_areas = []
    signed_volume = 0.0
    for tri in triangles:
        p0, p1, p2 = (tuple(float(v) for v in node_coordinates[node])
                      for node in tri)
        cross = _cross(_sub(p1, p0), _sub(p2, p0))
        twice_areas.append(math.sqrt(_dot(cross, cross)))
        signed_volume += _dot(p0, _cross(p1, p2)) / 6.0
    if signed_volume <= tolerance:
        raise ValueError("Oriented repair boundary has non-positive enclosed volume.")
    return RepairSurface(
        tuple(triangles), tuple(kinds), tuple(components), signed_volume,
        min(twice_areas) / 2.0, len(edge_owners), "closed_oriented_surface",
        ("Surface uses linear corner-node triangles only.",
         "CAD projection and geometric deviation checks are not performed."),
    )
