"""Steady thermo-hydraulic coupling for a fully filled wax feed network.

This outer fixed-point coordinator couples the 1-D hydraulic network solve to
the 1-D enthalpy transport solve. It is not transient mold filling or 3-D CFD.
"""
from dataclasses import dataclass
import math

from .feed_network import FeedNetwork
from .feed_network_flow import solve_feed_network_flow
from .feed_network_thermal import solve_feed_network_thermal_transport
from .thermal_enthalpy import ThermalEnthalpyModel
from .wax_rheology import WaxRheologyModel
from .units import Quantity


@dataclass(frozen=True)
class CoupledFeedNetworkResult:
    status: str
    hydraulic_result: object
    thermal_result: object
    segment_effective_temperatures_K: dict
    coupling_iterations: int
    maximum_temperature_change_K: float
    maximum_relative_flow_change: float
    temperature_history_K: tuple
    warnings: tuple
    assumptions: tuple
    provenance: dict

    def to_dict(self):
        return {
            "status": self.status,
            "hydraulic_result": self.hydraulic_result.to_dict(),
            "thermal_result": self.thermal_result.to_dict(),
            "segment_effective_temperatures_K": dict(self.segment_effective_temperatures_K),
            "coupling_iterations": self.coupling_iterations,
            "maximum_temperature_change_K": self.maximum_temperature_change_K,
            "maximum_relative_flow_change": self.maximum_relative_flow_change,
            "temperature_history_K": [dict(item) for item in self.temperature_history_K],
            "warnings": list(self.warnings),
            "assumptions": list(self.assumptions),
            "provenance": dict(self.provenance),
            "evidence": "steady_1d_thermo_hydraulic_fixed_point_screening_not_transient_3d_cfd",
        }


def solve_coupled_feed_network(
        network, viscosity_model, enthalpy_model, density, boundary_pressures,
        inlet_temperatures, wall_temperatures, heat_transfer_coefficients,
        maximum_coupling_iterations=50, temperature_tolerance_K=1e-3,
        relative_flow_tolerance=1e-5, temperature_relaxation=0.5,
        hydraulic_options=None, thermal_options=None):
    """Iterate hydraulic viscosity and wax enthalpy transport to consistency.

    Effective segment temperature is defined as the temperature corresponding
    to the arithmetic mean of segment inlet/outlet specific enthalpy. This is
    an explicit lumped approximation for the viscosity evaluation, not an
    exact integral of viscosity along the segment.
    """
    if not isinstance(network, FeedNetwork):
        raise TypeError("network must be a FeedNetwork.")
    if not isinstance(enthalpy_model, ThermalEnthalpyModel):
        raise TypeError("enthalpy_model must be a ThermalEnthalpyModel.")
    if not isinstance(viscosity_model, WaxRheologyModel):
        raise TypeError("viscosity_model must be a WaxRheologyModel.")
    if isinstance(maximum_coupling_iterations, bool) or not isinstance(maximum_coupling_iterations, int) or maximum_coupling_iterations < 2:
        raise ValueError("maximum_coupling_iterations must be an integer of at least two.")
    temperature_tolerance_K = float(temperature_tolerance_K)
    relative_flow_tolerance = float(relative_flow_tolerance)
    temperature_relaxation = float(temperature_relaxation)
    if not math.isfinite(temperature_tolerance_K) or temperature_tolerance_K <= 0:
        raise ValueError("temperature_tolerance_K must be finite and positive.")
    if not math.isfinite(relative_flow_tolerance) or relative_flow_tolerance <= 0:
        raise ValueError("relative_flow_tolerance must be finite and positive.")
    if not math.isfinite(temperature_relaxation) or not 0 < temperature_relaxation <= 1:
        raise ValueError("temperature_relaxation must be in (0, 1].")
    if set(wall_temperatures) != set(network.segments) or set(heat_transfer_coefficients) != set(network.segments):
        raise ValueError("Wall thermal maps must cover every feed segment exactly.")
    if not inlet_temperatures:
        raise ValueError("At least one inlet temperature is required.")
    inlet_enthalpies = []
    for node_id, temperature in inlet_temperatures.items():
        if node_id not in network.nodes:
            raise ValueError("Inlet temperature references an unknown node.")
        inlet_enthalpies.append(
            enthalpy_model.enthalpy_at(temperature).to("J/kg").base_value)
    initial_h = math.fsum(inlet_enthalpies) / len(inlet_enthalpies)
    initial_temperature = enthalpy_model.temperature_at_enthalpy(
        Quantity(initial_h, "J/kg")).to("K").base_value
    effective = {
        segment_id: initial_temperature for segment_id in network.segments
    }
    hydraulic_options = dict(hydraulic_options or {})
    thermal_options = dict(thermal_options or {})
    history = []
    previous_flows = None
    max_temperature_change = math.inf
    max_relative_flow_change = math.inf
    hydraulic = None
    thermal = None

    for iteration in range(1, maximum_coupling_iterations + 1):
        history.append(dict(effective))
        temperatures = {
            segment_id: Quantity(value, "K")
            for segment_id, value in effective.items()
        }
        hydraulic = solve_feed_network_flow(
            network, viscosity_model, temperatures, density,
            boundary_pressures, **hydraulic_options)
        if hydraulic.status != "screening_estimate":
            raise ValueError(
                "Thermo-hydraulic coupling requires every segment to remain "
                "inside the laminar validity range.")
        thermal = solve_feed_network_thermal_transport(
            network, hydraulic, enthalpy_model, density,
            inlet_temperatures, wall_temperatures,
            heat_transfer_coefficients, **thermal_options)
        target = {}
        for segment_id in network.segments:
            mean_h = 0.5 * (
                thermal.segment_inlet_enthalpies_J_kg[segment_id] +
                thermal.segment_outlet_enthalpies_J_kg[segment_id])
            target[segment_id] = enthalpy_model.temperature_at_enthalpy(
                Quantity(mean_h, "J/kg")).to("K").base_value
        max_temperature_change = max(
            abs(target[key] - effective[key]) for key in effective)
        if previous_flows is None:
            max_relative_flow_change = math.inf
        else:
            max_relative_flow_change = max(
                abs(hydraulic.segment_flows_m3_s[key] - previous_flows[key]) /
                max(abs(hydraulic.segment_flows_m3_s[key]),
                    abs(previous_flows[key]), 1e-30)
                for key in network.segments)
        if (previous_flows is not None and
                max_temperature_change <= temperature_tolerance_K and
                max_relative_flow_change <= relative_flow_tolerance):
            return CoupledFeedNetworkResult(
                "screening_estimate", hydraulic, thermal, dict(effective),
                iteration, max_temperature_change, max_relative_flow_change,
                tuple(history),
                ("Hydraulic viscosity uses a lumped enthalpy-midpoint segment temperature.",
                 "Thermal transport assumes steady, completely filled, one-dimensional plug flow.",
                 "The solution is only accepted when both temperature and flow fixed-point changes meet their tolerances."),
                ("No advancing fill front, air displacement, conjugate mold conduction or freeze-off blockage is solved.",
                 "No production wax or mold properties are embedded; all data are caller-supplied.",
                 "This coupled result is engineering screening, not validated prediction."),
                {
                    "feed_network": network.to_dict(),
                    "rheology_model": viscosity_model.to_dict(),
                    "enthalpy_model": enthalpy_model.to_dict(),
                    "density": density.to_dict(),
                    "boundary_pressures": {
                        key: value.to_dict() for key, value in boundary_pressures.items()},
                    "inlet_temperatures": {
                        key: value.to_dict() for key, value in inlet_temperatures.items()},
                    "wall_temperatures": {
                        key: value.to_dict() for key, value in wall_temperatures.items()},
                    "heat_transfer_coefficients": {
                        key: value.to_dict()
                        for key, value in heat_transfer_coefficients.items()},
                    "coupling_controls": {
                        "maximum_coupling_iterations": maximum_coupling_iterations,
                        "temperature_tolerance_K": temperature_tolerance_K,
                        "relative_flow_tolerance": relative_flow_tolerance,
                        "temperature_relaxation": temperature_relaxation,
                    },
                    "hydraulic_options": dict(hydraulic_options),
                    "thermal_options": dict(thermal_options),
                },
            )
        previous_flows = dict(hydraulic.segment_flows_m3_s)
        for key in effective:
            effective[key] += temperature_relaxation * (
                target[key] - effective[key])

    raise RuntimeError(
        "Steady thermo-hydraulic coupling did not converge within "
        "{} iterations (temperature change {:.6g} K, relative flow change {:.6g}).".format(
            maximum_coupling_iterations, max_temperature_change,
            max_relative_flow_change))
