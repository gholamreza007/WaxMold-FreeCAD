"""Versioned, provenance-aware engineering data contracts."""
from dataclasses import dataclass, field
from enum import Enum
import math

from .units import Quantity

SCHEMA_VERSION = 1


class DataStatus(str, Enum):
    USER_ENTERED = "user_entered"
    LITERATURE = "literature"
    SUPPLIER = "supplier"
    MEASURED = "measured"
    CALIBRATED = "calibrated"
    APPROVED = "approved"


@dataclass(frozen=True)
class ValidityRange:
    minimum: Quantity
    maximum: Quantity

    def __post_init__(self):
        if self.minimum.dimension != self.maximum.dimension:
            raise ValueError("Validity range endpoints must have matching dimensions.")
        if self.minimum.base_value > self.maximum.base_value:
            raise ValueError("Validity range minimum exceeds maximum.")

    def contains(self, quantity):
        if quantity.dimension != self.minimum.dimension:
            raise ValueError("Range check uses an incompatible quantity.")
        return self.minimum.base_value <= quantity.base_value <= self.maximum.base_value

    def to_dict(self):
        return {"minimum": self.minimum.to_dict(),
                "maximum": self.maximum.to_dict()}


@dataclass(frozen=True)
class MaterialProperty:
    name: str
    value: Quantity
    source: str
    status: DataStatus
    material_grade: str = ""
    condition: str = ""
    valid_temperature: ValidityRange = None
    uncertainty: Quantity = None
    notes: str = ""

    def __post_init__(self):
        if not str(self.name).strip():
            raise ValueError("Material property name is required.")
        if not isinstance(self.value, Quantity):
            raise TypeError("Material property value must be a Quantity.")
        if not str(self.source).strip():
            raise ValueError("Material property source/provenance is required.")
        if not isinstance(self.status, DataStatus):
            object.__setattr__(self, "status", DataStatus(self.status))
        if self.valid_temperature is not None:
            if self.valid_temperature.minimum.dimension != "temperature":
                raise ValueError("Material-property validity must be a temperature range.")
        if self.uncertainty is not None:
            if self.uncertainty.dimension != self.value.dimension or self.uncertainty.value < 0:
                raise ValueError("Uncertainty must be nonnegative and dimensionally compatible.")

    def is_valid_at(self, temperature):
        if self.valid_temperature is None:
            return None
        return self.valid_temperature.contains(temperature)

    def to_dict(self):
        return {
            "schema_version": SCHEMA_VERSION,
            "name": self.name,
            "value": self.value.to_dict(),
            "source": self.source,
            "status": self.status.value,
            "material_grade": self.material_grade,
            "condition": self.condition,
            "valid_temperature": (self.valid_temperature.to_dict()
                                  if self.valid_temperature else None),
            "uncertainty": self.uncertainty.to_dict() if self.uncertainty else None,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("Unsupported material-property schema version.")
        valid = data.get("valid_temperature")
        uncertainty = data.get("uncertainty")
        return cls(
            name=data["name"],
            value=Quantity.from_dict(data["value"]),
            source=data["source"],
            status=DataStatus(data["status"]),
            material_grade=data.get("material_grade", ""),
            condition=data.get("condition", ""),
            valid_temperature=(ValidityRange(
                Quantity.from_dict(valid["minimum"]),
                Quantity.from_dict(valid["maximum"])) if valid else None),
            uncertainty=Quantity.from_dict(uncertainty) if uncertainty else None,
            notes=data.get("notes", ""),
        )


@dataclass
class MaterialRecord:
    name: str
    category: str
    properties: dict = field(default_factory=dict)
    grade: str = ""
    condition: str = ""
    source: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self):
        if not str(self.name).strip() or not str(self.category).strip():
            raise ValueError("Material name and category are required.")
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError("Unsupported material-record schema version.")
        for key, prop in self.properties.items():
            if not isinstance(prop, MaterialProperty):
                raise TypeError("Property {!r} must be a MaterialProperty.".format(key))
            if key != prop.name:
                raise ValueError("Property dictionary key must match property name.")

    def add_property(self, prop):
        if not isinstance(prop, MaterialProperty):
            raise TypeError("Expected MaterialProperty.")
        self.properties[prop.name] = prop

    def to_dict(self):
        return {
            "schema_version": self.schema_version,
            "name": self.name,
            "category": self.category,
            "grade": self.grade,
            "condition": self.condition,
            "source": self.source,
            "properties": {key: value.to_dict()
                           for key, value in sorted(self.properties.items())},
        }

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("Unsupported material-record schema version.")
        properties = {key: MaterialProperty.from_dict(value)
                      for key, value in data.get("properties", {}).items()}
        return cls(
            name=data["name"], category=data["category"],
            properties=properties, grade=data.get("grade", ""),
            condition=data.get("condition", ""), source=data.get("source", ""),
            schema_version=data["schema_version"],
        )
