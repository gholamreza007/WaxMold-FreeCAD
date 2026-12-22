"""End-to-end preparation of thermal solver inputs from an ASCII MSH artifact."""
import hashlib
import os
import sys
import tempfile
import unittest

ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0,ROOT)

from WaxMold.thermal_analysis_preparation import prepare_transient_thermal_analysis_from_msh
from WaxMold.thermal_analysis_contract import (
    TransientThermalAnalysisRequest, ThermalTimeControl, InitialTemperatureRegion,
    ThermalBoundaryCondition, ThermalMaterialRegion, ThermalContactInterface)
from WaxMold.solver_interface import ThermalBoundary, ThermalBoundaryKind
from WaxMold.units import Quantity


MSH="""$MeshFormat
2.2 0 8
$EndMeshFormat
$PhysicalNames
6
2 11 "Wax Contact"
2 12 "Ceramic Contact"
2 13 "Wax Exterior"
2 14 "Ceramic Exterior"
3 21 "Wax"
3 22 "Ceramic"
$EndPhysicalNames
$Nodes
8
1 0 0 0
2 1 0 0
3 0 1 0
4 0 0 1
5 0 0 0
6 1 0 0
7 0 1 0
8 0 0 -1
$EndNodes
$Elements
6
101 2 2 11 31 1 2 3
102 2 2 12 32 5 6 7
103 2 2 13 31 1 2 4
104 2 2 14 32 5 6 8
201 4 2 21 41 1 2 3 4
202 4 2 22 42 5 7 6 8
$EndElements
"""


class DummyEnthalpy:
    def enthalpy_at(self, temperature):
        return Quantity(1000.0 * (temperature.base_value - 200.0),"J/kg")
    def apparent_specific_heat_at(self, temperature):
        return Quantity(1000.0,"J/(kg.K)")


class DummyConductivity:
    def conductivity_at(self, temperature):
        return Quantity(1.0,"W/(m.K)")


class ThermalAnalysisPreparationTests(unittest.TestCase):
    def setUp(self):
        stream=tempfile.NamedTemporaryFile("w",encoding="ascii",delete=False)
        stream.write(MSH)
        stream.close()
        self.path=stream.name
        self.addCleanup(lambda: os.path.exists(self.path) and os.unlink(self.path))
        digest=hashlib.sha256(MSH.encode("ascii")).hexdigest()
        self.request=TransientThermalAnalysisRequest(
            name="two-body contact test",
            mesh_artifact_uri=self.path,
            mesh_checksum_sha256=digest,
            coordinate_unit="m",
            material_id="wax",
            enthalpy_model_id="wax-h",
            conductivity_model_id="wax-k",
            density=Quantity(900,"kg/m3"),
            initial_conditions=(
                InitialTemperatureRegion("wax-region",Quantity(300,"K")),
                InitialTemperatureRegion("ceramic-region",Quantity(350,"K"))),
            boundaries=(
                ThermalBoundaryCondition("wax-outer","wax-region",
                    ThermalBoundary(ThermalBoundaryKind.ADIABATIC)),
                ThermalBoundaryCondition("ceramic-outer","ceramic-region",
                    ThermalBoundary(ThermalBoundaryKind.ADIABATIC))),
            time_control=ThermalTimeControl(
                Quantity(1,"s"),Quantity(0.1,"s"),Quantity(0.1,"s")),
            material_regions=(
                ThermalMaterialRegion("ceramic-region","ceramic","ceramic-h","ceramic-k",
                                      Quantity(2400,"kg/m3")),),
            contact_interfaces=(
                ThermalContactInterface("wax-ceramic","wax-region","ceramic-region",
                    Quantity(1e-8,"m"),conductance=Quantity(250,"W/(m2.K)"),
                    side_a_surface_group="Wax Contact",
                    side_b_surface_group="Ceramic Contact"),))
        self.volume_map={"Wax":"wax-region","Ceramic":"ceramic-region"}
        self.surface_map={
            "Wax Contact":"wax-region","Ceramic Contact":"ceramic-region",
            "Wax Exterior":"wax-region","Ceramic Exterior":"ceramic-region"}
        self.enthalpy={"wax-h":DummyEnthalpy(),"ceramic-h":DummyEnthalpy()}
        self.conductivity={"wax-k":DummyConductivity(),"ceramic-k":DummyConductivity()}

    def prepare(self, **kwargs):
        return prepare_transient_thermal_analysis_from_msh(
            self.request,self.path,self.volume_map,self.surface_map,
            self.enthalpy,self.conductivity,**kwargs)

    def test_prepares_multimaterial_solver_and_contact_faces(self):
        prepared=self.prepare()
        self.assertEqual(prepared.audit["status"],"prepared_not_solved")
        self.assertEqual(prepared.audit["node_count"],8)
        self.assertEqual(prepared.audit["tetrahedron_count"],2)
        self.assertEqual(prepared.audit["boundary_face_count"],2)
        self.assertEqual(prepared.audit["contact_interface_count"],1)
        self.assertEqual(prepared.solver.element_materials[201]["density"],900.0)
        self.assertEqual(prepared.solver.element_materials[202]["density"],2400.0)
        self.assertEqual(prepared.solver.initial_temperature[1].base_value,300.0)
        self.assertEqual(prepared.solver.initial_temperature[5].base_value,350.0)
        self.assertEqual(len(prepared.solver.contact_interfaces),1)

    def test_rejects_mesh_checksum_mismatch(self):
        bad=self.request.to_dict()
        bad["mesh_checksum_sha256"]="0"*64
        request=TransientThermalAnalysisRequest.from_dict(bad)
        with self.assertRaisesRegex(ValueError,"checksum"):
            prepare_transient_thermal_analysis_from_msh(
                request,self.path,self.volume_map,self.surface_map,
                self.enthalpy,self.conductivity)

    def test_rejects_ambiguous_boundary_group_without_selector(self):
        mapping=dict(self.surface_map)
        mapping["Wax Alternate Exterior"]="wax-region"
        with self.assertRaisesRegex(ValueError,"unambiguous"):
            prepare_transient_thermal_analysis_from_msh(
                self.request,self.path,self.volume_map,mapping,
                self.enthalpy,self.conductivity)

    def test_explicit_boundary_group_selector_is_supported(self):
        prepared=self.prepare(boundary_surface_group_map={
            "wax-outer":["Wax Exterior"],
            "ceramic-outer":["Ceramic Exterior"]})
        self.assertEqual(prepared.audit["boundary_surface_group_count"],2)

    def test_rejects_contact_surface_used_as_external_boundary(self):
        with self.assertRaisesRegex(ValueError,"contact surface group"):
            self.prepare(boundary_surface_group_map={
                "wax-outer":["Wax Contact"],
                "ceramic-outer":["Ceramic Exterior"]})

    def test_rejects_unknown_solver_preferences(self):
        with self.assertRaisesRegex(ValueError,"Unsupported thermal solver preferences"):
            self.prepare(solver_preferences={"invented_option":1})

    def test_adaptive_time_stepping_is_prepared_and_executed(self):
        base=self.request.to_dict()
        base["time_control"].update({
            "adaptive":True,
            "minimum_time_step":Quantity(0.01,"s").to_dict(),
            "maximum_time_step":Quantity(0.1,"s").to_dict(),
            "absolute_temperature_tolerance":Quantity(0.01,"K").to_dict(),
            "relative_temperature_tolerance":0.0})
        request=TransientThermalAnalysisRequest.from_dict(base)
        prepared=prepare_transient_thermal_analysis_from_msh(
            request,self.path,self.volume_map,self.surface_map,
            self.enthalpy,self.conductivity)
        self.assertEqual(prepared.audit["time_stepping"],"adaptive")
        result=prepared.solve()
        self.assertTrue(result["adaptive_time_stepping"])
        self.assertAlmostEqual(result["snapshots"][-1]["time_s"],1.0)
        self.assertGreater(result["accepted_steps"],0)
        self.assertEqual(result["contact_interface_count"],1)
        self.assertEqual(result["contact_face_pair_count"],1)
        self.assertEqual(result["contact_modes"]["finite_resistance"],1)

    def test_undefined_contact_is_rejected_before_solver_construction(self):
        base=self.request.to_dict()
        contact=base["contact_interfaces"][0]
        contact["conductance"]=None
        contact["conductance_model_id"]=""
        contact["contact_mode"]="undefined"
        request=TransientThermalAnalysisRequest.from_dict(base)
        with self.assertRaisesRegex(ValueError,"is undefined"):
            prepare_transient_thermal_analysis_from_msh(
                request,self.path,self.volume_map,self.surface_map,
                self.enthalpy,self.conductivity)


if __name__=="__main__":
    unittest.main()
