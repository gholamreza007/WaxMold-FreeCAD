"""Pure-Python tests for WaxMold's shared engineering contracts."""
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity, convert
from WaxMold.engineering_data import (
    DataStatus, MaterialProperty, MaterialRecord, ValidityRange,
)
from WaxMold.project_model import ProjectDocument, ProjectObject
from WaxMold.engineering_results import (
    EngineeringResult, ResultLevel, ResultStatus,
)


class UnitTests(unittest.TestCase):
    def test_length_and_pressure_conversions(self):
        self.assertAlmostEqual(convert(25.4, "mm", "in"), 1.0)
        self.assertAlmostEqual(convert(1.0, "bar", "kPa"), 100.0)

    def test_temperature_offset_conversion(self):
        self.assertAlmostEqual(convert(0.0, "degC", "K"), 273.15)
        self.assertAlmostEqual(convert(273.15, "K", "degC"), 0.0)

    def test_quantity_arithmetic(self):
        total = Quantity(10, "mm") + Quantity(1, "cm")
        self.assertAlmostEqual(total.value, 20.0)
        self.assertAlmostEqual((total - Quantity(5, "mm")).value, 15.0)

    def test_casting_thermal_and_rheology_units(self):
        self.assertAlmostEqual(convert(1000.0, "1/s", "1/s"), 1000.0)
        self.assertAlmostEqual(convert(1.0, "L/min", "m3/s"), 1.0 / 60000.0)
        self.assertAlmostEqual(convert(1.0, "kW", "W"), 1000.0)
        self.assertAlmostEqual(convert(1.0, "g/cm3", "kg/m3"), 1000.0)

    def test_reject_incompatible_and_unknown_units(self):
        with self.assertRaises(ValueError):
            convert(1, "mm", "bar")
        with self.assertRaises(ValueError):
            Quantity(1, "furlong")
        with self.assertRaises(ValueError):
            Quantity(-1, "K")


class EngineeringDataTests(unittest.TestCase):
    def test_material_property_round_trip_and_range(self):
        prop = MaterialProperty(
            name="density", value=Quantity(7.9, "g/cm3"),
            source="Supplier datasheet, revision A",
            status=DataStatus.SUPPLIER, material_grade="Test alloy",
            valid_temperature=ValidityRange(
                Quantity(20, "degC"), Quantity(1000, "degC")),
            uncertainty=Quantity(0.05, "g/cm3"),
        )
        restored = MaterialProperty.from_dict(prop.to_dict())
        self.assertAlmostEqual(restored.value.to("kg/m3").value, 7900.0)
        self.assertTrue(restored.is_valid_at(Quantity(500, "degC")))
        self.assertFalse(restored.is_valid_at(Quantity(1200, "degC")))

    def test_material_record_round_trip(self):
        prop = MaterialProperty(
            "liquidus_temperature", Quantity(1450, "degC"),
            "Measured batch record", DataStatus.MEASURED,
        )
        record = MaterialRecord("Example alloy", "alloy",
                                properties={prop.name: prop}, grade="X")
        clone = MaterialRecord.from_dict(record.to_dict())
        self.assertEqual(clone.properties["liquidus_temperature"].source,
                         "Measured batch record")

    def test_missing_provenance_and_invalid_range_are_rejected(self):
        with self.assertRaises(ValueError):
            MaterialProperty("density", Quantity(1, "kg/m3"), "",
                             DataStatus.USER_ENTERED)
        with self.assertRaises(ValueError):
            ValidityRange(Quantity(100, "degC"), Quantity(50, "degC"))


class ResultTests(unittest.TestCase):
    def test_simulation_requires_convergence(self):
        with self.assertRaises(ValueError):
            EngineeringResult("fill", ResultLevel.SIMULATION,
                              ResultStatus.COMPLETE)
        result = EngineeringResult(
            "fill", ResultLevel.SIMULATION, ResultStatus.COMPLETE,
            convergence={"converged": True, "residual": 1e-8},
        )
        self.assertEqual(result.to_dict()["level"], "simulation")

    def test_validated_prediction_requires_evidence(self):
        with self.assertRaises(ValueError):
            EngineeringResult("porosity", ResultLevel.VALIDATED_PREDICTION,
                              ResultStatus.COMPLETE)
        result = EngineeringResult(
            "porosity", ResultLevel.VALIDATED_PREDICTION,
            ResultStatus.COMPLETE, evidence=["trial-report-001"],
        )
        self.assertEqual(result.to_dict()["evidence"], ["trial-report-001"])


class ProjectModelTests(unittest.TestCase):
    def test_project_round_trip_and_revision(self):
        project = ProjectDocument("Investment casting job")
        material = ProjectObject("material", {"grade": "example"})
        project.add_object(material)
        design = ProjectObject("mold_design", {"state": "draft"},
                               links=[material.object_id])
        project.add_object(design)
        self.assertEqual(project.revision, 3)
        restored = ProjectDocument.from_json(project.to_json())
        self.assertEqual(restored.name, project.name)
        self.assertTrue(restored.validate_links())
        self.assertEqual(restored.objects[design.object_id].links,
                         [material.object_id])

    def test_project_rejects_broken_links_and_referenced_deletion(self):
        project = ProjectDocument("Link integrity")
        with self.assertRaises(ValueError):
            project.add_object(ProjectObject("bad", {}, links=["missing"]))
        first = ProjectObject("material", {})
        project.add_object(first)
        second = ProjectObject("process", {}, links=[first.object_id])
        project.add_object(second)
        with self.assertRaises(ValueError):
            project.remove_object(first.object_id)

    def test_project_rejects_unsupported_schema(self):
        with self.assertRaises(ValueError):
            ProjectDocument.from_dict({"schema_version": 999})


if __name__ == "__main__":
    unittest.main()
