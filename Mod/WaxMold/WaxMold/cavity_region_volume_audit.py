"""Per-physical-region CAD versus tetrahedral mesh volume audit."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class RegionVolumeComparison:
    region_id: str
    cad_volume_m3: float
    mesh_volume_m3: float
    absolute_error_m3: float
    relative_error: float
    allowed_error_m3: float
    element_count: int
    inverted_element_count: int

    def to_dict(self):
        return dict(self.__dict__)


@dataclass(frozen=True)
class CavityRegionVolumeAudit:
    regions: tuple
    total_cad_volume_m3: float
    total_mesh_volume_m3: float
    status: str = "all_regions_within_tolerance"
    evidence: str = "per_physical_region_tetra_volume_comparison_not_surface_or_physics_validation"

    def to_dict(self):
        return {
            "regions": [item.to_dict() for item in self.regions],
            "total_cad_volume_m3": self.total_cad_volume_m3,
            "total_mesh_volume_m3": self.total_mesh_volume_m3,
            "status": self.status, "evidence": self.evidence,
        }


def audit_cavity_region_volumes(cad_region_volumes_m3, node_coordinates,
                                tetrahedron_connectivity, element_regions,
                                relative_tolerance, absolute_tolerance_m3=0.0):
    """Compare each named physical volume region independently.

    Every tetrahedron must map to exactly one CAD region. Coordinates are in
    metres and only four-node linear tetrahedra are accepted. Shared interface
    faces are allowed; this routine does not require each region to be closed.
    """
    if not isinstance(cad_region_volumes_m3, dict) or not cad_region_volumes_m3:
        raise ValueError("CAD region volume mapping is required.")
    if not isinstance(node_coordinates, dict) or not node_coordinates:
        raise ValueError("Node coordinates are required.")
    if not isinstance(tetrahedron_connectivity, dict) or not tetrahedron_connectivity:
        raise ValueError("Tetrahedron connectivity is required.")
    if not isinstance(element_regions, dict):
        raise ValueError("Element-to-region mapping is required.")
    rel = float(relative_tolerance)
    absolute = float(absolute_tolerance_m3)
    if not math.isfinite(rel) or rel < 0 or not math.isfinite(absolute) or absolute < 0:
        raise ValueError("Volume tolerances must be finite and non-negative.")
    cad = {}
    for name, value in cad_region_volumes_m3.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Region identifiers must be non-empty strings.")
        volume = float(value)
        if not math.isfinite(volume) or volume <= 0:
            raise ValueError("CAD region volumes must be finite and positive.")
        cad[name] = volume
    if set(element_regions) != set(tetrahedron_connectivity):
        raise ValueError("Element-region mapping must exactly cover tetrahedra.")
    if any(name not in cad for name in element_regions.values()):
        raise ValueError("A tetrahedron references an unknown CAD region.")
    nodes = {}
    for tag, point in node_coordinates.items():
        if isinstance(tag, bool) or not isinstance(tag, int) or tag <= 0:
            raise ValueError("Node tags must be positive integers.")
        xyz = tuple(float(v) for v in point)
        if len(xyz) != 3 or not all(math.isfinite(v) for v in xyz):
            raise ValueError("Node coordinates must be finite 3D points in metres.")
        nodes[tag] = xyz
    totals = {name: [] for name in cad}
    inverted = {name: 0 for name in cad}
    counts = {name: 0 for name in cad}
    used_nodes = set()
    seen_cells = set()
    for element_tag, raw_cell in tetrahedron_connectivity.items():
        if isinstance(element_tag, bool) or not isinstance(element_tag, int) or element_tag <= 0:
            raise ValueError("Element tags must be positive integers.")
        cell = tuple(raw_cell)
        if len(cell) != 4 or len(set(cell)) != 4:
            raise ValueError("Only four-node linear tetrahedra are supported.")
        if any(isinstance(tag, bool) or not isinstance(tag, int) or tag <= 0 for tag in cell):
            raise ValueError("Tetrahedron node tags must be positive integers.")
        if any(tag not in nodes for tag in cell):
            raise ValueError("Tetrahedron references a missing node.")
        canonical = tuple(sorted(cell))
        if canonical in seen_cells:
            raise ValueError("Duplicate tetrahedron connectivity.")
        seen_cells.add(canonical)
        used_nodes.update(cell)
        a, b, c, d = (nodes[tag] for tag in cell)
        ab = tuple(b[i] - a[i] for i in range(3))
        ac = tuple(c[i] - a[i] for i in range(3))
        ad = tuple(d[i] - a[i] for i in range(3))
        cross = (ac[1]*ad[2]-ac[2]*ad[1], ac[2]*ad[0]-ac[0]*ad[2], ac[0]*ad[1]-ac[1]*ad[0])
        six_v = math.fsum(ab[i] * cross[i] for i in range(3))
        scale = max(math.dist(nodes[x], nodes[y]) for x in cell for y in cell if x != y)
        if not math.isfinite(six_v) or scale <= 0 or abs(six_v) <= 1e-14 * scale ** 3:
            raise ValueError("Degenerate tetrahedron detected.")
        region = element_regions[element_tag]
        totals[region].append(abs(six_v) / 6.0)
        counts[region] += 1
        if six_v < 0:
            inverted[region] += 1
    if used_nodes != set(nodes):
        raise ValueError("Mesh contains unused nodes.")
    comparisons = []
    for name in sorted(cad):
        if not totals[name]:
            raise ValueError("CAD region has no tetrahedra: " + name)
        mesh_volume = math.fsum(totals[name])
        error = abs(mesh_volume - cad[name])
        allowed = absolute + rel * cad[name]
        if error > allowed:
            raise ValueError("Mesh volume mismatch in region {}: {:.12g} m^3 > {:.12g} m^3.".format(name, error, allowed))
        comparisons.append(RegionVolumeComparison(name, cad[name], mesh_volume, error, error / cad[name], allowed, counts[name], inverted[name]))
    return CavityRegionVolumeAudit(tuple(comparisons), math.fsum(cad.values()),
                                   math.fsum(item.mesh_volume_m3 for item in comparisons))