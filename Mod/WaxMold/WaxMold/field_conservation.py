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


_LENGTH_TO_METRES = {"m": 1.0, "cm": 1e-2, "mm": 1e-3, "um": 1e-6, "in": 0.0254}


def _element_constant_density_integrals(dataset, element_tags, elements, nodes, coordinate_unit):
    if dataset.section != "ElementData":
        raise ValueError("element_constant_volume_density requires an ElementData dataset.")
    if coordinate_unit not in _LENGTH_TO_METRES:
        raise ValueError("Unsupported coordinate unit for volume integration.")
    if not isinstance(elements, dict) or not isinstance(nodes, dict):
        raise TypeError("Element and node geometry manifests must be dictionaries.")
    scale = _LENGTH_TO_METRES[coordinate_unit] ** 3
    result = {}
    for raw_tag in element_tags:
        tag = int(raw_tag)
        if tag not in elements or tag not in dataset.values:
            raise ValueError("ElementData or geometry is missing a required integration element.")
        cell = tuple(int(node) for node in elements[tag])
        if len(cell) != 4:
            raise NotImplementedError("Built-in density integration supports linear tetrahedra only.")
        try:
            p0, p1, p2, p3 = (tuple(float(v) for v in nodes[node]) for node in cell)
        except (KeyError, TypeError, ValueError):
            raise ValueError("Tetrahedron references missing or malformed node coordinates.")
        if any(len(point) != 3 or not all(math.isfinite(v) for v in point)
               for point in (p0, p1, p2, p3)):
            raise ValueError("Tetrahedron contains invalid node coordinates.")
        a = tuple(p1[i] - p0[i] for i in range(3))
        b = tuple(p2[i] - p0[i] for i in range(3))
        c = tuple(p3[i] - p0[i] for i in range(3))
        determinant = (a[0] * (b[1] * c[2] - b[2] * c[1])
                       - a[1] * (b[0] * c[2] - b[2] * c[0])
                       + a[2] * (b[0] * c[1] - b[1] * c[0]))
        volume_m3 = abs(determinant) * scale / 6.0
        if not math.isfinite(volume_m3) or volume_m3 <= 0:
            raise ValueError("Cannot integrate a degenerate tetrahedron.")
        values = dataset.values[tag]
        result[tag] = tuple(value * volume_m3 for value in values)
    return result

def audit_field_conservation(specs, source_element_tags, replacement_element_tags,
                             conservation_integrals=None, source_datasets=None, merged_datasets=None,
                             source_nodes=None, source_elements=None, merged_nodes=None,
                             merged_elements=None, coordinate_unit=None):
    """Compare integrated quantities on removed and replacement cells.

    The built-in ``element_constant_volume_density`` method independently
    integrates ElementData values over linear tetrahedron volumes in m^3.
    Other methods consume explicit per-element integrated contributions from
    a solver-aware provider and are identified as provider evidence.
    """
    specs = tuple(specs or ())
    conservation_integrals = conservation_integrals or {}
    if not specs:
        if conservation_integrals:
            raise ValueError("Conservation integrals were supplied without declared specifications.")
        return tuple()
    source_tags = {int(tag) for tag in source_element_tags}
    replacement_tags = {int(tag) for tag in replacement_element_tags}
    if not source_tags or not replacement_tags or any(tag <= 0 for tag in source_tags | replacement_tags):
        raise ValueError("Conservation audit requires non-empty positive source and replacement element tags.")
    spec_keys = [spec.dataset_key for spec in specs]
    if len(set(spec_keys)) != len(spec_keys):
        raise ValueError("Duplicate field-conservation specification dataset_key.")
    built_in = [spec for spec in specs if spec.integration_method == "element_constant_volume_density"]
    provider_specs = [spec for spec in specs if spec.integration_method != "element_constant_volume_density"]
    provider_keys = {spec.dataset_key for spec in provider_specs}
    if not isinstance(conservation_integrals, dict) or set(conservation_integrals) != provider_keys:
        raise ValueError("Provider conservation integral datasets must exactly match non-built-in specifications.")
    source_map = {item.dataset_key: item for item in (source_datasets or ())}
    merged_map = {item.dataset_key: item for item in (merged_datasets or ())}
    results = []
    for spec in specs:
        if spec.integration_method == "element_constant_volume_density":
            if spec.dataset_key not in source_map or spec.dataset_key not in merged_map:
                raise ValueError("Built-in conservation specification references a missing field dataset.")
            source = _element_constant_density_integrals(
                source_map[spec.dataset_key], source_tags, source_elements or {},
                source_nodes or {}, coordinate_unit)
            replacement = _element_constant_density_integrals(
                merged_map[spec.dataset_key], replacement_tags, merged_elements or {},
                merged_nodes or {}, coordinate_unit)
            evidence_level = "independent_element_constant_volume_integration"
        else:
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
            evidence_level = "provider_integrated_balance_not_independently_recomputed"
        component_counts = {len(vector) for vector in tuple(source.values()) + tuple(replacement.values())}
        if len(component_counts) != 1:
            raise ValueError("Source and replacement integral component counts differ.")
        component_count = next(iter(component_counts))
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
            "evidence_level": evidence_level,
        })
    failed = [item for item in results if item["status"] != "balance_passed"]
    if failed:
        raise ValueError("Conservative field transfer failed integral balance for: " +
                         ", ".join(item["quantity"] for item in failed))
    return tuple(results)
