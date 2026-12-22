"""Solver-neutral orchestration for spatially adaptive thermal studies.

The controller coordinates solve -> estimate -> validate/refine -> re-solve.
It does not invent a remeshing algorithm or promote unvalidated physics to a
validated prediction. Concrete FreeCAD/Gmsh adapters are injected explicitly.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class ThermalAdaptationConfig:
    maximum_refinements: int = 3
    target_estimator: float = 0.0
    maximum_relative_quantity_change: float = 1e-3
    require_estimator_reduction: bool = True

    def __post_init__(self):
        if (isinstance(self.maximum_refinements, bool)
                or not isinstance(self.maximum_refinements, int)
                or self.maximum_refinements < 0):
            raise ValueError("maximum_refinements must be a non-negative integer.")
        target = float(self.target_estimator)
        change = float(self.maximum_relative_quantity_change)
        if not math.isfinite(target) or target < 0.0:
            raise ValueError("target_estimator must be finite and non-negative.")
        if not math.isfinite(change) or change <= 0.0:
            raise ValueError("maximum_relative_quantity_change must be finite and positive.")
        if not isinstance(self.require_estimator_reduction, bool):
            raise TypeError("require_estimator_reduction must be boolean.")
        object.__setattr__(self, "target_estimator", target)
        object.__setattr__(self, "maximum_relative_quantity_change", change)


@dataclass(frozen=True)
class ThermalAdaptationReport:
    status: str
    iterations: tuple
    refinement_count: int
    final_mesh_fingerprint: str
    warnings: tuple

    def to_dict(self):
        return {
            "status": self.status,
            "iterations": [dict(item) for item in self.iterations],
            "refinement_count": self.refinement_count,
            "final_mesh_fingerprint": self.final_mesh_fingerprint,
            "warnings": list(self.warnings),
            "evidence": "orchestrated_spatial_adaptation_not_physical_validation",
        }


def _field(value, name):
    if isinstance(value, dict):
        if name not in value:
            raise ValueError("Callback result is missing required field: " + name)
        return value[name]
    if not hasattr(value, name):
        raise ValueError("Callback result is missing required field: " + name)
    return getattr(value, name)


def _fingerprint(value):
    result = str(value).strip()
    if not result:
        raise ValueError("Mesh fingerprint must be a non-empty stable identifier.")
    return result


def run_thermal_mesh_adaptation(initial_mesh, solve, estimate, refine,
                                validate_mesh, mesh_fingerprint,
                                quantity_of_interest,
                                config=None):
    """Run a bounded spatial-adaptation study using explicit callbacks.

    Callback contracts:
      solve(mesh) -> mapping/object with status and a solver result
      estimate(mesh, solver_result) -> total_estimator and marked_element_tags
      refine(mesh, estimator_result, iteration_index) -> a new mesh object
      validate_mesh(new_mesh) -> mapping/object with passed == True
      mesh_fingerprint(mesh) -> stable checksum/revision identity string
      quantity_of_interest(solver_result) -> finite scalar

    The source mesh must remain unchanged during refinement. The validator is
    mandatory and must independently validate the produced mesh artifact.
    This orchestration layer does not itself certify that validator.
    """
    callbacks = (solve, estimate, refine, validate_mesh,
                 mesh_fingerprint, quantity_of_interest)
    if any(not callable(callback) for callback in callbacks):
        raise TypeError("All thermal adaptation callbacks must be callable.")
    config = config or ThermalAdaptationConfig()
    if not isinstance(config, ThermalAdaptationConfig):
        raise TypeError("config must be ThermalAdaptationConfig.")

    mesh = initial_mesh
    current_fingerprint = _fingerprint(mesh_fingerprint(mesh))
    history = []
    previous_quantity = None
    previous_estimator = None
    refinement_count = 0
    warnings = [
        "Spatial adaptation is only as trustworthy as the injected solver, estimator, remesher and independent mesh validator.",
        "A converged quantity of interest does not establish material-model or physical validity.",
    ]

    for iteration_index in range(config.maximum_refinements + 1):
        solved = solve(mesh)
        solver_status = str(_field(solved, "status"))
        if solver_status not in ("computed_unvalidated", "simulation_completed"):
            raise RuntimeError("Thermal solve did not return an accepted simulation status: "
                               + solver_status)
        solver_result = (solved.get("result") if isinstance(solved, dict)
                         and "result" in solved else solved)
        quantity = float(quantity_of_interest(solver_result))
        if not math.isfinite(quantity):
            raise ValueError("Quantity of interest must be finite.")

        estimated = estimate(mesh, solver_result)
        estimator_value = float(_field(estimated, "total_estimator"))
        marked = tuple(int(tag) for tag in _field(estimated, "marked_element_tags"))
        if not math.isfinite(estimator_value) or estimator_value < 0.0:
            raise ValueError("Spatial estimator must be finite and non-negative.")
        if any(tag <= 0 for tag in marked) or len(set(marked)) != len(marked):
            raise ValueError("Marked element tags must be unique positive integers.")

        relative_change = None
        if previous_quantity is not None:
            scale = max(abs(quantity), abs(previous_quantity), 1e-30)
            relative_change = abs(quantity - previous_quantity) / scale

        entry = {
            "iteration": iteration_index,
            "mesh_fingerprint": current_fingerprint,
            "solver_status": solver_status,
            "quantity_of_interest": quantity,
            "relative_quantity_change": relative_change,
            "total_estimator": estimator_value,
            "marked_element_count": len(marked),
            "marked_element_tags": list(marked),
        }
        history.append(entry)

        if estimator_value <= config.target_estimator:
            status = "target_estimator_met"
            break
        if (relative_change is not None
                and relative_change <= config.maximum_relative_quantity_change
                and (not config.require_estimator_reduction
                     or previous_estimator is None
                     or estimator_value < previous_estimator)):
            status = "quantity_and_estimator_converged"
            break
        if not marked:
            status = "stopped_no_elements_marked"
            warnings.append("Estimator exceeded target but supplied no marked elements.")
            break
        if iteration_index >= config.maximum_refinements:
            status = "maximum_refinements_reached"
            break

        source_fingerprint = current_fingerprint
        new_mesh = refine(mesh, estimated, iteration_index)
        after_refine_fingerprint = _fingerprint(mesh_fingerprint(mesh))
        if after_refine_fingerprint != source_fingerprint:
            raise RuntimeError("Refinement callback mutated the source mesh artifact.")
        new_fingerprint = _fingerprint(mesh_fingerprint(new_mesh))
        if new_fingerprint == source_fingerprint:
            raise RuntimeError("Refinement did not produce a distinct mesh revision.")
        validation = validate_mesh(new_mesh)
        if _field(validation, "passed") is not True:
            raise RuntimeError("Refined mesh failed independent validation.")
        mesh = new_mesh
        current_fingerprint = new_fingerprint
        previous_quantity = quantity
        previous_estimator = estimator_value
        refinement_count += 1
    else:
        status = "maximum_refinements_reached"

    return ThermalAdaptationReport(
        status, tuple(history), refinement_count, current_fingerprint,
        tuple(warnings),
    )
