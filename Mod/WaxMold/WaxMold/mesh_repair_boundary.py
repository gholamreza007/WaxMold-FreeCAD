"""Extract conservative tetrahedral repair-region boundary manifests.

This is a geometry-independent preparation step for a future CAD-conforming
local remesher. It does not create or modify mesh elements.
"""
from dataclasses import dataclass


_FACE_CORNERS = ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))


@dataclass(frozen=True)
class RepairBoundaryManifest:
    selected_element_tags: tuple
    interior_interface_faces: tuple
    external_boundary_faces: tuple
    selected_internal_faces: tuple
    boundary_node_tags: tuple
    status: str
    warnings: tuple

    def to_dict(self):
        return {
            "selected_element_tags": list(self.selected_element_tags),
            "interior_interface_faces": [
                {"nodes": list(face), "selected_element": owner_selected,
                 "outside_element": owner_outside}
                for face, owner_selected, owner_outside in self.interior_interface_faces
            ],
            "external_boundary_faces": [
                {"nodes": list(face), "selected_element": owner}
                for face, owner in self.external_boundary_faces
            ],
            "selected_internal_faces": [
                {"nodes": list(face), "owners": list(owners)}
                for face, owners in self.selected_internal_faces
            ],
            "boundary_node_tags": list(self.boundary_node_tags),
            "status": self.status,
            "warnings": list(self.warnings),
        }


def extract_repair_boundary(element_connectivity, selected_element_tags):
    """Extract selected-region interfaces using tetra corner-node faces.

    Quadratic tetrahedra are supported for topological incidence; this manifest
    intentionally records corner nodes only. Curved high-order face geometry
    must be reconstructed from all midside nodes by a CAD-aware backend.
    """
    if not isinstance(element_connectivity, dict):
        raise TypeError("element_connectivity must be a dictionary.")
    selected = {int(tag) for tag in selected_element_tags}
    if not selected:
        raise ValueError("At least one selected element tag is required.")
    cells = {}
    face_owners = {}
    for raw_tag, raw_cell in element_connectivity.items():
        tag = int(raw_tag)
        cell = tuple(int(node) for node in raw_cell)
        if tag <= 0 or len(cell) not in (4, 10) or len(set(cell[:4])) != 4:
            raise ValueError("Only valid 4/10-node tetrahedral connectivity is supported.")
        if tag in cells:
            raise ValueError("Duplicate element tag.")
        cells[tag] = cell
        for face_indices in _FACE_CORNERS:
            face = tuple(sorted(cell[index] for index in face_indices))
            face_owners.setdefault(face, []).append(tag)
    missing = selected - set(cells)
    if missing:
        raise ValueError("Selected elements are missing from connectivity: " +
                         ", ".join(map(str, sorted(missing))))
    interfaces = []
    external = []
    internal = []
    nonmanifold = []
    for face, owners in face_owners.items():
        chosen = [tag for tag in owners if tag in selected]
        outside = [tag for tag in owners if tag not in selected]
        if len(owners) > 2 and chosen:
            nonmanifold.append(face)
        elif len(chosen) == 1 and len(outside) == 1:
            interfaces.append((face, chosen[0], outside[0]))
        elif len(chosen) == 1 and len(owners) == 1:
            external.append((face, chosen[0]))
        elif len(chosen) == 2:
            internal.append((face, tuple(sorted(chosen))))
    if nonmanifold:
        raise ValueError("Repair region touches non-manifold faces: " +
                         repr(sorted(nonmanifold)))
    node_tags = set()
    for face, _, _ in interfaces:
        node_tags.update(face)
    for face, _ in external:
        node_tags.update(face)
    warnings = [
        "Boundary faces contain corner nodes only; quadratic midside geometry is not represented.",
        "External boundary faces require projection and deviation checks against source CAD.",
        "Interior interfaces must be matched exactly by replacement elements.",
    ]
    return RepairBoundaryManifest(
        tuple(sorted(selected)), tuple(sorted(interfaces)),
        tuple(sorted(external)), tuple(sorted(internal)),
        tuple(sorted(node_tags)), "boundary_extracted", tuple(warnings),
    )
