"""Isothermal compressible laminar gas flow through circular vent paths.

This module is a standalone vent-network primitive. It does not assume air
properties: viscosity, temperature, specific gas constant and outlet pressure
must be supplied with their provenance by the caller.
"""
from dataclasses import dataclass
import math

from .units import Quantity


@dataclass(frozen=True)
class VentDuct:
    length: Quantity
    diameter: Quantity

    def __post_init__(self):
        if not isinstance(self.length, Quantity) or self.length.dimension != "length":
            raise TypeError("Vent duct length must be a length Quantity.")
        if not isinstance(self.diameter, Quantity) or self.diameter.dimension != "length":
            raise TypeError("Vent duct diameter must be a length Quantity.")
        if self.length.to("m").value <= 0 or self.diameter.to("m").value <= 0:
            raise ValueError("Vent duct length and diameter must be positive.")

    def to_dict(self):
        return {"length": self.length.to_dict(), "diameter": self.diameter.to_dict()}


@dataclass(frozen=True)
class VentPath:
    path_id: str
    ducts: tuple

    def __post_init__(self):
        if not str(self.path_id).strip():
            raise ValueError("Vent path ID is required.")
        ducts = tuple(self.ducts)
        if not ducts or any(not isinstance(item, VentDuct) for item in ducts):
            raise ValueError("A vent path requires one or more VentDuct records.")
        object.__setattr__(self, "ducts", ducts)

    def resistance_factor(self, gas_dynamic_viscosity):
        """Return K=sum(256 mu L/(pi D^4)); p_in^2-p_out^2=K Q_in p_in."""
        mu = gas_dynamic_viscosity.to("Pa.s").value
        if not math.isfinite(mu) or mu <= 0:
            raise ValueError("Gas dynamic viscosity must be positive.")
        return math.fsum(
            256.0 * mu * duct.length.to("m").value /
            (math.pi * duct.diameter.to("m").value ** 4)
            for duct in self.ducts)

    def to_dict(self):
        return {"path_id": self.path_id,
                "ducts": [duct.to_dict() for duct in self.ducts]}


@dataclass(frozen=True)
class GasVentingResult:
    inlet_gauge_pressure_Pa: float
    inlet_absolute_pressure_Pa: float
    outlet_absolute_pressure_Pa: float
    required_inlet_volume_flow_m3_s: float
    path_volume_flows_m3_s: dict
    path_reynolds_numbers: dict
    flow_balance_residual_m3_s: float
    gas_temperature_K: float
    gas_dynamic_viscosity_Pa_s: float
    gas_specific_gas_constant_J_kg_K: float
    status: str
    warnings: tuple
    provenance: dict

    def to_dict(self):
        return {
            "inlet_gauge_pressure_Pa": self.inlet_gauge_pressure_Pa,
            "inlet_absolute_pressure_Pa": self.inlet_absolute_pressure_Pa,
            "outlet_absolute_pressure_Pa": self.outlet_absolute_pressure_Pa,
            "required_inlet_volume_flow_m3_s": self.required_inlet_volume_flow_m3_s,
            "path_volume_flows_m3_s": dict(self.path_volume_flows_m3_s),
            "path_reynolds_numbers": {
                key: list(values) for key, values in self.path_reynolds_numbers.items()},
            "flow_balance_residual_m3_s": self.flow_balance_residual_m3_s,
            "gas_temperature_K": self.gas_temperature_K,
            "gas_dynamic_viscosity_Pa_s": self.gas_dynamic_viscosity_Pa_s,
            "gas_specific_gas_constant_J_kg_K": self.gas_specific_gas_constant_J_kg_K,
            "status": self.status,
            "warnings": list(self.warnings),
            "provenance": dict(self.provenance),
            "evidence": "isothermal_ideal_gas_laminar_circular_vent_network_screening",
        }


def _path_flow_at_pressure(inlet_pressure, outlet_pressure, resistance_factor):
    if inlet_pressure <= outlet_pressure:
        return 0.0
    return ((inlet_pressure - outlet_pressure) *
            (inlet_pressure + outlet_pressure)) / (
                resistance_factor * inlet_pressure)


def solve_isothermal_vent_network(
        paths, required_inlet_volume_flow, gas_dynamic_viscosity,
        gas_temperature, gas_specific_gas_constant,
        outlet_absolute_pressure, pressure_tolerance_Pa=1e-3,
        maximum_iterations=200):
    """Find common vent-inlet pressure and parallel-path flow split.

    Flow is referenced to the common vent-network inlet pressure. Each path
    contains circular ducts in series, and all paths discharge to the same
    absolute outlet pressure. The ideal-gas relation is used to convert the
    pressure-squared compressible Poiseuille law to inlet volumetric flow.
    """
    paths = tuple(paths)
    if not paths or any(not isinstance(path, VentPath) for path in paths):
        raise ValueError("At least one valid VentPath is required.")
    if len({path.path_id for path in paths}) != len(paths):
        raise ValueError("Vent path IDs must be unique.")
    if not isinstance(required_inlet_volume_flow, Quantity) or required_inlet_volume_flow.dimension != "volumetric_flow":
        raise TypeError("Required gas flow must be a volumetric-flow Quantity.")
    q_required = required_inlet_volume_flow.to("m3/s").value
    if not math.isfinite(q_required) or q_required < 0:
        raise ValueError("Required gas flow must be finite and nonnegative.")
    if not isinstance(gas_dynamic_viscosity, Quantity) or gas_dynamic_viscosity.dimension != "dynamic_viscosity":
        raise TypeError("Gas dynamic viscosity must be a dynamic-viscosity Quantity.")
    mu = gas_dynamic_viscosity.to("Pa.s").value
    if not math.isfinite(mu) or mu <= 0:
        raise ValueError("Gas dynamic viscosity must be finite and positive.")
    if not isinstance(gas_temperature, Quantity) or gas_temperature.dimension != "temperature":
        raise TypeError("Gas temperature must be a temperature Quantity.")
    temp_k = gas_temperature.to("K").value
    if not math.isfinite(temp_k) or temp_k <= 0:
        raise ValueError("Gas temperature must be positive absolute temperature.")
    gas_r = float(gas_specific_gas_constant)
    if not math.isfinite(gas_r) or gas_r <= 0:
        raise ValueError("Gas specific gas constant must be finite and positive.")
    if not isinstance(outlet_absolute_pressure, Quantity) or outlet_absolute_pressure.dimension != "pressure":
        raise TypeError("Vent outlet pressure must be a pressure Quantity.")
    p_out = outlet_absolute_pressure.to("Pa").value
    if not math.isfinite(p_out) or p_out <= 0:
        raise ValueError("Vent outlet pressure must be positive absolute pressure.")
    tolerance = float(pressure_tolerance_Pa)
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("Pressure tolerance must be finite and positive.")
    if isinstance(maximum_iterations, bool) or not isinstance(maximum_iterations, int) or maximum_iterations < 1:
        raise ValueError("maximum_iterations must be a positive integer.")

    factors = {path.path_id: path.resistance_factor(gas_dynamic_viscosity)
               for path in paths}
    if q_required == 0:
        flows = {path.path_id: 0.0 for path in paths}
        p_in = p_out
        iterations = 0
    else:
        def total_flow(pressure):
            return math.fsum(
                _path_flow_at_pressure(pressure, p_out, factor)
                for factor in factors.values())

        low = p_out
        high = max(2.0 * p_out, p_out + 1.0)
        while total_flow(high) < q_required:
            high *= 2.0
            if not math.isfinite(high) or high > 1e12:
                raise RuntimeError("Unable to bracket vent pressure below 1e12 Pa.")
        flow_tolerance = max(1e-15, 1e-9 * q_required)
        iterations = 0
        while iterations < maximum_iterations:
            iterations += 1
            middle = 0.5 * (low + high)
            middle_flow = total_flow(middle)
            if middle_flow < q_required:
                low = middle
            else:
                high = middle
            if (high - low <= tolerance and
                    abs(middle_flow - q_required) <= flow_tolerance):
                break
        else:
            raise RuntimeError("Vent pressure solve did not converge.")
        p_in = 0.5 * (low + high)
        raw_flows = {
            path_id: _path_flow_at_pressure(p_in, p_out, factor)
            for path_id, factor in factors.items()}
        flows = raw_flows

    residual = math.fsum(flows.values()) - q_required
    if abs(residual) > max(1e-15, 1e-9 * max(q_required, 1e-30)):
        raise RuntimeError("Parallel vent-path flow balance failed.")
    path_reynolds = {}
    for path in paths:
        mass_flow = p_in * flows[path.path_id] / (gas_r * temp_k)
        values = [
            4.0 * mass_flow /
            (math.pi * mu * duct.diameter.to("m").value)
            for duct in path.ducts]
        path_reynolds[path.path_id] = values
    if any(value >= 2000.0 for values in path_reynolds.values()
           for value in values):
        raise ValueError(
            "Laminar vent model is invalid at Reynolds number >= 2000.")
    return GasVentingResult(
        p_in - p_out, p_in, p_out, q_required, flows, path_reynolds, residual,
        temp_k, mu, gas_r, "screening_estimate",
        (
            "Steady, isothermal, ideal-gas, laminar, fully developed flow in circular ducts.",
            "Ducts in each path are in series; declared paths are in parallel and share one outlet absolute pressure.",
            "No entrance, exit, bend, junction, porous-media, leakage, fouling or inertial losses are included.",
            "Gas properties are constant and supplied by the caller; no property-versus-pressure/temperature update is performed.",
            "Flow is reported at the common vent-network inlet pressure; local volumetric flow increases as gas pressure falls.",
            "The solver does not determine cavity gas topology or connect vent paths to moving wax fronts.",
        ),
        {
            "vent_paths": [path.to_dict() for path in paths],
            "required_inlet_volume_flow": required_inlet_volume_flow.to_dict(),
            "gas_dynamic_viscosity": gas_dynamic_viscosity.to_dict(),
            "gas_temperature": gas_temperature.to_dict(),
            "gas_specific_gas_constant_J_kg_K": gas_r,
            "outlet_absolute_pressure": outlet_absolute_pressure.to_dict(),
            "pressure_tolerance_Pa": tolerance,
            "maximum_iterations": maximum_iterations,
            "iterations": iterations,
        },
    )
