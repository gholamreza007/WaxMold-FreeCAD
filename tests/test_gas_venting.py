"""Tests for isothermal compressible laminar vent-network screening."""
import math
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.gas_venting import (
    VentDuct, VentPath, solve_isothermal_vent_network,
)


def duct(length_mm, diameter_mm):
    return VentDuct(Quantity(length_mm, "mm"),
                    Quantity(diameter_mm, "mm"))


def solve(paths, q=1e-5, **options):
    settings = {
        "gas_dynamic_viscosity": Quantity(1.8e-5, "Pa.s"),
        "gas_temperature": Quantity(293.15, "K"),
        "gas_specific_gas_constant": 287.05,
        "outlet_absolute_pressure": Quantity(101325, "Pa"),
    }
    settings.update(options)
    return solve_isothermal_vent_network(
        paths, Quantity(q, "m3/s"), **settings)


class GasVentingTests(unittest.TestCase):
    def test_single_path_matches_compressible_poiseuille_relation(self):
        path = VentPath("main", (duct(100, 2),))
        result = solve([path])
        k = path.resistance_factor(Quantity(1.8e-5, "Pa.s"))
        p_out = 101325.0
        q = 1e-5
        expected = (k * q + math.sqrt((k * q) ** 2 + 4 * p_out ** 2)) / 2
        self.assertAlmostEqual(result.inlet_absolute_pressure_Pa, expected,
                               delta=0.01)
        self.assertAlmostEqual(result.inlet_gauge_pressure_Pa,
                               expected - p_out, delta=0.01)
        self.assertAlmostEqual(result.path_volume_flows_m3_s["main"], q,
                               delta=1e-12)

    def test_low_pressure_drop_limit_matches_incompressible_hagen_poiseuille(self):
        diameter = 2e-3
        length = 0.1
        viscosity = 1.8e-5
        q_target = 1e-9
        path = VentPath("limit", (duct(length * 1000, diameter * 1000),))
        result = solve([path], q=q_target)
        delta_p = result.inlet_absolute_pressure_Pa - 101325.0
        hagen_flow = (math.pi * diameter ** 4 * delta_p /
                      (128.0 * viscosity * length))
        self.assertAlmostEqual(hagen_flow, q_target, delta=1e-12)
        self.assertLess(delta_p, 1.0)

    def test_parallel_paths_split_flow_by_hydraulic_resistance(self):
        narrow = VentPath("narrow", (duct(100, 1),))
        wide = VentPath("wide", (duct(100, 2),))
        result = solve([narrow, wide])
        q1 = result.path_volume_flows_m3_s["narrow"]
        q2 = result.path_volume_flows_m3_s["wide"]
        self.assertAlmostEqual(q2 / q1, 16.0, delta=1e-8)
        self.assertAlmostEqual(q1 + q2, 1e-5, delta=1e-12)

    def test_series_duct_resistance_is_additive(self):
        path = VentPath("series", (duct(50, 2), duct(50, 2)))
        single = VentPath("single", (duct(100, 2),))
        result_series = solve([path])
        result_single = solve([single])
        self.assertAlmostEqual(result_series.inlet_absolute_pressure_Pa,
                               result_single.inlet_absolute_pressure_Pa,
                               delta=1e-6)

    def test_zero_flow_returns_outlet_pressure(self):
        result = solve([VentPath("main", (duct(100, 2),))], q=0)
        self.assertEqual(result.inlet_absolute_pressure_Pa, 101325)
        self.assertEqual(result.inlet_gauge_pressure_Pa, 0)
        self.assertEqual(result.path_volume_flows_m3_s["main"], 0)

    def test_temperature_and_gas_constant_are_validated_and_recorded(self):
        result = solve([VentPath("main", (duct(100, 2),))])
        payload = result.to_dict()
        self.assertEqual(payload["gas_temperature_K"], 293.15)
        self.assertEqual(payload["gas_specific_gas_constant_J_kg_K"], 287.05)
        self.assertEqual(payload["evidence"],
                         "isothermal_ideal_gas_laminar_circular_vent_network_screening")
        with self.assertRaisesRegex(ValueError, "specific gas constant"):
            solve([VentPath("main", (duct(100, 2),))],
                  gas_specific_gas_constant=0)

    def test_invalid_ducts_paths_and_pressure_rejected(self):
        with self.assertRaisesRegex(ValueError, "positive"):
            duct(0, 2)
        with self.assertRaisesRegex(ValueError, "one or more"):
            VentPath("empty", ())
        path = VentPath("main", (duct(100, 2),))
        with self.assertRaisesRegex(ValueError, "positive absolute"):
            solve_isothermal_vent_network(
                [path], Quantity(1e-5, "m3/s"), Quantity(1.8e-5, "Pa.s"),
                Quantity(293.15, "K"), 287.05, Quantity(0, "Pa"))
        with self.assertRaisesRegex(ValueError, "unique"):
            solve([path, path])

    def test_gas_laminar_validity_gate_and_reynolds_diagnostics(self):
        path = VentPath("main", (duct(100, 2),))
        result = solve([path], q=1e-5)
        self.assertGreater(result.path_reynolds_numbers["main"][0], 0.0)
        self.assertLess(result.path_reynolds_numbers["main"][0], 2000.0)
        with self.assertRaisesRegex(ValueError, "Reynolds number >= 2000"):
            solve([path], q=1e-2)

    def test_invalid_flow_and_nonconvergence_rejected(self):
        path = VentPath("main", (duct(100, 2),))
        with self.assertRaisesRegex(ValueError, "nonnegative"):
            solve([path], q=-1e-5)
        with self.assertRaisesRegex(RuntimeError, "did not converge"):
            solve([path], pressure_tolerance_Pa=1e-30,
                  maximum_iterations=1)

    def test_result_serializes_without_nonfinite_values(self):
        import json
        result = solve([
            VentPath("a", (duct(100, 2),)),
            VentPath("b", (duct(200, 3),)),
        ])
        json.dumps(result.to_dict(), allow_nan=False)


if __name__ == "__main__":
    unittest.main()
