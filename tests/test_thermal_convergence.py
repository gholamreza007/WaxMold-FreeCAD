"""Tests for thermal spatial/temporal refinement assessment."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.thermal_convergence import assess_thermal_convergence


class ThermalConvergenceTests(unittest.TestCase):
    def test_second_order_refinement_extrapolates_known_limit(self):
        report = assess_thermal_convergence(
            14.0, 11.0, 10.25, 2.0, "peak_temperature", "K", "spatial")
        self.assertAlmostEqual(report.observed_order, 2.0)
        self.assertAlmostEqual(report.extrapolated_value, 10.0)
        self.assertAlmostEqual(report.absolute_gci, 0.3125)
        self.assertEqual(report.status, "asymptotic_monotonic_refinement_observed")
        self.assertIn("not_physical_validation", report.to_dict()["evidence_level"])

    def test_temporal_refinement_is_reported_separately(self):
        report = assess_thermal_convergence(8.0, 7.0, 6.75, 2.0,
                                            "integrated_energy", "J", "temporal")
        self.assertEqual(report.refinement_axis, "temporal")
        self.assertAlmostEqual(report.observed_order, 2.0)

    def test_oscillatory_refinement_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "oscillatory"):
            assess_thermal_convergence(10.0, 11.0, 10.5, 2.0, "q", "K")

    def test_nonfinite_values_and_invalid_ratio_are_rejected(self):
        with self.assertRaises(ValueError):
            assess_thermal_convergence(1.0, float("nan"), 0.5, 2.0, "q", "K")
        with self.assertRaises(ValueError):
            assess_thermal_convergence(4.0, 2.0, 1.0, 1.0, "q", "K")

    def test_zero_fine_value_reports_absolute_gci_without_percentage(self):
        report = assess_thermal_convergence(4.0, 1.0, 0.0, 2.0, "net_flux", "W")
        self.assertIsNone(report.relative_gci_percent)
        self.assertGreater(report.absolute_gci, 0.0)

    def test_invalid_axis_and_metadata_are_rejected(self):
        with self.assertRaises(ValueError):
            assess_thermal_convergence(4.0, 2.0, 1.0, 2.0, "q", "K", "combined")
        with self.assertRaises(ValueError):
            assess_thermal_convergence(4.0, 2.0, 1.0, 2.0, "", "K")


if __name__ == "__main__":
    unittest.main()
