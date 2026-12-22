"""Extract explicit closed FreeCAD cavity solids into a versioned SI manifest.

The adapter measures CAD B-rep geometry only. It does not infer cavity filling
order, hydraulic resistance, gas connectivity, or a moving free surface.
"""
from dataclasses import dataclass
import hashlib
import json
import math

from .feed_network import FeedNetwork
from .units import Quantity


CAVITY_GEOMETRY_SCHEMA_VERSION = 1
_MM_TO_M = 1e-3


@dataclass(frozen=True)
class CavityRegionGeometry:
    region_id: str
    object_name: str
    solid_index: int
    feed_connection_node_id: str
    volume_m3: float
    surface_area_m2: float
    centroid_m: tuple
    bounds_m: tuple
    face_count: int
    edge_count: int
    vertex_count: int
    source_document_ref: str
    connection_point_m: tuple = None
    connection_distance_m: float = None
    connection_tolerance_m: float = None

    def __post_init__(self):
        if any(not isinstance(value, str) or not value.strip() for value in (
                self.region_id, self.object_name, self.feed_connection_node_id,
                self.source_document_ref)):
            raise ValueError("Cavity region, object, feed-node and source-document identifiers are required.")
        if isinstance(self.solid_index, bool) or not isinstance(self.solid_index, int) or self.solid_index < 0:
            raise ValueError("Solid index must be a non-negative integer.")
        for name in ("volume_m3", "surface_area_m2"):
            value = float(getattr(self, name))
            if not math.isfinite(value) or value <= 0:
                raise ValueError(name + " must be finite and positive.")
        if len(self.centroid_m) != 3 or len(self.bounds_m) != 6:
            raise ValueError("Cavity centroid and bounds must be 3D.")
        centroid = tuple(float(v) for v in self.centroid_m)
        bounds = tuple(float(v) for v in self.bounds_m)
        if not all(math.isfinite(v) for v in centroid + bounds):
            raise ValueError("Cavity coordinates must be finite.")
        if any(bounds[i] > bounds[i + 3] for i in range(3)):
            raise ValueError("Cavity bounds are inverted.")
        object.__setattr__(self, "centroid_m", centroid)
        object.__setattr__(self, "bounds_m", bounds)
        for name in ("face_count", "edge_count", "vertex_count"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(name + " must be a positive integer.")
        connection_values = (
            self.connection_point_m, self.connection_distance_m,
            self.connection_tolerance_m)
        if any(value is not None for value in connection_values):
            if any(value is None for value in connection_values):
                raise ValueError("Connection point, distance and tolerance must be supplied together.")
            point = tuple(float(v) for v in self.connection_point_m)
            distance = float(self.connection_distance_m)
            tolerance = float(self.connection_tolerance_m)
            if len(point) != 3 or not all(math.isfinite(v) for v in point):
                raise ValueError("Connection point must contain three finite coordinates.")
            if not math.isfinite(distance) or distance < 0:
                raise ValueError("Connection distance must be finite and non-negative.")
            if not math.isfinite(tolerance) or tolerance <= 0:
                raise ValueError("Connection tolerance must be finite and positive.")
            object.__setattr__(self, "connection_point_m", point)
            object.__setattr__(self, "connection_distance_m", distance)
            object.__setattr__(self, "connection_tolerance_m", tolerance)

    @classmethod
    def from_dict(cls, data):
        if data.get("coordinate_unit") != "m" or data.get("volume_unit") != "m^3" or data.get("area_unit") != "m^2":
            raise ValueError("Unsupported cavity-region measurement units.")
        return cls(
            region_id=data["region_id"],
            object_name=data["object_name"],
            solid_index=data["solid_index"],
            feed_connection_node_id=data["feed_connection_node_id"],
            volume_m3=data["volume_m3"],
            surface_area_m2=data["surface_area_m2"],
            centroid_m=tuple(data["centroid_m"]),
            bounds_m=tuple(data["bounds_m"]),
            face_count=data["face_count"],
            edge_count=data["edge_count"],
            vertex_count=data["vertex_count"],
            source_document_ref=data["source_document_ref"],
            connection_point_m=(tuple(data["connection_point_m"]) if data.get("connection_point_m") is not None else None),
            connection_distance_m=data.get("connection_distance_m"),
            connection_tolerance_m=data.get("connection_tolerance_m"),
        )

    def to_dict(self):
        return {
            "region_id": self.region_id,
            "object_name": self.object_name,
            "solid_index": self.solid_index,
            "feed_connection_node_id": self.feed_connection_node_id,
            "volume_m3": self.volume_m3,
            "surface_area_m2": self.surface_area_m2,
            "centroid_m": list(self.centroid_m),
            "bounds_m": list(self.bounds_m),
            "face_count": self.face_count,
            "edge_count": self.edge_count,
            "vertex_count": self.vertex_count,
            "source_document_ref": self.source_document_ref,
            "connection_point_m": (list(self.connection_point_m) if self.connection_point_m is not None else None),
            "connection_distance_m": self.connection_distance_m,
            "connection_tolerance_m": self.connection_tolerance_m,
            "coordinate_unit": "m",
            "volume_unit": "m^3",
            "area_unit": "m^2",
            "evidence": "freecad_brep_kernel_measurement_not_filling_validation",
        }


@dataclass(frozen=True)
class CavityGeometryManifest:
    manifest_id: str
    revision: int
    geometry_document_ref: str
    feed_network_id: str
    feed_network_revision: int
    regions: tuple
    schema_version: int = CAVITY_GEOMETRY_SCHEMA_VERSION

    def __post_init__(self):
        if self.schema_version != CAVITY_GEOMETRY_SCHEMA_VERSION:
            raise ValueError("Unsupported cavity geometry schema version.")
        if any(not isinstance(value, str) or not value.strip() for value in (
                self.manifest_id, self.geometry_document_ref, self.feed_network_id)):
            raise ValueError("Manifest, geometry document and feed-network identifiers are required.")
        if (isinstance(self.revision, bool) or not isinstance(self.revision, int) or
                self.revision < 1):
            raise ValueError("Manifest revision must be a positive integer.")
        if (isinstance(self.feed_network_revision, bool) or
                not isinstance(self.feed_network_revision, int) or
                self.feed_network_revision < 1):
            raise ValueError("Feed-network revision must be a positive integer.")
        regions = tuple(self.regions)
        if not regions or any(not isinstance(x, CavityRegionGeometry) for x in regions):
            raise ValueError("At least one valid cavity solid region is required.")
        object.__setattr__(self, "regions", regions)
        ids = [x.region_id for x in regions]
        if len(ids) != len(set(ids)):
            raise ValueError("Cavity region IDs must be unique.")

    @property
    def total_volume_m3(self):
        return math.fsum(item.volume_m3 for item in self.regions)

    def validate_against_feed_network(self, network):
        if not isinstance(network, FeedNetwork):
            raise TypeError("A FeedNetwork is required.")
        if network.network_id != self.feed_network_id:
            raise ValueError("Cavity manifest belongs to a different feed network.")
        if network.revision != self.feed_network_revision:
            raise ValueError("Cavity manifest references a stale feed-network revision.")
        unknown = sorted({
            item.feed_connection_node_id for item in self.regions
            if item.feed_connection_node_id not in network.nodes
        })
        if unknown:
            raise ValueError("Cavity regions reference unknown feed nodes: " +
                             ", ".join(unknown))
        coordinate_scale = Quantity(1, network.coordinate_unit).to("m").value
        verified_regions = 0
        for item in self.regions:
            if item.connection_point_m is None:
                continue
            node = network.nodes[item.feed_connection_node_id]
            node_m = tuple(value * coordinate_scale for value in node.position)
            measured_distance = math.dist(node_m, item.connection_point_m)
            if measured_distance > item.connection_tolerance_m:
                raise ValueError(
                    "Cavity connection point is outside tolerance for region: " +
                    item.region_id)
            if not math.isclose(
                    measured_distance, item.connection_distance_m,
                    rel_tol=1e-9, abs_tol=1e-12):
                raise ValueError(
                    "Stored cavity connection distance is stale for region: " +
                    item.region_id)
            verified_regions += 1
        return {
            "status": "geometry_and_feed_node_links_consistent",
            "region_count": len(self.regions),
            "spatially_verified_region_count": verified_regions,
            "spatially_unverified_region_count": len(self.regions) - verified_regions,
            "total_cavity_volume_m3": self.total_volume_m3,
            "unresolved_physics": [
                "Cavity geometry is not yet represented as hydraulic/filling cells.",
                "Feed-node association does not establish actual gate-to-cavity connectivity.",
                "No cavity front, gas-pocket evolution, or thermal coupling is solved.",
            ],
        }

    def to_dict(self):
        return {
            "schema_version": self.schema_version,
            "manifest_id": self.manifest_id,
            "revision": self.revision,
            "geometry_document_ref": self.geometry_document_ref,
            "feed_network_id": self.feed_network_id,
            "feed_network_revision": self.feed_network_revision,
            "coordinate_unit": "m",
            "regions": [item.to_dict() for item in self.regions],
            "total_volume_m3": self.total_volume_m3,
            "evidence": "cad_brep_measurement_and_explicit_node_association",
        }

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True,
                          indent=indent, allow_nan=False)

    @classmethod
    def from_dict(cls, data):
        if data.get("schema_version") != CAVITY_GEOMETRY_SCHEMA_VERSION:
            raise ValueError("Unsupported cavity geometry schema version.")
        regions = tuple(CavityRegionGeometry.from_dict(item)
                        for item in data["regions"])
        manifest = cls(
            manifest_id=data["manifest_id"],
            revision=data["revision"],
            geometry_document_ref=data["geometry_document_ref"],
            feed_network_id=data["feed_network_id"],
            feed_network_revision=data["feed_network_revision"],
            regions=regions,
            schema_version=data["schema_version"],
        )
        declared_total = float(data.get("total_volume_m3", manifest.total_volume_m3))
        if not math.isfinite(declared_total) or not math.isclose(
                declared_total, manifest.total_volume_m3,
                rel_tol=1e-12, abs_tol=1e-18):
            raise ValueError("Serialized cavity total volume does not match its regions.")
        return manifest

    @classmethod
    def from_json(cls, payload):
        return cls.from_dict(json.loads(payload))

    @property
    def manifest_sha256(self):
        return hashlib.sha256(self.to_json(indent=None).encode("utf-8")).hexdigest()


def _finite(value, label):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(label + " must be finite.")
    return result


def _measure_solid(solid, object_name, solid_index, feed_node_id,
                   document_ref, connection_point_m=None,
                   connection_distance_m=None, connection_tolerance_m=None):
    if solid is None or not hasattr(solid, "isValid") or not solid.isValid():
        raise ValueError("Cavity solid is null or invalid: " + object_name)
    if not hasattr(solid, "isClosed") or not solid.isClosed():
        raise ValueError("Cavity solid must be a closed B-rep: " + object_name)
    volume_mm3 = _finite(solid.Volume, "Solid volume")
    area_mm2 = _finite(solid.Area, "Solid surface area")
    if volume_mm3 <= 0 or area_mm2 <= 0:
        raise ValueError("Cavity solid must have positive volume and surface area.")
    center = solid.CenterOfMass
    centroid = tuple(_finite(getattr(center, axis), "Center of mass") *
                     _MM_TO_M for axis in ("x", "y", "z"))
    box = solid.BoundBox
    bounds = tuple(_finite(getattr(box, key), "Bounding box") * _MM_TO_M
                   for key in ("XMin", "YMin", "ZMin", "XMax", "YMax", "ZMax"))
    if any(bounds[i] > bounds[i + 3] for i in range(3)):
        raise ValueError("Cavity solid has inverted bounding-box limits.")
    for attr in ("Faces", "Edges", "Vertexes"):
        if not hasattr(solid, attr):
            raise TypeError("FreeCAD solid is missing topology attribute " + attr)
    return CavityRegionGeometry(
        region_id=object_name + "::Solid" + str(solid_index + 1),
        object_name=object_name,
        solid_index=solid_index,
        feed_connection_node_id=feed_node_id,
        volume_m3=volume_mm3 * 1e-9,
        surface_area_m2=area_mm2 * 1e-6,
        centroid_m=centroid,
        bounds_m=bounds,
        face_count=len(solid.Faces),
        edge_count=len(solid.Edges),
        vertex_count=len(solid.Vertexes),
        source_document_ref=document_ref,
        connection_point_m=connection_point_m,
        connection_distance_m=connection_distance_m,
        connection_tolerance_m=connection_tolerance_m,
    )


def _validate_disjoint_solids(solids, object_name):
    """Reject overlapping B-rep solids so a summed cavity volume is not double-counted."""
    for left_index in range(len(solids)):
        for right_index in range(left_index + 1, len(solids)):
            left, right = solids[left_index], solids[right_index]
            if not hasattr(left, "common"):
                raise TypeError(
                    "FreeCAD solid boolean common() is required to audit compound overlap.")
            intersection = left.common(right)
            if intersection is None or not hasattr(intersection, "Volume"):
                raise ValueError(
                    "Could not evaluate solid overlap for cavity object: " + object_name)
            overlap_mm3 = _finite(intersection.Volume, "Solid intersection volume")
            if overlap_mm3 < 0:
                raise ValueError("Solid intersection volume cannot be negative.")
            tolerance_mm3 = max(
                1e-9, 1e-10 * min(float(left.Volume), float(right.Volume)))
            if overlap_mm3 > tolerance_mm3:
                raise ValueError(
                    "Cavity object contains overlapping solids; volume would be double-counted: " +
                    object_name)


def extract_freecad_cavity_geometry(document, geometry_document_ref,
                                   feed_network, object_to_feed_node,
                                   manifest_id, revision=1,
                                   connection_points_mm_by_object=None,
                                   connection_tolerance=None):
    """Measure each explicitly selected solid and bind it to an explicit feed node.

    object_to_feed_node maps exact FreeCAD object names to FeedNetwork node IDs.
    Every solid inside each selected object's Shape is emitted separately.
    """
    if document is None or not hasattr(document, "getObject"):
        raise TypeError("A live FreeCAD-like document is required.")
    if not isinstance(feed_network, FeedNetwork):
        raise TypeError("A FeedNetwork is required.")
    if not str(geometry_document_ref).strip():
        raise ValueError("geometry_document_ref is required.")
    mapping = dict(object_to_feed_node)
    connection_points = dict(connection_points_mm_by_object or {})
    if bool(connection_points) != (connection_tolerance is not None):
        raise ValueError(
            "Connection points and an explicit connection tolerance must be supplied together.")
    tolerance_m = None
    if connection_tolerance is not None:
        if (not isinstance(connection_tolerance, Quantity) or
                connection_tolerance.dimension != "length"):
            raise TypeError("Connection tolerance must be a length Quantity.")
        tolerance_m = connection_tolerance.to("m").value
        if not math.isfinite(tolerance_m) or tolerance_m <= 0:
            raise ValueError("Connection tolerance must be finite and positive.")
        if set(connection_points) != set(mapping):
            raise ValueError(
                "Connection-point mapping must cover every cavity object exactly.")
    if not mapping:
        raise ValueError("At least one explicit cavity-object/feed-node mapping is required.")
    if any(not str(name).strip() or not str(node).strip()
           for name, node in mapping.items()):
        raise ValueError("Object names and feed-node IDs must be non-empty.")
    regions = []
    for object_name, node_id in sorted(mapping.items()):
        if node_id not in feed_network.nodes:
            raise ValueError("Unknown feed connection node: " + node_id)
        obj = document.getObject(object_name)
        if obj is None or not hasattr(obj, "Shape"):
            raise ValueError("Cavity object is missing or has no Shape: " + object_name)
        shape = obj.Shape
        if shape is None or not hasattr(shape, "isNull") or shape.isNull():
            raise ValueError("Cavity object has a null Shape: " + object_name)
        if not hasattr(shape, "isValid") or not shape.isValid():
            raise ValueError("Cavity object has an invalid Shape: " + object_name)
        connection_point_m = None
        connection_distance_m = None
        if connection_points:
            raw_point = tuple(float(v) for v in connection_points[object_name])
            if len(raw_point) != 3 or not all(math.isfinite(v) for v in raw_point):
                raise ValueError("Connection points must contain three finite millimetre coordinates.")
            connection_point_m = tuple(value * _MM_TO_M for value in raw_point)
            node = feed_network.nodes[node_id]
            node_scale = Quantity(1, feed_network.coordinate_unit).to("m").value
            node_point_m = tuple(value * node_scale for value in node.position)
            connection_distance_m = math.dist(connection_point_m, node_point_m)
            if connection_distance_m > tolerance_m:
                raise ValueError(
                    "Explicit cavity connection point does not match its feed node within tolerance: " +
                    object_name)
        solids = tuple(getattr(shape, "Solids", ()))
        if not solids:
            raise ValueError("Cavity object must contain at least one closed solid: " +
                             object_name)
        _validate_disjoint_solids(solids, object_name)
        for index, solid in enumerate(solids):
            regions.append(_measure_solid(
                solid, object_name, index, node_id, geometry_document_ref,
                connection_point_m, connection_distance_m, tolerance_m))
    manifest = CavityGeometryManifest(
        str(manifest_id), revision, str(geometry_document_ref),
        feed_network.network_id, feed_network.revision, tuple(regions))
    manifest.validate_against_feed_network(feed_network)
    return manifest



def add_cavity_geometry_manifest_to_project(document, manifest, links=None):
    """Persist the manifest as a native versioned WaxMold project object."""
    if not isinstance(manifest, CavityGeometryManifest):
        raise TypeError("A CavityGeometryManifest is required.")
    from .freecad_project import add_project_object
    return add_project_object(
        document, "cavity_geometry_manifest", manifest.to_dict(),
        label="Cavity Geometry: " + manifest.manifest_id,
        links=links, object_id=manifest.manifest_id,
        revision=manifest.revision,
    )


def read_cavity_geometry_manifest_from_project(document, manifest_id):
    """Read and validate a persisted cavity geometry manifest from FCStd."""
    from .freecad_project import read_project
    project = read_project(document)
    try:
        record = project.objects[manifest_id]
    except KeyError as exc:
        raise KeyError("Unknown cavity geometry manifest: " + str(manifest_id)) from exc
    if record.object_type != "cavity_geometry_manifest":
        raise ValueError("Project object is not a cavity geometry manifest.")
    return CavityGeometryManifest.from_dict(record.data)
