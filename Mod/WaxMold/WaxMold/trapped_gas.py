"""Sealed ideal-gas compression screening for isolated wax-mold pockets."""
from dataclasses import dataclass
import math

from .units import Quantity


@dataclass(frozen=True)
class TrappedGasInitialState:
    compartment_id: str
    initial_absolute_pressure: Quantity
    initial_volume: Quantity
    gas_temperature: Quantity
    gas_specific_gas_constant_J_kg_K: float
    polytropic_exponent: float = 1.0
    source: str = ""
    provenance: str = "user_entered"

    def __post_init__(self):
        if not str(self.compartment_id).strip():
            raise ValueError("Trapped gas compartment ID is required.")
        if (not isinstance(self.initial_absolute_pressure, Quantity) or
                self.initial_absolute_pressure.dimension != "pressure" or
                self.initial_absolute_pressure.to("Pa").value <= 0):
            raise ValueError("Initial gas pressure must be positive absolute pressure.")
        if (not isinstance(self.initial_volume, Quantity) or
                self.initial_volume.dimension != "volume" or
                self.initial_volume.to("m3").value <= 0):
            raise ValueError("Initial gas volume must be positive.")
        if (not isinstance(self.gas_temperature, Quantity) or
                self.gas_temperature.dimension != "temperature" or
                self.gas_temperature.to("K").value <= 0):
            raise ValueError("Gas temperature must be positive absolute temperature.")
        gas_r = float(self.gas_specific_gas_constant_J_kg_K)
        exponent = float(self.polytropic_exponent)
        if not math.isfinite(gas_r) or gas_r <= 0:
            raise ValueError("Gas specific gas constant must be finite and positive.")
        if not math.isfinite(exponent) or exponent < 1.0:
            raise ValueError("Polytropic exponent must be finite and >= 1.")
        if not str(self.source).strip():
            raise ValueError("Gas-state source/provenance reference is required.")
        if not str(self.provenance).strip():
            raise ValueError("Gas-state provenance classification is required.")
        object.__setattr__(self, "gas_specific_gas_constant_J_kg_K", gas_r)
        object.__setattr__(self, "polytropic_exponent", exponent)

    @property
    def initial_mass_kg(self):
        return (
            self.initial_absolute_pressure.to("Pa").value *
            self.initial_volume.to("m3").value /
            (self.gas_specific_gas_constant_J_kg_K *
             self.gas_temperature.to("K").value))

    def to_dict(self):
        return {
            "compartment_id": self.compartment_id,
            "initial_absolute_pressure": self.initial_absolute_pressure.to_dict(),
            "initial_volume": self.initial_volume.to_dict(),
            "gas_temperature": self.gas_temperature.to_dict(),
            "gas_specific_gas_constant_J_kg_K":
                self.gas_specific_gas_constant_J_kg_K,
            "polytropic_exponent": self.polytropic_exponent,
            "initial_mass_kg": self.initial_mass_kg,
            "source": self.source,
            "provenance": self.provenance,
        }


@dataclass(frozen=True)
class TrappedGasCompressionResult:
    compartment_id: str
    initial_absolute_pressure_Pa: float
    current_absolute_pressure_Pa: float
    gauge_pressure_rise_Pa: float
    initial_volume_m3: float
    current_volume_m3: float
    compression_ratio: float
    gas_mass_kg: float
    gas_temperature_K: float
    specific_gas_constant_J_kg_K: float
    polytropic_exponent: float
    compression_work_J: float
    status: str
    warnings: tuple
    provenance: dict

    def to_dict(self):
        return {
            "compartment_id": self.compartment_id,
            "initial_absolute_pressure_Pa": self.initial_absolute_pressure_Pa,
            "current_absolute_pressure_Pa": self.current_absolute_pressure_Pa,
            "gauge_pressure_rise_Pa": self.gauge_pressure_rise_Pa,
            "initial_volume_m3": self.initial_volume_m3,
            "current_volume_m3": self.current_volume_m3,
            "compression_ratio": self.compression_ratio,
            "gas_mass_kg": self.gas_mass_kg,
            "gas_temperature_K": self.gas_temperature_K,
            "specific_gas_constant_J_kg_K": self.specific_gas_constant_J_kg_K,
            "polytropic_exponent": self.polytropic_exponent,
            "compression_work_J": self.compression_work_J,
            "status": self.status,
            "warnings": list(self.warnings),
            "provenance": dict(self.provenance),
            "evidence": "sealed_gas_polytropic_compression_screening_not_coupled_transient_solution",
        }


def evaluate_trapped_gas_compression(initial_state, current_volume):
    """Evaluate pV^n=constant for a fixed-mass sealed gas compartment."""
    if not isinstance(initial_state, TrappedGasInitialState):
        raise TypeError("initial_state must be a TrappedGasInitialState.")
    if not isinstance(current_volume, Quantity) or current_volume.dimension != "volume":
        raise TypeError("current_volume must be a volume Quantity.")
    v0 = initial_state.initial_volume.to("m3").value
    v = current_volume.to("m3").value
    if not math.isfinite(v) or v <= 0:
        raise ValueError("Current trapped-gas volume must be finite and positive.")
    if v > v0 * (1.0 + 1e-12):
        raise ValueError("Current gas volume cannot exceed its initial sealed volume.")
    v = min(v, v0)
    ratio = v0 / v
    p0 = initial_state.initial_absolute_pressure.to("Pa").value
    exponent = initial_state.polytropic_exponent
    pressure = p0 * ratio ** exponent
    if exponent == 1.0:
        work = p0 * v0 * math.log(ratio)
    else:
        work = p0 * v0 * (ratio ** (exponent - 1.0) - 1.0) / (
            exponent - 1.0)
    if not all(math.isfinite(value) for value in (pressure, work)):
        raise ValueError("Trapped-gas compression exceeded finite numerical range.")
    return TrappedGasCompressionResult(
        initial_state.compartment_id, p0, pressure, pressure - p0,
        v0, v, ratio, initial_state.initial_mass_kg,
        initial_state.gas_temperature.to("K").value,
        initial_state.gas_specific_gas_constant_J_kg_K, exponent, work,
        "screening_estimate",
        (
            "Fixed gas mass in a sealed compartment; no leakage or dissolution.",
            "Pressure follows the caller-declared polytropic law p*V^n=constant.",
            "Gas temperature is not solved; the polytropic exponent is an explicit model input.",
            "No gas-pocket topology changes, inter-compartment transfer or moving-front coupling are performed.",
            "Initial volume must include the full physically connected gas cavity, not only a feed-segment estimate.",
        ),
        {
            "initial_state": initial_state.to_dict(),
            "current_volume": current_volume.to_dict(),
            "model": "polytropic_fixed_mass",
        },
    )
