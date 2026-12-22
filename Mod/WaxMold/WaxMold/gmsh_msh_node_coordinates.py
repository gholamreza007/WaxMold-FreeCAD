"""Read node coordinates from ASCII Gmsh MSH 2.x and 4.x artifacts."""
import os
from .gmsh_msh_reader import _read_format, _sections, _required

_LENGTH_TO_M = {"m":1.0,"cm":1e-2,"mm":1e-3,"um":1e-6,"in":0.0254}

class GmshMshNodeCoordinateReader:
    def __init__(self, coordinate_unit):
        if coordinate_unit not in _LENGTH_TO_M:
            raise ValueError("Unsupported explicit coordinate unit.")
        self.coordinate_unit = coordinate_unit
        self.scale = _LENGTH_TO_M[coordinate_unit]

    def __call__(self, path):
        path = os.path.abspath(os.fspath(path))
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        with open(path, "r", encoding="ascii") as stream:
            sections = _sections(stream.read().splitlines())
        version = _read_format(sections)
        nodes = self._read_v2(sections) if version == 2 else self._read_v4(sections)
        return {tag: tuple(value * self.scale for value in xyz)
                for tag, xyz in nodes.items()}

    @staticmethod
    def _read_v2(sections):
        rows = _required(sections, "Nodes")
        if not rows:
            raise ValueError("Empty MSH Nodes section.")
        count = int(rows[0].strip())
        if count < 1 or len(rows) != count + 1:
            raise ValueError("MSH 2.x node count does not match section contents.")
        result = {}
        for row in rows[1:]:
            fields = row.split()
            if len(fields) != 4:
                raise ValueError("Malformed MSH 2.x node record.")
            tag = int(fields[0])
            xyz = tuple(float(value) for value in fields[1:])
            if tag <= 0 or tag in result or any(not __import__("math").isfinite(v) for v in xyz):
                raise ValueError("Invalid or duplicate MSH node.")
            result[tag] = xyz
        return result

    @staticmethod
    def _read_v4(sections):
        tokens = " ".join(_required(sections, "Nodes")).split()
        if len(tokens) < 4:
            raise ValueError("Malformed MSH 4.x Nodes header.")
        blocks, total = int(tokens[0]), int(tokens[1])
        cursor, parsed, result = 4, 0, {}
        if blocks < 1 or total < 1:
            raise ValueError("Invalid MSH 4.x node counts.")
        for _ in range(blocks):
            if cursor + 4 > len(tokens):
                raise ValueError("Truncated MSH 4.x node block.")
            dim, entity, parametric, count = map(int, tokens[cursor:cursor+4])
            cursor += 4
            if dim not in (0,1,2,3) or entity <= 0 or parametric not in (0,1) or count < 1:
                raise ValueError("Invalid MSH 4.x node block metadata.")
            if cursor + count > len(tokens):
                raise ValueError("Truncated MSH 4.x node tags.")
            tags = [int(v) for v in tokens[cursor:cursor+count]]
            cursor += count
            width = 3 + (dim if parametric else 0)
            required = count * width
            if cursor + required > len(tokens):
                raise ValueError("Truncated MSH 4.x node coordinates.")
            for index, tag in enumerate(tags):
                if tag <= 0 or tag in result:
                    raise ValueError("Invalid or duplicate MSH node tag.")
                offset = cursor + index * width
                xyz = tuple(float(v) for v in tokens[offset:offset+3])
                import math
                if any(not math.isfinite(v) for v in xyz):
                    raise ValueError("Non-finite MSH node coordinate.")
                result[tag] = xyz
            cursor += required
            parsed += count
        if cursor != len(tokens) or parsed != total or len(result) != total:
            raise ValueError("MSH 4.x node block counts do not match Nodes section.")
        return result