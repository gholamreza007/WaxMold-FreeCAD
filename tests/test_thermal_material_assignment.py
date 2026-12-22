"""Tests for explicit thermal geometry-region material resolution."""
import os
import sys
import unittest

ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0,ROOT)

from WaxMold.units import Quantity
from WaxMold.solver_interface import ThermalBoundary, ThermalBoundaryKind
from WaxMold.thermal_enthalpy import HeatCapacityPoint, ThermalEnthalpyModel
from WaxMold.thermal_conductivity import ConductivityPoint, ThermalConductivityModel
from WaxMold.thermal_analysis_contract import (
    InitialTemperatureRegion, ThermalBoundaryCondition, ThermalTimeControl,
    ThermalMaterialRegion, TransientThermalAnalysisRequest)
from WaxMold.thermal_material_assignment import (
    resolve_element_material_assignments,
    resolve_element_geometry_regions_from_msh,
    resolve_element_material_assignments_from_msh)


def models(prefix, cp_value, conductivity_value):
    points=[HeatCapacityPoint(Quantity(t,"K"),Quantity(cp_value,"J/(kg.K)"),
                              "synthetic mapping test data", "measured")
            for t in (200,1000)]
    enthalpy=ThermalEnthalpyModel(prefix,"test",points,Quantity(200,"K"))
    conductivity=ThermalConductivityModel(prefix,"test",[
        ConductivityPoint(Quantity(t,"K"),Quantity(conductivity_value,"W/(m.K)"),
                          "synthetic mapping test data","measured") for t in (200,1000)])
    return enthalpy,conductivity


class ThermalMaterialAssignmentTests(unittest.TestCase):
    def make_request(self, regions=()):
        return TransientThermalAnalysisRequest(
            "multi material test","mesh.msh","a"*64,"mm","wax","wax-h","wax-k",
            Quantity(900,"kg/m3"),
            (InitialTemperatureRegion("wax",Quantity(300,"K")),
             InitialTemperatureRegion("ceramic",Quantity(300,"K"))),
            (ThermalBoundaryCondition("wall","wall",ThermalBoundary(ThermalBoundaryKind.ADIABATIC)),),
            ThermalTimeControl(Quantity(1,"s"),Quantity(0.1,"s"),Quantity(0.2,"s")),
            material_regions=tuple(regions))

    def test_exact_element_region_map_applies_primary_and_overrides(self):
        wax_h,wax_k=models("wax",1000,0.2)
        ceramic_h,ceramic_k=models("ceramic",800,1.5)
        region=ThermalMaterialRegion("ceramic","ceramic","ceramic-h","ceramic-k",
                                     Quantity(2400,"kg/m3"))
        request=self.make_request((region,))
        result=resolve_element_material_assignments(
            request,{101:"wax",102:"ceramic",103:"wax"},(101,102,103),
            {"wax-h":wax_h,"ceramic-h":ceramic_h},
            {"wax-k":wax_k,"ceramic-k":ceramic_k})
        self.assertEqual(set(result.element_materials),{101,102,103})
        self.assertEqual(result.element_materials[102]["density"],Quantity(2400,"kg/m3"))
        self.assertIs(result.element_materials[102]["enthalpy_model"],ceramic_h)
        self.assertIs(result.element_materials[101]["enthalpy_model"],wax_h)
        self.assertEqual(result.summary["primary_material_element_count"],2)
        self.assertEqual(result.summary["material_region_overrides"],1)

    def test_rejects_missing_or_extra_element_region_mapping(self):
        h,k=models("wax",1000,0.2)
        request=self.make_request()
        registry_h={"wax-h":h}; registry_k={"wax-k":k}
        with self.assertRaises(ValueError):
            resolve_element_material_assignments(request,{101:"wax"},(101,102),registry_h,registry_k)
        with self.assertRaises(ValueError):
            resolve_element_material_assignments(request,{101:"wax",102:"wax",103:"wax"},(101,102),registry_h,registry_k)

    def test_rejects_stale_geometry_material_override(self):
        h,k=models("wax",1000,0.2)
        region=ThermalMaterialRegion("missing-region","ceramic","ceramic-h","ceramic-k",
                                     Quantity(2400,"kg/m3"))
        with self.assertRaises(ValueError):
            resolve_element_material_assignments(self.make_request((region,)),
                {101:"wax"},(101,),{"wax-h":h,"ceramic-h":h},{"wax-k":k,"ceramic-k":k})

    def test_rejects_missing_property_models(self):
        h,k=models("wax",1000,0.2)
        with self.assertRaises(KeyError):
            resolve_element_material_assignments(self.make_request(),{101:"wax"},(101,),
                {},{"wax-k":k})
        with self.assertRaises(KeyError):
            resolve_element_material_assignments(self.make_request(),{101:"wax"},(101,),
                {"wax-h":h},{})

    def test_maps_msh_physical_group_names_to_thermal_regions(self):
        metadata={
            101:{"dimension":3,"entity_tag":12,"physical_tags":(7,),
                 "physical_names":("Wax Volume",)},
            102:{"dimension":3,"entity_tag":18,"physical_tags":(8,),
                 "physical_names":("Ceramic Volume",)}}
        result=resolve_element_geometry_regions_from_msh(
            metadata,{"Wax Volume":"wax-region","Ceramic Volume":"ceramic-region"})
        self.assertEqual(result,{101:"wax-region",102:"ceramic-region"})

    def test_end_to_end_msh_metadata_to_element_material_map(self):
        wax_h,wax_k=models("wax",1000,0.2)
        ceramic_h,ceramic_k=models("ceramic",800,1.5)
        ceramic=ThermalMaterialRegion("ceramic-region","ceramic","ceramic-h","ceramic-k",
                                      Quantity(2400,"kg/m3"))
        metadata={
            101:{"dimension":3,"entity_tag":12,"physical_names":("Wax Volume",)},
            102:{"dimension":3,"entity_tag":18,"physical_names":("Ceramic Volume",)}}
        result=resolve_element_material_assignments_from_msh(
            self.make_request((ceramic,)),"ignored.msh",
            {"Wax Volume":"wax-region","Ceramic Volume":"ceramic-region"},
            {"wax-h":wax_h,"ceramic-h":ceramic_h},
            {"wax-k":wax_k,"ceramic-k":ceramic_k},
            region_reader=lambda _path: metadata,
            connectivity_reader=lambda _path: {101:(1,2,3,4),102:(1,3,2,5)})
        self.assertEqual(result.element_geometry_tags,{101:"wax-region",102:"ceramic-region"})
        self.assertEqual(result.element_materials[102]["density"],Quantity(2400,"kg/m3"))
        self.assertEqual(result.element_materials[101]["density"],Quantity(900,"kg/m3"))

    def test_rejects_mismatch_between_region_and_connectivity_readers(self):
        wax_h,wax_k=models("wax",1000,0.2)
        metadata={101:{"dimension":3,"entity_tag":12,"physical_names":("Wax Volume",)}}
        with self.assertRaisesRegex(ValueError,"tag sets differ"):
            resolve_element_material_assignments_from_msh(
                self.make_request(),"mesh.msh",{"Wax Volume":"wax-region"},
                {"wax-h":wax_h},{"wax-k":wax_k},
                region_reader=lambda _path: metadata,
                connectivity_reader=lambda _path: {102:(1,2,3,4)})

    def test_rejects_unnamed_or_unmapped_physical_groups(self):
        with self.assertRaises(ValueError):
            resolve_element_geometry_regions_from_msh(
                {101:{"dimension":3,"entity_tag":1,"physical_names":()}},
                {"Wax Volume":"wax"})
        with self.assertRaises(ValueError):
            resolve_element_geometry_regions_from_msh(
                {101:{"dimension":3,"entity_tag":1,"physical_names":("Unknown",)}},
                {"Wax Volume":"wax"})

    def test_rejects_ambiguous_multiple_thermal_regions(self):
        with self.assertRaises(ValueError):
            resolve_element_geometry_regions_from_msh(
                {101:{"dimension":3,"entity_tag":1,
                      "physical_names":("Wax Volume","Ceramic Volume")}},
                {"Wax Volume":"wax","Ceramic Volume":"ceramic"})

    def test_rejects_invalid_tetrahedron_tags(self):
        h,k=models("wax",1000,0.2)
        with self.assertRaises(ValueError):
            resolve_element_material_assignments(self.make_request(),{True:"wax"},(True,),
                {"wax-h":h},{"wax-k":k})


if __name__=="__main__":
    unittest.main()
