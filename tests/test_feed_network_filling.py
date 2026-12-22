"""Tests for transient 1-D wax feed-network filling."""
import math
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.engineering_data import DataStatus
from WaxMold.feed_network import FeedCrossSection, FeedNetwork, FeedNode, FeedSegment
from WaxMold.wax_rheology import RheologyPoint, WaxRheologyModel, RheologyModelType
from WaxMold.feed_network_filling import (
    simulate_feed_network_filling, SealedGasAirLockError,
)
from WaxMold.gas_venting import VentDuct, VentPath
from WaxMold.gas_vent_network import GasVentNode, GasVentEdge, GasVentNetwork
from WaxMold.gas_compartment_topology import analyze_gas_compartments


def circle(diameter_mm):
    return FeedCrossSection("circular", {"diameter": Quantity(diameter_mm, "mm")})


def wax(viscosity=1.0):
    return WaxRheologyModel(
        "Newtonian wax", "wax-test", RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE,
        [
            RheologyPoint(Quantity(40, "degC"), Quantity(viscosity, "Pa.s"),
                          "Measured rheometer data", DataStatus.MEASURED),
            RheologyPoint(Quantity(80, "degC"), Quantity(viscosity, "Pa.s"),
                          "Measured rheometer data", DataStatus.MEASURED),
        ])


def wax_surface():
    points = []
    for temperature, low, high in ((40, 1.0, 0.5), (80, 0.8, 0.4)):
        points.extend([
            RheologyPoint(Quantity(temperature, "degC"), Quantity(low, "Pa.s"),
                          "Measured rheometer surface", DataStatus.MEASURED,
                          Quantity(1, "1/s")),
            RheologyPoint(Quantity(temperature, "degC"), Quantity(high, "Pa.s"),
                          "Measured rheometer surface", DataStatus.MEASURED,
                          Quantity(1000000, "1/s")),
        ])
    return WaxRheologyModel(
        "Shear-thinning wax", "wax-shear-test",
        RheologyModelType.APPARENT_VISCOSITY_SURFACE, points)


def straight():
    nodes = [
        FeedNode("Inlet", (0, 0, 0), node_id="A", role="inlet"),
        FeedNode("Vent", (0, 0, 100), node_id="B", role="vent"),
    ]
    segment = FeedSegment("Sprue", "sprue", "A", "B",
                          [(0, 0, 0), (0, 0, 100)], [circle(10)])
    return FeedNetwork("Straight", nodes, [segment]), segment.segment_id


def branch():
    nodes = [
        FeedNode("Inlet", (0, 0, 0), node_id="A", role="inlet"),
        FeedNode("Junction", (0, 0, 100), node_id="B"),
        FeedNode("Vent 1", (-50, 0, 100), node_id="C", role="vent"),
        FeedNode("Vent 2", (50, 0, 100), node_id="D", role="vent"),
    ]
    segments = [
        FeedSegment("Sprue", "sprue", "A", "B",
                    [(0, 0, 0), (0, 0, 100)], [circle(10)]),
        FeedSegment("Runner 1", "runner", "B", "C",
                    [(0, 0, 100), (-50, 0, 100)], [circle(6)]),
        FeedSegment("Runner 2", "runner", "B", "D",
                    [(0, 0, 100), (50, 0, 100)], [circle(6)]),
    ]
    return FeedNetwork("Branch", nodes, segments)


def simulate(net, vents, inlet_pressure=Quantity(100, "Pa"), **options):
    temperatures = {sid: Quantity(60, "degC") for sid in net.segments}
    return simulate_feed_network_filling(
        net, wax(), temperatures, Quantity(900, "kg/m3"),
        {"A": inlet_pressure}, vents, **options)


class FeedNetworkFillingTests(unittest.TestCase):
    def test_straight_segment_fills_and_conserves_volume(self):
        net, sid = straight()
        result = simulate(net, {"B": Quantity(0, "Pa")})
        self.assertEqual(result.status, "screening_estimate")
        self.assertAlmostEqual(result.segment_fill_fractions[sid], 1.0)
        self.assertAlmostEqual(result.segment_front_positions_m[sid],
                               net.segments[sid].length_m)
        self.assertAlmostEqual(result.inlet_volume_m3,
                               net.segments[sid].volume_m3, places=12)
        self.assertAlmostEqual(result.volume_balance_residual_m3, 0.0,
                               delta=1e-14)
        self.assertGreater(len(result.time_history), 1)
        final_history = result.time_history[-1]
        self.assertAlmostEqual(
            final_history["gas_compartment_topology"][
                "total_residual_gas_volume_m3"], 0.0, delta=1e-15)
        self.assertEqual(final_history["fill_fractions"][sid], 1.0)

    def test_parallel_branches_split_flow_and_finish_together(self):
        net = branch()
        result = simulate(net, {
            "C": Quantity(0, "Pa"), "D": Quantity(0, "Pa")})
        ids = list(net.segments)
        self.assertAlmostEqual(result.segment_fill_fractions[ids[1]], 1.0)
        self.assertAlmostEqual(result.segment_fill_fractions[ids[2]], 1.0)
        self.assertAlmostEqual(result.segment_fill_arrival_times_s[ids[1]],
                               result.segment_fill_arrival_times_s[ids[2]],
                               delta=1e-8)
        self.assertAlmostEqual(result.inlet_volume_m3,
                               net.total_volume_m3, delta=1e-12)

    def test_completed_branch_remains_vented_and_volume_is_conserved(self):
        net = branch()
        ids = list(net.segments)
        net.segments[ids[2]].sections = [circle(3)]
        result = simulate(net, {
            "C": Quantity(0, "Pa"), "D": Quantity(0, "Pa")})
        self.assertGreater(result.vented_volume_m3, 0.0)
        self.assertAlmostEqual(
            result.inlet_volume_m3,
            result.filled_volume_m3 + result.vented_volume_m3,
            delta=1e-12)
        self.assertAlmostEqual(result.filled_volume_m3, net.total_volume_m3,
                               delta=1e-12)
        self.assertTrue(any(item["vented_volume_m3"] > 0
                            for item in result.time_history))

    def test_adaptive_time_step_respects_fraction_increment(self):
        net, sid = straight()
        result = simulate(net, {"B": Quantity(0, "Pa")},
                          maximum_fraction_increment=0.05)
        for previous, current in zip(result.time_history,
                                     result.time_history[1:]):
            delta = (current["fill_fractions"][sid] -
                     previous["fill_fractions"][sid])
            self.assertLessEqual(delta, 0.0500000001)

    def test_finite_compressible_vent_backpressure_couples_to_wax_front(self):
        net, sid = straight()
        vent_path = VentPath("vent-" + sid, (
            VentDuct(Quantity(1, "mm"), Quantity(5, "mm")),))
        result = simulate_feed_network_filling(
            net, wax(), {sid: Quantity(60, "degC") for sid in net.segments},
            Quantity(900, "kg/m3"), {"A": Quantity(100, "Pa")},
            {"B": Quantity(0, "Pa")},
            maximum_time_step_s=0.5,
            vent_paths_by_front={sid: (vent_path,)},
            gas_dynamic_viscosity=Quantity(1.8e-5, "Pa.s"),
            gas_temperature=Quantity(293.15, "K"),
            gas_specific_gas_constant=287.05,
            gas_outlet_absolute_pressure=Quantity(101325, "Pa"),
        )
        self.assertGreater(result.front_gas_pressures_Pa[sid], 0.0)
        self.assertGreater(result.gas_coupling_iterations, 0)
        self.assertIn(sid, result.front_gas_path_flows_m3_s)
        self.assertGreater(
            result.front_gas_path_flows_m3_s[sid]["vent-" + sid], 0.0)
        self.assertGreater(result.total_fill_time_s, 0.0)
        self.assertEqual(
            result.provenance["gas_outlet_absolute_pressure"]["value"], 101325)
        self.assertTrue(any(
            item["gas_coupling_iterations"] > 0
            for item in result.time_history))

    def test_shared_manifold_couples_multiple_wax_fronts(self):
        net = branch()
        ids = list(net.segments)
        gas_duct = VentDuct(Quantity(10, "mm"), Quantity(5, "mm"))
        gas_network = GasVentNetwork(
            "Shared cavity vent",
            [GasVentNode(node) for node in ("F1", "F2", "M", "O")],
            [
                GasVentEdge("F1-M", "F1", "M", gas_duct),
                GasVentEdge("F2-M", "F2", "M", gas_duct),
                GasVentEdge("M-O", "M", "O", gas_duct),
            ], ["O"])
        result = simulate_feed_network_filling(
            net, wax(), {sid: Quantity(60, "degC") for sid in net.segments},
            Quantity(900, "kg/m3"), {"A": Quantity(100, "Pa")},
            {"C": Quantity(0, "Pa"), "D": Quantity(0, "Pa")},
            maximum_time_step_s=0.5,
            shared_gas_vent_network=gas_network,
            front_gas_node_by_segment={
                ids[0]: "F1", ids[1]: "F1", ids[2]: "F2"},
            gas_dynamic_viscosity=Quantity(1.8e-5, "Pa.s"),
            gas_temperature=Quantity(293.15, "K"),
            gas_specific_gas_constant=287.05,
            gas_outlet_absolute_pressure=Quantity(101325, "Pa"),
        )
        diagnostics = result.shared_gas_network_diagnostics
        self.assertIn("node_absolute_pressures_Pa", diagnostics)
        self.assertGreater(diagnostics["node_absolute_pressures_Pa"]["M"], 101325)
        self.assertGreater(result.gas_coupling_iterations, 0)
        self.assertAlmostEqual(result.volume_balance_residual_m3, 0.0,
                               delta=1e-12)

    def test_finite_venting_requires_explicit_absolute_outlet_pressure(self):
        net, sid = straight()
        path = VentPath("vent", (
            VentDuct(Quantity(1, "mm"), Quantity(1, "mm")),))
        with self.assertRaisesRegex(TypeError, "absolute outlet pressure"):
            simulate_feed_network_filling(
                net, wax(), {sid: Quantity(60, "degC") for sid in net.segments},
                Quantity(900, "kg/m3"), {"A": Quantity(100, "Pa")},
                {"B": Quantity(0, "Pa")},
                vent_paths_by_front={sid: (path,)},
                gas_dynamic_viscosity=Quantity(1.8e-5, "Pa.s"),
                gas_temperature=Quantity(293.15, "K"),
                gas_specific_gas_constant=287.05)

    def test_apparent_viscosity_extrapolation_is_rejected(self):
        net, _ = straight()
        model = WaxRheologyModel(
            "Apparent", "wax-test", RheologyModelType.APPARENT_VISCOSITY_SURFACE,
            [
                RheologyPoint(Quantity(40, "degC"), Quantity(1, "Pa.s"),
                              "Measured", DataStatus.MEASURED, Quantity(10, "1/s")),
                RheologyPoint(Quantity(40, "degC"), Quantity(0.5, "Pa.s"),
                              "Measured", DataStatus.MEASURED, Quantity(100, "1/s")),
                RheologyPoint(Quantity(80, "degC"), Quantity(0.8, "Pa.s"),
                              "Measured", DataStatus.MEASURED, Quantity(10, "1/s")),
                RheologyPoint(Quantity(80, "degC"), Quantity(0.4, "Pa.s"),
                              "Measured", DataStatus.MEASURED, Quantity(100, "1/s")),
            ])
        with self.assertRaisesRegex(ValueError, "outside supplied data range"):
            simulate_feed_network_filling(
                net, model, {sid: Quantity(60, "degC") for sid in net.segments},
                Quantity(900, "kg/m3"), {"A": Quantity(100, "kPa")},
                {"B": Quantity(0, "Pa")})

    def test_rejects_front_without_a_vent_path(self):
        nodes = [
            FeedNode("Inlet", (0, 0, 0), node_id="A"),
            FeedNode("Junction", (0, 0, 100), node_id="B"),
            FeedNode("Dead end", (100, 0, 100), node_id="C"),
            FeedNode("Vent", (0, 100, 100), node_id="D"),
        ]
        segments = [
            FeedSegment("Sprue", "sprue", "A", "B",
                        [(0, 0, 0), (0, 0, 100)], [circle(10)]),
            FeedSegment("Dead branch", "runner", "B", "C",
                        [(0, 0, 100), (100, 0, 100)], [circle(6)]),
            FeedSegment("Vented branch", "runner", "B", "D",
                        [(0, 0, 100), (0, 100, 100)], [circle(6)]),
        ]
        net = FeedNetwork("Dead branch", nodes, segments)
        with self.assertRaisesRegex(ValueError, "trapped gas compartment"):
            simulate(net, {"D": Quantity(0, "Pa")})

    def test_rejects_cycle_and_bad_pressure_controls(self):
        nodes = [
            FeedNode("A", (0, 0, 0), node_id="A"),
            FeedNode("B", (100, 0, 0), node_id="B"),
            FeedNode("C", (50, 100, 0), node_id="C"),
        ]
        segments = [
            FeedSegment("AB", "runner", "A", "B",
                        [(0, 0, 0), (100, 0, 0)], [circle(6)]),
            FeedSegment("BC", "runner", "B", "C",
                        [(100, 0, 0), (50, 100, 0)], [circle(6)]),
            FeedSegment("CA", "runner", "C", "A",
                        [(50, 100, 0), (0, 0, 0)], [circle(6)]),
        ]
        net = FeedNetwork("Cycle", nodes, segments)
        with self.assertRaisesRegex(NotImplementedError, "cycles"):
            simulate_feed_network_filling(
                net, wax(), {sid: Quantity(60, "degC") for sid in net.segments},
                Quantity(900, "kg/m3"), {"A": Quantity(100, "kPa")},
                {"C": Quantity(0, "Pa")})
        net = branch()
        with self.assertRaisesRegex(ValueError, "equal"):
            simulate(net, {"C": Quantity(0, "Pa"), "D": Quantity(1, "Pa")})

    def test_rejects_unreachable_segment_and_invalid_time_controls(self):
        net, _ = straight()
        net.add_node(FeedNode("Isolated", (200, 0, 0), node_id="X"))
        net.add_node(FeedNode("Isolated end", (300, 0, 0), node_id="Y"))
        net.add_segment(FeedSegment("Unreachable", "runner", "X", "Y",
                                    [(200, 0, 0), (300, 0, 0)], [circle(6)]))
        with self.assertRaisesRegex(ValueError, "directionally reachable"):
            simulate(net, {"B": Quantity(0, "Pa")})
        net, _ = straight()
        with self.assertRaisesRegex(ValueError, "maximum_fraction_increment"):
            simulate(net, {"B": Quantity(0, "Pa")},
                     maximum_fraction_increment=0.0)

    def test_apparent_viscosity_surface_is_iterated_and_reported(self):
        net, sid = straight()
        result = simulate_feed_network_filling(
            net, wax_surface(), {sid: Quantity(60, "degC")},
            Quantity(900, "kg/m3"), {"A": Quantity(100, "Pa")},
            {"B": Quantity(0, "Pa")}, maximum_time_step_s=0.2,
            maximum_rheology_iterations=100, rheology_tolerance=1e-6,
            rheology_relaxation=0.5)
        self.assertGreater(result.rheology_coupling_iterations, 1)
        self.assertLessEqual(result.rheology_relative_change, 1e-6)
        self.assertGreater(result.segment_viscosities_Pa_s[sid], 0.0)
        self.assertAlmostEqual(result.volume_balance_residual_m3, 0.0,
                               delta=1e-12)

    def test_apparent_viscosity_shear_extrapolation_is_rejected(self):
        net, sid = straight()
        with self.assertRaisesRegex(ValueError, "outside supplied data range"):
            simulate_feed_network_filling(
                net, wax_surface(), {sid: Quantity(60, "degC")},
                Quantity(900, "kg/m3"), {"A": Quantity(1e6, "Pa")},
                {"B": Quantity(0, "Pa")})

    def test_apparent_viscosity_nonconvergence_fails_closed(self):
        net, sid = straight()
        with self.assertRaisesRegex(RuntimeError, "rheology coupling did not converge"):
            simulate_feed_network_filling(
                net, wax_surface(), {sid: Quantity(60, "degC")},
                Quantity(900, "kg/m3"), {"A": Quantity(100, "Pa")},
                {"B": Quantity(0, "Pa")}, maximum_rheology_iterations=1,
                rheology_tolerance=1e-14, rheology_relaxation=0.5)

    def test_sealed_gas_pressure_feedback_detects_air_lock(self):
        nodes = [
            FeedNode("Inlet", (0, 0, 0), node_id="A", role="inlet"),
            FeedNode("Fast branch", (0, 0, 50), node_id="B"),
            FeedNode("Slow branch", (50, 0, 0), node_id="C"),
            FeedNode("Common vent", (0, 0, 100), node_id="D", role="vent"),
        ]
        segments = [
            FeedSegment("Fast inlet", "runner", "A", "B",
                        [(0, 0, 0), (0, 0, 50)], [circle(10)]),
            FeedSegment("Slow inlet", "runner", "A", "C",
                        [(0, 0, 0), (50, 0, 0)], [circle(5)]),
            FeedSegment("Fast outlet", "runner", "B", "D",
                        [(0, 0, 50), (0, 0, 100)], [circle(10)]),
            FeedSegment("Slow outlet", "runner", "C", "D",
                        [(50, 0, 0), (0, 0, 100)], [circle(5)]),
        ]
        net = FeedNetwork("Converging branches", nodes, segments)
        temperatures = {sid: Quantity(60, "degC") for sid in net.segments}
        with self.assertRaisesRegex(SealedGasAirLockError, "Sealed-gas air lock") as caught:
            simulate_feed_network_filling(
                net, wax(), temperatures, Quantity(900, "kg/m3"),
                {"A": Quantity(100, "Pa")}, {"D": Quantity(0, "Pa")},
                maximum_time_step_s=0.05,
                gas_compartment_compression=True,
                gas_temperature=Quantity(293.15, "K"),
                gas_specific_gas_constant=287.05,
                gas_outlet_absolute_pressure=Quantity(101325, "Pa"),
                maximum_gas_volume_fraction_change=0.02)
        diagnostic = caught.exception.diagnostics
        self.assertGreater(diagnostic["time_s"], 0.0)
        self.assertTrue(diagnostic["front_ids"])
        self.assertTrue(diagnostic["gas_state"]["states"])
        self.assertIn("fill_fractions", diagnostic)

    def test_initially_trapped_front_uses_explicit_absolute_pressure(self):
        nodes = [
            FeedNode("Inlet", (0, 0, 0), node_id="A", role="inlet"),
            FeedNode("Open vent", (0, 0, 100), node_id="B", role="vent"),
            FeedNode("Sealed end", (100, 0, 100), node_id="C"),
        ]
        segments = [
            FeedSegment("Vented path", "runner", "A", "B",
                        [(0, 0, 0), (0, 0, 100)], [circle(10)]),
            FeedSegment("Sealed path", "runner", "A", "C",
                        [(0, 0, 0), (100, 0, 100)], [circle(5)]),
        ]
        net = FeedNetwork("Initial sealed branch", nodes, segments)
        active = set(net.segments)
        initial_topology = analyze_gas_compartments(
            net, {sid: 0.0 for sid in net.segments}, {"B"}, active,
            wet_node_ids={"A"})
        self.assertEqual(len(initial_topology.trapped_compartment_ids), 1)
        trapped_id = initial_topology.trapped_compartment_ids[0]
        temperatures = {sid: Quantity(60, "degC") for sid in net.segments}
        with self.assertRaisesRegex(SealedGasAirLockError, "Sealed-gas air lock"):
            simulate_feed_network_filling(
                net, wax(), temperatures, Quantity(900, "kg/m3"),
                {"A": Quantity(100, "Pa")}, {"B": Quantity(0, "Pa")},
                gas_compartment_compression=True,
                gas_temperature=Quantity(293.15, "K"),
                gas_specific_gas_constant=287.05,
                gas_outlet_absolute_pressure=Quantity(101325, "Pa"),
                trapped_gas_initial_pressures={
                    trapped_id: Quantity(101350, "Pa")})

    def test_sealed_gas_compression_requires_explicit_absolute_state(self):
        net, _ = straight()
        with self.assertRaisesRegex(TypeError, "absolute gas_temperature"):
            simulate_feed_network_filling(
                net, wax(), {sid: Quantity(60, "degC") for sid in net.segments},
                Quantity(900, "kg/m3"), {"A": Quantity(100, "Pa")},
                {"B": Quantity(0, "Pa")}, gas_compartment_compression=True)

    def test_sealed_gas_compression_cannot_be_combined_with_vent_path_solver(self):
        net, sid = straight()
        path = VentPath("vent", (VentDuct(
            Quantity(1, "m"), Quantity(10, "mm")),))
        with self.assertRaisesRegex(ValueError, "cannot yet be combined"):
            simulate_feed_network_filling(
                net, wax(), {sid: Quantity(60, "degC")}, Quantity(900, "kg/m3"),
                {"A": Quantity(100, "Pa")}, {"B": Quantity(0, "Pa")},
                vent_paths_by_front={sid: (path,)},
                gas_dynamic_viscosity=Quantity(1.8e-5, "Pa.s"),
                gas_temperature=Quantity(293.15, "K"),
                gas_specific_gas_constant=287.05,
                gas_outlet_absolute_pressure=Quantity(101325, "Pa"),
                gas_compartment_compression=True)

    def test_laminar_validity_is_checked_at_every_time_step(self):
        net, _ = straight()
        with self.assertRaisesRegex(ValueError, "Reynolds number >= 2000"):
            simulate(net, {"B": Quantity(0, "Pa")},
                     inlet_pressure=Quantity(100, "MPa"))

    def test_serialization_is_finite_and_identifies_model_scope(self):
        net, _ = straight()
        result = simulate(net, {"B": Quantity(0, "Pa")})
        payload = result.to_dict()
        self.assertEqual(payload["evidence"],
            "quasi_steady_1d_wax_front_with_optional_compressible_vent_coupling_screening_not_cavity_3d_cfd")
        self.assertIn("rheology_model", payload["provenance"])
        self.assertIn("feed_network", payload["provenance"])
        self.assertIn(next(iter(net.segments)), payload["segment_reynolds_numbers"])
        import json
        json.dumps(payload, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
