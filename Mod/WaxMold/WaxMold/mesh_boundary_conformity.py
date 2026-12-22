"""Independent topological comparison of a tetra mesh boundary to a shell."""
from dataclasses import dataclass


_TETRA_FACES = (
    (0, 2, 1),
    (0, 1, 3),
    (1, 2, 3),
    (2, 0, 3),
)


@dataclass(frozen=True)
class MeshBoundaryConformityReport:
    passed: bool
    expected_face_count: int
    actual_boundary_face_count: int
    missing_faces: tuple
    unexpected_faces: tuple
    nonmanifold_faces: tuple
    warnings: tuple

    def to_dict(self):
        return {
            "passed": self.passed,
            "expected_face_count": self.expected_face_count,
            "actual_boundary_face_count": self.actual_boundary_face_count,
            "missing_faces": [list(face) for face in self.missing_faces],
            "unexpected_faces": [list(face) for face in self.unexpected_faces],
            "nonmanifold_faces": [list(face) for face in self.nonmanifold_faces],
            "warnings": list(self.warnings),
        }


def validate_tetrahedral_boundary(element_connectivity, expected_triangles):
    """Require exact equality between tetra boundary faces and shell triangles.

    The comparison is topological and ignores triangle orientation. It supports
    4-node and 10-node tetrahedra, using corner nodes for face incidence.
    Geometric deviation, face orientation and element quality are not assessed.
    """
    if not isinstance(element_connectivity, dict) or not element_connectivity:
        raise ValueError("element_connectivity must be a non-empty mapping.")
    if not isinstance(expected_triangles, (tuple, list)) or not expected_triangles:
        raise ValueError("expected_triangles must be a non-empty sequence.")

    expected = set()
    for raw_face in expected_triangles:
        face = tuple(int(node) for node in raw_face)
        if len(face) != 3 or any(node <= 0 for node in face) or len(set(face)) != 3:
            raise ValueError("Expected shell faces must be valid 3-node triangles.")
        key = tuple(sorted(face))
        if key in expected:
            raise ValueError("Expected shell contains duplicate triangles.")
        expected.add(key)

    face_owners = {}
    seen_cells = set()
    for raw_element_tag, raw_nodes in element_connectivity.items():
        element_tag = int(raw_element_tag)
        nodes = tuple(int(node) for node in raw_nodes)
        if element_tag <= 0 or len(nodes) not in (4, 10):
            raise ValueError("Only positively tagged 4-node or 10-node tetrahedra are supported.")
        corners = nodes[:4]
        if any(node <= 0 for node in nodes) or len(set(corners)) != 4:
            raise ValueError("Tetrahedron node tags are invalid or corner nodes are repeated.")
        cell_key = tuple(sorted(corners))
        if cell_key in seen_cells:
            raise ValueError("Duplicate tetrahedron connectivity detected.")
        seen_cells.add(cell_key)
        for face_indices in _TETRA_FACES:
            face = tuple(corners[index] for index in face_indices)
            key = tuple(sorted(face))
            face_owners.setdefault(key, 0)
            face_owners[key] += 1

    nonmanifold = tuple(sorted(
        face for face, count in face_owners.items() if count > 2))
    actual = {
        face for face, count in face_owners.items() if count == 1
    }
    missing = tuple(sorted(expected - actual))
    unexpected = tuple(sorted(actual - expected))
    passed = not nonmanifold and not missing and not unexpected
    warnings = []
    if nonmanifold:
        warnings.append("Tetrahedral mesh contains nonmanifold faces.")
    if missing:
        warnings.append("One or more expected shell triangles are absent from the tetrahedral boundary.")
    if unexpected:
        warnings.append("Tetrahedral boundary contains faces not present in the expected shell.")
    return MeshBoundaryConformityReport(
        passed, len(expected), len(actual), missing, unexpected,
        nonmanifold, tuple(warnings))
