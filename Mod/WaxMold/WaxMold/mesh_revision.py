"""Append-only mesh revision history with artifact integrity verification.

This module records mesh artifacts; it does not modify or remesh them.
Rollback creates a new history entry referencing an earlier immutable artifact.
"""
from dataclasses import dataclass
import hashlib
import json
import os
import tempfile
import time
import uuid
from contextlib import contextmanager


REVISION_SCHEMA_VERSION = 1


def sha256_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while True:
            block = stream.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class MeshRevision:
    revision: int
    mesh_id: str
    artifact_uri: str
    artifact_checksum_sha256: str
    source_geometry_refs: tuple
    generator: str
    generator_version: str
    topology: str
    coordinate_unit: str
    node_count: int
    element_count: int
    status: str
    quality: dict
    parent_revision: int
    operation: str
    notes: str
    created_by: str

    def to_dict(self):
        return {
            "revision": self.revision,
            "mesh_id": self.mesh_id,
            "artifact_uri": self.artifact_uri,
            "artifact_checksum_sha256": self.artifact_checksum_sha256,
            "source_geometry_refs": list(self.source_geometry_refs),
            "generator": self.generator,
            "generator_version": self.generator_version,
            "topology": self.topology,
            "coordinate_unit": self.coordinate_unit,
            "node_count": self.node_count,
            "element_count": self.element_count,
            "status": self.status,
            "quality": dict(self.quality or {}),
            "parent_revision": self.parent_revision,
            "operation": self.operation,
            "notes": self.notes,
            "created_by": self.created_by,
        }



@contextmanager
def _manifest_lock(manifest_path, timeout=10.0):
    """Portable exclusive lock for short manifest read-modify-write transactions."""
    lock_path = manifest_path + ".lock"
    deadline = time.monotonic() + timeout
    descriptor = None
    while descriptor is None:
        try:
            descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.write(descriptor, str(os.getpid()).encode("ascii"))
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    "Timed out waiting for mesh revision manifest lock: " + lock_path)
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(descriptor)
        try:
            os.unlink(lock_path)
        except FileNotFoundError:
            pass

class MeshRevisionHistory:
    """JSON manifest for append-only mesh artifact revisions."""

    def __init__(self, manifest_path):
        if not manifest_path or not str(manifest_path).strip():
            raise ValueError("A revision manifest path is required.")
        self.manifest_path = os.path.abspath(manifest_path)

    def _empty(self):
        return {
            "schema_version": REVISION_SCHEMA_VERSION,
            "history_id": str(uuid.uuid4()),
            "current_revision": 0,
            "revisions": [],
        }

    def _load(self):
        if not os.path.exists(self.manifest_path):
            return self._empty()
        with open(self.manifest_path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
        if data.get("schema_version") != REVISION_SCHEMA_VERSION:
            raise ValueError("Unsupported mesh revision history schema.")
        revisions = data.get("revisions")
        if not isinstance(revisions, list):
            raise ValueError("Revision history entries must be a list.")
        expected = list(range(1, len(revisions) + 1))
        actual = [item.get("revision") for item in revisions]
        if actual != expected or data.get("current_revision") != len(revisions):
            raise ValueError("Mesh revision history sequence is inconsistent.")
        return data

    def _save(self, data):
        directory = os.path.dirname(self.manifest_path)
        os.makedirs(directory, exist_ok=True)
        raw = json.dumps(data, sort_keys=True, ensure_ascii=False,
                         indent=2, allow_nan=False).encode("utf-8")
        fd, temporary = tempfile.mkstemp(
            prefix=".waxmold-revisions-", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.manifest_path)
        except Exception:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def list_revisions(self):
        data = self._load()
        return tuple(dict(item) for item in data["revisions"])

    def current_revision(self):
        data = self._load()
        return data["current_revision"]

    def _record_unlocked(self, artifact, expected_current_revision=None,
               notes="", operation="generated", parent_revision=None,
               created_by="WaxMold"):
        """Append a verified artifact. Never overwrites an existing artifact."""
        required = ("artifact_uri", "checksum_sha256", "mesh_id",
                    "source_geometry_refs", "generator", "generator_version",
                    "topology", "coordinate_unit", "node_count", "element_count",
                    "status")
        if any(not hasattr(artifact, name) for name in required):
            raise TypeError("A MeshArtifact-compatible object is required.")
        artifact_path = os.path.abspath(artifact.artifact_uri)
        if not os.path.isfile(artifact_path):
            raise FileNotFoundError(artifact_path)
        actual_checksum = sha256_file(artifact_path)
        if not artifact.checksum_sha256 or actual_checksum.lower() != artifact.checksum_sha256.lower():
            raise ValueError("Mesh artifact checksum does not match the supplied artifact metadata.")
        data = self._load()
        current = data["current_revision"]
        if expected_current_revision is not None and expected_current_revision != current:
            raise RuntimeError("Mesh revision history changed; refresh before appending.")
        if parent_revision is None:
            parent_revision = current if current else None
        if parent_revision is not None and (
            isinstance(parent_revision, bool) or
            parent_revision < 1 or parent_revision > current
        ):
            raise ValueError("Parent revision must identify an existing history entry.")
        if operation not in ("generated", "remeshed", "repaired", "rollback", "imported"):
            raise ValueError("Unsupported mesh revision operation.")
        quality = artifact.quality.to_dict() if artifact.quality else {}
        revision = MeshRevision(
            revision=current + 1,
            mesh_id=str(artifact.mesh_id),
            artifact_uri=artifact_path,
            artifact_checksum_sha256=actual_checksum,
            source_geometry_refs=tuple(artifact.source_geometry_refs),
            generator=str(artifact.generator),
            generator_version=str(artifact.generator_version),
            topology=artifact.topology.value if hasattr(artifact.topology, "value") else str(artifact.topology),
            coordinate_unit=str(artifact.coordinate_unit),
            node_count=int(artifact.node_count),
            element_count=int(artifact.element_count),
            status=artifact.status.value if hasattr(artifact.status, "value") else str(artifact.status),
            quality=quality,
            parent_revision=parent_revision,
            operation=operation,
            notes=str(notes),
            created_by=str(created_by),
        )
        data["revisions"].append(revision.to_dict())
        data["current_revision"] = revision.revision
        self._save(data)
        return revision

    def _rollback_unlocked(self, target_revision, expected_current_revision=None,
                 notes="", created_by="WaxMold"):
        """Append a rollback entry referencing a previously recorded artifact."""
        data = self._load()
        current = data["current_revision"]
        if expected_current_revision is not None and expected_current_revision != current:
            raise RuntimeError("Mesh revision history changed; refresh before rollback.")
        if isinstance(target_revision, bool) or not isinstance(target_revision, int):
            raise TypeError("Target revision must be an integer.")
        if target_revision < 1 or target_revision > current:
            raise ValueError("Target revision does not exist.")
        target = data["revisions"][target_revision - 1]
        if not os.path.isfile(target["artifact_uri"]):
            raise FileNotFoundError(target["artifact_uri"])
        if sha256_file(target["artifact_uri"]) != target["artifact_checksum_sha256"]:
            raise ValueError("Target mesh artifact checksum no longer matches history.")
        entry = dict(target)
        entry.update({
            "revision": current + 1,
            "parent_revision": current,
            "operation": "rollback",
            "notes": str(notes) or "Rollback reference to revision {}".format(target_revision),
            "created_by": str(created_by),
        })
        data["revisions"].append(entry)
        data["current_revision"] = current + 1
        self._save(data)
        return dict(entry)

    def record(self, artifact, expected_current_revision=None, notes="",
               operation="generated", parent_revision=None, created_by="WaxMold"):
        with _manifest_lock(self.manifest_path):
            return self._record_unlocked(
                artifact, expected_current_revision, notes, operation,
                parent_revision, created_by)

    def rollback(self, target_revision, expected_current_revision=None,
                 notes="", created_by="WaxMold"):
        with _manifest_lock(self.manifest_path):
            return self._rollback_unlocked(
                target_revision, expected_current_revision, notes, created_by)

    def compare(self, first_revision, second_revision):
        """Return raw metadata deltas; do not infer engineering improvement."""
        data = self._load()
        for revision in (first_revision, second_revision):
            if isinstance(revision, bool) or not isinstance(revision, int):
                raise TypeError("Revision identifiers must be integers.")
            if revision < 1 or revision > data["current_revision"]:
                raise ValueError("Compared revision does not exist.")
        first = data["revisions"][first_revision - 1]
        second = data["revisions"][second_revision - 1]
        quality_delta = {}
        first_quality = first.get("quality") or {}
        second_quality = second.get("quality") or {}
        for name in sorted(set(first_quality) & set(second_quality)):
            a, b = first_quality[name], second_quality[name]
            if (isinstance(a, (int, float)) and not isinstance(a, bool) and
                    isinstance(b, (int, float)) and not isinstance(b, bool)):
                quality_delta[name] = {
                    "first": a, "second": b, "delta": b - a,
                }
        return {
            "first_revision": first_revision,
            "second_revision": second_revision,
            "same_artifact": first["artifact_checksum_sha256"] ==
                             second["artifact_checksum_sha256"],
            "same_source_geometry": first["source_geometry_refs"] ==
                                    second["source_geometry_refs"],
            "topology_changed": first["topology"] != second["topology"],
            "coordinate_unit_changed": first["coordinate_unit"] !=
                                       second["coordinate_unit"],
            "node_count_delta": second["node_count"] - first["node_count"],
            "element_count_delta": second["element_count"] - first["element_count"],
            "quality_delta": quality_delta,
            "interpretation": "Raw metadata differences only; no quality-improvement claim.",
        }

    def verify(self, revision=None):
        data = self._load()
        if revision is None:
            revision = data["current_revision"]
        if isinstance(revision, bool) or not isinstance(revision, int):
            raise TypeError("Revision must be an integer.")
        if revision < 1 or revision > data["current_revision"]:
            raise ValueError("Revision does not exist.")
        entry = data["revisions"][revision - 1]
        if not os.path.isfile(entry["artifact_uri"]):
            return {"valid": False, "reason": "artifact_missing", "revision": revision}
        actual = sha256_file(entry["artifact_uri"])
        return {
            "valid": actual == entry["artifact_checksum_sha256"],
            "reason": "ok" if actual == entry["artifact_checksum_sha256"] else "checksum_mismatch",
            "revision": revision,
            "expected_checksum": entry["artifact_checksum_sha256"],
            "actual_checksum": actual,
        }
