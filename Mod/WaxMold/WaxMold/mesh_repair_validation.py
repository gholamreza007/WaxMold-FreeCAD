"""Independent topology checks for replacement tetrahedral mesh regions.

This module does not trust a mesher's quality report. It verifies exact
preservation of protected interface triangles and the boundary topology
visible from replacement tetra connectivity.
"""
from collections import Counter
from dataclasses import dataclass


_TETRA_FACES = ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))


def _face_key(face, label):
    values = tuple(int(node) for node in face)
    if len(values) != 3 or len(set(values)) != 3 or any(node <= 0 for node in values):
        raise ValueError(label + " must contain three distinct positive node tags.")
    return tuple(sorted(values))


@dataclass(frozen=True)
class ReplacementBoundaryValidation:
    passed: bool
    element_count: int
    boundary_face_count: int
    protected_interface_count: int
    preserved_interface_count: int
    missing_interface_faces: tuple
    duplicate_interface_faces: tuple
    unexpected_boundary_faces: tuple
    nonmanifold_faces: tuple
    duplicate_elements: tuple
    warnings: tuple

    def to_dict(self):
        return {
            "passed": self.passed,
            "element_count": self.element_count,
            "boundary_face_count": self.boundary_face_count,
            "protected_interface_count": self.protected_interface_count,
            "preserved_interface_count": self.preserved_interface_count,
            "missing_interface_faces": [list(face) for face in self.missing_interface_faces],
            "duplicate_interface_faces": [list(face) for face in self.duplicate_interface_faces],
            "unexpected_boundary_faces": [list(face) for face in self.unexpected_boundary_faces],
            "nonmanifold_faces": [list(face) for face in self.nonmanifold_faces],
            "duplicate_elements": [list(cell) for cell in self.duplicate_elements],
            "warnings": list(self.warnings),
        }


def validate_replacement_region_boundary(
        element_connectivity, protected_interface_faces,
        allowed_boundary_faces=None):
    """Verify that replacement tetrahedra preserve all protected triangles.

    element_connectivity maps unique element tags to 4- or 10-node tetrahedra.
    Only corner nodes define triangular face topology. If supplied,
    allowed_boundary_faces must include every permitted open face of the
    replacement region (protected interfaces plus external CAD boundary).
    """
    if not isinstance(element_connectivity, dict) or not element_connectivity:
        raise ValueError("Replacement tetrahedral connectivity is required.")
    if not isinstance(protected_interface_faces, (list, tuple)):
        raise TypeError("protected_interface_faces must be a sequence.")
    protected = [_face_key(face, "Protected interface face")
                 for face in protected_interface_faces]
    if len(set(protected)) != len(protected):
        raise ValueError("Protected interface face list contains duplicates.")
    allowed = None
    if allowed_boundary_faces is not None:
        if not isinstance(allowed_boundary_faces, (list, tuple)):
            raise TypeError("allowed_boundary_faces must be a sequence.")
        allowed = [_face_key(face, "Allowed boundary face")
                   for face in allowed_boundary_faces]
        if len(set(allowed)) != len(allowed):
            raise ValueError("Allowed boundary face list contains duplicates.")
        if not set(protected).issubset(set(allowed)):
            raise ValueError("Every protected interface must be an allowed boundary face.")

    incidence = {}
    cell_keys = []
    for raw_tag, raw_cell in element_connectivity.items():
        tag = int(raw_tag)
        cell = tuple(int(node) for node in raw_cell)
        if tag <= 0 or len(cell) not in (4, 10):
            raise ValueError("Replacement elements must be tagged 4/10-node tetrahedra.")
        corners = cell[:4]
        if len(set(corners)) != 4 or any(node <= 0 for node in cell):
            raise ValueError("Replacement tetrahedron has invalid node tags.")
        cell_keys.append(tuple(sorted(corners)))
        for local_face in _TETRA_FACES:
            face = tuple(corners[index] for index in local_face)
            key = tuple(sorted(face))
            incidence.setdefault(key, []).append((tag, face))
    duplicates = tuple(sorted(
        cell for cell, count in Counter(cell_keys).items() if count > 1))
    nonmanifold = tuple(sorted(
        face for face, owners in incidence.items() if len(owners) > 2))
    boundary = {face for face, owners in incidence.items() if len(owners) == 1}
    missing = tuple(sorted(set(protected) - boundary))
    duplicate_interfaces = tuple(sorted(
        face for face in protected
        if len(incidence.get(face, ())) > 1))
    preserved = len(protected) - len(missing)
    unexpected = tuple(sorted(boundary - set(allowed))) if allowed is not None else ()
    warnings = []
    if missing:
        warnings.append("missing_protected_interface_faces")
    if duplicate_interfaces:
        warnings.append("protected_interface_faces_not_boundary")
    if unexpected:
        warnings.append("unexpected_open_boundary_faces")
    if nonmanifold:
        warnings.append("nonmanifold_faces")
    if duplicates:
        warnings.append("duplicate_tetrahedra")
    passed = not (missing or duplicate_interfaces or unexpected or nonmanifold or duplicates)
    return ReplacementBoundaryValidation(
        passed, len(element_connectivity), len(boundary), len(protected),
        preserved, missing, duplicate_interfaces, unexpected, nonmanifold,
        duplicates, tuple(warnings))
