"""Tests for residual-based thermal spatial error screening."""
import os
import sys
import unittest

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
        report = estimate_thermal_spatial_error(self.coordinates,{10:self.cells[10]},
            self.temperatures,{10:10.0},"m",include_adiabatic_boundary_residual=True)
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

    def test_mm_coordinates_are_converted_to_si(self):
        mm = {tag:tuple(v*1000 for v in xyz) for tag,xyz in self.coordinates.items()}
        a = estimate_thermal_spatial_error(self.coordinates,self.cells,
            self.temperatures,self.k,"m",include_adiabatic_boundary_residual=False)
        b = estimate_thermal_spatial_error(mm,self.cells,
            self.temperatures,self.k,"mm",include_adiabatic_boundary_residual=False)
        self.assertAlmostEqual(a.total_estimator,b.total_estimator)


if __name__ == "__main__":
    unittest.main()
