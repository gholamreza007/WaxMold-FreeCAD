"""Read tetrahedron-to-physical-region metadata from ASCII Gmsh MSH 2.x/4.x."""
import os
import shlex

from .gmsh_msh_reader import _read_format, _sections, _required, _TETRA_NODE_COUNTS


def _physical_names(sections):
    rows = sections.get("PhysicalNames", [])
    if not rows:
        return {}
    count = int(rows[0].strip())
    if count < 0 or len(rows) != count + 1:
        raise ValueError("Malformed MSH PhysicalNames section.")
    result = {}
    for row in rows[1:]:
        fields = shlex.split(row)
        if len(fields) != 3:
            raise ValueError("Malformed MSH physical-name record.")
        dim, tag = int(fields[0]), int(fields[1])
        name = fields[2]
        if dim not in (0, 1, 2, 3) or tag <= 0 or not name:
            raise ValueError("Invalid MSH physical-name record.")
        key = (dim, tag)
        if key in result or name in result.values():
            raise ValueError("Duplicate MSH physical tag or name.")
        result[key] = name
    return result


def _v4_entity_physical_tags(sections):
    rows = _required(sections, "Entities")
    if not rows:
        raise ValueError("Empty MSH Entities section.")
    counts = [int(value) for value in rows[0].split()]
    if len(counts) != 4 or any(value < 0 for value in counts):
        raise ValueError("Malformed MSH Entities header.")
    cursor = 1
    result = {}
    for dim, count in enumerate(counts):
        for _ in range(count):
            if cursor >= len(rows):
                raise ValueError("Truncated MSH Entities section.")
            fields = rows[cursor].split()
            cursor += 1
            base = 4 if dim == 0 else 7
            if len(fields) < base + 1:
                raise ValueError("Malformed MSH entity record.")
            tag = int(fields[0])
            physical_count_index = base
            physical_count = int(fields[physical_count_index])
            if tag <= 0 or physical_count < 0 or len(fields) < base + 1 + physical_count:
                raise ValueError("Invalid MSH entity physical-tag list.")
            physical_end = base + 1 + physical_count
            if dim == 0:
                if len(fields) != physical_end:
                    raise ValueError("Malformed MSH point entity record.")
            else:
                if len(fields) <= physical_end:
                    raise ValueError("Missing MSH entity bounding-tag count.")
                bounding_count = int(fields[physical_end])
                if bounding_count < 0 or len(fields) != physical_end + 1 + bounding_count:
                    raise ValueError("Malformed MSH entity bounding-tag list.")
            physical_tags = tuple(int(value) for value in fields[base + 1:physical_end])
            if any(value <= 0 for value in physical_tags):
                raise ValueError("Physical tags must be positive.")
            key = (dim, tag)
            if key in result:
                raise ValueError("Duplicate MSH entity.")
            result[key] = physical_tags
    if cursor != len(rows):
        raise ValueError("Unexpected trailing MSH Entities records.")
    return result


class GmshMshRegionReader:
    """Return exact physical and geometrical ownership for every supported tetrahedron.

    Result is keyed by tetrahedron element tag. Physical names are empty when a
    volume entity has no physical group; callers must decide whether that is valid.
    """
    def __call__(self, path):
        path = os.path.abspath(os.fspath(path))
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        with open(path, "r", encoding="ascii") as stream:
            sections = _sections(stream.read().splitlines())
        version = _read_format(sections)
        names = _physical_names(sections)
        result = {}
        if version == 2:
            rows = _required(sections, "Elements")
            if not rows:
                raise ValueError("Empty MSH Elements section.")
            count = int(rows[0].strip())
            if count < 1 or len(rows) != count + 1:
                raise ValueError("MSH 2.x element count does not match section contents.")
            for row in rows[1:]:
                fields = row.split()
                if len(fields) < 3:
                    raise ValueError("Malformed MSH 2.x element record.")
                element_tag, element_type, tag_count = map(int, fields[:3])
                expected = _TETRA_NODE_COUNTS.get(element_type)
                if expected is None:
                    if element_type in (29, 30, 31):
                        raise NotImplementedError("Higher-order tetrahedra are not supported.")
                    continue
                if tag_count < 0 or len(fields) != 3 + tag_count + expected:
                    raise ValueError("Malformed MSH 2.x tetrahedron record.")
                if tag_count < 2:
                    raise ValueError("MSH 2.x tetrahedron lacks physical/geometrical tags.")
                physical_tag, entity_tag = int(fields[3]), int(fields[4])
                if element_tag <= 0 or element_tag in result or entity_tag <= 0:
                    raise ValueError("Invalid or duplicate MSH tetrahedron metadata.")
                result[element_tag] = {
                    "dimension": 3, "entity_tag": entity_tag,
                    "physical_tags": (physical_tag,) if physical_tag > 0 else (),
                    "physical_names": (names[(3, physical_tag)],)
                        if (3, physical_tag) in names else (),
                }
        else:
            entities = _v4_entity_physical_tags(sections)
            rows = _required(sections, "Elements")
            if not rows:
                raise ValueError("Empty MSH 4.x Elements section.")
            header = rows[0].split()
            if len(header) != 4:
                raise ValueError("Malformed MSH 4.x Elements header.")
            block_count, total = int(header[0]), int(header[1])
            if block_count < 0 or total < 0:
                raise ValueError("Invalid MSH 4.x element counts.")
            cursor = 0
            parsed = 0
            body = rows[1:]
            for _ in range(block_count):
                if cursor >= len(body):
                    raise ValueError("Truncated MSH 4.x element block.")
                block = body[cursor].split()
                cursor += 1
                if len(block) != 4:
                    raise ValueError("Malformed MSH 4.x element block header.")
                dim, entity_tag, element_type, block_size = map(int, block)
                if block_size < 0:
                    raise ValueError("Invalid MSH 4.x element block size.")
                expected = _TETRA_NODE_COUNTS.get(element_type)
                if expected is None and element_type in (29, 30, 31):
                    raise NotImplementedError("Higher-order tetrahedra are not supported.")
                if expected is not None and dim == 3:
                    physical_tags = entities.get((3, entity_tag))
                    if physical_tags is None:
                        raise ValueError("Tetrahedron block references an unknown volume entity.")
                    for _ in range(block_size):
                        if cursor >= len(body):
                            raise ValueError("Truncated MSH 4.x tetrahedron block.")
                        fields = body[cursor].split()
                        cursor += 1
                        if len(fields) != expected + 1:
                            raise ValueError("Malformed MSH 4.x tetrahedron record.")
                        element_tag = int(fields[0])
                        if element_tag <= 0 or element_tag in result:
                            raise ValueError("Invalid or duplicate MSH tetrahedron tag.")
                        result[element_tag] = {
                            "dimension": 3, "entity_tag": entity_tag,
                            "physical_tags": physical_tags,
                            "physical_names": tuple(names[(3, tag)] for tag in physical_tags
                                                    if (3, tag) in names),
                        }
                else:
                    cursor += block_size
                parsed += block_size
            if cursor != len(body) or parsed != total:
                raise ValueError("MSH 4.x element block counts do not match section.")
        if not result:
            raise ValueError("MSH file contains no supported tetrahedral region metadata.")
        return result
