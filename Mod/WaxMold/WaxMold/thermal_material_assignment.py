"""Resolve thermal analysis material regions onto exact tetrahedron element tags.

This adapter is deliberately explicit: it never guesses geometry-to-mesh mappings.
"""
from dataclasses import dataclass

from .thermal_analysis_contract import TransientThermalAnalysisRequest, ThermalMaterialRegion
from .units import Quantity
from .gmsh_msh_regions import GmshMshRegionReader
from .gmsh_msh_reader import GmshMshConnectivityReader


@dataclass(frozen=True)
class ThermalMaterialAssignmentResult:
    element_materials: dict
    element_geometry_tags: dict
    summary: dict

    def to_dict(self):
        return {"element_count": len(self.element_materials),
                "geometry_region_count": self.summary["geometry_region_count"],
                "material_region_overrides": self.summary["material_region_overrides"],
                "primary_material_element_count": self.summary["primary_material_element_count"],
                "material_definition_count": self.summary["material_definition_count"],
                "element_geometry_tags": {str(k): v for k, v in self.element_geometry_tags.items()}}


def resolve_element_material_assignments(request, element_geometry_tags,
                                         tetrahedron_tags, enthalpy_models,
                                         conductivity_models):
    """Build the element_materials mapping accepted by TransientThermalSolver.

    element_geometry_tags maps every tetrahedron tag to one exact geometry-region
    identifier supplied by the mesh/FreeCAD adapter. Unlisted regions use the
    request's primary material; explicit ThermalMaterialRegion records override it.
    """
    if not isinstance(request, TransientThermalAnalysisRequest):
        raise TypeError("request must be a TransientThermalAnalysisRequest.")
    if not isinstance(element_geometry_tags, dict) or not isinstance(tetrahedron_tags, (tuple, list, set, frozenset)):
        raise TypeError("Explicit element-to-region mapping and tetrahedron tag collection are required.")
    expected = set()
    for tag in tetrahedron_tags:
        if isinstance(tag, bool) or int(tag) != tag or int(tag) <= 0:
            raise ValueError("Tetrahedron tags must be positive integers.")
        expected.add(int(tag))
    if not expected or len(expected) != len(tetrahedron_tags):
        raise ValueError("Tetrahedron tag collection must be non-empty and unique.")
    if set(element_geometry_tags) != expected:
        raise ValueError("Element-to-geometry mapping must cover every tetrahedron exactly once.")
    normalized = {}
    for raw_tag, geometry_tag in element_geometry_tags.items():
        tag = int(raw_tag)
        if isinstance(raw_tag, bool) or tag != raw_tag or not str(geometry_tag).strip():
            raise ValueError("Element tags and geometry-region identifiers must be valid.")
        normalized[tag] = str(geometry_tag)
    used_regions = set(normalized.values())
    overrides = {}
    for region in request.material_regions:
        if not isinstance(region, ThermalMaterialRegion):
            raise TypeError("Request material regions must be ThermalMaterialRegion records.")
        if region.geometry_tag in overrides:
            raise ValueError("Duplicate material-region assignment.")
        overrides[region.geometry_tag] = region
    stale = set(overrides) - used_regions
    if stale:
        raise ValueError("Material assignments reference geometry regions absent from the mesh: {}".format(
            ", ".join(sorted(stale))))

    def resolve_models(material_id, enthalpy_id, conductivity_id):
        if enthalpy_id not in enthalpy_models:
            raise KeyError("Missing enthalpy model: {}".format(enthalpy_id))
        if conductivity_id not in conductivity_models:
            raise KeyError("Missing conductivity model: {}".format(conductivity_id))
        enthalpy = enthalpy_models[enthalpy_id]
        conductivity = conductivity_models[conductivity_id]
        if not callable(getattr(enthalpy, "enthalpy_at", None)) or not callable(
                getattr(enthalpy, "apparent_specific_heat_at", None)):
            raise TypeError("Enthalpy model {} does not implement the thermal solver interface.".format(enthalpy_id))
        if not callable(getattr(conductivity, "conductivity_at", None)):
            raise TypeError("Conductivity model {} does not implement the thermal solver interface.".format(
                conductivity_id))
        return enthalpy, conductivity

    primary_enthalpy, primary_conductivity = resolve_models(
        request.material_id, request.enthalpy_model_id, request.conductivity_model_id)
    definitions = {}
    for region_tag, region in overrides.items():
        enthalpy, conductivity = resolve_models(
            region.material_id, region.enthalpy_model_id, region.conductivity_model_id)
        definitions[region_tag] = {"density": region.density,
                                   "enthalpy_model": enthalpy,
                                   "conductivity_model": conductivity,
                                   "material_id": region.material_id,
                                   "enthalpy_model_id": region.enthalpy_model_id,
                                   "conductivity_model_id": region.conductivity_model_id}
    primary = {"density": request.density, "enthalpy_model": primary_enthalpy,
               "conductivity_model": primary_conductivity,
               "material_id": request.material_id,
               "enthalpy_model_id": request.enthalpy_model_id,
               "conductivity_model_id": request.conductivity_model_id}
    resolved = {}
    primary_count = 0
    used_definitions = set()
    for element_tag, geometry_tag in normalized.items():
        definition = definitions.get(geometry_tag, primary)
        resolved[element_tag] = {key: definition[key] for key in
                                 ("density", "enthalpy_model", "conductivity_model")}
        used_definitions.add((definition["material_id"], definition["enthalpy_model_id"],
                              definition["conductivity_model_id"], definition["density"].base_value))
        if geometry_tag not in definitions:
            primary_count += 1
    return ThermalMaterialAssignmentResult(
        resolved, normalized,
        {"geometry_region_count": len(used_regions),
         "material_region_overrides": len(overrides),
         "primary_material_element_count": primary_count,
         "material_definition_count": len(used_definitions)})



def resolve_element_geometry_regions_from_msh(region_metadata, physical_region_map,
                                               require_single_physical_region=True):
    """Translate MSH physical-group ownership into explicit thermal geometry tags.

    physical_region_map maps exact Physical Group names to geometry_tag identifiers
    used by ThermalMaterialRegion. It deliberately refuses unnamed or ambiguous
    physical ownership instead of guessing from Gmsh entity numbers.
    """
    if not isinstance(region_metadata, dict) or not region_metadata:
        raise ValueError("Non-empty MSH tetrahedron region metadata is required.")
    if not isinstance(physical_region_map, dict) or not physical_region_map:
        raise ValueError("An explicit physical-name to thermal-region mapping is required.")
    normalized_map = {}
    for name, geometry_tag in physical_region_map.items():
        if not str(name).strip() or not str(geometry_tag).strip():
            raise ValueError("Physical names and thermal geometry tags must be non-empty.")
        normalized_map[str(name)] = str(geometry_tag)
    result = {}
    for raw_element_tag, metadata in region_metadata.items():
        if isinstance(raw_element_tag, bool) or int(raw_element_tag) != raw_element_tag or int(raw_element_tag) <= 0:
            raise ValueError("MSH element tags must be positive integers.")
        if not isinstance(metadata, dict) or metadata.get("dimension") != 3:
            raise ValueError("Thermal material assignment requires 3D tetrahedron metadata.")
        names = tuple(metadata.get("physical_names", ()))
        if not names:
            raise ValueError("Tetrahedron {} has no named physical volume group.".format(raw_element_tag))
        mapped = {normalized_map[name] for name in names if name in normalized_map}
        if not mapped:
            raise ValueError("Tetrahedron {} has no mapped thermal physical region.".format(raw_element_tag))
        if require_single_physical_region and len(mapped) != 1:
            raise ValueError("Tetrahedron {} belongs to multiple thermal geometry regions.".format(raw_element_tag))
        if len(mapped) > 1:
            raise ValueError("Multiple physical regions per tetrahedron are not supported.")
        result[int(raw_element_tag)] = next(iter(mapped))
    return result



def resolve_element_material_assignments_from_msh(
        request, msh_path, physical_region_map, enthalpy_models,
        conductivity_models, region_reader=None, connectivity_reader=None):
    """Resolve a complete thermal element-material map directly from an MSH artifact.

    Both independent readers must report exactly the same tetrahedron tags. The
    connectivity reader additionally validates node references and supported
    tetrahedron topology before material assignments are returned.
    """
    reader = region_reader or GmshMshRegionReader()
    cells_reader = connectivity_reader or GmshMshConnectivityReader()
    if not callable(reader) or not callable(cells_reader):
        raise TypeError("MSH region and connectivity readers must be callable.")
    metadata = reader(msh_path)
    connectivity = cells_reader(msh_path)
    if set(metadata) != set(connectivity):
        raise ValueError("MSH physical-region and tetrahedron-connectivity tag sets differ.")
    geometry_regions = resolve_element_geometry_regions_from_msh(
        metadata, physical_region_map)
    return resolve_element_material_assignments(
        request, geometry_regions, tuple(connectivity), enthalpy_models,
        conductivity_models)
