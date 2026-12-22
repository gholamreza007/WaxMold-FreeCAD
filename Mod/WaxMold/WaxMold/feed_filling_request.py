"""Versioned, solver-ready request for transient wax feed-network filling."""
from dataclasses import dataclass, field
import json
import math

from .feed_network import FeedNetwork
from .feed_network_filling import simulate_feed_network_filling
from .units import Quantity
from .wax_rheology import WaxRheologyModel, RheologyModelType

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
        object.__setattr__(self, "maximum_fraction_increment", fraction)
        object.__setattr__(self, "continuity_tolerance", tolerance)
        object.__setattr__(self, "minimum_front_fraction", front_floor)

    def to_dict(self):
        return {
            "maximum_time_step": self.maximum_time_step.to_dict(),
            "minimum_time_step": self.minimum_time_step.to_dict(),
            "maximum_fraction_increment": self.maximum_fraction_increment,
            "maximum_steps": self.maximum_steps,
            "continuity_tolerance": self.continuity_tolerance,
            "minimum_front_fraction": self.minimum_front_fraction,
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

    def __post_init__(self):
        for name in ("name", "feed_network_id", "wax_material_id",
                     "rheology_model_id"):
            if not str(getattr(self, name)).strip():
                raise ValueError(name + " is required.")
        if isinstance(self.feed_network_revision, bool) or self.feed_network_revision < 1:
            raise ValueError("feed_network_revision must be positive.")
        if isinstance(self.rheology_model_revision, bool) or self.rheology_model_revision < 1:
            raise ValueError("rheology_model_revision must be positive.")
        if isinstance(self.revision, bool) or self.revision < 1:
            raise ValueError("Request revision must be positive.")
        if not self.request_id:
            import uuid
            self.request_id = str(uuid.uuid4())
        if not isinstance(self.density, Quantity) or self.density.dimension != "density" or self.density.base_value <= 0:
            raise ValueError("Wax density must be a positive density Quantity.")
        if not isinstance(self.controls, FeedFillingControls):
            raise TypeError("FeedFillingControls are required.")
        self.segment_temperatures = dict(self.segment_temperatures)
        self.inlet_pressures = dict(self.inlet_pressures)
        self.vent_pressures = dict(self.vent_pressures)
        self.metadata = dict(self.metadata)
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
        if rheology_model.model_type != RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE:
            raise NotImplementedError(
                "This transient filling request currently requires Newtonian temperature-curve rheology.")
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
        )
