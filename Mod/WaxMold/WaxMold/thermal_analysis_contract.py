"""Validated, solver-neutral contract for transient thermal analyses.

This module defines inputs only; it does not claim to solve the heat equation.
All material properties and boundary values must be supplied with provenance.
"""
from dataclasses import dataclass, field
import hashlib
import json
import math
import uuid

from .units import Quantity
from .solver_interface import ThermalBoundary

THERMAL_ANALYSIS_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class InitialTemperatureRegion:
    geometry_tag: str
    temperature: Quantity

    def __post_init__(self):
        if not str(self.geometry_tag).strip():
            raise ValueError("Initial-temperature region requires a geometry tag.")
        if not isinstance(self.temperature, Quantity) or self.temperature.dimension != "temperature":
            raise ValueError("Initial temperature must be a temperature quantity.")

    def to_dict(self):
        return {"geometry_tag": self.geometry_tag, "temperature": self.temperature.to_dict()}

    @classmethod
    def from_dict(cls, data):
        return cls(data["geometry_tag"], Quantity.from_dict(data["temperature"]))


@dataclass(frozen=True)
class ThermalBoundaryCondition:
    name: str
    geometry_tag: str
    condition: ThermalBoundary

    def __post_init__(self):
        if not str(self.name).strip() or not str(self.geometry_tag).strip():
            raise ValueError("Thermal boundary name and geometry tag are required.")
        if not isinstance(self.condition, ThermalBoundary):
            raise TypeError("condition must be a ThermalBoundary.")

    def to_dict(self):
        return {"name": self.name, "geometry_tag": self.geometry_tag, "condition": self.condition.to_dict()}

    @classmethod
    def from_dict(cls, data):
        return cls(data["name"], data["geometry_tag"], ThermalBoundary.from_dict(data["condition"]))


@dataclass(frozen=True)
class ThermalMaterialRegion:
    """Explicit material-property assignment for one CAD/mesh region identifier."""
    geometry_tag: str
    material_id: str
    enthalpy_model_id: str
    conductivity_model_id: str
    density: Quantity

    def __post_init__(self):
        for name in ("geometry_tag", "material_id", "enthalpy_model_id", "conductivity_model_id"):
            if not str(getattr(self, name)).strip():
                raise ValueError(name + " is required for a thermal material region.")
        if not isinstance(self.density, Quantity) or self.density.dimension != "density" or self.density.base_value <= 0.0:
            raise ValueError("Thermal material-region density must be a positive kg/m3 quantity.")

    def to_dict(self):
        return {"geometry_tag": self.geometry_tag, "material_id": self.material_id,
                "enthalpy_model_id": self.enthalpy_model_id,
                "conductivity_model_id": self.conductivity_model_id,
                "density": self.density.to_dict()}

    @classmethod
    def from_dict(cls, data):
        return cls(data["geometry_tag"], data["material_id"], data["enthalpy_model_id"],
                   data["conductivity_model_id"], Quantity.from_dict(data["density"]))


@dataclass(frozen=True)
class ThermalContactInterface:
    """Geometry-level contact definition; mesh-face resolution is a separate adapter step."""
    name: str
    side_a_geometry_tag: str
    side_b_geometry_tag: str
    coordinate_tolerance: Quantity
    conductance: Quantity = None
    conductance_model_id: str = ""
    side_a_surface_group: str = ""
    side_b_surface_group: str = ""
    contact_mode: str = "finite_resistance"

    def __post_init__(self):
        if not str(self.name).strip() or not str(self.side_a_geometry_tag).strip() or not str(self.side_b_geometry_tag).strip():
            raise ValueError("Contact name and both geometry-side tags are required.")
        if self.side_a_geometry_tag == self.side_b_geometry_tag:
            raise ValueError("Contact sides must reference distinct geometry regions.")
        if bool(str(self.side_a_surface_group).strip()) != bool(str(self.side_b_surface_group).strip()):
            raise ValueError("Specify both contact surface-group names or neither.")
        if not isinstance(self.coordinate_tolerance, Quantity) or self.coordinate_tolerance.dimension != "length" or self.coordinate_tolerance.base_value <= 0.0:
            raise ValueError("Contact coordinate tolerance must be a positive length quantity.")
        if self.contact_mode not in ("perfect_bonded", "finite_resistance", "undefined"):
            raise ValueError("Contact mode must be perfect_bonded, finite_resistance or undefined.")
        has_constant = self.conductance is not None
        has_model = bool(str(self.conductance_model_id).strip())
        if self.contact_mode == "finite_resistance":
            if has_constant == has_model:
                raise ValueError("Finite-resistance contact requires exactly one conductance or model ID.")
            if has_constant and (not isinstance(self.conductance, Quantity)
                                 or self.conductance.dimension != "heat_transfer_coefficient"
                                 or self.conductance.base_value <= 0.0):
                raise ValueError("Constant contact conductance must be positive W/(m2.K).")
        elif has_constant or has_model:
            raise ValueError("Perfect-bonded and undefined contacts cannot carry a conductance definition.")

    def to_dict(self):
        return {"name": self.name, "side_a_geometry_tag": self.side_a_geometry_tag,
                "side_b_geometry_tag": self.side_b_geometry_tag,
                "coordinate_tolerance": self.coordinate_tolerance.to_dict(),
                "conductance": self.conductance.to_dict() if self.conductance else None,
                "conductance_model_id": self.conductance_model_id,
                "side_a_surface_group": self.side_a_surface_group,
                "side_b_surface_group": self.side_b_surface_group,
                "contact_mode": self.contact_mode}

    @classmethod
    def from_dict(cls, data):
        return cls(data["name"], data["side_a_geometry_tag"], data["side_b_geometry_tag"],
                   Quantity.from_dict(data["coordinate_tolerance"]),
                   Quantity.from_dict(data["conductance"]) if data.get("conductance") else None,
                   data.get("conductance_model_id", ""),
                   data.get("side_a_surface_group", ""),
                   data.get("side_b_surface_group", ""),
                   data.get("contact_mode", "finite_resistance"))


@dataclass(frozen=True)
class ThermalTimeControl:
    end_time: Quantity
    time_step: Quantity
    output_interval: Quantity
    minimum_time_step: Quantity = None
    maximum_time_step: Quantity = None
    adaptive: bool = False
    absolute_temperature_tolerance: Quantity = None
    relative_temperature_tolerance: float = 1e-4
    safety_factor: float = 0.9
    maximum_growth: float = 2.0
    minimum_shrink: float = 0.2
    maximum_rejections: int = 12
    maximum_steps: int = 100000

    def __post_init__(self):
        values = (("end_time", self.end_time), ("time_step", self.time_step),
                  ("output_interval", self.output_interval))
        for name, value in values:
            if not isinstance(value, Quantity) or value.dimension != "time" or not math.isfinite(value.base_value) or value.base_value <= 0:
                raise ValueError(name + " must be a finite positive time quantity.")
        if self.output_interval.base_value > self.end_time.base_value:
            raise ValueError("Output interval cannot exceed analysis end time.")
        for name, value in (("minimum_time_step", self.minimum_time_step),
                            ("maximum_time_step", self.maximum_time_step)):
            if value is not None and (not isinstance(value, Quantity) or value.dimension != "time"
                                      or not math.isfinite(value.base_value) or value.base_value <= 0):
                raise ValueError(name + " must be a finite positive time quantity.")
        if self.minimum_time_step is not None and self.minimum_time_step.base_value > self.time_step.base_value:
            raise ValueError("Minimum time step cannot exceed nominal time step.")
        if self.maximum_time_step is not None and self.maximum_time_step.base_value < self.time_step.base_value:
            raise ValueError("Maximum time step cannot be below nominal time step.")
        if self.minimum_time_step and self.maximum_time_step and self.minimum_time_step.base_value > self.maximum_time_step.base_value:
            raise ValueError("Minimum time step exceeds maximum time step.")
        if not isinstance(self.adaptive, bool):
            raise TypeError("adaptive must be a boolean.")
        if self.adaptive and (self.minimum_time_step is None or self.maximum_time_step is None):
            raise ValueError("Adaptive stepping requires explicit minimum and maximum time steps.")
        tolerance = self.absolute_temperature_tolerance
        if tolerance is not None and (not isinstance(tolerance, Quantity)
                or tolerance.dimension != "temperature" or tolerance.unit != "K"
                or not math.isfinite(tolerance.base_value) or tolerance.base_value <= 0.0):
            raise ValueError("Absolute temperature tolerance must be a finite positive temperature difference in kelvin (K).")
        relative = float(self.relative_temperature_tolerance)
        if not math.isfinite(relative) or relative < 0.0 or relative > 1.0:
            raise ValueError("Relative temperature tolerance must be finite and non-negative.")
        if tolerance is None and relative <= 0.0:
            raise ValueError("At least one adaptive temperature tolerance must be positive.")
        for name, value, lower, upper, lower_open in (
                ("safety_factor", self.safety_factor, 0.05, 1.0, True),
                ("maximum_growth", self.maximum_growth, 1.0, 10.0, True),
                ("minimum_shrink", self.minimum_shrink, 0.01, 1.0, True)):
            number = float(value)
            invalid = (number <= lower if lower_open else number < lower) or number > upper
            if name == "minimum_shrink":
                invalid = invalid or number >= 1.0
            if not math.isfinite(number) or invalid:
                raise ValueError(name + " is outside its stable controller range.")
        if isinstance(self.maximum_rejections, bool) or int(self.maximum_rejections) != self.maximum_rejections or self.maximum_rejections < 1:
            raise ValueError("Maximum rejected-step count must be a positive integer.")
        if isinstance(self.maximum_steps, bool) or int(self.maximum_steps) != self.maximum_steps or self.maximum_steps < 1:
            raise ValueError("Maximum step count must be a positive integer.")
        object.__setattr__(self, "relative_temperature_tolerance", relative)
        object.__setattr__(self, "safety_factor", float(self.safety_factor))
        object.__setattr__(self, "maximum_growth", float(self.maximum_growth))
        object.__setattr__(self, "minimum_shrink", float(self.minimum_shrink))

    def to_dict(self):
        return {"end_time": self.end_time.to_dict(), "time_step": self.time_step.to_dict(),
                "output_interval": self.output_interval.to_dict(),
                "minimum_time_step": self.minimum_time_step.to_dict() if self.minimum_time_step else None,
                "maximum_time_step": self.maximum_time_step.to_dict() if self.maximum_time_step else None,
                "adaptive": self.adaptive,
                "absolute_temperature_tolerance": self.absolute_temperature_tolerance.to_dict()
                    if self.absolute_temperature_tolerance else None,
                "relative_temperature_tolerance": self.relative_temperature_tolerance,
                "safety_factor": self.safety_factor, "maximum_growth": self.maximum_growth,
                "minimum_shrink": self.minimum_shrink, "maximum_rejections": self.maximum_rejections,
                "maximum_steps": self.maximum_steps}

    @classmethod
    def from_dict(cls, data):
        return cls(Quantity.from_dict(data["end_time"]), Quantity.from_dict(data["time_step"]),
                   Quantity.from_dict(data["output_interval"]),
                   Quantity.from_dict(data["minimum_time_step"]) if data.get("minimum_time_step") else None,
                   Quantity.from_dict(data["maximum_time_step"]) if data.get("maximum_time_step") else None,
                   data.get("adaptive", False),
                   Quantity.from_dict(data["absolute_temperature_tolerance"])
                       if data.get("absolute_temperature_tolerance") else None,
                   data.get("relative_temperature_tolerance", 1e-4),
                   data.get("safety_factor", 0.9), data.get("maximum_growth", 2.0),
                   data.get("minimum_shrink", 0.2), data.get("maximum_rejections", 12),
                   data.get("maximum_steps", 100000))


@dataclass(frozen=True)
class TransientThermalAnalysisRequest:
    name: str
    mesh_artifact_uri: str
    mesh_checksum_sha256: str
    coordinate_unit: str
    material_id: str
    enthalpy_model_id: str
    conductivity_model_id: str
    density: Quantity
    initial_conditions: tuple
    boundaries: tuple
    time_control: ThermalTimeControl
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    revision: int = 1
    geometry_document_ref: str = ""
    geometry_object_refs: tuple = ()
    solver_preferences: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)
    material_regions: tuple = ()
    contact_interfaces: tuple = ()

    def __post_init__(self):
        for name in ("name", "mesh_artifact_uri", "material_id", "enthalpy_model_id", "conductivity_model_id", "request_id"):
            if not str(getattr(self, name)).strip():
                raise ValueError(name + " is required.")
        if len(self.mesh_checksum_sha256) != 64 or any(c not in "0123456789abcdefABCDEF" for c in self.mesh_checksum_sha256):
            raise ValueError("Mesh checksum must be a SHA-256 hexadecimal digest.")
        if self.coordinate_unit not in ("m", "cm", "mm", "um", "in"):
            raise ValueError("Unsupported mesh coordinate unit.")
        if isinstance(self.revision, bool) or int(self.revision) != self.revision or self.revision < 1:
            raise ValueError("Revision must be a positive integer.")
        if not isinstance(self.density, Quantity) or self.density.dimension != "density" or self.density.base_value <= 0:
            raise ValueError("Material density must be a positive density quantity.")
        if not isinstance(self.time_control, ThermalTimeControl):
            raise TypeError("A ThermalTimeControl is required.")
        initial = tuple(self.initial_conditions)
        boundaries = tuple(self.boundaries)
        material_regions = tuple(self.material_regions)
        contact_interfaces = tuple(self.contact_interfaces)
        if any(not isinstance(x, ThermalContactInterface) for x in contact_interfaces):
            raise TypeError("contact_interfaces must contain ThermalContactInterface records.")
        if any(not isinstance(x, ThermalMaterialRegion) for x in material_regions):
            raise TypeError("material_regions must contain ThermalMaterialRegion records.")
        if not initial or any(not isinstance(x, InitialTemperatureRegion) for x in initial):
            raise ValueError("At least one valid initial-temperature region is required.")
        if not boundaries or any(not isinstance(x, ThermalBoundaryCondition) for x in boundaries):
            raise ValueError("At least one valid thermal boundary condition is required.")
        initial_tags = [x.geometry_tag for x in initial]
        boundary_names = [x.name for x in boundaries]
        boundary_tags = [x.geometry_tag for x in boundaries]
        if len(initial_tags) != len(set(initial_tags)):
            raise ValueError("Initial-temperature geometry regions must be unique.")
        if len(boundary_names) != len(set(boundary_names)) or len(boundary_tags) != len(set(boundary_tags)):
            raise ValueError("Thermal boundary names and geometry tags must be unique.")
        material_tags = [x.geometry_tag for x in material_regions]
        if len(material_tags) != len(set(material_tags)):
            raise ValueError("Thermal material-region geometry tags must be unique.")
        contact_names = [x.name for x in contact_interfaces]
        if len(contact_names) != len(set(contact_names)):
            raise ValueError("Contact interface names must be unique.")
        if any(not str(x).strip() for x in self.geometry_object_refs):
            raise ValueError("Geometry object references cannot be empty.")
        object.__setattr__(self, "initial_conditions", initial)
        object.__setattr__(self, "boundaries", boundaries)
        object.__setattr__(self, "material_regions", material_regions)
        object.__setattr__(self, "contact_interfaces", contact_interfaces)
        object.__setattr__(self, "geometry_object_refs", tuple(self.geometry_object_refs))

    def to_dict(self):
        return {"schema_version": THERMAL_ANALYSIS_SCHEMA_VERSION, "request_id": self.request_id,
                "revision": self.revision, "name": self.name, "mesh_artifact_uri": self.mesh_artifact_uri,
                "mesh_checksum_sha256": self.mesh_checksum_sha256, "coordinate_unit": self.coordinate_unit,
                "material_id": self.material_id, "enthalpy_model_id": self.enthalpy_model_id,
                "conductivity_model_id": self.conductivity_model_id, "density": self.density.to_dict(),
                "initial_conditions": [x.to_dict() for x in self.initial_conditions],
                "boundaries": [x.to_dict() for x in self.boundaries], "time_control": self.time_control.to_dict(),
                "geometry_document_ref": self.geometry_document_ref, "geometry_object_refs": list(self.geometry_object_refs),
                "solver_preferences": dict(self.solver_preferences), "metadata": dict(self.metadata),
                "material_regions": [x.to_dict() for x in self.material_regions],
                "contact_interfaces": [x.to_dict() for x in self.contact_interfaces]}

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, indent=indent, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != THERMAL_ANALYSIS_SCHEMA_VERSION:
            raise ValueError("Unsupported thermal analysis schema version.")
        return cls(data["name"], data["mesh_artifact_uri"], data["mesh_checksum_sha256"],
                   data["coordinate_unit"], data["material_id"], data["enthalpy_model_id"],
                   data["conductivity_model_id"], Quantity.from_dict(data["density"]),
                   tuple(InitialTemperatureRegion.from_dict(x) for x in data["initial_conditions"]),
                   tuple(ThermalBoundaryCondition.from_dict(x) for x in data["boundaries"]),
                   ThermalTimeControl.from_dict(data["time_control"]), data["request_id"],
                   data["revision"], data.get("geometry_document_ref", ""),
                   tuple(data.get("geometry_object_refs", [])), data.get("solver_preferences", {}),
                   data.get("metadata", {}),
                   tuple(ThermalMaterialRegion.from_dict(x) for x in data.get("material_regions", [])),
                   tuple(ThermalContactInterface.from_dict(x) for x in data.get("contact_interfaces", [])))

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))

    def input_manifest(self):
        return {"request_id": self.request_id, "revision": self.revision,
                "mesh_artifact_uri": self.mesh_artifact_uri, "mesh_checksum_sha256": self.mesh_checksum_sha256,
                "material_id": self.material_id, "enthalpy_model_id": self.enthalpy_model_id,
                "conductivity_model_id": self.conductivity_model_id,
                "boundary_count": len(self.boundaries), "initial_region_count": len(self.initial_conditions),
                "material_region_count": len(self.material_regions),
                "contact_interface_count": len(self.contact_interfaces),
                "time_control": self.time_control.to_dict(), "status": "inputs_declared_not_solved"}