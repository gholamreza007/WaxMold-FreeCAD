"""Strict ASCII Gmsh MSH connectivity reader for independent validation.

Supports MSH 2.2 and 4.1 ASCII files and linear/quadratic tetrahedra.
Other element types are ignored; unsupported tetrahedron orders are rejected.
Binary files are rejected rather than guessed or partially parsed.
"""
import math
import os


_TETRA_NODE_COUNTS = {4: 4, 11: 10}


def _sections(lines):
    result = {}
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if line.startswith("$") and not line.startswith("$End"):
            name = line[1:]
            end_marker = "$End" + name
            end = index + 1
            while end < len(lines) and lines[end].strip() != end_marker:
                end += 1
            if end >= len(lines):
                raise ValueError("Missing section terminator: " + end_marker)
            if name in result:
                raise ValueError("Duplicate MSH section: " + name)
            result[name] = lines[index + 1:end]
            index = end
        index += 1
    return result


def _required(sections, name):
    if name not in sections:
        raise ValueError("Required MSH section is missing: " + name)
    return sections[name]


def _read_format(sections):
    rows = _required(sections, "MeshFormat")
    if len(rows) != 1:
        raise ValueError("Malformed MSH MeshFormat section.")
    fields = rows[0].split()
    if len(fields) != 3:
        raise ValueError("Malformed MSH format declaration.")
    version = fields[0]
    file_type = int(fields[1])
    data_size = int(fields[2])
    if file_type != 0:
        raise NotImplementedError("Binary Gmsh MSH files are not supported by this reader.")
    if data_size != 8:
        raise ValueError("Unsupported MSH floating-point data size.")
    if version.startswith("2."):
        return 2
    if version.startswith("4."):
        return 4
    raise NotImplementedError("Only Gmsh MSH 2.x and 4.x are supported.")


def _read_v2(sections):
    node_rows = _required(sections, "Nodes")
    if not node_rows:
        raise ValueError("Empty MSH Nodes section.")
    count = int(node_rows[0].strip())
    if count < 1 or len(node_rows) != count + 1:
        raise ValueError("MSH 2.x node count does not match section contents.")
    nodes = set()
    for row in node_rows[1:]:
        fields = row.split()
        if len(fields) != 4:
            raise ValueError("Malformed MSH 2.x node record.")
        tag = int(fields[0])
        xyz = tuple(float(value) for value in fields[1:4])
        if tag <= 0 or tag in nodes or not all(math.isfinite(v) for v in xyz):
            raise ValueError("Invalid or duplicate MSH node record.")
        nodes.add(tag)

    element_rows = _required(sections, "Elements")
    if not element_rows:
        raise ValueError("Empty MSH Elements section.")
    element_count = int(element_rows[0].strip())
    if element_count < 1 or len(element_rows) != element_count + 1:
        raise ValueError("MSH 2.x element count does not match section contents.")
    connectivity = {}
    for row in element_rows[1:]:
        fields = row.split()
        if len(fields) < 3:
            raise ValueError("Malformed MSH 2.x element record.")
        element_tag, element_type, tag_count = map(int, fields[:3])
        if tag_count < 0 or len(fields) < 3 + tag_count:
            raise ValueError("Malformed MSH element tag list.")
        node_fields = fields[3 + tag_count:]
        expected = _TETRA_NODE_COUNTS.get(element_type)
        if expected is None:
            if element_type in (29, 30, 31):
                raise NotImplementedError("Higher-order tetrahedra are not supported.")
            continue
        if len(node_fields) != expected:
            raise ValueError("Tetrahedron node count does not match its Gmsh element type.")
        nodes_for_element = tuple(int(value) for value in node_fields)
        if element_tag <= 0 or element_tag in connectivity:
            raise ValueError("Invalid or duplicate tetrahedron element tag.")
        if any(node not in nodes for node in nodes_for_element):
            raise ValueError("Tetrahedron references a node absent from MSH Nodes.")
        connectivity[element_tag] = nodes_for_element
    if not connectivity:
        raise ValueError("MSH file contains no supported tetrahedral volume elements.")
    return connectivity


def _read_v4(sections):
    node_tokens = " ".join(_required(sections, "Nodes")).split()
    if len(node_tokens) < 4:
        raise ValueError("Malformed MSH 4.x Nodes header.")
    blocks, total_nodes = int(node_tokens[0]), int(node_tokens[1])
    cursor = 4
    nodes = set()
    parsed = 0
    for _ in range(blocks):
        if cursor + 4 > len(node_tokens):
            raise ValueError("Truncated MSH 4.x node block header.")
        entity_dim = int(node_tokens[cursor])
        cursor += 4  # entity tag, parametric flag included
        parametric = int(node_tokens[cursor - 1])
        block_count = int(node_tokens[cursor])
        cursor += 1
        if entity_dim < 0 or entity_dim > 3 or parametric not in (0, 1) or block_count < 0:
            raise ValueError("Invalid MSH 4.x node block metadata.")
        if cursor + block_count > len(node_tokens):
            raise ValueError("Truncated MSH 4.x node tag list.")
        tags = [int(value) for value in node_tokens[cursor:cursor + block_count]]
        cursor += block_count
        coordinate_width = 3 + (entity_dim if parametric else 0)
        required_values = block_count * coordinate_width
        if cursor + required_values > len(node_tokens):
            raise ValueError("Truncated MSH 4.x node coordinates.")
        for tag in tags:
            if tag <= 0 or tag in nodes:
                raise ValueError("Invalid or duplicate MSH node tag.")
            nodes.add(tag)
        for offset in range(0, required_values, coordinate_width):
            xyz = [float(value) for value in node_tokens[cursor + offset:cursor + offset + 3]]
            if not all(math.isfinite(value) for value in xyz):
                raise ValueError("Non-finite MSH node coordinate.")
        cursor += required_values
        parsed += block_count
    if cursor != len(node_tokens) or parsed != total_nodes or len(nodes) != total_nodes:
        raise ValueError("MSH 4.x node block counts do not match Nodes section.")

    element_tokens = _required(sections, "Elements")
    if len(element_tokens) < 1:
        raise ValueError("Malformed MSH 4.x Elements section.")
    header = element_tokens[0].split()
    if len(header) != 4:
        raise ValueError("Malformed MSH 4.x Elements header.")
    block_count, total_elements = int(header[0]), int(header[1])
    connectivity = {}
    parsed_elements = 0
    rows = element_tokens[1:]
    cursor = 0
    for _ in range(block_count):
        if cursor >= len(rows):
            raise ValueError("Truncated MSH 4.x element block.")
        block_header = rows[cursor].split()
        cursor += 1
        if len(block_header) != 4:
            raise ValueError("Malformed MSH 4.x element block header.")
        entity_dim, _entity_tag, element_type, block_size = map(int, block_header)
        if block_size < 0:
            raise ValueError("Invalid MSH 4.x element block size.")
        expected = _TETRA_NODE_COUNTS.get(element_type)
        if expected is None and element_type in (29, 30, 31):
            raise NotImplementedError("Higher-order tetrahedra are not supported.")
        for _element in range(block_size):
            if cursor >= len(rows):
                raise ValueError("Truncated MSH 4.x element records.")
            fields = rows[cursor].split()
            cursor += 1
            if expected is not None and entity_dim == 3:
                if len(fields) != expected + 1:
                    raise ValueError("Malformed MSH 4.x tetrahedron record.")
                tag = int(fields[0])
                cell = tuple(int(value) for value in fields[1:])
                if tag <= 0 or tag in connectivity:
                    raise ValueError("Invalid or duplicate tetrahedron element tag.")
                if any(node not in nodes for node in cell):
                    raise ValueError("Tetrahedron references a node absent from MSH Nodes.")
                connectivity[tag] = cell
            parsed_elements += 1
    if cursor != len(rows) or parsed_elements != total_elements:
        raise ValueError("MSH 4.x element block counts do not match Elements section.")
    if not connectivity:
        raise ValueError("MSH file contains no supported tetrahedral volume elements.")
    return connectivity


class GmshMshConnectivityReader:
    """Callable independent reader suitable for MeshRepairCoordinator."""

    def __call__(self, path):
        path = os.path.abspath(os.fspath(path))
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        with open(path, "r", encoding="ascii") as stream:
            lines = stream.read().splitlines()
        sections = _sections(lines)
        version = _read_format(sections)
        return _read_v2(sections) if version == 2 else _read_v4(sections)
