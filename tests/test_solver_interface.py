"""Tests for solver-neutral wax-flow analysis request contracts."""
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.solver_interface import (
    BoundaryKind, FlowBoundaryCondition, InletControl, MeshSpecification,
    ThermalBoundary, ThermalBoundaryKind, WaxFlowAnalysisRequest,
)


def request():
    mesh = MeshSpecification(Quantity(1, "mm"), Quantity(0.1, "mm"),
                             growth_rate=1.25, element_order=2)
    boundaries = [
        FlowBoundaryCondition("Injection", BoundaryKind.INLET, "inlet_face",
            InletControl.PRESSURE, pressure=Quantity(5, "bar"),
            temperature=Quantity(70, "degC")),
        FlowBoundaryCondition("Vent outlet", BoundaryKind.OUTLET, "vent_face",
            pressure=Quantity(0, "bar")),
        FlowBoundaryCondition("Cavity wall", BoundaryKind.WALL, "wall_faces",
            thermal=ThermalBoundary(ThermalBoundaryKind.CONVECTION,
                heat_transfer_coefficient=Quantity(15, "W/(m2.K)"),
                ambient_temperature=Quantity(25, "degC"))),
    ]
    return WaxFlowAnalysisRequest("Wax fill study", "feed-01", "wax-01",
        "rheo-01", "recipe-01", mesh, boundaries,
        geometry_document_ref="part.FCStd",
        geometry_object_refs=["Cavity", "Runner"])


class SolverContractTests(unittest.TestCase):
    def test_request_json_round_trip(self):
        original = request()
        restored = WaxFlowAnalysisRequest.from_json(original.to_json())
        self.assertEqual(restored.feed_network_id, "feed-01")
        self.assertEqual(restored.boundaries[0].pressure.to("bar").value, 5)
        self.assertEqual(restored.mesh.element_order, 2)
        self.assertEqual(restored.geometry_object_refs, ["Cavity", "Runner"])

    def test_inlet_requires_exactly_one_control_and_temperature(self):
        with self.assertRaises(ValueError):
            FlowBoundaryCondition("Bad inlet", "inlet", "inlet",
                "pressure", pressure=Quantity(1, "bar"))
        with self.assertRaises(ValueError):
            FlowBoundaryCondition("Bad inlet", "inlet", "inlet",
                "pressure", pressure=Quantity(1, "bar"),
                mass_flow=Quantity(1, "kg/s"),
                temperature=Quantity(60, "degC"))

    def test_boundary_units_and_wall_thermal_contract(self):
        with self.assertRaises(ValueError):
            FlowBoundaryCondition("Wrong", "outlet", "outlet",
                pressure=Quantity(1, "mm"))
        with self.assertRaises(ValueError):
            FlowBoundaryCondition("Wall", "wall", "wall")
        with self.assertRaises(ValueError):
            ThermalBoundary("convection",
                heat_transfer_coefficient=Quantity(1, "bar"),
                ambient_temperature=Quantity(20, "degC"))

    def test_mesh_constraints(self):
        with self.assertRaises(ValueError):
            MeshSpecification(Quantity(1, "mm"), Quantity(2, "mm"))
        with self.assertRaises(ValueError):
            MeshSpecification(Quantity(1, "mm"), Quantity(0.1, "mm"),
                              growth_rate=1.0)

    def test_local_refinement_controls_round_trip_and_validate(self):
        mesh = MeshSpecification(
            Quantity(1, "mm"), Quantity(0.1, "mm"),
            local_refinement_size=Quantity(0.2, "mm"),
            local_refinement_distance=Quantity(3, "mm"),
        )
        restored = MeshSpecification.from_dict(mesh.to_dict())
        self.assertEqual(restored.local_refinement_size.to("mm").value, 0.2)
        self.assertEqual(restored.local_refinement_distance.to("mm").value, 3)
        with self.assertRaises(ValueError):
            MeshSpecification(Quantity(1, "mm"), Quantity(0.1, "mm"),
                              local_refinement_size=Quantity(0.05, "mm"),
                              local_refinement_distance=Quantity(2, "mm"))
        with self.assertRaises(ValueError):
            MeshSpecification(Quantity(1, "mm"), Quantity(0.1, "mm"),
                              local_refinement_size=Quantity(0.2, "mm"))

    def test_analysis_requires_inlet_outlet_wall_and_unique_tags(self):
        base = request()
        with self.assertRaises(ValueError):
            WaxFlowAnalysisRequest("Missing outlet", "f", "w", "r", "p",
                base.mesh, base.boundaries[:2])
        duplicate = list(base.boundaries)
        duplicate[1] = FlowBoundaryCondition("Another inlet", "inlet", "inlet_face",
            "pressure", pressure=Quantity(2, "bar"), temperature=Quantity(65, "degC"))
        with self.assertRaises(ValueError):
            WaxFlowAnalysisRequest("Duplicate tag", "f", "w", "r", "p",
                                   base.mesh, duplicate)

    def test_unsupported_schema_rejected(self):
        with self.assertRaises(ValueError):
            WaxFlowAnalysisRequest.from_dict({"schema_version": 77})


if __name__ == "__main__":
    unittest.main()
