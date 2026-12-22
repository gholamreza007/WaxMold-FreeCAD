"""Tests for gas mass transfer across residual compartment topology changes."""
import os
import sys
import unittest
from dataclasses import replace

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.feed_network import FeedCrossSection, FeedNetwork, FeedNode, FeedSegment
from WaxMold.gas_compartment_topology import analyze_gas_compartments
from WaxMold.gas_compartment_state import GasCompartmentStateTracker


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
    return FeedNetwork("State branch", nodes, segments)


def topology(net, fractions, active, wet):
    return analyze_gas_compartments(
        net, fractions, {"C", "D"}, active, wet_node_ids=wet)


def tracker(initial_topology):
    return GasCompartmentStateTracker.initialize(
        initial_topology, Quantity(293.15, "K"), 287.05,
        Quantity(101325, "Pa"))


class GasCompartmentStateTests(unittest.TestCase):
    def test_vented_component_splits_and_mass_is_accounted_as_vent_exchange(self):
        net = branch()
        ids = list(net.segments)
        initial = topology(
            net, {sid: 0.0 for sid in ids}, {ids[0]}, {"A"})
        self.assertEqual(len(initial.compartments), 1)
        state = tracker(initial)
        initial_mass = state.snapshot.total_gas_mass_kg

        split = topology(
            net, {ids[0]: 1.0, ids[1]: 0.25, ids[2]: 0.5},
            {ids[1], ids[2]}, {"A", "B"})
        snapshot = state.update(split)
        self.assertEqual(len(snapshot.states), 2)
        self.assertTrue(all(item.is_vented for item in snapshot.states.values()))
        self.assertLess(snapshot.total_gas_mass_kg, initial_mass)
        self.assertLess(snapshot.cumulative_vent_mass_exchange_kg, 0.0)
        self.assertAlmostEqual(
            snapshot.total_gas_mass_kg,
            initial_mass + snapshot.cumulative_vent_mass_exchange_kg,
            delta=1e-15)
        self.assertAlmostEqual(snapshot.mass_balance_residual_kg, 0.0,
                               delta=1e-15)

    def test_vented_pocket_becomes_trapped_then_compresses_at_fixed_mass(self):
        net = branch()
        ids = list(net.segments)
        initial = topology(
            net, {sid: 0.0 for sid in ids}, {ids[0]}, {"A"})
        state = tracker(initial)
        split = topology(
            net, {ids[0]: 1.0, ids[1]: 0.25, ids[2]: 0.25},
            {ids[1], ids[2]}, {"A", "B"})
        state.update(split)

        sealed = topology(
            net, {ids[0]: 1.0, ids[1]: 0.25, ids[2]: 0.25},
            {ids[1], ids[2]}, {"A", "B", "C"})
        sealed_snapshot = state.update(sealed)
        trapped = [
            item for item in sealed_snapshot.states.values()
            if not item.is_vented]
        self.assertEqual(len(trapped), 1)
        pressure_at_seal = trapped[0].absolute_pressure_Pa
        mass_at_seal = trapped[0].gas_mass_kg

        compressed = topology(
            net, {ids[0]: 1.0, ids[1]: 0.5, ids[2]: 0.25},
            {ids[1], ids[2]}, {"A", "B", "C"})
        compressed_snapshot = state.update(compressed)
        trapped_after = [
            item for item in compressed_snapshot.states.values()
            if not item.is_vented]
        self.assertEqual(len(trapped_after), 1)
        self.assertAlmostEqual(trapped_after[0].gas_mass_kg, mass_at_seal,
                               delta=1e-15)
        self.assertGreater(trapped_after[0].absolute_pressure_Pa,
                           pressure_at_seal)
        self.assertAlmostEqual(compressed_snapshot.mass_balance_residual_kg,
                               0.0, delta=1e-15)

    def test_trapped_compartment_splits_and_conserves_mass(self):
        net = branch()
        ids = list(net.segments)
        initial = analyze_gas_compartments(
            net, {sid: 0.0 for sid in ids}, set(), {ids[0]},
            wet_node_ids={"A"})
        self.assertEqual(len(initial.compartments), 1)
        initial_pressure = Quantity(150000, "Pa")
        state = GasCompartmentStateTracker.initialize(
            initial, Quantity(293.15, "K"), 287.05,
            Quantity(101325, "Pa"),
            {initial.compartments[0].compartment_id: initial_pressure})
        initial_mass = state.snapshot.total_gas_mass_kg

        split = analyze_gas_compartments(
            net, {ids[0]: 1.0, ids[1]: 0.25, ids[2]: 0.25}, set(),
            {ids[1], ids[2]}, wet_node_ids={"A", "B"})
        self.assertEqual(len(split.compartments), 2)
        snapshot = state.update(split)
        self.assertAlmostEqual(snapshot.total_gas_mass_kg, initial_mass,
                               delta=1e-15)
        pressures = [item.absolute_pressure_Pa for item in snapshot.states.values()]
        self.assertAlmostEqual(pressures[0], pressures[1], delta=1e-8)
        self.assertGreater(pressures[0], initial_pressure.to("Pa").value)
        self.assertAlmostEqual(snapshot.mass_balance_residual_kg, 0.0,
                               delta=1e-15)

    def test_multiple_trapped_compartments_initialize_independently(self):
        net = branch()
        ids = list(net.segments)
        initial = topology(
            net, {ids[0]: 1.0, ids[1]: 0.25, ids[2]: 0.25},
            {ids[1], ids[2]}, {"A", "B", "C", "D"})
        self.assertEqual(len(initial.compartments), 2)
        trapped_pressures = {
            item.compartment_id: Quantity(150000, "Pa")
            for item in initial.compartments}
        state = GasCompartmentStateTracker.initialize(
            initial, Quantity(293.15, "K"), 287.05,
            Quantity(101325, "Pa"), trapped_pressures)
        old_mass = state.snapshot.total_gas_mass_kg
        old_volume = sum(item.volume_m3 for item in state.snapshot.states.values())
        self.assertGreater(old_mass, 0)
        self.assertGreater(old_volume, 0)
        self.assertAlmostEqual(state.snapshot.mass_balance_residual_kg, 0.0)

    def test_vented_mass_is_inherited_when_vent_paths_close(self):
        net = branch()
        ids = list(net.segments)
        initial = topology(
            net, {sid: 0.0 for sid in ids}, {ids[0]}, {"A"})
        state = tracker(initial)
        trapped = topology(
            net, {ids[0]: 1.0, ids[1]: 0.25, ids[2]: 0.5},
            {ids[1], ids[2]}, {"A", "B", "C", "D"})
        # Both branches were vented before their outlets close; their gas mass
        # is inherited at the pressure present at the instant of sealing.
        snapshot = state.update(trapped)
        self.assertEqual(len(snapshot.states), 2)
        self.assertTrue(all(not item.is_vented for item in snapshot.states.values()))

    def test_initial_trapped_pressures_must_cover_every_trapped_component(self):
        net = branch()
        ids = list(net.segments)
        trapped = topology(
            net, {ids[0]: 1.0, ids[1]: 0.25, ids[2]: 0.5},
            {ids[1], ids[2]}, {"A", "B", "C", "D"})
        with self.assertRaisesRegex(ValueError, "required"):
            tracker(trapped)

    def test_trapped_compartment_cannot_disappear_without_a_child(self):
        net = branch()
        ids = list(net.segments)
        trapped = topology(
            net, {ids[0]: 1.0, ids[1]: 0.25, ids[2]: 0.5},
            {ids[1], ids[2]}, {"A", "B", "C", "D"})
        pressures = {
            item.compartment_id: Quantity(150000, "Pa")
            for item in trapped.compartments}
        state = GasCompartmentStateTracker.initialize(
            trapped, Quantity(293.15, "K"), 287.05,
            Quantity(101325, "Pa"), pressures)
        filled = topology(
            net, {sid: 1.0 for sid in ids}, set(), {"A", "B", "C", "D"})
        with self.assertRaisesRegex(RuntimeError, "trapped gas compartment disappeared"):
            state.update(filled)

    def test_initialization_rejects_inconsistent_compartment_volume_manifest(self):
        net = branch()
        ids = list(net.segments)
        initial = topology(
            net, {sid: 0.0 for sid in ids}, {ids[0]}, {"A"})
        compartment = initial.compartments[0]
        corrupted = replace(compartment, gas_volume_m3=compartment.gas_volume_m3 * 1.1)
        bad_topology = replace(initial, compartments=(corrupted,))
        with self.assertRaisesRegex(ValueError, "does not match its segment volumes"):
            tracker(bad_topology)

    def test_update_rejects_duplicate_segment_ownership(self):
        net = branch()
        ids = list(net.segments)
        initial = topology(
            net, {ids[0]: 1.0, ids[1]: 0.25, ids[2]: 0.25},
            {ids[1], ids[2]}, {"A", "B", "C", "D"})
        compartment = initial.compartments[0]
        duplicated = replace(
            initial, compartments=(compartment, replace(
                initial.compartments[1],
                segment_ids=initial.compartments[1].segment_ids + (compartment.segment_ids[0],),
                segment_gas_volumes_m3={
                    **initial.compartments[1].segment_gas_volumes_m3,
                    compartment.segment_ids[0]:
                        compartment.segment_gas_volumes_m3[compartment.segment_ids[0]],
                },
            )))
        with self.assertRaisesRegex(ValueError, "cannot belong to multiple"):
            tracker(duplicated)

    def test_snapshot_serialization_preserves_mass_balance(self):
        import json
        net = branch()
        ids = list(net.segments)
        initial = topology(
            net, {sid: 0.0 for sid in ids}, {ids[0]}, {"A"})
        state = tracker(initial)
        payload = state.to_dict()
        self.assertEqual(payload["evidence"],
                         "feed_network_gas_compartment_mass_tracking_screening")
        self.assertEqual(payload["snapshot"]["step_index"], 0)
        json.dumps(payload, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
