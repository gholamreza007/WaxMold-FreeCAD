"""Verification tests for the implicit transient tetrahedral heat solver."""
import os, sys, unittest, math
ROOT=os.path.abspath(os.path.join(os.path.dirname(__file__),"..","Mod","WaxMold"))
if ROOT not in sys.path: sys.path.insert(0,ROOT)
from WaxMold.units import Quantity
from WaxMold.engineering_data import DataStatus
from WaxMold.solver_interface import ThermalBoundary, ThermalBoundaryKind
from WaxMold.thermal_enthalpy import HeatCapacityPoint, ThermalEnthalpyModel
from WaxMold.thermal_conductivity import ConductivityPoint, ThermalConductivityModel
from WaxMold.transient_thermal_solver import TransientThermalSolver
from WaxMold.thermal_contact_conductance import ContactConductancePoint, ThermalContactConductanceModel

def material():
    cp=[HeatCapacityPoint(Quantity(t,"K"),Quantity(1000,"J/(kg.K)"),"synthetic verification data",DataStatus.MEASURED) for t in (200,1000)]
    h=ThermalEnthalpyModel("verification","m",[cp[0],cp[1]],Quantity(200,"K"))
    k=ThermalConductivityModel("verification","m",[ConductivityPoint(Quantity(t,"K"),Quantity(10,"W/(m.K)"),"synthetic verification data",DataStatus.MEASURED) for t in (200,1000)])
    return h,k

def mesh():
    coords={1:(0,0,0),2:(1,0,0),3:(0,1,0),4:(0,0,1)}
    cells={1:(1,2,3,4)}
    return coords,cells

class TransientThermalSolverTests(unittest.TestCase):
    def test_adiabatic_uniform_temperature_is_preserved(self):
        h,k=material(); coords,cells=mesh()
        bc={(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)}
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,{n:Quantity(300,"K") for n in coords},bc)
        result=solver.solve(Quantity(1,"s"),Quantity(0.25,"s"))
        self.assertEqual(result["status"],"computed_unvalidated")
        self.assertEqual(result["unassigned_boundary_face_count"],3)
        for value in result["final_temperatures_K"].values(): self.assertAlmostEqual(value,300,places=7)

    def test_duplicate_boundary_face_with_reversed_node_order_is_rejected(self):
        h,k=material(); coords,cells=mesh()
        condition=ThermalBoundary(ThermalBoundaryKind.HEAT_FLUX,heat_flux=Quantity(1000,"W/m2"))
        with self.assertRaisesRegex(ValueError, "multiple boundary conditions"):
            TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
                {n:Quantity(300,"K") for n in coords},
                {(1,2,3):condition,(3,2,1):condition})

    def test_fixed_temperature_boundary_propagates_heat(self):
        h,k=material(); coords,cells=mesh()
        bc={(1,2,3):ThermalBoundary(ThermalBoundaryKind.FIXED_TEMPERATURE,temperature=Quantity(400,"K"))}
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,{n:Quantity(300,"K") for n in coords},bc)
        result=solver.solve(Quantity(0.1,"s"),Quantity(0.01,"s"))
        for n in (1,2,3): self.assertAlmostEqual(result["final_temperatures_K"][n],400)
        self.assertGreater(result["final_temperatures_K"][4],300)
        self.assertGreater(result["energy_balance"][-1]["fixed_temperature_energy_J"],0.0)
        self.assertLess(max(abs(x["balance_error_J"]) for x in result["energy_balance"]),1e-6)

    def test_inward_heat_flux_increases_energy(self):
        h,k=material(); coords,cells=mesh()
        bc={(1,2,3):ThermalBoundary(ThermalBoundaryKind.HEAT_FLUX,heat_flux=Quantity(1000,"W/m2"))}
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,{n:Quantity(300,"K") for n in coords},bc)
        result=solver.solve(Quantity(0.1,"s"),Quantity(0.01,"s"))
        self.assertGreater(result["final_enthalpy_J"],result["initial_enthalpy_J"])
        self.assertAlmostEqual(result["final_enthalpy_J"] - result["initial_enthalpy_J"], 50.0, places=6)
        self.assertTrue(all(math.isfinite(x["balance_error_J"]) for x in result["energy_balance"]))
        self.assertLess(max(abs(x["balance_error_J"]) for x in result["energy_balance"]), 1e-6)

    def test_convection_cools_hot_domain(self):
        h,k=material(); coords,cells=mesh()
        bc={(1,2,3):ThermalBoundary(ThermalBoundaryKind.CONVECTION,heat_transfer_coefficient=Quantity(100,"W/(m2.K)"),ambient_temperature=Quantity(300,"K"))}
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,{n:Quantity(400,"K") for n in coords},bc)
        result=solver.solve(Quantity(0.1,"s"),Quantity(0.01,"s"))
        self.assertLess(sum(result["final_temperatures_K"].values()),1600)
        self.assertLess(result["final_enthalpy_J"],result["initial_enthalpy_J"])
        self.assertLess(max(abs(x["balance_error_J"]) for x in result["energy_balance"]),1e-6)
        self.assertLess(result["energy_balance"][-1]["convection_energy_J"],0.0)

    def test_surface_radiation_cools_hot_domain_and_balances_energy(self):
        h,k=material(); coords,cells=mesh()
        radiation=ThermalBoundary(ThermalBoundaryKind.RADIATION,emissivity=0.8,
                                  radiative_temperature=Quantity(300,"K"))
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
            {n:Quantity(800,"K") for n in coords},{(1,2,3):radiation})
        result=solver.solve(Quantity(0.01,"s"),Quantity(0.001,"s"))
        self.assertLess(result["final_enthalpy_J"],result["initial_enthalpy_J"])
        self.assertLess(result["energy_balance"][-1]["radiation_energy_J"],0.0)
        self.assertLess(max(abs(x["balance_error_J"]) for x in result["energy_balance"]),1e-5)

    def test_backward_euler_time_step_refinement_converges(self):
        h,k=material(); coords,cells=mesh()
        bc={(1,2,3):ThermalBoundary(ThermalBoundaryKind.CONVECTION,
            heat_transfer_coefficient=Quantity(100,"W/(m2.K)"),
            ambient_temperature=Quantity(300,"K"))}
        def final_mean(step):
            solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
                {n:Quantity(400,"K") for n in coords},bc)
            result=solver.solve(Quantity(0.1,"s"),Quantity(step,"s"))
            return math.fsum(result["final_temperatures_K"].values())/4.0
        reference=final_mean(0.001)
        coarse=final_mean(0.05)
        fine=final_mean(0.025)
        self.assertLess(abs(fine-reference),abs(coarse-reference))

    def test_elementwise_multimaterial_uniform_state_is_preserved(self):
        h1,k1=material()
        cp=[HeatCapacityPoint(Quantity(t,"K"),Quantity(500,"J/(kg.K)"),"synthetic second-material verification",DataStatus.MEASURED) for t in (200,1000)]
        h2=ThermalEnthalpyModel("verification-2","m",cp,Quantity(200,"K"))
        k2=ThermalConductivityModel("verification-2","m",[ConductivityPoint(Quantity(t,"K"),Quantity(20,"W/(m.K)"),"synthetic second-material verification",DataStatus.MEASURED) for t in (200,1000)])
        coords,cells=mesh()
        coords[5]=(0,0,-1)
        cells={1:(1,2,3,4),2:(1,3,2,5)}
        materials={
            1:{"density":Quantity(1000,"kg/m3"),"enthalpy_model":h1,"conductivity_model":k1},
            2:{"density":Quantity(2000,"kg/m3"),"enthalpy_model":h2,"conductivity_model":k2},
        }
        solver=TransientThermalSolver(coords,cells,"m",None,None,None,
            {n:Quantity(350,"K") for n in coords},
            {(1,2,4):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)},
            element_materials=materials)
        result=solver.solve(Quantity(0.1,"s"),Quantity(0.01,"s"))
        self.assertEqual(result["material_mode"],"elementwise")
        self.assertEqual(result["material_count"],2)
        self.assertEqual(len(result["element_materials"]),2)
        for value in result["final_temperatures_K"].values():
            self.assertAlmostEqual(value,350.0,places=7)

    def test_multimaterial_conduction_crosses_perfect_interface(self):
        h1,k1=material()
        cp=[HeatCapacityPoint(Quantity(t,"K"),Quantity(500,"J/(kg.K)"),"synthetic second-material verification",DataStatus.MEASURED) for t in (200,1000)]
        h2=ThermalEnthalpyModel("verification-2","m",cp,Quantity(200,"K"))
        k2=ThermalConductivityModel("verification-2","m",[ConductivityPoint(Quantity(t,"K"),Quantity(20,"W/(m.K)"),"synthetic second-material verification",DataStatus.MEASURED) for t in (200,1000)])
        coords,cells=mesh(); coords[5]=(0,0,-1)
        cells={1:(1,2,3,4),2:(1,3,2,5)}
        materials={
            1:{"density":1000.0,"enthalpy_model":h1,"conductivity_model":k1},
            2:{"density":2000.0,"enthalpy_model":h2,"conductivity_model":k2},
        }
        bc={(1,2,4):ThermalBoundary(ThermalBoundaryKind.FIXED_TEMPERATURE,temperature=Quantity(500,"K"))}
        solver=TransientThermalSolver(coords,cells,"m",None,None,None,
            {1:Quantity(500,"K"),2:Quantity(500,"K"),3:Quantity(500,"K"),
             4:Quantity(300,"K"),5:Quantity(300,"K")},bc,element_materials=materials)
        result=solver.solve(Quantity(0.05,"s"),Quantity(0.005,"s"))
        self.assertGreater(result["final_temperatures_K"][5],300.0)
        self.assertLess(max(abs(x["balance_error_J"]) for x in result["energy_balance"]),1e-5)

    def test_multimaterial_adiabatic_energy_is_conserved(self):
        h1,k1=material()
        cp=[HeatCapacityPoint(Quantity(t,"K"),Quantity(500,"J/(kg.K)"),"synthetic second-material verification",DataStatus.MEASURED) for t in (200,1000)]
        h2=ThermalEnthalpyModel("verification-2","m",cp,Quantity(200,"K"))
        k2=ThermalConductivityModel("verification-2","m",[ConductivityPoint(Quantity(t,"K"),Quantity(20,"W/(m.K)"),"synthetic second-material verification",DataStatus.MEASURED) for t in (200,1000)])
        coords,cells=mesh(); coords[5]=(0,0,-1)
        cells={1:(1,2,3,4),2:(1,3,2,5)}
        materials={
            1:{"density":1000.0,"enthalpy_model":h1,"conductivity_model":k1},
            2:{"density":2000.0,"enthalpy_model":h2,"conductivity_model":k2},
        }
        initial={1:Quantity(350,"K"),2:Quantity(350,"K"),3:Quantity(350,"K"),
                 4:Quantity(500,"K"),5:Quantity(300,"K")}
        solver=TransientThermalSolver(coords,cells,"m",None,None,None,initial,
            {(1,2,4):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)},element_materials=materials)
        result=solver.solve(Quantity(0.02,"s"),Quantity(0.002,"s"))
        self.assertLessEqual(abs(result["final_enthalpy_J"] - result["initial_enthalpy_J"]), 5e-6)
        self.assertLess(max(abs(x["balance_error_J"]) for x in result["energy_balance"]),1e-6)
        self.assertLess(result["final_temperatures_K"][4],500.0)
        self.assertGreater(result["final_temperatures_K"][5],300.0)

    def _two_body_contact_case(self, conductance=1000.0):
        h,k=material()
        coords={
            1:(0,0,0),2:(1,0,0),3:(0,1,0),4:(0,0,1),
            5:(0,0,0),6:(1,0,0),7:(0,1,0),8:(0,0,-1),
        }
        cells={1:(1,2,3,4),2:(5,7,6,8)}
        initial={1:Quantity(500,"K"),2:Quantity(500,"K"),3:Quantity(500,"K"),4:Quantity(500,"K"),
                 5:Quantity(300,"K"),6:Quantity(300,"K"),7:Quantity(300,"K"),8:Quantity(300,"K")}
        contact_value = conductance if hasattr(conductance, "conductance_at") else Quantity(conductance,"W/(m2.K)")
        contacts=[{"face_a":(1,2,3),"face_b":(5,6,7),"conductance":contact_value}]
        boundaries={(1,2,4):ThermalBoundary(ThermalBoundaryKind.ADIABATIC),
                    (5,6,8):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)}
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
            initial,boundaries,cg_tolerance=1e-12,contact_interfaces=contacts)
        return solver

    def test_finite_contact_resistance_transfers_heat_and_conserves_energy(self):
        solver=self._two_body_contact_case(1000.0)
        result=solver.solve(Quantity(0.01,"s"),Quantity(0.001,"s"))
        self.assertEqual(result["contact_interface_count"],1)
        self.assertLess(result["final_temperatures_K"][1],500.0)
        self.assertGreater(result["final_temperatures_K"][5],300.0)
        self.assertLess(max(abs(x["balance_error_J"]) for x in result["energy_balance"]),1e-5)
        self.assertAlmostEqual(result["final_enthalpy_J"],result["initial_enthalpy_J"],delta=1e-5)

    def test_temperature_dependent_contact_model_is_used_and_reported(self):
        points=[
            ContactConductancePoint(Quantity(250,"K"),Quantity(100,"W/(m2.K)"),
                                    "synthetic verification data",DataStatus.MEASURED),
            ContactConductancePoint(Quantity(600,"K"),Quantity(500,"W/(m2.K)"),
                                    "synthetic verification data",DataStatus.MEASURED)]
        model=ThermalContactConductanceModel("tc-01","Synthetic interface",points)
        solver=self._two_body_contact_case(model)
        result=solver.solve(Quantity(0.01,"s"),Quantity(0.001,"s"))
        self.assertEqual(len(result["contact_conductance_models"]),1)
        self.assertEqual(result["contact_conductance_models"][0]["model_id"],"tc-01")
        self.assertGreater(result["final_temperatures_K"][5],300.0)
        self.assertLess(max(abs(x["balance_error_J"]) for x in result["energy_balance"]),1e-5)

    def test_contact_conductance_controls_interface_transfer_rate(self):
        low=self._two_body_contact_case(10.0).solve(Quantity(0.01,"s"),Quantity(0.001,"s"))
        high=self._two_body_contact_case(10000.0).solve(Quantity(0.01,"s"),Quantity(0.001,"s"))
        low_gain=low["final_temperatures_K"][5]-300.0
        high_gain=high["final_temperatures_K"][5]-300.0
        self.assertGreater(high_gain,low_gain)

    def test_contact_interface_uses_its_own_coordinate_tolerance(self):
        h,k=material()
        coords={1:(0,0,0),2:(1,0,0),3:(0,1,0),4:(0,0,1),
                5:(0,0,0),6:(1,0,0),7:(0,1,0.01),8:(0,0,-1)}
        cells={1:(1,2,3,4),2:(5,7,6,8)}
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
            {n:Quantity(300,"K") for n in coords},
            {(1,2,4):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)},
            contact_interfaces=[{"face_a":(1,2,3),"face_b":(5,6,7),
                "conductance":Quantity(1000,"W/(m2.K)"),
                "coordinate_tolerance_m":0.02}])
        self.assertEqual(len(solver.contact_interfaces),1)
        self.assertAlmostEqual(solver.contact_interfaces[0]["coordinate_tolerance_m"],0.02)

    def test_contact_interface_rejects_noncoincident_faces(self):
        h,k=material()
        coords={1:(0,0,0),2:(1,0,0),3:(0,1,0),4:(0,0,1),
                5:(0,0,0),6:(1,0,0),7:(0,1,0.01),8:(0,0,-1)}
        cells={1:(1,2,3,4),2:(5,7,6,8)}
        with self.assertRaises(ValueError):
            TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
                {n:Quantity(300,"K") for n in coords},
                {(1,2,4):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)},
                contact_interfaces=[{"face_a":(1,2,3),"face_b":(5,6,7),
                                     "conductance":Quantity(1000,"W/(m2.K)")}])

    def test_contact_interface_requires_positive_heat_transfer_coefficient(self):
        solver=self._two_body_contact_case(1000.0)
        self.assertEqual(solver.contact_interface_count if hasattr(solver,"contact_interface_count") else len(solver.contact_interfaces),1)
        h,k=material()
        coords={1:(0,0,0),2:(1,0,0),3:(0,1,0),4:(0,0,1),
                5:(0,0,0),6:(1,0,0),7:(0,1,0),8:(0,0,-1)}
        cells={1:(1,2,3,4),2:(5,7,6,8)}
        with self.assertRaises(ValueError):
            TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
                {n:Quantity(300,"K") for n in coords},
                {(1,2,4):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)},
                contact_interfaces=[{"face_a":(1,2,3),"face_b":(5,6,7),
                                     "conductance":Quantity(0,"W/(m2.K)")}])

    def test_multimaterial_map_must_cover_all_elements(self):
        h,k=material(); coords,cells=mesh()
        with self.assertRaises(ValueError):
            TransientThermalSolver(coords,cells,"m",None,None,None,
                {n:Quantity(300,"K") for n in coords},
                {(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)},
                element_materials={})

    def test_rejects_internal_boundary_and_isolated_node(self):
        h,k=material(); coords,cells=mesh()
        coords[5]=(0,0,-1)
        shared_cells={1:(1,2,3,4),2:(1,3,2,5)}
        with self.assertRaises(ValueError):
            TransientThermalSolver(coords,shared_cells,"m",Quantity(1000,"kg/m3"),h,k,
                {n:Quantity(300,"K") for n in coords},
                {(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)})
        bad=dict(coords); bad[6]=(2,2,2)
        with self.assertRaises(ValueError):
            TransientThermalSolver(bad,cells,"m",Quantity(1000,"kg/m3"),h,k,
                {n:Quantity(300,"K") for n in bad},
                {(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)})

    def test_rejects_duplicate_cells_and_nonmanifold_faces(self):
        h,k=material(); coords,cells=mesh()
        initial={n:Quantity(300,"K") for n in coords}
        bc={(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)}
        with self.assertRaises(ValueError):
            TransientThermalSolver(coords,{1:(1,2,3,4),2:(4,3,2,1)},"m",
                Quantity(1000,"kg/m3"),h,k,initial,bc)
        coords.update({5:(0,0,-1),6:(0,0,2)})
        initial={n:Quantity(300,"K") for n in coords}
        with self.assertRaises(ValueError):
            TransientThermalSolver(coords,{1:(1,2,3,4),2:(1,3,2,5),3:(1,2,3,6)},"m",
                Quantity(1000,"kg/m3"),h,k,initial,bc)

    def test_output_interval_controls_snapshot_cadence(self):
        h,k=material(); coords,cells=mesh()
        bc={(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)}
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
            {n:Quantity(300,"K") for n in coords},bc)
        result=solver.solve(Quantity(1,"s"),Quantity(0.25,"s"),output_interval=Quantity(0.5,"s"))
        self.assertEqual([round(x["time_s"],8) for x in result["snapshots"]],[0.0,0.5,1.0])

    def test_rejects_nonpositive_output_interval(self):
        h,k=material(); coords,cells=mesh()
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
            {n:Quantity(300,"K") for n in coords},
            {(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)})
        with self.assertRaises(ValueError):
            solver.solve(Quantity(1,"s"),Quantity(0.25,"s"),output_interval=0)

    def test_rejects_wrong_density_dimension_and_invalid_solver_limits(self):
        h,k=material(); coords,cells=mesh()
        initial={n:Quantity(300,"K") for n in coords}
        bc={(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)}
        with self.assertRaises(ValueError):
            TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg"),h,k,initial,bc)
        with self.assertRaises(ValueError):
            TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,initial,bc,cg_max_iterations=0)
        with self.assertRaises(ValueError):
            TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,initial,bc,nonlinear_max_iterations=0)

    def test_rejects_nonpositive_absolute_initial_temperature(self):
        h,k=material(); coords,cells=mesh()
        initial={n:Quantity(300,"K") for n in coords}; initial[1]=Quantity(0,"K")
        with self.assertRaises(ValueError):
            TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,initial,
                {(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)})

    def test_unit_conversion_and_end_time_remainder(self):
        h,k=material(); coords,cells=mesh()
        bc={(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)}
        solver=TransientThermalSolver(coords,cells,"mm",Quantity(1000,"kg/m3"),h,k,{n:Quantity(300,"K") for n in coords},bc)
        result=solver.solve(Quantity(1,"s"),Quantity(0.3,"s"))
        self.assertEqual(result["time_steps"],4)
        self.assertAlmostEqual(result["energy_balance"][-1]["time_s"],1.0)

    def test_adaptive_step_doubling_completes_and_reports_step_history(self):
        h,k=material(); coords,cells=mesh()
        bc={(1,2,3):ThermalBoundary(ThermalBoundaryKind.CONVECTION,
            heat_transfer_coefficient=Quantity(1000,"W/(m2.K)"),
            ambient_temperature=Quantity(300,"K"))}
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
            {n:Quantity(400,"K") for n in coords},bc)
        result=solver.solve(Quantity(0.1,"s"),Quantity(0.05,"s"),
            output_interval=Quantity(0.025,"s"),adaptive=True,
            minimum_time_step=Quantity(0.001,"s"),
            maximum_time_step=Quantity(0.05,"s"),
            absolute_temperature_tolerance=Quantity(0.01,"K"),
            relative_temperature_tolerance=0.0)
        self.assertTrue(result["adaptive_time_stepping"])
        self.assertGreaterEqual(result["accepted_steps"],2)
        self.assertEqual(result["snapshots"][0]["time_s"],0.0)
        self.assertAlmostEqual(result["snapshots"][-1]["time_s"],0.1)
        self.assertTrue(all(b["time_s"]>a["time_s"] for a,b in zip(
            result["snapshots"],result["snapshots"][1:])))
        self.assertTrue(all(item["accepted"] for item in result["time_error_history"]))

    def test_adaptive_output_at_half_step_uses_computed_half_step_state(self):
        h,k=material(); coords,cells=mesh()
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
            {n:Quantity(400,"K") for n in coords},
            {(1,2,3):ThermalBoundary(ThermalBoundaryKind.CONVECTION,
                heat_transfer_coefficient=Quantity(1000,"W/(m2.K)"),
                ambient_temperature=Quantity(300,"K"))})
        original=solver._advance_step
        calls=[]
        def capture(old,dt,fixed):
            state,stats=original(old,dt,fixed)
            calls.append((dt,list(state)))
            return state,stats
        solver._advance_step=capture
        result=solver.solve(Quantity(0.05,"s"),Quantity(0.05,"s"),
            output_interval=Quantity(0.025,"s"),adaptive=True,
            minimum_time_step=Quantity(0.001,"s"),maximum_time_step=Quantity(0.05,"s"),
            absolute_temperature_tolerance=Quantity(1.0,"K"),
            relative_temperature_tolerance=0.0)
        midpoint=next(item for item in result["snapshots"] if abs(item["time_s"]-0.025)<1e-12)
        # The accepted macro-step is evaluated as full, first half, second half.
        self.assertGreaterEqual(len(calls),3)
        expected=dict(zip(solver.node_tags,calls[1][1]))
        self.assertEqual(midpoint["temperatures_K"],expected)
        self.assertFalse(midpoint["interpolated_between_accepted_steps"])

    def test_adaptive_uniform_adiabatic_state_is_conserved_while_step_grows(self):
        h,k=material(); coords,cells=mesh()
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
            {n:Quantity(300,"K") for n in coords},
            {(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)})
        result=solver.solve(Quantity(0.1,"s"),Quantity(0.01,"s"),adaptive=True,
            minimum_time_step=Quantity(0.001,"s"),
            maximum_time_step=Quantity(0.05,"s"),
            absolute_temperature_tolerance=Quantity(0.001,"K"),
            relative_temperature_tolerance=0.0)
        self.assertGreater(max(result["time_step_history_s"]),0.01)
        self.assertAlmostEqual(result["final_enthalpy_J"],result["initial_enthalpy_J"],places=7)
        self.assertTrue(all(abs(value-300.0)<1e-7
                            for value in result["final_temperatures_K"].values()))
        self.assertLess(max(abs(item["balance_error_J"])
                            for item in result["energy_balance"]),1e-7)

    def test_adaptive_solver_rejects_failed_trial_without_advancing_time(self):
        h,k=material(); coords,cells=mesh()
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
            {n:Quantity(300,"K") for n in coords},
            {(1,2,3):ThermalBoundary(ThermalBoundaryKind.ADIABATIC)})
        original=solver._advance_step
        calls={"failed":False}
        def controlled(old,dt,fixed):
            if dt>0.025:
                calls["failed"]=True
                raise RuntimeError("synthetic nonlinear non-convergence")
            return original(old,dt,fixed)
        solver._advance_step=controlled
        result=solver.solve(Quantity(0.05,"s"),Quantity(0.05,"s"),adaptive=True,
            minimum_time_step=Quantity(0.005,"s"),
            maximum_time_step=Quantity(0.05,"s"),
            absolute_temperature_tolerance=Quantity(0.1,"K"),
            relative_temperature_tolerance=0.0)
        self.assertTrue(calls["failed"])
        self.assertGreater(result["rejected_steps"],0)
        self.assertGreater(result["accepted_steps"],0)
        self.assertAlmostEqual(result["snapshots"][-1]["time_s"],0.05)

    def test_adaptive_solver_refuses_unachievable_tolerance_at_minimum_step(self):
        h,k=material(); coords,cells=mesh()
        solver=TransientThermalSolver(coords,cells,"m",Quantity(1000,"kg/m3"),h,k,
            {n:Quantity(400,"K") for n in coords},
            {(1,2,3):ThermalBoundary(ThermalBoundaryKind.CONVECTION,
                heat_transfer_coefficient=Quantity(1e5,"W/(m2.K)"),
                ambient_temperature=Quantity(300,"K"))})
        with self.assertRaisesRegex(RuntimeError,"minimum_time_step"):
            solver.solve(Quantity(0.1,"s"),Quantity(0.01,"s"),adaptive=True,
                minimum_time_step=Quantity(0.01,"s"),
                maximum_time_step=Quantity(0.01,"s"),
                absolute_temperature_tolerance=Quantity(1e-14,"K"),
                relative_temperature_tolerance=0.0)

if __name__=="__main__": unittest.main()