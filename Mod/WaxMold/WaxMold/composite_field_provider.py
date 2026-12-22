"""Composite field-data transfer provider for mixed MSH associations.

Combines explicitly selected P1 NodeData interpolation, conservative
piecewise-constant ElementData density remapping, and caller-supplied
ElementNodeData transfer. Every source dataset must be handled exactly once.
"""

from .conservative_tetra_remap import conservative_remap_element_density
from .linear_nodal_remap import interpolate_nodal_dataset
from .nodal_l2_projection import project_nodal_l2


def make_composite_field_provider(nodal_dataset_keys=(),
                                  l2_projection_dataset_keys=(),
                                  conservative_density_dataset_keys=(),
                                  element_node_transfer=None,
                                  barycentric_tolerance=1e-10,
                                  value_tolerance=1e-10,
                                  determinant_tolerance=1e-14,
                                  coordinate_tolerance=0.0,
                                  coverage_relative_tolerance=1e-8,
                                  coverage_absolute_tolerance=0.0):
    """Compose the supported operators for a mixed-association MSH artifact.

    ``element_node_transfer`` is a mapping of dataset_key to callable. Each
    callable receives ``dataset`` and the complete stitch-provider keyword
    context and must return values keyed by every inserted element tag. This
    deliberately leaves discontinuous element-local physics to a solver-aware
    implementation rather than inventing a generic interpolation.
    """
    nodal_keys = tuple(nodal_dataset_keys)
    l2_keys = tuple(l2_projection_dataset_keys)
    density_keys = tuple(conservative_density_dataset_keys)
    if any(not isinstance(key, str) or not key for key in nodal_keys + l2_keys + density_keys):
        raise ValueError("Dataset keys must be non-empty strings.")
    if (len(set(nodal_keys)) != len(nodal_keys) or len(set(l2_keys)) != len(l2_keys)
            or len(set(density_keys)) != len(density_keys)):
        raise ValueError("Duplicate dataset keys are not allowed.")
    if (set(nodal_keys).intersection(l2_keys) or set(nodal_keys).intersection(density_keys)
            or set(l2_keys).intersection(density_keys)):
        raise ValueError("A dataset cannot use two transfer operators.")
    element_node_transfer = dict(element_node_transfer or {})
    if any(not isinstance(key, str) or not key or not callable(callback)
           for key, callback in element_node_transfer.items()):
        raise ValueError("ElementNodeData transfer entries must map dataset keys to callables.")
    configured = set(nodal_keys) | set(l2_keys) | set(density_keys) | set(element_node_transfer)
    if not configured:
        raise ValueError("At least one dataset transfer operator must be configured.")

    def provider(**kwargs):
        datasets = tuple(kwargs.get("datasets", ()))
        by_key = {dataset.dataset_key: dataset for dataset in datasets}
        if len(by_key) != len(datasets):
            raise ValueError("Source contains duplicate field dataset identities.")
        if set(by_key) != configured:
            missing = sorted(set(by_key) - configured)
            extra = sorted(configured - set(by_key))
            raise ValueError("Composite provider dataset coverage mismatch; unhandled={}, absent={}".format(missing, extra))
        if any(by_key[key].section != "NodeData" for key in nodal_keys):
            raise ValueError("P1 interpolation keys must identify NodeData datasets.")
        if any(by_key[key].section != "NodeData" for key in l2_keys):
            raise ValueError("L2 projection keys must identify NodeData datasets.")
        if any(by_key[key].section != "ElementData" for key in density_keys):
            raise ValueError("Conservative density keys must identify ElementData datasets.")
        if any(by_key[key].section != "ElementNodeData" for key in element_node_transfer):
            raise ValueError("Custom local transfer keys must identify ElementNodeData datasets.")

        inserted_nodes = set(kwargs["inserted_node_tags"])
        inserted_elements = set(kwargs["inserted_element_tags"])
        source_elements = kwargs["source_elements"]
        inserted_node_values = {}
        inserted_element_values = {}
        inserted_element_node_values = {}
        nodal_reports = {}
        l2_reports = {}
        remap_reports = {}

        for key in nodal_keys:
            values, report = interpolate_nodal_dataset(
                by_key[key], inserted_nodes, kwargs["source_nodes"],
                source_elements, kwargs["merged_nodes"],
                barycentric_tolerance=barycentric_tolerance,
                value_tolerance=value_tolerance,
                determinant_tolerance=determinant_tolerance)
            inserted_node_values[key] = values
            nodal_reports[key] = report.to_dict()

        retained_elements = set(kwargs["retained_element_tags"])
        affected_tags = set(source_elements) - retained_elements
        affected_source_elements = {tag: source_elements[tag] for tag in affected_tags}
        inserted_element_map = {
            tag: kwargs["merged_elements"][tag] for tag in inserted_elements
        }
        target_region_nodes = set(node for cell in inserted_element_map.values() for node in cell)
        constrained_region_nodes = target_region_nodes - inserted_nodes
        for key in l2_keys:
            projected, report = project_nodal_l2(
                by_key[key], inserted_nodes, kwargs["source_nodes"],
                affected_source_elements, kwargs["merged_nodes"], inserted_element_map,
                constrained_node_tags=constrained_region_nodes)
            inserted_node_values[key] = projected
            l2_reports[key] = report.to_dict()

        for key in density_keys:
            report = conservative_remap_element_density(
                by_key[key], affected_tags, inserted_elements,
                kwargs["source_nodes"], source_elements,
                kwargs["merged_nodes"], kwargs["merged_elements"],
                coordinate_tolerance=coordinate_tolerance,
                coverage_relative_tolerance=coverage_relative_tolerance,
                coverage_absolute_tolerance=coverage_absolute_tolerance)
            inserted_element_values[key] = report.inserted_element_values
            remap_reports[key] = report.to_dict()

        for key, callback in element_node_transfer.items():
            values = callback(dataset=by_key[key], **kwargs)
            if not isinstance(values, dict) or set(int(tag) for tag in values) != inserted_elements:
                raise ValueError("ElementNodeData callback must exactly cover inserted element tags for {}.".format(key))
            inserted_element_node_values[key] = values

        return {
            "inserted_node_values": inserted_node_values,
            "inserted_element_values": inserted_element_values,
            "inserted_element_node_values": inserted_element_node_values,
            "nodal_interpolation_reports": nodal_reports,
            "nodal_l2_projection_reports": l2_reports,
            "conservative_remap_reports": remap_reports,
        }

    return provider
