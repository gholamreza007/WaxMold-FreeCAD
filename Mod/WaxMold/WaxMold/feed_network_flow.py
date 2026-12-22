"""Laminar Newtonian pressure-flow screening for wax feed networks.

This is a one-dimensional hydraulic-network model. Circular constant-section
segments use the exact fully-developed laminar Hagen-Poiseuille resistance.
Non-circular and tapered sections use an explicitly approximate hydraulic-
diameter formulation. The module does not model fronts, free surfaces,
compressibility, entrance losses, bends, gates as 3-D contractions, cooling,
solidification or turbulent flow.
"""
from dataclasses import dataclass
import math

from .feed_network import FeedNetwork, CrossSectionType
from .units import Quantity
from .wax_rheology import RheologyModelType


@dataclass(frozen=True)
class FeedNetworkFlowResult:
    status: str
    node_pressures_Pa: dict
    segment_flows_m3_s: dict
    segment_mean_velocities_m_s: dict
    segment_reynolds_numbers: dict
    segment_resistances_Pa_s_m3: dict
    inlet_flow_m3_s: float
    outlet_flow_m3_s: float
    mass_balance_residual_m3_s: float
    iterations: int
    warnings: tuple
    assumptions: tuple

    def to_dict(self):
        return {
            "status": self.status,
            "node_pressures_Pa": dict(self.node_pressures_Pa),
            "segment_flows_m3_s": dict(self.segment_flows_m3_s),
            "segment_mean_velocities_m_s": dict(self.segment_mean_velocities_m_s),
            "segment_reynolds_numbers": dict(self.segment_reynolds_numbers),
            "segment_resistances_Pa_s_m3": dict(self.segment_resistances_Pa_s_m3),
            "inlet_flow_m3_s": self.inlet_flow_m3_s,
            "outlet_flow_m3_s": self.outlet_flow_m3_s,
            "mass_balance_residual_m3_s": self.mass_balance_residual_m3_s,
            "iterations": self.iterations,
            "warnings": list(self.warnings),
            "assumptions": list(self.assumptions),
            "evidence": "one_dimensional_laminar_hydraulic_screening_not_3d_flow_prediction",
        }


def _solve_dense(matrix, rhs):
    n = len(rhs)
    a = [list(map(float, row)) + [float(rhs[i])] for i, row in enumerate(matrix)]
    scale = max((abs(value) for row in matrix for value in row), default=0.0)
    if not math.isfinite(scale) or scale == 0.0:
        raise ValueError("Hydraulic network pressure system is singular.")
    for col in range(n):
        pivot = max(range(col, n), key=lambda row: abs(a[row][col]))
        if abs(a[pivot][col]) <= 1e-14 * scale:
            raise ValueError("Hydraulic network is disconnected from pressure boundaries.")
        a[col], a[pivot] = a[pivot], a[col]
        divisor = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= divisor
        for row in range(n):
            if row == col:
                continue
            factor = a[row][col]
            if factor == 0.0:
                continue
            for j in range(col, n + 1):
                a[row][j] -= factor * a[col][j]
    result = [a[i][n] for i in range(n)]
    if not all(math.isfinite(value) for value in result):
        raise ValueError("Hydraulic network solve produced non-finite pressures.")
    return result


def _segment_geometry(segment):
    """Return hydraulic resistance geometry and mean velocity area data."""
    sections = segment.sections
    points = segment.centerline
    if len(sections) == 1:
        intervals = [(math.dist(a, b), sections[0], sections[0])
                     for a, b in zip(points, points[1:])]
    else:
        intervals = [(math.dist(a, b), sections[i], sections[i + 1])
                     for i, (a, b) in enumerate(zip(points, points[1:]))]
    resistance_factor = 0.0
    total_length = 0.0
    weighted_area = 0.0
    for raw_length, left, right in intervals:
        length = Quantity(raw_length, segment.coordinate_unit).to("m").value
        if length <= 0.0:
            raise ValueError("Feed centerline contains a zero-length interval.")
        area = 0.5 * (left.area_m2 + right.area_m2)
        hydraulic_diameter = 0.5 * (
            left.hydraulic_diameter_m + right.hydraulic_diameter_m)
        if area <= 0.0 or hydraulic_diameter <= 0.0:
            raise ValueError("Feed segment has invalid hydraulic geometry.")
        resistance_factor += 32.0 * length / (area * hydraulic_diameter**2)
        total_length += length
        weighted_area += area * length
    return resistance_factor, weighted_area / total_length, total_length


def solve_feed_network_flow(network, viscosity_model, segment_temperatures,
                            density, boundary_pressures,
                            mass_balance_tolerance=1e-10):
    """Solve steady laminar Newtonian flow in a connected feed network.

    boundary_pressures maps fixed-pressure node IDs to pressure Quantities.
    segment_temperatures maps every segment ID to a temperature Quantity.
    Flow is positive from each segment's start node to its end node.
    """
    if not isinstance(network, FeedNetwork):
        raise TypeError("network must be a FeedNetwork.")
    if getattr(viscosity_model, "model_type", None) != RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE:
        raise NotImplementedError(
            "This network solver currently supports only Newtonian temperature curves; "
            "apparent-viscosity surfaces require a nonlinear shear-dependent network solver."
        )
    if not isinstance(density, Quantity) or density.dimension != "density" or density.base_value <= 0.0:
        raise ValueError("Wax density must be a positive density Quantity.")
    if not hasattr(segment_temperatures, "items") or set(segment_temperatures) != set(network.segments):
        raise ValueError("Segment temperature map must cover every network segment exactly.")
    if not hasattr(boundary_pressures, "items") or len(boundary_pressures) < 2:
        raise ValueError("At least two fixed-pressure boundary nodes are required.")
    fixed = {}
    for node_id, pressure in boundary_pressures.items():
        if node_id not in network.nodes:
            raise ValueError("Pressure boundary references an unknown node.")
        if not isinstance(pressure, Quantity) or pressure.dimension != "pressure":
            raise TypeError("Boundary pressures must be pressure Quantities.")
        fixed[node_id] = pressure.to("Pa").base_value
    if len(fixed) != len(boundary_pressures):
        raise ValueError("Duplicate pressure boundary nodes.")
    tolerance = float(mass_balance_tolerance)
    if not math.isfinite(tolerance) or tolerance <= 0.0:
        raise ValueError("Mass-balance tolerance must be finite and positive.")
    network.validate()
    if len(network.connected_components()) != 1:
        raise ValueError("Hydraulic solve requires one connected feed-network component.")
    if set(fixed) == set(network.nodes):
        raise ValueError("At least one internal junction node is required for a network solve.")

    resistances = {}
    areas = {}
    lengths = {}
    viscosities = {}
    warnings = [
        "Steady, incompressible, fully-developed laminar Newtonian flow is assumed.",
        "Circular constant-section segments use Hagen-Poiseuille resistance; non-circular and tapered sections use a hydraulic-diameter approximation.",
        "Bends, junction losses, entrance/exit losses, contractions, expansion losses and 3-D gate effects are omitted.",
        "Wax temperature is uniform per segment and held fixed during this hydraulic solve.",
    ]
    for segment_id, segment in network.segments.items():
        temperature = segment_temperatures[segment_id]
        if not isinstance(temperature, Quantity) or temperature.dimension != "temperature":
            raise TypeError("Every segment temperature must be a temperature Quantity.")
        viscosity = viscosity_model.viscosity_at(temperature)
        if not isinstance(viscosity, Quantity) or viscosity.dimension != "dynamic_viscosity":
            raise ValueError("Rheology model must return dynamic viscosity.")
        mu = viscosity.to("Pa.s").base_value
        if not math.isfinite(mu) or mu <= 0.0:
            raise ValueError("Wax viscosity must be finite and positive.")
        factor, area, length = _segment_geometry(segment)
        resistance = mu * factor
        if not math.isfinite(resistance) or resistance <= 0.0:
            raise ValueError("Segment hydraulic resistance is invalid.")
        resistances[segment_id] = resistance
        areas[segment_id] = area
        lengths[segment_id] = length
        viscosities[segment_id] = mu

    unknown = [node_id for node_id in network.nodes if node_id not in fixed]
    index = {node_id: i for i, node_id in enumerate(unknown)}
    matrix = [[0.0 for _ in unknown] for _ in unknown]
    rhs = [0.0 for _ in unknown]
    for segment_id, segment in network.segments.items():
        conductance = 1.0 / resistances[segment_id]
        a, b = segment.start_node_id, segment.end_node_id
        if a in index:
            ia = index[a]
            matrix[ia][ia] += conductance
            if b in index:
                matrix[ia][index[b]] -= conductance
            else:
                rhs[ia] += conductance * fixed[b]
        if b in index:
            ib = index[b]
            matrix[ib][ib] += conductance
            if a in index:
                matrix[ib][index[a]] -= conductance
            else:
                rhs[ib] += conductance * fixed[a]

    solved = _solve_dense(matrix, rhs)
    pressures = dict(fixed)
    pressures.update({node_id: solved[index[node_id]] for node_id in unknown})
    flows = {}
    velocities = {}
    reynolds = {}
    for segment_id, segment in network.segments.items():
        flow = (pressures[segment.start_node_id] -
                pressures[segment.end_node_id]) / resistances[segment_id]
        velocity = flow / areas[segment_id]
        re = density.to("kg/m3").base_value * abs(velocity) * (
            4.0 * areas[segment_id] /
            (2.0 * math.pi * math.sqrt(areas[segment_id] / math.pi))
            if all(section.section_type == CrossSectionType.CIRCULAR
                   for section in segment.sections)
            else 4.0 * areas[segment_id] /
                 (sum(section.wetted_perimeter_m for section in segment.sections) /
                  len(segment.sections))
        ) / viscosities[segment_id]
        flows[segment_id] = flow
        velocities[segment_id] = velocity
        reynolds[segment_id] = re
    residuals = {node_id: 0.0 for node_id in network.nodes}
    for segment_id, segment in network.segments.items():
        flow = flows[segment_id]
        residuals[segment.start_node_id] += flow
        residuals[segment.end_node_id] -= flow
    internal_residual = max((abs(residuals[node]) for node in unknown), default=0.0)
    if internal_residual > tolerance:
        raise RuntimeError("Hydraulic network mass balance did not converge.")
    if any(value >= 2000.0 for value in reynolds.values()):
        status = "outside_laminar_validity"
        warnings.append("At least one segment has Reynolds number >= 2000; this laminar model is not valid for that segment.")
    else:
        status = "screening_estimate"
    inlet_flow = math.fsum(residuals[node] for node in fixed if residuals[node] > 0.0)
    outlet_flow = -math.fsum(residuals[node] for node in fixed if residuals[node] < 0.0)
    boundary_imbalance = abs(inlet_flow - outlet_flow)
    if boundary_imbalance > tolerance:
        raise RuntimeError("Pressure-boundary inlet/outlet flow balance failed.")
    return FeedNetworkFlowResult(
        status, pressures, flows, velocities, reynolds, resistances,
        inlet_flow, outlet_flow, max(internal_residual, boundary_imbalance),
        1, tuple(warnings),
        ("No wax-solidification or moving-flow-front model is included.",
         "The Newtonian viscosity curve is interpolated only inside its measured/sourced temperature range.",
         "Pressure-flow results are engineering screening, not a validated prediction."),
    )
