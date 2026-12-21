"""Separate wax-pattern and alloy casting shrinkage parameters.

Values are deliberately unset: users must enter calibrated values for their process.
"""
import FreeCAD as App


def scaled_vector(vector, factor):
    return App.Vector(vector.x * factor, vector.y * factor, vector.z * factor)


def linear_scale_factor(shrinkage_percent):
    value = float(shrinkage_percent)
    if value < 0.0 or value >= 100.0:
        raise ValueError("Shrinkage must be in the range 0 <= percent < 100.")
    return 1.0 / (1.0 - value / 100.0)


def apply_linear_shrinkage(shape, shrinkage_percent, center=None):
    """Return a uniformly scaled copy for a user-calibrated linear shrinkage value."""
    if shape is None or shape.isNull():
        raise ValueError("A non-null shape is required.")
    factor = linear_scale_factor(shrinkage_percent)
    if center is None:
        center = shape.BoundBox.Center
    result = shape.copy()
    matrix = App.Matrix()
    matrix.scale(factor, factor, factor)
    matrix.move(App.Vector(center.x * (1.0 - factor),
                           center.y * (1.0 - factor),
                           center.z * (1.0 - factor)))
    result = result.transformGeometry(matrix)
    return result
