"""Tests for traceable wax rheology data and bounded interpolation."""
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.engineering_data import DataStatus
from WaxMold.wax_rheology import (
    RheologyModelType, RheologyPoint, WaxRheologyModel,
)


def point(temp, viscosity, shear=None, source="Lab rheometer test"):
    return RheologyPoint(
        Quantity(temp, "degC"), Quantity(viscosity, "Pa.s"), source,
        DataStatus.MEASURED,
        shear_rate=Quantity(shear, "1/s") if shear is not None else None,
    )


class WaxRheologyTests(unittest.TestCase):
    def test_newtonian_temperature_curve_interpolation(self):
        model = WaxRheologyModel(
            "Newtonian reference", "wax-01",
            RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE,
            [point(50, 2.0), point(100, 1.0)])
        self.assertAlmostEqual(
            model.viscosity_at(Quantity(75, "degC")).to("Pa.s").value, 1.5)

    def test_newtonian_curve_rejects_extrapolation_and_shear_query(self):
        model = WaxRheologyModel(
            "Newtonian", "wax-01", "newtonian_temperature_curve",
            [point(50, 2), point(100, 1)])
        with self.assertRaises(ValueError):
            model.viscosity_at(Quantity(40, "degC"))
        with self.assertRaises(ValueError):
            model.viscosity_at(Quantity(75, "degC"), Quantity(10, "1/s"))

    def test_surface_interpolates_log_shear_and_linear_temperature(self):
        points = [
            point(50, 10, 1), point(50, 2, 100),
            point(100, 5, 1), point(100, 1, 100),
        ]
        model = WaxRheologyModel("Measured surface", "wax-01",
                                 "apparent_viscosity_surface", points)
        value = model.viscosity_at(Quantity(75, "degC"), Quantity(10, "1/s"))
        self.assertAlmostEqual(value.to("Pa.s").value, 4.5)

    def test_surface_rejects_extrapolation_and_incomplete_grid(self):
        model = WaxRheologyModel(
            "Surface", "wax-01", "apparent_viscosity_surface",
            [point(50, 10, 1), point(50, 2, 100),
             point(100, 5, 1), point(100, 1, 100)])
        with self.assertRaises(ValueError):
            model.viscosity_at(Quantity(75, "degC"), Quantity(0.1, "1/s"))
        with self.assertRaises(ValueError):
            WaxRheologyModel("Incomplete", "wax-01",
                             "apparent_viscosity_surface",
                             [point(50, 10, 1), point(50, 2, 100),
                              point(100, 5, 1)])

    def test_invalid_data_and_duplicate_coordinates_are_rejected(self):
        with self.assertRaises(ValueError):
            point(50, 0)
        with self.assertRaises(ValueError):
            RheologyPoint(Quantity(50, "degC"), Quantity(2, "Pa.s"),
                          "", DataStatus.MEASURED)
        with self.assertRaises(ValueError):
            WaxRheologyModel("Duplicate", "wax-01",
                             "newtonian_temperature_curve",
                             [point(50, 2), point(50, 1)])

    def test_provenance_and_json_round_trip(self):
        model = WaxRheologyModel(
            "Traceable wax data", "wax-01",
            "newtonian_temperature_curve",
            [point(50, 2), point(100, 1)],
            material_grade="Grade supplied by vendor",
            material_condition="As received")
        clone = WaxRheologyModel.from_json(model.to_json())
        self.assertEqual(clone.model_id, model.model_id)
        self.assertEqual(clone.points[0].status, DataStatus.MEASURED)
        self.assertEqual(clone.points[0].source, "Lab rheometer test")

    def test_schema_version_is_checked(self):
        with self.assertRaises(ValueError):
            WaxRheologyModel.from_dict({"schema_version": 999})


if __name__ == "__main__":
    unittest.main()
