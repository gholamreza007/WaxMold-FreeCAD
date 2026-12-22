"""Tests for shared-manifold compressible gas vent networks."""
import math
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.gas_venting import VentDuct
from WaxMold.gas_vent_network import (
    GasVentNode, GasVentEdge, GasVentNetwork,
    solve_shared_gas_vent_network,
)


def duct(length_mm, diameter_mm):
    return VentDuct(Quantity(length_mm, "mm"),
                    Quantity(diameter_mm, "mm"))


def one_source_network():
    return GasVentNetwork(
        "Single vent", [GasVentNode("F"), GasVentNode("O")],
        [GasVentEdge("FO", "F", "O", duct(100, 2))], ["O"])


def shared_network():
    nodes = [GasVentNode(name) for name in ("F1", "F2", "M", "O")]
    edges = [
        GasVentEdge("F1M", "F1", "M", duct(100, 2)),
        GasVentEdge("F2M", "F2", "M", duct(100, 2)),
        GasVentEdge("MO", "M", "O", duct(50, 3)),
    ]
    return GasVentNetwork("Shared manifold", nodes, edges, ["O"])


def solve(network, sources, **options):
    settings = {
        "gas_dynamic_viscosity": Quantity(1.8e-5, "Pa.s"),
        "gas_temperature": Quantity(293.15, "K"),
        "gas_specific_gas_constant": 287.05,
        "outlet_absolute_pressure": Quantity(101325, "Pa"),
    }
    settings.update(options)
    return solve_shared_gas_vent_network(network, sources, **settings)


class SharedGasVentingTests(unittest.TestCase):
    def test_single_source_matches_analytic_duct_pressure(self):
        network = one_source_network()
        q = 1e-5
        result = solve(network, {"F": Quantity(q, "m3/s")})
        k = 256.0 * 1.8e-5 * 0.1 / (math.pi * 0.002 ** 4)
        p_out = 101325.0
        b = k * q
        expected = 0.5 * (b + math.hypot(b, 2 * p_out))
        self.assertAlmostEqual(result.node_absolute_pressures_Pa["F"],
                               expected, delta=0.01)
        self.assertAlmostEqual(result.outlet_mass_flow_kg_s,
                               result.source_mass_flows_kg_s["F"], delta=1e-12)
        self.assertAlmostEqual(result.mass_balance_residual_kg_s, 0.0,
                               delta=1e-12)

    def test_two_fronts_share_manifold_and_conserve_mass(self):
        network = shared_network()
        result = solve(network, {
            "F1": Quantity(1e-6, "m3/s"),
            "F2": Quantity(2e-6, "m3/s"),
        })
        self.assertGreater(result.node_absolute_pressures_Pa["F1"], 101325)
        self.assertGreater(result.node_absolute_pressures_Pa["F2"], 101325)
        self.assertGreater(result.node_absolute_pressures_Pa["M"], 101325)
        self.assertAlmostEqual(
            result.outlet_mass_flow_kg_s,
            sum(result.source_mass_flows_kg_s.values()), delta=1e-12)
        self.assertAlmostEqual(result.mass_balance_residual_kg_s, 0.0,
                               delta=1e-12)
        expected_outlet_volume = (
            sum(result.source_mass_flows_kg_s.values()) *
            287.05 * 293.15 / 101325.0)
        self.assertAlmostEqual(result.outlet_volume_flow_m3_s,
                               expected_outlet_volume, delta=1e-12)

    def test_network_schema_round_trip(self):
        network = shared_network()
        restored = GasVentNetwork.from_dict(network.to_dict())
        self.assertEqual(restored.network_id, network.network_id)
        self.assertEqual(set(restored.nodes), set(network.nodes))
        self.assertEqual(set(restored.edges), set(network.edges))
        with self.assertRaisesRegex(ValueError, "schema version"):
            GasVentNetwork.from_dict({"schema_version": 99})

    def test_network_reverses_edge_orientation_without_changing_physics(self):
        nodes = [GasVentNode("F"), GasVentNode("O")]
        forward = GasVentNetwork(
            "forward", nodes,
            [GasVentEdge("e", "F", "O", duct(100, 2))], ["O"])
        reverse = GasVentNetwork(
            "reverse", nodes,
            [GasVentEdge("e", "O", "F", duct(100, 2))], ["O"])
        a = solve(forward, {"F": Quantity(1e-5, "m3/s")})
        b = solve(reverse, {"F": Quantity(1e-5, "m3/s")})
        self.assertAlmostEqual(a.node_absolute_pressures_Pa["F"],
                               b.node_absolute_pressures_Pa["F"], delta=1e-6)

    def test_reynolds_diagnostics_and_laminar_gate(self):
        network = one_source_network()
        result = solve(network, {"F": Quantity(1e-5, "m3/s")})
        self.assertGreater(result.edge_reynolds_numbers["FO"], 0)
        with self.assertRaisesRegex(ValueError, "Reynolds number >= 2000"):
            solve(network, {"F": Quantity(1e-2, "m3/s")})

    def test_invalid_source_and_disconnected_network_rejected(self):
        with self.assertRaisesRegex(ValueError, "non-outlet"):
            solve(one_source_network(), {"O": Quantity(1e-5, "m3/s")})
        with self.assertRaisesRegex(ValueError, "connect to an outlet"):
            GasVentNetwork(
                "broken",
                [GasVentNode("F"), GasVentNode("O"), GasVentNode("X")],
                [GasVentEdge("FO", "F", "O", duct(100, 2))], ["O"])

    def test_invalid_properties_and_solver_controls_rejected(self):
        network = one_source_network()
        with self.assertRaisesRegex(ValueError, "positive"):
            solve(network, {"F": Quantity(1e-5, "m3/s")},
                  gas_specific_gas_constant=0)
        with self.assertRaisesRegex(ValueError, "Relaxation"):
            solve(network, {"F": Quantity(1e-5, "m3/s")}, relaxation=0)
        with self.assertRaisesRegex(ValueError, "Maximum iterations"):
            solve(network, {"F": Quantity(1e-5, "m3/s")}, maximum_iterations=0)

    def test_serialization_contains_reproducible_network_and_inputs(self):
        import json
        result = solve(shared_network(), {
            "F1": Quantity(1e-6, "m3/s"),
            "F2": Quantity(2e-6, "m3/s"),
        })
        payload = result.to_dict()
        self.assertEqual(payload["evidence"],
                         "shared_manifold_isothermal_ideal_gas_laminar_network_screening")
        self.assertEqual(payload["provenance"]["network"]["network_id"],
                         "Shared manifold")
        json.dumps(payload, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
