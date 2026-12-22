"""Versioned material library with provenance and reference integrity.

The library stores schemas, not guessed material-property values. Every property
continues to carry its own source, units, status and applicability range.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import json
import uuid

from .engineering_data import MaterialRecord

LIBRARY_SCHEMA_VERSION = 1


class MaterialCategory(str, Enum):
    WAX = "wax"
    ALLOY = "alloy"
    CERAMIC = "ceramic"
    MOLD_MATERIAL = "mold_material"
    BINDER = "binder"
    TOOLING = "tooling"
    EQUIPMENT = "equipment"
    OTHER = "other"


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _new_id():
    return str(uuid.uuid4())


@dataclass
class MaterialLibraryEntry:
    record: MaterialRecord
    material_id: str = field(default_factory=_new_id)
    revision: int = 1
    created_utc: str = field(default_factory=_utc_now)
    updated_utc: str = field(default_factory=_utc_now)
    tags: list = field(default_factory=list)
    notes: str = ""

    def __post_init__(self):
        if not isinstance(self.record, MaterialRecord):
            raise TypeError("Entry record must be a MaterialRecord.")
        if not str(self.material_id).strip() or self.revision < 1:
            raise ValueError("Material ID and positive revision are required.")
        try:
            MaterialCategory(self.record.category)
        except ValueError:
            raise ValueError("Unsupported material category: " + self.record.category)
        if len(set(self.tags)) != len(self.tags):
            raise ValueError("Material tags must be unique.")

    def to_dict(self):
        return {
            "material_id": self.material_id,
            "revision": self.revision,
            "created_utc": self.created_utc,
            "updated_utc": self.updated_utc,
            "record": self.record.to_dict(),
            "tags": list(self.tags),
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            record=MaterialRecord.from_dict(data["record"]),
            material_id=data["material_id"], revision=data["revision"],
            created_utc=data["created_utc"], updated_utc=data["updated_utc"],
            tags=list(data.get("tags", [])), notes=data.get("notes", ""),
        )


class MaterialLibrary:
    """In-memory repository; persistence is explicit through JSON or project adapter."""

    def __init__(self, library_id=None, entries=None, references=None,
                 revision=1):
        self.library_id = library_id or _new_id()
        self.revision = int(revision)
        self.entries = dict(entries or {})
        self.references = {key: set(value)
                           for key, value in (references or {}).items()}
        if self.revision < 1 or not self.library_id:
            raise ValueError("Invalid material-library identity or revision.")
        for key, entry in self.entries.items():
            if key != entry.material_id or not isinstance(entry, MaterialLibraryEntry):
                raise ValueError("Library entries must be indexed by material ID.")
        self.validate_references()

    def add(self, record, tags=None, notes=""):
        entry = MaterialLibraryEntry(record=record, tags=list(tags or []),
                                     notes=notes)
        self.entries[entry.material_id] = entry
        self._touch()
        return entry

    def update(self, material_id, record, expected_revision, tags=None,
               notes=None):
        current = self.get(material_id)
        if current.revision != expected_revision:
            raise ValueError("Material revision conflict; reload before updating.")
        replacement = MaterialLibraryEntry(
            record=record, material_id=current.material_id,
            revision=current.revision + 1,
            created_utc=current.created_utc, updated_utc=_utc_now(),
            tags=list(current.tags if tags is None else tags),
            notes=current.notes if notes is None else notes,
        )
        self.entries[material_id] = replacement
        self._touch()
        return replacement

    def get(self, material_id):
        try:
            return self.entries[material_id]
        except KeyError:
            raise KeyError("Unknown material ID: " + str(material_id))

    def search(self, text_query=None, category=None, grade=None, status=None,
               tags=None):
        query = (text_query or "").strip().casefold()
        category_value = MaterialCategory(category).value if category else None
        status_value = getattr(status, "value", status)
        required_tags = set(tags or [])
        matches = []
        for entry in self.entries.values():
            record = entry.record
            haystack = " ".join((record.name, record.category, record.grade,
                                 record.condition, record.source, entry.notes,
                                 " ".join(entry.tags))).casefold()
            if query and query not in haystack:
                continue
            if category_value and record.category != category_value:
                continue
            if grade and record.grade.casefold() != grade.casefold():
                continue
            if required_tags and not required_tags.issubset(set(entry.tags)):
                continue
            if status_value and not any(
                    prop.status.value == status_value
                    for prop in record.properties.values()):
                continue
            matches.append(entry)
        return sorted(matches, key=lambda item: (
            item.record.category, item.record.name.casefold(),
            item.record.grade.casefold(), item.material_id))

    def add_reference(self, owner_id, material_id):
        if not str(owner_id).strip():
            raise ValueError("Reference owner ID is required.")
        self.get(material_id)
        refs = self.references.setdefault(material_id, set())
        if owner_id not in refs:
            refs.add(owner_id)
            self._touch()

    def remove_reference(self, owner_id, material_id):
        refs = self.references.get(material_id, set())
        if owner_id in refs:
            refs.remove(owner_id)
            if not refs:
                self.references.pop(material_id, None)
            self._touch()

    def remove(self, material_id):
        self.get(material_id)
        owners = sorted(self.references.get(material_id, set()))
        if owners:
            raise ValueError("Material is referenced by: " + ", ".join(owners))
        del self.entries[material_id]
        self._touch()

    def validate_references(self):
        missing = set(self.references) - set(self.entries)
        if missing:
            raise ValueError("References point to missing materials: " +
                             ", ".join(sorted(missing)))
        return True

    def _touch(self):
        self.revision += 1

    def to_dict(self):
        self.validate_references()
        return {
            "schema_version": LIBRARY_SCHEMA_VERSION,
            "library_id": self.library_id,
            "revision": self.revision,
            "entries": {key: value.to_dict()
                        for key, value in sorted(self.entries.items())},
            "references": {key: sorted(value)
                           for key, value in sorted(self.references.items())},
        }

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=True, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != LIBRARY_SCHEMA_VERSION:
            raise ValueError("Unsupported material-library schema version.")
        entries = {key: MaterialLibraryEntry.from_dict(value)
                   for key, value in data.get("entries", {}).items()}
        return cls(
            library_id=data["library_id"], revision=data["revision"],
            entries=entries,
            references={key: set(value)
                        for key, value in data.get("references", {}).items()},
        )

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))
