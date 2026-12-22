"""Shared-manifold compressible gas vent network for wax-front coupling."""
from dataclasses import dataclass
import math

from .feed_network_flow import _solve_dense
from .gas_venting import VentDuct
from .units import Quantity


@dataclass(frozen=True)
class GasVentNode:
    node_id: str

    def __post_init__(self):
        if not str(self.node_id).strip():
            raise ValueError("Gas vent node ID is required.")

    def to_dict(self):
        return {"node_id": self.node_id}


@dataclass(frozen=True)
class GasVentEdge:
    edge_id: str
    start_node_id: str
    end_node_id: str
    duct: VentDuct

    def __post_init__(self):
        if not str(self.edge_id).strip():
            raise ValueError("Gas vent edge ID is required.")
        if not self.start_node_id or not self.end_node_id:
            raise ValueError("Gas vent edge requires two endpoint nodes.")
        if self.start_node_id == self.end_node_id:
            raise ValueError("Gas vent edge cannot be a self-loop.")
        if not isinstance(self.duct, VentDuct):
            raise TypeError("Gas vent edge requires a VentDuct.")

    def to_dict(self):
        return {
            "edge_id": self.edge_id,
            "start_node_id": self.start_node_id,
            "end_node_id": self.end_node_id,
            "duct": self.duct.to_dict(),
        }


class GasVentNetwork:
    """Undirected gas duct graph with one or more fixed-pressure outlets."""

    def __init__(self, name, nodes, edges, outlet_node_ids, network_id=""):
        self.name = str(name)
        node_list = list(nodes)
        edge_list = list(edges)
        self.nodes = {node.node_id: node for node in node_list}
        self.edges = {edge.edge_id: edge for edge in edge_list}
        self.outlet_node_ids = tuple(outlet_node_ids)
        self.network_id = str(network_id or self.name)
        if not self.name.strip() or not self.network_id.strip():
            raise ValueError("Gas vent network name and ID are required.")
        if len(self.nodes) != len(node_list) or len(self.edges) != len(edge_list):
            raise ValueError("Gas vent node and edge IDs must be unique.")
        if not self.nodes or not self.edges:
            raise ValueError("Gas vent network requires nodes and ducts.")
        if not self.outlet_node_ids or len(set(self.outlet_node_ids)) != len(self.outlet_node_ids):
            raise ValueError("At least one unique gas outlet node is required.")
        if any(node not in self.nodes for node in self.outlet_node_ids):
            raise ValueError("Gas outlet references an unknown node.")
        for edge in self.edges.values():
            if edge.start_node_id not in self.nodes or edge.end_node_id not in self.nodes:
                raise ValueError("Gas vent edge references an unknown node.")
        self.validate_connectivity()

    def validate_connectivity(self):
        adjacency = {node: set() for node in self.nodes}
        for edge in self.edges.values():
            adjacency[edge.start_node_id].add(edge.end_node_id)
            adjacency[edge.end_node_id].add(edge.start_node_id)
        reachable = set(self.outlet_node_ids)
        stack = list(self.outlet_node_ids)
        while stack:
            node = stack.pop()
            for neighbour in adjacency[node] - reachable:
                reachable.add(neighbour)
                stack.append(neighbour)
        if reachable != set(self.nodes):
            missing = sorted(set(self.nodes) - reachable)
            raise ValueError(
                "Every gas vent node must connect to an outlet; disconnected: " +
                ", ".join(missing))
        return True

    def to_dict(self):
        return {
            "schema_version": 1,
            "network_id": self.network_id,
            "name": self.name,
            "nodes": [node.to_dict() for node in self.nodes.values()],
            "edges": [edge.to_dict() for edge in self.edges.values()],
            "outlet_node_ids": list(self.outlet_node_ids),
        }

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != 1:
            raise ValueError("Unsupported gas vent network schema version.")
        nodes = [GasVentNode(item["node_id"]) for item in data["nodes"]]
        edges = []
        for item in data["edges"]:
            duct_data = item["duct"]
            duct = VentDuct(
                Quantity.from_dict(duct_data["length"]),
                Quantity.from_dict(duct_data["diameter"]))
            edges.append(GasVentEdge(
                item["edge_id"], item["start_node_id"],
                item["end_node_id"], duct))
        return cls(
            data["name"], nodes, edges, data["outlet_node_ids"],
            network_id=data["network_id"])


@dataclass(frozen=True)
class SharedGasVentingResult:
    node_absolute_pressures_Pa: dict
    edge_mass_flows_kg_s: dict
    edge_reynolds_numbers: dict
    source_mass_flows_kg_s: dict
    outlet_mass_flow_kg_s: float
    outlet_volume_flow_m3_s: float
    mass_balance_residual_kg_s: float
    iterations: int
    status: str
    warnings: tuple
    provenance: dict

    def to_dict(self):
        return {
            "node_absolute_pressures_Pa": dict(self.node_absolute_pressures_Pa),
            "edge_mass_flows_kg_s": dict(self.edge_mass_flows_kg_s),
            "edge_reynolds_numbers": dict(self.edge_reynolds_numbers),
            "source_mass_flows_kg_s": dict(self.source_mass_flows_kg_s),
            "outlet_mass_flow_kg_s": self.outlet_mass_flow_kg_s,
            "outlet_volume_flow_m3_s": self.outlet_volume_flow_m3_s,
            "mass_balance_residual_kg_s": self.mass_balance_residual_kg_s,
            "iterations": self.iterations,
            "status": self.status,
            "warnings": list(self.warnings),
            "provenance": dict(self.provenance),
            "evidence": "shared_manifold_isothermal_ideal_gas_laminar_network_screening",
        }


def solve_shared_gas_vent_network(
        network, source_volume_flows, gas_dynamic_viscosity, gas_temperature,
        gas_specific_gas_constant, outlet_absolute_pressure,
        pressure_tolerance_Pa=1e-3, maximum_iterations=500,
        relaxation=0.5):
    """Solve multiple moving-front gas sources discharging through shared ducts.

    Source volume flow is referenced to the local source-node absolute
    pressure. Each edge obeys mdot=(p_a^2-p_b^2)/R_edge, with
    R_edge=256*mu*L*R_specific*T/(pi*D^4).
    """
    if not isinstance(network, GasVentNetwork):
        raise TypeError("network must be a GasVentNetwork.")
    if not source_volume_flows:
        raise ValueError("At least one moving-front gas source is required.")
    sources = {}
    for node_id, flow in source_volume_flows.items():
        if node_id not in network.nodes or node_id in network.outlet_node_ids:
            raise ValueError("Gas source must reference a non-outlet network node.")
        if not isinstance(flow, Quantity) or flow.dimension != "volumetric_flow":
            raise TypeError("Gas source flows must be volumetric-flow Quantities.")
        value = flow.to("m3/s").value
        if not math.isfinite(value) or value < 0:
            raise ValueError("Gas source flow must be finite and nonnegative.")
        sources[node_id] = value
    if not isinstance(gas_dynamic_viscosity, Quantity) or gas_dynamic_viscosity.dimension != "dynamic_viscosity":
        raise TypeError("Gas dynamic viscosity must be a dynamic-viscosity Quantity.")
    mu = gas_dynamic_viscosity.to("Pa.s").value
    if not math.isfinite(mu) or mu <= 0:
        raise ValueError("Gas dynamic viscosity must be positive.")
    if not isinstance(gas_temperature, Quantity) or gas_temperature.dimension != "temperature":
        raise TypeError("Gas temperature must be an absolute-temperature Quantity.")
    temp_k = gas_temperature.to("K").value
    if not math.isfinite(temp_k) or temp_k <= 0:
        raise ValueError("Gas temperature must be positive absolute temperature.")
    gas_r = float(gas_specific_gas_constant)
    if not math.isfinite(gas_r) or gas_r <= 0:
        raise ValueError("Gas specific gas constant must be positive.")
    if not isinstance(outlet_absolute_pressure, Quantity) or outlet_absolute_pressure.dimension != "pressure":
        raise TypeError("Outlet pressure must be a pressure Quantity.")
    p_out = outlet_absolute_pressure.to("Pa").value
    if not math.isfinite(p_out) or p_out <= 0:
        raise ValueError("Outlet pressure must be positive absolute pressure.")
    tolerance = float(pressure_tolerance_Pa)
    relax = float(relaxation)
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("Pressure tolerance must be finite and positive.")
    if not math.isfinite(relax) or not 0 < relax <= 1:
        raise ValueError("Relaxation must be in (0, 1].")
    if isinstance(maximum_iterations, bool) or not isinstance(maximum_iterations, int) or maximum_iterations < 1:
        raise ValueError("Maximum iterations must be a positive integer.")

    outlets = set(network.outlet_node_ids)
    unknown = sorted(set(network.nodes) - outlets)
    index = {node: i for i, node in enumerate(unknown)}
    edge_resistances = {}
    for edge in network.edges.values():
        length = edge.duct.length.to("m").value
        diameter = edge.duct.diameter.to("m").value
        edge_resistances[edge.edge_id] = (
            256.0 * mu * length * gas_r * temp_k /
            (math.pi * diameter ** 4))
    matrix = [[0.0 for _ in unknown] for _ in unknown]
    for edge in network.edges.values():
        conductance = 1.0 / edge_resistances[edge.edge_id]
        a, b = edge.start_node_id, edge.end_node_id
        if a in index:
            ia = index[a]
            matrix[ia][ia] += conductance
            if b in index:
                matrix[ia][index[b]] -= conductance
        if b in index:
            ib = index[b]
            matrix[ib][ib] += conductance
            if a in index:
                matrix[ib][index[a]] -= conductance

    pressures = {node: p_out for node in network.nodes}
    iterations = 0
    node_potentials = {node: 0.0 for node in network.outlet_node_ids}
    for iterations in range(1, maximum_iterations + 1):
        source_mass = {
            node: pressures[node] * flow / (gas_r * temp_k)
            for node, flow in sources.items()}
        rhs = [0.0 for _ in unknown]
        for node, mass_flow in source_mass.items():
            rhs[index[node]] += mass_flow
        potentials = _solve_dense(matrix, rhs) if unknown else []
        target = dict(pressures)
        node_potentials = {node: 0.0 for node in network.outlet_node_ids}
        for node in unknown:
            potential = potentials[index[node]]
            if not math.isfinite(potential) or potential < 0.0:
                raise RuntimeError("Shared gas network produced invalid gauge-pressure-squared potential.")
            node_potentials[node] = potential
            target[node] = math.sqrt(p_out * p_out + potential)
        error = max(abs(target[node] - pressures[node]) for node in unknown)
        if error <= tolerance:
            pressures = target
            break
        pressures = {
            node: (target[node] if node in outlets else
                   pressures[node] + relax * (target[node] - pressures[node]))
            for node in pressures}
    else:
        raise RuntimeError("Shared gas vent network did not converge.")

    source_mass = {
        node: pressures[node] * flow / (gas_r * temp_k)
        for node, flow in sources.items()}
    edge_flows = {}
    edge_reynolds = {}
    node_net_outflow = {node: 0.0 for node in network.nodes}
    for edge in network.edges.values():
        mass_flow = (
            node_potentials[edge.start_node_id] -
            node_potentials[edge.end_node_id]) / edge_resistances[edge.edge_id]
        edge_flows[edge.edge_id] = mass_flow
        node_net_outflow[edge.start_node_id] += mass_flow
        node_net_outflow[edge.end_node_id] -= mass_flow
        diameter = edge.duct.diameter.to("m").value
        edge_reynolds[edge.edge_id] = (
            4.0 * abs(mass_flow) / (math.pi * mu * diameter))
    if any(value >= 2000.0 for value in edge_reynolds.values()):
        raise ValueError("Shared gas vent model is invalid at Reynolds number >= 2000.")

    node_residuals = {}
    for node in network.nodes:
        node_residuals[node] = source_mass.get(node, 0.0) - node_net_outflow[node]
    outlet_mass = math.fsum(
        -node_net_outflow[node] for node in network.outlet_node_ids)
    source_total = math.fsum(source_mass.values())
    residual = outlet_mass - source_total
    scale = max(source_total, outlet_mass, 1e-30)
    if abs(residual) > max(1e-15, 1e-8 * scale):
        raise RuntimeError("Shared gas vent outlet mass balance failed: " + repr({"residual_kg_s": residual, "source_mass_kg_s": source_total, "outlet_mass_kg_s": outlet_mass, "edge_flows_kg_s": edge_flows, "pressures_Pa": pressures}))
    bad_nodes = {
        node: node_residuals[node] for node in network.nodes
        if node not in outlets and
        abs(node_residuals[node]) > max(1e-15, 1e-8 * scale)}
    if bad_nodes:
        raise RuntimeError(
            "Shared gas vent internal-node mass balance failed: " +
            repr({"residuals_kg_s": bad_nodes,
                  "source_mass_kg_s": source_total,
                  "outlet_mass_kg_s": outlet_mass,
                  "iterations": iterations}))

    return SharedGasVentingResult(
        dict(pressures), edge_flows, edge_reynolds, source_mass,
        outlet_mass, outlet_mass * gas_r * temp_k / p_out, residual,
        iterations, "screening_estimate",
        (
            "Steady, isothermal, ideal-gas, laminar, fully developed flow in circular ducts.",
            "Multiple moving fronts inject gas into a shared manifold; all declared outlets have the same fixed absolute pressure.",
            "Gas properties are constant and caller-supplied; no property variation with temperature or pressure is solved.",
            "No vent entrance, exit, bend, junction, porous insert, leakage, fouling, inertia or non-ideal gas losses are included.",
        ),
        {
            "network": network.to_dict(),
            "source_volume_flows_m3_s": dict(sources),
            "gas_dynamic_viscosity": gas_dynamic_viscosity.to_dict(),
            "gas_temperature": gas_temperature.to_dict(),
            "gas_specific_gas_constant_J_kg_K": gas_r,
            "outlet_absolute_pressure": outlet_absolute_pressure.to_dict(),
            "pressure_tolerance_Pa": tolerance,
            "maximum_iterations": maximum_iterations,
            "relaxation": relax,
        },
    )
