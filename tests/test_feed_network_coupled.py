"""Tests for coupled steady wax feed thermo-hydraulic analysis."""
import os
import json
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.feed_network import FeedCrossSection, FeedNetwork, FeedNode, FeedSegment
from WaxMold.wax_rheology import (
    RheologyPoint, WaxRheologyModel, RheologyModelType,
)
from WaxMold.thermal_enthalpy import HeatCapacityPoint, ThermalEnthalpyModel
from WaxMold.engineering_data import DataStatus
from WaxMold.feed_network_coupled import solve_coupled_feed_network


def section():
    return FeedCrossSection("circular", {"diameter": Quantity(10, "mm")})


def network():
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
    return FeedNetwork("Coupled test", nodes, segments)


def models():
    rheology = WaxRheologyModel(
        "Wax viscosity", "wax-test",
        RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE,
        [
            RheologyPoint(Quantity(300, "K"), Quantity(0.4, "Pa.s"),
                          "Measured rheometer data", DataStatus.MEASURED),
            RheologyPoint(Quantity(500, "K"), Quantity(0.1, "Pa.s"),
                          "Measured rheometer data", DataStatus.MEASURED),
        ],
    )
    enthalpy = ThermalEnthalpyModel(
        "Wax enthalpy", "wax-test",
        [
            HeatCapacityPoint(Quantity(300, "K"), Quantity(2000, "J/(kg.K)"),
                              "Measured DSC", DataStatus.MEASURED),
            HeatCapacityPoint(Quantity(500, "K"), Quantity(2000, "J/(kg.K)"),
                              "Measured DSC", DataStatus.MEASURED),
        ], Quantity(300, "K"))
    return rheology, enthalpy


class CoupledFeedNetworkTests(unittest.TestCase):
    def test_adiabatic_case_converges_and_preserves_temperature(self):
        net = network()
        rheology, enthalpy = models()
        ids = list(net.segments)
        result = solve_coupled_feed_network(
            net, rheology, enthalpy, Quantity(900, "kg/m3"),
            {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa")},
            {"A": Quantity(450, "K")},
            {sid: Quantity(300, "K") for sid in ids},
            {sid: Quantity(0, "W/(m2.K)") for sid in ids},
        )
        self.assertEqual(result.status, "screening_estimate")
        self.assertGreaterEqual(result.coupling_iterations, 2)
        self.assertLessEqual(result.maximum_temperature_change_K, 1e-3)
        self.assertLessEqual(result.maximum_relative_flow_change, 1e-5)
        for value in result.segment_effective_temperatures_K.values():
            self.assertAlmostEqual(value, 450.0, places=6)
        self.assertEqual(result.to_dict()["evidence"],
            "steady_1d_thermo_hydraulic_fixed_point_screening_not_transient_3d_cfd")
        payload = result.to_dict()
        self.assertIn("rheology_model", payload["provenance"])
        self.assertIn("enthalpy_model", payload["provenance"])
        self.assertEqual(payload["provenance"]["feed_network"]["network_id"],
                         net.network_id)
        json.dumps(payload, allow_nan=False)

    def test_cooling_and_temperature_dependent_viscosity_are_coupled(self):
        net = network()
        rheology, enthalpy = models()
        ids = list(net.segments)
        result = solve_coupled_feed_network(
            net, rheology, enthalpy, Quantity(900, "kg/m3"),
            {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa")},
            {"A": Quantity(450, "K")},
            {sid: Quantity(300, "K") for sid in ids},
            {sid: Quantity(5000, "W/(m2.K)") for sid in ids},
            temperature_tolerance_K=1e-4,
            relative_flow_tolerance=1e-5,
            temperature_relaxation=0.5,
        )
        self.assertGreater(result.coupling_iterations, 2)
        self.assertGreater(result.thermal_result.net_wall_heat_rate_W, 0.0)
        self.assertLess(result.thermal_result.segment_outlet_temperatures_K[ids[-1]],
                        450.0)
        self.assertLessEqual(result.maximum_temperature_change_K, 1e-4)
        self.assertLessEqual(result.maximum_relative_flow_change, 1e-5)

    def test_iteration_limit_fails_closed(self):
        net = network()
        rheology, enthalpy = models()
        ids = list(net.segments)
        with self.assertRaisesRegex(RuntimeError, "did not converge"):
            solve_coupled_feed_network(
                net, rheology, enthalpy, Quantity(900, "kg/m3"),
                {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa")},
                {"A": Quantity(450, "K")},
                {sid: Quantity(300, "K") for sid in ids},
                {sid: Quantity(5000, "W/(m2.K)") for sid in ids},
                maximum_coupling_iterations=2,
                temperature_tolerance_K=1e-12,
                relative_flow_tolerance=1e-12,
                temperature_relaxation=1.0,
            )

    def test_incomplete_wall_map_and_invalid_controls_rejected(self):
        net = network()
        rheology, enthalpy = models()
        ids = list(net.segments)
        args = (
            net, rheology, enthalpy, Quantity(900, "kg/m3"),
            {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa")},
            {"A": Quantity(450, "K")},
        )
        with self.assertRaisesRegex(ValueError, "cover every feed segment"):
            solve_coupled_feed_network(
                *args, {ids[0]: Quantity(300, "K")},
                {sid: Quantity(0, "W/(m2.K)") for sid in ids})
        with self.assertRaisesRegex(ValueError, "temperature_relaxation"):
            solve_coupled_feed_network(
                *args, {sid: Quantity(300, "K") for sid in ids},
                {sid: Quantity(0, "W/(m2.K)") for sid in ids},
                temperature_relaxation=0.0)


if __name__ == "__main__":
    unittest.main()
