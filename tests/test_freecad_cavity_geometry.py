"""Tests for extracting closed cavity solids from a FreeCAD document."""
import json
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.feed_network import FeedCrossSection, FeedNetwork, FeedNode, FeedSegment
from WaxMold.units import Quantity
from WaxMold.freecad_cavity_geometry import (
    extract_freecad_cavity_geometry, CavityGeometryManifest,
    add_cavity_geometry_manifest_to_project,
    read_cavity_geometry_manifest_from_project,
)


class Vector:
    x, y, z = 10.0, 20.0, 30.0


class Box:
    XMin, YMin, ZMin = 0.0, 0.0, 0.0
    XMax, YMax, ZMax = 20.0, 40.0, 60.0


class Solid:
    Volume = 24000.0
    Area = 20800.0
    CenterOfMass = Vector()
    BoundBox = Box()
    Faces = [1, 2, 3, 4, 5, 6]
    Edges = list(range(12))
    Vertexes = list(range(8))

    def __init__(self, valid=True, closed=True, overlap_mm3=0.0):
        self.valid = valid
        self.closed = closed
        self.overlap_mm3 = overlap_mm3

    def common(self, other):
        return Intersection(self.overlap_mm3)

    def isValid(self):
        return self.valid

    def isClosed(self):
        return self.closed


class Intersection:
    def __init__(self, volume):
        self.Volume = volume


class Shape:
    def __init__(self, solids=None, valid=True, null=False):
        self.Solids = list(solids if solids is not None else [Solid()])
        self.valid = valid
        self.null = null

    def isNull(self):
        return self.null

    def isValid(self):
        return self.valid


class Object:
    def __init__(self, shape):
        self.Shape = shape


class Document:
    def __init__(self, objects):
        self.objects = objects

    def getObject(self, name):
        return self.objects.get(name)


def network():
    a = FeedNode("Inlet", (0, 0, 0), node_id="A", role="inlet")
    b = FeedNode("Gate", (0, 0, 100), node_id="B")
    section = FeedCrossSection(
        "circular", {"diameter": Quantity(10, "mm")})
    segment = FeedSegment("Runner", "runner", "A", "B",
                          [(0, 0, 0), (0, 0, 100)], [section])
    return FeedNetwork("Network", [a, b], [segment])




class FakeProjectObject:
    def __init__(self, name):
        self.Name = name
        self.Label = name
        self.PropertiesList = []

    def addProperty(self, property_type, name, group, description):
        self.PropertiesList.append(name)
        setattr(self, name, None)


class FakeGroup(FakeProjectObject):
    def __init__(self, name):
        super().__init__(name)
        self.Group = []

    def addObject(self, obj):
        if obj not in self.Group:
            self.Group.append(obj)


class FakeProjectDocument:
    def __init__(self):
        self.Objects = []
        self._counter = 0

    def addObject(self, type_name, name):
        self._counter += 1
        obj = FakeGroup(name) if type_name == "App::DocumentObjectGroup" else FakeProjectObject(name)
        self.Objects.append(obj)
        return obj

    def recompute(self):
        return None


class FreeCADDavityGeometryTests(unittest.TestCase):
    def extract(self, document=None, mapping=None, net=None,
                connection_points=None, connection_tolerance=None):
        selected_network = net if net is not None else network()
        selected_document = (document if document is not None else
                             Document({"Cavity": Object(Shape())}))
        selected_mapping = (mapping if mapping is not None else {"Cavity": "B"})
        return extract_freecad_cavity_geometry(
            selected_document, "project.FCStd", selected_network,
            selected_mapping, "cavity-manifest-1",
            connection_points_mm_by_object=connection_points,
            connection_tolerance=connection_tolerance)

    def test_manifest_normalizes_region_collection_and_rejects_noninteger_revisions(self):
        manifest = self.extract()
        normalized = CavityGeometryManifest(
            manifest.manifest_id, 1, manifest.geometry_document_ref,
            manifest.feed_network_id, manifest.feed_network_revision,
            list(manifest.regions))
        self.assertIsInstance(normalized.regions, tuple)
        with self.assertRaisesRegex(ValueError, "positive integer"):
            CavityGeometryManifest(
                "bad", 1.5, "project.FCStd", manifest.feed_network_id,
                manifest.feed_network_revision, manifest.regions)

    def test_manifest_persists_and_reloads_through_native_project_records(self):
        from WaxMold.freecad_project import create_project, validate_document
        net = network()
        manifest = self.extract(net=net)
        document = FakeProjectDocument()
        create_project(document, "Cavity test project")
        persisted = add_cavity_geometry_manifest_to_project(document, manifest)
        self.assertEqual(persisted.DomainType, "cavity_geometry_manifest")
        self.assertEqual(persisted.ObjectRevision, manifest.revision)
        self.assertTrue(validate_document(document))
        restored = read_cavity_geometry_manifest_from_project(
            document, manifest.manifest_id)
        self.assertEqual(restored.manifest_sha256, manifest.manifest_sha256)

    def test_extracts_solid_metrics_and_converts_mm_to_si(self):
        net = network()
        manifest = self.extract(net=net)
        region = manifest.regions[0]
        self.assertAlmostEqual(region.volume_m3, 2.4e-5)
        self.assertAlmostEqual(region.surface_area_m2, 0.0208)
        self.assertEqual(region.centroid_m, (0.01, 0.02, 0.03))
        self.assertEqual(region.bounds_m, (0, 0, 0, 0.02, 0.04, 0.06))
        self.assertEqual(region.feed_connection_node_id, "B")
        self.assertEqual(manifest.validate_against_feed_network(net)["status"],
                         "geometry_and_feed_node_links_consistent")
        self.assertEqual(manifest.to_dict()["coordinate_unit"], "m")
        self.assertEqual(len(manifest.manifest_sha256), 64)
        payload = json.loads(manifest.to_json())
        restored = CavityGeometryManifest.from_json(manifest.to_json())
        self.assertEqual(restored.manifest_sha256, manifest.manifest_sha256)
        payload["total_volume_m3"] *= 2
        with self.assertRaisesRegex(ValueError, "total volume"):
            CavityGeometryManifest.from_dict(payload)

    def test_explicit_cavity_gate_point_is_checked_against_feed_node(self):
        net = network()
        manifest = self.extract(
            net=net, connection_points={"Cavity": (0, 0, 100)},
            connection_tolerance=Quantity(0.1, "mm"))
        audit = manifest.validate_against_feed_network(net)
        self.assertEqual(audit["spatially_verified_region_count"], 1)
        self.assertEqual(manifest.regions[0].connection_distance_m, 0.0)
        with self.assertRaisesRegex(ValueError, "does not match its feed node"):
            self.extract(
                net=net, connection_points={"Cavity": (0, 0, 101)},
                connection_tolerance=Quantity(0.1, "mm"))

    def test_connection_verification_converts_feed_network_coordinate_units(self):
        a = FeedNode("Inlet", (0, 0, 0), node_id="A", role="inlet")
        b = FeedNode("Gate", (0, 0, 100.0 / 25.4), node_id="B")
        section = FeedCrossSection(
            "circular", {"diameter": Quantity(10, "mm")})
        segment = FeedSegment(
            "Runner", "runner", "A", "B",
            [(0, 0, 0), (0, 0, 100.0 / 25.4)], [section],
            coordinate_unit="in")
        inch_network = FeedNetwork(
            "Inch network", [a, b], [segment], coordinate_unit="in")
        manifest = self.extract(
            net=inch_network,
            connection_points={"Cavity": (0, 0, 100)},
            connection_tolerance=Quantity(0.01, "mm"))
        self.assertEqual(
            manifest.validate_against_feed_network(inch_network)[
                "spatially_verified_region_count"], 1)

    def test_connection_point_and_tolerance_must_be_supplied_together(self):
        with self.assertRaisesRegex(ValueError, "must be supplied together"):
            self.extract(connection_points={"Cavity": (0, 0, 100)})
        with self.assertRaisesRegex(ValueError, "must cover every cavity object"):
            self.extract(
                connection_points={"Other": (0, 0, 100)},
                connection_tolerance=Quantity(1, "mm"))

    def test_multiple_solids_are_separate_regions(self):
        doc = Document({"Cavity": Object(Shape([Solid(), Solid()]))})
        manifest = self.extract(document=doc)
        self.assertEqual(len(manifest.regions), 2)
        self.assertEqual(manifest.regions[0].solid_index, 0)
        self.assertEqual(manifest.regions[1].solid_index, 1)
        self.assertEqual(manifest.total_volume_m3, 4.8e-5)

    def test_rejects_overlapping_solids_in_one_cavity_object(self):
        doc = Document({"Cavity": Object(Shape([
            Solid(overlap_mm3=0.01), Solid()]))})
        with self.assertRaisesRegex(ValueError, "overlapping solids"):
            self.extract(document=doc)

    def test_rejects_invalid_or_open_solid(self):
        for solid in (Solid(valid=False), Solid(closed=False)):
            with self.subTest(solid=solid):
                with self.assertRaises(ValueError):
                    self.extract(document=Document({"Cavity": Object(Shape([solid]))}))

    def test_rejects_null_or_invalid_shape(self):
        for shape in (Shape(null=True), Shape(valid=False)):
            with self.subTest(shape=shape):
                with self.assertRaises(ValueError):
                    self.extract(document=Document({"Cavity": Object(shape)}))

    def test_rejects_missing_object_or_empty_solid_set(self):
        with self.assertRaisesRegex(ValueError, "missing or has no Shape"):
            self.extract(document=Document({}))
        with self.assertRaisesRegex(ValueError, "at least one closed solid"):
            self.extract(document=Document({"Cavity": Object(Shape([]))}))

    def test_rejects_unknown_feed_node_and_stale_network_revision(self):
        with self.assertRaisesRegex(ValueError, "Unknown feed connection node"):
            self.extract(mapping={"Cavity": "MISSING"})
        original = network()
        manifest = self.extract(net=original)
        stale = FeedNetwork(
            "Network", list(original.nodes.values()),
            list(original.segments.values()), network_id=original.network_id,
            revision=original.revision + 1)
        with self.assertRaisesRegex(ValueError, "stale feed-network revision"):
            manifest.validate_against_feed_network(stale)

    def test_requires_explicit_mapping_and_closed_solid_measurements(self):
        with self.assertRaisesRegex(ValueError, "explicit cavity-object/feed-node mapping"):
            self.extract(mapping={})
        malformed = Solid()
        malformed.Area = float("nan")
        with self.assertRaisesRegex(ValueError, "surface area must be finite"):
            self.extract(document=Document({"Cavity": Object(Shape([malformed]))}))


if __name__ == "__main__":
    unittest.main()
