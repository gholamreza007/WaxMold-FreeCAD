"""Steady 1-D wax enthalpy transport through a filled feed network.

This model transports sensible/latent enthalpy along a network using a supplied
thermal enthalpy model and wall heat-transfer data. Junctions mix incoming
streams by mass-weighted enthalpy. It is not a moving-front filling, freezing-
blockage, conjugate mold/wax, or 3-D CFD solver.
"""
from dataclasses import dataclass
import heapq
import math

from .feed_network import FeedNetwork
from .feed_network_flow import FeedNetworkFlowResult, _segment_geometry
from .thermal_enthalpy import ThermalEnthalpyModel
from .units import Quantity


@dataclass(frozen=True)
class FeedNetworkThermalResult:
    status: str
    node_temperatures_K: dict
    node_enthalpies_J_kg: dict
    segment_inlet_temperatures_K: dict
    segment_outlet_temperatures_K: dict
    segment_inlet_enthalpies_J_kg: dict
    segment_outlet_enthalpies_J_kg: dict
    segment_mass_flows_kg_s: dict
    segment_heat_rates_W: dict
    segment_axial_steps: dict
    inlet_enthalpy_rate_W: float
    outlet_enthalpy_rate_W: float
    net_wall_heat_rate_W: float
    energy_balance_residual_W: float
    warnings: tuple
    assumptions: tuple

    def to_dict(self):
        return {
            "status": self.status,
            "node_temperatures_K": dict(self.node_temperatures_K),
            "node_enthalpies_J_kg": dict(self.node_enthalpies_J_kg),
            "segment_inlet_temperatures_K": dict(self.segment_inlet_temperatures_K),
            "segment_outlet_temperatures_K": dict(self.segment_outlet_temperatures_K),
            "segment_inlet_enthalpies_J_kg": dict(self.segment_inlet_enthalpies_J_kg),
            "segment_outlet_enthalpies_J_kg": dict(self.segment_outlet_enthalpies_J_kg),
            "segment_mass_flows_kg_s": dict(self.segment_mass_flows_kg_s),
            "segment_heat_rates_W": dict(self.segment_heat_rates_W),
            "segment_axial_steps": dict(self.segment_axial_steps),
            "inlet_enthalpy_rate_W": self.inlet_enthalpy_rate_W,
            "outlet_enthalpy_rate_W": self.outlet_enthalpy_rate_W,
            "net_wall_heat_rate_W": self.net_wall_heat_rate_W,
            "energy_balance_residual_W": self.energy_balance_residual_W,
            "warnings": list(self.warnings),
            "assumptions": list(self.assumptions),
            "evidence": "steady_1d_enthalpy_transport_screening_not_conjugate_3d_cfd",
        }


def _geometry(segment):
    _, _, _, length = _segment_geometry(segment)
    weighted_perimeter = 0.0
    total_length = 0.0
    if len(segment.sections) == 1:
        sections = [(segment.sections[0], segment.sections[0])] * (len(segment.centerline) - 1)
    else:
        sections = list(zip(segment.sections, segment.sections[1:]))
    for (a, b), (left, right) in zip(
            zip(segment.centerline, segment.centerline[1:]), sections):
        ds = Quantity(math.dist(a, b), segment.coordinate_unit).to("m").value
        weighted_perimeter += 0.5 * (
            left.wetted_perimeter_m + right.wetted_perimeter_m) * ds
        total_length += ds
    if length <= 0.0 or total_length <= 0.0:
        raise ValueError("Feed segment has zero physical length.")
    return length, weighted_perimeter / total_length


def _rk4_step(model, enthalpy, wall_temperature, coefficient_per_mass_length,
              step):
    def derivative(value):
        temperature = model.temperature_at_enthalpy(Quantity(value, "J/kg"))
        return -coefficient_per_mass_length * (
            temperature.to("K").base_value - wall_temperature)
    k1 = derivative(enthalpy)
    k2 = derivative(enthalpy + 0.5 * step * k1)
    k3 = derivative(enthalpy + 0.5 * step * k2)
    k4 = derivative(enthalpy + step * k3)
    return enthalpy + step * (k1 + 2*k2 + 2*k3 + k4) / 6.0


def _integrate_segment(model, inlet_enthalpy, wall_temperature,
                       heat_transfer_coefficient, perimeter, length,
                       mass_flow, absolute_tolerance, relative_tolerance,
                       maximum_steps, minimum_step):
    coefficient = heat_transfer_coefficient * perimeter / mass_flow
    x = 0.0
    h = float(inlet_enthalpy)
    step = length
    accepted = 0
    attempts = 0
    while x < length:
        attempts += 1
        if attempts > maximum_steps * 20:
            raise RuntimeError("Axial enthalpy integration exceeded its attempt limit.")
        step = min(step, length - x)
        if step < minimum_step and length - x > minimum_step:
            raise RuntimeError("Axial enthalpy integration reached minimum step.")
        full = _rk4_step(model, h, wall_temperature, coefficient, step)
        half = _rk4_step(model, h, wall_temperature, coefficient, 0.5 * step)
        half = _rk4_step(model, half, wall_temperature, coefficient, 0.5 * step)
        error = abs(half - full) / 15.0
        limit = absolute_tolerance + relative_tolerance * max(abs(h), abs(half), 1.0)
        if error <= limit:
            h = half + (half - full) / 15.0
            x += step
            accepted += 1
            if accepted > maximum_steps:
                raise RuntimeError("Axial enthalpy integration exceeded maximum_steps.")
            factor = 2.0 if error == 0.0 else min(
                2.0, max(0.2, 0.9 * (limit / error) ** 0.2))
            step *= factor
        else:
            factor = max(0.1, 0.9 * (limit / error) ** 0.2)
            step *= min(0.8, factor)
    return h, accepted


def solve_feed_network_thermal_transport(
        network, flow_result, enthalpy_model, density,
        inlet_temperatures, wall_temperatures, heat_transfer_coefficients,
        absolute_enthalpy_tolerance=0.1, relative_enthalpy_tolerance=1e-7,
        maximum_axial_steps=10000, minimum_axial_step=1e-9,
        continuity_relative_tolerance=1e-7):
    """Transport wax enthalpy along the solved, fully filled feed network.

    inlet_temperatures maps every directed source node to a temperature Quantity.
    wall_temperatures and heat_transfer_coefficients map every segment ID to
    temperature and heat-transfer-coefficient Quantities, respectively.
    """
    if not isinstance(network, FeedNetwork):
        raise TypeError("network must be a FeedNetwork.")
    if not isinstance(flow_result, FeedNetworkFlowResult):
        raise TypeError("A FeedNetworkFlowResult is required.")
    if flow_result.status != "screening_estimate":
        raise ValueError("Thermal transport requires a hydraulically valid laminar screening result.")
    if (not math.isfinite(float(flow_result.continuity_residual_m3_s))
            or flow_result.continuity_residual_m3_s < 0.0):
        raise ValueError("Hydraulic continuity residual must be finite and non-negative.")
    if not isinstance(enthalpy_model, ThermalEnthalpyModel):
        raise TypeError("A ThermalEnthalpyModel is required.")
    if not isinstance(density, Quantity) or density.dimension != "density" or density.base_value <= 0:
        raise ValueError("Wax density must be a positive density Quantity.")
    segment_ids = set(network.segments)
    if set(flow_result.segment_flows_m3_s) != segment_ids:
        raise ValueError("Flow result must cover every network segment exactly.")
    if set(wall_temperatures) != segment_ids or set(heat_transfer_coefficients) != segment_ids:
        raise ValueError("Wall temperature and heat-transfer maps must cover every segment exactly.")
    abs_tol = float(absolute_enthalpy_tolerance)
    rel_tol = float(relative_enthalpy_tolerance)
    min_step = float(minimum_axial_step)
    continuity_tol = float(continuity_relative_tolerance)
    if not math.isfinite(abs_tol) or abs_tol <= 0:
        raise ValueError("Absolute enthalpy tolerance must be finite and positive.")
    if not math.isfinite(rel_tol) or rel_tol < 0:
        raise ValueError("Relative enthalpy tolerance must be finite and non-negative.")
    if not math.isfinite(min_step) or min_step <= 0:
        raise ValueError("Minimum axial step must be finite and positive.")
    if not math.isfinite(continuity_tol) or continuity_tol <= 0:
        raise ValueError("Continuity relative tolerance must be finite and positive.")
    if isinstance(maximum_axial_steps, bool) or not isinstance(maximum_axial_steps, int) or maximum_axial_steps < 1:
        raise ValueError("maximum_axial_steps must be a positive integer.")
    network.validate()

    mass_density = density.to("kg/m3").base_value
    outgoing = {node: [] for node in network.nodes}
    incoming = {node: [] for node in network.nodes}
    mass_flows = {}
    geometry = {}
    for segment_id, segment in network.segments.items():
        volume_flow = float(flow_result.segment_flows_m3_s[segment_id])
        if not math.isfinite(volume_flow) or abs(volume_flow) <= 1e-30:
            raise ValueError("Every feed segment must have a finite non-zero solved flow.")
        source, target = ((segment.start_node_id, segment.end_node_id)
                          if volume_flow > 0 else
                          (segment.end_node_id, segment.start_node_id))
        mass_flow = abs(volume_flow) * mass_density
        outgoing[source].append((segment_id, target))
        incoming[target].append((segment_id, source))
        mass_flows[segment_id] = mass_flow
        geometry[segment_id] = _geometry(segment)

    indegree = {node: len(incoming[node]) for node in network.nodes}
    queue = [node for node, degree in indegree.items() if degree == 0]
    heapq.heapify(queue)
    order = []
    while queue:
        node = heapq.heappop(queue)
        order.append(node)
        for _, target in outgoing[node]:
            indegree[target] -= 1
            if indegree[target] == 0:
                heapq.heappush(queue, target)
    if len(order) != len(network.nodes):
        raise NotImplementedError("Closed-loop feed networks are not supported by the steady thermal transport model.")

    supplied = {}
    for node, temperature in inlet_temperatures.items():
        if node not in network.nodes:
            raise ValueError("Inlet temperature references an unknown feed node.")
        if incoming[node]:
            raise ValueError("An inlet temperature can only be assigned to a directed source node.")
        if not isinstance(temperature, Quantity) or temperature.dimension != "temperature" or temperature.base_value <= 0:
            raise ValueError("Inlet temperatures must be positive absolute temperature Quantities.")
        supplied[node] = enthalpy_model.enthalpy_at(temperature).to("J/kg").base_value
    source_nodes = {node for node in network.nodes if not incoming[node] and outgoing[node]}
    if set(supplied) != source_nodes:
        raise ValueError("Inlet temperatures must cover every directed source node exactly.")
    for node in network.nodes:
        if incoming[node] and node in supplied:
            raise ValueError("A junction cannot also be a prescribed inlet.")

    node_h = {}
    node_t = {}
    segment_h_in = {}
    segment_h_out = {}
    segment_t_in = {}
    segment_t_out = {}
    heat_rates = {}
    axial_steps = {}
    for node in order:
        if node in supplied:
            h_node = supplied[node]
        elif incoming[node]:
            incoming_mass = math.fsum(mass_flows[sid] for sid, _ in incoming[node])
            outgoing_mass = math.fsum(mass_flows[sid] for sid, _ in outgoing[node])
            if outgoing[node]:
                scale = max(incoming_mass, outgoing_mass, 1e-30)
                if abs(incoming_mass - outgoing_mass) > continuity_tol * scale:
                    raise ValueError("Mass flow is not conserved at internal junction " + node)
            h_node = math.fsum(
                mass_flows[sid] * segment_h_out[sid]
                for sid, _ in incoming[node]) / incoming_mass
        else:
            continue
        node_h[node] = h_node
        node_t[node] = enthalpy_model.temperature_at_enthalpy(
            Quantity(h_node, "J/kg")).to("K").base_value
        for segment_id, target in outgoing[node]:
            wall = wall_temperatures[segment_id]
            coefficient = heat_transfer_coefficients[segment_id]
            if not isinstance(wall, Quantity) or wall.dimension != "temperature" or wall.base_value <= 0:
                raise ValueError("Every wall temperature must be a positive absolute temperature.")
            if not isinstance(coefficient, Quantity) or coefficient.dimension != "heat_transfer_coefficient" or coefficient.base_value < 0:
                raise ValueError("Every heat-transfer coefficient must be a non-negative W/(m2.K) Quantity.")
            length, perimeter = geometry[segment_id]
            if coefficient.base_value == 0:
                h_out, count = h_node, 1
            else:
                h_out, count = _integrate_segment(
                    enthalpy_model, h_node, wall.to("K").base_value,
                    coefficient.base_value, perimeter, length,
                    mass_flows[segment_id], abs_tol, rel_tol,
                    maximum_axial_steps, min_step)
            t_out = enthalpy_model.temperature_at_enthalpy(
                Quantity(h_out, "J/kg")).to("K").base_value
            segment_h_in[segment_id] = h_node
            segment_h_out[segment_id] = h_out
            segment_t_in[segment_id] = node_t[node]
            segment_t_out[segment_id] = t_out
            heat_rates[segment_id] = mass_flows[segment_id] * (h_node - h_out)
            axial_steps[segment_id] = count

    if set(segment_h_out) != segment_ids:
        raise RuntimeError("Thermal transport did not visit every segment.")
    sinks = {node for node in network.nodes if incoming[node] and not outgoing[node]}
    inlet_rate = math.fsum(
        math.fsum(mass_flows[sid] for sid, _ in outgoing[node]) * supplied[node]
        for node in source_nodes)
    outlet_rate = math.fsum(
        math.fsum(mass_flows[sid] for sid, _ in incoming[node]) *
        (math.fsum(mass_flows[sid] * segment_h_out[sid]
                   for sid, _ in incoming[node]) /
         math.fsum(mass_flows[sid] for sid, _ in incoming[node]))
        for node in sinks)
    wall_rate = math.fsum(heat_rates.values())
    residual = inlet_rate - outlet_rate - wall_rate
    scale = max(abs(inlet_rate), abs(outlet_rate), abs(wall_rate), 1.0)
    if abs(residual) > max(1e-6, 1e-6 * scale):
        raise RuntimeError("Steady wax-network enthalpy balance failed.")
    warnings = [
        "The network is treated as completely filled and steady; no advancing free surface or air displacement is modelled.",
        "Wall temperature and heat-transfer coefficient are constant per segment; mold conduction and conjugate heat transfer are not solved.",
        "The supplied enthalpy model's latent heat is included, but solid fraction, viscosity rise and flow blockage are not coupled.",
        "Junction mixing is ideal and adiabatic; local mixing losses and residence-time dispersion are omitted.",
    ]
    if any(h < enthalpy_model.enthalpy_at(Quantity(
            enthalpy_model.phase_change.solidus.base_value, "K")).base_value
           for h in segment_h_out.values()) if enthalpy_model.phase_change else False:
        warnings.append("At least one segment outlet is below the supplied solidus; no solidification blockage model is included.")
    return FeedNetworkThermalResult(
        "screening_estimate", node_t, node_h, segment_t_in, segment_t_out,
        segment_h_in, segment_h_out, mass_flows, heat_rates, axial_steps,
        inlet_rate, outlet_rate, wall_rate, residual, tuple(warnings),
        ("Steady one-dimensional plug-flow enthalpy transport.",
         "Mass flow is taken from the separate hydraulic network solution.",
         "Thermal properties and phase-change data are supplied by the caller; no material defaults are invented."),
    )
