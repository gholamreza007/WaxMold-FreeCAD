"""Tests for the provenance-aware material library."""
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.engineering_data import DataStatus, MaterialProperty, MaterialRecord
from WaxMold.material_library import MaterialCategory, MaterialLibrary


def sample_record(name="Test wax", category="wax", grade="W-1"):
    prop = MaterialProperty(
        "density", Quantity(0.95, "g/cm3"),
        "User-supplied supplier datasheet rev A", DataStatus.SUPPLIER,
        material_grade=grade,
    )
    return MaterialRecord(name, category, {prop.name: prop}, grade=grade)


class MaterialLibraryTests(unittest.TestCase):
    def test_add_search_and_category_filter(self):
        library = MaterialLibrary()
        wax = library.add(sample_record(), tags=["injection"])
        library.add(sample_record("Alloy A", "alloy", "A-1"))
        self.assertEqual(library.search("test")[0].material_id, wax.material_id)
        self.assertEqual(len(library.search(category=MaterialCategory.ALLOY)), 1)
        self.assertEqual(len(library.search(status=DataStatus.SUPPLIER)), 2)
        self.assertEqual(len(library.search(tags=["injection"])), 1)

    def test_round_trip_preserves_identity_revision_and_provenance(self):
        library = MaterialLibrary()
        entry = library.add(sample_record(), tags=["validated-input"])
        restored = MaterialLibrary.from_json(library.to_json())
        clone = restored.get(entry.material_id)
        self.assertEqual(clone.revision, 1)
        self.assertEqual(clone.record.properties["density"].source,
                         "User-supplied supplier datasheet rev A")
        self.assertEqual(restored.library_id, library.library_id)

    def test_update_uses_optimistic_revision(self):
        library = MaterialLibrary()
        entry = library.add(sample_record())
        updated = library.update(entry.material_id,
                                 sample_record(name="Updated wax"),
                                 expected_revision=1)
        self.assertEqual(updated.revision, 2)
        with self.assertRaises(ValueError):
            library.update(entry.material_id, sample_record(),
                           expected_revision=1)

    def test_invalid_category_and_schema_are_rejected(self):
        with self.assertRaises(ValueError):
            library = MaterialLibrary()
            library.add(sample_record(category="made_up"))
        with self.assertRaises(ValueError):
            MaterialLibrary.from_dict({"schema_version": 999})

    def test_referenced_material_cannot_be_removed(self):
        library = MaterialLibrary()
        entry = library.add(sample_record())
        library.add_reference("wax-process-001", entry.material_id)
        with self.assertRaises(ValueError):
            library.remove(entry.material_id)
        library.remove_reference("wax-process-001", entry.material_id)
        library.remove(entry.material_id)
        self.assertEqual(library.entries, {})

    def test_duplicate_names_are_allowed_but_ids_are_unique(self):
        library = MaterialLibrary()
        first = library.add(sample_record())
        second = library.add(sample_record())
        self.assertNotEqual(first.material_id, second.material_id)
        self.assertEqual(len(library.search("Test wax")), 2)

    def test_broken_reference_import_is_rejected(self):
        with self.assertRaises(ValueError):
            MaterialLibrary(references={"missing": {"owner"}})


if __name__ == "__main__":
    unittest.main()
