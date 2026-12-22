"""Explicit conservation-balance audits for solver-field remapping.

The module checks element-integrated quantities supplied by a solver-aware
provider. It does not derive physical integrals from raw nodal values.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class FieldConservationSpec:
    dataset_key: str
    quantity: str
    unit: str
    integration_method: str
    absolute_tolerance: float = 0.0
    relative_tolerance: float = 1e-8

    def __post_init__(self):
        for name in ("dataset_key", "quantity", "unit", "integration_method"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise ValueError(name + " must be a non-empty string.")
        for name in ("absolute_tolerance", "relative_tolerance"):
            value = float(getattr(self, name))
            if not math.isfinite(value) or value < 0:
                raise ValueError(name + " must be finite and non-negative.")
            object.__setattr__(self, name, value)


def _normalize_integrals(values, expected_tags, component_count, label):
    if not isinstance(values, dict):
        raise TypeError(label + " must be a tag-to-vector mapping.")
    normalized = {}
    for raw_tag, raw_vector in values.items():
        tag = int(raw_tag)
        if tag <= 0 or tag in normalized:
            raise ValueError(label + " contains invalid or duplicate element tags.")
        vector = tuple(float(value) for value in raw_vector)
        if len(vector) != component_count or not all(math.isfinite(value) for value in vector):
            raise ValueError(label + " contains malformed or non-finite integral vectors.")
        normalized[tag] = vector
    if set(normalized) != set(expected_tags):
        raise ValueError(label + " must exactly cover the expected element tags.")
    return normalized


def audit_field_conservation(specs, source_element_tags, replacement_element_tags,
                             conservation_integrals):
    """Compare provider-integrated source and replacement quantities.

    Each dataset entry must contain source_element_integrals and
    replacement_element_integrals. These are integrated contributions, not
    point samples or element-average field values.
    """
    specs = tuple(specs or ())
    if not specs:
        if conservation_integrals:
            raise ValueError("Conservation integrals were supplied without declared specifications.")
        return tuple()
    source_tags = {int(tag) for tag in source_element_tags}
    replacement_tags = {int(tag) for tag in replacement_element_tags}
    if not source_tags or not replacement_tags or any(tag <= 0 for tag in source_tags | replacement_tags):
        raise ValueError("Conservation audit requires non-empty positive source and replacement element tags.")
    if not isinstance(conservation_integrals, dict):
        raise TypeError("conservation_integrals must be keyed by dataset_key.")
    spec_keys = [spec.dataset_key for spec in specs]
    if len(set(spec_keys)) != len(spec_keys):
        raise ValueError("Duplicate field-conservation specification dataset_key.")
    if set(conservation_integrals) != set(spec_keys):
        raise ValueError("Conservation integral datasets must exactly match declared specifications.")
    results = []
    for spec in specs:
        payload = conservation_integrals[spec.dataset_key]
        if not isinstance(payload, dict):
            raise TypeError("Conservation dataset payload must be a dictionary.")
        component_count = payload.get("component_count")
        if isinstance(component_count, bool) or not isinstance(component_count, int) or component_count <= 0:
            raise ValueError("Conservation component_count must be a positive integer.")
        source = _normalize_integrals(payload.get("source_element_integrals"), source_tags,
                                      component_count, "source_element_integrals")
        replacement = _normalize_integrals(payload.get("replacement_element_integrals"), replacement_tags,
                                            component_count, "replacement_element_integrals")
        source_total = tuple(math.fsum(source[tag][i] for tag in sorted(source))
                             for i in range(component_count))
        replacement_total = tuple(math.fsum(replacement[tag][i] for tag in sorted(replacement))
                                  for i in range(component_count))
        differences = tuple(abs(a - b) for a, b in zip(source_total, replacement_total))
        limits = tuple(spec.absolute_tolerance + spec.relative_tolerance * max(abs(a), abs(b))
                       for a, b in zip(source_total, replacement_total))
        passed = all(delta <= limit for delta, limit in zip(differences, limits))
        results.append({
            "dataset_key": spec.dataset_key, "quantity": spec.quantity, "unit": spec.unit,
            "integration_method": spec.integration_method,
            "source_element_count": len(source), "replacement_element_count": len(replacement),
            "component_count": component_count,
            "source_total": list(source_total), "replacement_total": list(replacement_total),
            "absolute_difference": list(differences), "allowed_difference": list(limits),
            "status": "balance_passed" if passed else "balance_failed",
            "evidence_level": "provider_integrated_balance_not_independently_recomputed",
        })
    failed = [item for item in results if item["status"] != "balance_passed"]
    if failed:
        raise ValueError("Conservative field transfer failed integral balance for: " +
                         ", ".join(item["quantity"] for item in failed))
    return tuple(results)
