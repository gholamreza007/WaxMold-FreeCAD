"""Unit-safe physical quantities for WaxMold's engineering core.

The registry is intentionally explicit. Unknown symbols and incompatible dimensions
are errors; no implicit unit guessing is performed.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class UnitDefinition:
    symbol: str
    dimension: str
    scale: float
    offset: float = 0.0

    def to_base(self, value):
        return float(value) * self.scale + self.offset

    def from_base(self, value):
        return (float(value) - self.offset) / self.scale


_UNITS = (
    UnitDefinition("1", "dimensionless", 1.0),
    UnitDefinition("m", "length", 1.0),
    UnitDefinition("cm", "length", 0.01),
    UnitDefinition("mm", "length", 0.001),
    UnitDefinition("um", "length", 1e-6),
    UnitDefinition("in", "length", 0.0254),
    UnitDefinition("m2", "area", 1.0),
    UnitDefinition("cm2", "area", 1e-4),
    UnitDefinition("mm2", "area", 1e-6),
    UnitDefinition("m3", "volume", 1.0),
    UnitDefinition("L", "volume", 1e-3),
    UnitDefinition("cm3", "volume", 1e-6),
    UnitDefinition("mm3", "volume", 1e-9),
    UnitDefinition("kg", "mass", 1.0),
    UnitDefinition("g", "mass", 1e-3),
    UnitDefinition("mg", "mass", 1e-6),
    UnitDefinition("s", "time", 1.0),
    UnitDefinition("min", "time", 60.0),
    UnitDefinition("h", "time", 3600.0),
    UnitDefinition("K", "temperature", 1.0),
    UnitDefinition("degC", "temperature", 1.0, 273.15),
    UnitDefinition("Pa", "pressure", 1.0),
    UnitDefinition("kPa", "pressure", 1e3),
    UnitDefinition("MPa", "pressure", 1e6),
    UnitDefinition("bar", "pressure", 1e5),
    UnitDefinition("kg/m3", "density", 1.0),
    UnitDefinition("g/cm3", "density", 1e3),
    UnitDefinition("1/s", "shear_rate", 1.0),
    UnitDefinition("Pa.s", "dynamic_viscosity", 1.0),
    UnitDefinition("mPa.s", "dynamic_viscosity", 1e-3),
    UnitDefinition("J", "energy", 1.0),
    UnitDefinition("kJ", "energy", 1e3),
    UnitDefinition("W", "power", 1.0),
    UnitDefinition("kW", "power", 1e3),
    UnitDefinition("m/s", "velocity", 1.0),
    UnitDefinition("mm/s", "velocity", 1e-3),
    UnitDefinition("rad", "angle", 1.0),
    UnitDefinition("deg", "angle", math.pi / 180.0),
    UnitDefinition("N", "force", 1.0),
    UnitDefinition("kN", "force", 1e3),
    UnitDefinition("N.m", "torque", 1.0),
    UnitDefinition("kg/s", "mass_flow", 1.0),
    UnitDefinition("g/s", "mass_flow", 1e-3),
    UnitDefinition("m3/s", "volumetric_flow", 1.0),
    UnitDefinition("L/min", "volumetric_flow", 1e-3 / 60.0),
    UnitDefinition("W/(m.K)", "thermal_conductivity", 1.0),
    UnitDefinition("W/(m2.K)", "heat_transfer_coefficient", 1.0),
    UnitDefinition("W/m2", "heat_flux", 1.0),
    UnitDefinition("J/(kg.K)", "specific_heat_capacity", 1.0),
    UnitDefinition("J/kg", "specific_energy", 1.0),
    UnitDefinition("m2/s", "thermal_diffusivity", 1.0),
    UnitDefinition("1/K", "thermal_expansion_coefficient", 1.0),
    UnitDefinition("1/degC", "thermal_expansion_coefficient", 1.0),
)

UNIT_REGISTRY = {unit.symbol: unit for unit in _UNITS}


def get_unit(symbol):
    try:
        return UNIT_REGISTRY[str(symbol)]
    except KeyError:
        raise ValueError("Unsupported unit: {!r}".format(symbol))


@dataclass(frozen=True)
class Quantity:
    """A scalar physical quantity with an explicit unit."""
    value: float
    unit: str

    def __post_init__(self):
        value = float(self.value)
        definition = get_unit(self.unit)
        if not math.isfinite(value):
            raise ValueError("Quantity value must be finite.")
        if definition.dimension == "temperature" and definition.to_base(value) < 0.0:
            raise ValueError("Absolute temperature cannot be below 0 K.")
        object.__setattr__(self, "value", value)

    @property
    def dimension(self):
        return get_unit(self.unit).dimension

    @property
    def base_value(self):
        return get_unit(self.unit).to_base(self.value)

    def to(self, target_unit):
        target = get_unit(target_unit)
        if target.dimension != self.dimension:
            raise ValueError("Cannot convert {} to {}.".format(
                self.dimension, target.dimension))
        return Quantity(target.from_base(self.base_value), target_unit)

    def _compatible(self, other):
        if not isinstance(other, Quantity) or self.dimension != other.dimension:
            raise TypeError("Quantity operation requires matching dimensions.")

    def __add__(self, other):
        self._compatible(other)
        return Quantity(self.value + other.to(self.unit).value, self.unit)

    def __sub__(self, other):
        self._compatible(other)
        return Quantity(self.value - other.to(self.unit).value, self.unit)

    def to_dict(self):
        return {"value": self.value, "unit": self.unit}

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or not {"value", "unit"}.issubset(data):
            raise ValueError("Quantity data requires value and unit.")
        return cls(data["value"], data["unit"])


def convert(value, source_unit, target_unit):
    """Convert a numeric value between registered compatible units."""
    return Quantity(value, source_unit).to(target_unit).value
