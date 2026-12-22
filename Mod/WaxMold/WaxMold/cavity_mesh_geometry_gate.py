"""Fail-closed combined cavity mesh geometry gate (volume plus boundary surfaces)."""
import hashlib
import math
import os
from .cavity_msh_audit import audit_cavity_regions_from_msh
from .cavity_region_surface_audit import audit_cavity_region_surfaces_from_msh

def _sha256(path):
    digest=hashlib.sha256()
    with open(path,"rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""): digest.update(chunk)
    return digest.hexdigest()

def audit_cavity_mesh_geometry(msh_path, document, cad_region_volumes_m3,
        physical_volume_to_cad_region, physical_surface_to_cad_region,
        cad_region_to_object, coordinate_unit, volume_relative_tolerance,
        maximum_surface_deviation_m, linear_deflection_mm,
        volume_absolute_tolerance_m3=0.0, region_reader=None,
        connectivity_reader=None, node_reader=None, surface_reader=None):
    """Run independent per-region volume and sampled surface audits on one immutable MSH artifact.

    A passing gate means only that both declared geometric screening criteria
    passed. It is not a solver, topology, or manufacturing validation.
    """
    if not isinstance(cad_region_volumes_m3,dict) or not cad_region_volumes_m3:
        raise ValueError("CAD region volume references are required.")
    expected_regions=set(cad_region_volumes_m3)
    if set(physical_volume_to_cad_region.values()) != expected_regions:
        raise ValueError("Physical volume mapping must cover exactly the CAD volume regions.")
    if set(physical_surface_to_cad_region.values()) != expected_regions:
        raise ValueError("Physical surface mapping must cover exactly the CAD volume regions.")
    if set(cad_region_to_object) != expected_regions:
        raise ValueError("CAD object mapping must cover exactly the CAD volume regions.")
    path=os.path.abspath(os.fspath(msh_path))
    if not os.path.isfile(path): raise FileNotFoundError(path)
    checksum_before=_sha256(path)
    volume=audit_cavity_regions_from_msh(
        cad_region_volumes_m3,path,physical_volume_to_cad_region,coordinate_unit,
        volume_relative_tolerance,volume_absolute_tolerance_m3,
        region_reader=region_reader,connectivity_reader=connectivity_reader,
        node_reader=node_reader)
    surface=audit_cavity_region_surfaces_from_msh(
        path,document,physical_surface_to_cad_region,cad_region_to_object,
        coordinate_unit,maximum_surface_deviation_m,linear_deflection_mm,
        physical_volume_to_cad_region=physical_volume_to_cad_region,
        expected_mesh_checksum_sha256=checksum_before,
        surface_reader=surface_reader,node_reader=node_reader,
        region_reader=region_reader,connectivity_reader=connectivity_reader)
    checksum_after=_sha256(path)
    if checksum_after != checksum_before:
        raise RuntimeError("MSH artifact changed during the combined geometry audit.")
    passed=(volume.status=="all_regions_within_tolerance" and
            surface["status"]=="all_regions_within_sampled_surface_deviation")
    return {"status":"geometry_screening_passed" if passed else "geometry_screening_failed",
        "passed":passed,"mesh_uri":path,"mesh_checksum_sha256":checksum_before,
        "coordinate_unit":"m","volume_audit":volume.to_dict(),
        "surface_audit":surface,
        "criteria":{"volume_relative_tolerance":float(volume_relative_tolerance),
            "volume_absolute_tolerance_m3":float(volume_absolute_tolerance_m3),
            "maximum_surface_deviation_m":float(maximum_surface_deviation_m),
            "cad_linear_deflection_mm":float(linear_deflection_mm)},
        "evidence":"independent_per_region_CAD_mesh_volume_and_bidirectional_sampled_surface_screening_not_topology_or_physics_validation"}