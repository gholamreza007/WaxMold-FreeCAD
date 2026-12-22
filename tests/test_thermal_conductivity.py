"""Tests for traceable thermal conductivity models."""
import os, sys, unittest
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from WaxMold.units import Quantity
from WaxMold.engineering_data import DataStatus
from WaxMold.thermal_conductivity import ConductivityPoint, ThermalConductivityModel

def point(t, k):
    return ConductivityPoint(Quantity(t, "degC"), Quantity(k, "W/(m.K)"), "laser flash measurement", DataStatus.MEASURED)

class ThermalConductivityTests(unittest.TestCase):
    def model(self):
        return ThermalConductivityModel("Test alloy", "alloy-1", [point(20, 15), point(100, 18), point(500, 25)])

    def test_linear_interpolation_and_units(self):
        self.assertAlmostEqual(self.model().conductivity_at(Quantity(60, "degC")).value, 16.5)

    def test_rejects_extrapolation_and_wrong_dimension(self):
        model = self.model()
        with self.assertRaises(ValueError): model.conductivity_at(Quantity(600, "degC"))
        with self.assertRaises(TypeError): model.conductivity_at(Quantity(2, "bar"))

    def test_rejects_nonpositive_and_wrong_dimension_data(self):
        with self.assertRaises(ValueError): point(20, 0)
        with self.assertRaises(ValueError): ConductivityPoint(Quantity(20, "degC"), Quantity(1, "W"), "source", DataStatus.MEASURED)

    def test_rejects_duplicate_coordinates_and_invalid_revision(self):
        with self.assertRaises(ValueError): ThermalConductivityModel("x", "m", [point(20, 1), point(20, 2)])
        with self.assertRaises(ValueError): ThermalConductivityModel("x", "m", [point(20, 1), point(30, 2)], revision=0)

    def test_provenance_round_trip(self):
        model = self.model()
        clone = ThermalConductivityModel.from_json(model.to_json())
        self.assertEqual(clone.to_dict(), model.to_dict())
        self.assertEqual(clone.provenance_summary()["extrapolation"], "disabled")

if __name__ == "__main__": unittest.main()