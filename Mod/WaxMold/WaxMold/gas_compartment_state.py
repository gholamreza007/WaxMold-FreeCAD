"""Mass-conserving state transfer across changing feed-network gas compartments."""
from dataclasses import dataclass
import math

from .gas_compartment_topology import GasCompartmentTopology
from .units import Quantity


@dataclass(frozen=True)
class GasCompartmentState:
    compartment_id: str
    segment_ids: tuple
    segment_gas_volumes_m3: dict
    volume_m3: float
    gas_mass_kg: float
    absolute_pressure_Pa: float
    is_vented: bool

    def to_dict(self):
        return {
            "compartment_id": self.compartment_id,
            "segment_ids": list(self.segment_ids),
            "segment_gas_volumes_m3": dict(self.segment_gas_volumes_m3),
            "volume_m3": self.volume_m3,
            "gas_mass_kg": self.gas_mass_kg,
            "absolute_pressure_Pa": self.absolute_pressure_Pa,
            "is_vented": self.is_vented,
            "is_trapped": not self.is_vented,
        }


@dataclass(frozen=True)
class GasCompartmentStateSnapshot:
    step_index: int
    states: dict
    total_gas_mass_kg: float
    cumulative_vent_mass_exchange_kg: float
    mass_balance_residual_kg: float
    status: str
    warnings: tuple

    def to_dict(self):
        return {
            "step_index": self.step_index,
            "states": {key: value.to_dict()
                       for key, value in self.states.items()},
            "total_gas_mass_kg": self.total_gas_mass_kg,
            "cumulative_vent_mass_exchange_kg":
                self.cumulative_vent_mass_exchange_kg,
            "mass_balance_residual_kg": self.mass_balance_residual_kg,
            "status": self.status,
            "warnings": list(self.warnings),
            "evidence": "feed_network_gas_compartment_mass_tracking_screening",
        }


class GasCompartmentStateTracker:
    """Track ideal-gas mass as residual feed-network compartments split/merge."""

    def __init__(self, gas_temperature, gas_specific_gas_constant,
                 outlet_absolute_pressure):
        if not isinstance(gas_temperature, Quantity) or gas_temperature.dimension != "temperature":
            raise TypeError("Gas temperature must be an absolute-temperature Quantity.")
        self.gas_temperature_K = gas_temperature.to("K").value
        if not math.isfinite(self.gas_temperature_K) or self.gas_temperature_K <= 0:
            raise ValueError("Gas temperature must be positive absolute temperature.")
        self.gas_specific_gas_constant = float(gas_specific_gas_constant)
        if (not math.isfinite(self.gas_specific_gas_constant) or
                self.gas_specific_gas_constant <= 0):
            raise ValueError("Gas specific gas constant must be positive.")
        if not isinstance(outlet_absolute_pressure, Quantity) or outlet_absolute_pressure.dimension != "pressure":
            raise TypeError("Outlet pressure must be a pressure Quantity.")
        self.outlet_absolute_pressure_Pa = outlet_absolute_pressure.to("Pa").value
        if (not math.isfinite(self.outlet_absolute_pressure_Pa) or
                self.outlet_absolute_pressure_Pa <= 0):
            raise ValueError("Outlet pressure must be positive absolute pressure.")
        self.snapshot = None

    @classmethod
    def initialize(cls, topology, gas_temperature,
                   gas_specific_gas_constant, outlet_absolute_pressure,
                   trapped_initial_pressures=None):
        tracker = cls(gas_temperature, gas_specific_gas_constant,
                      outlet_absolute_pressure)
        if not isinstance(topology, GasCompartmentTopology):
            raise TypeError("topology must be a GasCompartmentTopology.")
        trapped_initial_pressures = dict(trapped_initial_pressures or {})
        required_trapped = {
            item.compartment_id for item in topology.compartments
            if item.is_trapped}
        if set(trapped_initial_pressures) != required_trapped:
            if required_trapped:
                raise ValueError(
                    "Initial absolute pressures are required for every trapped compartment.")
            if trapped_initial_pressures:
                raise ValueError("Trapped initial pressure map contains unknown compartments.")
        states = {}
        for compartment in topology.compartments:
            if compartment.gas_volume_m3 <= 0:
                raise ValueError("Gas compartments must have positive residual volume.")
            if compartment.is_vented:
                pressure = tracker.outlet_absolute_pressure_Pa
            else:
                value = trapped_initial_pressures[compartment.compartment_id]
                if not isinstance(value, Quantity) or value.dimension != "pressure":
                    raise TypeError("Trapped initial pressures must be pressure Quantities.")
                pressure = value.to("Pa").value
                if not math.isfinite(pressure) or pressure <= 0:
                    raise ValueError("Trapped initial pressure must be positive absolute pressure.")
            mass = (
                pressure * compartment.gas_volume_m3 /
                (tracker.gas_specific_gas_constant * tracker.gas_temperature_K))
            states[compartment.compartment_id] = GasCompartmentState(
                compartment.compartment_id, tuple(compartment.segment_ids),
                dict(compartment.segment_gas_volumes_m3),
                compartment.gas_volume_m3, mass, pressure,
                compartment.is_vented)
        total_mass = math.fsum(item.gas_mass_kg for item in states.values())
        tracker.snapshot = GasCompartmentStateSnapshot(
            0, states, total_mass, 0.0, 0.0, "screening_estimate",
            ("Initial vented compartments are equilibrated to the declared outlet absolute pressure.",
             "Initial trapped-compartment pressures are explicit user inputs.",
             "Gas temperature and specific gas constant remain fixed for this state-tracking run."))
        return tracker

    def update(self, topology, new_trapped_initial_pressures=None):
        if self.snapshot is None:
            raise RuntimeError("Gas compartment tracker must be initialized first.")
        if not isinstance(topology, GasCompartmentTopology):
            raise TypeError("topology must be a GasCompartmentTopology.")
        new_trapped_initial_pressures = dict(new_trapped_initial_pressures or {})
        old_states = self.snapshot.states
        new_compartments = {
            item.compartment_id: item for item in topology.compartments}
        overlap = {}
        children_by_old = {key: [] for key in old_states}
        for old_id, old_state in old_states.items():
            for new_id, new_compartment in new_compartments.items():
                shared = set(old_state.segment_gas_volumes_m3) & set(
                    new_compartment.segment_gas_volumes_m3)
                common_volume = math.fsum(
                    min(old_state.segment_gas_volumes_m3[sid],
                        new_compartment.segment_gas_volumes_m3[sid])
                    for sid in shared)
                if common_volume > 0:
                    overlap[(old_id, new_id)] = common_volume
                    children_by_old[old_id].append(new_id)

        inherited_mass = {new_id: 0.0 for new_id in new_compartments}
        vent_exchange = 0.0
        gas_r_t = (
            self.gas_specific_gas_constant * self.gas_temperature_K)
        for old_id, old_state in old_states.items():
            children = children_by_old[old_id]
            if not children:
                if old_state.is_vented:
                    vent_exchange -= old_state.gas_mass_kg
                    continue
                raise RuntimeError(
                    "A trapped gas compartment disappeared without a resolvable "
                    "connected child; mass-conservative transfer is impossible.")
            weights = {
                new_id: overlap[(old_id, new_id)] for new_id in children}
            weight_total = math.fsum(weights.values())
            if weight_total <= 0:
                raise RuntimeError("Gas compartment transition has no positive overlap volume.")
            if old_state.is_vented:
                allocated = 0.0
                for new_id, common_volume in weights.items():
                    contribution = (
                        self.outlet_absolute_pressure_Pa * common_volume /
                        gas_r_t)
                    inherited_mass[new_id] += contribution
                    allocated += contribution
                # The portion of an open compartment removed by advancing wax
                # is discharged through the still-open vent.
                vent_exchange -= old_state.gas_mass_kg - allocated
            elif len(children) == 1:
                inherited_mass[children[0]] += old_state.gas_mass_kg
            else:
                for new_id, common_volume in weights.items():
                    inherited_mass[new_id] += (
                        old_state.gas_mass_kg * common_volume / weight_total)

        new_states = {}
        for new_id, compartment in new_compartments.items():
            volume = compartment.gas_volume_m3
            if not math.isfinite(volume) or volume <= 0:
                raise ValueError("New gas compartment must have positive volume.")
            mass = inherited_mass[new_id]
            if compartment.is_vented:
                equilibrium_mass = (
                    self.outlet_absolute_pressure_Pa * volume / gas_r_t)
                vent_exchange += equilibrium_mass - mass
                mass = equilibrium_mass
                pressure = self.outlet_absolute_pressure_Pa
            else:
                if mass <= 0:
                    pressure_input = new_trapped_initial_pressures.get(new_id)
                    if not isinstance(pressure_input, Quantity) or pressure_input.dimension != "pressure":
                        raise ValueError(
                            "A newly formed trapped compartment without inherited gas "
                            "mass requires an explicit initial absolute pressure.")
                    pressure_input = pressure_input.to("Pa").value
                    if not math.isfinite(pressure_input) or pressure_input <= 0:
                        raise ValueError("New trapped initial pressure must be positive absolute pressure.")
                    mass = pressure_input * volume / gas_r_t
                pressure = mass * gas_r_t / volume
            if not math.isfinite(pressure) or pressure <= 0:
                raise RuntimeError("Gas compartment state produced invalid pressure.")
            new_states[new_id] = GasCompartmentState(
                new_id, tuple(compartment.segment_ids),
                dict(compartment.segment_gas_volumes_m3),
                volume, mass, pressure, compartment.is_vented)

        if set(new_trapped_initial_pressures) - set(new_compartments):
            raise ValueError("New trapped-pressure map contains unknown compartments.")
        new_total = math.fsum(item.gas_mass_kg for item in new_states.values())
        old_total = self.snapshot.total_gas_mass_kg
        cumulative_exchange = (
            self.snapshot.cumulative_vent_mass_exchange_kg + vent_exchange)
        residual = new_total - old_total - vent_exchange
        scale = max(new_total, old_total, abs(vent_exchange), 1e-30)
        if abs(residual) > max(1e-15, 1e-9 * scale):
            raise RuntimeError(
                "Gas compartment mass transfer failed conservation audit: " +
                repr({"residual_kg": residual, "old_mass_kg": old_total,
                      "new_mass_kg": new_total,
                      "vent_exchange_kg": vent_exchange}))
        snapshot = GasCompartmentStateSnapshot(
            self.snapshot.step_index + 1, new_states, new_total,
            cumulative_exchange, residual, "screening_estimate",
            ("Trapped compartments conserve gas mass during volume change.",
             "When one trapped compartment splits, its mass is partitioned by residual segment-volume overlap.",
             "When compartments merge, inherited gas masses are summed.",
             "Vented compartments remain at outlet pressure; displaced gas mass is recorded as vent exchange.",
             "The split allocation assumes uniform pressure and temperature at the topology-change instant."))
        self.snapshot = snapshot
        return snapshot

    def to_dict(self):
        return {
            "gas_temperature_K": self.gas_temperature_K,
            "gas_specific_gas_constant_J_kg_K":
                self.gas_specific_gas_constant,
            "outlet_absolute_pressure_Pa":
                self.outlet_absolute_pressure_Pa,
            "snapshot": self.snapshot.to_dict() if self.snapshot else None,
            "evidence": "feed_network_gas_compartment_mass_tracking_screening",
        }
