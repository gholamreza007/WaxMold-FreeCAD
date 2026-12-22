"""Conservative stitching of one replacement tetra region into a source mesh.

Only exact topological interface matches with coordinate agreement are accepted.
The source file is never modified. The merged artifact is written atomically.
"""
from dataclasses import dataclass
import hashlib
import math
import os
import tempfile

from .gmsh_mesh_artifact import read_tetra_mesh, write_tetra_mesh


@dataclass(frozen=True)
class MeshStitchReport:
    output_mesh_uri: str
    output_mesh_checksum_sha256: str
    source_element_count: int
    removed_element_count: int
    replacement_element_count: int
    merged_element_count: int
    merged_node_count: int
    interface_face_count: int
    remapped_replacement_node_count: int
    status: str
    warnings: tuple

    def to_dict(self):
        return {
            "output_mesh_uri": self.output_mesh_uri,
            "output_mesh_checksum_sha256": self.output_mesh_checksum_sha256,
            "source_element_count": self.source_element_count,
            "removed_element_count": self.removed_element_count,
            "replacement_element_count": self.replacement_element_count,
            "merged_element_count": self.merged_element_count,
            "merged_node_count": self.merged_node_count,
            "interface_face_count": self.interface_face_count,
            "remapped_replacement_node_count": self.remapped_replacement_node_count,
            "status": self.status,
            "warnings": list(self.warnings),
        }


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _face_incidence(elements):
    incidence = {}
    local_faces = ((0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3))
    for tag, raw in elements.items():
        cell = tuple(raw[:4])
        for indices in local_faces:
            face = tuple(cell[i] for i in indices)
            key = tuple(sorted(face))
            incidence.setdefault(key, []).append((tag, face))
    return incidence


def _require_tetra_only_source(path):
    """Prevent silent loss of physical groups and boundary element records."""
    with open(path, "r", encoding="ascii") as stream:
        lines = stream.read().splitlines()
    if "$PhysicalNames" in lines:
        index = lines.index("$PhysicalNames")
        if index + 1 < len(lines) and int(lines[index + 1].strip()) > 0:
            raise NotImplementedError(
                "Source MSH physical groups are not yet preserved by the stitch writer.")
    if "$Entities" in lines:
        entity_index = lines.index("$Entities") + 1
        entity_counts = [int(v) for v in lines[entity_index].split()]
        cursor = entity_index + 1
        for dim, entity_count in enumerate(entity_counts):
            for _ in range(entity_count):
                values = lines[cursor].split()
                cursor += 1
                physical_index = 4 if dim == 0 else 7
                if len(values) <= physical_index:
                    raise ValueError("Malformed MSH 4.x entity while checking physical groups.")
                if int(values[physical_index]) > 0:
                    raise NotImplementedError(
                        "Source MSH entity physical groups are not yet preserved by the stitch writer.")
    if "$Elements" not in lines:
        raise ValueError("Source MSH has no Elements section.")
    index = lines.index("$Elements") + 1
    header = lines[index].split()
    if len(header) == 1:
        count = int(header[0])
        for row in lines[index + 1:index + 1 + count]:
            values = row.split()
            if len(values) < 3 or int(values[1]) not in (4, 11):
                raise NotImplementedError(
                    "Source MSH lower-dimensional or non-tetrahedral elements are not yet preserved.")
    else:
        blocks = int(header[0])
        cursor = index + 1
        for _ in range(blocks):
            dim, entity, kind, count = map(int, lines[cursor].split())
            cursor += 1
            if dim != 3 or kind not in (4, 11):
                raise NotImplementedError(
                    "Source MSH lower-dimensional or non-tetrahedral elements are not yet preserved.")
            cursor += count
def stitch_replacement_region(source_mesh_uri, replacement_mesh_uri,
                              output_mesh_uri, affected_element_tags,
                              interface_faces, shell_triangles,
                              coordinate_tolerance=1e-9):
    """Replace source cells while preserving every declared interface face.

    interface_faces are internal faces shared with unaffected source cells.
    shell_triangles is the complete closed boundary of the repair region.
    Boundary node tags are preserved; replacement-only interior tags are
    remapped above the source range.
    """
    source_path = os.path.abspath(os.fspath(source_mesh_uri))
    replacement_path = os.path.abspath(os.fspath(replacement_mesh_uri))
    output_path = os.path.abspath(os.fspath(output_mesh_uri))
    if output_path in (source_path, replacement_path):
        raise ValueError("Merged output must be a distinct file from both inputs.")
    if os.path.exists(output_path):
        raise FileExistsError("Refusing to overwrite merged mesh: " + output_path)
    if not math.isfinite(float(coordinate_tolerance)) or coordinate_tolerance < 0:
        raise ValueError("coordinate_tolerance must be finite and non-negative.")
    tolerance = float(coordinate_tolerance)

    _require_tetra_only_source(source_path)
    source = read_tetra_mesh(source_path)
    replacement = read_tetra_mesh(replacement_path)
    affected = {int(tag) for tag in affected_element_tags}
    if not affected or any(tag <= 0 for tag in affected):
        raise ValueError("A non-empty set of positive affected element tags is required.")
    missing = affected - set(source.elements)
    if missing:
        raise ValueError("Affected element tags are absent from source mesh: " + repr(sorted(missing)))

    def normalize_faces(faces, label):
        result = set()
        for raw in faces:
            face = tuple(int(node) for node in raw)
            if len(face) != 3 or len(set(face)) != 3 or any(n <= 0 for n in face):
                raise ValueError(label + " must contain valid 3-node faces.")
            key = tuple(sorted(face))
            if key in result:
                raise ValueError(label + " contains duplicate faces.")
            result.add(key)
        return result

    interfaces = normalize_faces(interface_faces, "interface_faces")
    shell = normalize_faces(shell_triangles, "shell_triangles")
    if not interfaces or not interfaces.issubset(shell):
        raise ValueError("Every non-empty interface face must belong to the repair shell.")

    source_incidence = _face_incidence(source.elements)
    for face in interfaces:
        owners = source_incidence.get(face, [])
        affected_owners = [owner for owner in owners if owner[0] in affected]
        remaining_owners = [owner for owner in owners if owner[0] not in affected]
        if len(owners) != 2 or len(affected_owners) != 1 or len(remaining_owners) != 1:
            raise ValueError("Each interface must separate exactly one affected and one retained source tetrahedron.")

    shell_nodes = {node for face in shell for node in face}
    if not shell_nodes.issubset(source.nodes):
        raise ValueError("Repair shell references nodes absent from source mesh.")
    if not shell_nodes.issubset(replacement.nodes):
        raise ValueError("Replacement mesh is missing one or more shell nodes.")

    for tag in shell_nodes:
        a, b = source.nodes[tag], replacement.nodes[tag]
        deviation = math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))
        if deviation > tolerance:
            raise ValueError(
                "Replacement shell coordinate mismatch at node {} ({} > {}).".format(
                    tag, deviation, tolerance))

    source_kept = {
        tag: cell for tag, cell in source.elements.items() if tag not in affected
    }
    source_nodes_used = {n for cell in source_kept.values() for n in cell}
    merged_nodes = {
        tag: source.nodes[tag]
        for tag in (source_nodes_used | shell_nodes)
    }
    next_node = max(source.nodes) + 1
    node_map = {}
    remapped = 0
    for tag, xyz in replacement.nodes.items():
        if tag in shell_nodes:
            node_map[tag] = tag
        elif tag in source.nodes and source.nodes[tag] == xyz:
            node_map[tag] = tag
        else:
            while next_node in merged_nodes or next_node in source.nodes:
                next_node += 1
            node_map[tag] = next_node
            merged_nodes[next_node] = xyz
            next_node += 1
            remapped += 1

    merged_elements = dict(source_kept)
    next_element = max(source.elements) + 1
    for old_tag, cell in sorted(replacement.elements.items()):
        new_tag = old_tag
        if new_tag in merged_elements:
            new_tag = next_element
            next_element += 1
        mapped_cell = tuple(node_map[node] for node in cell)
        if len(set(mapped_cell[:4])) != 4:
            raise ValueError("Node remapping collapsed a replacement tetrahedron.")
        merged_elements[new_tag] = mapped_cell

    merged_incidence = _face_incidence(merged_elements)
    nonmanifold = [face for face, owners in merged_incidence.items() if len(owners) > 2]
    if nonmanifold:
        raise ValueError("Merged mesh contains nonmanifold faces.")
    for face in interfaces:
        if len(merged_incidence.get(face, [])) != 2:
            raise ValueError("Merged mesh interface is not shared by exactly two tetrahedra.")

    replacement_incidence = _face_incidence(replacement.elements)
    replacement_boundary = {
        face for face, owners in replacement_incidence.items() if len(owners) == 1
    }
    if replacement_boundary != shell:
        raise ValueError("Replacement mesh boundary does not exactly match the declared repair shell.")

    referenced_nodes = {node for cell in merged_elements.values() for node in cell}
    merged_nodes = {tag: xyz for tag, xyz in merged_nodes.items() if tag in referenced_nodes}
    output_directory = os.path.dirname(output_path)
    if not os.path.isdir(output_directory):
        raise FileNotFoundError(output_directory)
    fd, temporary_path = tempfile.mkstemp(
        prefix=".waxmold-merge-", suffix=".msh", dir=output_directory)
    os.close(fd)
    os.remove(temporary_path)
    try:
        write_tetra_mesh(temporary_path, merged_nodes, merged_elements)
        verified = read_tetra_mesh(temporary_path)
        if verified.node_count != len(merged_nodes) or verified.element_count != len(merged_elements):
            raise ValueError("Merged MSH artifact failed independent read-back counts.")
        verified_incidence = _face_incidence(verified.elements)
        if any(len(verified_incidence.get(face, [])) != 2 for face in interfaces):
            raise ValueError("Merged artifact lost a repair interface during serialization.")
        os.replace(temporary_path, output_path)
    except Exception:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)
        raise

    return MeshStitchReport(
        output_path, _sha256(output_path), len(source.elements), len(affected),
        len(replacement.elements), len(merged_elements), len(merged_nodes),
        len(interfaces), remapped, "stitched_unvalidated",
        (
            "Source mesh was read-only; merged output was written as a separate artifact.",
            "Interface topology and shared-node coordinates were checked.",
            "Replacement-only interior node tags were remapped.",
            "Global element quality, orientation, CAD deviation and physical equivalence remain unvalidated.",
        ),
    )
