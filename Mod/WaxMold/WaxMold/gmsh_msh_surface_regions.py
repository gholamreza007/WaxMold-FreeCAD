"""Read named linear triangular surface groups and node coordinates from ASCII MSH."""
import math
import os
import shlex

from .gmsh_msh_reader import _sections, _required, _read_format
from .gmsh_msh_regions import _physical_names, _v4_entity_physical_tags


_TRIANGLE_NODE_COUNTS = {2: 3}


class GmshMshSurfaceRegionReader:
    """Return surface triangles keyed by exact Physical Group name, plus node coordinates.

    Only linear 3-node triangles are accepted. Unsupported higher-order surface
    elements fail closed when they belong to a 2D entity.
    """
    def __call__(self, path):
        path = os.path.abspath(os.fspath(path))
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        with open(path, "r", encoding="ascii") as stream:
            sections = _sections(stream.read().splitlines())
        version = _read_format(sections)
        names = _physical_names(sections)
        coordinates = {}
        node_rows = _required(sections, "Nodes")
        if version == 2:
            if not node_rows:
                raise ValueError("Empty MSH Nodes section.")
            count = int(node_rows[0].strip())
            if count < 1 or len(node_rows) != count + 1:
                raise ValueError("MSH 2.x node count mismatch.")
            for row in node_rows[1:]:
                fields = row.split()
                if len(fields) != 4:
                    raise ValueError("Malformed MSH 2.x node.")
                tag = int(fields[0])
                xyz = tuple(float(v) for v in fields[1:])
                if tag <= 0 or tag in coordinates or not all(math.isfinite(v) for v in xyz):
                    raise ValueError("Invalid or duplicate MSH node.")
                coordinates[tag] = xyz
        else:
            tokens = " ".join(node_rows).split()
            if len(tokens) < 4:
                raise ValueError("Malformed MSH 4.x Nodes header.")
            block_count, total = int(tokens[0]), int(tokens[1])
            cursor = 4
            parsed = 0
            for _ in range(block_count):
                if cursor + 4 > len(tokens):
                    raise ValueError("Truncated MSH 4.x node block.")
                dim, _entity, parametric, block_size = map(int, tokens[cursor:cursor + 4])
                cursor += 4
                if dim not in (0, 1, 2, 3) or parametric not in (0, 1) or block_size < 0:
                    raise ValueError("Invalid MSH 4.x node block.")
                if cursor + block_size > len(tokens):
                    raise ValueError("Truncated MSH 4.x node tags.")
                tags = [int(v) for v in tokens[cursor:cursor + block_size]]
                cursor += block_size
                width = 3 + (dim if parametric else 0)
                required = block_size * width
                if cursor + required > len(tokens):
                    raise ValueError("Truncated MSH 4.x coordinates.")
                for i, tag in enumerate(tags):
                    xyz = tuple(float(v) for v in tokens[cursor + i * width:cursor + i * width + 3])
                    if tag <= 0 or tag in coordinates or not all(math.isfinite(v) for v in xyz):
                        raise ValueError("Invalid or duplicate MSH 4.x node.")
                    coordinates[tag] = xyz
                cursor += required
                parsed += block_size
            if cursor != len(tokens) or parsed != total or len(coordinates) != total:
                raise ValueError("MSH 4.x node counts mismatch.")

        groups = {}
        element_rows = _required(sections, "Elements")
        if version == 2:
            if not element_rows:
                raise ValueError("Empty MSH Elements section.")
            count = int(element_rows[0].strip())
            if len(element_rows) != count + 1:
                raise ValueError("MSH 2.x element count mismatch.")
            for row in element_rows[1:]:
                fields = row.split()
                if len(fields) < 3:
                    raise ValueError("Malformed MSH 2.x element.")
                tag, element_type, tag_count = map(int, fields[:3])
                if tag_count < 0 or len(fields) < 3 + tag_count:
                    raise ValueError("Malformed MSH element tags.")
                if element_type not in _TRIANGLE_NODE_COUNTS:
                    if element_type in (9, 20, 21, 22, 23, 24, 25):
                        raise NotImplementedError("Higher-order surface triangles are not supported.")
                    continue
                if tag_count < 2 or len(fields) != 3 + tag_count + 3:
                    raise ValueError("Malformed linear surface triangle.")
                physical, entity = int(fields[3]), int(fields[4])
                nodes = tuple(int(v) for v in fields[3 + tag_count:])
                if tag <= 0 or any(n not in coordinates for n in nodes):
                    raise ValueError("Invalid surface element or missing node.")
                name = names.get((2, physical))
                if name:
                    groups.setdefault(name, []).append({"element_tag": tag, "entity_tag": entity,
                                                        "physical_tag": physical, "nodes": nodes})
        else:
            entities = _v4_entity_physical_tags(sections)
            if not element_rows:
                raise ValueError("Empty MSH 4.x Elements section.")
            header = element_rows[0].split()
            if len(header) != 4:
                raise ValueError("Malformed MSH 4.x Elements header.")
            blocks, total = int(header[0]), int(header[1])
            rows, cursor, parsed = element_rows[1:], 0, 0
            for _ in range(blocks):
                if cursor >= len(rows):
                    raise ValueError("Truncated MSH 4.x element blocks.")
                dim, entity, etype, size = map(int, rows[cursor].split())
                cursor += 1
                if size < 0:
                    raise ValueError("Invalid MSH 4.x element block size.")
                if dim == 2 and etype in (9, 20, 21, 22, 23, 24, 25):
                    raise NotImplementedError("Higher-order surface triangles are not supported.")
                physical_tags = entities.get((dim, entity), ())
                group_names = [names[(2, p)] for p in physical_tags if (2, p) in names] if dim == 2 else []
                for _ in range(size):
                    if cursor >= len(rows):
                        raise ValueError("Truncated MSH 4.x element block.")
                    fields = rows[cursor].split()
                    cursor += 1
                    if dim == 2 and etype == 2:
                        if len(fields) != 4:
                            raise ValueError("Malformed MSH 4.x triangle.")
                        tag = int(fields[0])
                        nodes = tuple(int(v) for v in fields[1:])
                        if tag <= 0 or any(n not in coordinates for n in nodes):
                            raise ValueError("Invalid surface element or missing node.")
                        for name in group_names:
                            groups.setdefault(name, []).append({"element_tag": tag, "entity_tag": entity,
                                "physical_tags": tuple(physical_tags), "nodes": nodes})
                    parsed += 1
            if cursor != len(rows) or parsed != total:
                raise ValueError("MSH 4.x element counts mismatch.")
        if not groups:
            raise ValueError("MSH contains no named linear triangular surface groups.")
        return {"groups": groups, "coordinates": coordinates}
