"""Tests for element-level tetrahedral defect localization."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.mesh_defect_localization import localize_tetrahedral_defects


class MeshDefectLocalizationTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {
            1: (0, 0, 0), 2: (1, 0, 0),
            3: (0, 1, 0), 4: (0, 0, 1),
            5: (0, 0, -1),
        }

    def test_clean_element_has_no_defects(self):
        report = localize_tetrahedral_defects(
            self.nodes, [101], [(1, 2, 3, 4)], [0.8], minimum_sicn=0.1
        )
        self.assertTrue(report.passed)
        self.assertEqual(report.defective_element_count, 0)

    def test_inverted_element_is_mapped_to_tag_and_location(self):
        report = localize_tetrahedral_defects(
            self.nodes, [902], [(1, 3, 2, 4)], [0.8], minimum_sicn=0.1
        )
        defect = report.defects[0]
        self.assertEqual(defect.element_tag, 902)
        self.assertIn("inverted_orientation", defect.reasons)
        self.assertEqual(defect.centroid, (0.25, 0.25, 0.25))
        self.assertEqual(defect.bounds_max, (1.0, 1.0, 1.0))

    def test_multiple_reasons_are_preserved(self):
        report = localize_tetrahedral_defects(
            self.nodes, [7], [(1, 2, 3, 5)], [0.01],
            minimum_sicn=0.1, maximum_aspect_ratio=1.1
        )
        reasons = report.defects[0].reasons
        self.assertIn("gmsh_sicn_below_threshold", reasons)
        self.assertIn("aspect_ratio_exceeded", reasons)

    def test_quadratic_tetra_uses_corner_geometry(self):
        nodes = dict(self.nodes)
        nodes.update({6:(.5,0,0), 7:(.5,.5,0), 8:(0,.5,0),
                      9:(0,0,.5), 10:(.5,0,.5), 11:(0,.5,.5)})
        report = localize_tetrahedral_defects(
            nodes, [11], [(1,2,3,4,6,7,8,9,10,11)], [0.8],
            minimum_sicn=0.1
        )
        self.assertTrue(report.passed)

    def test_invalid_array_lengths_rejected(self):
        with self.assertRaises(ValueError):
            localize_tetrahedral_defects(self.nodes, [1], [(1,2,3,4)], [],
                                         minimum_sicn=0.1)


if __name__ == "__main__":
    unittest.main()
