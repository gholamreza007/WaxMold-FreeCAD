"""Tests for traceable thermal enthalpy and phase-change models."""
import os, sys, unittest
MODULE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path: sys.path.insert(0, MODULE_DIR)
from WaxMold.units import Quantity
from WaxMold.engineering_data import DataStatus
from WaxMold.thermal_enthalpy import HeatCapacityPoint, PhaseChangeInterval, ThermalEnthalpyModel

def cp(t, value):
    return HeatCapacityPoint(Quantity(t, "degC"), Quantity(value, "J/(kg.K)"), "DSC measurement", DataStatus.MEASURED)

class ThermalEnthalpyTests(unittest.TestCase):
    def make_model(self, phase=True):
        interval = PhaseChangeInterval(Quantity(100, "degC"), Quantity(120, "degC"), Quantity(200000, "J/kg"), "DSC latent heat", DataStatus.MEASURED) if phase else None
        return ThermalEnthalpyModel("Test material", "mat-01", [cp(0, 1000), cp(100, 1200), cp(200, 1400)], Quantity(0, "degC"), interval)

    def test_linear_cp_integrates_exactly(self):
        model = self.make_model(False)
        self.assertAlmostEqual(model.enthalpy_at(Quantity(100, "degC")).value, 110000, places=6)
        self.assertAlmostEqual(model.enthalpy_at(Quantity(200, "degC")).value, 240000, places=6)

    def test_latent_heat_is_added_across_phase_interval(self):
        model = self.make_model(True)
        h_s = model.enthalpy_at(Quantity(100, "degC")).value
        h_l = model.enthalpy_at(Quantity(120, "degC")).value
        self.assertAlmostEqual(h_l - h_s, 200000 + 24000, places=6)
        self.assertGreater(model.apparent_specific_heat_at(Quantity(110, "degC")).value, 10000)

    def test_enthalpy_temperature_round_trip(self):
        model = self.make_model(True)
        for t in (0, 40, 100, 105, 110, 120, 160, 200):
            h = model.enthalpy_at(Quantity(t, "degC"))
            recovered = model.temperature_at_enthalpy(h)
            self.assertAlmostEqual(recovered.to("degC").value, t, places=6)

    def test_rejects_extrapolation_and_out_of_range_enthalpy(self):
        model = self.make_model()
        with self.assertRaises(ValueError): model.enthalpy_at(Quantity(-1, "degC"))
        with self.assertRaises(ValueError): model.temperature_at_enthalpy(Quantity(-1e9, "J/kg"))

    def test_invalid_properties_and_intervals(self):
        with self.assertRaises(ValueError): cp(10, 0)
        with self.assertRaises(ValueError): PhaseChangeInterval(Quantity(120, "degC"), Quantity(100, "degC"), Quantity(1, "J/kg"), "source", DataStatus.MEASURED)
        with self.assertRaises(ValueError): ThermalEnthalpyModel("bad", "m", [cp(0, 1), cp(0, 2)], Quantity(0, "degC"))

    def test_requires_reference_inside_data_range(self):
        with self.assertRaises(ValueError): ThermalEnthalpyModel("bad", "m", [cp(0, 1), cp(100, 2)], Quantity(150, "degC"))

    def test_provenance_json_round_trip(self):
        model = self.make_model()
        clone = ThermalEnthalpyModel.from_json(model.to_json())
        self.assertEqual(clone.to_dict(), model.to_dict())
        summary = clone.provenance_summary()
        self.assertEqual(summary["extrapolation"], "disabled")
        self.assertIn("DSC measurement", summary["sources"])

    def test_rejects_wrong_dimensions(self):
        model = self.make_model()
        with self.assertRaises(TypeError): model.enthalpy_at(Quantity(2, "kJ"))
        with self.assertRaises(TypeError): model.apparent_specific_heat_at(Quantity(1, "bar"))

if __name__ == "__main__": unittest.main()