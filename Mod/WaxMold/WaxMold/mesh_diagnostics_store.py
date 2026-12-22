"""Compressed, checksummed sidecar storage for generated mesh diagnostics."""
import gzip
import hashlib
import json
import os
import tempfile
import zlib


DIAGNOSTICS_SCHEMA_VERSION = 1


def _canonical_payload(generation_report):
    required = ("defect_report", "node_coordinates", "element_connectivity", "artifact")
    if any(not hasattr(generation_report, name) for name in required):
        raise TypeError("Expected a GmshGenerationReport.")
    return {
        "schema_version": DIAGNOSTICS_SCHEMA_VERSION,
        "mesh_id": generation_report.artifact.mesh_id,
        "mesh_checksum_sha256": generation_report.artifact.checksum_sha256,
        "coordinate_unit": generation_report.artifact.coordinate_unit,
        "defect_report": generation_report.defect_report,
        "node_coordinates": {
            str(tag): list(point)
            for tag, point in generation_report.node_coordinates.items()
        },
        "element_connectivity": {
            str(tag): list(nodes)
            for tag, nodes in generation_report.element_connectivity.items()
        },
    }


def write_mesh_diagnostics(generation_report, sidecar_path):
    """Write deterministic gzip JSON atomically; return URI and SHA-256."""
    if not sidecar_path or not str(sidecar_path).strip():
        raise ValueError("A sidecar path is required.")
    payload = _canonical_payload(generation_report)
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                     separators=(",", ":"), allow_nan=False).encode("utf-8")
    compressed = gzip.compress(raw, compresslevel=6, mtime=0)
    target = os.path.abspath(sidecar_path)
    directory = os.path.dirname(target)
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".waxmold-diagnostics-", suffix=".tmp",
                                     dir=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(compressed)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    digest = hashlib.sha256(compressed).hexdigest()
    return {"uri": target, "checksum_sha256": digest,
            "compressed_bytes": len(compressed), "uncompressed_bytes": len(raw)}


def read_mesh_diagnostics(sidecar_path, expected_checksum=None,
                          expected_mesh_checksum=None):
    """Read and validate a sidecar before returning diagnostic payload."""
    if not sidecar_path or not os.path.isfile(sidecar_path):
        raise FileNotFoundError(sidecar_path)
    if not expected_checksum:
        raise ValueError("An expected sidecar SHA-256 checksum is required.")
    with open(sidecar_path, "rb") as stream:
        compressed = stream.read()
    digest = hashlib.sha256(compressed).hexdigest()
    if expected_checksum and digest.lower() != str(expected_checksum).lower():
        raise ValueError("Mesh diagnostics sidecar checksum mismatch.")
    try:
        payload = json.loads(gzip.decompress(compressed).decode("utf-8"))
    except (OSError, EOFError, zlib.error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Mesh diagnostics sidecar is corrupt or unreadable.") from exc
    if payload.get("schema_version") != DIAGNOSTICS_SCHEMA_VERSION:
        raise ValueError("Unsupported mesh diagnostics schema version.")
    if expected_mesh_checksum and payload.get("mesh_checksum_sha256") != expected_mesh_checksum:
        raise ValueError("Diagnostics belong to a different mesh artifact.")
    for key in ("defect_report", "node_coordinates", "element_connectivity",
                "coordinate_unit", "mesh_checksum_sha256"):
        if key not in payload:
            raise ValueError("Diagnostics sidecar is missing required field: " + key)
    return payload
