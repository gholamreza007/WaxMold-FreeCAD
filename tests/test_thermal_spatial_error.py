"""Tests for residual-based thermal spatial error screening."""
import os
import sys
import unittest
import math

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.thermal_spatial_error import estimate_thermal_spatial_error


class ThermalSpatialErrorTests(unittest.TestCase):
    def setUp(self):
        self.coordinates = {
            1:(0,0,0), 2:(1,0,0), 3:(0,1,0), 4:(0,0,1),
            5:(1,1,1),
        }
        self.cells = {10:(1,2,3,4), 20:(2,3,4,5)}
        self.temperatures = {n:300.0 + x + 2*y + 3*z
                             for n,(x,y,z) in self.coordinates.items()}
        self.k = {10:10.0,20:10.0}

    def test_affine_temperature_field_has_zero_internal_flux_jump(self):
        report = estimate_thermal_spatial_error(self.coordinates,self.cells,
            self.temperatures,self.k,"m",include_adiabatic_boundary_residual=False)
        self.assertAlmostEqual(report.total_estimator,0.0,places=10)
        self.assertEqual(report.marked_element_tags,())
        self.assertEqual(report.interior_face_count,1)

    def test_piecewise_flux_jump_marks_elements(self):
        temperatures = dict(self.temperatures)
        temperatures[5] += 10.0
        report = estimate_thermal_spatial_error(self.coordinates,self.cells,
            temperatures,self.k,"m",include_adiabatic_boundary_residual=False)
        self.assertGreater(report.total_estimator,0.0)
        self.assertTrue(set(report.marked_element_tags) <= {10,20})
        self.assertTrue(report.marked_element_tags)
        self.assertGreater(sum(report.element_indicators[tag]**2
                               for tag in report.marked_element_tags),0.0)

    def test_boundary_residual_is_included_when_requested(self):
        coordinates = {tag:self.coordinates[tag] for tag in (1,2,3,4)}
        temperatures = {tag:self.temperatures[tag] for tag in (1,2,3,4)}
        report = estimate_thermal_spatial_error(coordinates,{10:self.cells[10]},
            temperatures,{10:10.0},"m",include_adiabatic_boundary_residual=True)
        self.assertGreater(report.total_estimator,0.0)
        self.assertEqual(report.boundary_face_count,4)

    def test_dorfler_marking_is_deterministic_and_fractional(self):
        report = estimate_thermal_spatial_error(self.coordinates,self.cells,
            {**self.temperatures,5:self.temperatures[5]+10},
            self.k,"m",marking_fraction=0.5,include_adiabatic_boundary_residual=False)
        self.assertTrue(report.marked_element_tags)
        self.assertEqual(report.marked_element_tags,
            tuple(sorted(report.marked_element_tags,key=lambda t:(-report.element_indicators[t]**2,t))))

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            estimate_thermal_spatial_error(self.coordinates,self.cells,
                self.temperatures,{10:10.0},"m")
        with self.assertRaises(ValueError):
            estimate_thermal_spatial_error(self.coordinates,self.cells,
                self.temperatures,self.k,"m",marking_fraction=0)
        with self.assertRaises(ValueError):
            estimate_thermal_spatial_error(self.coordinates,self.cells,
                self.temperatures,self.k,"yard")


    def test_tiny_geometry_is_handled_with_scale_relative_singularity_check(self):
        tiny = {tag:tuple(value*1e-12 for value in xyz)
                for tag,xyz in self.coordinates.items()}
        report = estimate_thermal_spatial_error(tiny,self.cells,
            self.temperatures,self.k,"m",include_adiabatic_boundary_residual=False)
        self.assertTrue(math.isfinite(report.total_estimator))
        self.assertEqual(report.interior_face_count,1)

    def test_rejects_nonfinite_and_malformed_coordinates(self):
        bad = dict(self.coordinates)
        bad[1] = (0.0,float("nan"),0.0)
        with self.assertRaisesRegex(ValueError,"finite"):
            estimate_thermal_spatial_error(bad,self.cells,self.temperatures,
                self.k,"m",include_adiabatic_boundary_residual=False)
        bad[1] = (0.0,0.0)
        with self.assertRaisesRegex(ValueError,"three"):
            estimate_thermal_spatial_error(bad,self.cells,self.temperatures,
                self.k,"m",include_adiabatic_boundary_residual=False)

    def test_rejects_unused_nodes_and_duplicate_cells(self):
        extra = dict(self.coordinates)
        extra[6] = (2,2,2)
        temps = dict(self.temperatures)
        temps[6] = 310.0
        with self.assertRaisesRegex(ValueError,"unused nodes"):
            estimate_thermal_spatial_error(extra,self.cells,temps,self.k,
                "m",include_adiabatic_boundary_residual=False)
        small_coordinates = {tag:self.coordinates[tag] for tag in (1,2,3,4)}
        small_temperatures = {tag:self.temperatures[tag] for tag in (1,2,3,4)}
        duplicate = {10:self.cells[10],20:self.cells[10]}
        with self.assertRaisesRegex(ValueError,"Duplicate tetrahedral"):
            estimate_thermal_spatial_error(small_coordinates,duplicate,
                small_temperatures,{10:10.0,20:10.0},"m",
                include_adiabatic_boundary_residual=False)

    def test_rejects_duplicate_normalized_tags(self):
        with self.assertRaisesRegex(ValueError,"duplicate tags"):
            estimate_thermal_spatial_error(
                {1:(0,0,0),"1":(0,0,0),2:(1,0,0),3:(0,1,0),4:(0,0,1)},
                {10:(1,2,3,4)}, {1:300,2:301,3:302,4:303},
                {10:10.0},"m",include_adiabatic_boundary_residual=False)

    def test_mm_coordinates_are_converted_to_si(self):
        mm = {tag:tuple(v*1000 for v in xyz) for tag,xyz in self.coordinates.items()}
        a = estimate_thermal_spatial_error(self.coordinates,self.cells,
            self.temperatures,self.k,"m",include_adiabatic_boundary_residual=False)
        b = estimate_thermal_spatial_error(mm,self.cells,
            self.temperatures,self.k,"mm",include_adiabatic_boundary_residual=False)
        self.assertAlmostEqual(a.total_estimator,b.total_estimator)


if __name__ == "__main__":
    unittest.main()
