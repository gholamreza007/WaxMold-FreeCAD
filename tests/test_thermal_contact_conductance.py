"""Tests for traceable temperature-dependent contact conductance."""
import os
import sys
import unittest

ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0,ROOT)

from WaxMold.units import Quantity
from WaxMold.engineering_data import DataStatus
from WaxMold.thermal_contact_conductance import (
    ContactConductancePoint, ThermalContactConductanceModel)


class ThermalContactConductanceTests(unittest.TestCase):
    def make_model(self):
        points=[
            ContactConductancePoint(Quantity(300,"K"),Quantity(100,"W/(m2.K)"),
                                    "synthetic verification data",DataStatus.MEASURED),
            ContactConductancePoint(Quantity(500,"K"),Quantity(500,"W/(m2.K)"),
                                    "synthetic verification data",DataStatus.MEASURED),
        ]
        return ThermalContactConductanceModel("contact-01","Verification contact",points)

    def test_json_round_trip_preserves_provenance_and_values(self):
        model=self.make_model()
        clone=ThermalContactConductanceModel.from_json(model.to_json())
        self.assertEqual(clone.to_dict(),model.to_dict())
        self.assertEqual(clone.conductance_at(Quantity(400,"K")),model.conductance_at(Quantity(400,"K")))

    def test_schema_version_is_checked(self):
        model=self.make_model().to_dict()
        model["schema_version"]=999
        with self.assertRaises(ValueError):
            ThermalContactConductanceModel.from_dict(model)

    def test_interpolates_temperature_dependent_conductance(self):
        model=self.make_model()
        self.assertAlmostEqual(model.conductance_at(Quantity(400,"K")).base_value,300.0)
        self.assertEqual(model.provenance_summary()["statuses"],["measured"])

    def test_rejects_extrapolation(self):
        model=self.make_model()
        with self.assertRaises(ValueError):
            model.conductance_at(Quantity(250,"K"))
        with self.assertRaises(ValueError):
            model.conductance_at(Quantity(600,"K"))

    def test_rejects_invalid_units_and_nonpositive_values(self):
        with self.assertRaises(ValueError):
            ContactConductancePoint(Quantity(300,"K"),Quantity(1,"bar"),"source",DataStatus.MEASURED)
        with self.assertRaises(ValueError):
            ContactConductancePoint(Quantity(300,"K"),Quantity(0,"W/(m2.K)"),"source",DataStatus.MEASURED)
        with self.assertRaises(ValueError):
            ContactConductancePoint(Quantity(300,"K"),Quantity(1,"W/(m2.K)"),"",DataStatus.MEASURED)

    def test_rejects_duplicate_temperature_points(self):
        p=ContactConductancePoint(Quantity(300,"K"),Quantity(100,"W/(m2.K)"),
                                  "source",DataStatus.MEASURED)
        with self.assertRaises(ValueError):
            ThermalContactConductanceModel("id","name",[p,p])


if __name__=="__main__":
    unittest.main()
