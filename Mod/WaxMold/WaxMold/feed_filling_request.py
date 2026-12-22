"""Versioned, solver-ready request for transient wax feed-network filling."""
from dataclasses import dataclass, field
import json
import math

from .feed_network import FeedNetwork
from .feed_network_filling import simulate_feed_network_filling
from .units import Quantity
from .wax_rheology import WaxRheologyModel, RheologyModelType
from .gas_venting import VentDuct, VentPath
from .gas_vent_network import GasVentNetwork

FEED_FILLING_REQUEST_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class FeedFillingControls:
    maximum_time_step: Quantity = field(
        default_factory=lambda: Quantity(0.05, "s"))
    minimum_time_step: Quantity = field(
        default_factory=lambda: Quantity(1e-8, "s"))
    maximum_fraction_increment: float = 0.1
    maximum_steps: int = 200000
    continuity_tolerance: float = 1e-8
    minimum_front_fraction: float = 1e-2
    maximum_rheology_iterations: int = 100
    rheology_tolerance: float = 1e-6
    rheology_relaxation: float = 0.5
    maximum_gas_volume_fraction_change: float = 0.05

    def __post_init__(self):
        for name, value in (("maximum_time_step", self.maximum_time_step),
                            ("minimum_time_step", self.minimum_time_step)):
            if not isinstance(value, Quantity) or value.dimension != "time" or value.base_value <= 0:
                raise ValueError(name + " must be a positive time Quantity.")
        if self.minimum_time_step.base_value > self.maximum_time_step.base_value:
            raise ValueError("Minimum time step cannot exceed maximum time step.")
        fraction = float(self.maximum_fraction_increment)
        tolerance = float(self.continuity_tolerance)
        front_floor = float(self.minimum_front_fraction)
        if not math.isfinite(fraction) or not 0 < fraction <= 1:
            raise ValueError("maximum_fraction_increment must be in (0, 1].")
        if not math.isfinite(tolerance) or tolerance <= 0:
            raise ValueError("continuity_tolerance must be finite and positive.")
        if not math.isfinite(front_floor) or not 0 < front_floor < 1:
            raise ValueError("minimum_front_fraction must be in (0, 1).")
        if isinstance(self.maximum_steps, bool) or not isinstance(self.maximum_steps, int) or self.maximum_steps < 1:
            raise ValueError("maximum_steps must be a positive integer.")
        if (isinstance(self.maximum_rheology_iterations, bool) or
                not isinstance(self.maximum_rheology_iterations, int) or
                self.maximum_rheology_iterations < 1):
            raise ValueError("maximum_rheology_iterations must be a positive integer.")
        rheology_tolerance = float(self.rheology_tolerance)
        rheology_relaxation = float(self.rheology_relaxation)
        gas_volume_fraction = float(self.maximum_gas_volume_fraction_change)
        if not math.isfinite(rheology_tolerance) or rheology_tolerance <= 0:
            raise ValueError("rheology_tolerance must be finite and positive.")
        if not math.isfinite(rheology_relaxation) or not 0 < rheology_relaxation <= 1:
            raise ValueError("rheology_relaxation must be in (0, 1].")
        if not math.isfinite(gas_volume_fraction) or not 0 < gas_volume_fraction <= 0.25:
            raise ValueError("maximum_gas_volume_fraction_change must be in (0, 0.25].")
        object.__setattr__(self, "maximum_fraction_increment", fraction)
        object.__setattr__(self, "continuity_tolerance", tolerance)
        object.__setattr__(self, "minimum_front_fraction", front_floor)
        object.__setattr__(self, "rheology_tolerance", rheology_tolerance)
        object.__setattr__(self, "rheology_relaxation", rheology_relaxation)
        object.__setattr__(self, "maximum_gas_volume_fraction_change", gas_volume_fraction)

    def to_dict(self):
        return {
            "maximum_time_step": self.maximum_time_step.to_dict(),
            "minimum_time_step": self.minimum_time_step.to_dict(),
            "maximum_fraction_increment": self.maximum_fraction_increment,
            "maximum_steps": self.maximum_steps,
            "continuity_tolerance": self.continuity_tolerance,
            "minimum_front_fraction": self.minimum_front_fraction,
            "maximum_rheology_iterations": self.maximum_rheology_iterations,
            "rheology_tolerance": self.rheology_tolerance,
            "rheology_relaxation": self.rheology_relaxation,
            "maximum_gas_volume_fraction_change": self.maximum_gas_volume_fraction_change,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            Quantity.from_dict(data["maximum_time_step"]),
            Quantity.from_dict(data["minimum_time_step"]),
            data.get("maximum_fraction_increment", 0.1),
            data.get("maximum_steps", 200000),
            data.get("continuity_tolerance", 1e-8),
            data.get("minimum_front_fraction", 1e-2),
            data.get("maximum_rheology_iterations", 100),
            data.get("rheology_tolerance", 1e-6),
            data.get("rheology_relaxation", 0.5),
            data.get("maximum_gas_volume_fraction_change", 0.05),
        )


@dataclass
class FeedNetworkFillingRequest:
    name: str
    feed_network_id: str
    feed_network_revision: int
    wax_material_id: str
    rheology_model_id: str
    rheology_model_revision: int
    density: Quantity
    segment_temperatures: dict
    inlet_pressures: dict
    vent_pressures: dict
    controls: FeedFillingControls = field(default_factory=FeedFillingControls)
    request_id: str = ""
    revision: int = 1
    process_recipe_id: str = ""
    metadata: dict = field(default_factory=dict)
    vent_paths_by_front: dict = field(default_factory=dict)
    gas_dynamic_viscosity: Quantity = None
    gas_temperature: Quantity = None
    gas_specific_gas_constant: float = None
    gas_outlet_absolute_pressure: Quantity = None
    vent_pressure_tolerance_Pa: float = 1e-3
    maximum_gas_coupling_iterations: int = 50
    shared_gas_vent_network: GasVentNetwork = None
    front_gas_node_by_segment: dict = field(default_factory=dict)
    gas_compartment_compression: bool = False
    trapped_gas_initial_pressures: dict = field(default_factory=dict)

    def __post_init__(self):
        for name in ("name", "feed_network_id", "wax_material_id",
                     "rheology_model_id"):
            if not str(getattr(self, name)).strip():
                raise ValueError(name + " is required.")
        for field_name in ("feed_network_revision", "rheology_model_revision", "revision"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(field_name + " must be a positive integer.")
        if not self.request_id:
            import uuid
            self.request_id = str(uuid.uuid4())
        elif not str(self.request_id).strip():
            raise ValueError("request_id must be non-empty.")
        if not isinstance(self.density, Quantity) or self.density.dimension != "density" or self.density.base_value <= 0:
            raise ValueError("Wax density must be a positive density Quantity.")
        if not isinstance(self.controls, FeedFillingControls):
            raise TypeError("FeedFillingControls are required.")
        self.segment_temperatures = dict(self.segment_temperatures)
        self.inlet_pressures = dict(self.inlet_pressures)
        self.vent_pressures = dict(self.vent_pressures)
        self.metadata = dict(self.metadata)
        self.vent_paths_by_front = {
            sid: tuple(paths) for sid, paths in self.vent_paths_by_front.items()}
        self.front_gas_node_by_segment = dict(self.front_gas_node_by_segment)
        self.trapped_gas_initial_pressures = dict(self.trapped_gas_initial_pressures)
        if not isinstance(self.gas_compartment_compression, bool):
            raise TypeError("gas_compartment_compression must be a boolean.")
        if not self.segment_temperatures:
            raise ValueError("At least one segment temperature is required.")
        if not self.inlet_pressures or not self.vent_pressures:
            raise ValueError("At least one inlet and one vent pressure are required.")
        if set(self.inlet_pressures) & set(self.vent_pressures):
            raise ValueError("Inlet and vent node IDs must be disjoint.")
        for sid, temperature in self.segment_temperatures.items():
            if not str(sid).strip() or not isinstance(temperature, Quantity) or temperature.dimension != "temperature" or temperature.base_value <= 0:
                raise ValueError("Segment temperatures must be positive absolute temperature Quantities.")
        for mapping_name, mapping in (("inlet_pressures", self.inlet_pressures),
                                      ("vent_pressures", self.vent_pressures)):
            for node_id, pressure in mapping.items():
                if not str(node_id).strip() or not isinstance(pressure, Quantity) or pressure.dimension != "pressure":
                    raise ValueError(mapping_name + " must map node IDs to pressure Quantities.")
        shared_venting = self.shared_gas_vent_network is not None
        if self.vent_paths_by_front and shared_venting:
            raise ValueError("Choose independent vent paths or one shared gas network, not both.")
        if self.vent_paths_by_front:
            if set(self.vent_paths_by_front) != set(self.segment_temperatures):
                raise ValueError("Finite vent-path map must cover every feed segment exactly.")
            if any(not paths or any(not isinstance(path, VentPath) for path in paths)
                   for paths in self.vent_paths_by_front.values()):
                raise ValueError("Every segment requires valid finite vent paths.")
        if shared_venting:
            if not isinstance(self.shared_gas_vent_network, GasVentNetwork):
                raise TypeError("shared_gas_vent_network must be a GasVentNetwork.")
            if set(self.front_gas_node_by_segment) != set(self.segment_temperatures):
                raise ValueError("Front gas-node map must cover every feed segment exactly.")
            if any(node not in self.shared_gas_vent_network.nodes or
                   node in self.shared_gas_vent_network.outlet_node_ids
                   for node in self.front_gas_node_by_segment.values()):
                raise ValueError("Every front must map to a valid non-outlet gas node.")
        elif self.front_gas_node_by_segment:
            raise ValueError("Front gas-node mapping requires a shared gas network.")
        gas_coupling = bool(self.vent_paths_by_front) or shared_venting
        if gas_coupling and self.gas_compartment_compression:
            raise ValueError("Choose finite venting or sealed gas-compartment compression, not both.")
        if self.gas_compartment_compression and self.gas_dynamic_viscosity is not None:
            raise ValueError("Gas dynamic viscosity is only used by finite vent-path coupling.")
        if gas_coupling or self.gas_compartment_compression:
            if not isinstance(self.gas_temperature, Quantity) or self.gas_temperature.dimension != "temperature" or self.gas_temperature.base_value <= 0:
                raise ValueError("Gas analysis requires positive absolute gas temperature.")
            if not isinstance(self.gas_outlet_absolute_pressure, Quantity) or self.gas_outlet_absolute_pressure.dimension != "pressure" or self.gas_outlet_absolute_pressure.base_value <= 0:
                raise ValueError("Gas analysis requires positive absolute outlet pressure.")
            gas_r = float(self.gas_specific_gas_constant)
            if not math.isfinite(gas_r) or gas_r <= 0:
                raise ValueError("Gas specific gas constant must be positive.")
            if gas_coupling:
                if not isinstance(self.gas_dynamic_viscosity, Quantity) or self.gas_dynamic_viscosity.dimension != "dynamic_viscosity" or self.gas_dynamic_viscosity.base_value <= 0:
                    raise ValueError("Finite vent coupling requires positive gas dynamic viscosity.")
                tolerance = float(self.vent_pressure_tolerance_Pa)
                if not math.isfinite(tolerance) or tolerance <= 0:
                    raise ValueError("Vent pressure tolerance must be positive.")
                if isinstance(self.maximum_gas_coupling_iterations, bool) or not isinstance(self.maximum_gas_coupling_iterations, int) or self.maximum_gas_coupling_iterations < 1:
                    raise ValueError("Maximum gas coupling iterations must be positive.")
            for compartment_id, pressure in self.trapped_gas_initial_pressures.items():
                if not str(compartment_id).strip() or not isinstance(pressure, Quantity) or pressure.dimension != "pressure" or pressure.to("Pa").value <= 0:
                    raise ValueError("Trapped gas initial pressures must be positive absolute pressure Quantities.")
        elif any(value is not None for value in (
                self.gas_dynamic_viscosity, self.gas_temperature,
                self.gas_specific_gas_constant, self.gas_outlet_absolute_pressure)):
            raise ValueError("Gas properties require finite venting or sealed gas compression.")
        elif self.trapped_gas_initial_pressures:
            raise ValueError("Initial trapped-gas pressures require sealed gas compression.")

    def to_dict(self):
        return {
            "schema_version": FEED_FILLING_REQUEST_SCHEMA_VERSION,
            "request_id": self.request_id,
            "revision": self.revision,
            "name": self.name,
            "feed_network_id": self.feed_network_id,
            "feed_network_revision": self.feed_network_revision,
            "wax_material_id": self.wax_material_id,
            "rheology_model_id": self.rheology_model_id,
            "rheology_model_revision": self.rheology_model_revision,
            "process_recipe_id": self.process_recipe_id,
            "density": self.density.to_dict(),
            "segment_temperatures": {
                key: value.to_dict() for key, value in sorted(self.segment_temperatures.items())},
            "inlet_pressures": {
                key: value.to_dict() for key, value in sorted(self.inlet_pressures.items())},
            "vent_pressures": {
                key: value.to_dict() for key, value in sorted(self.vent_pressures.items())},
            "controls": self.controls.to_dict(),
            "metadata": dict(self.metadata),
            "vent_paths_by_front": {
                sid: [path.to_dict() for path in paths]
                for sid, paths in sorted(self.vent_paths_by_front.items())},
            "gas_dynamic_viscosity": (
                self.gas_dynamic_viscosity.to_dict() if self.gas_dynamic_viscosity else None),
            "gas_temperature": (
                self.gas_temperature.to_dict() if self.gas_temperature else None),
            "gas_specific_gas_constant": self.gas_specific_gas_constant,
            "gas_outlet_absolute_pressure": (
                self.gas_outlet_absolute_pressure.to_dict()
                if self.gas_outlet_absolute_pressure else None),
            "vent_pressure_tolerance_Pa": self.vent_pressure_tolerance_Pa,
            "maximum_gas_coupling_iterations": self.maximum_gas_coupling_iterations,
            "shared_gas_vent_network": (
                self.shared_gas_vent_network.to_dict()
                if self.shared_gas_vent_network else None),
            "front_gas_node_by_segment": dict(self.front_gas_node_by_segment),
            "gas_compartment_compression": self.gas_compartment_compression,
            "trapped_gas_initial_pressures": {
                key: value.to_dict() for key, value in sorted(self.trapped_gas_initial_pressures.items())},
        }

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=True, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != FEED_FILLING_REQUEST_SCHEMA_VERSION:
            raise ValueError("Unsupported feed-filling request schema version.")
        return cls(
            name=data["name"],
            feed_network_id=data["feed_network_id"],
            feed_network_revision=data["feed_network_revision"],
            wax_material_id=data["wax_material_id"],
            rheology_model_id=data["rheology_model_id"],
            rheology_model_revision=data["rheology_model_revision"],
            density=Quantity.from_dict(data["density"]),
            segment_temperatures={
                key: Quantity.from_dict(value)
                for key, value in data["segment_temperatures"].items()},
            inlet_pressures={
                key: Quantity.from_dict(value)
                for key, value in data["inlet_pressures"].items()},
            vent_pressures={
                key: Quantity.from_dict(value)
                for key, value in data["vent_pressures"].items()},
            controls=FeedFillingControls.from_dict(data["controls"]),
            request_id=data["request_id"],
            revision=data["revision"],
            process_recipe_id=data.get("process_recipe_id", ""),
            metadata=dict(data.get("metadata", {})),
            vent_paths_by_front={
                sid: tuple(VentPath(
                    item["path_id"], tuple(VentDuct(
                        Quantity.from_dict(duct["length"]),
                        Quantity.from_dict(duct["diameter"]))
                        for duct in item["ducts"])) for item in paths)
                for sid, paths in data.get("vent_paths_by_front", {}).items()},
            gas_dynamic_viscosity=(
                Quantity.from_dict(data["gas_dynamic_viscosity"])
                if data.get("gas_dynamic_viscosity") else None),
            gas_temperature=(
                Quantity.from_dict(data["gas_temperature"])
                if data.get("gas_temperature") else None),
            gas_specific_gas_constant=data.get("gas_specific_gas_constant"),
            gas_outlet_absolute_pressure=(
                Quantity.from_dict(data["gas_outlet_absolute_pressure"])
                if data.get("gas_outlet_absolute_pressure") else None),
            vent_pressure_tolerance_Pa=data.get("vent_pressure_tolerance_Pa", 1e-3),
            maximum_gas_coupling_iterations=data.get("maximum_gas_coupling_iterations", 50),
            shared_gas_vent_network=(
                GasVentNetwork.from_dict(data["shared_gas_vent_network"])
                if data.get("shared_gas_vent_network") else None),
            front_gas_node_by_segment=dict(data.get("front_gas_node_by_segment", {})),
            gas_compartment_compression=data.get("gas_compartment_compression", False),
            trapped_gas_initial_pressures={
                key: Quantity.from_dict(value) for key, value in
                data.get("trapped_gas_initial_pressures", {}).items()},
        )

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))

    def execute(self, network, rheology_model):
        if not isinstance(network, FeedNetwork):
            raise TypeError("A FeedNetwork is required.")
        if not isinstance(rheology_model, WaxRheologyModel):
            raise TypeError("A WaxRheologyModel is required.")
        if network.network_id != self.feed_network_id:
            raise ValueError("Feed-network identity does not match the request.")
        if network.revision != self.feed_network_revision:
            raise ValueError("Feed-network revision is stale; rebuild the analysis request.")
        if rheology_model.model_id != self.rheology_model_id:
            raise ValueError("Rheology-model identity does not match the request.")
        if rheology_model.revision != self.rheology_model_revision:
            raise ValueError("Rheology-model revision is stale; rebuild the analysis request.")
        if set(self.segment_temperatures) != set(network.segments):
            raise ValueError("Request segment-temperature map does not match the feed network.")
        return simulate_feed_network_filling(
            network, rheology_model, self.segment_temperatures, self.density,
            self.inlet_pressures, self.vent_pressures,
            maximum_time_step_s=self.controls.maximum_time_step.to("s").value,
            minimum_time_step_s=self.controls.minimum_time_step.to("s").value,
            maximum_fraction_increment=self.controls.maximum_fraction_increment,
            maximum_steps=self.controls.maximum_steps,
            continuity_tolerance=self.controls.continuity_tolerance,
            minimum_front_fraction=self.controls.minimum_front_fraction,
            vent_paths_by_front=(self.vent_paths_by_front or None),
            gas_dynamic_viscosity=self.gas_dynamic_viscosity,
            gas_temperature=self.gas_temperature,
            gas_specific_gas_constant=self.gas_specific_gas_constant,
            gas_outlet_absolute_pressure=self.gas_outlet_absolute_pressure,
            vent_pressure_tolerance_Pa=self.vent_pressure_tolerance_Pa,
            maximum_gas_coupling_iterations=self.maximum_gas_coupling_iterations,
            shared_gas_vent_network=self.shared_gas_vent_network,
            front_gas_node_by_segment=(self.front_gas_node_by_segment or None),
            maximum_rheology_iterations=self.controls.maximum_rheology_iterations,
            rheology_tolerance=self.controls.rheology_tolerance,
            rheology_relaxation=self.controls.rheology_relaxation,
            gas_compartment_compression=self.gas_compartment_compression,
            trapped_gas_initial_pressures=self.trapped_gas_initial_pressures,
            maximum_gas_volume_fraction_change=self.controls.maximum_gas_volume_fraction_change,
        )
