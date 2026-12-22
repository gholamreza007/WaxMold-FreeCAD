"""Topology-aware validation of tetrahedral volume mesh connectivity.
This module reports only checks computed from element connectivity and
supplied element-quality samples.
"""
from collections import Counter
from dataclasses import dataclass
import math

@dataclass(frozen=True)
class MeshValidationCriteria:
    minimum_gmsh_sicn: float = 0.05
    maximum_aspect_ratio: float = None
    reject_isolated_nodes: bool = True
    reject_duplicate_elements: bool = True
    reject_nonmanifold_faces: bool = True
    reject_degenerate_elements: bool = True

    def __post_init__(self):
        if not math.isfinite(float(self.minimum_gmsh_sicn)):
            raise ValueError("Minimum Gmsh SICN must be finite.")
        if not -1.0 <= self.minimum_gmsh_sicn <= 1.0:
            raise ValueError("Minimum Gmsh SICN must be in [-1, 1].")
        if self.maximum_aspect_ratio is not None and (
            not math.isfinite(float(self.maximum_aspect_ratio)) or
            self.maximum_aspect_ratio <= 0
        ):
            raise ValueError("Maximum aspect ratio must be finite and positive.")

@dataclass(frozen=True)
class MeshValidationReport:
    passed: bool
    node_count: int
    volume_element_count: int
    isolated_node_count: int
    duplicate_element_count: int
    degenerate_element_count: int
    boundary_face_count: int
    nonmanifold_face_count: int
    minimum_gmsh_sicn: float
    warnings: tuple

    def to_dict(self):
        return {
            "passed": self.passed, "node_count": self.node_count,
            "volume_element_count": self.volume_element_count,
            "isolated_node_count": self.isolated_node_count,
            "duplicate_element_count": self.duplicate_element_count,
            "degenerate_element_count": self.degenerate_element_count,
            "boundary_face_count": self.boundary_face_count,
            "nonmanifold_face_count": self.nonmanifold_face_count,
            "minimum_gmsh_sicn": self.minimum_gmsh_sicn,
            "warnings": list(self.warnings),
        }

_TETRA_FACES = ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))

def validate_tetrahedral_connectivity(node_tags, element_connectivity,
                                      quality_values, criteria=None,
                                      expected_element_count=None):
    """Validate tetra corner-node connectivity and Gmsh SICN samples.

    For quadratic tetrahedra, pass all ten nodes; the first four define
    corner-face topology while all ten are counted as connected nodes.
    """
    criteria = criteria or MeshValidationCriteria()
    nodes = {int(tag) for tag in node_tags}
    elements = [tuple(int(tag) for tag in item) for item in element_connectivity]
    qualities = [float(value) for value in quality_values]
    warnings = []
    if not nodes:
        raise ValueError("Mesh contains no nodes.")
    if not elements:
        raise ValueError("Mesh contains no tetrahedral volume elements.")
    if expected_element_count is not None and len(elements) != expected_element_count:
        raise ValueError("Tetrahedral connectivity count does not match element tags.")
    if len(qualities) != len(elements):
        raise ValueError("One Gmsh SICN value is required per tetrahedron.")
    if any(not math.isfinite(v) or v < -1.0 or v > 1.0 for v in qualities):
        raise ValueError("Gmsh SICN values must be finite and in [-1, 1].")
    used_nodes = set()
    element_keys = []
    face_incidence = Counter()
    degenerate = 0
    for element in elements:
        if len(element) not in (4, 10):
            raise ValueError("Tetrahedral connectivity must contain four or ten node tags.")
        corners = element[:4]
        if len(set(corners)) != 4:
            degenerate += 1
        if any(tag not in nodes for tag in element):
            raise ValueError("Element connectivity references an unknown node tag.")
        used_nodes.update(element)
        element_keys.append(tuple(sorted(corners)))
        for face in _TETRA_FACES:
            face_incidence[tuple(sorted(corners[i] for i in face))] += 1
    duplicates = len(element_keys) - len(set(element_keys))
    isolated = len(nodes - used_nodes)
    boundary = sum(1 for count in face_incidence.values() if count == 1)
    nonmanifold = sum(1 for count in face_incidence.values() if count > 2)
    minimum_sicn = min(qualities)
    if isolated: warnings.append("isolated_nodes")
    if duplicates: warnings.append("duplicate_elements")
    if degenerate: warnings.append("degenerate_elements")
    if nonmanifold: warnings.append("nonmanifold_faces")
    if minimum_sicn < criteria.minimum_gmsh_sicn:
        warnings.append("minimum_sicn_below_threshold")
    passed = (
        (not criteria.reject_isolated_nodes or isolated == 0) and
        (not criteria.reject_duplicate_elements or duplicates == 0) and
        (not criteria.reject_degenerate_elements or degenerate == 0) and
        (not criteria.reject_nonmanifold_faces or nonmanifold == 0) and
        minimum_sicn >= criteria.minimum_gmsh_sicn
    )
    return MeshValidationReport(passed, len(nodes), len(elements), isolated,
        duplicates, degenerate, boundary, nonmanifold, minimum_sicn, tuple(warnings))
