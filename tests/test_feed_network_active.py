"""Pure-Python contract tests for the active connected feed graph."""
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Mod" / "WaxMold"))

from WaxMold.feed_network import (FeedNetwork, FeedNode, FeedSegment,
                                 FeedCrossSection, FeedComponentType)
from WaxMold.units import Quantity


def section(diameter):
    return FeedCrossSection("circular", {"diameter": Quantity(diameter, "mm")})


def branched_network():
    nodes = [
        FeedNode("Sprue inlet", (0, 0, 0), "s", "inlet"),
        FeedNode("Junction", (0, 0, 30), "j", "junction"),
        FeedNode("Gate left", (-20, 0, 30), "gl", "gate"),
        FeedNode("Gate right", (20, 0, 30), "gr", "gate"),
        FeedNode("Cavity left", (-30, 0, 30), "cl", "cavity"),
        FeedNode("Cavity right", (30, 0, 30), "cr", "cavity"),
    ]
    segments = [
        FeedSegment("Sprue", "sprue", "s", "j", [(0,0,0),(0,0,30)], [section(8)], "sprue", coordinate_unit="mm"),
        FeedSegment("Runner L", "runner", "j", "gl", [(0,0,30),(-20,0,30)], [section(6)], "runner_l", coordinate_unit="mm"),
        FeedSegment("Runner R", "runner", "j", "gr", [(0,0,30),(20,0,30)], [section(6)], "runner_r", coordinate_unit="mm"),
        FeedSegment("Gate L", "gate", "gl", "cl", [(-20,0,30),(-30,0,30)], [section(3)], "gate_l", coordinate_unit="mm"),
        FeedSegment("Gate R", "gate", "gr", "cr", [(20,0,30),(30,0,30)], [section(3)], "gate_r", coordinate_unit="mm"),
    ]
    return FeedNetwork("branched test", nodes, segments)


class FeedNetworkActiveTests(unittest.TestCase):
    def test_branched_network_is_connected_and_auditable(self):
        network = branched_network()
        audit = network.audit()
        self.assertTrue(audit["valid"])
        self.assertFalse(audit["disconnected"])
        self.assertEqual(audit["node_count"], 6)
        self.assertEqual(audit["segment_count"], 5)
        self.assertGreater(audit["total_length_m"], 0)
        self.assertGreater(audit["total_volume_m3"], 0)

    def test_json_round_trip_preserves_graph_and_sections(self):
        network = branched_network()
        restored = FeedNetwork.from_json(network.to_json())
        self.assertEqual(restored.to_dict(), network.to_dict())
        self.assertFalse(restored.audit()["disconnected"])

    def test_disconnected_nodes_are_reported(self):
        network = branched_network()
        network.add_node(FeedNode("Orphan", (100, 100, 100), "orphan"))
        audit = network.audit()
        self.assertTrue(audit["disconnected"])
        self.assertIn("orphan", audit["isolated_node_ids"])

    def test_centerline_must_meet_graph_node_positions(self):
        with self.assertRaises(ValueError):
            FeedNetwork("bad",
                [FeedNode("A", (0,0,0), "a"), FeedNode("B", (10,0,0), "b")],
                [FeedSegment("bad", "sprue", "a", "b", [(1,0,0),(10,0,0)], [section(2)], "bad", coordinate_unit="mm")])

    def test_sprue_to_gate_direction_is_validated(self):
        network = branched_network()
        result = network.validate_flow_topology()
        self.assertEqual(len(result["sprue_inlet_node_ids"]), 1)
        self.assertEqual(len(result["gate_outlet_node_ids"]), 2)

    def test_reversed_gate_is_not_reachable_from_sprue(self):
        nodes = [FeedNode("S", (0,0,0), "s"), FeedNode("J", (5,0,0), "j"), FeedNode("G", (10,0,0), "g")]
        segments = [
            FeedSegment("Sprue", "sprue", "s", "j", [(0,0,0),(5,0,0)], [section(2)], "s1", coordinate_unit="mm"),
            FeedSegment("Gate reversed", "gate", "g", "j", [(10,0,0),(5,0,0)], [section(2)], "g1", coordinate_unit="mm"),
        ]
        network = FeedNetwork("reversed", nodes, segments)
        with self.assertRaises(ValueError):
            network.validate_flow_topology()
    def test_unknown_units_and_nonpositive_section_are_rejected(self):
        with self.assertRaises(ValueError):
            Quantity(1, "furlong")
        with self.assertRaises(ValueError):
            section(0)


if __name__ == "__main__":
    unittest.main()
