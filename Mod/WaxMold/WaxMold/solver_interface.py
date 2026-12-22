"""Solver-neutral contracts for future wax-flow CAE adapters.

No mesher or flow solver is implemented here. This module validates and
serializes the engineering request that a real external or embedded solver
must consume, including provenance-bearing material and process references.
"""
from dataclasses import dataclass, field
from enum import Enum
import json
import math
import uuid

from .units import Quantity

SOLVER_CONTRACT_SCHEMA_VERSION = 1


class BoundaryKind(str, Enum):
    INLET = "inlet"
    OUTLET = "outlet"
    WALL = "wall"


class InletControl(str, Enum):
    PRESSURE = "pressure"
    MASS_FLOW = "mass_flow"
    VOLUMETRIC_FLOW = "volumetric_flow"


class ThermalBoundaryKind(str, Enum):
    FIXED_TEMPERATURE = "fixed_temperature"
    HEAT_FLUX = "heat_flux"
    CONVECTION = "convection"
    ADIABATIC = "adiabatic"
    RADIATION = "radiation"


@dataclass(frozen=True)
class MeshSpecification:
    target_element_size: Quantity
    minimum_element_size: Quantity
    growth_rate: float = 1.3
    element_order: int = 1
    curvature_refinement: bool = True
    boundary_layer_count: int = 0
    boundary_layer_growth: float = 1.2
    geometry_tolerance: Quantity = None
    local_refinement_size: Quantity = None
    local_refinement_distance: Quantity = None

    def __post_init__(self):
        for name, value in (("target element size", self.target_element_size),
                            ("minimum element size", self.minimum_element_size)):
            if not isinstance(value, Quantity) or value.dimension != "length" or value.base_value <= 0:
                raise ValueError(name + " must be a positive length quantity.")
        if self.minimum_element_size.base_value > self.target_element_size.base_value:
            raise ValueError("Minimum element size cannot exceed target element size.")
        if not math.isfinite(float(self.growth_rate)) or self.growth_rate <= 1.0:
            raise ValueError("Mesh growth rate must be finite and greater than one.")
        if self.element_order not in (1, 2):
            raise ValueError("Element order must be linear (1) or quadratic (2).")
        if int(self.boundary_layer_count) < 0:
            raise ValueError("Boundary layer count cannot be negative.")
        if not math.isfinite(float(self.boundary_layer_growth)) or self.boundary_layer_growth <= 1.0:
            raise ValueError("Boundary-layer growth must be finite and greater than one.")
        if self.geometry_tolerance is not None:
            if self.geometry_tolerance.dimension != "length" or self.geometry_tolerance.base_value <= 0:
                raise ValueError("Geometry tolerance must be a positive length.")
        if (self.local_refinement_size is None) != (self.local_refinement_distance is None):
            raise ValueError("Local refinement size and distance must be supplied together.")
        if self.local_refinement_size is not None:
            if (self.local_refinement_size.dimension != "length" or
                self.local_refinement_size.base_value <= 0 or
                self.local_refinement_size.base_value < self.minimum_element_size.base_value or
                self.local_refinement_size.base_value > self.target_element_size.base_value):
                raise ValueError("Local refinement size must be within minimum and target element sizes.")
            if (self.local_refinement_distance.dimension != "length" or
                self.local_refinement_distance.base_value <= 0):
                raise ValueError("Local refinement distance must be a positive length.")

    def to_dict(self):
        return {
            "target_element_size": self.target_element_size.to_dict(),
            "minimum_element_size": self.minimum_element_size.to_dict(),
            "growth_rate": self.growth_rate, "element_order": self.element_order,
            "curvature_refinement": self.curvature_refinement,
            "boundary_layer_count": self.boundary_layer_count,
            "boundary_layer_growth": self.boundary_layer_growth,
            "geometry_tolerance": self.geometry_tolerance.to_dict()
                if self.geometry_tolerance else None,
            "local_refinement_size": self.local_refinement_size.to_dict()
                if self.local_refinement_size else None,
            "local_refinement_distance": self.local_refinement_distance.to_dict()
                if self.local_refinement_distance else None,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            Quantity.from_dict(data["target_element_size"]),
            Quantity.from_dict(data["minimum_element_size"]),
            data.get("growth_rate", 1.3), data.get("element_order", 1),
            data.get("curvature_refinement", True),
            data.get("boundary_layer_count", 0),
            data.get("boundary_layer_growth", 1.2),
            Quantity.from_dict(data["geometry_tolerance"])
                if data.get("geometry_tolerance") else None,
            Quantity.from_dict(data["local_refinement_size"])
                if data.get("local_refinement_size") else None,
            Quantity.from_dict(data["local_refinement_distance"])
                if data.get("local_refinement_distance") else None,
        )


@dataclass(frozen=True)
class ThermalBoundary:
    kind: ThermalBoundaryKind
    temperature: Quantity = None
    heat_flux: Quantity = None
    heat_transfer_coefficient: Quantity = None
    ambient_temperature: Quantity = None
    emissivity: float = None
    radiative_temperature: Quantity = None

    def __post_init__(self):
        kind = self.kind if isinstance(self.kind, ThermalBoundaryKind) else ThermalBoundaryKind(self.kind)
        object.__setattr__(self, "kind", kind)
        if kind == ThermalBoundaryKind.FIXED_TEMPERATURE:
            if (self.temperature is None or self.temperature.dimension != "temperature"
                    or self.temperature.base_value <= 0.0):
                raise ValueError("Fixed-temperature boundary requires positive absolute temperature.")
            if any(v is not None for v in (self.heat_flux, self.heat_transfer_coefficient,
                                           self.ambient_temperature, self.emissivity,
                                           self.radiative_temperature)):
                raise ValueError("Fixed-temperature boundary has conflicting thermal values.")
        elif kind == ThermalBoundaryKind.HEAT_FLUX:
            if self.heat_flux is None or self.heat_flux.dimension != "heat_flux":
                raise ValueError("Heat-flux boundary requires W/m2.")
            if any(v is not None for v in (self.temperature, self.heat_transfer_coefficient,
                                           self.ambient_temperature, self.emissivity,
                                           self.radiative_temperature)):
                raise ValueError("Heat-flux boundary has conflicting thermal values.")
        elif kind == ThermalBoundaryKind.CONVECTION:
            if (self.heat_transfer_coefficient is None or
                self.heat_transfer_coefficient.dimension != "heat_transfer_coefficient" or
                self.heat_transfer_coefficient.base_value <= 0 or
                self.ambient_temperature is None or
                self.ambient_temperature.dimension != "temperature" or
                self.ambient_temperature.base_value <= 0.0):
                raise ValueError("Convection requires positive heat-transfer coefficient and absolute ambient temperature.")
            if any(v is not None for v in (self.temperature, self.heat_flux,
                                           self.emissivity, self.radiative_temperature)):
                raise ValueError("Convection boundary has conflicting thermal values.")
        elif kind == ThermalBoundaryKind.RADIATION:
            if (self.emissivity is None or not math.isfinite(float(self.emissivity))
                    or not 0.0 < float(self.emissivity) <= 1.0
                    or self.radiative_temperature is None
                    or self.radiative_temperature.dimension != "temperature"
                    or self.radiative_temperature.base_value <= 0.0):
                raise ValueError("Radiation requires emissivity in (0, 1] and positive surroundings temperature.")
            if any(v is not None for v in (self.temperature, self.heat_flux,
                                           self.heat_transfer_coefficient, self.ambient_temperature)):
                raise ValueError("Radiation boundary has conflicting thermal values.")
            object.__setattr__(self, "emissivity", float(self.emissivity))
        elif any(v is not None for v in (self.temperature, self.heat_flux,
                                         self.heat_transfer_coefficient, self.ambient_temperature,
                                         self.emissivity, self.radiative_temperature)):
            raise ValueError("Adiabatic boundary must not carry thermal values.")

    def to_dict(self):
        return {"kind": self.kind.value,
                "temperature": self.temperature.to_dict() if self.temperature else None,
                "heat_flux": self.heat_flux.to_dict() if self.heat_flux else None,
                "heat_transfer_coefficient": self.heat_transfer_coefficient.to_dict()
                    if self.heat_transfer_coefficient else None,
                "ambient_temperature": self.ambient_temperature.to_dict()
                    if self.ambient_temperature else None,
                "emissivity": self.emissivity,
                "radiative_temperature": self.radiative_temperature.to_dict()
                    if self.radiative_temperature else None}

    @classmethod
    def from_dict(cls, data):
        return cls(data["kind"],
            Quantity.from_dict(data["temperature"]) if data.get("temperature") else None,
            Quantity.from_dict(data["heat_flux"]) if data.get("heat_flux") else None,
            Quantity.from_dict(data["heat_transfer_coefficient"])
                if data.get("heat_transfer_coefficient") else None,
            Quantity.from_dict(data["ambient_temperature"])
                if data.get("ambient_temperature") else None,
            data.get("emissivity"),
            Quantity.from_dict(data["radiative_temperature"])
                if data.get("radiative_temperature") else None)


@dataclass(frozen=True)
class FlowBoundaryCondition:
    name: str
    kind: BoundaryKind
    geometry_tag: str
    control: InletControl = None
    pressure: Quantity = None
    mass_flow: Quantity = None
    volumetric_flow: Quantity = None
    temperature: Quantity = None
    thermal: ThermalBoundary = None
    no_slip: bool = True

    def __post_init__(self):
        kind = self.kind if isinstance(self.kind, BoundaryKind) else BoundaryKind(self.kind)
        object.__setattr__(self, "kind", kind)
        if not self.name.strip() or not self.geometry_tag.strip():
            raise ValueError("Boundary name and geometry tag are required.")
        if kind == BoundaryKind.INLET:
            control = self.control if isinstance(self.control, InletControl) else InletControl(self.control)
            object.__setattr__(self, "control", control)
            values = {"pressure": self.pressure, "mass_flow": self.mass_flow,
                      "volumetric_flow": self.volumetric_flow}
            selected = [key for key, value in values.items() if value is not None]
            if selected != [control.value]:
                raise ValueError("Inlet must define exactly its selected control variable.")
            expected = {"pressure": "pressure", "mass_flow": "mass_flow",
                        "volumetric_flow": "volumetric_flow"}[control.value]
            value = values[control.value]
            if value.dimension != expected or value.base_value <= 0:
                raise ValueError("Inlet control must be a positive " + expected + " quantity.")
            if self.temperature is None or self.temperature.dimension != "temperature":
                raise ValueError("Inlet temperature is required.")
            if self.thermal is not None:
                raise ValueError("Inlet temperature is specified directly, not by wall thermal boundary.")
        elif kind == BoundaryKind.OUTLET:
            if self.pressure is None or self.pressure.dimension != "pressure":
                raise ValueError("Outlet requires a pressure boundary.")
            if self.pressure.base_value < 0 or any(v is not None for v in
                (self.control, self.mass_flow, self.volumetric_flow, self.temperature, self.thermal)):
                raise ValueError("Outlet accepts only a non-negative pressure.")
        else:
            if any(v is not None for v in (self.control, self.pressure, self.mass_flow,
                                           self.volumetric_flow, self.temperature)):
                raise ValueError("Wall boundary cannot carry inlet/outlet flow values.")
            if self.thermal is None:
                raise ValueError("Wall requires an explicit thermal boundary condition.")

    def to_dict(self):
        return {"name": self.name, "kind": self.kind.value,
                "geometry_tag": self.geometry_tag,
                "control": self.control.value if self.control else None,
                "pressure": self.pressure.to_dict() if self.pressure else None,
                "mass_flow": self.mass_flow.to_dict() if self.mass_flow else None,
                "volumetric_flow": self.volumetric_flow.to_dict() if self.volumetric_flow else None,
                "temperature": self.temperature.to_dict() if self.temperature else None,
                "thermal": self.thermal.to_dict() if self.thermal else None,
                "no_slip": self.no_slip}

    @classmethod
    def from_dict(cls, data):
        q = lambda key: Quantity.from_dict(data[key]) if data.get(key) else None
        return cls(data["name"], data["kind"], data["geometry_tag"],
                   data.get("control"), q("pressure"), q("mass_flow"),
                   q("volumetric_flow"), q("temperature"),
                   ThermalBoundary.from_dict(data["thermal"]) if data.get("thermal") else None,
                   data.get("no_slip", True))


@dataclass
class WaxFlowAnalysisRequest:
    name: str
    feed_network_id: str
    wax_material_id: str
    rheology_model_id: str
    process_recipe_id: str
    mesh: MeshSpecification
    boundaries: list
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    revision: int = 1
    geometry_document_ref: str = ""
    geometry_object_refs: list = field(default_factory=list)
    solver_preferences: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        for field_name in ("name", "feed_network_id", "wax_material_id",
                           "rheology_model_id", "process_recipe_id", "request_id"):
            if not str(getattr(self, field_name)).strip():
                raise ValueError(field_name + " is required.")
        if self.revision < 1:
            raise ValueError("Analysis request revision must be positive.")
        if not isinstance(self.mesh, MeshSpecification):
            raise TypeError("A MeshSpecification is required.")
        self.boundaries = list(self.boundaries)
        if not self.boundaries or any(not isinstance(b, FlowBoundaryCondition) for b in self.boundaries):
            raise ValueError("At least one valid boundary condition is required.")
        names = [b.name for b in self.boundaries]
        tags = [b.geometry_tag for b in self.boundaries]
        if len(names) != len(set(names)):
            raise ValueError("Boundary names must be unique.")
        if len(tags) != len(set(tags)):
            raise ValueError("Each boundary geometry tag must be unique.")
        if not any(b.kind == BoundaryKind.INLET for b in self.boundaries):
            raise ValueError("At least one inlet boundary is required.")
        if not any(b.kind == BoundaryKind.OUTLET for b in self.boundaries):
            raise ValueError("At least one outlet boundary is required.")
        if not any(b.kind == BoundaryKind.WALL for b in self.boundaries):
            raise ValueError("At least one wall boundary is required.")

    def to_dict(self):
        return {"schema_version": SOLVER_CONTRACT_SCHEMA_VERSION,
                "request_id": self.request_id, "revision": self.revision,
                "name": self.name, "feed_network_id": self.feed_network_id,
                "wax_material_id": self.wax_material_id,
                "rheology_model_id": self.rheology_model_id,
                "process_recipe_id": self.process_recipe_id,
                "mesh": self.mesh.to_dict(),
                "boundaries": [b.to_dict() for b in self.boundaries],
                "geometry_document_ref": self.geometry_document_ref,
                "geometry_object_refs": list(self.geometry_object_refs),
                "solver_preferences": dict(self.solver_preferences),
                "metadata": dict(self.metadata)}

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=True, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != SOLVER_CONTRACT_SCHEMA_VERSION:
            raise ValueError("Unsupported wax-flow request schema version.")
        return cls(data["name"], data["feed_network_id"],
                   data["wax_material_id"], data["rheology_model_id"],
                   data["process_recipe_id"],
                   MeshSpecification.from_dict(data["mesh"]),
                   [FlowBoundaryCondition.from_dict(b) for b in data["boundaries"]],
                   data["request_id"], data["revision"],
                   data.get("geometry_document_ref", ""),
                   data.get("geometry_object_refs", []),
                   data.get("solver_preferences", {}), data.get("metadata", {}))

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))
