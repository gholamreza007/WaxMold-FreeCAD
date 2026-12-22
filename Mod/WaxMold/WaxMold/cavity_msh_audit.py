"""End-to-end MSH physical-region to CAD volume audit orchestration."""
from .gmsh_msh_regions import GmshMshRegionReader
from .gmsh_msh_reader import GmshMshConnectivityReader
from .gmsh_msh_node_coordinates import GmshMshNodeCoordinateReader
from .cavity_region_volume_audit import audit_cavity_region_volumes

def audit_cavity_regions_from_msh(cad_region_volumes_m3, msh_path,
                                  physical_name_to_cad_region,
                                  coordinate_unit, relative_tolerance,
                                  absolute_tolerance_m3=0.0,
                                  region_reader=None, connectivity_reader=None,
                                  node_reader=None):
    """Read a single MSH artifact and compare every named physical volume region.

    physical_name_to_cad_region is an explicit reviewed mapping from Gmsh
    physical names to exact CAD region IDs. Coordinates are converted to m
    using the explicitly supplied MSH coordinate unit.
    """
    if not isinstance(physical_name_to_cad_region, dict) or not physical_name_to_cad_region:
        raise ValueError("An explicit physical-name-to-CAD-region mapping is required.")
    if set(physical_name_to_cad_region.values()) != set(cad_region_volumes_m3):
        raise ValueError("Physical-name mapping must cover every CAD region exactly.")
    if len(set(physical_name_to_cad_region.values())) != len(physical_name_to_cad_region):
        raise ValueError("Each physical name must map to a unique CAD region.")
    regions = (region_reader or GmshMshRegionReader())(msh_path)
    connectivity = (connectivity_reader or GmshMshConnectivityReader())(msh_path)
    coordinates = (node_reader or GmshMshNodeCoordinateReader(coordinate_unit))(msh_path)
    if set(regions) != set(connectivity):
        raise ValueError("MSH region and connectivity tetrahedron tag sets differ.")
    if not set(connectivity).issubset(set(regions)):
        raise ValueError("MSH region metadata is incomplete.")
    element_regions = {}
    for element_tag, metadata in regions.items():
        if metadata.get("dimension") != 3:
            raise ValueError("Tetrahedron metadata has an invalid dimension.")
        names = tuple(metadata.get("physical_names", ()))
        if len(names) != 1:
            raise ValueError("Every tetrahedron must belong to exactly one named physical volume.")
        if names[0] not in physical_name_to_cad_region:
            raise ValueError("Unmapped MSH physical volume name: " + str(names[0]))
        element_regions[element_tag] = physical_name_to_cad_region[names[0]]
    referenced_nodes = {tag for cell in connectivity.values() for tag in cell}
    if not referenced_nodes.issubset(set(coordinates)):
        raise ValueError("MSH node-coordinate data is missing tetrahedron references.")
    # MSH may also contain surface/edge nodes not used by volume cells.
    coordinates = {tag: coordinates[tag] for tag in referenced_nodes}
    return audit_cavity_region_volumes(
        cad_region_volumes_m3, coordinates, connectivity, element_regions,
        relative_tolerance, absolute_tolerance_m3)