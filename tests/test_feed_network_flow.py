"""Tests for one-dimensional laminar wax feed-network flow screening."""
import os
import sys
import unittest
import math

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.engineering_data import DataStatus
from WaxMold.feed_network import (
    FeedCrossSection, FeedNetwork, FeedNode, FeedSegment,
)
from WaxMold.wax_rheology import (
    RheologyPoint, WaxRheologyModel, RheologyModelType,
)
from WaxMold.feed_network_flow import solve_feed_network_flow


def circle(diameter_mm):
    return FeedCrossSection("circular", {
        "diameter": Quantity(diameter_mm, "mm")})


def rheology(viscosity=1.0):
    return WaxRheologyModel(
        "Measured Newtonian wax", "wax-test",
        RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE,
        [
            RheologyPoint(Quantity(40, "degC"), Quantity(viscosity, "Pa.s"),
                          "Test rheometer data", DataStatus.MEASURED),
            RheologyPoint(Quantity(80, "degC"), Quantity(viscosity, "Pa.s"),
                          "Test rheometer data", DataStatus.MEASURED),
        ],
    )


def surface_rheology():
    points = []
    for temp, low, high in ((40, 2.0, 0.5), (80, 1.5, 0.4)):
        points.append(RheologyPoint(
            Quantity(temp, "degC"), Quantity(low, "Pa.s"),
            "Measured shear sweep", DataStatus.MEASURED,
            Quantity(10, "1/s")))
        points.append(RheologyPoint(
            Quantity(temp, "degC"), Quantity(high, "Pa.s"),
            "Measured shear sweep", DataStatus.MEASURED,
            Quantity(10000, "1/s")))
    return WaxRheologyModel("Measured shear surface", "wax-test",
        RheologyModelType.APPARENT_VISCOSITY_SURFACE, points)


def branch_network():
    nodes = [
        FeedNode("Inlet", (0, 0, 0), node_id="A", role="inlet"),
        FeedNode("Junction", (0, 0, 100), node_id="B"),
        FeedNode("Gate 1", (-50, 0, 100), node_id="C", role="outlet"),
        FeedNode("Gate 2", (50, 0, 100), node_id="D", role="outlet"),
    ]
    segments = [
        FeedSegment("Sprue", "sprue", "A", "B",
                    [(0, 0, 0), (0, 0, 100)], [circle(10)]),
        FeedSegment("Runner 1", "runner", "B", "C",
                    [(0, 0, 100), (-50, 0, 100)], [circle(6)]),
        FeedSegment("Runner 2", "runner", "B", "D",
                    [(0, 0, 100), (50, 0, 100)], [circle(6)]),
    ]
    return FeedNetwork("Symmetric branch", nodes, segments)


class FeedNetworkFlowTests(unittest.TestCase):
    def test_symmetric_branch_conserves_flow_and_equalizes_branch_flow(self):
        network = branch_network()
        temperatures = {key: Quantity(60, "degC") for key in network.segments}
        result = solve_feed_network_flow(
            network, rheology(), temperatures, Quantity(900, "kg/m3"),
            {"A": Quantity(100, "kPa"), "C": Quantity(0, "kPa"),
             "D": Quantity(0, "kPa")},
        )
        trunk, left, right = [segment.segment_id
                              for segment in network.segments.values()]
        self.assertEqual(result.status, "screening_estimate")
        self.assertAlmostEqual(result.segment_flows_m3_s[trunk],
                               result.segment_flows_m3_s[left] +
                               result.segment_flows_m3_s[right], places=12)
        self.assertAlmostEqual(result.segment_flows_m3_s[left],
                               result.segment_flows_m3_s[right], places=12)
        self.assertAlmostEqual(result.node_pressures_Pa["C"], 0.0)
        self.assertAlmostEqual(result.node_pressures_Pa["D"], 0.0)
        self.assertAlmostEqual(result.continuity_residual_m3_s, 0.0, places=12)
        self.assertAlmostEqual(result.inlet_flow_m3_s, result.outlet_flow_m3_s)
        self.assertEqual(result.to_dict()["evidence"],
                         "one_dimensional_laminar_hydraulic_screening_not_3d_flow_prediction")

    def test_circular_segment_matches_hagen_poiseuille_exactly(self):
        a = FeedNode("A", (0, 0, 0), node_id="a")
        b = FeedNode("B", (0, 0, 100), node_id="b")
        segment = FeedSegment("Pipe", "sprue", "a", "b",
                              [(0, 0, 0), (0, 0, 100)], [circle(10)])
        network = FeedNetwork("Single pipe", [a, b], [segment])
        result = solve_feed_network_flow(
            network, rheology(0.5),
            {segment.segment_id: Quantity(60, "degC")},
            Quantity(900, "kg/m3"),
            {"a": Quantity(100, "kPa"), "b": Quantity(0, "Pa")},
        )
        diameter = 0.01
        expected_resistance = 128 * 0.5 * 0.1 / (math.pi * diameter**4)
        self.assertAlmostEqual(result.segment_resistances_Pa_s_m3[segment.segment_id],
                               expected_resistance, places=5)
        self.assertAlmostEqual(result.segment_flows_m3_s[segment.segment_id],
                               100000.0 / expected_resistance, places=14)

    def test_single_segment_without_internal_junction_is_supported(self):
        a = FeedNode("A", (0, 0, 0), node_id="a")
        b = FeedNode("B", (0, 0, 10), node_id="b")
        segment = FeedSegment("Pipe", "sprue", "a", "b",
                              [(0, 0, 0), (0, 0, 10)], [circle(5)])
        network = FeedNetwork("Two node pipe", [a, b], [segment])
        result = solve_feed_network_flow(
            network, rheology(), {segment.segment_id: Quantity(60, "degC")},
            Quantity(900, "kg/m3"),
            {"a": Quantity(10, "kPa"), "b": Quantity(0, "Pa")},
        )
        self.assertGreater(result.segment_flows_m3_s[segment.segment_id], 0)

    def test_reversed_pressure_gradient_reverses_signed_flow(self):
        network = branch_network()
        temperatures = {key: Quantity(60, "degC") for key in network.segments}
        result = solve_feed_network_flow(
            network, rheology(), temperatures, Quantity(900, "kg/m3"),
            {"A": Quantity(0, "Pa"), "C": Quantity(100, "kPa"),
             "D": Quantity(100, "kPa")},
        )
        self.assertLess(result.segment_flows_m3_s[next(iter(network.segments))], 0)
        self.assertGreater(result.inlet_flow_m3_s, 0)

    def test_temperature_curve_domain_is_enforced(self):
        network = branch_network()
        temperatures = {key: Quantity(100, "degC") for key in network.segments}
        with self.assertRaisesRegex(ValueError, "outside supplied"):
            solve_feed_network_flow(network, rheology(), temperatures,
                Quantity(900, "kg/m3"),
                {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa"),
                 "D": Quantity(0, "Pa")})

    def test_non_newtonian_surface_is_explicitly_unsupported(self):
        model = WaxRheologyModel(
            "Surface", "wax", "apparent_viscosity_surface",
            [
                RheologyPoint(Quantity(40, "degC"), Quantity(2, "Pa.s"),
                    "Lab", DataStatus.MEASURED, Quantity(1, "1/s")),
                RheologyPoint(Quantity(40, "degC"), Quantity(1, "Pa.s"),
                    "Lab", DataStatus.MEASURED, Quantity(10, "1/s")),
                RheologyPoint(Quantity(80, "degC"), Quantity(1, "Pa.s"),
                    "Lab", DataStatus.MEASURED, Quantity(1, "1/s")),
                RheologyPoint(Quantity(80, "degC"), Quantity(0.5, "Pa.s"),
                    "Lab", DataStatus.MEASURED, Quantity(10, "1/s")),
            ])
        network = branch_network()
        with self.assertRaises(NotImplementedError):
            solve_feed_network_flow(network, model,
                {key: Quantity(60, "degC") for key in network.segments},
                Quantity(900, "kg/m3"),
                {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa"),
                 "D": Quantity(0, "Pa")})


    def test_apparent_viscosity_surface_is_coupled_to_segment_shear_rate(self):
        network = branch_network()
        result = solve_feed_network_flow(
            network, surface_rheology(),
            {key: Quantity(60, "degC") for key in network.segments},
            Quantity(900, "kg/m3"),
            {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa"),
             "D": Quantity(0, "Pa")},
        )
        self.assertEqual(result.status, "screening_estimate")
        self.assertGreater(result.iterations, 1)
        self.assertGreater(result.inlet_flow_m3_s, 0.0)
        self.assertAlmostEqual(result.inlet_flow_m3_s,
                               result.outlet_flow_m3_s, places=12)
        self.assertTrue(any("fixed-point" in item for item in result.warnings))

    def test_apparent_viscosity_surface_rejects_shear_outside_measured_domain(self):
        network = branch_network()
        with self.assertRaisesRegex(ValueError, "outside supplied data"):
            solve_feed_network_flow(
                network, surface_rheology(),
                {key: Quantity(60, "degC") for key in network.segments},
                Quantity(900, "kg/m3"),
                {"A": Quantity(1, "Pa"), "C": Quantity(0, "Pa"),
                 "D": Quantity(0, "Pa")},
            )

    def test_apparent_viscosity_surface_rejects_nonconvergent_iteration(self):
        network = branch_network()
        with self.assertRaisesRegex(RuntimeError, "did not converge"):
            solve_feed_network_flow(
                network, surface_rheology(),
                {key: Quantity(60, "degC") for key in network.segments},
                Quantity(900, "kg/m3"),
                {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa"),
                 "D": Quantity(0, "Pa")},
                maximum_rheology_iterations=1,
                rheology_tolerance=1e-14,
            )

    def test_invalid_boundaries_density_and_temperature_coverage_rejected(self):
        network = branch_network()
        temperatures = {key: Quantity(60, "degC") for key in network.segments}
        with self.assertRaises(ValueError):
            solve_feed_network_flow(network, rheology(), temperatures,
                Quantity(900, "Pa"),
                {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa")})
        with self.assertRaises(ValueError):
            solve_feed_network_flow(network, rheology(), temperatures,
                Quantity(900, "kg/m3"), {"A": Quantity(100, "kPa")})
        with self.assertRaises(ValueError):
            solve_feed_network_flow(network, rheology(), {},
                Quantity(900, "kg/m3"),
                {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa")})

    def test_disconnected_network_is_rejected(self):
        network = branch_network()
        network.add_node(FeedNode("Isolated", (200, 0, 0), node_id="isolated"))
        temperatures = {key: Quantity(60, "degC") for key in network.segments}
        with self.assertRaisesRegex(ValueError, "one connected"):
            solve_feed_network_flow(network, rheology(), temperatures,
                Quantity(900, "kg/m3"),
                {"A": Quantity(100, "kPa"), "C": Quantity(0, "Pa")})

    def test_high_reynolds_number_is_not_reported_as_valid_laminar_flow(self):
        network = branch_network()
        temperatures = {key: Quantity(60, "degC") for key in network.segments}
        result = solve_feed_network_flow(
            network, rheology(1e-5), temperatures, Quantity(1000, "kg/m3"),
            {"A": Quantity(100, "MPa"), "C": Quantity(0, "Pa"),
             "D": Quantity(0, "Pa")},
        )
        self.assertEqual(result.status, "outside_laminar_validity")
        self.assertTrue(any("Reynolds number" in item for item in result.warnings))


if __name__ == "__main__":
    unittest.main()
