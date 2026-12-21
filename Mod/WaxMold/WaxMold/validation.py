"""Basic geometry checks. These checks are not a substitute for DFM review."""
from .analysis import analyze_shape


def validate_shape(shape):
    data = analyze_shape(shape)
    issues = []
    warnings = []

    if not data["is_valid"]:
        issues.append("OpenCascade reports an invalid shape.")
    if data["solids"] == 0:
        issues.append("No solid found; a closed solid is normally required for cavity generation.")
    elif data["solids"] > 1:
        warnings.append("Multiple solids found. Confirm that all bodies are intended.")
    if data["volume"] <= 0:
        issues.append("Shape volume is zero or negative.")
    if min(data["bbox"]["xlen"], data["bbox"]["ylen"], data["bbox"]["zlen"]) <= 1e-7:
        issues.append("One or more bounding-box dimensions are effectively zero.")
    if not issues and not warnings:
        warnings.append("Basic checks passed. Draft, undercuts, parting, wall thickness and manufacturability have not been evaluated.")

    return {"analysis": data, "issues": issues, "warnings": warnings}
