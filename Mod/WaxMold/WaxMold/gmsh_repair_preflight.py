"""Prepare Gmsh-generated mesh regions for a future local remesher.

The preflight consumes the checksummed diagnostics sidecar produced by the
Gmsh generation backend and extracts immutable zone boundary manifests.
It deliberately stops before mesh mutation or Gmsh remeshing.
"""
from dataclasses import dataclass

from .mesh_diagnostics_store import read_mesh_diagnostics
from .mesh_repair_boundary import extract_repair_boundary
from .mesh_repair_surface import build_repair_surface


@dataclass(frozen=True)
class GmshRepairPreflight:
    mesh_checksum_sha256: str
    coordinate_unit: str
    zones: tuple
    status: str
    warnings: tuple

    def to_dict(self):
        return {
            "mesh_checksum_sha256": self.mesh_checksum_sha256,
            "coordinate_unit": self.coordinate_unit,
            "zones": list(self.zones),
            "status": self.status,
            "warnings": list(self.warnings),
        }


def prepare_gmsh_repair_preflight(
        sidecar_uri, sidecar_checksum_sha256, mesh_checksum_sha256,
        repair_plan):
    """Load trusted Gmsh diagnostics and extract per-zone boundaries."""
    if not isinstance(repair_plan, dict) or repair_plan.get("planning_only") is not True:
        raise ValueError("A planning-only mesh repair plan is required.")
    zones = repair_plan.get("zones")
    if not isinstance(zones, list):
        raise ValueError("Repair plan must contain a zones list.")
    payload = read_mesh_diagnostics(
        sidecar_uri, sidecar_checksum_sha256, mesh_checksum_sha256)
    connectivity = {
        int(tag): tuple(int(node) for node in nodes)
        for tag, nodes in payload["element_connectivity"].items()
    }
    coordinates = {
        int(tag): tuple(float(value) for value in point)
        for tag, point in payload["node_coordinates"].items()
    }
    if payload["coordinate_unit"] not in ("m", "cm", "mm", "um", "in"):
        raise ValueError("Unsupported coordinate unit in Gmsh diagnostics.")
    prepared = []
    globally_selected = set()
    for zone in zones:
        zone_id = int(zone["zone_id"])
        selected = tuple(int(tag) for tag in zone["affected_element_tags"])
        if not selected:
            raise ValueError("Repair zones must select at least one element.")
        overlap = globally_selected.intersection(selected)
        if overlap:
            raise ValueError("Repair zones overlap in element tags: " +
                             repr(sorted(overlap)))
        globally_selected.update(selected)
        manifest = extract_repair_boundary(connectivity, selected)
        manifest_data = manifest.to_dict()
        node_ids = manifest_data["boundary_node_tags"]
        missing_nodes = [tag for tag in node_ids if tag not in coordinates]
        if missing_nodes:
            raise ValueError("Boundary references nodes absent from diagnostics: " +
                             repr(missing_nodes))
        expected = {
            tuple(sorted(int(node) for node in face))
            for face in zone.get("protected_interface_faces", [])
        }
        actual = {
            tuple(item["nodes"])
            for item in manifest_data["interior_interface_faces"]
        }
        if expected != actual:
            raise ValueError(
                "Repair planner interface faces do not match source connectivity "
                "for zone " + str(zone_id)
            )
        surface = build_repair_surface(
            connectivity, coordinates, selected)
        prepared.append({
            "zone_id": zone_id,
            "boundary": manifest_data,
            "oriented_surface": surface.to_dict(),
            "boundary_node_coordinates": {
                str(tag): list(coordinates[tag]) for tag in node_ids
            },
        })
    return GmshRepairPreflight(
        payload["mesh_checksum_sha256"], payload["coordinate_unit"],
        tuple(prepared), "preflight_ready",
        (
            "Preflight only: no Gmsh remeshing or mesh mutation was performed.",
            "Oriented surface extraction validates closure and edge orientation, not CAD conformity.",
            "CAD surface projection and boundary-deviation verification remain mandatory.",
            "Quadratic tetrahedra are rejected by surface reconstruction until curved faces are supported.",
        ),
    )
