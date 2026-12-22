"""Element-level defect localization for tetrahedral meshes.

This module is solver-neutral. It maps numerical quality findings back to
stable element tags and geometric locations so a GUI adapter can highlight
specific cells without changing the source mesh.
"""
from dataclasses import dataclass
from itertools import combinations
from math import isfinite, sqrt


@dataclass(frozen=True)
class MeshElementDefect:
    element_tag: int
    reasons: tuple
    centroid: tuple
    bounds_min: tuple
    bounds_max: tuple
    signed_volume: float
    aspect_ratio: float
    gmsh_sicn: float

    def to_dict(self):
        return {
            "element_tag": self.element_tag,
            "reasons": list(self.reasons),
            "centroid": list(self.centroid),
            "bounds_min": list(self.bounds_min),
            "bounds_max": list(self.bounds_max),
            "signed_volume": self.signed_volume,
            "aspect_ratio": self.aspect_ratio,
            "gmsh_sicn": self.gmsh_sicn,
        }


@dataclass(frozen=True)
class MeshDefectReport:
    element_count: int
    defective_element_count: int
    defects: tuple
    criteria: dict

    @property
    def passed(self):
        return not self.defects

    def to_dict(self):
        return {
            "element_count": self.element_count,
            "defective_element_count": self.defective_element_count,
            "passed": self.passed,
            "criteria": dict(self.criteria),
            "defects": [item.to_dict() for item in self.defects],
        }


def _tetra_metrics(points):
    a, b, c, d = points
    ab = tuple(b[i] - a[i] for i in range(3))
    ac = tuple(c[i] - a[i] for i in range(3))
    ad = tuple(d[i] - a[i] for i in range(3))
    cross = (ac[1]*ad[2]-ac[2]*ad[1],
             ac[2]*ad[0]-ac[0]*ad[2],
             ac[0]*ad[1]-ac[1]*ad[0])
    signed_volume = sum(ab[i] * cross[i] for i in range(3)) / 6.0
    edges = []
    for i, j in combinations(range(4), 2):
        delta = tuple(points[i][k] - points[j][k] for k in range(3))
        edges.append(sqrt(sum(v*v for v in delta)))
    face_areas = []
    for opposite in range(4):
        face = [points[i] for i in range(4) if i != opposite]
        u = tuple(face[1][k]-face[0][k] for k in range(3))
        v = tuple(face[2][k]-face[0][k] for k in range(3))
        cp = (u[1]*v[2]-u[2]*v[1],
              u[2]*v[0]-u[0]*v[2],
              u[0]*v[1]-u[1]*v[0])
        face_areas.append(0.5 * sqrt(sum(x*x for x in cp)))
    volume = abs(signed_volume)
    altitudes = [3.0 * volume / area if area > 0 else 0.0
                 for area in face_areas]
    shortest_altitude = min(altitudes)
    aspect = max(edges) / shortest_altitude if shortest_altitude > 0 else float("inf")
    return signed_volume, aspect


def localize_tetrahedral_defects(node_coordinates, element_tags,
                                  element_connectivity, gmsh_sicn_values,
                                  minimum_sicn, minimum_volume=0.0,
                                  maximum_aspect_ratio=None):
    """Return element-tagged defects and world-coordinate bounds.

    All coordinates and minimum_volume must use the same length unit.
    Thresholds are mandatory/explicit except the zero-volume mathematical
    degeneracy check. Connectivity may contain 4-node or 10-node tetrahedra;
    the first four nodes define the corner geometry.
    """
    if not isfinite(float(minimum_sicn)) or not -1 <= minimum_sicn <= 1:
        raise ValueError("minimum_sicn must be finite and in [-1, 1].")
    minimum_volume = float(minimum_volume)
    if not isfinite(minimum_volume) or minimum_volume < 0:
        raise ValueError("minimum_volume must be finite and non-negative.")
    if maximum_aspect_ratio is not None:
        maximum_aspect_ratio = float(maximum_aspect_ratio)
        if not isfinite(maximum_aspect_ratio) or maximum_aspect_ratio <= 0:
            raise ValueError("maximum_aspect_ratio must be finite and positive.")

    tags = [int(tag) for tag in element_tags]
    cells = [tuple(int(n) for n in cell) for cell in element_connectivity]
    sicn = [float(value) for value in gmsh_sicn_values]
    if not tags or len(tags) != len(cells) or len(tags) != len(sicn):
        raise ValueError("Element tags, connectivity and SICN arrays must be non-empty and equal length.")
    if len(set(tags)) != len(tags) or any(tag <= 0 for tag in tags):
        raise ValueError("Element tags must be unique positive integers.")
    if any(not isfinite(value) or value < -1 or value > 1 for value in sicn):
        raise ValueError("Gmsh SICN values must be finite and in [-1, 1].")

    points_by_tag = {
        int(tag): tuple(float(v) for v in xyz)
        for tag, xyz in node_coordinates.items()
    }
    if any(len(xyz) != 3 or any(not isfinite(v) for v in xyz)
           for xyz in points_by_tag.values()):
        raise ValueError("Node coordinates must contain three finite values.")

    defects = []
    for element_tag, cell, quality in zip(tags, cells, sicn):
        if len(cell) not in (4, 10):
            raise ValueError("Only linear or quadratic tetrahedral connectivity is supported.")
        corners = cell[:4]
        reasons = []
        if len(set(corners)) != 4:
            reasons.append("repeated_corner_node")
        if any(node not in points_by_tag for node in cell):
            raise ValueError("Element references a node without coordinates.")
        points = [points_by_tag[node] for node in corners]
        signed_volume, aspect = _tetra_metrics(points)
        volume = abs(signed_volume)
        if signed_volume < 0:
            reasons.append("inverted_orientation")
        if volume <= minimum_volume:
            reasons.append("degenerate_or_below_minimum_volume")
        if maximum_aspect_ratio is not None and aspect > maximum_aspect_ratio:
            reasons.append("aspect_ratio_exceeded")
        if quality < minimum_sicn:
            reasons.append("gmsh_sicn_below_threshold")
        if reasons:
            centroid = tuple(sum(p[i] for p in points) / 4.0 for i in range(3))
            lower = tuple(min(p[i] for p in points) for i in range(3))
            upper = tuple(max(p[i] for p in points) for i in range(3))
            defects.append(MeshElementDefect(
                element_tag, tuple(reasons), centroid, lower, upper,
                signed_volume, aspect, quality,
            ))

    criteria = {
        "minimum_sicn": float(minimum_sicn),
        "minimum_volume": minimum_volume,
        "maximum_aspect_ratio": maximum_aspect_ratio,
        "coordinate_unit": "caller_defined",
    }
    return MeshDefectReport(len(tags), len(defects), tuple(defects), criteria)
