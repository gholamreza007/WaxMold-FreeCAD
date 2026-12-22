"""Versioned, serializable project model for WaxMold engineering workflows.

This module is independent of FreeCAD document objects. It defines stable project
identity, revisioned domain objects and explicit object-link integrity.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import uuid

PROJECT_SCHEMA_VERSION = 1
OBJECT_SCHEMA_VERSION = 1


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _new_id():
    return str(uuid.uuid4())


@dataclass
class ProjectObject:
    object_type: str
    data: dict
    object_id: str = field(default_factory=_new_id)
    revision: int = 1
    schema_version: int = OBJECT_SCHEMA_VERSION
    links: list = field(default_factory=list)

    def __post_init__(self):
        if not str(self.object_type).strip():
            raise ValueError("Project object type is required.")
        if not str(self.object_id).strip():
            raise ValueError("Project object ID is required.")
        if self.revision < 1 or self.schema_version != OBJECT_SCHEMA_VERSION:
            raise ValueError("Invalid project object revision or schema version.")
        if not isinstance(self.data, dict):
            raise TypeError("Project object data must be a dictionary.")
        if len(set(self.links)) != len(self.links):
            raise ValueError("Project object links must be unique.")

    def to_dict(self):
        return {
            "object_type": self.object_type,
            "object_id": self.object_id,
            "revision": self.revision,
            "schema_version": self.schema_version,
            "links": list(self.links),
            "data": self.data,
        }

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != OBJECT_SCHEMA_VERSION:
            raise ValueError("Unsupported project-object schema version.")
        return cls(
            object_type=data["object_type"], object_id=data["object_id"],
            revision=data["revision"], schema_version=data["schema_version"],
            links=list(data.get("links", [])), data=dict(data["data"]),
        )


@dataclass
class ProjectDocument:
    name: str
    project_id: str = field(default_factory=_new_id)
    schema_version: int = PROJECT_SCHEMA_VERSION
    revision: int = 1
    created_utc: str = field(default_factory=_utc_now)
    updated_utc: str = field(default_factory=_utc_now)
    metadata: dict = field(default_factory=dict)
    objects: dict = field(default_factory=dict)

    def __post_init__(self):
        if not str(self.name).strip() or not str(self.project_id).strip():
            raise ValueError("Project name and ID are required.")
        if self.schema_version != PROJECT_SCHEMA_VERSION or self.revision < 1:
            raise ValueError("Unsupported project schema or revision.")
        for key, obj in self.objects.items():
            if not isinstance(obj, ProjectObject) or key != obj.object_id:
                raise ValueError("Project object map must use matching object IDs.")
        self.validate_links()

    def add_object(self, obj):
        if not isinstance(obj, ProjectObject):
            raise TypeError("Expected ProjectObject.")
        if obj.object_id in self.objects:
            raise ValueError("Project object ID already exists.")
        missing = [link for link in obj.links if link not in self.objects]
        if missing:
            raise ValueError("Object links reference missing IDs: {}".format(
                ", ".join(missing)))
        self.objects[obj.object_id] = obj
        self._touch()

    def replace_object(self, obj):
        if not isinstance(obj, ProjectObject) or obj.object_id not in self.objects:
            raise ValueError("Cannot replace an object that is not in this project.")
        missing = [link for link in obj.links
                   if link not in self.objects and link != obj.object_id]
        if missing:
            raise ValueError("Object links reference missing IDs: {}".format(
                ", ".join(missing)))
        previous = self.objects[obj.object_id]
        if obj.revision <= previous.revision:
            raise ValueError("Replacement object revision must increase.")
        self.objects[obj.object_id] = obj
        self._touch()

    def remove_object(self, object_id):
        dependents = [obj.object_id for obj in self.objects.values()
                      if object_id in obj.links]
        if dependents:
            raise ValueError("Cannot remove object referenced by: {}".format(
                ", ".join(dependents)))
        if object_id not in self.objects:
            raise KeyError(object_id)
        del self.objects[object_id]
        self._touch()

    def validate_links(self):
        known = set(self.objects)
        for obj in self.objects.values():
            missing = [link for link in obj.links if link not in known]
            if missing:
                raise ValueError("Broken project links: {}".format(", ".join(missing)))
        return True

    def _touch(self):
        self.revision += 1
        self.updated_utc = _utc_now()

    def to_dict(self):
        self.validate_links()
        return {
            "schema_version": self.schema_version,
            "project_id": self.project_id,
            "name": self.name,
            "revision": self.revision,
            "created_utc": self.created_utc,
            "updated_utc": self.updated_utc,
            "metadata": self.metadata,
            "objects": {key: obj.to_dict()
                        for key, obj in sorted(self.objects.items())},
        }

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=True, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != PROJECT_SCHEMA_VERSION:
            raise ValueError("Unsupported project schema version.")
        objects = {key: ProjectObject.from_dict(value)
                   for key, value in data.get("objects", {}).items()}
        return cls(
            name=data["name"], project_id=data["project_id"],
            schema_version=data["schema_version"], revision=data["revision"],
            created_utc=data["created_utc"], updated_utc=data["updated_utc"],
            metadata=dict(data.get("metadata", {})), objects=objects,
        )

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))
