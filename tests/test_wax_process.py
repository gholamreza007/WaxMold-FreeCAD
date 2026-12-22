"""Tests for traceable wax-injection process recipes."""
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.engineering_data import DataStatus
from WaxMold.wax_process import (
    ProcessParameter, QuantityRange, WaxProcessRecipe, WaxProcessStage,
)


def parameter(name, value, unit, operating_range=None):
    return ProcessParameter(name, Quantity(value, unit),
                            "User-supplied machine trial record",
                            DataStatus.MEASURED,
                            operating_range=operating_range)


def complete_settings():
    return {
        "wax_temperature": parameter("wax_temperature", 70, "degC"),
        "mold_temperature": parameter("mold_temperature", 25, "degC"),
        "injection_pressure": parameter("injection_pressure", 5, "bar"),
        "fill_time": parameter("fill_time", 2, "s"),
        "holding_pressure": parameter("holding_pressure", 3, "bar"),
        "holding_time": parameter("holding_time", 4, "s"),
        "cooling_time": parameter("cooling_time", 30, "s"),
    }


class WaxProcessRecipeTests(unittest.TestCase):
    def test_complete_recipe_and_serialization(self):
        recipe = WaxProcessRecipe("Trial recipe", "wax-id",
                                  settings=complete_settings(),
                                  mold_material_id="mold-id",
                                  machine_id="press-01")
        self.assertTrue(recipe.is_complete)
        clone = WaxProcessRecipe.from_json(recipe.to_json())
        self.assertEqual(clone.recipe_id, recipe.recipe_id)
        self.assertEqual(clone.settings["wax_temperature"].value.to("degC").value, 70)
        self.assertEqual(clone.stages[1], WaxProcessStage.FILL)

    def test_incomplete_recipe_is_retained_but_reports_missing_fields(self):
        recipe = WaxProcessRecipe("Draft", "wax-id")
        self.assertFalse(recipe.is_complete)
        self.assertEqual(set(recipe.missing_required_settings), {
            "wax_temperature", "mold_temperature", "injection_pressure",
            "fill_time", "holding_pressure", "holding_time", "cooling_time",
        })

    def test_wrong_dimensions_and_invalid_positive_values_are_rejected(self):
        settings = complete_settings()
        settings["injection_pressure"] = parameter("injection_pressure", 4, "s")
        with self.assertRaises(ValueError):
            WaxProcessRecipe("Bad", "wax-id", settings=settings)
        settings = complete_settings()
        settings["injection_pressure"] = parameter("injection_pressure", 0, "bar")
        with self.assertRaises(ValueError):
            WaxProcessRecipe("Bad", "wax-id", settings=settings)

    def test_operating_range_and_uncertainty_are_validated(self):
        with self.assertRaises(ValueError):
            parameter("wax_temperature", 90, "degC",
                      QuantityRange(Quantity(50, "degC"), Quantity(80, "degC")))
        with self.assertRaises(ValueError):
            ProcessParameter("pressure", Quantity(5, "bar"),
                             "Trial", DataStatus.MEASURED,
                             uncertainty=Quantity(1, "s"))

    def test_material_link_validation(self):
        recipe = WaxProcessRecipe("Linked", "wax-id", mold_material_id="mold-id")
        self.assertTrue(recipe.validate_material_links({"wax-id", "mold-id"}))
        with self.assertRaises(ValueError):
            recipe.validate_material_links({"wax-id"})

    def test_optimistic_revision_update(self):
        recipe = WaxProcessRecipe("Draft", "wax-id")
        changed = recipe.update(settings=complete_settings(), expected_revision=1)
        self.assertEqual(changed.revision, 2)
        self.assertTrue(changed.is_complete)
        with self.assertRaises(ValueError):
            changed.update(expected_revision=1, name="Stale edit")

    def test_unknown_settings_and_duplicate_stages_are_rejected(self):
        bad = {"magic": parameter("magic", 1, "1")}
        with self.assertRaises(ValueError):
            WaxProcessRecipe("Bad", "wax-id", settings=bad)
        with self.assertRaises(ValueError):
            WaxProcessRecipe("Bad", "wax-id",
                             stages=[WaxProcessStage.FILL, WaxProcessStage.FILL])

    def test_schema_version_is_checked(self):
        with self.assertRaises(ValueError):
            WaxProcessRecipe.from_dict({"schema_version": 99})


if __name__ == "__main__":
    unittest.main()
