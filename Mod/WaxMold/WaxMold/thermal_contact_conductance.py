"""Traceable temperature-dependent thermal contact conductance models."""
from dataclasses import dataclass
import json

from .engineering_data import DataStatus
from .units import Quantity


THERMAL_CONTACT_CONDUCTANCE_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ContactConductancePoint:
    temperature: Quantity
    conductance: Quantity
    source: str
    status: DataStatus
    uncertainty: Quantity = None

    def __post_init__(self):
        if not isinstance(self.temperature, Quantity) or self.temperature.dimension != "temperature":
            raise ValueError("Contact temperature must be a temperature Quantity.")
        if (not isinstance(self.conductance, Quantity)
                or self.conductance.dimension != "heat_transfer_coefficient"
                or self.conductance.base_value <= 0.0):
            raise ValueError("Contact conductance must be a positive W/(m2.K) Quantity.")
        if not str(self.source).strip():
            raise ValueError("Every contact-conductance point requires a source.")
        if not isinstance(self.status, DataStatus):
            object.__setattr__(self, "status", DataStatus(self.status))
        if self.uncertainty is not None:
            if (not isinstance(self.uncertainty, Quantity)
                    or self.uncertainty.dimension != "heat_transfer_coefficient"
                    or self.uncertainty.base_value < 0.0):
                raise ValueError("Contact-conductance uncertainty must be nonnegative and dimensionally valid.")

    def to_dict(self):
        return {"temperature": self.temperature.to_dict(),
                "conductance": self.conductance.to_dict(), "source": self.source,
                "status": self.status.value,
                "uncertainty": self.uncertainty.to_dict() if self.uncertainty else None}

    @classmethod
    def from_dict(cls, data):
        return cls(Quantity.from_dict(data["temperature"]),
                   Quantity.from_dict(data["conductance"]), data["source"],
                   DataStatus(data["status"]),
                   Quantity.from_dict(data["uncertainty"]) if data.get("uncertainty") else None)


class ThermalContactConductanceModel:
    """Piecewise-linear h_c(T) model; values outside measured range are rejected."""
    def __init__(self, model_id, name, points, revision=1):
        self.model_id = str(model_id).strip()
        self.name = str(name).strip()
        self.points = tuple(sorted(points, key=lambda p: p.temperature.base_value))
        self.revision = int(revision)
        if not self.model_id or not self.name or self.revision < 1:
            raise ValueError("Contact model ID, name and positive revision are required.")
        if len(self.points) < 2 or any(not isinstance(p, ContactConductancePoint) for p in self.points):
            raise ValueError("At least two valid contact-conductance points are required.")
        axis = [p.temperature.base_value for p in self.points]
        if len(axis) != len(set(axis)):
            raise ValueError("Duplicate contact-model temperatures are not allowed.")

    @property
    def temperature_range_K(self):
        return self.points[0].temperature.base_value, self.points[-1].temperature.base_value

    def conductance_at(self, temperature):
        if not isinstance(temperature, Quantity) or temperature.dimension != "temperature":
            raise TypeError("Contact-model temperature must be a temperature Quantity.")
        value = temperature.base_value
        if value < self.temperature_range_K[0] or value > self.temperature_range_K[1]:
            raise ValueError("Temperature outside contact-conductance data; extrapolation is disabled.")
        for left, right in zip(self.points, self.points[1:]):
            x0, x1 = left.temperature.base_value, right.temperature.base_value
            if x0 <= value <= x1:
                fraction = (value - x0) / (x1 - x0)
                h0, h1 = left.conductance.base_value, right.conductance.base_value
                return Quantity(h0 + fraction * (h1 - h0), "W/(m2.K)")
        return self.points[-1].conductance.to("W/(m2.K)")

    def to_dict(self):
        return {"schema_version": THERMAL_CONTACT_CONDUCTANCE_SCHEMA_VERSION,
                "model_id": self.model_id, "name": self.name, "revision": self.revision,
                "points": [point.to_dict() for point in self.points]}

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != THERMAL_CONTACT_CONDUCTANCE_SCHEMA_VERSION:
            raise ValueError("Unsupported thermal contact conductance schema version.")
        return cls(data["model_id"], data["name"],
                   [ContactConductancePoint.from_dict(point) for point in data["points"]],
                   data.get("revision", 1))

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True,
                          indent=indent, allow_nan=False)

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))

    def provenance_summary(self):
        return {"model_id": self.model_id, "name": self.name, "revision": self.revision,
                "temperature_range_K": list(self.temperature_range_K),
                "sources": sorted(set(point.source for point in self.points)),
                "statuses": sorted(set(point.status.value for point in self.points))}
