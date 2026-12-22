"""Resolve thermal analysis material regions onto exact tetrahedron element tags.

This adapter is deliberately explicit: it never guesses geometry-to-mesh mappings.
"""
from dataclasses import dataclass

from .thermal_analysis_contract import TransientThermalAnalysisRequest, ThermalMaterialRegion
from .units import Quantity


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
