"""Tests for steady 1-D wax-network enthalpy transport."""
import math
from dataclasses import replace
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.feed_network import FeedCrossSection, FeedNetwork, FeedNode, FeedSegment
from WaxMold.feed_network_flow import FeedNetworkFlowResult
from WaxMold.thermal_enthalpy import (
    HeatCapacityPoint, PhaseChangeInterval, ThermalEnthalpyModel,
)
from WaxMold.engineering_data import DataStatus
from WaxMold.feed_network_thermal import solve_feed_network_thermal_transport


def section(diameter_mm=10):
    return FeedCrossSection("circular", {"diameter": Quantity(diameter_mm, "mm")})


def enthalpy_model(phase_change=None):
    points = [
        HeatCapacityPoint(Quantity(300, "K"), Quantity(2000, "J/(kg.K)"),
                          "Measured DSC", DataStatus.MEASURED),
        HeatCapacityPoint(Quantity(500, "K"), Quantity(2000, "J/(kg.K)"),
                          "Measured DSC", DataStatus.MEASURED),
    ]
    return ThermalEnthalpyModel("Wax test", "wax-test", points,
                                Quantity(300, "K"), phase_change)


def two_segment_network():
    nodes = [
        FeedNode("Inlet", (0, 0, 0), node_id="A"),
        FeedNode("Junction", (0, 0, 100), node_id="B"),
        FeedNode("Outlet", (0, 0, 200), node_id="C"),
    ]
    segments = [
        FeedSegment("Sprue", "sprue", "A", "B",
                    [(0, 0, 0), (0, 0, 100)], [section()]),
        FeedSegment("Runner", "runner", "B", "C",
                    [(0, 0, 100), (0, 0, 200)], [section()]),
    ]
    return FeedNetwork("Two segment", nodes, segments)


def flow_result(network, flows):
    return FeedNetworkFlowResult(
        "screening_estimate", {}, flows, {}, {}, {},
        sum(max(v, 0) for v in flows.values()),
        sum(max(-v, 0) for v in flows.values()),
        0.0, 1, (), ())


class FeedNetworkThermalTests(unittest.TestCase):
    def test_adiabatic_transport_preserves_temperature_and_enthalpy(self):
        network = two_segment_network()
        flows = {sid: 1e-5 for sid in network.segments}
        result = solve_feed_network_thermal_transport(
            network, flow_result(network, flows), enthalpy_model(),
            Quantity(900, "kg/m3"), {"A": Quantity(400, "K")},
            {sid: Quantity(300, "K") for sid in network.segments},
            {sid: Quantity(0, "W/(m2.K)") for sid in network.segments},
        )
        for value in result.segment_outlet_temperatures_K.values():
            self.assertAlmostEqual(value, 400.0, places=7)
        self.assertAlmostEqual(result.net_wall_heat_rate_W, 0.0, places=12)
        self.assertAlmostEqual(result.energy_balance_residual_W, 0.0, places=12)

    def test_heat_loss_matches_analytic_constant_cp_solution(self):
        network = two_segment_network()
        segment = list(network.segments.values())[0]
        flows = {sid: 1e-5 for sid in network.segments}
        coefficient = 100.0
        result = solve_feed_network_thermal_transport(
            network, flow_result(network, flows), enthalpy_model(),
            Quantity(900, "kg/m3"), {"A": Quantity(400, "K")},
            {sid: Quantity(300, "K") for sid in network.segments},
            {segment.segment_id: Quantity(coefficient, "W/(m2.K)"),
             list(network.segments)[1]: Quantity(0, "W/(m2.K)")},
        )
        length, perimeter = 0.1, math.pi * 0.01
        mass_flow = 900 * 1e-5
        expected = 300 + 100 * math.exp(
            -coefficient * perimeter * length / (mass_flow * 2000))
        self.assertAlmostEqual(
            result.segment_outlet_temperatures_K[segment.segment_id],
            expected, places=5)
        self.assertGreater(result.segment_heat_rates_W[segment.segment_id], 0.0)

    def test_branch_junction_mixes_incoming_enthalpy_by_mass(self):
        nodes = [
            FeedNode("Hot inlet", (0, 0, 0), node_id="A"),
            FeedNode("Cool inlet", (100, 0, 0), node_id="B"),
            FeedNode("Mix", (50, 100, 0), node_id="C"),
            FeedNode("Outlet", (50, 200, 0), node_id="D"),
        ]
        segments = [
            FeedSegment("Hot branch", "runner", "A", "C",
                        [(0, 0, 0), (50, 100, 0)], [section()]),
            FeedSegment("Cool branch", "runner", "B", "C",
                        [(100, 0, 0), (50, 100, 0)], [section()]),
            FeedSegment("Common gate", "gate", "C", "D",
                        [(50, 100, 0), (50, 200, 0)], [section()]),
        ]
        network = FeedNetwork("Mixing", nodes, segments)
        ids = list(network.segments)
        flows = {ids[0]: 1e-5, ids[1]: 1e-5, ids[2]: 2e-5}
        result = solve_feed_network_thermal_transport(
            network, flow_result(network, flows), enthalpy_model(),
            Quantity(900, "kg/m3"),
            {"A": Quantity(450, "K"), "B": Quantity(350, "K")},
            {sid: Quantity(300, "K") for sid in ids},
            {sid: Quantity(0, "W/(m2.K)") for sid in ids},
        )
        self.assertAlmostEqual(result.node_temperatures_K["C"], 400.0, places=7)
        self.assertAlmostEqual(result.segment_inlet_temperatures_K[ids[2]],
                               400.0, places=7)
        self.assertAlmostEqual(result.energy_balance_residual_W, 0.0, places=10)

    def test_reversed_segment_flow_is_oriented_automatically(self):
        network = two_segment_network()
        ids = list(network.segments)
        flows = {ids[0]: -1e-5, ids[1]: -1e-5}
        result = solve_feed_network_thermal_transport(
            network, flow_result(network, flows), enthalpy_model(),
            Quantity(900, "kg/m3"), {"C": Quantity(420, "K")},
            {sid: Quantity(300, "K") for sid in ids},
            {sid: Quantity(0, "W/(m2.K)") for sid in ids},
        )
        self.assertAlmostEqual(result.node_temperatures_K["A"], 420.0, places=7)
        self.assertAlmostEqual(result.segment_inlet_temperatures_K[ids[1]],
                               420.0, places=7)

    def test_phase_change_enthalpy_is_used_in_transport(self):
        phase = PhaseChangeInterval(
            Quantity(350, "K"), Quantity(370, "K"),
            Quantity(100000, "J/kg"), "Measured DSC", DataStatus.MEASURED)
        model = enthalpy_model(phase)
        network = two_segment_network()
        ids = list(network.segments)
        result = solve_feed_network_thermal_transport(
            network, flow_result(network, {sid: 1e-5 for sid in ids}),
            model, Quantity(900, "kg/m3"), {"A": Quantity(400, "K")},
            {sid: Quantity(300, "K") for sid in ids},
            {ids[0]: Quantity(500, "W/(m2.K)"),
             ids[1]: Quantity(500, "W/(m2.K)")},
        )
        self.assertLess(result.segment_outlet_temperatures_K[ids[-1]], 400.0)
        self.assertGreater(result.segment_axial_steps[ids[0]], 0)
        self.assertAlmostEqual(result.energy_balance_residual_W, 0.0,
                               delta=1e-6)

    def test_missing_source_temperature_and_incomplete_maps_rejected(self):
        network = two_segment_network()
        ids = list(network.segments)
        flow = flow_result(network, {sid: 1e-5 for sid in ids})
        with self.assertRaisesRegex(ValueError, "cover every directed source"):
            solve_feed_network_thermal_transport(
                network, flow, enthalpy_model(), Quantity(900, "kg/m3"), {},
                {sid: Quantity(300, "K") for sid in ids},
                {sid: Quantity(0, "W/(m2.K)") for sid in ids})
        with self.assertRaisesRegex(ValueError, "cover every segment"):
            solve_feed_network_thermal_transport(
                network, flow, enthalpy_model(), Quantity(900, "kg/m3"),
                {"A": Quantity(400, "K")},
                {ids[0]: Quantity(300, "K")},
                {sid: Quantity(0, "W/(m2.K)") for sid in ids})

    def test_hydraulically_invalid_laminar_result_is_rejected(self):
        network = two_segment_network()
        ids = list(network.segments)
        invalid = replace(flow_result(network, {sid: 1e-5 for sid in ids}),
                          status="outside_laminar_validity")
        with self.assertRaisesRegex(ValueError, "hydraulically valid laminar"):
            solve_feed_network_thermal_transport(
                network, invalid, enthalpy_model(), Quantity(900, "kg/m3"),
                {"A": Quantity(400, "K")},
                {sid: Quantity(300, "K") for sid in ids},
                {sid: Quantity(0, "W/(m2.K)") for sid in ids})

    def test_zero_flow_and_invalid_thermal_inputs_rejected(self):
        network = two_segment_network()
        ids = list(network.segments)
        with self.assertRaisesRegex(ValueError, "non-zero solved flow"):
            solve_feed_network_thermal_transport(
                network, flow_result(network, {ids[0]: 1e-5, ids[1]: 0.0}),
                enthalpy_model(), Quantity(900, "kg/m3"),
                {"A": Quantity(400, "K")},
                {sid: Quantity(300, "K") for sid in ids},
                {sid: Quantity(0, "W/(m2.K)") for sid in ids})
        with self.assertRaises(ValueError):
            solve_feed_network_thermal_transport(
                network, flow_result(network, {sid: 1e-5 for sid in ids}),
                enthalpy_model(), Quantity(900, "kg/m3"),
                {"A": Quantity(400, "K")},
                {sid: Quantity(300, "K") for sid in ids},
                {ids[0]: Quantity(-1, "W/(m2.K)"),
                 ids[1]: Quantity(0, "W/(m2.K)")})

    def test_closed_loop_flow_orientation_is_explicitly_unsupported(self):
        nodes = [
            FeedNode("A", (0, 0, 0), node_id="A"),
            FeedNode("B", (100, 0, 0), node_id="B"),
            FeedNode("C", (50, 100, 0), node_id="C"),
        ]
        segments = [
            FeedSegment("AB", "runner", "A", "B",
                        [(0, 0, 0), (100, 0, 0)], [section()]),
            FeedSegment("BC", "runner", "B", "C",
                        [(100, 0, 0), (50, 100, 0)], [section()]),
            FeedSegment("CA", "runner", "C", "A",
                        [(50, 100, 0), (0, 0, 0)], [section()]),
        ]
        network = FeedNetwork("Loop", nodes, segments)
        ids = list(network.segments)
        with self.assertRaisesRegex(NotImplementedError, "Closed-loop"):
            solve_feed_network_thermal_transport(
                network, flow_result(network, {sid: 1e-5 for sid in ids}),
                enthalpy_model(), Quantity(900, "kg/m3"),
                {"A": Quantity(400, "K")},
                {sid: Quantity(300, "K") for sid in ids},
                {sid: Quantity(0, "W/(m2.K)") for sid in ids})


if __name__ == "__main__":
    unittest.main()
