"""Coordinate-based geometric checks for tetrahedral volume meshes."""
from dataclasses import dataclass
from itertools import combinations
from math import sqrt, isfinite

@dataclass(frozen=True)
class TetrahedralGeometryReport:
    inverted_element_count: int
    degenerate_element_count: int
    minimum_volume: float
    maximum_volume: float
    maximum_edge_length: float
    minimum_edge_length: float
    maximum_aspect_ratio: float
    warnings: tuple

    def to_dict(self):
        return {
            "inverted_element_count": self.inverted_element_count,
            "degenerate_element_count": self.degenerate_element_count,
            "minimum_volume": self.minimum_volume,
            "maximum_volume": self.maximum_volume,
            "maximum_edge_length": self.maximum_edge_length,
            "minimum_edge_length": self.minimum_edge_length,
            "maximum_aspect_ratio": self.maximum_aspect_ratio,
            "aspect_ratio_definition": "maximum_edge_length / minimum_vertex_altitude",
            "warnings": list(self.warnings),
        }

def validate_tetrahedral_geometry(node_coordinates, element_connectivity,
                                  minimum_volume=0.0, maximum_aspect_ratio=None):
    """Compute signed tetra volume and a transparent edge/altitude aspect ratio.

    Coordinates and minimum_volume must use consistent units. A zero default
    detects mathematically zero-volume cells only; users may supply a positive
    application-specific minimum volume. Aspect-ratio acceptance is optional.
    """
    minimum_volume = float(minimum_volume)
    if not isfinite(minimum_volume) or minimum_volume < 0:
        raise ValueError("minimum_volume must be finite and non-negative.")
    if maximum_aspect_ratio is not None:
        maximum_aspect_ratio = float(maximum_aspect_ratio)
        if not isfinite(maximum_aspect_ratio) or maximum_aspect_ratio <= 0:
            raise ValueError("maximum_aspect_ratio must be finite and positive.")
    points = {int(tag): tuple(float(v) for v in xyz)
              for tag, xyz in node_coordinates.items()}
    if any(len(xyz) != 3 or any(not isfinite(v) for v in xyz)
           for xyz in points.values()):
        raise ValueError("Every node coordinate must contain three finite values.")
    volumes, edge_lengths, aspect_ratios = [], [], []
    inverted = degenerate = 0
    for raw in element_connectivity:
        corners = tuple(int(tag) for tag in raw[:4])
        if len(corners) != 4 or len(set(corners)) != 4:
            degenerate += 1
            continue
        if any(tag not in points for tag in corners):
            raise ValueError("Tetrahedron references a node without coordinates.")
        a, b, c, d = (points[tag] for tag in corners)
        ab = tuple(b[i] - a[i] for i in range(3))
        ac = tuple(c[i] - a[i] for i in range(3))
        ad = tuple(d[i] - a[i] for i in range(3))
        cross = (ac[1]*ad[2]-ac[2]*ad[1],
                 ac[2]*ad[0]-ac[0]*ad[2],
                 ac[0]*ad[1]-ac[1]*ad[0])
        determinant = sum(ab[i] * cross[i] for i in range(3))
        signed_volume = determinant / 6.0
        volume = abs(signed_volume)
        volumes.append(volume)
        if signed_volume < 0:
            inverted += 1
        if volume <= minimum_volume:
            degenerate += 1
        vertices = (a, b, c, d)
        lengths = []
        for i, j in combinations(range(4), 2):
            delta = tuple(vertices[i][k] - vertices[j][k] for k in range(3))
            lengths.append(sqrt(sum(x*x for x in delta)))
        edge_lengths.extend(lengths)
        face_areas = []
        for opposite in range(4):
            face = [vertices[i] for i in range(4) if i != opposite]
            u = tuple(face[1][k]-face[0][k] for k in range(3))
            v = tuple(face[2][k]-face[0][k] for k in range(3))
            cp = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2],
                  u[0]*v[1]-u[1]*v[0])
            face_areas.append(0.5 * sqrt(sum(x*x for x in cp)))
        altitudes = [3.0 * volume / area if area > 0 else 0.0
                     for area in face_areas]
        shortest_altitude = min(altitudes)
        aspect_ratios.append(max(lengths) / shortest_altitude
                             if shortest_altitude > 0 else float("inf"))
    if not volumes:
        return TetrahedralGeometryReport(
            inverted, degenerate, 0.0, 0.0, 0.0, 0.0, None,
            ("degenerate_elements",) if degenerate else ("no_evaluable_elements",),
        )
    warnings = []
    if inverted: warnings.append("inverted_elements")
    if degenerate: warnings.append("degenerate_elements")
    max_ar = max(aspect_ratios)
    if maximum_aspect_ratio is not None and max_ar > maximum_aspect_ratio:
        warnings.append("maximum_aspect_ratio_exceeded")
    return TetrahedralGeometryReport(
        inverted, degenerate, min(volumes), max(volumes),
        max(edge_lengths), min(edge_lengths), max_ar, tuple(warnings))