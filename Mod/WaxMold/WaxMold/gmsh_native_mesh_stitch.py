"""Gmsh-native local tetrahedral mesh replacement.

The source MSH is opened as a Gmsh model, selected volume elements are removed,
replacement tetrahedra are inserted on the same volume entity, and Gmsh writes
the result. This preserves the source model's other mesh entities and physical
group definitions instead of reconstructing a lossy MSH file.
"""
from dataclasses import dataclass
import hashlib
import math
import os
import tempfile

from .gmsh_model_session import GmshModelSession
from .gmsh_msh_reader import GmshMshConnectivityReader
from .mesh_geometry_quality import validate_tetrahedral_geometry
from .tetrahedron_intersection import find_positive_volume_overlap_pairs
from .mesh_surface_deviation import measure_symmetric_surface_deviation
from .mesh_whole_audit import audit_whole_mesh_repair
from .msh_field_data import (read_msh_field_data, merge_msh_field_data,
                             replace_msh_field_sections,
                             validate_element_node_data_connectivity)
from .field_conservation import audit_field_conservation
from .gmsh_mesh_artifact import read_tetra_mesh


@dataclass(frozen=True)
class GmshNativeStitchReport:
    output_mesh_uri: str
    output_mesh_checksum_sha256: str
    coordinate_unit: str
    source_element_count: int
    removed_element_count: int
    replacement_element_count: int
    merged_element_count: int
    merged_node_count: int
    interface_face_count: int
    inserted_node_count: int
    minimum_replacement_volume: float
    maximum_replacement_aspect_ratio: float
    replacement_inverted_element_count: int
    replacement_degenerate_element_count: int
    replacement_overlap_pair_count: int
    minimum_volume_threshold: float
    maximum_aspect_ratio_threshold: float
    cad_surface_deviation: dict
    cad_deviation_limit: float
    whole_mesh_audit: dict
    field_data_manifest: tuple
    field_remap_reports: tuple
    nodal_interpolation_reports: tuple
    nodal_l2_projection_reports: tuple
    field_conservation_audit: tuple
    physical_groups_before: tuple
    physical_groups_after: tuple
    non_volume_elements_before: tuple
    non_volume_elements_after: tuple
    physical_group_elements_before: tuple
    physical_group_elements_after: tuple
    status: str
    warnings: tuple

    def to_dict(self):
        return {
            "output_mesh_uri": self.output_mesh_uri,
            "output_mesh_checksum_sha256": self.output_mesh_checksum_sha256,
            "coordinate_unit": self.coordinate_unit,
            "source_element_count": self.source_element_count,
            "removed_element_count": self.removed_element_count,
            "replacement_element_count": self.replacement_element_count,
            "merged_element_count": self.merged_element_count,
            "merged_node_count": self.merged_node_count,
            "interface_face_count": self.interface_face_count,
            "inserted_node_count": self.inserted_node_count,
            "minimum_replacement_volume": self.minimum_replacement_volume,
            "maximum_replacement_aspect_ratio": self.maximum_replacement_aspect_ratio,
            "replacement_inverted_element_count": self.replacement_inverted_element_count,
            "replacement_degenerate_element_count": self.replacement_degenerate_element_count,
            "replacement_overlap_pair_count": self.replacement_overlap_pair_count,
            "minimum_volume_threshold": self.minimum_volume_threshold,
            "maximum_aspect_ratio_threshold": self.maximum_aspect_ratio_threshold,
            "cad_surface_deviation": self.cad_surface_deviation,
            "cad_deviation_limit": self.cad_deviation_limit,
            "whole_mesh_audit": self.whole_mesh_audit,
            "field_data_manifest": [dict(x) for x in self.field_data_manifest],
            "field_remap_reports": [dict(x) for x in self.field_remap_reports],
            "nodal_interpolation_reports": [dict(x) for x in self.nodal_interpolation_reports],
            "nodal_l2_projection_reports": [dict(x) for x in self.nodal_l2_projection_reports],
            "field_conservation_audit": [dict(x) for x in self.field_conservation_audit],
            "physical_groups_before": [list(x) for x in self.physical_groups_before],
            "physical_groups_after": [list(x) for x in self.physical_groups_after],
            "non_volume_elements_before": [list(x) for x in self.non_volume_elements_before],
            "non_volume_elements_after": [list(x) for x in self.non_volume_elements_after],
            "physical_group_elements_before": [list(x) for x in self.physical_group_elements_before],
            "physical_group_elements_after": [list(x) for x in self.physical_group_elements_after],
            "status": self.status,
            "warnings": list(self.warnings),
        }


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _physical_group_manifest(gmsh):
    result = []
    for dim, tag in sorted(gmsh.model.getPhysicalGroups()):
        name = str(gmsh.model.getPhysicalName(dim, tag))
        entities = tuple(sorted(int(v) for v in
                                gmsh.model.getEntitiesForPhysicalGroup(dim, tag)))
        result.append((int(dim), int(tag), name, entities))
    return tuple(result)


def _non_volume_element_manifest(gmsh):
    records = []
    for dim in (0, 1, 2):
        for _, entity in sorted(gmsh.model.getEntities(dim)):
            kinds, tag_blocks, node_blocks = gmsh.model.mesh.getElements(dim, entity)
            if not (len(kinds) == len(tag_blocks) == len(node_blocks)):
                raise ValueError('Inconsistent lower-dimensional element blocks.')
            for kind, tags, flat_nodes in zip(kinds, tag_blocks, node_blocks):
                tags = tuple(int(v) for v in tags)
                flat_nodes = tuple(int(v) for v in flat_nodes)
                if not tags: continue
                if len(flat_nodes) % len(tags): raise ValueError('Malformed lower-dimensional connectivity.')
                width = len(flat_nodes) // len(tags)
                for index, tag in enumerate(tags):
                    if tag <= 0: raise ValueError('Invalid lower-dimensional element tag.')
                    records.append((int(dim), int(entity), int(kind), tag, flat_nodes[index * width:(index + 1) * width]))
    return tuple(sorted(records))

def _physical_element_manifest(gmsh):
    records = []
    for dim, tag in sorted(gmsh.model.getPhysicalGroups()):
        if dim == 3:
            continue  # Volume membership is entity-based; replacement tags are expected to change.
        kinds, tag_blocks, _ = gmsh.model.mesh.getElementsForPhysicalGroup(dim, tag)
        if len(kinds) != len(tag_blocks): raise ValueError('Inconsistent physical-group element blocks.')
        members = tuple(sorted((int(kind), int(etag)) for kind, block in zip(kinds, tag_blocks) for etag in block))
        records.append((int(dim), int(tag), members))
    return tuple(records)

def _node_map(gmsh):
    tags, coordinates, _ = gmsh.model.mesh.getNodes()
    if len(coordinates) != 3 * len(tags):
        raise ValueError("Gmsh returned inconsistent global node coordinates.")
    result = {}
    for index, tag in enumerate(tags):
        xyz = tuple(float(v) for v in coordinates[3 * index:3 * index + 3])
        if int(tag) <= 0 or not all(math.isfinite(v) for v in xyz):
            raise ValueError("Source model contains an invalid node.")
        result[int(tag)] = xyz
    return result


def _volume_elements(gmsh):
    by_entity = {}
    all_elements = {}
    for dim, entity in gmsh.model.getEntities(3):
        types, tag_blocks, node_blocks = gmsh.model.mesh.getElements(3, entity)
        for kind, tags, flat_nodes in zip(types, tag_blocks, node_blocks):
            kind = int(kind)
            if kind != 4:
                raise NotImplementedError(
                    "Native local stitching currently requires linear tetrahedra; "
                    "found 3D element type {}.".format(kind))
            width = 4
            if len(flat_nodes) != len(tags) * width:
                raise ValueError("Gmsh returned inconsistent tetrahedral connectivity.")
            cells = {}
            for i, element_tag in enumerate(tags):
                tag = int(element_tag)
                cell = tuple(int(v) for v in flat_nodes[i * width:(i + 1) * width])
                if tag <= 0 or tag in all_elements:
                    raise ValueError("Source model contains duplicate/invalid tetrahedron tags.")
                cells[tag] = (kind, cell)
                all_elements[tag] = (int(entity), kind, cell)
            by_entity.setdefault(int(entity), {}).update(cells)
    if not all_elements:
        raise ValueError("Source Gmsh model contains no tetrahedral volume elements.")
    return by_entity, all_elements


def _corner_connectivity(elements):
    return {tag: cell[:4] for tag, (_, cell) in elements.items()}


def _boundary_faces(elements):
    incidence = {}
    local = ((0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3))
    for cell in elements.values():
        corners = cell[:4]
        for face_indices in local:
            face = tuple(corners[i] for i in face_indices)
            incidence.setdefault(tuple(sorted(face)), 0)
            incidence[tuple(sorted(face))] += 1
    nonmanifold = [face for face, count in incidence.items() if count > 2]
    if nonmanifold:
        raise ValueError("Source or merged model contains nonmanifold tetrahedral faces.")
    return {face for face, count in incidence.items() if count == 1}


def stitch_with_gmsh(gmsh_module, source_mesh_uri, replacement_mesh_uri,
                     output_mesh_uri, affected_element_tags, interface_faces,
                     shell_triangles, coordinate_tolerance=1e-9,
                     coordinate_unit="mm", minimum_replacement_volume=0.0,
                     maximum_replacement_aspect_ratio=None,
                     cad_surface_triangles=None, maximum_cad_deviation=None,
                     field_data_provider=None, conservation_specs=(),
                     session_factory=GmshModelSession,
                     connectivity_reader=None):
    """Replace one internal repair zone while preserving source model entities.

    Boundary nodes are matched by their original node tags and checked against
    the requested coordinate tolerance. Replacement-only nodes and all new
    element tags receive globally fresh identifiers.
    """
    if gmsh_module is None:
        raise TypeError("A Gmsh module/API instance is required.")
    if not callable(session_factory):
        raise TypeError("session_factory must be callable.")
    if connectivity_reader is None:
        connectivity_reader = GmshMshConnectivityReader()
    if not callable(connectivity_reader):
        raise TypeError("connectivity_reader must be callable.")

    source_path = os.path.abspath(os.fspath(source_mesh_uri))
    replacement_path = os.path.abspath(os.fspath(replacement_mesh_uri))
    output_path = os.path.abspath(os.fspath(output_mesh_uri))
    if output_path in (source_path, replacement_path):
        raise ValueError("Merged output must be distinct from both input artifacts.")
    if os.path.exists(output_path):
        raise FileExistsError("Refusing to overwrite merged mesh: " + output_path)
    if coordinate_unit not in ("m", "cm", "mm", "um", "in"):
        raise ValueError("Unsupported coordinate length unit.")
    tolerance = float(coordinate_tolerance)
    minimum_volume_threshold = float(minimum_replacement_volume)
    if not math.isfinite(minimum_volume_threshold) or minimum_volume_threshold < 0:
        raise ValueError("minimum_replacement_volume must be finite and non-negative.")
    if maximum_replacement_aspect_ratio is not None:
        maximum_replacement_aspect_ratio = float(maximum_replacement_aspect_ratio)
        if (not math.isfinite(maximum_replacement_aspect_ratio)
                or maximum_replacement_aspect_ratio <= 0):
            raise ValueError("maximum_replacement_aspect_ratio must be finite and positive.")
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("coordinate_tolerance must be finite and non-negative.")
    if (cad_surface_triangles is None) != (maximum_cad_deviation is None):
        raise ValueError("CAD surface triangles and maximum_cad_deviation must be supplied together.")
    if maximum_cad_deviation is not None:
        maximum_cad_deviation = float(maximum_cad_deviation)
        if not math.isfinite(maximum_cad_deviation) or maximum_cad_deviation < 0:
            raise ValueError("maximum_cad_deviation must be finite and non-negative.")
    if not os.path.isfile(source_path) or not os.path.isfile(replacement_path):
        raise FileNotFoundError("Source and replacement MSH artifacts must both exist.")

    affected = {int(tag) for tag in affected_element_tags}
    if not affected or any(tag <= 0 for tag in affected):
        raise ValueError("A non-empty set of positive affected element tags is required.")

    def normalize_faces(faces, label):
        result = set()
        for raw in faces:
            face = tuple(int(node) for node in raw)
            if len(face) != 3 or len(set(face)) != 3 or any(n <= 0 for n in face):
                raise ValueError(label + " must contain valid 3-node faces.")
            key = tuple(sorted(face))
            if key in result:
                raise ValueError(label + " contains duplicate faces.")
            result.add(key)
        return result

    interfaces = normalize_faces(interface_faces, "interface_faces")
    shell = normalize_faces(shell_triangles, "shell_triangles")
    if not interfaces or not interfaces.issubset(shell):
        raise ValueError("Every non-empty interface face must belong to the repair shell.")

    source_field_datasets = read_msh_field_data(source_path)
    conservation_specs = tuple(conservation_specs or ())
    if conservation_specs and not source_field_datasets:
        raise ValueError("Conservation specifications require source field datasets.")
    if source_field_datasets and field_data_provider is None:
        raise ValueError("Source mesh contains field data; explicit transfer provider required.")
    if field_data_provider is not None and not callable(field_data_provider):
        raise TypeError("field_data_provider must be callable.")
    replacement = _read_replacement(replacement_path)
    replacement_elements = replacement["elements"]
    replacement_nodes = replacement["nodes"]
    if any(len(cell) != 4 for cell in replacement_elements.values()):
        raise NotImplementedError("Replacement region must contain linear tetrahedra only.")
    replacement_incidence = _face_incidence(replacement_elements)
    replacement_boundary = {
        face for face, owners in replacement_incidence.items() if len(owners) == 1
    }
    if replacement_boundary != shell:
        raise ValueError("Replacement mesh boundary does not exactly match the declared repair shell.")

    output_directory = os.path.dirname(output_path)
    if not os.path.isdir(output_directory):
        raise FileNotFoundError(output_directory)
    fd, temporary_path = tempfile.mkstemp(
        prefix=".waxmold-native-stitch-", suffix=".msh", dir=output_directory)
    os.close(fd)
    os.remove(temporary_path)

    source_count = 0
    inserted_nodes = 0
    before_groups = ()
    after_groups = ()
    before_non_volume = ()
    after_non_volume = ()
    before_group_elements = ()
    after_group_elements = ()
    final_element_count = 0
    final_node_count = 0
    minimum_replacement_volume = 0.0
    maximum_observed_aspect_ratio = 0.0
    replacement_inverted_count = 0
    replacement_degenerate_count = 0
    replacement_overlap_count = 0
    cad_deviation = None
    whole_mesh_audit = None
    field_data_manifest = ()
    field_remap_reports = ()
    nodal_interpolation_reports = ()
    nodal_l2_projection_reports = ()
    field_conservation_audit = ()
    new_element_tags = []
    try:
        with session_factory(gmsh_module, name="WaxMoldNativeStitch") as _session:
            gmsh_module.open(source_path)
            before_groups = _physical_group_manifest(gmsh_module)
            before_non_volume = _non_volume_element_manifest(gmsh_module)
            before_group_elements = _physical_element_manifest(gmsh_module)
            source_nodes = _node_map(gmsh_module)
            by_entity, source_elements = _volume_elements(gmsh_module)
            validate_element_node_data_connectivity(
                source_field_datasets, {tag: item[2] for tag, item in source_elements.items()})
            source_count = len(source_elements)
            missing = affected - set(source_elements)
            if missing:
                raise ValueError("Affected element tags are absent from source model: " +
                                 repr(sorted(missing)))
            entities = {source_elements[tag][0] for tag in affected}
            if len(entities) != 1:
                raise NotImplementedError(
                    "A single local repair zone must belong to exactly one volume entity.")
            volume_entity = next(iter(entities))
            if any(source_elements[tag][1] != 4 for tag in affected):
                raise NotImplementedError("Selected source cells must be linear tetrahedra.")

            all_corner_elements = {
                tag: cell[:4] for tag, (_, _, cell) in source_elements.items()
            }
            source_incidence = _face_incidence(all_corner_elements)
            for face in interfaces:
                owners = source_incidence.get(face, [])
                selected_owners = [tag for tag in owners if tag in affected]
                retained_owners = [tag for tag in owners if tag not in affected]
                if len(owners) != 2 or len(selected_owners) != 1 or len(retained_owners) != 1:
                    raise ValueError(
                        "Each interface must separate exactly one selected and one retained source tetrahedron.")
                retained_tag = retained_owners[0]
                if source_elements[retained_tag][1] != 4:
                    raise NotImplementedError(
                        "Quadratic tetrahedra adjacent to the repair interface are not supported.")

            shell_nodes = {node for face in shell for node in face}
            if not shell_nodes.issubset(source_nodes) or not shell_nodes.issubset(replacement_nodes):
                raise ValueError("Source or replacement mesh is missing a repair-shell node.")
            for tag in shell_nodes:
                a, b = source_nodes[tag], replacement_nodes[tag]
                deviation = math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))
                if deviation > tolerance:
                    raise ValueError(
                        "Replacement shell coordinate mismatch at node {} ({} > {}).".format(
                            tag, deviation, tolerance))

            source_external_boundary = _boundary_faces({
                tag: cell[:4] for tag, (_, _, cell) in source_elements.items()
            })
            max_node_tag = max(source_nodes)
            max_element_tag = int(gmsh_module.model.mesh.getMaxElementTag())
            replacement_node_map = {}
            new_tags = []
            new_coordinates = []
            for old_tag, xyz in sorted(replacement_nodes.items()):
                if old_tag in shell_nodes:
                    replacement_node_map[old_tag] = old_tag
                else:
                    max_node_tag += 1
                    replacement_node_map[old_tag] = max_node_tag
                    new_tags.append(max_node_tag)
                    new_coordinates.extend(xyz)
            if new_tags:
                gmsh_module.model.mesh.addNodes(
                    3, volume_entity, new_tags, new_coordinates)
                inserted_nodes = len(new_tags)

            gmsh_module.model.mesh.removeElements(
                3, volume_entity, sorted(affected))

            type_groups = {}
            for _, cell in sorted(replacement_elements.items()):
                mapped = tuple(replacement_node_map[node] for node in cell)
                type_groups.setdefault(4, []).append(mapped)
            for kind, cells in sorted(type_groups.items()):
                element_tags = []
                flat_nodes = []
                for cell in cells:
                    max_element_tag += 1
                    element_tags.append(max_element_tag)
                    new_element_tags.append(max_element_tag)
                    flat_nodes.extend(cell)
                gmsh_module.model.mesh.addElements(
                    3, volume_entity, [kind], [element_tags], [flat_nodes])

            gmsh_module.model.mesh.reclassifyNodes()
            after_groups = _physical_group_manifest(gmsh_module)
            after_non_volume = _non_volume_element_manifest(gmsh_module)
            after_group_elements = _physical_element_manifest(gmsh_module)
            if after_groups != before_groups:
                raise ValueError("Physical group definitions changed during native mesh stitching.")
            if after_non_volume != before_non_volume:
                raise ValueError("Point, curve or surface mesh elements changed during volume repair.")
            if after_group_elements != before_group_elements:
                raise ValueError("Physical-group element membership changed during volume repair.")

            _, final_elements = _volume_elements(gmsh_module)
            final_element_count = len(final_elements)
            final_nodes = _node_map(gmsh_module)
            final_node_count = len(final_nodes)
            replacement_cells = {
                tag: final_elements[tag][2]
                for tag in new_element_tags
            }
            if len(replacement_cells) != len(replacement_elements):
                raise ValueError("One or more replacement tetrahedra are absent after insertion.")
            geometry = validate_tetrahedral_geometry(
                final_nodes, [cell for cell in replacement_cells.values()],
                minimum_volume=minimum_volume_threshold,
                maximum_aspect_ratio=maximum_replacement_aspect_ratio)
            minimum_replacement_volume = geometry.minimum_volume
            maximum_observed_aspect_ratio = geometry.maximum_aspect_ratio
            replacement_inverted_count = geometry.inverted_element_count
            replacement_degenerate_count = geometry.degenerate_element_count
            if (replacement_inverted_count or replacement_degenerate_count
                    or (maximum_replacement_aspect_ratio is not None
                        and geometry.maximum_aspect_ratio > maximum_replacement_aspect_ratio)):
                raise ValueError(
                    "Replacement region contains inverted or degenerate tetrahedra "
                    "(inverted={}, degenerate={}, max_aspect_ratio={}, limit={}).".format(
                        replacement_inverted_count, replacement_degenerate_count,
                        geometry.maximum_aspect_ratio, maximum_replacement_aspect_ratio))

            retained_cells = {
                tag: cell[:4]
                for tag, (_, _, cell) in source_elements.items()
                if tag not in affected
            }
            replacement_geometry = {
                tag: tuple(final_nodes[node] for node in cell[:4])
                for tag, cell in replacement_cells.items()
            }
            retained_geometry = {
                tag: tuple(final_nodes[node] for node in cell)
                for tag, cell in retained_cells.items()
            }
            cross_overlaps = find_positive_volume_overlap_pairs(
                replacement_geometry, retained_geometry, tolerance)
            if cross_overlaps:
                replacement_overlap_count = len(cross_overlaps)
                first_new, first_old = cross_overlaps[0]
                raise ValueError(
                    "Replacement tetrahedron {} overlaps retained source tetrahedron {}.".format(
                        first_new, first_old))
            internal_overlaps = find_positive_volume_overlap_pairs(
                replacement_geometry, tolerance=tolerance)
            if internal_overlaps:
                replacement_overlap_count = len(internal_overlaps)
                first_a, first_b = internal_overlaps[0]
                raise ValueError(
                    "Replacement tetrahedra {} and {} overlap.".format(first_a, first_b))
            if affected.intersection(final_elements):
                raise ValueError("Selected source tetrahedra remain after removal.")
            if final_element_count != source_count - len(affected) + len(replacement_elements):
                raise ValueError("Unexpected global tetrahedron count after native stitching.")

            final_corner_elements = {
                tag: cell[:4] for tag, (_, _, cell) in final_elements.items()
            }
            final_incidence = _face_incidence(final_corner_elements)
            for face in interfaces:
                if len(final_incidence.get(face, [])) != 2:
                    raise ValueError("A protected interface is not shared by exactly two final tetrahedra.")
            final_external_boundary = _boundary_faces(final_corner_elements)
            if final_external_boundary != source_external_boundary:
                raise ValueError("Global external tetrahedral boundary changed during local repair.")

            if cad_surface_triangles is not None:
                mesh_surface = [
                    tuple(final_nodes[node] for node in face)
                    for face in sorted(final_external_boundary)
                ]
                cad_deviation = measure_symmetric_surface_deviation(
                    mesh_surface, cad_surface_triangles,
                    maximum_cad_deviation, coordinate_unit=coordinate_unit)
                if not cad_deviation.passed:
                    raise ValueError(
                        "Merged mesh external surface exceeds CAD deviation limit "
                        "({} > {}).".format(
                            cad_deviation.symmetric_sampled_maximum,
                            maximum_cad_deviation))

            source_cell_map = {
                tag: cell for tag, (_, _, cell) in source_elements.items()
            }
            merged_cell_map = {
                tag: cell for tag, (_, _, cell) in final_elements.items()
            }
            whole_mesh_audit = audit_whole_mesh_repair(
                source_nodes, source_cell_map, final_nodes, merged_cell_map,
                affected, new_element_tags, coordinate_unit=coordinate_unit,
                coordinate_tolerance=tolerance,
                minimum_volume=minimum_volume_threshold,
                maximum_aspect_ratio=maximum_replacement_aspect_ratio)
            if not whole_mesh_audit.passed:
                raise ValueError(
                    "Independent whole-mesh post-repair audit failed: " +
                    repr(whole_mesh_audit.to_dict()["warnings"]))

            previous_version = gmsh_module.option.getNumber("Mesh.MshFileVersion")
            previous_binary = gmsh_module.option.getNumber("Mesh.Binary")
            try:
                gmsh_module.option.setNumber("Mesh.MshFileVersion", 4.1)
                gmsh_module.option.setNumber("Mesh.Binary", 0)
                gmsh_module.write(temporary_path)
            finally:
                gmsh_module.option.setNumber("Mesh.MshFileVersion", previous_version)
                gmsh_module.option.setNumber("Mesh.Binary", previous_binary)

        if source_field_datasets:
            merged_artifact = read_tetra_mesh(temporary_path)
            inserted_node_tags = set(merged_artifact.nodes) - set(source_nodes)
            inserted_element_tag_set = set(merged_artifact.elements) - set(source_elements)
            retained_node_tags = set(merged_artifact.nodes) - inserted_node_tags
            retained_element_tags = set(merged_artifact.elements) - inserted_element_tag_set
            transfer = field_data_provider(
                datasets=source_field_datasets,
                source_nodes=source_nodes,
                source_elements={tag: item[2] for tag, item in source_elements.items()},
                merged_nodes=merged_artifact.nodes,
                merged_elements=merged_artifact.elements,
                retained_node_tags=retained_node_tags,
                retained_element_tags=retained_element_tags,
                inserted_node_tags=inserted_node_tags,
                inserted_element_tags=inserted_element_tag_set,
                inserted_element_node_tags=inserted_element_tag_set,
                coordinate_unit=coordinate_unit)
            if not isinstance(transfer, dict):
                raise TypeError("field_data_provider must return a dictionary.")
            raw_remap_reports = transfer.get("conservative_remap_reports", {})
            if not isinstance(raw_remap_reports, dict):
                raise TypeError("conservative_remap_reports must be a dataset-key mapping.")
            normalized_remap_reports = []
            for dataset_key, raw_report in sorted(raw_remap_reports.items()):
                if dataset_key not in {item.dataset_key for item in source_field_datasets}:
                    raise ValueError("Conservative remap report references an unknown source dataset.")
                if not isinstance(raw_report, dict) or raw_report.get("status") != "conservative_remap_completed":
                    raise ValueError("Conservative remap provider returned an invalid completion report.")
                if raw_report.get("replacement_element_count") != len(inserted_element_tag_set):
                    raise ValueError("Conservative remap report replacement count does not match inserted elements.")
                normalized_remap_reports.append({"dataset_key": dataset_key, **raw_report})
            field_remap_reports = tuple(normalized_remap_reports)
            raw_nodal_reports = transfer.get("nodal_interpolation_reports", {})
            if not isinstance(raw_nodal_reports, dict):
                raise TypeError("nodal_interpolation_reports must be a dataset-key mapping.")
            normalized_nodal_reports = []
            source_dataset_map = {item.dataset_key: item for item in source_field_datasets}
            for dataset_key, raw_report in sorted(raw_nodal_reports.items()):
                if dataset_key not in source_dataset_map or source_dataset_map[dataset_key].section != "NodeData":
                    raise ValueError("Nodal interpolation report references a non-NodeData or unknown dataset.")
                if (not isinstance(raw_report, dict)
                        or raw_report.get("status") != "linear_nodal_interpolation_completed"
                        or raw_report.get("evidence_level") != "piecewise_linear_nodal_interpolation_not_conservative"):
                    raise ValueError("Nodal interpolation provider returned an invalid evidence report.")
                if raw_report.get("inserted_node_count") != len(inserted_node_tags):
                    raise ValueError("Nodal interpolation report count does not match inserted nodes.")
                normalized_nodal_reports.append({"dataset_key": dataset_key, **raw_report})
            nodal_interpolation_reports = tuple(normalized_nodal_reports)
            raw_l2_reports = transfer.get("nodal_l2_projection_reports", {})
            if not isinstance(raw_l2_reports, dict):
                raise TypeError("nodal_l2_projection_reports must be a dataset-key mapping.")
            normalized_l2_reports = []
            for dataset_key, raw_report in sorted(raw_l2_reports.items()):
                if dataset_key not in source_dataset_map or source_dataset_map[dataset_key].section != "NodeData":
                    raise ValueError("L2 projection report references a non-NodeData or unknown dataset.")
                if (not isinstance(raw_report, dict)
                        or raw_report.get("status") != "consistent_l2_projection_completed"
                        or raw_report.get("evidence_level") != "consistent_l2_projection_exact_on_linear_tetrahedron_intersection_subdomains"):
                    raise ValueError("L2 projection provider returned an invalid evidence report.")
                if raw_report.get("projected_node_count") != len(inserted_node_tags):
                    raise ValueError("L2 projection report count does not match inserted nodes.")
                normalized_l2_reports.append({"dataset_key": dataset_key, **raw_report})
            nodal_l2_projection_reports = tuple(normalized_l2_reports)
            merged_fields = merge_msh_field_data(
                source_field_datasets, retained_node_tags, retained_element_tags,
                inserted_node_values=transfer.get("inserted_node_values"),
                inserted_element_values=transfer.get("inserted_element_values"),
                required_inserted_node_tags=inserted_node_tags,
                required_inserted_element_tags=inserted_element_tag_set,
                inserted_element_node_values=transfer.get("inserted_element_node_values"),
                required_inserted_element_node_tags=inserted_element_tag_set)
            validate_element_node_data_connectivity(merged_fields, merged_artifact.elements)
            if conservation_specs:
                dataset_keys = {item.dataset_key for item in source_field_datasets}
                unknown = {item.dataset_key for item in conservation_specs} - dataset_keys
                if unknown:
                    raise ValueError("Conservation specification references an unknown source field dataset.")
                field_conservation_audit = audit_field_conservation(
                    conservation_specs, affected, inserted_element_tag_set,
                    transfer.get("conservation_integrals"),
                    source_datasets=source_field_datasets, merged_datasets=merged_fields,
                    source_nodes=source_nodes,
                    source_elements={tag: item[2] for tag, item in source_elements.items()},
                    merged_nodes=merged_artifact.nodes, merged_elements=merged_artifact.elements,
                    coordinate_unit=coordinate_unit)
            elif transfer.get("conservation_integrals"):
                raise ValueError("Provider returned conservation integrals without declared conservation specifications.")
            replace_msh_field_sections(temporary_path, merged_fields)
            field_data_manifest = tuple(dataset.to_dict() for dataset in merged_fields)
        written = connectivity_reader(temporary_path)
        if not isinstance(written, dict) or len(written) != final_element_count:
            raise ValueError("Written native MSH artifact failed independent tetrahedron read-back.")
        written_incidence = _face_incidence(written)
        if any(len(written_incidence.get(face, [])) != 2 for face in interfaces):
            raise ValueError("Serialized MSH artifact lost a protected interface.")
        if _boundary_faces({tag: cell[:4] for tag, cell in written.items()}) != source_external_boundary:
            raise ValueError("Serialized MSH artifact changed the global external boundary.")
        with session_factory(gmsh_module, name="WaxMoldStitchReadback") as _readback_session:
            gmsh_module.open(temporary_path)
            serialized_groups = _physical_group_manifest(gmsh_module)
            serialized_non_volume = _non_volume_element_manifest(gmsh_module)
            serialized_group_elements = _physical_element_manifest(gmsh_module)
            if serialized_groups != before_groups:
                raise ValueError("Serialized MSH artifact did not preserve physical group definitions.")
            if serialized_non_volume != before_non_volume:
                raise ValueError("Serialized MSH artifact changed lower-dimensional mesh elements.")
            if serialized_group_elements != before_group_elements:
                raise ValueError("Serialized MSH artifact changed physical-group element membership.")
            _, serialized_elements = _volume_elements(gmsh_module)
            if len(serialized_elements) != final_element_count:
                raise ValueError("Serialized Gmsh model has an unexpected tetrahedron count.")
        os.replace(temporary_path, output_path)
    except Exception:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)
        raise

    return GmshNativeStitchReport(
        output_path, _sha256(output_path), coordinate_unit,
        source_count, len(affected), len(replacement_elements),
        final_element_count, final_node_count,
        len(interfaces), inserted_nodes, minimum_replacement_volume,
        maximum_observed_aspect_ratio, replacement_inverted_count,
        replacement_degenerate_count, replacement_overlap_count,
        minimum_volume_threshold,
        (maximum_replacement_aspect_ratio
         if maximum_replacement_aspect_ratio is not None else 0.0),
        (cad_deviation.to_dict() if cad_deviation is not None else None),
        (maximum_cad_deviation if maximum_cad_deviation is not None else None),
        (whole_mesh_audit.to_dict() if whole_mesh_audit is not None else None),
        field_data_manifest, field_remap_reports, nodal_interpolation_reports, nodal_l2_projection_reports, field_conservation_audit, before_groups, after_groups,
        before_non_volume, after_non_volume,
        before_group_elements, after_group_elements, "stitched_unvalidated",
        (
            "Gmsh native model editing preserved non-repair entities and physical group definitions.",
            "Selected tetrahedra were removed from their original volume entity; replacement tetrahedra were added to that entity.",
            "Protected interface topology and global external tetrahedral boundary were checked.",
            ("Merged external surface was checked against the supplied CAD tessellation using bidirectional sampled distance." if cad_deviation is not None else "CAD surface deviation was not measured because no CAD surface tessellation was supplied."),
            "Replacement tetrahedra were checked for signed orientation, the configured minimum volume, and any configured maximum aspect ratio.",
            "Replacement-to-retained and replacement-to-replacement positive-volume intersections were checked using the separating-axis theorem.",
            "An independent whole-mesh audit compared source and merged geometry, retained elements, duplicate cells, nonmanifold faces and global boundary topology.",
            ("Source nodal, elemental and element-local nodal fields were retained on surviving tetrahedra and new values came from the explicit field-data provider." if source_field_datasets else "No supported NodeData/ElementData sections were present in the source artifact."),
            ("Overlap-volume conservative remapping reports were supplied and passed region-coverage checks." if field_remap_reports else "No overlap-volume conservative remap report was supplied."),
            ("Piecewise-linear NodeData interpolation reports were supplied; these are not conservative projections." if nodal_interpolation_reports else "No built-in piecewise-linear NodeData interpolation report was supplied."),
            ("Consistent L2 NodeData projection reports include intersection-based transfer error and retained-boundary continuity diagnostics." if nodal_l2_projection_reports else "No consistent L2 NodeData projection report was supplied."),
            ("Declared integrated field quantities passed the independent integral balance audit." if field_conservation_audit else "No conservative field-integral audit was declared; field transfer is not certified conservative."),
            "Pre-existing defects are reported separately from newly introduced defects.",
            "The source file was not modified; output was written to a separate atomic artifact.",
            "A user-approved minimum-volume criterion, mesh-quality threshold, CAD deviation, curved/high-order geometry, solver-field transfer and engineering validity remain unvalidated.",
        ),
    )


def _read_replacement(path):
    from .gmsh_mesh_artifact import read_tetra_mesh
    artifact = read_tetra_mesh(path)
    return {"nodes": artifact.nodes, "elements": artifact.elements}


def _face_incidence(elements):
    incidence = {}
    local = ((0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3))
    for tag, cell in elements.items():
        for indices in local:
            face = tuple(cell[i] for i in indices)
            incidence.setdefault(tuple(sorted(face)), []).append(tag)
    return incidence
