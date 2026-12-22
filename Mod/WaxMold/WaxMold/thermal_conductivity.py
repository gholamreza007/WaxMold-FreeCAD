"""Traceable temperature-dependent isotropic thermal conductivity data."""
from dataclasses import dataclass
import json

from .engineering_data import DataStatus
from .units import Quantity

THERMAL_CONDUCTIVITY_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ConductivityPoint:
    temperature: Quantity
    conductivity: Quantity
    source: str
    status: DataStatus
    uncertainty: Quantity = None

    def __post_init__(self):
        if not isinstance(self.temperature, Quantity) or self.temperature.dimension != "temperature":
            raise ValueError("Conductivity temperature coordinate must be a temperature quantity.")
        if not isinstance(self.conductivity, Quantity) or self.conductivity.dimension != "thermal_conductivity" or self.conductivity.base_value <= 0:
            raise ValueError("Thermal conductivity must be a positive W/(m.K) quantity.")
        if not str(self.source).strip():
            raise ValueError("Every conductivity point requires a source.")
        if not isinstance(self.status, DataStatus):
            object.__setattr__(self, "status", DataStatus(self.status))
        if self.uncertainty is not None:
            if self.uncertainty.dimension != "thermal_conductivity" or self.uncertainty.base_value < 0:
                raise ValueError("Conductivity uncertainty must be nonnegative and dimensionally valid.")

    def to_dict(self):
        return {"temperature": self.temperature.to_dict(), "conductivity": self.conductivity.to_dict(),
                "source": self.source, "status": self.status.value,
                "uncertainty": self.uncertainty.to_dict() if self.uncertainty else None}

    @classmethod
    def from_dict(cls, data):
        return cls(Quantity.from_dict(data["temperature"]), Quantity.from_dict(data["conductivity"]),
                   data["source"], DataStatus(data["status"]),
                   Quantity.from_dict(data["uncertainty"]) if data.get("uncertainty") else None)


class ThermalConductivityModel:
    """Piecewise-linear scalar conductivity model; extrapolation is prohibited.

    This isotropic model does not represent tensor anisotropy, porosity, phase
    fraction, contact resistance or microstructure evolution.
    """
    def __init__(self, name, material_id, points, revision=1, material_grade="", material_condition="", model_id=""):
        self.name = str(name).strip()
        self.material_id = str(material_id).strip()
        self.points = tuple(sorted(points, key=lambda p: p.temperature.base_value))
        self.revision = int(revision)
        self.material_grade = str(material_grade)
        self.material_condition = str(material_condition)
        self.model_id = str(model_id).strip()
        if not self.name or not self.material_id:
            raise ValueError("Model name and material ID are required.")
        if self.revision < 1:
            raise ValueError("Revision must be positive.")
        if len(self.points) < 2 or any(not isinstance(p, ConductivityPoint) for p in self.points):
            raise ValueError("At least two valid conductivity points are required.")
        axis = [p.temperature.base_value for p in self.points]
        if len(axis) != len(set(axis)):
            raise ValueError("Duplicate conductivity temperatures are not allowed.")

    @property
    def temperature_range_K(self):
        return self.points[0].temperature.base_value, self.points[-1].temperature.base_value

    def conductivity_at(self, temperature):
        if not isinstance(temperature, Quantity) or temperature.dimension != "temperature":
            raise TypeError("Temperature must be a temperature Quantity.")
        t = temperature.base_value
        if t < self.temperature_range_K[0] or t > self.temperature_range_K[1]:
            raise ValueError("Temperature is outside supplied conductivity data; extrapolation is disabled.")
        for left, right in zip(self.points, self.points[1:]):
            x0, x1 = left.temperature.base_value, right.temperature.base_value
            if x0 <= t <= x1:
                fraction = (t - x0) / (x1 - x0)
                value = left.conductivity.base_value + fraction * (right.conductivity.base_value - left.conductivity.base_value)
                return Quantity(value, "W/(m.K)")
        return self.points[-1].conductivity.to("W/(m.K)")

    def to_dict(self):
        return {"schema_version": THERMAL_CONDUCTIVITY_SCHEMA_VERSION, "name": self.name,
                "material_id": self.material_id, "revision": self.revision, "model_id": self.model_id,
                "material_grade": self.material_grade, "material_condition": self.material_condition,
                "points": [p.to_dict() for p in self.points]}

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != THERMAL_CONDUCTIVITY_SCHEMA_VERSION:
            raise ValueError("Unsupported thermal conductivity schema version.")
        return cls(data["name"], data["material_id"],
                   [ConductivityPoint.from_dict(p) for p in data["points"]],
                   data.get("revision", 1), data.get("material_grade", ""),
                   data.get("material_condition", ""), data.get("model_id", ""))

    def to_json(self):
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))

    def provenance_summary(self):
        return {"material_id": self.material_id, "revision": self.revision,
                "sources": sorted({p.source for p in self.points}),
                "data_statuses": sorted({p.status.value for p in self.points}),
                "temperature_range_K": list(self.temperature_range_K),
                "model_assumption": "isotropic_scalar_conductivity", "extrapolation": "disabled"}