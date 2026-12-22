"""Gmsh 3D mesh generation backend.

The backend meshes an already-exported CAD geometry. A caller-supplied entity
resolver must map named physical regions to Gmsh entity tags after the CAD
file is opened. It never guesses FaceN mappings from stale FreeCAD references.
"""
from dataclasses import dataclass, field
import hashlib
import os

from .mesh_model import (
    MeshArtifact, MeshFormat, MeshQualityMetrics, MeshStatus, MeshTopology,
)
from .mesh_adapter import MeshGenerationRequest, RegionRole, physical_region_dimension
from .mesh_geometry_quality import validate_tetrahedral_geometry
from .mesh_defect_localization import localize_tetrahedral_defects
from .mesh_diagnostics_store import write_mesh_diagnostics
from .mesh_validation import (
    MeshValidationCriteria, validate_tetrahedral_connectivity,
)


@dataclass(frozen=True)
class GmshGenerationReport:
    artifact: MeshArtifact
    physical_group_tags: dict
    gmsh_version: str
    defect_report: dict = field(default_factory=dict)
    node_coordinates: dict = field(default_factory=dict)
    element_connectivity: dict = field(default_factory=dict)
    diagnostics_uri: str = ""
    diagnostics_checksum_sha256: str = ""
    physical_group_manifest: dict = field(default_factory=dict)


class GmshMeshGenerator:
    """Generate a tetrahedral volume mesh through the optional gmsh Python API."""

    def __init__(self, gmsh_module=None):
        if gmsh_module is None:
            try:
                import gmsh as gmsh_module
            except ImportError as exc:
                raise RuntimeError(
                    "Gmsh Python API is unavailable. Install a compatible gmsh "
                    "Python package in the FreeCAD Python environment."
                ) from exc
        self.gmsh = gmsh_module

    def generate(self, request, geometry_path, output_path, entity_resolver,
                 coordinate_unit, overwrite=False, validation_criteria=None):
        if not isinstance(request, MeshGenerationRequest):
            raise TypeError("Expected MeshGenerationRequest.")
        if not os.path.isfile(geometry_path):
            raise FileNotFoundError(geometry_path)
        if os.path.exists(output_path) and not overwrite:
            raise FileExistsError(output_path)
        if request.requested_output_format != MeshFormat.GMSH_MSH.value:
            raise ValueError("Gmsh backend currently writes Gmsh MSH format only.")
        if request.requested_topology != MeshTopology.TETRAHEDRAL.value:
            raise ValueError("Gmsh backend currently generates tetrahedral volume meshes only.")
        if request.mesh_specification.boundary_layer_count:
            raise NotImplementedError(
                "Boundary-layer extrusion is not yet implemented by this backend."
            )
        if coordinate_unit not in ("m", "cm", "mm", "um", "in"):
            raise ValueError("An explicit supported coordinate unit is required.")
        if not callable(entity_resolver):
            raise TypeError("entity_resolver must be callable.")

        gmsh = self.gmsh
        was_initialized = bool(gmsh.isInitialized())
        if not was_initialized:
            gmsh.initialize()
        try:
            gmsh.clear()
            gmsh.open(os.path.abspath(geometry_path))
            resolved = entity_resolver(gmsh, request)
            if not isinstance(resolved, dict):
                raise TypeError("Entity resolver must return a region-name to entity-tag mapping.")
            expected_names = {region.name for region in request.regions}
            if set(resolved) != expected_names:
                raise ValueError("Resolved physical-region names must exactly match the mesh request.")

            group_tags = {}
            group_manifest = {}
            for region in request.regions:
                tags = resolved.get(region.name)
                if not tags:
                    raise ValueError("No Gmsh entities resolved for physical region: " + region.name)
                raw_tags = list(tags)
                if any(isinstance(tag, bool) or int(tag) != tag or int(tag) <= 0
                       for tag in raw_tags):
                    raise ValueError("Gmsh entity tags must be positive integers.")
                tags = sorted(int(tag) for tag in raw_tags)
                if len(tags) != len(set(tags)):
                    raise ValueError("Resolved Gmsh entity tags must be unique within a region.")
                dimension = physical_region_dimension(region.role)
                available = {tag for dim, tag in gmsh.model.getEntities(dimension)}
                missing = [tag for tag in tags if tag not in available]
                if missing:
                    raise ValueError(
                        "Resolved entities do not exist in Gmsh model for region " +
                        region.name + ": " + ", ".join(map(str, missing))
                    )
                physical_tag = gmsh.model.addPhysicalGroup(dimension, tags)
                gmsh.model.setPhysicalName(dimension, physical_tag, region.name)
                group_tags[region.name] = physical_tag
                group_manifest[region.name] = {
                    "physical_group_id": region.physical_group_id,
                    "role": region.role.value,
                    "dimension": dimension,
                    "entity_tags": list(tags),
                    "gmsh_physical_tag": int(physical_tag),
                }

            spec = request.mesh_specification
            gmsh.option.setNumber("Mesh.MeshSizeMin", spec.minimum_element_size.to(coordinate_unit).value)
            gmsh.option.setNumber("Mesh.MeshSizeMax", spec.target_element_size.to(coordinate_unit).value)
            gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 1 if spec.curvature_refinement else 0)
            gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 1)
            if spec.geometry_tolerance is not None:
                gmsh.option.setNumber("Geometry.Tolerance",
                                      spec.geometry_tolerance.to(coordinate_unit).value)

            local_refinement_applied = False
            if spec.local_refinement_size is not None:
                refinement_faces = sorted(set(
                    tag for region in request.regions
                    if region.role in (RegionRole.INLET, RegionRole.OUTLET)
                    for tag in resolved[region.name]
                ))
                if not refinement_faces:
                    raise ValueError("Local refinement requested but no inlet/outlet faces were resolved.")
                distance_field = gmsh.model.mesh.field.add("Distance")
                gmsh.model.mesh.field.setNumbers(
                    distance_field, "FacesList", refinement_faces
                )
                threshold_field = gmsh.model.mesh.field.add("Threshold")
                gmsh.model.mesh.field.setNumber(
                    threshold_field, "InField", distance_field
                )
                gmsh.model.mesh.field.setNumber(
                    threshold_field, "SizeMin",
                    spec.local_refinement_size.to(coordinate_unit).value
                )
                gmsh.model.mesh.field.setNumber(
                    threshold_field, "SizeMax",
                    spec.target_element_size.to(coordinate_unit).value
                )
                gmsh.model.mesh.field.setNumber(threshold_field, "DistMin", 0.0)
                gmsh.model.mesh.field.setNumber(
                    threshold_field, "DistMax",
                    spec.local_refinement_distance.to(coordinate_unit).value
                )
                gmsh.model.mesh.field.setAsBackgroundMesh(threshold_field)
                local_refinement_applied = True

            gmsh.model.mesh.generate(3)
            if spec.element_order == 2:
                gmsh.model.mesh.setOrder(2)
            gmsh.write(os.path.abspath(output_path))

            node_tags, node_coordinate_values, _ = gmsh.model.mesh.getNodes()
            element_types, element_tag_blocks, element_node_blocks = gmsh.model.mesh.getElements(3)
            element_counts = {}
            quality_values = []
            tetra_connectivity = []
            tetra_element_tags = []
            inverted = 0
            for element_type, element_tags, node_block in zip(element_types, element_tag_blocks, element_node_blocks):
                count = len(element_tags)
                element_name = str(gmsh.model.mesh.getElementProperties(element_type)[0])
                element_counts[element_name] = element_counts.get(element_name, 0) + count
                if count:
                    values = [float(x) for x in gmsh.model.mesh.getElementQualities(
                        element_tags, "minSICN")]
                    quality_values.extend(values)
                    inverted += sum(1 for value in values if value < 0.0)
                    properties = gmsh.model.mesh.getElementProperties(element_type)
                    nodes_per_element = int(properties[3])
                    if "tetrahedron" not in element_name.lower() or nodes_per_element not in (4, 10):
                        raise ValueError(
                            "Gmsh returned a non-linear-tetra or unsupported volume element: " +
                            element_name
                        )
                    if len(node_block) != count * nodes_per_element:
                        raise ValueError("Gmsh tetrahedral connectivity block has an invalid length.")
                    tetra_element_tags.extend(int(tag) for tag in element_tags)
                    for index in range(count):
                        start = index * nodes_per_element
                        tetra_connectivity.append(tuple(
                            int(tag) for tag in node_block[
                                start:start + nodes_per_element
                            ]
                        ))
            element_count = sum(element_counts.values())
            if not node_tags or not element_count:
                raise RuntimeError("Gmsh produced an empty volume mesh.")

            validation_criteria = validation_criteria or MeshValidationCriteria()
            validation = validate_tetrahedral_connectivity(
                node_tags, tetra_connectivity, quality_values,
                criteria=validation_criteria,
                expected_element_count=element_count,
            )
            coordinates = {
                int(node_tags[index]): tuple(float(value) for value in
                    node_coordinate_values[index * 3:index * 3 + 3])
                for index in range(len(node_tags))
            }
            geometry_quality = validate_tetrahedral_geometry(
                coordinates, tetra_connectivity,
                maximum_aspect_ratio=validation_criteria.maximum_aspect_ratio,
            )
            defect_report = localize_tetrahedral_defects(
                coordinates, tetra_element_tags, tetra_connectivity,
                quality_values,
                minimum_sicn=validation_criteria.minimum_gmsh_sicn,
                minimum_volume=0.0,
                maximum_aspect_ratio=validation_criteria.maximum_aspect_ratio,
            )
            connectivity_by_tag = {
                int(tag): tuple(int(node) for node in cell)
                for tag, cell in zip(tetra_element_tags, tetra_connectivity)
            }
            geometry_passed = (
                geometry_quality.inverted_element_count == 0 and
                geometry_quality.degenerate_element_count == 0 and
                "maximum_aspect_ratio_exceeded" not in geometry_quality.warnings
            )
            quality = MeshQualityMetrics(
                minimum_gmsh_sicn=validation.minimum_gmsh_sicn,
                maximum_aspect_ratio=geometry_quality.maximum_aspect_ratio,
                inverted_element_count=geometry_quality.inverted_element_count,
                duplicate_element_count=validation.duplicate_element_count,
                degenerate_element_count=max(validation.degenerate_element_count,
                    geometry_quality.degenerate_element_count),
                isolated_node_count=validation.isolated_node_count,
                boundary_face_count=validation.boundary_face_count,
                nonmanifold_face_count=validation.nonmanifold_face_count,
            )
            digest = hashlib.sha256()
            with open(output_path, "rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            artifact = MeshArtifact(
                name=request.name + " — Gmsh mesh",
                topology=MeshTopology.TETRAHEDRAL,
                file_format=MeshFormat.GMSH_MSH,
                generator="Gmsh",
                generator_version=str(gmsh.option.getString("General.Version")),
                coordinate_unit=coordinate_unit,
                source_geometry_refs=list(dict.fromkeys(
                    request.geometry_document_ref + "::" + entity.object_ref +
                    (("." + entity.subelement_ref) if entity.subelement_ref else "")
                    for region in request.regions for entity in region.entities
                )),
                node_count=len(node_tags),
                element_count=element_count,
                status=MeshStatus.VALIDATED if validation.passed and geometry_passed else MeshStatus.GENERATED,
                artifact_uri=os.path.abspath(output_path),
                checksum_sha256=digest.hexdigest(),
                element_counts=element_counts,
                physical_groups={name: [str(tag)] for name, tag in group_tags.items()},
                quality=quality,
                metadata={
                    "analysis_request_id": request.analysis_request_id,
                    "mesh_request_id": request.request_id,
                    "physical_group_manifest": group_manifest,
                    "coordinate_unit": coordinate_unit,
                    "element_order": spec.element_order,
                    "requested_growth_rate": spec.growth_rate,
                    "local_refinement_applied": local_refinement_applied,
                    "local_refinement_regions": ["inlet", "outlet"] if local_refinement_applied else [],
                    "unapplied_controls": ["growth_rate"],
                    "quality_method": "Gmsh minSICN",
                    "quality_sample_count": len(quality_values),
                    "mesh_validation": validation.to_dict(),
                    "geometry_quality": geometry_quality.to_dict(),
                    "defect_report": {
                        "element_count": defect_report.element_count,
                        "defective_element_count": defect_report.defective_element_count,
                    },
                    "validation_scope": "tetrahedral_connectivity_and_gmsh_sicn_screening",
                },
            )
            report = GmshGenerationReport(
                artifact=artifact, physical_group_tags=group_tags,
                gmsh_version=str(gmsh.option.getString("General.Version")),
                defect_report=defect_report.to_dict(),
                node_coordinates=coordinates,
                element_connectivity=connectivity_by_tag,
                physical_group_manifest=group_manifest,
            )
            sidecar = write_mesh_diagnostics(
                report, os.path.abspath(output_path) + ".diagnostics.json.gz")
            return GmshGenerationReport(
                artifact=artifact, physical_group_tags=group_tags,
                gmsh_version=report.gmsh_version,
                defect_report=report.defect_report,
                node_coordinates=report.node_coordinates,
                element_connectivity=report.element_connectivity,
                diagnostics_uri=sidecar["uri"],
                diagnostics_checksum_sha256=sidecar["checksum_sha256"],
                physical_group_manifest=report.physical_group_manifest,
            )
        finally:
            if not was_initialized and gmsh.isInitialized():
                gmsh.finalize()
