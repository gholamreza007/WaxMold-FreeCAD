"""Independent whole-mesh audit comparing source and repaired tetra meshes.

The audit distinguishes pre-existing defects from defects in newly inserted
elements and verifies that retained source elements and global boundary
topology were not changed by a local internal repair.
"""
from collections import Counter
from dataclasses import dataclass
import math

_FACES = ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))


@dataclass(frozen=True)
class MeshSideAudit:
    element_count: int
    node_count: int
    inverted_element_tags: tuple
    degenerate_element_tags: tuple
    aspect_ratio_exceedance_tags: tuple
    duplicate_element_groups: tuple
    nonmanifold_faces: tuple
    boundary_face_count: int
    isolated_node_tags: tuple

    def to_dict(self):
        return {
            "element_count": self.element_count, "node_count": self.node_count,
            "inverted_element_tags": list(self.inverted_element_tags),
            "degenerate_element_tags": list(self.degenerate_element_tags),
            "aspect_ratio_exceedance_tags": list(self.aspect_ratio_exceedance_tags),
            "duplicate_element_groups": [list(x) for x in self.duplicate_element_groups],
            "nonmanifold_faces": [list(x) for x in self.nonmanifold_faces],
            "boundary_face_count": self.boundary_face_count,
            "isolated_node_tags": list(self.isolated_node_tags),
        }


@dataclass(frozen=True)
class WholeMeshRepairAudit:
    passed: bool
    source: MeshSideAudit
    merged: MeshSideAudit
    replaced_source_element_count: int
    inserted_element_count: int
    retained_element_count: int
    retained_elements_unchanged: bool
    global_boundary_unchanged: bool
    introduced_inverted_element_tags: tuple
    introduced_degenerate_element_tags: tuple
    introduced_aspect_ratio_exceedance_tags: tuple
    introduced_nonmanifold_faces: tuple
    introduced_duplicate_element_groups: tuple
    introduced_isolated_node_tags: tuple
    coordinate_unit: str
    minimum_volume_threshold: float
    maximum_aspect_ratio_threshold: object
    warnings: tuple

    def to_dict(self):
        return {
            "passed": self.passed, "source": self.source.to_dict(),
            "merged": self.merged.to_dict(),
            "replaced_source_element_count": self.replaced_source_element_count,
            "inserted_element_count": self.inserted_element_count,
            "retained_element_count": self.retained_element_count,
            "retained_elements_unchanged": self.retained_elements_unchanged,
            "global_boundary_unchanged": self.global_boundary_unchanged,
            "introduced_inverted_element_tags": list(self.introduced_inverted_element_tags),
            "introduced_degenerate_element_tags": list(self.introduced_degenerate_element_tags),
            "introduced_aspect_ratio_exceedance_tags": list(self.introduced_aspect_ratio_exceedance_tags),
            "introduced_nonmanifold_faces": [list(x) for x in self.introduced_nonmanifold_faces],
            "introduced_duplicate_element_groups": [list(x) for x in self.introduced_duplicate_element_groups],
            "introduced_isolated_node_tags": list(self.introduced_isolated_node_tags),
            "coordinate_unit": self.coordinate_unit,
            "minimum_volume_threshold": self.minimum_volume_threshold,
            "maximum_aspect_ratio_threshold": self.maximum_aspect_ratio_threshold,
            "warnings": list(self.warnings),
        }


def _normalize(nodes, elements, label):
    normalized_nodes = {int(tag): tuple(float(v) for v in xyz)
                        for tag, xyz in nodes.items()}
    if not normalized_nodes or any(tag <= 0 or len(xyz) != 3 or
                                   not all(math.isfinite(v) for v in xyz)
                                   for tag, xyz in normalized_nodes.items()):
        raise ValueError(label + " has invalid or empty node coordinates.")
    normalized_elements = {}
    for raw_tag, raw_cell in elements.items():
        tag = int(raw_tag)
        cell = tuple(int(v) for v in raw_cell)
        if tag <= 0 or len(cell) not in (4, 10) or len(set(cell[:4])) != 4:
            raise ValueError(label + " contains invalid tetrahedral connectivity.")
        if any(node not in normalized_nodes for node in cell):
            raise ValueError(label + " tetrahedron references an absent node.")
        if tag in normalized_elements:
            raise ValueError(label + " contains duplicate element tags.")
        normalized_elements[tag] = cell
    if not normalized_elements:
        raise ValueError(label + " contains no tetrahedra.")
    return normalized_nodes, normalized_elements


def _face_manifest(elements):
    incidence = {}
    for tag, cell in elements.items():
        for face_indices in _FACES:
            face = tuple(cell[i] for i in face_indices)
            incidence.setdefault(tuple(sorted(face)), []).append(tag)
    nonmanifold = tuple(sorted(face for face, owners in incidence.items()
                               if len(owners) > 2))
    boundary = frozenset(face for face, owners in incidence.items()
                         if len(owners) == 1)
    duplicates = tuple(sorted(
        tuple(sorted(cell[:4])) for cell, count in
        Counter(tuple(sorted(c[:4])) for c in elements.values()).items() if count > 1))
    return boundary, nonmanifold, duplicates


def _geometry(nodes, elements, minimum_volume, maximum_aspect_ratio):
    inverted, degenerate, bad_aspect = [], [], []
    used = set()
    for tag, cell in elements.items():
        used.update(cell)
        if len(cell) != 4:
            raise NotImplementedError(
                "Whole-mesh geometric audit currently requires linear tetrahedra.")
        a, b, c, d = (nodes[node] for node in cell)
        ab = tuple(b[i] - a[i] for i in range(3))
        ac = tuple(c[i] - a[i] for i in range(3))
        ad = tuple(d[i] - a[i] for i in range(3))
        cross = (ac[1]*ad[2]-ac[2]*ad[1],
                 ac[2]*ad[0]-ac[0]*ad[2],
                 ac[0]*ad[1]-ac[1]*ad[0])
        signed_volume = sum(ab[i]*cross[i] for i in range(3)) / 6.0
        volume = abs(signed_volume)
        if signed_volume < 0:
            inverted.append(tag)
        if volume <= minimum_volume:
            degenerate.append(tag)
        vertices = (a, b, c, d)
        edge_lengths = [math.dist(vertices[i], vertices[j])
                        for i in range(4) for j in range(i + 1, 4)]
        areas = []
        for opposite in range(4):
            face = [vertices[i] for i in range(4) if i != opposite]
            u = tuple(face[1][k]-face[0][k] for k in range(3))
            v = tuple(face[2][k]-face[0][k] for k in range(3))
            cp = (u[1]*v[2]-u[2]*v[1],
                  u[2]*v[0]-u[0]*v[2],
                  u[0]*v[1]-u[1]*v[0])
            areas.append(0.5 * math.sqrt(sum(x*x for x in cp)))
        altitudes = [3.0*volume/area if area > 0 else 0.0 for area in areas]
        shortest = min(altitudes)
        ratio = max(edge_lengths)/shortest if shortest > 0 else math.inf
        if maximum_aspect_ratio is not None and ratio > maximum_aspect_ratio:
            bad_aspect.append(tag)
    boundary, nonmanifold, duplicates = _face_manifest(elements)
    return MeshSideAudit(
        len(elements), len(nodes), tuple(sorted(inverted)),
        tuple(sorted(degenerate)), tuple(sorted(bad_aspect)), duplicates,
        nonmanifold, len(boundary), tuple(sorted(set(nodes)-used)))


def audit_whole_mesh_repair(source_nodes, source_elements, merged_nodes,
                            merged_elements, replaced_source_element_tags,
                            inserted_element_tags, coordinate_unit="mm",
                            coordinate_tolerance=1e-9, minimum_volume=0.0,
                            maximum_aspect_ratio=None):
    """Compare pre/post mesh geometry, topology and retained source cells."""
    if coordinate_unit not in ("m", "cm", "mm", "um", "in"):
        raise ValueError("Unsupported coordinate length unit.")
    tolerance = float(coordinate_tolerance)
    minimum = float(minimum_volume)
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("coordinate_tolerance must be finite and non-negative.")
    if not math.isfinite(minimum) or minimum < 0:
        raise ValueError("minimum_volume must be finite and non-negative.")
    if maximum_aspect_ratio is not None:
        maximum_aspect_ratio = float(maximum_aspect_ratio)
        if not math.isfinite(maximum_aspect_ratio) or maximum_aspect_ratio <= 0:
            raise ValueError("maximum_aspect_ratio must be finite and positive.")
    sn, se = _normalize(source_nodes, source_elements, "Source mesh")
    mn, me = _normalize(merged_nodes, merged_elements, "Merged mesh")
    replaced = {int(v) for v in replaced_source_element_tags}
    inserted = {int(v) for v in inserted_element_tags}
    if not replaced or not inserted or any(v <= 0 for v in replaced | inserted):
        raise ValueError("Replaced and inserted element tag sets must be non-empty and positive.")
    if not replaced.issubset(se) or not inserted.issubset(me):
        raise ValueError("Repair element tags are missing from source or merged mesh.")
    retained = set(se) - replaced
    if retained.intersection(inserted) or replaced.intersection(me):
        raise ValueError("Source/replacement element tag sets are inconsistent.")
    retained_unchanged = all(
        me.get(tag) == se[tag] for tag in retained)
    if not retained_unchanged:
        raise ValueError("A retained source tetrahedron connectivity changed.")
    retained_node_tags = {
        node for element_tag in retained for node in se[element_tag]
    }
    for tag in retained_node_tags:
        if tag not in mn or math.dist(sn[tag], mn[tag]) > tolerance:
            raise ValueError("A retained source node coordinate changed: {}".format(tag))
    if not retained.issubset(me):
        raise ValueError("One or more retained source tetrahedra are absent.")
    source_audit = _geometry(sn, se, minimum, maximum_aspect_ratio)
    merged_audit = _geometry(mn, me, minimum, maximum_aspect_ratio)
    source_boundary, _, _ = _face_manifest(se)
    merged_boundary, merged_nonmanifold, _ = _face_manifest(me)
    boundary_unchanged = source_boundary == merged_boundary
    introduced_inverted = tuple(sorted(set(merged_audit.inverted_element_tags) -
                                        set(source_audit.inverted_element_tags)))
    introduced_degenerate = tuple(sorted(set(merged_audit.degenerate_element_tags) -
                                          set(source_audit.degenerate_element_tags)))
    introduced_aspect = tuple(sorted(set(merged_audit.aspect_ratio_exceedance_tags) -
                                       set(source_audit.aspect_ratio_exceedance_tags)))
    _, source_nonmanifold, _ = _face_manifest(se)
    introduced_nonmanifold = tuple(sorted(set(merged_nonmanifold) -
                                            set(source_nonmanifold)))
    introduced_duplicates = tuple(sorted(
        set(merged_audit.duplicate_element_groups) -
        set(source_audit.duplicate_element_groups)))
    introduced_isolated = tuple(sorted(
        set(merged_audit.isolated_node_tags) -
        set(source_audit.isolated_node_tags)))
    warnings = []
    if source_audit.inverted_element_tags:
        warnings.append("pre_existing_inverted_elements")
    if source_audit.degenerate_element_tags:
        warnings.append("pre_existing_degenerate_elements")
    if source_audit.aspect_ratio_exceedance_tags:
        warnings.append("pre_existing_aspect_ratio_exceedances")
    if not boundary_unchanged:
        warnings.append("global_boundary_changed")
    if introduced_inverted:
        warnings.append("introduced_inverted_elements")
    if introduced_degenerate:
        warnings.append("introduced_degenerate_elements")
    if introduced_aspect:
        warnings.append("introduced_aspect_ratio_exceedances")
    if introduced_nonmanifold:
        warnings.append("introduced_nonmanifold_faces")
    if introduced_duplicates:
        warnings.append("introduced_duplicate_elements")
    if introduced_isolated:
        warnings.append("introduced_isolated_nodes")
    passed = (boundary_unchanged and not introduced_inverted and
              not introduced_degenerate and not introduced_aspect and
              not introduced_nonmanifold and not introduced_duplicates and
              not introduced_isolated)
    return WholeMeshRepairAudit(
        passed, source_audit, merged_audit, len(replaced), len(inserted),
        len(retained), retained_unchanged, boundary_unchanged,
        introduced_inverted, introduced_degenerate, introduced_aspect,
        introduced_nonmanifold, introduced_duplicates, introduced_isolated,
        coordinate_unit, minimum,
        maximum_aspect_ratio, tuple(warnings))

