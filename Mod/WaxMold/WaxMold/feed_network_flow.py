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
    continuity_residual_m3_s: float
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
            "continuity_residual_m3_s": self.continuity_residual_m3_s,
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
    weighted_perimeter = 0.0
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
        perimeter = 0.5 * (left.wetted_perimeter_m + right.wetted_perimeter_m)
        weighted_perimeter += perimeter * length
    mean_area = weighted_area / total_length
    mean_perimeter = weighted_perimeter / total_length
    return resistance_factor, mean_area, 4.0 * mean_area / mean_perimeter, total_length


def solve_feed_network_flow(network, viscosity_model, segment_temperatures,
                            density, boundary_pressures,
                            mass_balance_tolerance=1e-10,
                            maximum_rheology_iterations=100,
                            rheology_tolerance=1e-7,
                            rheology_relaxation=0.5):
    """Solve steady laminar pressure-flow in a connected wax feed network.

    boundary_pressures maps fixed-pressure node IDs to pressure Quantities.
    segment_temperatures maps every segment ID to a temperature Quantity.
    Flow is positive from each segment's start node to its end node.

    Newtonian curves are solved directly. Apparent-viscosity surfaces use a
    damped fixed-point coupling between segment flow and a pipe-wall shear-rate
    estimate (8*mean_velocity/hydraulic_diameter). That shear-rate estimate
    and hydraulic-diameter treatment are approximate for non-circular ducts.
    """
    if not isinstance(network, FeedNetwork):
        raise TypeError("network must be a FeedNetwork.")
    model_type = getattr(viscosity_model, "model_type", None)
    if model_type not in (RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE,
                          RheologyModelType.APPARENT_VISCOSITY_SURFACE):
        raise TypeError("A supported WaxRheologyModel is required.")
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
    if (isinstance(maximum_rheology_iterations, bool)
            or not isinstance(maximum_rheology_iterations, int)
            or maximum_rheology_iterations < 1):
        raise ValueError("maximum_rheology_iterations must be a positive integer.")
    rheology_tolerance = float(rheology_tolerance)
    rheology_relaxation = float(rheology_relaxation)
    if not math.isfinite(rheology_tolerance) or rheology_tolerance <= 0.0:
        raise ValueError("rheology_tolerance must be finite and positive.")
    if not math.isfinite(rheology_relaxation) or not 0.0 < rheology_relaxation <= 1.0:
        raise ValueError("rheology_relaxation must be in (0, 1].")
    network.validate()
    if len(network.connected_components()) != 1:
        raise ValueError("Hydraulic solve requires one connected feed-network component.")

    resistances_factor = {}
    areas = {}
    hydraulic_diameters = {}
    viscosities = {}
    temperatures = {}
    warnings = [
        "Steady, incompressible, fully-developed laminar flow is assumed.",
        "Circular constant-section segments use Hagen-Poiseuille resistance; non-circular and tapered sections use a hydraulic-diameter approximation.",
        "Bends, junction losses, entrance/exit losses, contractions, expansion losses and 3-D gate effects are omitted.",
        "Wax temperature is uniform per segment and held fixed during this hydraulic solve.",
    ]
    for segment_id, segment in network.segments.items():
        temperature = segment_temperatures[segment_id]
        if not isinstance(temperature, Quantity) or temperature.dimension != "temperature":
            raise TypeError("Every segment temperature must be a temperature Quantity.")
        factor, area, hydraulic_diameter, _ = _segment_geometry(segment)
        if factor <= 0.0 or area <= 0.0 or hydraulic_diameter <= 0.0:
            raise ValueError("Segment hydraulic geometry is invalid.")
        temperatures[segment_id] = temperature
        resistances_factor[segment_id] = factor
        areas[segment_id] = area
        hydraulic_diameters[segment_id] = hydraulic_diameter
        if model_type == RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE:
            viscosity = viscosity_model.viscosity_at(temperature)
        else:
            rates = [point.shear_rate.base_value for point in viscosity_model.points]
            initial_rate = math.sqrt(min(rates) * max(rates))
            viscosity = viscosity_model.viscosity_at(
                temperature, Quantity(initial_rate, "1/s"))
        if not isinstance(viscosity, Quantity) or viscosity.dimension != "dynamic_viscosity":
            raise ValueError("Rheology model must return dynamic viscosity.")
        mu = viscosity.to("Pa.s").base_value
        if not math.isfinite(mu) or mu <= 0.0:
            raise ValueError("Wax viscosity must be finite and positive.")
        viscosities[segment_id] = mu

    unknown = [node_id for node_id in network.nodes if node_id not in fixed]
    index = {node_id: i for i, node_id in enumerate(unknown)}

    def solve_pressures():
        matrix = [[0.0 for _ in unknown] for _ in unknown]
        rhs = [0.0 for _ in unknown]
        for segment_id, segment in network.segments.items():
            resistance = viscosities[segment_id] * resistances_factor[segment_id]
            conductance = 1.0 / resistance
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
        solved = _solve_dense(matrix, rhs) if unknown else []
        pressure = dict(fixed)
        pressure.update({node_id: solved[index[node_id]] for node_id in unknown})
        flow = {}
        for segment_id, segment in network.segments.items():
            resistance = viscosities[segment_id] * resistances_factor[segment_id]
            flow[segment_id] = (
                pressure[segment.start_node_id] -
                pressure[segment.end_node_id]
            ) / resistance
        return pressure, flow

    coupling_iterations = 1
    converged = model_type == RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE
    for iteration in range(1, maximum_rheology_iterations + 1):
        pressures, flows = solve_pressures()
        if model_type == RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE:
            break
        updated = {}
        maximum_change = 0.0
        for segment_id, flow in flows.items():
            if abs(flow) <= 1e-30:
                updated[segment_id] = viscosities[segment_id]
                continue
            velocity = abs(flow) / areas[segment_id]
            shear_rate = 8.0 * velocity / hydraulic_diameters[segment_id]
            viscosity = viscosity_model.viscosity_at(
                temperatures[segment_id], Quantity(shear_rate, "1/s"))
            mu_new = viscosity.to("Pa.s").base_value
            if not math.isfinite(mu_new) or mu_new <= 0.0:
                raise ValueError("Apparent viscosity must be finite and positive.")
            old = viscosities[segment_id]
            maximum_change = max(maximum_change, abs(mu_new - old) / max(mu_new, old))
            updated[segment_id] = mu_new
        coupling_iterations = iteration
        if maximum_change <= rheology_tolerance:
            viscosities.update(updated)
            pressures, flows = solve_pressures()
            converged = True
            break
        for segment_id, mu_new in updated.items():
            old = viscosities[segment_id]
            viscosities[segment_id] = math.exp(
                (1.0 - rheology_relaxation) * math.log(old) +
                rheology_relaxation * math.log(mu_new))
    if not converged:
        raise RuntimeError(
            "Shear-dependent feed-network rheology did not converge within the iteration limit."
        )
    if model_type == RheologyModelType.APPARENT_VISCOSITY_SURFACE:
        warnings.append("Apparent viscosity was coupled to flow using a damped fixed-point iteration and an approximate pipe-wall shear-rate estimate.")
        warnings.append("The shear-dependent solve is only valid inside the supplied temperature/shear-rate data domain; no extrapolation is permitted.")

    velocities = {}
    reynolds = {}
    for segment_id, flow in flows.items():
        velocity = flow / areas[segment_id]
        re = (density.to("kg/m3").base_value * abs(velocity) *
              hydraulic_diameters[segment_id] / viscosities[segment_id])
        velocities[segment_id] = velocity
        reynolds[segment_id] = re
    residuals = {node_id: 0.0 for node_id in network.nodes}
    for segment_id, segment in network.segments.items():
        flow = flows[segment_id]
        residuals[segment.start_node_id] += flow
        residuals[segment.end_node_id] -= flow
    internal_residual = max((abs(residuals[node]) for node in unknown), default=0.0)
    if internal_residual > tolerance:
        raise RuntimeError("Hydraulic network continuity did not converge.")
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
    assumptions = [
        "No wax-solidification or moving-flow-front model is included.",
        "Rheology interpolation is restricted to the supplied temperature and, for apparent-viscosity surfaces, shear-rate ranges.",
        "Pressure-flow results are engineering screening, not a validated prediction.",
    ]
    return FeedNetworkFlowResult(
        status, pressures, flows, velocities, reynolds,
        {key: viscosities[key] * resistances_factor[key]
         for key in network.segments},
        inlet_flow, outlet_flow, max(internal_residual, boundary_imbalance),
        coupling_iterations, tuple(warnings), tuple(assumptions),
    )
