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

    @staticmethod
    def _validate_topology(topology):
        if not isinstance(topology, GasCompartmentTopology):
            raise TypeError("topology must be a GasCompartmentTopology.")
        ids = [item.compartment_id for item in topology.compartments]
        if any(not str(value).strip() for value in ids) or len(set(ids)) != len(ids):
            raise ValueError("Gas-compartment IDs must be unique and non-empty.")
        assigned_segments = set()
        assigned_fronts = {}
        total_volume = 0.0
        for item in topology.compartments:
            if not item.segment_ids or not isinstance(item.segment_gas_volumes_m3, dict):
                raise ValueError("Every gas compartment requires segment-volume data.")
            if set(item.segment_ids) != set(item.segment_gas_volumes_m3):
                raise ValueError("Gas-compartment segment IDs and volume map differ.")
            if assigned_segments & set(item.segment_ids):
                raise ValueError("A feed segment cannot belong to multiple gas compartments.")
            assigned_segments.update(item.segment_ids)
            values = []
            for sid, raw in item.segment_gas_volumes_m3.items():
                value = float(raw)
                if not math.isfinite(value) or value <= 0:
                    raise ValueError("Residual segment gas volumes must be finite and positive.")
                values.append(value)
            volume = math.fsum(values)
            declared = float(item.gas_volume_m3)
            if not math.isfinite(declared) or declared <= 0:
                raise ValueError("Gas-compartment volume must be finite and positive.")
            if abs(volume - declared) > max(1e-18, 1e-10 * max(volume, declared)):
                raise ValueError("Gas-compartment volume does not match its segment volumes.")
            if bool(item.vent_node_ids) != bool(item.is_vented):
                raise ValueError("Gas-compartment vent classification is inconsistent.")
            if len(set(item.front_segment_ids)) != len(item.front_segment_ids):
                raise ValueError("Gas-compartment front IDs must be unique.")
            if not set(item.front_segment_ids).issubset(set(item.segment_ids)):
                raise ValueError("Gas-compartment fronts must belong to its segment set.")
            for sid in item.front_segment_ids:
                if sid in assigned_fronts:
                    raise ValueError("An active front cannot belong to multiple compartments.")
                assigned_fronts[sid] = item.compartment_id
            total_volume += volume
        if dict(topology.component_by_front) != assigned_fronts:
            raise ValueError("Front-to-compartment index does not match compartment manifests.")
        declared_total = float(topology.total_residual_gas_volume_m3)
        if (not math.isfinite(declared_total) or
                abs(total_volume - declared_total) >
                max(1e-18, 1e-10 * max(total_volume, declared_total))):
            raise ValueError("Total residual gas volume does not match compartment volumes.")

    @classmethod
    def initialize(cls, topology, gas_temperature,
                   gas_specific_gas_constant, outlet_absolute_pressure,
                   trapped_initial_pressures=None):
        tracker = cls(gas_temperature, gas_specific_gas_constant,
                      outlet_absolute_pressure)
        cls._validate_topology(topology)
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

    def update(self, topology):
        if self.snapshot is None:
            raise RuntimeError("Gas compartment tracker must be initialized first.")
        self._validate_topology(topology)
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
                    raise ValueError(
                        "A newly formed trapped compartment must inherit gas mass "
                        "from a previous connected compartment.")
                pressure = mass * gas_r_t / volume
            if not math.isfinite(pressure) or pressure <= 0:
                raise RuntimeError("Gas compartment state produced invalid pressure.")
            new_states[new_id] = GasCompartmentState(
                new_id, tuple(compartment.segment_ids),
                dict(compartment.segment_gas_volumes_m3),
                volume, mass, pressure, compartment.is_vented)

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
