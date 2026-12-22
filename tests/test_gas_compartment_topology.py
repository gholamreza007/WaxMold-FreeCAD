"""Tests for residual gas compartment topology analysis."""
import math
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.feed_network import FeedCrossSection, FeedNetwork, FeedNode, FeedSegment
from WaxMold.gas_compartment_topology import analyze_gas_compartments


def circle(d):
    return FeedCrossSection("circular", {"diameter": Quantity(d, "mm")})


def branch():
    nodes = [
        FeedNode("Inlet", (0, 0, 0), node_id="A"),
        FeedNode("Junction", (0, 0, 100), node_id="B"),
        FeedNode("Vent 1", (-50, 0, 100), node_id="C"),
        FeedNode("Vent 2", (50, 0, 100), node_id="D"),
    ]
    segments = [
        FeedSegment("Sprue", "sprue", "A", "B",
                    [(0, 0, 0), (0, 0, 100)], [circle(10)]),
        FeedSegment("Runner 1", "runner", "B", "C",
                    [(0, 0, 100), (-50, 0, 100)], [circle(6)]),
        FeedSegment("Runner 2", "runner", "B", "D",
                    [(0, 0, 100), (50, 0, 100)], [circle(6)]),
    ]
    return FeedNetwork("Gas topology branch", nodes, segments)


class GasCompartmentTopologyTests(unittest.TestCase):
    def test_initial_unfilled_network_is_one_vented_compartment(self):
        net = branch()
        fractions = {sid: 0.0 for sid in net.segments}
        ids = list(net.segments)
        result = analyze_gas_compartments(net, fractions, {"C", "D"}, {ids[0]})
        self.assertEqual(len(result.compartments), 1)
        comp = result.compartments[0]
        self.assertTrue(comp.is_vented)
        self.assertFalse(comp.is_trapped)
        self.assertEqual(set(comp.vent_node_ids), {"C", "D"})
        self.assertAlmostEqual(comp.gas_volume_m3, net.total_volume_m3)
        self.assertEqual(result.component_by_front[ids[0]], comp.compartment_id)

    def test_two_fronts_in_connected_branches_share_one_compartment(self):
        net = branch()
        ids = list(net.segments)
        fractions = {ids[0]: 1.0, ids[1]: 0.25, ids[2]: 0.5}
        result = analyze_gas_compartments(
            net, fractions, {"C", "D"}, {ids[1], ids[2]})
        self.assertEqual(len(result.compartments), 2)
        self.assertNotEqual(result.component_by_front[ids[1]],
                            result.component_by_front[ids[2]])
        self.assertEqual(
            {item.front_segment_ids[0] for item in result.compartments},
            {ids[1], ids[2]})
        self.assertTrue(all(item.is_vented for item in result.compartments))
        expected = (0.75 * net.segments[ids[1]].volume_m3 +
                    0.5 * net.segments[ids[2]].volume_m3)
        self.assertAlmostEqual(result.total_residual_gas_volume_m3,
                               expected, delta=1e-15)

    def test_completed_branch_disconnects_its_vent_from_remaining_gas(self):
        net = branch()
        ids = list(net.segments)
        fractions = {ids[0]: 1.0, ids[1]: 1.0, ids[2]: 0.5}
        result = analyze_gas_compartments(
            net, fractions, {"C", "D"}, {ids[2]})
        self.assertEqual(len(result.compartments), 1)
        comp = result.compartments[0]
        self.assertEqual(comp.vent_node_ids, ("D",))
        self.assertEqual(comp.front_segment_ids, (ids[2],))

    def test_two_fronts_merge_into_one_downstream_gas_compartment(self):
        nodes = [
            FeedNode("Inlet", (0, 0, 0), node_id="A"),
            FeedNode("Wet junction", (0, 0, 100), node_id="B"),
            FeedNode("Branch 1", (-50, 0, 100), node_id="C1"),
            FeedNode("Branch 2", (50, 0, 100), node_id="C2"),
            FeedNode("Merge", (0, 0, 200), node_id="D"),
            FeedNode("Vent", (0, 0, 300), node_id="V"),
        ]
        segments = [
            FeedSegment("Filled sprue", "sprue", "A", "B",
                        [(0, 0, 0), (0, 0, 100)], [circle(10)]),
            FeedSegment("Front 1", "runner", "B", "C1",
                        [(0, 0, 100), (-50, 0, 100)], [circle(6)]),
            FeedSegment("Front 2", "runner", "B", "C2",
                        [(0, 0, 100), (50, 0, 100)], [circle(6)]),
            FeedSegment("Dry link 1", "runner", "C1", "D",
                        [(-50, 0, 100), (0, 0, 200)], [circle(6)]),
            FeedSegment("Dry link 2", "runner", "C2", "D",
                        [(50, 0, 100), (0, 0, 200)], [circle(6)]),
            FeedSegment("Vent runner", "runner", "D", "V",
                        [(0, 0, 200), (0, 0, 300)], [circle(6)]),
        ]
        net = FeedNetwork("Merging gas pocket", nodes, segments)
        ids = list(net.segments)
        fractions = {sid: 0.0 for sid in net.segments}
        fractions[ids[0]] = 1.0
        fractions[ids[1]] = 0.3
        fractions[ids[2]] = 0.4
        result = analyze_gas_compartments(
            net, fractions, {"V"}, {ids[1], ids[2]})
        self.assertEqual(len(result.compartments), 1)
        self.assertEqual(
            set(result.compartments[0].front_segment_ids), {ids[1], ids[2]})

    def test_partial_front_can_become_trapped_after_vent_path_closes(self):
        nodes = [
            FeedNode("Inlet", (0, 0, 0), node_id="A"),
            FeedNode("Middle", (0, 0, 100), node_id="B"),
            FeedNode("Vent", (0, 0, 200), node_id="C"),
        ]
        segments = [
            FeedSegment("Upstream", "sprue", "A", "B",
                        [(0, 0, 0), (0, 0, 100)], [circle(10)]),
            FeedSegment("Vent branch", "runner", "B", "C",
                        [(0, 0, 100), (0, 0, 200)], [circle(6)]),
        ]
        net = FeedNetwork("Trapped gas", nodes, segments)
        ids = list(net.segments)
        result = analyze_gas_compartments(
            net, {ids[0]: 0.5, ids[1]: 1.0}, {"C"}, {ids[0]})
        self.assertEqual(len(result.compartments), 1)
        comp = result.compartments[0]
        self.assertTrue(comp.is_trapped)
        self.assertEqual(result.trapped_compartment_ids, (comp.compartment_id,))
        self.assertAlmostEqual(
            comp.gas_volume_m3, 0.5 * net.segments[ids[0]].volume_m3)

    def test_wetted_endpoint_seals_partial_gas_from_a_neighbouring_vent(self):
        nodes = [
            FeedNode("Inlet", (0, 0, 0), node_id="A"),
            FeedNode("Wet junction", (0, 0, 100), node_id="B"),
            FeedNode("Vent", (0, 0, 200), node_id="C"),
        ]
        segments = [
            FeedSegment("Pocket branch", "runner", "A", "B",
                        [(0, 0, 0), (0, 0, 100)], [circle(8)]),
            FeedSegment("Open vent branch", "runner", "B", "C",
                        [(0, 0, 100), (0, 0, 200)], [circle(8)]),
        ]
        net = FeedNetwork("Wetted gas seal", nodes, segments)
        ids = list(net.segments)
        result = analyze_gas_compartments(
            net, {ids[0]: 0.5, ids[1]: 0.0}, {"C"},
            {ids[0], ids[1]}, wet_node_ids={"B"})
        self.assertEqual(len(result.compartments), 2)
        self.assertNotEqual(result.component_by_front[ids[0]],
                            result.component_by_front[ids[1]])
        self.assertTrue(any(item.is_trapped for item in result.compartments))
        self.assertTrue(any(item.is_vented for item in result.compartments))

    def test_fully_filled_network_has_no_residual_gas_compartments(self):
        net = branch()
        fractions = {sid: 1.0 for sid in net.segments}
        result = analyze_gas_compartments(net, fractions, {"C", "D"})
        self.assertEqual(result.compartments, ())
        self.assertEqual(result.total_residual_gas_volume_m3, 0.0)

    def test_invalid_fraction_maps_and_active_fronts_rejected(self):
        net = branch()
        fractions = {sid: 0.0 for sid in net.segments}
        with self.assertRaisesRegex(ValueError, "exactly"):
            analyze_gas_compartments(net, {}, {"C"})
        with self.assertRaisesRegex(ValueError, "within"):
            analyze_gas_compartments(
                net, {**fractions, next(iter(net.segments)): 1.5}, {"C"})
        with self.assertRaisesRegex(ValueError, "fully filled"):
            analyze_gas_compartments(
                net, {sid: 1.0 for sid in net.segments}, {"C"},
                {next(iter(net.segments))})
        with self.assertRaisesRegex(ValueError, "unknown feed node"):
            analyze_gas_compartments(net, fractions, {"UNKNOWN"})

    def test_serialization_is_deterministic_and_finite(self):
        import json
        net = branch()
        fractions = {sid: 0.2 for sid in net.segments}
        a = analyze_gas_compartments(net, fractions, {"C", "D"}, set())
        b = analyze_gas_compartments(net, fractions, {"D", "C"}, set())
        self.assertEqual(a.to_dict()["compartments"],
                         b.to_dict()["compartments"])
        json.dumps(a.to_dict(), allow_nan=False)


if __name__ == "__main__":
    unittest.main()
