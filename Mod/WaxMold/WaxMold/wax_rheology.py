"""Traceable wax rheology data and bounded interpolation contracts.

This module stores measured/sourced viscosity data. It never invents missing
material properties and refuses extrapolation beyond the supplied data domain.
"""
from dataclasses import dataclass, field
from enum import Enum
import json
import math
import uuid

from .engineering_data import DataStatus
from .units import Quantity

RHEOLOGY_SCHEMA_VERSION = 1


class RheologyModelType(str, Enum):
    NEWTONIAN_TEMPERATURE_CURVE = "newtonian_temperature_curve"
    APPARENT_VISCOSITY_SURFACE = "apparent_viscosity_surface"


@dataclass(frozen=True)
class RheologyPoint:
    temperature: Quantity
    viscosity: Quantity
    source: str
    status: DataStatus
    shear_rate: Quantity = None
    uncertainty: Quantity = None
    notes: str = ""

    def __post_init__(self):
        if self.temperature.dimension != "temperature":
            raise ValueError("Rheology temperature must have temperature units.")
        if self.viscosity.dimension != "dynamic_viscosity" or self.viscosity.base_value <= 0:
            raise ValueError("Viscosity must be a positive dynamic-viscosity quantity.")
        if not str(self.source).strip():
            raise ValueError("Every rheology point requires provenance.")
        if not isinstance(self.status, DataStatus):
            object.__setattr__(self, "status", DataStatus(self.status))
        if self.shear_rate is not None:
            if self.shear_rate.dimension != "shear_rate" or self.shear_rate.base_value <= 0:
                raise ValueError("Shear rate must be positive and expressed in inverse seconds.")
        if self.uncertainty is not None:
            if self.uncertainty.dimension != "dynamic_viscosity":
                raise ValueError("Viscosity uncertainty has incompatible dimensions.")
            if self.uncertainty.base_value < 0:
                raise ValueError("Viscosity uncertainty cannot be negative.")

    def to_dict(self):
        return {
            "temperature": self.temperature.to_dict(),
            "viscosity": self.viscosity.to_dict(),
            "shear_rate": self.shear_rate.to_dict() if self.shear_rate else None,
            "uncertainty": self.uncertainty.to_dict() if self.uncertainty else None,
            "source": self.source, "status": self.status.value, "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            temperature=Quantity.from_dict(data["temperature"]),
            viscosity=Quantity.from_dict(data["viscosity"]),
            shear_rate=(Quantity.from_dict(data["shear_rate"])
                        if data.get("shear_rate") else None),
            uncertainty=(Quantity.from_dict(data["uncertainty"])
                         if data.get("uncertainty") else None),
            source=data["source"], status=DataStatus(data["status"]),
            notes=data.get("notes", ""),
        )


@dataclass
class WaxRheologyModel:
    name: str
    material_id: str
    model_type: RheologyModelType
    points: list
    model_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    revision: int = 1
    material_grade: str = ""
    material_condition: str = ""
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        if not str(self.name).strip() or not str(self.material_id).strip():
            raise ValueError("Rheology model name and material ID are required.")
        if not str(self.model_id).strip() or self.revision < 1:
            raise ValueError("Rheology model identity and positive revision are required.")
        if not isinstance(self.model_type, RheologyModelType):
            self.model_type = RheologyModelType(self.model_type)
        self.points = list(self.points)
        if not self.points or any(not isinstance(p, RheologyPoint) for p in self.points):
            raise ValueError("At least one valid rheology point is required.")
        if self.model_type == RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE:
            if any(p.shear_rate is not None for p in self.points):
                raise ValueError("Newtonian temperature curves must not contain shear-rate coordinates.")
            keys = [p.temperature.base_value for p in self.points]
            if len(keys) != len(set(keys)):
                raise ValueError("Duplicate temperatures in Newtonian curve.")
        else:
            if any(p.shear_rate is None for p in self.points):
                raise ValueError("Viscosity surfaces require shear rate at every point.")
            keys = [(p.temperature.base_value, p.shear_rate.base_value)
                    for p in self.points]
            if len(keys) != len(set(keys)):
                raise ValueError("Duplicate temperature/shear-rate coordinates.")
            temperatures = sorted({key[0] for key in keys})
            shear_rates = sorted({key[1] for key in keys})
            if len(temperatures) < 2 or len(shear_rates) < 2:
                raise ValueError("Viscosity surface requires at least two temperatures and shear rates.")
            if len(keys) != len(temperatures) * len(shear_rates):
                raise ValueError("Viscosity surface must contain a complete rectangular data grid.")

    @property
    def temperature_range_K(self):
        values = [p.temperature.base_value for p in self.points]
        return min(values), max(values)

    @property
    def shear_rate_range_1_s(self):
        values = [p.shear_rate.base_value for p in self.points if p.shear_rate]
        return (min(values), max(values)) if values else None

    @staticmethod
    def _bracket(axis, value, label):
        if value < axis[0] or value > axis[-1]:
            raise ValueError("{} is outside supplied data range; extrapolation is disabled.".format(label))
        if value in axis:
            return value, value
        for low, high in zip(axis, axis[1:]):
            if low < value < high:
                return low, high
        raise ValueError("Could not bracket {}.".format(label))

    @staticmethod
    def _linear(x, x0, x1, y0, y1):
        if x0 == x1:
            return y0
        fraction = (x - x0) / (x1 - x0)
        return y0 + fraction * (y1 - y0)

    def viscosity_at(self, temperature, shear_rate=None):
        """Return apparent viscosity as Pa.s; interpolate only inside measured bounds."""
        if temperature.dimension != "temperature":
            raise ValueError("Query temperature must have temperature units.")
        temp = temperature.base_value
        if self.model_type == RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE:
            if shear_rate is not None:
                raise ValueError("Do not provide shear rate for a Newtonian temperature curve.")
            ordered = sorted(self.points, key=lambda p: p.temperature.base_value)
            axis = [p.temperature.base_value for p in ordered]
            lo, hi = self._bracket(axis, temp, "Temperature")
            if lo == hi:
                return ordered[axis.index(lo)].viscosity.to("Pa.s")
            i0, i1 = axis.index(lo), axis.index(hi)
            value = self._linear(temp, lo, hi,
                                 ordered[i0].viscosity.base_value,
                                 ordered[i1].viscosity.base_value)
            return Quantity(value, "Pa.s")

        if shear_rate is None or shear_rate.dimension != "shear_rate" or shear_rate.base_value <= 0:
            raise ValueError("A positive shear-rate query in 1/s is required.")
        temperatures = sorted({p.temperature.base_value for p in self.points})
        rates = sorted({p.shear_rate.base_value for p in self.points})
        t0, t1 = self._bracket(temperatures, temp, "Temperature")
        q = shear_rate.base_value
        q0, q1 = self._bracket(rates, q, "Shear rate")
        grid = {(p.temperature.base_value, p.shear_rate.base_value):
                p.viscosity.base_value for p in self.points}
        logq = math.log(q)
        low_temp = self._linear(
            logq, math.log(q0), math.log(q1),
            grid[(t0, q0)], grid[(t0, q1)])
        if t0 == t1:
            return Quantity(low_temp, "Pa.s")
        high_temp = self._linear(
            logq, math.log(q0), math.log(q1),
            grid[(t1, q0)], grid[(t1, q1)])
        value = self._linear(temp, t0, t1, low_temp, high_temp)
        return Quantity(value, "Pa.s")

    def to_dict(self):
        return {
            "schema_version": RHEOLOGY_SCHEMA_VERSION,
            "model_id": self.model_id, "revision": self.revision,
            "name": self.name, "material_id": self.material_id,
            "material_grade": self.material_grade,
            "material_condition": self.material_condition,
            "model_type": self.model_type.value,
            "points": [point.to_dict() for point in self.points],
            "metadata": dict(self.metadata),
        }

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=True, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != RHEOLOGY_SCHEMA_VERSION:
            raise ValueError("Unsupported wax-rheology schema version.")
        return cls(
            name=data["name"], material_id=data["material_id"],
            model_type=data["model_type"],
            points=[RheologyPoint.from_dict(p) for p in data["points"]],
            model_id=data["model_id"], revision=data["revision"],
            material_grade=data.get("material_grade", ""),
            material_condition=data.get("material_condition", ""),
            metadata=dict(data.get("metadata", {})),
        )

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))
