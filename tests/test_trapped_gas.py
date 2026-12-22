"""Tests for sealed trapped-gas compression screening."""
import json
import math
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.trapped_gas import (
    TrappedGasInitialState, evaluate_trapped_gas_compression,
)


def state(exponent=1.0):
    return TrappedGasInitialState(
        "GC-test", Quantity(101325, "Pa"), Quantity(1e-4, "m3"),
        Quantity(293.15, "K"), 287.05, exponent,
        source="Measured initial cavity pressure and geometry",
        provenance="measured")


class TrappedGasTests(unittest.TestCase):
    def test_isothermal_half_volume_doubles_absolute_pressure(self):
        initial = state()
        result = evaluate_trapped_gas_compression(
            initial, Quantity(0.5e-4, "m3"))
        self.assertAlmostEqual(result.current_absolute_pressure_Pa,
                               202650, delta=1e-9)
        self.assertAlmostEqual(result.gauge_pressure_rise_Pa,
                               101325, delta=1e-9)
        self.assertAlmostEqual(result.gas_mass_kg, initial.initial_mass_kg)
        self.assertAlmostEqual(result.compression_work_J,
                               101325 * 1e-4 * math.log(2), delta=1e-12)

    def test_polytropic_exponent_changes_pressure_and_work(self):
        initial = state(1.4)
        result = evaluate_trapped_gas_compression(
            initial, Quantity(0.5e-4, "m3"))
        self.assertAlmostEqual(result.current_absolute_pressure_Pa,
                               101325 * 2 ** 1.4, delta=1e-8)
        expected_work = (
            101325 * 1e-4 * (2 ** 0.4 - 1) / 0.4)
        self.assertAlmostEqual(result.compression_work_J,
                               expected_work, delta=1e-12)

    def test_no_compression_returns_initial_pressure_and_zero_work(self):
        result = evaluate_trapped_gas_compression(
            state(), Quantity(1e-4, "m3"))
        self.assertEqual(result.current_absolute_pressure_Pa, 101325)
        self.assertEqual(result.compression_work_J, 0.0)
        self.assertEqual(result.compression_ratio, 1.0)

    def test_expansion_is_rejected_for_sealed_fixed_mass_state(self):
        with self.assertRaisesRegex(ValueError, "cannot exceed"):
            evaluate_trapped_gas_compression(
                state(), Quantity(1.1e-4, "m3"))

    def test_zero_volume_and_invalid_dimensions_rejected(self):
        with self.assertRaisesRegex(ValueError, "positive"):
            evaluate_trapped_gas_compression(
                state(), Quantity(0, "m3"))
        with self.assertRaisesRegex(TypeError, "volume Quantity"):
            evaluate_trapped_gas_compression(state(), Quantity(1, "Pa"))

    def test_initial_state_requires_absolute_pressure_and_provenance(self):
        with self.assertRaisesRegex(ValueError, "absolute pressure"):
            TrappedGasInitialState(
                "GC", Quantity(0, "Pa"), Quantity(1e-4, "m3"),
                Quantity(293.15, "K"), 287.05, source="test")
        with self.assertRaisesRegex(ValueError, "source"):
            TrappedGasInitialState(
                "GC", Quantity(101325, "Pa"), Quantity(1e-4, "m3"),
                Quantity(293.15, "K"), 287.05, source="")

    def test_result_serializes_with_provenance(self):
        result = evaluate_trapped_gas_compression(
            state(), Quantity(0.75e-4, "m3"))
        payload = result.to_dict()
        self.assertEqual(
            payload["evidence"],
            "sealed_gas_polytropic_compression_screening_not_coupled_transient_solution")
        self.assertEqual(payload["provenance"]["initial_state"]["source"],
                         "Measured initial cavity pressure and geometry")
        json.dumps(payload, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
