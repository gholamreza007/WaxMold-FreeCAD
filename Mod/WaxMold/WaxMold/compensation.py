"""Separate wax-tooling and alloy-casting dimensional compensation.

The model assumes two sequential linear contractions:
tool cavity -> wax pattern -> final metal casting.
Real processes may require directional or empirical calibration.
"""
from .shrinkage import linear_scale_factor


def compensation_factors(wax_shrinkage_percent, alloy_shrinkage_percent):
    wax_factor = linear_scale_factor(wax_shrinkage_percent)
    alloy_factor = linear_scale_factor(alloy_shrinkage_percent)
    return {
        "wax_tool_to_pattern": wax_factor,
        "alloy_pattern_to_casting": alloy_factor,
        "combined_tool_to_final_casting": wax_factor * alloy_factor,
    }


def required_tool_dimension(final_cast_dimension,
                            wax_shrinkage_percent,
                            alloy_shrinkage_percent):
    target = float(final_cast_dimension)
    if target <= 0:
        raise ValueError("Final casting dimension must be greater than zero.")
    factors = compensation_factors(
        wax_shrinkage_percent, alloy_shrinkage_percent)
    return target * factors["combined_tool_to_final_casting"]
