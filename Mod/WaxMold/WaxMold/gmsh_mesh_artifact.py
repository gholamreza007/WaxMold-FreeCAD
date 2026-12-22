"""Rich ASCII MSH reader and deterministic tetrahedral artifact writer.

Unlike the connectivity-only reader, this module retains node coordinates so
mesh stitching can verify shared boundary coordinates and remap interior tags.
"""
from dataclasses import dataclass
import math
import os


@dataclass(frozen=True)
class TetraMeshArtifact:
    version: str
    nodes: dict
    elements: dict

    @property
    def node_count(self):
        return len(self.nodes)

    @property
    def element_count(self):
        return len(self.elements)


def read_tetra_mesh(path):
    path = os.path.abspath(os.fspath(path))
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    with open(path, "r", encoding="ascii") as stream:
        lines = stream.read().splitlines()
    sections = {}
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("$") and not line.startswith("$End"):
            name = line[1:]
            end_marker = "$End" + name
            j = i + 1
            while j < len(lines) and lines[j].strip() != end_marker:
                j += 1
            if j == len(lines) or name in sections:
                raise ValueError("Malformed or duplicate MSH section: " + name)
            sections[name] = lines[i + 1:j]
            i = j
        i += 1
    try:
        fmt = sections["MeshFormat"]
        fields = fmt[0].split()
        version, binary, data_size = fields[0], int(fields[1]), int(fields[2])
    except (KeyError, IndexError, ValueError):
        raise ValueError("Missing or malformed MSH MeshFormat section.")
    if binary != 0 or data_size != 8 or not (version.startswith("2.") or version.startswith("4.")):
        raise NotImplementedError("Only ASCII MSH 2.x and 4.x with 8-byte floats are supported.")

    nodes = {}
    if version.startswith("2."):
        rows = sections.get("Nodes")
        if not rows or int(rows[0]) != len(rows) - 1:
            raise ValueError("Malformed MSH 2.x node count.")
        for row in rows[1:]:
            values = row.split()
            if len(values) != 4:
                raise ValueError("Malformed MSH 2.x node.")
            tag = int(values[0])
            xyz = tuple(float(v) for v in values[1:])
            if tag <= 0 or tag in nodes or not all(math.isfinite(v) for v in xyz):
                raise ValueError("Invalid MSH node.")
            nodes[tag] = xyz
        rows = sections.get("Elements")
        if not rows or int(rows[0]) != len(rows) - 1:
            raise ValueError("Malformed MSH 2.x element count.")
        elements = {}
        for row in rows[1:]:
            values = row.split()
            if len(values) < 3:
                raise ValueError("Malformed MSH element.")
            tag, kind, ntags = map(int, values[:3])
            if kind not in (4, 11):
                if kind in (29, 30, 31):
                    raise NotImplementedError("Higher-order tetrahedra are not supported.")
                continue
            cell = tuple(int(v) for v in values[3 + ntags:])
            if len(cell) != (4 if kind == 4 else 10):
                raise ValueError("Invalid tetrahedron connectivity.")
            if tag <= 0 or tag in elements or any(n not in nodes for n in cell):
                raise ValueError("Invalid tetrahedron element or node reference.")
            elements[tag] = cell
    else:
        tokens = " ".join(sections.get("Nodes", [])).split()
        if len(tokens) < 4:
            raise ValueError("Malformed MSH 4.x Nodes header.")
        blocks, total_nodes = int(tokens[0]), int(tokens[1])
        cursor = 4
        for _ in range(blocks):
            dim, entity, parametric, count = map(int, tokens[cursor:cursor + 4])
            cursor += 4
            tags = [int(v) for v in tokens[cursor:cursor + count]]
            cursor += count
            width = 3 + (dim if parametric else 0)
            for tag in tags:
                xyz = tuple(float(v) for v in tokens[cursor:cursor + 3])
                cursor += width
                if tag <= 0 or tag in nodes or not all(math.isfinite(v) for v in xyz):
                    raise ValueError("Invalid MSH 4.x node.")
                nodes[tag] = xyz
        if len(nodes) != total_nodes or cursor != len(tokens):
            raise ValueError("MSH 4.x node counts do not match.")
        rows = sections.get("Elements", [])
        if not rows:
            raise ValueError("Missing MSH 4.x Elements.")
        header = rows[0].split()
        blocks, total_elements = int(header[0]), int(header[1])
        cursor = 0
        elements = {}
        parsed_elements = 0
        for _ in range(blocks):
            dim, entity, kind, count = map(int, rows[cursor].split())
            cursor += 1
            for _ in range(count):
                values = [int(v) for v in rows[cursor].split()]
                cursor += 1
                if dim == 3 and kind in (4, 11):
                    tag, cell = values[0], tuple(values[1:])
                    if len(cell) != (4 if kind == 4 else 10):
                        raise ValueError("Invalid MSH 4.x tetrahedron.")
                    if tag <= 0 or tag in elements or any(n not in nodes for n in cell):
                        raise ValueError("Invalid MSH 4.x tetrahedron references.")
                    elements[tag] = cell
                elif dim == 3 and kind in (29, 30, 31):
                    raise NotImplementedError("Higher-order tetrahedra are not supported.")
                parsed_elements += 1
        if cursor != len(rows) or parsed_elements != total_elements:
            raise ValueError("Malformed MSH 4.x element blocks.")
    if not elements:
        raise ValueError("MSH artifact contains no supported tetrahedra.")
    return TetraMeshArtifact(version, nodes, elements)


def write_tetra_mesh(path, nodes, elements):
    """Write deterministic ASCII MSH 2.2; caller owns atomic replacement."""
    if not nodes or not elements:
        raise ValueError("Cannot write an empty tetrahedral mesh.")
    node_ids = set(nodes)
    lines = [
        "$MeshFormat", "2.2 0 8", "$EndMeshFormat",
        "$Nodes", str(len(nodes)),
    ]
    for tag in sorted(nodes):
        xyz = tuple(float(v) for v in nodes[tag])
        if len(xyz) != 3 or not all(math.isfinite(v) for v in xyz):
            raise ValueError("Invalid node coordinates.")
        lines.append("{} {:.17g} {:.17g} {:.17g}".format(tag, *xyz))
    lines.extend(["$EndNodes", "$Elements", str(len(elements))])
    for tag in sorted(elements):
        cell = tuple(int(v) for v in elements[tag])
        if len(cell) not in (4, 10) or any(v not in node_ids for v in cell):
            raise ValueError("Invalid tetrahedron connectivity for output.")
        kind = 4 if len(cell) == 4 else 11
        lines.append("{} {} 0 {}".format(tag, kind, " ".join(map(str, cell))))
    lines.extend(["$EndElements", ""])
    with open(path, "x", encoding="ascii", newline="\n") as stream:
        stream.write("\n".join(lines))
