"""Traceable temperature-dependent heat capacity and phase-change enthalpy models.

The model is deliberately data-driven: no material defaults are supplied. Heat
capacity is piecewise-linear and integrated exactly on each segment. Latent heat
is distributed linearly over an explicitly supplied solidus/liquidus interval.
"""
from dataclasses import dataclass
from enum import Enum
import json
import math

from .engineering_data import DataStatus
from .units import Quantity

THERMAL_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class HeatCapacityPoint:
    temperature: Quantity
    specific_heat: Quantity
    source: str
    status: DataStatus
    uncertainty: Quantity = None

    def __post_init__(self):
        if self.temperature.dimension != "temperature":
            raise ValueError("Temperature coordinate must have temperature units.")
        if self.specific_heat.dimension != "specific_heat_capacity" or self.specific_heat.base_value <= 0:
            raise ValueError("Specific heat capacity must be positive and dimensionally valid.")
        if not str(self.source).strip():
            raise ValueError("Every heat-capacity point requires a source.")
        if not isinstance(self.status, DataStatus):
            object.__setattr__(self, "status", DataStatus(self.status))
        if self.uncertainty is not None:
            if self.uncertainty.dimension != "specific_heat_capacity" or self.uncertainty.base_value < 0:
                raise ValueError("Heat-capacity uncertainty must be nonnegative and compatible.")

    def to_dict(self):
        return {"temperature": self.temperature.to_dict(),
                "specific_heat": self.specific_heat.to_dict(),
                "source": self.source, "status": self.status.value,
                "uncertainty": self.uncertainty.to_dict() if self.uncertainty else None}

    @classmethod
    def from_dict(cls, data):
        return cls(Quantity.from_dict(data["temperature"]),
                   Quantity.from_dict(data["specific_heat"]), data["source"],
                   DataStatus(data["status"]),
                   Quantity.from_dict(data["uncertainty"]) if data.get("uncertainty") else None)


@dataclass(frozen=True)
class PhaseChangeInterval:
    solidus: Quantity
    liquidus: Quantity
    latent_heat: Quantity
    source: str
    status: DataStatus

    def __post_init__(self):
        if self.solidus.dimension != "temperature" or self.liquidus.dimension != "temperature":
            raise ValueError("Solidus and liquidus must be temperatures.")
        if self.solidus.base_value >= self.liquidus.base_value:
            raise ValueError("Liquidus must be greater than solidus.")
        if self.latent_heat.dimension != "specific_energy" or self.latent_heat.base_value <= 0:
            raise ValueError("Latent heat must be a positive specific-energy quantity.")
        if not str(self.source).strip():
            raise ValueError("Phase-change data requires a source.")
        if not isinstance(self.status, DataStatus):
            object.__setattr__(self, "status", DataStatus(self.status))

    def to_dict(self):
        return {"solidus": self.solidus.to_dict(), "liquidus": self.liquidus.to_dict(),
                "latent_heat": self.latent_heat.to_dict(), "source": self.source,
                "status": self.status.value}

    @classmethod
    def from_dict(cls, data):
        return cls(Quantity.from_dict(data["solidus"]),
                   Quantity.from_dict(data["liquidus"]),
                   Quantity.from_dict(data["latent_heat"]), data["source"],
                   DataStatus(data["status"]))


class ThermalEnthalpyModel:
    """Specific enthalpy model with bounded cp(T) and optional phase change.

    Enthalpy is referenced to ``reference_temperature`` and returned in J/kg.
    Extrapolation is prohibited. The phase-change fraction is linear from
    solidus to liquidus; this is a declared engineering approximation, not a
    substitute for measured phase-fraction or multi-phase thermodynamics.
    """
    def __init__(self, name, material_id, heat_capacity_points,
                 reference_temperature, phase_change=None, revision=1,
                 material_grade="", material_condition="", model_id=""):
        self.name = str(name).strip()
        self.material_id = str(material_id).strip()
        self.points = tuple(sorted(heat_capacity_points, key=lambda p: p.temperature.base_value))
        self.reference_temperature = reference_temperature
        self.phase_change = phase_change
        self.revision = int(revision)
        self.material_grade = str(material_grade)
        self.material_condition = str(material_condition)
        self.model_id = str(model_id).strip()
        if not self.name or not self.material_id:
            raise ValueError("Model name and material ID are required.")
        if self.revision < 1:
            raise ValueError("Revision must be positive.")
        if len(self.points) < 2 or any(not isinstance(p, HeatCapacityPoint) for p in self.points):
            raise ValueError("At least two valid heat-capacity points are required.")
        temperatures = [p.temperature.base_value for p in self.points]
        if len(set(temperatures)) != len(temperatures):
            raise ValueError("Duplicate heat-capacity temperatures are not allowed.")
        if not isinstance(reference_temperature, Quantity) or reference_temperature.dimension != "temperature":
            raise ValueError("Reference temperature must be a temperature quantity.")
        if not temperatures[0] <= reference_temperature.base_value <= temperatures[-1]:
            raise ValueError("Reference temperature must lie inside the supplied cp(T) range.")
        if phase_change is not None:
            if not isinstance(phase_change, PhaseChangeInterval):
                raise TypeError("phase_change must be a PhaseChangeInterval.")
            if phase_change.solidus.base_value < temperatures[0] or phase_change.liquidus.base_value > temperatures[-1]:
                raise ValueError("Phase-change interval must lie inside the cp(T) data range.")

    @property
    def temperature_range_K(self):
        return (self.points[0].temperature.base_value, self.points[-1].temperature.base_value)

    def _cp(self, temperature_K):
        axis = [p.temperature.base_value for p in self.points]
        if temperature_K < axis[0] or temperature_K > axis[-1]:
            raise ValueError("Temperature is outside supplied cp(T) data; extrapolation is disabled.")
        for left, right in zip(self.points, self.points[1:]):
            x0, x1 = left.temperature.base_value, right.temperature.base_value
            if x0 <= temperature_K <= x1:
                f = (temperature_K - x0) / (x1 - x0)
                return left.specific_heat.base_value + f * (right.specific_heat.base_value - left.specific_heat.base_value)
        return self.points[-1].specific_heat.base_value

    def _sensible_enthalpy_from_first(self, temperature_K):
        axis = [p.temperature.base_value for p in self.points]
        if temperature_K < axis[0] or temperature_K > axis[-1]:
            raise ValueError("Temperature is outside supplied cp(T) data; extrapolation is disabled.")
        total = 0.0
        for left, right in zip(self.points, self.points[1:]):
            x0, x1 = left.temperature.base_value, right.temperature.base_value
            if temperature_K <= x0:
                break
            end = min(temperature_K, x1)
            width = end - x0
            if width > 0:
                slope = (right.specific_heat.base_value - left.specific_heat.base_value) / (x1 - x0)
                cp_end = left.specific_heat.base_value + slope * width
                total += 0.5 * (left.specific_heat.base_value + cp_end) * width
            if temperature_K <= x1:
                break
        return total

    def _latent_fraction(self, temperature_K):
        if self.phase_change is None:
            return 0.0
        s, l = self.phase_change.solidus.base_value, self.phase_change.liquidus.base_value
        return min(1.0, max(0.0, (temperature_K - s) / (l - s)))

    def _absolute_enthalpy(self, temperature_K):
        sensible = self._sensible_enthalpy_from_first(temperature_K)
        latent = (self.phase_change.latent_heat.base_value * self._latent_fraction(temperature_K)
                  if self.phase_change else 0.0)
        return sensible + latent

    def enthalpy_at(self, temperature):
        if not isinstance(temperature, Quantity) or temperature.dimension != "temperature":
            raise TypeError("enthalpy_at requires a temperature Quantity.")
        value = (self._absolute_enthalpy(temperature.base_value) -
                 self._absolute_enthalpy(self.reference_temperature.base_value))
        return Quantity(value, "J/kg")

    def apparent_specific_heat_at(self, temperature):
        if not isinstance(temperature, Quantity) or temperature.dimension != "temperature":
            raise TypeError("Temperature must be a Quantity.")
        t = temperature.base_value
        cp = self._cp(t)
        if self.phase_change and self.phase_change.solidus.base_value <= t <= self.phase_change.liquidus.base_value:
            cp += (self.phase_change.latent_heat.base_value /
                   (self.phase_change.liquidus.base_value - self.phase_change.solidus.base_value))
        return Quantity(cp, "J/(kg.K)")

    def temperature_at_enthalpy(self, enthalpy, tolerance=1e-8, max_iterations=200):
        if not isinstance(enthalpy, Quantity) or enthalpy.dimension != "specific_energy":
            raise TypeError("Enthalpy must be a specific-energy Quantity.")
        tolerance = float(tolerance)
        if not math.isfinite(tolerance) or tolerance <= 0:
            raise ValueError("Tolerance must be finite and positive.")
        if int(max_iterations) < 1:
            raise ValueError("max_iterations must be positive.")
        target = enthalpy.to("J/kg").base_value
        lo, hi = self.temperature_range_K
        h_lo = self.enthalpy_at(Quantity(lo, "K")).base_value
        h_hi = self.enthalpy_at(Quantity(hi, "K")).base_value
        if target < h_lo or target > h_hi:
            raise ValueError("Enthalpy is outside the invertible model range.")
        for _ in range(int(max_iterations)):
            mid = 0.5 * (lo + hi)
            h_mid = self.enthalpy_at(Quantity(mid, "K")).base_value
            if abs(h_mid - target) <= tolerance or (hi - lo) <= tolerance:
                return Quantity(mid, "K")
            if h_mid < target:
                lo = mid
            else:
                hi = mid
        raise RuntimeError("Enthalpy inversion did not converge within max_iterations.")

    def to_dict(self):
        return {"schema_version": THERMAL_SCHEMA_VERSION, "name": self.name,
                "material_id": self.material_id, "model_id": self.model_id,
                "revision": self.revision, "material_grade": self.material_grade,
                "material_condition": self.material_condition,
                "reference_temperature": self.reference_temperature.to_dict(),
                "heat_capacity_points": [p.to_dict() for p in self.points],
                "phase_change": self.phase_change.to_dict() if self.phase_change else None}

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != THERMAL_SCHEMA_VERSION:
            raise ValueError("Unsupported thermal enthalpy schema version.")
        return cls(data["name"], data["material_id"],
                   [HeatCapacityPoint.from_dict(p) for p in data["heat_capacity_points"]],
                   Quantity.from_dict(data["reference_temperature"]),
                   PhaseChangeInterval.from_dict(data["phase_change"]) if data.get("phase_change") else None,
                   data.get("revision", 1), data.get("material_grade", ""),
                   data.get("material_condition", ""), data.get("model_id", ""))

    def to_json(self):
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))

    def provenance_summary(self):
        statuses = sorted({p.status.value for p in self.points})
        sources = sorted({p.source for p in self.points})
        if self.phase_change:
            statuses.append(self.phase_change.status.value)
            sources.append(self.phase_change.source)
        return {"material_id": self.material_id, "revision": self.revision,
                "data_statuses": sorted(set(statuses)), "sources": sorted(set(sources)),
                "reference_temperature": self.reference_temperature.to_dict(),
                "extrapolation": "disabled",
                "phase_change_model": "linear_fraction_over_solidus_liquidus" if self.phase_change else "none"}