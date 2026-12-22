"""Pure contract checks for the FreeCAD mesh defect visualization adapter."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.freecad_mesh_defects import (
    create_mesh_defect_visualization,
    create_mesh_diagnostic_source,
)


class MeshDefectAdapterContractTests(unittest.TestCase):
    def test_diagnostic_source_requires_document_and_source(self):
        with self.assertRaises(ValueError):
            create_mesh_diagnostic_source(None, None, object())

    def test_requires_document_and_source(self):
        with self.assertRaises(ValueError):
            create_mesh_defect_visualization(None, None, {"defects": []}, {}, {})

    def test_requires_report_shape(self):
        with self.assertRaises(TypeError):
            create_mesh_defect_visualization(object(), object(), [], {}, {})

    def test_requires_explicit_coordinate_unit(self):
        with self.assertRaises(ValueError):
            create_mesh_defect_visualization(object(), object(), {"defects": []},
                                             {}, {}, coordinate_unit="")


if __name__ == "__main__":
    unittest.main()
