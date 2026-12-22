"""Richardson-style verification for independent thermal refinement studies.

This module evaluates three user-supplied QoI values from coarse, medium and
fine runs. It does not generate meshes, run the solver, or certify physical
accuracy. Spatial and temporal studies must be performed separately.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class ThermalConvergenceReport:
    quantity_name: str
    unit: str
    refinement_axis: str
    refinement_ratio: float
    coarse_value: float
    medium_value: float
    fine_value: float
    observed_order: float
    extrapolated_value: float
    absolute_gci: float
    relative_gci_percent: float
    safety_factor: float
    status: str

    def to_dict(self):
        return {
            "quantity_name": self.quantity_name,
            "unit": self.unit,
            "refinement_axis": self.refinement_axis,
            "refinement_ratio": self.refinement_ratio,
            "values_coarse_to_fine": [self.coarse_value, self.medium_value, self.fine_value],
            "observed_order": self.observed_order,
            "extrapolated_value": self.extrapolated_value,
            "absolute_gci": self.absolute_gci,
            "relative_gci_percent": self.relative_gci_percent,
            "safety_factor": self.safety_factor,
            "status": self.status,
            "evidence_level": "numerical_refinement_screening_not_physical_validation",
        }


def assess_thermal_convergence(coarse_value, medium_value, fine_value,
                               refinement_ratio, quantity_name, unit,
                               refinement_axis="spatial", safety_factor=1.25):
    """Assess a scalar QoI using three equally-ratio-refined runs.

    Values are ordered coarse -> medium -> fine. refinement_ratio describes
    reduction in characteristic mesh size or time step between adjacent
    levels (e.g. 2 means h, or dt, is halved each level).
    """
    if refinement_axis not in ("spatial", "temporal"):
        raise ValueError("refinement_axis must be 'spatial' or 'temporal'.")
    if not isinstance(quantity_name, str) or not quantity_name.strip():
        raise ValueError("quantity_name must be non-empty.")
    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("unit must be non-empty.")
    values = tuple(float(v) for v in (coarse_value, medium_value, fine_value))
    if not all(math.isfinite(v) for v in values):
        raise ValueError("All refinement QoI values must be finite.")
    ratio = float(refinement_ratio)
    factor = float(safety_factor)
    if not math.isfinite(ratio) or ratio <= 1.0:
        raise ValueError("refinement_ratio must be finite and greater than one.")
    if not math.isfinite(factor) or factor < 1.0 or factor > 3.0:
        raise ValueError("safety_factor must be finite and within [1, 3].")
    coarse, medium, fine = values
    delta_coarse_medium = coarse - medium
    delta_medium_fine = medium - fine
    scale = max(abs(coarse), abs(medium), abs(fine), 1.0)
    noise_floor = 1e-14 * scale
    if abs(delta_coarse_medium) <= noise_floor or abs(delta_medium_fine) <= noise_floor:
        raise ValueError("Refinement differences are too small to estimate observed order.")
    if delta_coarse_medium * delta_medium_fine <= 0.0:
        raise ValueError("Refinement is oscillatory or non-monotonic; Richardson extrapolation is unsafe.")
    order = math.log(abs(delta_coarse_medium / delta_medium_fine)) / math.log(ratio)
    if not math.isfinite(order) or order <= 0.0:
        raise ValueError("Observed convergence order is not positive.")
    denominator = ratio ** order - 1.0
    extrapolated = fine + (fine - medium) / denominator
    absolute_gci = factor * abs(fine - medium) / denominator
    relative_gci = (100.0 * absolute_gci / abs(fine)) if abs(fine) > noise_floor else None
    return ThermalConvergenceReport(
        quantity_name.strip(), unit.strip(), refinement_axis, ratio,
        coarse, medium, fine, order, extrapolated, absolute_gci,
        relative_gci, factor, "asymptotic_monotonic_refinement_observed")
