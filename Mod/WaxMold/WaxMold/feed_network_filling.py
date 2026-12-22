"""Transient 1-D free-surface advancement in a vented wax feed network.

The quasi-steady wax solver supports Newtonian temperature curves or bounded
apparent-viscosity temperature/shear surfaces, and can use ideal fixed-pressure
vents or explicit compressible laminar gas networks. This remains a network
model, not cavity-resolved 3-D filling.
"""
from dataclasses import dataclass
import math

from .feed_network import FeedNetwork
from .feed_network_flow import _segment_geometry, _solve_dense
from .units import Quantity
from .wax_rheology import RheologyModelType
from .gas_venting import VentPath, solve_isothermal_vent_network
from .gas_vent_network import GasVentNetwork, solve_shared_gas_vent_network
from .gas_compartment_topology import analyze_gas_compartments
from .gas_compartment_state import GasCompartmentStateTracker


class SealedGasAirLockError(RuntimeError):
    """Fail-closed air-lock with machine-readable partial-fill diagnostics."""

    def __init__(self, front_ids, time_s, fill_fractions,
                 front_pressures, gas_state_snapshot):
        self.diagnostics = {
            "time_s": float(time_s),
            "front_ids": list(front_ids),
            "fill_fractions": dict(fill_fractions),
            "front_pressures_on_liquid_reference_Pa": dict(front_pressures),
            "gas_state": (
                gas_state_snapshot.to_dict() if gas_state_snapshot else None),
            "evidence": "sealed_gas_air_lock_partial_fill_screening",
        }
        super().__init__(
            "Sealed-gas air lock: compressed absolute gas pressure leaves no "
            "positive wax pressure head at front(s): " +
            ", ".join(front_ids))


@dataclass(frozen=True)
class FeedNetworkFillingResult:
    status: str
    total_fill_time_s: float
    segment_fill_fractions: dict
    segment_fill_arrival_times_s: dict
    segment_front_positions_m: dict
    segment_flows_m3_s: dict
    node_pressures_Pa: dict
    segment_reynolds_numbers: dict
    inlet_volume_m3: float
    vented_volume_m3: float
    filled_volume_m3: float
    volume_balance_residual_m3: float
    time_history: tuple
    warnings: tuple
    assumptions: tuple
    provenance: dict
    front_gas_pressures_Pa: dict
    front_gas_path_flows_m3_s: dict
    gas_coupling_iterations: int
    shared_gas_network_diagnostics: dict
    segment_viscosities_Pa_s: dict
    rheology_coupling_iterations: int
    rheology_relative_change: float
    gas_compartment_state: dict

    def to_dict(self):
        return {
            "status": self.status,
            "total_fill_time_s": self.total_fill_time_s,
            "segment_fill_fractions": dict(self.segment_fill_fractions),
            "segment_fill_arrival_times_s": dict(self.segment_fill_arrival_times_s),
            "segment_front_positions_m": dict(self.segment_front_positions_m),
            "segment_flows_m3_s": dict(self.segment_flows_m3_s),
            "node_pressures_Pa": dict(self.node_pressures_Pa),
            "segment_reynolds_numbers": dict(self.segment_reynolds_numbers),
            "inlet_volume_m3": self.inlet_volume_m3,
            "vented_volume_m3": self.vented_volume_m3,
            "filled_volume_m3": self.filled_volume_m3,
            "volume_balance_residual_m3": self.volume_balance_residual_m3,
            "time_history": [dict(item) for item in self.time_history],
            "warnings": list(self.warnings),
            "assumptions": list(self.assumptions),
            "provenance": dict(self.provenance),
            "front_gas_pressures_Pa": dict(self.front_gas_pressures_Pa),
            "front_gas_path_flows_m3_s": {
                sid: dict(values) for sid, values in self.front_gas_path_flows_m3_s.items()},
            "gas_coupling_iterations": self.gas_coupling_iterations,
            "shared_gas_network_diagnostics": dict(self.shared_gas_network_diagnostics),
            "segment_viscosities_Pa_s": dict(self.segment_viscosities_Pa_s),
            "rheology_coupling_iterations": self.rheology_coupling_iterations,
            "rheology_relative_change": self.rheology_relative_change,
            "gas_compartment_state": dict(self.gas_compartment_state),
            "evidence": "quasi_steady_1d_wax_front_with_optional_compressible_vent_coupling_screening_not_cavity_3d_cfd",
        }


def _directed_order(network, inlet_nodes):
    indegree = {node: 0 for node in network.nodes}
    outgoing = {node: [] for node in network.nodes}
    for segment in network.segments.values():
        outgoing[segment.start_node_id].append(segment.segment_id)
        indegree[segment.end_node_id] += 1
    ready = sorted(node for node, degree in indegree.items() if degree == 0)
    order = []
    while ready:
        node = ready.pop(0)
        order.append(node)
        for segment_id in outgoing[node]:
            target = network.segments[segment_id].end_node_id
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
                ready.sort()
    if len(order) != len(network.nodes):
        raise NotImplementedError(
            "Directed cycles are not supported by transient network filling.")
    reachable = set(inlet_nodes)
    for node in order:
        if node in reachable:
            reachable.update(network.segments[sid].end_node_id
                             for sid in outgoing[node])
    unreachable = sorted(
        sid for sid, segment in network.segments.items()
        if segment.start_node_id not in reachable)
    if unreachable:
        raise ValueError(
            "Every feed segment must be directionally reachable from an inlet; "
            "unreachable: " + ", ".join(unreachable))
    return outgoing


def _dry_path_to_vent(network, start_node, filled, vent_nodes, front_segment_id):
    adjacency = {node: set() for node in network.nodes}
    for sid, segment in network.segments.items():
        if sid not in filled and sid != front_segment_id:
            adjacency[segment.start_node_id].add(segment.end_node_id)
            adjacency[segment.end_node_id].add(segment.start_node_id)
    seen = {start_node}
    stack = [start_node]
    while stack:
        node = stack.pop()
        if node in vent_nodes:
            return True
        for neighbour in adjacency[node] - seen:
            seen.add(neighbour)
            stack.append(neighbour)
    return False


def _solve_front_pressures(network, filled, active, wet_nodes, inlet_pressures,
                           vent_nodes, ambient_pressure, resistances, fractions,
                           minimum_front_fraction, front_pressures):
    fixed = dict(inlet_pressures)
    fixed.update({node: ambient_pressure for node in vent_nodes if node in wet_nodes})
    unknown = sorted(node for node in wet_nodes if node not in fixed)
    index = {node: i for i, node in enumerate(unknown)}
    matrix = [[0.0 for _ in unknown] for _ in unknown]
    rhs = [0.0 for _ in unknown]

    def add_link(a, b, resistance, fixed_b=None):
        if not math.isfinite(resistance) or resistance <= 0.0:
            raise ValueError("Transient hydraulic resistance must be finite and positive.")
        conductance = 1.0 / resistance
        if a in index:
            ia = index[a]
            matrix[ia][ia] += conductance
            if b in index:
                matrix[ia][index[b]] -= conductance
            else:
                pressure = fixed[b] if fixed_b is None else fixed_b
                rhs[ia] += conductance * pressure
        if b in index and fixed_b is None:
            ib = index[b]
            matrix[ib][ib] += conductance
            if a in index:
                matrix[ib][index[a]] -= conductance
            else:
                rhs[ib] += conductance * fixed[a]

    for sid in filled:
        segment = network.segments[sid]
        add_link(segment.start_node_id, segment.end_node_id, resistances[sid])
    for sid in active:
        segment = network.segments[sid]
        # A partial segment terminates at a moving front exposed to vent pressure.
        add_link(segment.start_node_id, "__front__" + sid,
                 resistances[sid] * max(minimum_front_fraction, fractions[sid]),
                 fixed_b=front_pressures[sid])

    solved = _solve_dense(matrix, rhs) if unknown else []
    pressures = dict(fixed)
    pressures.update({node: solved[index[node]] for node in unknown})
    flows = {}
    for sid in filled:
        segment = network.segments[sid]
        flows[sid] = ((pressures[segment.start_node_id] -
                       pressures[segment.end_node_id]) / resistances[sid])
    for sid in active:
        segment = network.segments[sid]
        resistance = resistances[sid] * max(
            minimum_front_fraction, fractions[sid])
        flows[sid] = ((pressures[segment.start_node_id] -
                       front_pressures[sid]) / resistance)
    return pressures, flows


def simulate_feed_network_filling(
        network, viscosity_model, segment_temperatures, density,
        inlet_pressures, vent_pressures, maximum_time_step_s=0.05,
        maximum_fraction_increment=0.1, minimum_time_step_s=1e-8,
        maximum_steps=200000, continuity_tolerance=1e-8,
        minimum_front_fraction=1e-2, vent_paths_by_front=None,
        gas_dynamic_viscosity=None, gas_temperature=None,
        gas_specific_gas_constant=None, gas_outlet_absolute_pressure=None,
        vent_pressure_tolerance_Pa=1e-3,
        maximum_gas_coupling_iterations=50, shared_gas_vent_network=None,
        front_gas_node_by_segment=None, maximum_rheology_iterations=100,
        rheology_tolerance=1e-6, rheology_relaxation=0.5,
        gas_compartment_compression=False, trapped_gas_initial_pressures=None,
        maximum_gas_volume_fraction_change=0.05):
    """Advance wax fronts through a directed, vented feed network.

    inlet_pressures and vent_pressures map node IDs to pressure Quantities.
    All vents must share one gas pressure. Fronts are assumed to have a
    negligible-resistance gas path to at least one declared vent.
    """
    if not isinstance(network, FeedNetwork):
        raise TypeError("network must be a FeedNetwork.")
    rheology_type = getattr(viscosity_model, "model_type", None)
    if rheology_type not in (RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE,
                             RheologyModelType.APPARENT_VISCOSITY_SURFACE):
        raise TypeError("A supported WaxRheologyModel is required.")
    if not isinstance(density, Quantity) or density.dimension != "density" or density.base_value <= 0:
        raise ValueError("Wax density must be a positive density Quantity.")
    if set(segment_temperatures) != set(network.segments):
        raise ValueError("Segment temperature map must cover every segment exactly.")
    if not inlet_pressures or not vent_pressures:
        raise ValueError("At least one inlet and one vent pressure are required.")
    if set(inlet_pressures) & set(vent_pressures):
        raise ValueError("A node cannot be both an inlet and a vent.")
    def pressure_map(values, label):
        result = {}
        for node, value in values.items():
            if node not in network.nodes:
                raise ValueError(label + " references an unknown network node.")
            if not isinstance(value, Quantity) or value.dimension != "pressure":
                raise TypeError(label + " values must be pressure Quantities.")
            result[node] = value.to("Pa").base_value
        return result
    inlets = pressure_map(inlet_pressures, "Inlet pressure")
    vents = pressure_map(vent_pressures, "Vent pressure")
    ambient_values = list(vents.values())
    ambient = ambient_values[0]
    if any(abs(value - ambient) > 1e-9 * max(abs(ambient), abs(value), 1.0)
           for value in ambient_values[1:]):
        raise ValueError("All vent pressures must be equal in this gas-pressure approximation.")
    if any(value <= ambient for value in inlets.values()):
        raise ValueError("Every inlet pressure must exceed the vent pressure.")
    max_dt = float(maximum_time_step_s)
    min_dt = float(minimum_time_step_s)
    fraction_step = float(maximum_fraction_increment)
    tolerance = float(continuity_tolerance)
    front_floor = float(minimum_front_fraction)
    if not math.isfinite(max_dt) or max_dt <= 0:
        raise ValueError("maximum_time_step_s must be finite and positive.")
    if not math.isfinite(min_dt) or min_dt <= 0 or min_dt > max_dt:
        raise ValueError("minimum_time_step_s must be positive and no greater than maximum_time_step_s.")
    if not math.isfinite(fraction_step) or not 0 < fraction_step <= 1:
        raise ValueError("maximum_fraction_increment must be in (0, 1].")
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("continuity_tolerance must be finite and positive.")
    if not math.isfinite(front_floor) or not 0 < front_floor < 1:
        raise ValueError("minimum_front_fraction must be in (0, 1).")
    if isinstance(maximum_steps, bool) or not isinstance(maximum_steps, int) or maximum_steps < 1:
        raise ValueError("maximum_steps must be a positive integer.")
    if (isinstance(maximum_rheology_iterations, bool) or
            not isinstance(maximum_rheology_iterations, int) or
            maximum_rheology_iterations < 1):
        raise ValueError("maximum_rheology_iterations must be a positive integer.")
    rheology_tol = float(rheology_tolerance)
    rheology_relax = float(rheology_relaxation)
    if not math.isfinite(rheology_tol) or rheology_tol <= 0:
        raise ValueError("rheology_tolerance must be finite and positive.")
    if not math.isfinite(rheology_relax) or not 0 < rheology_relax <= 1:
        raise ValueError("rheology_relaxation must be in (0, 1].")
    finite_venting = vent_paths_by_front is not None
    shared_venting = shared_gas_vent_network is not None
    if finite_venting and shared_venting:
        raise ValueError("Choose independent per-front vent paths or one shared gas network, not both.")
    gas_coupling_enabled = finite_venting or shared_venting
    if not isinstance(gas_compartment_compression, bool):
        raise TypeError("gas_compartment_compression must be a boolean.")
    trapped_gas_initial_pressures = dict(trapped_gas_initial_pressures or {})
    maximum_gas_volume_fraction_change = float(maximum_gas_volume_fraction_change)
    if (not math.isfinite(maximum_gas_volume_fraction_change) or
            not 0 < maximum_gas_volume_fraction_change <= 0.25):
        raise ValueError("maximum_gas_volume_fraction_change must be in (0, 0.25].")
    if gas_compartment_compression:
        if gas_coupling_enabled:
            raise ValueError(
                "Sealed gas-compartment compression cannot yet be combined with "
                "finite vent-path or shared-manifold gas coupling.")
        if not isinstance(gas_temperature, Quantity) or gas_temperature.dimension != "temperature":
            raise TypeError("Gas-compartment compression requires absolute gas_temperature.")
        if not isinstance(gas_outlet_absolute_pressure, Quantity) or gas_outlet_absolute_pressure.dimension != "pressure":
            raise TypeError("Gas-compartment compression requires outlet absolute pressure.")
        if gas_outlet_absolute_pressure.to("Pa").value <= 0:
            raise ValueError("Gas outlet absolute pressure must be positive.")
        gas_r = float(gas_specific_gas_constant)
        if not math.isfinite(gas_r) or gas_r <= 0:
            raise ValueError("Gas-compartment compression requires positive gas specific gas constant.")
        gas_temperature.to("K")
        gas_outlet_absolute_pressure.to("Pa")
    elif trapped_gas_initial_pressures:
        raise ValueError("trapped_gas_initial_pressures require gas_compartment_compression=True.")
    if finite_venting:
        if set(vent_paths_by_front) != set(network.segments):
            raise ValueError("Vent-path map must cover every feed segment exactly.")
        vent_paths_by_front = {
            sid: tuple(paths) for sid, paths in vent_paths_by_front.items()}
        if any(not paths or any(not isinstance(path, VentPath) for path in paths)
               for paths in vent_paths_by_front.values()):
            raise ValueError("Every feed segment requires one or more valid VentPath records.")
    if shared_venting:
        if not isinstance(shared_gas_vent_network, GasVentNetwork):
            raise TypeError("shared_gas_vent_network must be a GasVentNetwork.")
        if not isinstance(front_gas_node_by_segment, dict) or set(front_gas_node_by_segment) != set(network.segments):
            raise ValueError("front_gas_node_by_segment must map every feed segment exactly.")
        if any(node not in shared_gas_vent_network.nodes or
               node in shared_gas_vent_network.outlet_node_ids
               for node in front_gas_node_by_segment.values()):
            raise ValueError("Every front must map to a valid non-outlet gas node.")
    if gas_coupling_enabled:
        if not isinstance(gas_dynamic_viscosity, Quantity) or gas_dynamic_viscosity.dimension != "dynamic_viscosity":
            raise TypeError("Finite venting requires gas dynamic viscosity.")
        if not isinstance(gas_temperature, Quantity) or gas_temperature.dimension != "temperature":
            raise TypeError("Finite venting requires absolute gas temperature.")
        if not isinstance(gas_outlet_absolute_pressure, Quantity) or gas_outlet_absolute_pressure.dimension != "pressure":
            raise TypeError("Finite venting requires explicit absolute outlet pressure.")
        if gas_outlet_absolute_pressure.to("Pa").value <= 0:
            raise ValueError("Gas outlet absolute pressure must be positive.")
        gas_r = float(gas_specific_gas_constant)
        if not math.isfinite(gas_r) or gas_r <= 0:
            raise ValueError("Finite venting requires a positive gas specific gas constant.")
        gas_tol = float(vent_pressure_tolerance_Pa)
        if not math.isfinite(gas_tol) or gas_tol <= 0:
            raise ValueError("vent_pressure_tolerance_Pa must be finite and positive.")
        if isinstance(maximum_gas_coupling_iterations, bool) or not isinstance(maximum_gas_coupling_iterations, int) or maximum_gas_coupling_iterations < 1:
            raise ValueError("maximum_gas_coupling_iterations must be a positive integer.")
    else:
        if not gas_compartment_compression:
            gas_r = None
        gas_tol, maximum_gas_coupling_iterations = None, 0
    network.validate()
    outgoing = _directed_order(network, set(inlets))
    incoming_nodes = {segment.end_node_id for segment in network.segments.values()}
    if set(inlets) & incoming_nodes:
        raise ValueError("Inlet pressure nodes must be directed source nodes.")
    if any(node not in network.nodes for node in vents):
        raise ValueError("Invalid vent node.")
    if not set(vents).issubset(set(network.nodes)):
        raise ValueError("Invalid vent nodes.")

    resistances = {}
    resistance_factors = {}
    viscosities = {}
    areas = {}
    hydraulic_diameters = {}
    reynolds_factors = {}
    volumes = {}
    warnings = [
        "Quasi-steady laminar pressure is solved at each front-advance step; fluid inertia and water-hammer effects are omitted.",
        ("Each front uses explicit finite vent-path resistance and compressible gas pressure coupling." if finite_venting else ("Moving fronts discharge through one explicitly defined shared compressible gas vent network." if shared_venting else "Each active wax front is assumed to have negligible-resistance communication with a declared vent; gas pressure is uniform and fixed.")),
        ("Shared-manifold pressure interaction is solved through the supplied gas duct graph; sealed gas compartments are not combined with this mode." if shared_venting else ("Sealed residual pockets are optionally mass-tracked with isothermal ideal-gas pressure feedback; gas dissolution remains outside scope." if gas_compartment_compression else ("Air compression and finite vent resistance are omitted unless an explicit gas model is supplied; trapped fronts are rejected." if not finite_venting else "Each front has an independent gas vent network; sealed gas compartments are not combined with this mode."))),
        "The model fills only the supplied feed-network segments; it does not include the mold cavity unless cavity passages are explicitly represented as segments.",
        "Circular constant-section segment resistance is exact for fully developed laminar flow; tapered and non-circular resistance uses a hydraulic-diameter approximation.",
    ]
    if rheology_type == RheologyModelType.APPARENT_VISCOSITY_SURFACE:
        warnings.append("Apparent viscosity is iterated against segment shear rate using a damped fixed-point method; no constitutive law is inferred beyond the supplied bounded data surface.")
    for sid, segment in network.segments.items():
        temperature = segment_temperatures[sid]
        if not isinstance(temperature, Quantity) or temperature.dimension != "temperature":
            raise TypeError("Every segment temperature must be a temperature Quantity.")
        factor, area, hydraulic_diameter, length = _segment_geometry(segment)
        if rheology_type == RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE:
            viscosity_quantity = viscosity_model.viscosity_at(temperature)
        else:
            shear_min, shear_max = viscosity_model.shear_rate_range_1_s
            reference_shear = math.sqrt(shear_min * shear_max)
            viscosity_quantity = viscosity_model.viscosity_at(
                temperature, Quantity(reference_shear, "1/s"))
        viscosity = viscosity_quantity.to("Pa.s").base_value
        if not math.isfinite(viscosity) or viscosity <= 0:
            raise ValueError("Wax viscosity must be finite and positive.")
        resistance = viscosity * factor
        if not math.isfinite(resistance) or resistance <= 0:
            raise ValueError("Segment resistance must be finite and positive.")
        viscosities[sid] = viscosity
        resistance_factors[sid] = factor
        resistances[sid] = resistance
        areas[sid] = area
        hydraulic_diameters[sid] = hydraulic_diameter
        reynolds_factors[sid] = density.to("kg/m3").base_value * hydraulic_diameter / (
            viscosity * area)
        volumes[sid] = segment.volume_m3
    wet_nodes = set(inlets)
    fractions = {sid: 0.0 for sid in network.segments}
    arrival = {}
    filled = set()
    time_s = 0.0
    inlet_volume = 0.0
    vented_volume = 0.0
    history = []
    last_pressures = dict(inlets)
    last_flows = {}
    last_reynolds = {}
    last_front_gas_pressures = {}
    last_front_gas_path_flows = {}
    last_shared_gas_diagnostics = {}
    maximum_observed_gas_iterations = 0
    gas_state_tracker = None
    last_gas_state_snapshot = None
    last_gas_topology_signature = None
    steps = 0

    def solve_pressure_state(active, initial_front_pressures=None):
        last_front_gas_path_flows = {}
        last_shared_gas_diagnostics = {}
        front_pressures = {sid: ambient for sid in active}
        if initial_front_pressures:
            front_pressures.update(initial_front_pressures)
        gas_iterations = 0
        while True:
            pressures, flows = _solve_front_pressures(
                network, filled, active, wet_nodes, inlets, set(vents), ambient,
                resistances, fractions, front_floor, front_pressures)
            if not gas_coupling_enabled:
                break
            target_pressures = {}
            if finite_venting:
                for sid in active:
                    q_front = flows[sid]
                    if not math.isfinite(q_front) or q_front <= 0:
                        raise RuntimeError(
                            "Finite-vent coupling produced a non-positive front flow.")
                    gas_result = solve_isothermal_vent_network(
                        tuple(vent_paths_by_front[sid]),
                        Quantity(q_front, "m3/s"), gas_dynamic_viscosity,
                        gas_temperature, gas_r, gas_outlet_absolute_pressure)
                    target_pressures[sid] = ambient + gas_result.inlet_gauge_pressure_Pa
            else:
                source_flows = {}
                for sid in active:
                    q_front = flows[sid]
                    if not math.isfinite(q_front) or q_front <= 0:
                        raise RuntimeError(
                            "Shared-vent coupling produced a non-positive front flow.")
                    node_id = front_gas_node_by_segment[sid]
                    source_flows[node_id] = (
                        source_flows.get(node_id, 0.0) + q_front)
                gas_result = solve_shared_gas_vent_network(
                    shared_gas_vent_network,
                    {node: Quantity(flow, "m3/s")
                     for node, flow in source_flows.items()},
                    gas_dynamic_viscosity, gas_temperature, gas_r,
                    gas_outlet_absolute_pressure,
                    pressure_tolerance_Pa=min(gas_tol, 1e-9),
                    maximum_iterations=max(500, maximum_gas_coupling_iterations))
                outlet_abs = gas_outlet_absolute_pressure.to("Pa").value
                target_pressures = {
                    sid: ambient + (
                        gas_result.node_absolute_pressures_Pa[
                            front_gas_node_by_segment[sid]] - outlet_abs)
                    for sid in active}
            gas_iterations += 1
            pressure_error = max(
                abs(target_pressures[sid] - front_pressures[sid])
                for sid in active)
            if pressure_error <= gas_tol:
                front_pressures = target_pressures
                pressures, flows = _solve_front_pressures(
                    network, filled, active, wet_nodes, inlets, set(vents),
                    ambient, resistances, fractions, front_floor, front_pressures)
                verification_error = 0.0
                if finite_venting:
                    verified_path_flows = {}
                    for sid in active:
                        gas_result = solve_isothermal_vent_network(
                            tuple(vent_paths_by_front[sid]),
                            Quantity(flows[sid], "m3/s"), gas_dynamic_viscosity,
                            gas_temperature, gas_r, gas_outlet_absolute_pressure)
                        verification_error = max(
                            verification_error,
                            abs((ambient + gas_result.inlet_gauge_pressure_Pa) -
                                front_pressures[sid]))
                        verified_path_flows[sid] = dict(
                            gas_result.path_volume_flows_m3_s)
                    if verification_error <= 2.0 * gas_tol:
                        last_front_gas_path_flows = verified_path_flows
                        break
                else:
                    verified_sources = {}
                    for sid in active:
                        node_id = front_gas_node_by_segment[sid]
                        verified_sources[node_id] = (
                            verified_sources.get(node_id, 0.0) + flows[sid])
                    gas_result = solve_shared_gas_vent_network(
                        shared_gas_vent_network,
                        {node: Quantity(flow, "m3/s")
                         for node, flow in verified_sources.items()},
                        gas_dynamic_viscosity, gas_temperature, gas_r,
                        gas_outlet_absolute_pressure,
                        pressure_tolerance_Pa=min(gas_tol, 1e-9),
                        maximum_iterations=max(500, maximum_gas_coupling_iterations))
                    verification_error = max(
                        abs(ambient + (
                            gas_result.node_absolute_pressures_Pa[
                                front_gas_node_by_segment[sid]] - outlet_abs) -
                            front_pressures[sid]) for sid in active)
                    if verification_error <= 2.0 * gas_tol:
                        last_shared_gas_diagnostics = gas_result.to_dict()
                        break
            if gas_iterations >= maximum_gas_coupling_iterations:
                raise RuntimeError(
                    "Wax/gas front-pressure coupling did not converge.")
            relaxation_factor = 0.5
            for sid in active:
                upstream_pressure = pressures[
                    network.segments[sid].start_node_id]
                delta_pressure = target_pressures[sid] - front_pressures[sid]
                if delta_pressure > 0 and target_pressures[sid] >= upstream_pressure:
                    available = upstream_pressure - front_pressures[sid]
                    if available <= 0:
                        raise RuntimeError(
                            "No positive pressure head remains at wax front {!r}.".format(sid))
                    relaxation_factor = min(
                        relaxation_factor, 0.5 * available / delta_pressure)
            front_pressures = {
                sid: front_pressures[sid] + relaxation_factor *
                     (target_pressures[sid] - front_pressures[sid])
                for sid in active}
        return (pressures, flows, front_pressures, gas_iterations,
                last_front_gas_path_flows, last_shared_gas_diagnostics)

    while len(filled) < len(network.segments):
        steps += 1
        if steps > maximum_steps:
            raise RuntimeError("Transient filling exceeded maximum_steps.")
        active = sorted(
            sid for sid, segment in network.segments.items()
            if sid not in filled and segment.start_node_id in wet_nodes)
        if not active:
            remaining = sorted(set(network.segments) - filled)
            raise RuntimeError(
                "Filling stalled with unreachable/unfilled segments: " +
                ", ".join(remaining))
        gas_topology = analyze_gas_compartments(
            network, fractions, set(vents), active, wet_node_ids=wet_nodes)
        compartments_by_id = {
            item.compartment_id: item for item in gas_topology.compartments}
        compartment_front_pressures = {}
        if gas_compartment_compression:
            gas_topology_signature = tuple(
                (item.compartment_id,
                 tuple(sorted(item.segment_gas_volumes_m3.items())),
                 bool(item.is_vented))
                for item in gas_topology.compartments)
            if gas_state_tracker is None:
                gas_state_tracker = GasCompartmentStateTracker.initialize(
                    gas_topology, gas_temperature, gas_r,
                    gas_outlet_absolute_pressure, trapped_gas_initial_pressures)
            elif gas_topology_signature != last_gas_topology_signature:
                gas_state_tracker.update(gas_topology)
            last_gas_topology_signature = gas_topology_signature
            last_gas_state_snapshot = gas_state_tracker.snapshot
            states_by_id = last_gas_state_snapshot.states
            outlet_absolute = gas_outlet_absolute_pressure.to("Pa").value
            for sid in active:
                compartment_id = gas_topology.component_by_front[sid]
                gas_state = states_by_id.get(compartment_id)
                if gas_state is None:
                    raise RuntimeError(
                        "Active wax front has no corresponding gas mass state.")
                compartment_front_pressures[sid] = (
                    ambient + gas_state.absolute_pressure_Pa - outlet_absolute)
        else:
            for sid in active:
                compartment_id = gas_topology.component_by_front[sid]
                if compartments_by_id[compartment_id].is_trapped:
                    raise ValueError(
                        "Moving wax front {!r} is in a trapped gas compartment {!r}; "
                        "enable explicit sealed-gas compression or provide a vent path.".format(
                            network.segments[sid].name, compartment_id))
        if finite_venting:
            fronts_by_compartment = {}
            for sid in active:
                compartment_id = gas_topology.component_by_front[sid]
                fronts_by_compartment.setdefault(compartment_id, []).append(sid)
            shared_fronts = {
                key: value for key, value in fronts_by_compartment.items()
                if len(value) > 1}
            if shared_fronts:
                raise ValueError(
                    "Multiple wax fronts share a gas compartment; use the shared "
                    "gas network mode instead of independent vent paths.")
        if shared_venting:
            compartment_to_node = {}
            node_to_compartment = {}
            for sid in active:
                compartment_id = gas_topology.component_by_front[sid]
                gas_node = front_gas_node_by_segment[sid]
                if (compartment_id in compartment_to_node and
                        compartment_to_node[compartment_id] != gas_node):
                    raise ValueError(
                        "Fronts in one gas compartment must map to the same shared gas node.")
                if (gas_node in node_to_compartment and
                        node_to_compartment[gas_node] != compartment_id):
                    raise ValueError(
                        "Distinct gas compartments cannot share one gas network source node.")
                compartment_to_node[compartment_id] = gas_node
                node_to_compartment[gas_node] = compartment_id
        rheology_iterations = 0
        rheology_relative_change = 0.0
        rheology_converged = False
        for rheology_iterations in range(1, maximum_rheology_iterations + 1):
            (pressures, flows, front_pressures, gas_iterations,
             last_front_gas_path_flows, last_shared_gas_diagnostics) = solve_pressure_state(
                active, compartment_front_pressures if gas_compartment_compression else None)
            maximum_observed_gas_iterations = max(
                maximum_observed_gas_iterations, gas_iterations)
            if rheology_type == RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE:
                rheology_converged = True
                break
            target_viscosities = {}
            rheology_relative_change = 0.0
            for sid, flow in flows.items():
                if abs(flow) <= 1e-30:
                    target_viscosities[sid] = viscosities[sid]
                    continue
                velocity = abs(flow) / areas[sid]
                shear_rate = 8.0 * velocity / hydraulic_diameters[sid]
                target = viscosity_model.viscosity_at(
                    segment_temperatures[sid],
                    Quantity(shear_rate, "1/s")).to("Pa.s").value
                if not math.isfinite(target) or target <= 0:
                    raise ValueError("Apparent wax viscosity must be finite and positive.")
                target_viscosities[sid] = target
                relative_change = abs(target - viscosities[sid]) / max(
                    target, viscosities[sid], 1e-30)
                rheology_relative_change = max(
                    rheology_relative_change, relative_change)
            if rheology_relative_change <= rheology_tol:
                rheology_converged = True
                break
            for sid, target in target_viscosities.items():
                old_viscosity = viscosities[sid]
                viscosities[sid] = math.exp(
                    math.log(old_viscosity) + rheology_relax *
                    (math.log(target) - math.log(old_viscosity)))
            for sid in network.segments:
                resistances[sid] = viscosities[sid] * resistance_factors[sid]
                reynolds_factors[sid] = (
                    density.to("kg/m3").base_value * hydraulic_diameters[sid] /
                    (viscosities[sid] * areas[sid]))
        if not rheology_converged:
            raise RuntimeError(
                "Transient apparent-viscosity/rheology coupling did not converge.")
        last_front_gas_pressures = dict(front_pressures)
        for sid in filled:
            if flows[sid] < -tolerance:
                raise ValueError(
                    "Reverse flow detected in already filled directed segment {!r}.".format(
                        network.segments[sid].name))
        front_flows = {sid: flows[sid] for sid in active}
        current_reynolds = {
            sid: reynolds_factors[sid] * abs(flows[sid]) for sid in flows}
        if any(value >= 2000.0 for value in current_reynolds.values()):
            offending = sorted(
                sid for sid, value in current_reynolds.items() if value >= 2000.0)
            raise ValueError(
                "Laminar filling model is invalid at Reynolds number >= 2000 "
                "for segment(s): " + ", ".join(offending))
        if any(not math.isfinite(q) or q <= 0 for q in front_flows.values()):
            trapped_fronts = [
                sid for sid in active
                if gas_compartment_compression and
                not compartments_by_id[
                    gas_topology.component_by_front[sid]].is_vented]
            if trapped_fronts:
                raise SealedGasAirLockError(
                    trapped_fronts, time_s, fractions,
                    {sid: front_pressures[sid] for sid in trapped_fronts},
                    last_gas_state_snapshot)
            raise RuntimeError(
                "One or more active wax fronts have no positive advancing flow.")
        fraction_limited_dt = min(
            fraction_step * volumes[sid] / front_flows[sid]
            for sid in active)
        event_limited_dt = min(
            (1.0 - fractions[sid]) * volumes[sid] / front_flows[sid]
            for sid in active)
        gas_volume_limited_dt = math.inf
        if gas_compartment_compression:
            fronts_by_compartment = {}
            for sid in active:
                compartment_id = gas_topology.component_by_front[sid]
                if compartments_by_id[compartment_id].is_trapped:
                    fronts_by_compartment.setdefault(compartment_id, []).append(sid)
            limits = []
            for compartment_id, front_ids in fronts_by_compartment.items():
                total_front_flow = math.fsum(front_flows[sid] for sid in front_ids)
                gas_volume = last_gas_state_snapshot.states[
                    compartment_id].volume_m3
                limits.append(
                    maximum_gas_volume_fraction_change * gas_volume /
                    total_front_flow)
            if limits:
                gas_volume_limited_dt = min(limits)
        dt = min(max_dt, fraction_limited_dt, event_limited_dt,
                 gas_volume_limited_dt)
        event_limited = event_limited_dt <= min(
            max_dt, fraction_limited_dt, gas_volume_limited_dt) * (1.0 + 1e-12)
        if dt < min_dt and not event_limited:
            raise RuntimeError(
                "Required adaptive front-advance time step fell below minimum_time_step_s.")
        node_residual = {node: 0.0 for node in wet_nodes}
        for sid in filled:
            segment = network.segments[sid]
            q = flows[sid]
            node_residual[segment.start_node_id] += q
            node_residual[segment.end_node_id] -= q
        for sid in active:
            node_residual[network.segments[sid].start_node_id] += flows[sid]
        internal_error = max(
            (abs(node_residual[node]) for node in wet_nodes
             if node not in inlets and node not in vents), default=0.0)
        inlet_flow = math.fsum(node_residual[node] for node in inlets)
        vent_outflow = -math.fsum(
            node_residual[node] for node in vents if node in wet_nodes)
        front_flow = math.fsum(front_flows.values())
        flow_scale = max(abs(inlet_flow), abs(front_flow + vent_outflow), 1e-30)
        if abs(inlet_flow - front_flow - vent_outflow) > tolerance * flow_scale:
            raise RuntimeError("Instantaneous inlet/front/vent flow balance failed.")
        if internal_error > tolerance * flow_scale:
            raise RuntimeError("Instantaneous internal-node continuity failed.")

        before = dict(fractions)
        newly_filled = []
        for sid in active:
            increment = flows[sid] * dt / volumes[sid]
            fractions[sid] = min(1.0, fractions[sid] + increment)
            if fractions[sid] >= 1.0 - 1e-12:
                fractions[sid] = 1.0
                filled.add(sid)
                arrival[sid] = time_s + dt
                newly_filled.append(sid)
        inlet_volume += inlet_flow * dt
        vented_volume += vent_outflow * dt
        time_s += dt
        for sid in newly_filled:
            wet_nodes.add(network.segments[sid].end_node_id)
        if gas_compartment_compression:
            next_active = sorted(
                sid for sid, segment in network.segments.items()
                if sid not in filled and segment.start_node_id in wet_nodes)
            next_topology = analyze_gas_compartments(
                network, fractions, set(vents), next_active,
                wet_node_ids=wet_nodes)
            next_signature = tuple(
                (item.compartment_id,
                 tuple(sorted(item.segment_gas_volumes_m3.items())),
                 bool(item.is_vented))
                for item in next_topology.compartments)
            if next_signature != last_gas_topology_signature:
                gas_state_tracker.update(next_topology)
                last_gas_topology_signature = next_signature
                last_gas_state_snapshot = gas_state_tracker.snapshot
        current_filled_volume = math.fsum(
            fractions[sid] * volumes[sid] for sid in fractions)
        residual = inlet_volume - current_filled_volume - vented_volume
        balance_scale = max(inlet_volume, current_filled_volume + vented_volume, 1e-30)
        if abs(residual) > max(1e-15, 1e-8 * balance_scale):
            raise RuntimeError("Cumulative wax-volume conservation failed.")
        last_pressures = pressures
        last_flows = flows
        last_reynolds = current_reynolds
        history.append({
            "time_s": time_s,
            "time_step_s": dt,
            "inlet_flow_m3_s": inlet_flow,
            "front_flow_m3_s": front_flow,
            "inlet_volume_m3": inlet_volume,
            "vented_volume_m3": vented_volume,
            "filled_volume_m3": current_filled_volume,
            "volume_balance_residual_m3": residual,
            "fill_fractions": dict(fractions),
            "front_positions_m": {
                sid: fractions[sid] * network.segments[sid].length_m
                for sid in fractions},
            "node_pressures_Pa": dict(pressures),
            "segment_flows_m3_s": dict(flows),
            "segment_reynolds_numbers": dict(current_reynolds),
            "front_gas_pressures_Pa": dict(front_pressures),
            "front_gas_path_flows_m3_s": {
                sid: dict(values) for sid, values in last_front_gas_path_flows.items()},
            "gas_coupling_iterations": gas_iterations,
            "shared_gas_network_diagnostics": dict(last_shared_gas_diagnostics),
            "segment_viscosities_Pa_s": dict(viscosities),
            "rheology_coupling_iterations": rheology_iterations,
            "rheology_relative_change": rheology_relative_change,
            "gas_compartment_topology": gas_topology.to_dict(),
            "gas_compartment_state": (
                last_gas_state_snapshot.to_dict()
                if last_gas_state_snapshot is not None else None),
            "newly_filled_segments": list(newly_filled),
        })

    if gas_compartment_compression:
        final_topology = analyze_gas_compartments(
            network, fractions, set(vents), (), wet_node_ids=wet_nodes)
        final_signature = tuple(
            (item.compartment_id,
             tuple(sorted(item.segment_gas_volumes_m3.items())),
             bool(item.is_vented))
            for item in final_topology.compartments)
        if final_signature != last_gas_topology_signature:
            gas_state_tracker.update(final_topology)
            last_gas_topology_signature = final_signature
            last_gas_state_snapshot = gas_state_tracker.snapshot
        warnings.append(
            "Sealed gas pockets use an isothermal fixed-mass ideal-gas law with explicit initial absolute pressure; no gas heat transfer, dissolution, leakage or porous vent flow is modelled.")
        warnings.append(
            "Gas compression time steps are limited by the configured maximum residual-volume fraction change; a pressure-head exhaustion is reported as an air lock.")
    final_volume = math.fsum(volumes.values())
    final_residual = inlet_volume - final_volume - vented_volume
    final_flows = {
        sid: last_flows.get(sid, 0.0) for sid in network.segments}
    warnings.append(
        "Front resistance is approximated as the full-segment laminar resistance multiplied by the filled length fraction; this is exact only for uniform circular sections under the stated laminar assumptions.")
    warnings.append(
        "No temperature evolution, latent-heat coupling, cooling-driven viscosity rise, solidification blockage or mold-wall heat transfer is solved during filling.")
    return FeedNetworkFillingResult(
        "screening_estimate", time_s, dict(fractions), dict(arrival),
        {sid: fractions[sid] * network.segments[sid].length_m
         for sid in fractions},
        final_flows, dict(last_pressures), dict(last_reynolds),
        inlet_volume, vented_volume, final_volume, final_residual,
        tuple(history), tuple(warnings),
        ("Directed acyclic feed network with prescribed inlet and vent pressures.",
         ("Wax is incompressible and isothermal per segment; viscosity follows the supplied apparent-viscosity temperature/shear surface." if rheology_type == RheologyModelType.APPARENT_VISCOSITY_SURFACE else "Wax is incompressible, Newtonian and isothermal per segment during this fill calculation."),
         ("Each moving front is coupled to its explicitly supplied finite gas vent paths." if finite_venting else ("Moving fronts inject gas into one shared compressible vent network." if shared_venting else "Every moving front is assumed gas-vented at uniform declared vent pressure.")),
         "Quasi-steady one-dimensional laminar resistance governs instantaneous flow.",
         "A small minimum liquid-column fraction regularizes the zero-length front at startup.",
         ("Sealed residual gas pockets use an isothermal fixed-mass ideal-gas pressure law." if gas_compartment_compression else "Trapped residual gas pockets are rejected unless an explicit compression model is enabled."),
         "The result is feed-network filling screening, not mold-cavity filling or a validated prediction."),
        {
            "feed_network": network.to_dict(),
            "rheology_model": viscosity_model.to_dict(),
            "density": density.to_dict(),
            "segment_temperatures": {
                sid: value.to_dict() for sid, value in segment_temperatures.items()},
            "inlet_pressures": {
                node: value.to_dict() for node, value in inlet_pressures.items()},
            "vent_pressures": {
                node: value.to_dict() for node, value in vent_pressures.items()},
            "solver_controls": {
                "maximum_time_step_s": max_dt,
                "maximum_fraction_increment": fraction_step,
                "minimum_time_step_s": min_dt,
                "maximum_steps": maximum_steps,
                "continuity_tolerance": tolerance,
                "minimum_front_fraction": front_floor,
                "maximum_rheology_iterations": maximum_rheology_iterations,
                "rheology_tolerance": rheology_tol,
                "rheology_relaxation": rheology_relax,
            },
            "finite_venting": finite_venting,
            "shared_venting": shared_venting,
            "shared_gas_vent_network": (
                shared_gas_vent_network.to_dict() if shared_venting else None),
            "front_gas_node_by_segment": (
                dict(front_gas_node_by_segment) if shared_venting else None),
            "vent_paths_by_front": ({
                sid: [path.to_dict() for path in paths]
                for sid, paths in vent_paths_by_front.items()
            } if finite_venting else None),
            "gas_dynamic_viscosity": (
                gas_dynamic_viscosity.to_dict() if gas_coupling_enabled else None),
            "gas_temperature": (
                gas_temperature.to_dict() if gas_coupling_enabled else None),
            "gas_outlet_absolute_pressure": (
                gas_outlet_absolute_pressure.to_dict() if gas_coupling_enabled else None),
            "gas_specific_gas_constant_J_kg_K": gas_r,
            "vent_pressure_tolerance_Pa": gas_tol,
            "maximum_gas_coupling_iterations": maximum_gas_coupling_iterations,
            "gas_compartment_compression": gas_compartment_compression,
            "trapped_gas_initial_pressures": {
                key: value.to_dict() for key, value in trapped_gas_initial_pressures.items()},
            "maximum_gas_volume_fraction_change": maximum_gas_volume_fraction_change,
        },
        dict(last_front_gas_pressures),
        {sid: dict(values) for sid, values in last_front_gas_path_flows.items()},
        maximum_observed_gas_iterations, dict(last_shared_gas_diagnostics),
        dict(viscosities), rheology_iterations, rheology_relative_change,
        (last_gas_state_snapshot.to_dict() if last_gas_state_snapshot else {}),
    )
