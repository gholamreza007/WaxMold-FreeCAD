"""Contract tests for transient thermal analysis inputs."""
import os, sys, unittest
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from WaxMold.units import Quantity
from WaxMold.solver_interface import ThermalBoundary, ThermalBoundaryKind
from WaxMold.thermal_analysis_contract import InitialTemperatureRegion, ThermalBoundaryCondition, ThermalTimeControl, ThermalMaterialRegion, ThermalContactInterface, TransientThermalAnalysisRequest

class TransientThermalContractTests(unittest.TestCase):
    def make_request(self):
        return TransientThermalAnalysisRequest("Wax thermal cycle", "mesh.msh", "a" * 64, "mm", "wax-01", "enthalpy-01", "conductivity-01", Quantity(900, "kg/m3"),
            (InitialTemperatureRegion("wax-solid", Quantity(25, "degC")),),
            (ThermalBoundaryCondition("mould-wall", "wall-1", ThermalBoundary(ThermalBoundaryKind.CONVECTION, heat_transfer_coefficient=Quantity(12, "W/(m2.K)"), ambient_temperature=Quantity(25, "degC"))),),
            ThermalTimeControl(Quantity(120, "s"), Quantity(0.5, "s"), Quantity(2, "s"), Quantity(0.1, "s"), Quantity(1, "s"), True),
            geometry_document_ref="project.FCStd", geometry_object_refs=("WaxBody",))

    def test_round_trip_and_manifest(self):
        request = self.make_request()
        clone = TransientThermalAnalysisRequest.from_json(request.to_json())
        self.assertEqual(clone.to_dict(), request.to_dict())
        self.assertEqual(clone.input_manifest()["status"], "inputs_declared_not_solved")

    def test_multi_material_region_assignments_round_trip(self):
        base=self.make_request().to_dict()
        region=ThermalMaterialRegion("ceramic-core","ceramic-01","enthalpy-ceramic","conductivity-ceramic",
                                     Quantity(2400,"kg/m3"))
        base["material_regions"]=[region.to_dict()]
        clone=TransientThermalAnalysisRequest.from_dict(base)
        self.assertEqual(clone.material_regions,(region,))
        self.assertEqual(clone.input_manifest()["material_region_count"],1)
        self.assertEqual(TransientThermalAnalysisRequest.from_json(clone.to_json()).to_dict(),clone.to_dict())

    def test_multi_material_regions_reject_duplicate_geometry_tags(self):
        base=self.make_request().to_dict()
        region=ThermalMaterialRegion("ceramic-core","ceramic-01","enthalpy-ceramic","conductivity-ceramic",
                                     Quantity(2400,"kg/m3")).to_dict()
        base["material_regions"]=[region,dict(region,material_id="ceramic-02")]
        with self.assertRaises(ValueError):
            TransientThermalAnalysisRequest.from_dict(base)

    def test_multi_material_region_requires_complete_positive_properties(self):
        with self.assertRaises(ValueError):
            ThermalMaterialRegion("","mat","h","k",Quantity(2000,"kg/m3"))
        with self.assertRaises(ValueError):
            ThermalMaterialRegion("region","mat","h","k",Quantity(0,"kg/m3"))
        with self.assertRaises(ValueError):
            ThermalMaterialRegion("region","mat","h","k",Quantity(1,"bar"))

    def test_contact_interfaces_round_trip_with_constant_and_model_reference(self):
        base=self.make_request().to_dict()
        base["contact_interfaces"]=[
            ThermalContactInterface("wax-ceramic","wax-surface","ceramic-surface",
                Quantity(1e-6,"m"),conductance=Quantity(250,"W/(m2.K)")).to_dict(),
            ThermalContactInterface("core-ceramic","core-surface","ceramic-inner",
                Quantity(2e-6,"m"),conductance_model_id="contact-law-01").to_dict()]
        clone=TransientThermalAnalysisRequest.from_dict(base)
        self.assertEqual(len(clone.contact_interfaces),2)
        self.assertEqual(clone.input_manifest()["contact_interface_count"],2)
        self.assertEqual(TransientThermalAnalysisRequest.from_json(clone.to_json()).to_dict(),clone.to_dict())

    def test_contact_interface_persists_explicit_surface_group_names(self):
        item=ThermalContactInterface("wax-ceramic","wax","ceramic",Quantity(1e-6,"m"),
            conductance=Quantity(250,"W/(m2.K)"),
            side_a_surface_group="WaxContact",side_b_surface_group="CeramicContact")
        clone=ThermalContactInterface.from_dict(item.to_dict())
        self.assertEqual(clone.side_a_surface_group,"WaxContact")
        self.assertEqual(clone.side_b_surface_group,"CeramicContact")
        with self.assertRaisesRegex(ValueError,"both contact surface-group"):
            ThermalContactInterface("bad","wax","ceramic",Quantity(1e-6,"m"),
                conductance_model_id="law",side_a_surface_group="WaxContact")

    def test_contact_interface_requires_exactly_one_conductance_definition(self):
        with self.assertRaises(ValueError):
            ThermalContactInterface("bad","a","b",Quantity(1e-6,"m"))
        with self.assertRaises(ValueError):
            ThermalContactInterface("bad","a","b",Quantity(1e-6,"m"),
                conductance=Quantity(100,"W/(m2.K)"),conductance_model_id="law")
        with self.assertRaises(ValueError):
            ThermalContactInterface("bad","a","b",Quantity(1e-6,"m"),
                conductance=Quantity(0,"W/(m2.K)"))
        with self.assertRaises(ValueError):
            ThermalContactInterface("bad","a","a",Quantity(1e-6,"m"),
                conductance_model_id="law")

    def test_multiple_contact_interfaces_may_share_geometry_regions(self):
        base=self.make_request().to_dict()
        first=ThermalContactInterface("first","a","b",Quantity(1e-6,"m"),
                                      conductance_model_id="law-1")
        second=ThermalContactInterface("second","b","c",Quantity(1e-6,"m"),
                                       conductance_model_id="law-2")
        third=ThermalContactInterface("third","a","b",Quantity(2e-6,"m"),
                                      conductance=Quantity(300,"W/(m2.K)"))
        base["contact_interfaces"]=[first.to_dict(),second.to_dict(),third.to_dict()]
        clone=TransientThermalAnalysisRequest.from_dict(base)
        self.assertEqual(len(clone.contact_interfaces),3)
        self.assertEqual(clone.contact_interfaces[0].side_b_geometry_tag,"b")
        self.assertEqual(clone.contact_interfaces[2].side_a_geometry_tag,"a")

    def test_contact_modes_distinguish_perfect_finite_and_undefined(self):
        perfect=ThermalContactInterface("perfect","a","b",Quantity(1e-6,"m"),
            side_a_surface_group="A",side_b_surface_group="B",
            contact_mode="perfect_bonded")
        undefined=ThermalContactInterface("undefined","a","b",Quantity(1e-6,"m"),
            side_a_surface_group="A2",side_b_surface_group="B2",
            contact_mode="undefined")
        finite=ThermalContactInterface("finite","a","b",Quantity(1e-6,"m"),
            conductance=Quantity(200,"W/(m2.K)"))
        self.assertEqual(ThermalContactInterface.from_dict(perfect.to_dict()).contact_mode,
                         "perfect_bonded")
        self.assertEqual(ThermalContactInterface.from_dict(undefined.to_dict()).contact_mode,
                         "undefined")
        self.assertEqual(ThermalContactInterface.from_dict(finite.to_dict()).contact_mode,
                         "finite_resistance")
        with self.assertRaisesRegex(ValueError,"cannot carry a conductance"):
            ThermalContactInterface("bad","a","b",Quantity(1e-6,"m"),
                conductance=Quantity(200,"W/(m2.K)"),contact_mode="perfect_bonded")
        with self.assertRaisesRegex(ValueError,"exactly one conductance"):
            ThermalContactInterface("bad","a","b",Quantity(1e-6,"m"),
                contact_mode="finite_resistance")

    def test_adaptive_time_control_round_trip_and_bounds(self):
        base=self.make_request().to_dict()
        base["time_control"].update({
            "adaptive":True,
            "minimum_time_step":Quantity(0.01,"s").to_dict(),
            "maximum_time_step":Quantity(2,"s").to_dict(),
            "absolute_temperature_tolerance":Quantity(0.005,"K").to_dict(),
            "relative_temperature_tolerance":2e-4,
            "safety_factor":0.85,"maximum_growth":1.8,
            "minimum_shrink":0.25,"maximum_rejections":8,"maximum_steps":5000})
        clone=TransientThermalAnalysisRequest.from_dict(base)
        self.assertEqual(TransientThermalAnalysisRequest.from_json(clone.to_json()).to_dict(),
                         clone.to_dict())
        self.assertTrue(clone.time_control.adaptive)
        self.assertEqual(clone.time_control.maximum_steps,5000)
        bad=clone.to_dict()
        bad["time_control"]["minimum_shrink"]=1.0
        with self.assertRaises(ValueError):
            TransientThermalAnalysisRequest.from_dict(bad)
        bad=clone.to_dict()
        bad["time_control"]["absolute_temperature_tolerance"]=Quantity(0.01,"degC").to_dict()
        with self.assertRaisesRegex(ValueError,"Kelvin"):
            TransientThermalAnalysisRequest.from_dict(bad)

    def test_rejects_bad_mesh_checksum_and_unit(self):
        base = self.make_request().to_dict()
        base["mesh_checksum_sha256"] = "bad"
        with self.assertRaises(ValueError): TransientThermalAnalysisRequest.from_dict(base)
        base = self.make_request().to_dict()
        base["coordinate_unit"] = "ft"
        with self.assertRaises(ValueError): TransientThermalAnalysisRequest.from_dict(base)

    def test_requires_material_models_and_positive_density(self):
        base = self.make_request().to_dict()
        base["conductivity_model_id"] = ""
        with self.assertRaises(ValueError): TransientThermalAnalysisRequest.from_dict(base)
        base = self.make_request().to_dict()
        base["density"] = Quantity(0, "kg/m3").to_dict()
        with self.assertRaises(ValueError): TransientThermalAnalysisRequest.from_dict(base)

    def test_rejects_duplicate_regions_and_boundaries(self):
        base = self.make_request().to_dict()
        base["initial_conditions"].append(base["initial_conditions"][0])
        with self.assertRaises(ValueError): TransientThermalAnalysisRequest.from_dict(base)
        base = self.make_request().to_dict()
        base["boundaries"].append(base["boundaries"][0])
        with self.assertRaises(ValueError): TransientThermalAnalysisRequest.from_dict(base)

    def test_radiation_boundary_round_trip_and_validation(self):
        boundary=ThermalBoundary(ThermalBoundaryKind.RADIATION,emissivity=0.85,
                                 radiative_temperature=Quantity(300,"K"))
        clone=ThermalBoundary.from_dict(boundary.to_dict())
        self.assertEqual(clone.to_dict(),boundary.to_dict())
        with self.assertRaises(ValueError):
            ThermalBoundary(ThermalBoundaryKind.RADIATION,emissivity=1.2,
                            radiative_temperature=Quantity(300,"K"))
        with self.assertRaises(ValueError):
            ThermalBoundary(ThermalBoundaryKind.RADIATION,emissivity=0.8,
                            radiative_temperature=Quantity(0,"K"))
        with self.assertRaises(ValueError):
            ThermalBoundary(ThermalBoundaryKind.FIXED_TEMPERATURE,
                            temperature=Quantity(-1,"K"))

    def test_time_control_validation(self):
        with self.assertRaises(ValueError): ThermalTimeControl(Quantity(10, "s"), Quantity(1, "s"), Quantity(11, "s"))
        with self.assertRaises(ValueError): ThermalTimeControl(Quantity(10, "s"), Quantity(1, "s"), Quantity(1, "s"), adaptive=True)
        with self.assertRaises(ValueError): ThermalTimeControl(Quantity(10, "s"), Quantity(1, "s"), Quantity(1, "s"), Quantity(2, "s"))

    def test_initial_and_boundary_dimension_validation(self):
        with self.assertRaises(ValueError): InitialTemperatureRegion("r1", Quantity(1, "bar"))
        with self.assertRaises(TypeError): ThermalBoundaryCondition("bad", "face", "not-a-boundary")

if __name__ == "__main__": unittest.main()