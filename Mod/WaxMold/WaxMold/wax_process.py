"""Traceable wax-injection process recipes and machine-cycle contracts.

This module defines inputs and provenance only. It does not claim to solve
non-Newtonian flow, heat transfer, crystallization or ejection mechanics.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import json
import uuid

from .engineering_data import DataStatus
from .units import Quantity

WAX_PROCESS_SCHEMA_VERSION = 1
_REQUIRED_SETTINGS = {
    "wax_temperature": "temperature",
    "mold_temperature": "temperature",
    "injection_pressure": "pressure",
    "fill_time": "time",
    "holding_pressure": "pressure",
    "holding_time": "time",
    "cooling_time": "time",
}
_OPTIONAL_SETTINGS = {
    "ejection_temperature": "temperature",
    "injection_rate": "volumetric_flow",
    "injection_speed": "velocity",
    "mold_open_time": "time",
    "cycle_time": "time",
    "wax_charge_mass": "mass",
}


class WaxProcessStage(str, Enum):
    PREHEAT = "preheat"
    FILL = "fill"
    HOLD = "hold"
    COOL = "cool"
    OPEN = "open"
    EJECT = "eject"


@dataclass(frozen=True)
class QuantityRange:
    minimum: Quantity
    maximum: Quantity

    def __post_init__(self):
        if self.minimum.dimension != self.maximum.dimension:
            raise ValueError("Range endpoints must have matching dimensions.")
        if self.minimum.base_value > self.maximum.base_value:
            raise ValueError("Range minimum exceeds maximum.")

    def contains(self, value):
        if value.dimension != self.minimum.dimension:
            raise ValueError("Range check uses incompatible dimensions.")
        return self.minimum.base_value <= value.base_value <= self.maximum.base_value

    def to_dict(self):
        return {"minimum": self.minimum.to_dict(),
                "maximum": self.maximum.to_dict()}

    @classmethod
    def from_dict(cls, data):
        return cls(Quantity.from_dict(data["minimum"]),
                   Quantity.from_dict(data["maximum"]))


@dataclass(frozen=True)
class ProcessParameter:
    name: str
    value: Quantity
    source: str
    status: DataStatus
    uncertainty: Quantity = None
    operating_range: QuantityRange = None
    notes: str = ""

    def __post_init__(self):
        if not str(self.name).strip():
            raise ValueError("Process parameter name is required.")
        if not isinstance(self.value, Quantity):
            raise TypeError("Process parameter value must be a Quantity.")
        if not str(self.source).strip():
            raise ValueError("Process parameter source is required.")
        if not isinstance(self.status, DataStatus):
            object.__setattr__(self, "status", DataStatus(self.status))
        if self.uncertainty is not None:
            if self.uncertainty.dimension != self.value.dimension:
                raise ValueError("Parameter uncertainty has incompatible dimensions.")
            if self.uncertainty.value < 0:
                raise ValueError("Parameter uncertainty cannot be negative.")
        if self.operating_range is not None:
            if not self.operating_range.contains(self.value):
                raise ValueError("Parameter value lies outside its operating range.")

    def to_dict(self):
        return {
            "name": self.name,
            "value": self.value.to_dict(),
            "source": self.source,
            "status": self.status.value,
            "uncertainty": self.uncertainty.to_dict() if self.uncertainty else None,
            "operating_range": (self.operating_range.to_dict()
                                if self.operating_range else None),
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            name=data["name"], value=Quantity.from_dict(data["value"]),
            source=data["source"], status=DataStatus(data["status"]),
            uncertainty=(Quantity.from_dict(data["uncertainty"])
                         if data.get("uncertainty") else None),
            operating_range=(QuantityRange.from_dict(data["operating_range"])
                             if data.get("operating_range") else None),
            notes=data.get("notes", ""),
        )


@dataclass
class WaxProcessRecipe:
    name: str
    wax_material_id: str
    settings: dict = field(default_factory=dict)
    mold_material_id: str = ""
    machine_id: str = ""
    stages: list = field(default_factory=lambda: [
        WaxProcessStage.PREHEAT, WaxProcessStage.FILL, WaxProcessStage.HOLD,
        WaxProcessStage.COOL, WaxProcessStage.OPEN, WaxProcessStage.EJECT,
    ])
    recipe_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    revision: int = 1
    created_utc: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_utc: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        if not str(self.name).strip() or not str(self.wax_material_id).strip():
            raise ValueError("Recipe name and wax material ID are required.")
        if not str(self.recipe_id).strip() or self.revision < 1:
            raise ValueError("Recipe identity and positive revision are required.")
        normalized = {}
        for key, parameter in self.settings.items():
            if key not in _REQUIRED_SETTINGS and key not in _OPTIONAL_SETTINGS:
                raise ValueError("Unsupported wax-process setting: " + str(key))
            if not isinstance(parameter, ProcessParameter):
                raise TypeError("Settings must contain ProcessParameter objects.")
            if key != parameter.name:
                raise ValueError("Setting key must match parameter name.")
            expected = (_REQUIRED_SETTINGS.get(key) or _OPTIONAL_SETTINGS[key])
            if parameter.value.dimension != expected:
                raise ValueError("{} requires {} units, not {}.".format(
                    key, expected, parameter.value.dimension))
            if key in ("fill_time", "holding_time", "cooling_time"):
                if parameter.value.base_value <= 0:
                    raise ValueError("{} must be positive.".format(key))
            if key in ("mold_open_time", "cycle_time"):
                if parameter.value.base_value < 0:
                    raise ValueError("Process durations cannot be negative.")
            if key in ("injection_pressure", "holding_pressure",
                       "injection_rate", "injection_speed", "wax_charge_mass"):
                if parameter.value.base_value <= 0:
                    raise ValueError("{} must be positive.".format(key))
            normalized[key] = parameter
        self.settings = normalized
        stages = [stage if isinstance(stage, WaxProcessStage)
                  else WaxProcessStage(stage) for stage in self.stages]
        if len(set(stages)) != len(stages):
            raise ValueError("Wax process stages must not be duplicated.")
        self.stages = stages

    @property
    def missing_required_settings(self):
        return sorted(set(_REQUIRED_SETTINGS) - set(self.settings))

    @property
    def is_complete(self):
        return not self.missing_required_settings

    def validate_material_links(self, known_material_ids):
        known = set(known_material_ids)
        missing = [item for item in (self.wax_material_id, self.mold_material_id)
                   if item and item not in known]
        if missing:
            raise ValueError("Recipe references unknown material IDs: " +
                             ", ".join(missing))
        return True

    def update(self, settings=None, expected_revision=None, **changes):
        if expected_revision is not None and expected_revision != self.revision:
            raise ValueError("Recipe revision conflict; reload before updating.")
        allowed = {"name", "wax_material_id", "mold_material_id",
                   "machine_id", "stages", "metadata"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError("Unsupported recipe fields: " + ", ".join(sorted(unknown)))
        payload = self.to_dict()
        payload.update(changes)
        if settings is not None:
            payload["settings"] = {key: value.to_dict()
                                   for key, value in settings.items()}
        payload["revision"] = self.revision + 1
        payload["updated_utc"] = datetime.now(timezone.utc).isoformat()
        return WaxProcessRecipe.from_dict(payload)

    def to_dict(self):
        return {
            "schema_version": WAX_PROCESS_SCHEMA_VERSION,
            "recipe_id": self.recipe_id,
            "revision": self.revision,
            "name": self.name,
            "wax_material_id": self.wax_material_id,
            "mold_material_id": self.mold_material_id,
            "machine_id": self.machine_id,
            "stages": [stage.value for stage in self.stages],
            "settings": {key: value.to_dict()
                         for key, value in sorted(self.settings.items())},
            "created_utc": self.created_utc,
            "updated_utc": self.updated_utc,
            "metadata": dict(self.metadata),
        }

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=True, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != WAX_PROCESS_SCHEMA_VERSION:
            raise ValueError("Unsupported wax-process recipe schema version.")
        return cls(
            name=data["name"], recipe_id=data["recipe_id"],
            revision=data["revision"], wax_material_id=data["wax_material_id"],
            mold_material_id=data.get("mold_material_id", ""),
            machine_id=data.get("machine_id", ""),
            stages=list(data.get("stages", [])),
            settings={key: ProcessParameter.from_dict(value)
                      for key, value in data.get("settings", {}).items()},
            created_utc=data["created_utc"], updated_utc=data["updated_utc"],
            metadata=dict(data.get("metadata", {})),
        )

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))
