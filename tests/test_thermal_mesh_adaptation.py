import unittest

from Mod.WaxMold.WaxMold.thermal_mesh_adaptation import (
    ThermalAdaptationConfig,
    run_thermal_mesh_adaptation,
)


class ThermalMeshAdaptationTests(unittest.TestCase):
    def setUp(self):
        self.initial = {"revision": 1}
        self.meshes = {1: self.initial, 2: {"revision": 2}, 3: {"revision": 3}}

    def callbacks(self, estimator_values=(2.0, 0.5), quantities=(10.0, 10.01)):
        solve_calls = []
        estimate_calls = []
        refine_calls = []

        def solve(mesh):
            solve_calls.append(mesh["revision"])
            return {"status": "computed_unvalidated",
                    "result": {"revision": mesh["revision"]}}

        def estimate(mesh, result):
            estimate_calls.append(mesh["revision"])
            value = estimator_values[min(mesh["revision"] - 1,
                                         len(estimator_values) - 1)]
            return {"total_estimator": value,
                    "marked_element_tags": [100 + mesh["revision"]] if value > 0 else []}

        def refine(mesh, estimator, index):
            refine_calls.append((mesh["revision"], tuple(estimator["marked_element_tags"]), index))
            return self.meshes[mesh["revision"] + 1]

        def validate(mesh):
            return {"passed": True, "checksum": "verified"}

        def fingerprint(mesh):
            return "mesh-revision-{}".format(mesh["revision"])

        def quantity(result):
            return quantities[min(result["revision"] - 1, len(quantities) - 1)]

        return solve, estimate, refine, validate, fingerprint, quantity, solve_calls, estimate_calls, refine_calls

    def test_refines_then_stops_when_estimator_target_is_met(self):
        callbacks = self.callbacks(estimator_values=(2.0, 0.0))
        solve, estimate, refine, validate, fingerprint, quantity = callbacks[:6]
        report = run_thermal_mesh_adaptation(
            self.initial, solve, estimate, refine, validate, fingerprint,
            quantity, ThermalAdaptationConfig(maximum_refinements=2,
                                               target_estimator=0.1))
        self.assertEqual(report.status, "target_estimator_met")
        self.assertEqual(report.refinement_count, 1)
        self.assertEqual([x["mesh_fingerprint"] for x in report.iterations],
                         ["mesh-revision-1", "mesh-revision-2"])
        self.assertEqual(report.to_dict()["evidence"],
                         "orchestrated_spatial_adaptation_not_physical_validation")

    def test_requires_quantity_change_and_estimator_reduction(self):
        callbacks = self.callbacks(estimator_values=(2.0, 1.0),
                                   quantities=(10.0, 10.001))
        report = run_thermal_mesh_adaptation(
            self.initial, *callbacks[:6],
            config=ThermalAdaptationConfig(maximum_refinements=2,
                target_estimator=0.0, maximum_relative_quantity_change=0.001))
        self.assertEqual(report.status, "quantity_and_estimator_converged")
        self.assertEqual(report.refinement_count, 1)

    def test_does_not_call_refiner_when_no_refinements_allowed(self):
        callbacks = self.callbacks(estimator_values=(2.0,))
        report = run_thermal_mesh_adaptation(
            self.initial, *callbacks[:6],
            config=ThermalAdaptationConfig(maximum_refinements=0))
        self.assertEqual(report.status, "maximum_refinements_reached")
        self.assertEqual(report.refinement_count, 0)

    def test_rejects_failed_mesh_validation(self):
        callbacks = self.callbacks()
        solve, estimate, refine, _, fingerprint, quantity = callbacks[:6]
        with self.assertRaisesRegex(RuntimeError, "failed independent validation"):
            run_thermal_mesh_adaptation(
                self.initial, solve, estimate, refine,
                lambda mesh: {"passed": False}, fingerprint, quantity,
                ThermalAdaptationConfig(maximum_refinements=1))

    def test_rejects_refiner_that_mutates_source(self):
        callbacks = self.callbacks()
        solve, estimate, _, validate, fingerprint, quantity = callbacks[:6]

        def mutating_refine(mesh, estimated, index):
            mesh["revision"] = 99
            return self.meshes[2]

        with self.assertRaisesRegex(RuntimeError, "mutated the source"):
            run_thermal_mesh_adaptation(
                self.initial, solve, estimate, mutating_refine, validate,
                fingerprint, quantity, ThermalAdaptationConfig(maximum_refinements=1))

    def test_rejects_refiner_that_returns_same_revision(self):
        callbacks = self.callbacks()
        solve, estimate, _, validate, fingerprint, quantity = callbacks[:6]
        with self.assertRaisesRegex(RuntimeError, "distinct mesh revision"):
            run_thermal_mesh_adaptation(
                self.initial, solve, estimate, lambda mesh, result, index: mesh,
                validate, fingerprint, quantity,
                ThermalAdaptationConfig(maximum_refinements=1))

    def test_rejects_nonfinite_quantity_and_estimator(self):
        callbacks = self.callbacks()
        solve, estimate, refine, validate, fingerprint, _ = callbacks[:6]
        with self.assertRaisesRegex(ValueError, "Quantity of interest"):
            run_thermal_mesh_adaptation(
                self.initial, solve, estimate, refine, validate, fingerprint,
                lambda result: float("nan"))
        def bad_estimate(mesh, result):
            return {"total_estimator": float("inf"), "marked_element_tags": [1]}
        with self.assertRaisesRegex(ValueError, "estimator must be finite"):
            run_thermal_mesh_adaptation(
                self.initial, solve, bad_estimate, refine, validate, fingerprint,
                lambda result: 1.0)

    def test_rejects_invalid_callbacks_and_configuration(self):
        with self.assertRaises(TypeError):
            run_thermal_mesh_adaptation({}, None, lambda *_: None, lambda *_: None,
                lambda *_: None, lambda *_: "mesh", lambda *_: 1.0)
        with self.assertRaises(ValueError):
            ThermalAdaptationConfig(maximum_refinements=-1)
        with self.assertRaises(ValueError):
            ThermalAdaptationConfig(target_estimator=-1.0)
        with self.assertRaises(ValueError):
            ThermalAdaptationConfig(maximum_relative_quantity_change=0.0)

    def test_rejects_unaccepted_solver_status(self):
        callbacks = self.callbacks()
        _, estimate, refine, validate, fingerprint, quantity = callbacks[:6]
        with self.assertRaisesRegex(RuntimeError, "accepted simulation status"):
            run_thermal_mesh_adaptation(
                self.initial, lambda mesh: {"status": "failed"},
                estimate, refine, validate, fingerprint, quantity)


if __name__ == "__main__":
    unittest.main()
