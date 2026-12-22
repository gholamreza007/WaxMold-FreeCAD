"""Prepare a multi-material transient thermal solver directly from a Gmsh MSH artifact.

This adapter assembles already-validated contracts and mappings. It does not claim
that a prepared analysis has been solved or experimentally validated.
"""
from dataclasses import dataclass
import hashlib
import itertools
import math
import os

from .gmsh_msh_reader import GmshMshConnectivityReader
from .gmsh_msh_regions import GmshMshRegionReader
from .gmsh_msh_surface_regions import (
    GmshMshSurfaceRegionReader, resolve_contact_surface_pairs_from_msh)
from .thermal_analysis_contract import TransientThermalAnalysisRequest
from .thermal_material_assignment import resolve_element_geometry_regions_from_msh
from .thermal_material_assignment import resolve_element_material_assignments
from .transient_thermal_solver import TransientThermalSolver


@dataclass(frozen=True)
class PreparedThermalAnalysis:
    """A fully assembled solver input; preparation is not a solved result."""
    request: TransientThermalAnalysisRequest
    solver: object
    audit: dict

    def solve(self):
        control = self.request.time_control
        result = self.solver.solve(
            control.end_time, control.time_step, control.output_interval,
            adaptive=control.adaptive,
            minimum_time_step=control.minimum_time_step,
            maximum_time_step=control.maximum_time_step,
            absolute_temperature_tolerance=control.absolute_temperature_tolerance,
            relative_temperature_tolerance=control.relative_temperature_tolerance,
            safety_factor=control.safety_factor,
            maximum_growth=control.maximum_growth,
            minimum_shrink=control.minimum_shrink,
            maximum_rejections=control.maximum_rejections,
            maximum_steps=control.maximum_steps)
        result["contact_interface_count"] = self.audit["contact_interface_count"]
        result["contact_face_pair_count"] = self.audit["contact_face_pair_count"]
        result["contact_modes"] = dict(self.audit["contact_audit"].get("contact_modes", {}))
        result["finite_resistance_contact_face_pair_count"] = (
            self.audit["finite_resistance_contact_face_pair_count"])
        return result


def _mesh_checksum(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_surface_selection(selection, label):
    if isinstance(selection, str):
        names = (selection,)
    elif isinstance(selection, (tuple, list)):
        names = tuple(selection)
    else:
        raise TypeError(label + " must be a surface-group name or a sequence of names.")
    if not names or any(not isinstance(name, str) or not name.strip() for name in names):
        raise ValueError(label + " must contain non-empty surface-group names.")
    if len(names) != len(set(names)):
        raise ValueError(label + " contains duplicate surface-group names.")
    return names


def prepare_transient_thermal_analysis_from_msh(
        request, msh_path, volume_region_map, surface_region_map,
        enthalpy_models, conductivity_models, contact_conductance_models=None,
        boundary_surface_group_map=None, solver_preferences=None):
    """Build the exact node, element, material, boundary and contact inputs.

    volume_region_map maps named 3D Physical Groups to request geometry-region IDs.
    surface_region_map maps named 2D Physical Groups to those same IDs.
    boundary_surface_group_map optionally maps each ThermalBoundaryCondition.name
    to one or more exact surface Physical Group names. If omitted, one unambiguous
    non-contact group must exist for that boundary region.
    """
    if not isinstance(request, TransientThermalAnalysisRequest):
        raise TypeError("request must be a TransientThermalAnalysisRequest.")
    path = os.path.abspath(os.fspath(msh_path))
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    checksum = _mesh_checksum(path)
    if checksum.lower() != request.mesh_checksum_sha256.lower():
        raise ValueError("MSH artifact checksum does not match the thermal analysis request.")
    if not isinstance(volume_region_map, dict) or not volume_region_map:
        raise ValueError("An explicit volume Physical Group mapping is required.")
    if not isinstance(surface_region_map, dict) or not surface_region_map:
        raise ValueError("An explicit surface Physical Group mapping is required.")

    connectivity = GmshMshConnectivityReader()(path)
    region_metadata = GmshMshRegionReader()(path)
    surface_data = GmshMshSurfaceRegionReader()(path)
    if set(connectivity) != set(region_metadata):
        raise ValueError("MSH tetrahedron connectivity and region metadata disagree.")
    if any(len(cell) != 4 for cell in connectivity.values()):
        raise NotImplementedError("The current transient thermal solver requires linear tetrahedra.")
    coordinates = surface_data["coordinates"]
    used_nodes = {node for cell in connectivity.values() for node in cell}
    if used_nodes != set(coordinates):
        raise ValueError("MSH contains isolated or non-volume nodes not supported by the thermal solver.")

    element_regions = resolve_element_geometry_regions_from_msh(
        region_metadata, volume_region_map)
    material_result = resolve_element_material_assignments(
        request, element_regions, tuple(connectivity), enthalpy_models, conductivity_models)

    contacts = []
    contact_group_names = set()
    contact_face_keys = set()
    contact_audit = {"validated_contact_surface_groups": 0,
                     "validated_contact_triangle_count": 0}
    if request.contact_interfaces:
        contact_result = resolve_contact_surface_pairs_from_msh(
            path, request.contact_interfaces, surface_region_map, volume_region_map,
            request.coordinate_unit, contact_conductance_models,
            expected_mesh_checksum_sha256=request.mesh_checksum_sha256)
        contacts = contact_result["contacts"]
        contact_audit = contact_result["audit"]
        resolved_contacts = contacts
        contacts = []
        contact_modes_by_name = {}
        for item in resolved_contacts:
            mode = item["contact_mode"]
            previous_mode = contact_modes_by_name.setdefault(item["name"], mode)
            if previous_mode != mode:
                raise ValueError("One named contact interface cannot mix thermal contact modes.")
        contact_modes = {"perfect_bonded": 0, "finite_resistance": 0, "undefined": 0}
        for mode in contact_modes_by_name.values():
            contact_modes[mode] += 1
            contact_group_names.update((item["surface_group_a"], item["surface_group_b"]))
            contact_face_keys.add(tuple(sorted(item["face_a"])))
            contact_face_keys.add(tuple(sorted(item["face_b"])))
            if mode == "undefined":
                raise ValueError(
                    "Thermal contact '{}' is undefined; choose perfect_bonded or finite_resistance "
                    "before solving.".format(item["name"]))
            if mode == "finite_resistance":
                contacts.append(item)
            elif mode == "perfect_bonded":
                if tuple(sorted(item["face_a"])) != tuple(sorted(item["face_b"])):
                    raise ValueError("Perfect-bonded contact must use shared node tags.")
        contact_audit = dict(contact_audit)
        contact_audit["contact_modes"] = contact_modes

    initial_by_region = {item.geometry_tag: item.temperature
                         for item in request.initial_conditions}
    initial_temperature = {}
    for element_tag, cell in connectivity.items():
        region = element_regions[element_tag]
        if region not in initial_by_region:
            raise ValueError("No initial temperature is defined for mesh region: " + region)
        temperature = initial_by_region[region]
        for node in cell:
            previous = initial_temperature.get(node)
            if previous is not None and abs(previous.base_value - temperature.base_value) > 1e-9:
                raise ValueError(
                    "A shared mesh node belongs to regions with conflicting initial temperatures.")
            initial_temperature[node] = temperature
    if set(initial_temperature) != set(coordinates):
        raise ValueError("Initial temperatures do not cover every volume mesh node.")

    face_owners = {}
    for element_tag, cell in connectivity.items():
        for face in itertools.combinations(cell, 3):
            face_owners.setdefault(tuple(sorted(face)), []).append(
                (element_tag, element_regions[element_tag]))

    boundary_map = boundary_surface_group_map or {}
    if not isinstance(boundary_map, dict):
        raise TypeError("boundary_surface_group_map must be a mapping.")
    boundary_names = {item.name for item in request.boundaries}
    if set(boundary_map) - boundary_names:
        raise ValueError("Boundary surface selectors reference unknown boundary-condition names.")

    boundary_conditions = {}
    used_boundary_groups = set()
    for boundary in request.boundaries:
        candidates = [name for name, region in surface_region_map.items()
                      if region == boundary.geometry_tag and name not in contact_group_names]
        if boundary.name in boundary_map:
            selected = _normalize_surface_selection(
                boundary_map[boundary.name], "Boundary surface selection")
        else:
            if len(candidates) != 1:
                raise ValueError(
                    "Boundary region requires one unambiguous non-contact surface group or an explicit selector.")
            selected = (candidates[0],)
        for group_name in selected:
            if group_name not in surface_data["groups"]:
                raise ValueError("Boundary surface group is absent from the MSH artifact: " + group_name)
            if surface_region_map.get(group_name) != boundary.geometry_tag:
                raise ValueError("Boundary surface group maps to the wrong geometry region.")
            if group_name in contact_group_names:
                raise ValueError("A contact surface group cannot also carry an external boundary condition.")
            if group_name in used_boundary_groups:
                raise ValueError("A boundary surface group cannot be assigned more than once.")
            used_boundary_groups.add(group_name)
            for triangle in surface_data["groups"][group_name]:
                face = tuple(sorted(triangle["nodes"]))
                owners = face_owners.get(face, ())
                if len(owners) != 1 or owners[0][1] != boundary.geometry_tag:
                    raise ValueError(
                        "Boundary triangle is not an external face of exactly one tetrahedron "
                        "in its declared geometry region.")
                if face in contact_face_keys:
                    raise ValueError("A contact face cannot also receive an external boundary condition.")
                if face in boundary_conditions:
                    raise ValueError("A mesh boundary face cannot receive multiple boundary conditions.")
                boundary_conditions[face] = boundary.condition

    preferences = dict(request.solver_preferences)
    if solver_preferences is not None:
        if not isinstance(solver_preferences, dict):
            raise TypeError("solver_preferences override must be a mapping.")
        preferences.update(solver_preferences)
    allowed_preferences = {
        "cg_tolerance", "cg_max_iterations", "nonlinear_tolerance",
        "nonlinear_max_iterations", "contact_coordinate_tolerance"}
    unknown_preferences = set(preferences) - allowed_preferences
    if unknown_preferences:
        raise ValueError("Unsupported thermal solver preferences: " +
                         ", ".join(sorted(unknown_preferences)))

    solver = TransientThermalSolver(
        coordinates, connectivity, request.coordinate_unit, None, None, None,
        initial_temperature, boundary_conditions,
        element_materials=material_result.element_materials,
        contact_interfaces=contacts, **preferences)

    return PreparedThermalAnalysis(
        request, solver,
        {"status": "prepared_not_solved",
         "mesh_checksum_sha256": checksum,
         "node_count": len(coordinates),
         "tetrahedron_count": len(connectivity),
         "material_region_count": len(set(element_regions.values())),
         "material_assignment_summary": material_result.summary,
         "boundary_face_count": len(boundary_conditions),
         "boundary_surface_group_count": len(used_boundary_groups),
         "contact_interface_count": len(contact_modes_by_name) if request.contact_interfaces else 0,
         "contact_face_pair_count": len(resolved_contacts) if request.contact_interfaces else 0,
         "finite_resistance_contact_face_pair_count": len(contacts),
         "contact_audit": contact_audit,
         "time_stepping": "adaptive" if request.time_control.adaptive else "fixed"})
