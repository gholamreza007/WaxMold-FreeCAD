"""Pure-Python tests for wax feed network geometry contracts."""
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.feed_network import (
    CrossSectionType, FeedComponentType, FeedCrossSection, FeedNetwork,
    FeedNode, FeedSegment,
)


def circle(diameter):
    return FeedCrossSection(CrossSectionType.CIRCULAR,
                            {"diameter": Quantity(diameter, "mm")})


class FeedNetworkTests(unittest.TestCase):
    def make_branch_network(self):
        a = FeedNode("Sprue base", (0, 0, 0), node_id="A", role="inlet")
        b = FeedNode("Runner junction", (0, 0, 100), node_id="B")
        c = FeedNode("Gate left", (-50, 0, 100), node_id="C", role="outlet")
        d = FeedNode("Gate right", (50, 0, 100), node_id="D", role="outlet")
        trunk = FeedSegment("Main sprue", FeedComponentType.SPRUE,
                            "A", "B", [(0, 0, 0), (0, 0, 100)], [circle(10)])
        left = FeedSegment("Left runner", FeedComponentType.RUNNER,
                           "B", "C", [(0, 0, 100), (-50, 0, 100)], [circle(6)])
        right = FeedSegment("Right runner", FeedComponentType.RUNNER,
                            "B", "D", [(0, 0, 100), (50, 0, 100)], [circle(6)])
        return FeedNetwork("Branch tree", [a, b, c, d], [trunk, left, right])

    def test_branch_network_topology_and_totals(self):
        network = self.make_branch_network()
        report = network.audit()
        self.assertTrue(report["valid"])
        self.assertEqual(report["node_count"], 4)
        self.assertEqual(report["segment_count"], 3)
        self.assertFalse(report["disconnected"])
        self.assertEqual(report["isolated_node_ids"], [])
        self.assertAlmostEqual(network.total_length_m, 0.2)
        expected = 3.141592653589793 * (0.01 ** 2) / 4 * 0.1
        expected += 2 * 3.141592653589793 * (0.006 ** 2) / 4 * 0.05
        self.assertAlmostEqual(network.total_volume_m3, expected)

    def test_variable_sections_integrate_segment_volume(self):
        a = FeedNode("A", (0, 0, 0), node_id="a")
        b = FeedNode("B", (0, 0, 100), node_id="b")
        segment = FeedSegment("Tapered runner", "runner", "a", "b",
                              [(0, 0, 0), (0, 0, 100)],
                              [circle(10), circle(20)])
        network = FeedNetwork("Taper", [a, b], [segment])
        expected = 0.1 * (
            3.141592653589793 * 0.01 ** 2 / 4 +
            3.141592653589793 * 0.02 ** 2 / 4
        ) / 2
        self.assertAlmostEqual(segment.volume_m3, expected)

    def test_rectangular_and_trapezoidal_sections(self):
        rect = FeedCrossSection("rectangular", {
            "width": Quantity(10, "mm"), "height": Quantity(5, "mm")})
        trap = FeedCrossSection("trapezoidal", {
            "top_width": Quantity(5, "mm"),
            "bottom_width": Quantity(9, "mm"),
            "height": Quantity(4, "mm")})
        self.assertAlmostEqual(rect.area_m2, 50e-6)
        self.assertAlmostEqual(trap.area_m2, 28e-6)
        self.assertGreater(rect.hydraulic_diameter_m, 0)

    def test_invalid_section_dimensions_and_centerline_are_rejected(self):
        with self.assertRaises(ValueError):
            circle(0)
        with self.assertRaises(ValueError):
            FeedCrossSection("rectangular", {"width": Quantity(5, "mm")})
        with self.assertRaises(ValueError):
            FeedSegment("Bad", "gate", "a", "b",
                        [(0, 0, 0)], [circle(5)])

    def test_endpoint_mismatch_and_unknown_node_are_rejected(self):
        a = FeedNode("A", (0, 0, 0), node_id="a")
        b = FeedNode("B", (0, 0, 10), node_id="b")
        bad = FeedSegment("Bad", "runner", "a", "b",
                          [(1, 0, 0), (0, 0, 10)], [circle(5)])
        with self.assertRaises(ValueError):
            FeedNetwork("Bad network", [a, b], [bad])
        with self.assertRaises(ValueError):
            FeedNetwork("Bad network", [a], [FeedSegment(
                "Unknown", "runner", "a", "missing",
                [(0, 0, 0), (0, 0, 10)], [circle(5)])])

    def test_connected_components_and_isolated_nodes_are_reported(self):
        a = FeedNode("A", (0, 0, 0), node_id="a")
        b = FeedNode("B", (0, 0, 10), node_id="b")
        c = FeedNode("C", (100, 0, 0), node_id="c")
        segment = FeedSegment("S", "sprue", "a", "b",
                              [(0, 0, 0), (0, 0, 10)], [circle(5)])
        network = FeedNetwork("Disconnected", [a, b, c], [segment])
        report = network.audit()
        self.assertTrue(report["disconnected"])
        self.assertEqual(report["isolated_node_ids"], ["c"])

    def test_referenced_node_cannot_be_removed(self):
        network = self.make_branch_network()
        with self.assertRaises(ValueError):
            network.remove_node("B")

    def test_json_round_trip_and_revision_updates(self):
        network = self.make_branch_network()
        clone = FeedNetwork.from_json(network.to_json())
        self.assertEqual(clone.network_id, network.network_id)
        self.assertAlmostEqual(clone.total_volume_m3, network.total_volume_m3)
        clone.add_node(FeedNode("Unused", (200, 0, 0), node_id="unused"))
        self.assertEqual(clone.revision, network.revision + 1)
        self.assertIn("unused", clone.audit()["isolated_node_ids"])

    def test_coordinate_units_are_explicit_and_round_trip(self):
        a = FeedNode("A", (0, 0, 0), node_id="a")
        b = FeedNode("B", (0, 0, 10), node_id="b")
        segment = FeedSegment("Centimeter path", "sprue", "a", "b",
                              [(0, 0, 0), (0, 0, 10)], [circle(5)],
                              coordinate_unit="cm")
        network = FeedNetwork("Centimeter network", [a, b], [segment],
                              coordinate_unit="cm")
        self.assertAlmostEqual(segment.length_m, 0.1)
        clone = FeedNetwork.from_json(network.to_json())
        self.assertEqual(clone.coordinate_unit, "cm")
        self.assertAlmostEqual(clone.total_length_m, 0.1)

    def test_duplicate_node_ids_are_rejected(self):
        first = FeedNode("A", (0, 0, 0), node_id="same")
        second = FeedNode("B", (0, 0, 1), node_id="same")
        with self.assertRaises(ValueError):
            FeedNetwork("Duplicate", [first, second], [])

    def test_feed_component_volume_breakdown(self):
        network = self.make_branch_network()
        self.assertIn("sprue", network.component_volumes_m3)
        self.assertIn("runner", network.component_volumes_m3)


if __name__ == "__main__":
    unittest.main()
