import math
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.slider_contact_mesh import build_contact_springs_from_triangles


class ContactSurfaceMeshTests(unittest.TestCase):
    def build(self, vertices, triangles, **kwargs):
        options = dict(origin_world_mm=(0, 0, 0), axis_u=(1, 0, 0),
                       axis_v=(0, 1, 0), normal=(0, 0, 1),
                       plate_length_x_mm=10, plate_length_y_mm=10)
        options.update(kwargs)
        return build_contact_springs_from_triangles(vertices, triangles, **options)

    def test_two_triangles_recover_square_area_and_centroids(self):
        result = self.build([(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
                            [(0, 1, 2), (0, 2, 3)])
        self.assertEqual(result["triangle_count"], 2)
        self.assertAlmostEqual(result["total_contact_area_mm2"], 100.0)
        self.assertEqual(result["contact_positions_mm"],
                         [(20.0/3.0, 10.0/3.0), (10.0/3.0, 20.0/3.0)])
        self.assertEqual(result["contact_tributary_areas_mm2"], [50.0, 50.0])

    def test_true_three_dimensional_triangle_area_is_used(self):
        result = self.build([(0, 0, 0), (10, 0, 0), (0, 10, 10)],
                            [(0, 1, 2)], normal=(0, -1/math.sqrt(2), 1/math.sqrt(2)),
                            axis_v=(0, 1/math.sqrt(2), 1/math.sqrt(2)),
                            origin_world_mm=(0, 0, 0), plate_length_x_mm=10,
                            plate_length_y_mm=math.sqrt(200))
        self.assertAlmostEqual(result["total_contact_area_mm2"], 50.0*math.sqrt(2))

    def test_rotated_local_frame_projects_centroids(self):
        result = self.build([(0, 0, 0), (0, 10, 0), (-10, 10, 0), (-10, 0, 0)],
                            [(0, 1, 2), (0, 2, 3)],
                            origin_world_mm=(0, 0, 0), axis_u=(0, 1, 0),
                            axis_v=(-1, 0, 0), normal=(0, 0, 1))
        self.assertAlmostEqual(result["contact_positions_mm"][0][0], 20.0/3.0)
        self.assertAlmostEqual(result["contact_positions_mm"][0][1], 10.0/3.0)

    def test_rejects_nonplanar_contact_mesh(self):
        with self.assertRaises(ValueError):
            self.build([(1, 1, 0), (9, 1, 0), (5, 9, 0.2)], [(0, 1, 2)])

    def test_rejects_invalid_frame(self):
        with self.assertRaises(ValueError):
            self.build([(1, 1, 0), (9, 1, 0), (5, 9, 0)], [(0, 1, 2)],
                       axis_u=(2, 0, 0))

    def test_rejects_degenerate_and_invalid_triangles(self):
        vertices = [(1, 1, 0), (5, 5, 0), (9, 9, 0)]
        with self.assertRaises(ValueError):
            self.build(vertices, [(0, 1, 2)])
        with self.assertRaises(ValueError):
            self.build(vertices, [(0, 1, 8)])

    def test_rejects_triangle_centroid_outside_plate(self):
        with self.assertRaises(ValueError):
            self.build([(-5, 1, 0), (-2, 1, 0), (-3, 4, 0)], [(0, 1, 2)])


if __name__ == "__main__":
    unittest.main()