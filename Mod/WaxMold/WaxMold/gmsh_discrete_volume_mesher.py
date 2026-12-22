"""Generate a tetrahedral volume mesh from one discrete repair shell.

This experimental adapter imports a validated shell into an isolated Gmsh
model, classifies it into parametrizable patches, creates a discrete volume,
generates a 3D mesh and writes an ASCII MSH artifact. The result is never
marked validated: boundary conformity and element quality require independent
checks against the source mesh.
"""
from dataclasses import dataclass
import hashlib
import math
import os

from .gmsh_discrete_surface import GmshDiscreteSurfaceAdapter
from .gmsh_discrete_volume import GmshDiscreteVolumeAdapter
from .gmsh_model_session import GmshModelSession
from .gmsh_msh_reader import GmshMshConnectivityReader
from .mesh_boundary_conformity import validate_tetrahedral_boundary


@dataclass(frozen=True)
class GmshVolumeMeshResult:
    output_mesh_uri: str
    output_mesh_checksum_sha256: str
    volume_entity_tag: int
    surface_entity_tag: int
    tetrahedron_count: int
    node_count: int
    tetrahedron_node_counts: tuple
    coordinate_unit: str
    mesh_size_min: float
    mesh_size_max: float
    classification_angle_degrees: float
    curve_angle_degrees: float
    boundary_face_count: int
    boundary_conformity_report: dict
    status: str
    warnings: tuple

    def to_dict(self):
        return {
            "output_mesh_uri": self.output_mesh_uri,
            "output_mesh_checksum_sha256": self.output_mesh_checksum_sha256,
            "volume_entity_tag": self.volume_entity_tag,
            "surface_entity_tag": self.surface_entity_tag,
            "tetrahedron_count": self.tetrahedron_count,
            "node_count": self.node_count,
            "tetrahedron_node_counts": list(self.tetrahedron_node_counts),
            "coordinate_unit": self.coordinate_unit,
            "mesh_size_min": self.mesh_size_min,
            "mesh_size_max": self.mesh_size_max,
            "classification_angle_degrees": self.classification_angle_degrees,
            "curve_angle_degrees": self.curve_angle_degrees,
            "boundary_face_count": self.boundary_face_count,
            "boundary_conformity_report": dict(self.boundary_conformity_report),
            "status": self.status,
            "warnings": list(self.warnings),
        }


class GmshDiscreteVolumeMesher:
    """Build an isolated discrete volume and generate its tetrahedral mesh."""

    def __init__(self, gmsh_module, session_factory=GmshModelSession,
                 connectivity_reader=None):
        if gmsh_module is None:
            raise TypeError("A Gmsh module/API instance is required.")
        if not callable(session_factory):
            raise TypeError("session_factory must be callable.")
        if connectivity_reader is None:
            connectivity_reader = GmshMshConnectivityReader()
        if not callable(connectivity_reader):
            raise TypeError("connectivity_reader must be callable.")
        self.gmsh = gmsh_module
        self.session_factory = session_factory
        self.connectivity_reader = connectivity_reader

    @staticmethod
    def _sha256(path):
        digest = hashlib.sha256()
        with open(path, "rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    @staticmethod
    def _session_owns_gmsh_initialization(session):
        return bool(getattr(session, "owns_initialization", False))

    def generate(self, repair_surface, node_coordinates, output_mesh_uri,
                 surface_entity_tag=1, volume_entity_tag=1,
                 first_surface_element_tag=1, mesh_size_min=None,
                 mesh_size_max=None, coordinate_unit=None,
                 classification_angle_degrees=40.0, curve_angle_degrees=180.0):
        output_path = os.path.abspath(os.fspath(output_mesh_uri))
        if os.path.exists(output_path):
            raise FileExistsError(
                "Refusing to overwrite an existing mesh artifact: " + output_path)
        output_directory = os.path.dirname(output_path)
        if not os.path.isdir(output_directory):
            raise FileNotFoundError(output_directory)

        if mesh_size_min is None or mesh_size_max is None:
            raise ValueError("Explicit mesh_size_min and mesh_size_max are required.")
        mesh_size_min = float(mesh_size_min)
        mesh_size_max = float(mesh_size_max)
        if (not math.isfinite(mesh_size_min) or not math.isfinite(mesh_size_max)
                or mesh_size_min <= 0 or mesh_size_max < mesh_size_min):
            raise ValueError("Mesh size bounds must be finite, positive and ordered.")

        if not isinstance(coordinate_unit, str) or not coordinate_unit.strip():
            raise ValueError("An explicit coordinate_unit is required.")
        coordinate_unit = coordinate_unit.strip()
        classification_angle_degrees = float(classification_angle_degrees)
        curve_angle_degrees = float(curve_angle_degrees)
        if (not math.isfinite(classification_angle_degrees)
                or not 0 < classification_angle_degrees < 180):
            raise ValueError("classification_angle_degrees must be between 0 and 180.")
        if (not math.isfinite(curve_angle_degrees)
                or not 0 < curve_angle_degrees <= 180):
            raise ValueError("curve_angle_degrees must be in (0, 180].")

        gmsh = self.gmsh
        option_names = (
            "Mesh.MshFileVersion", "Mesh.Binary",
            "Mesh.MeshSizeMin", "Mesh.MeshSizeMax",
        )
        created_output = False
        try:
            with self.session_factory(gmsh) as session:
                previous_options = {}
                if not self._session_owns_gmsh_initialization(session):
                    for name in option_names:
                        previous_options[name] = gmsh.option.getNumber(name)
                try:
                    imported = GmshDiscreteSurfaceAdapter(gmsh).import_surface(
                        repair_surface, node_coordinates,
                        entity_tag=surface_entity_tag,
                        first_element_tag=first_surface_element_tag)

                    # Split the closed shell into patches suitable for
                    # parametrization. Angles are explicit geometry controls.
                    gmsh.model.mesh.classifySurfaces(
                        math.radians(classification_angle_degrees),
                        True, True, math.radians(curve_angle_degrees))

                    boundary_surface_tags = tuple(sorted(
                        int(tag) for dim, tag in gmsh.model.getEntities(2)
                        if int(dim) == 2))
                    if not boundary_surface_tags:
                        raise RuntimeError(
                            "Surface classification produced no boundary patches.")

                    # Create parametrizations for all classified discrete
                    # curves and surfaces before asking for a volume mesh.
                    gmsh.model.mesh.createGeometry()

                    volume_input = {
                        "status": "discrete_surface_imported",
                        "entity_tag": boundary_surface_tags[0],
                        "connected_components": [[0]],
                        "boundary_surface_tags": list(boundary_surface_tags),
                    }
                    volume = GmshDiscreteVolumeAdapter(gmsh).create_volume_boundary(
                        volume_input, volume_tag=volume_entity_tag)

                    gmsh.option.setNumber("Mesh.MeshSizeMin", mesh_size_min)
                    gmsh.option.setNumber("Mesh.MeshSizeMax", mesh_size_max)
                    gmsh.model.mesh.generate(3)

                    element_types, element_tag_blocks, node_tag_blocks = (
                        gmsh.model.mesh.getElements(3, volume.entity_tag))
                    tetra_count = 0
                    node_counts = set()
                    unsupported_types = []
                    for element_type, tags, flat_nodes in zip(
                            element_types, element_tag_blocks, node_tag_blocks):
                        properties = gmsh.model.mesh.getElementProperties(
                            int(element_type))
                        element_name = str(properties[0]).lower()
                        dimension = int(properties[1])
                        nodes_per_element = int(properties[3])
                        if dimension != 3:
                            continue
                        if int(element_type) not in (4, 11):
                            unsupported_types.append(
                                (int(element_type), element_name, nodes_per_element))
                            continue
                        if nodes_per_element not in (4, 10):
                            raise ValueError(
                                "Gmsh returned a tetrahedron with an unexpected node count.")
                        if len(flat_nodes) != len(tags) * nodes_per_element:
                            raise ValueError(
                                "Gmsh tetrahedron connectivity length is inconsistent.")
                        tetra_count += len(tags)
                        node_counts.add(nodes_per_element)

                    if unsupported_types:
                        raise NotImplementedError(
                            "Unsupported 3D element types in replacement volume: " +
                            repr(unsupported_types))
                    if tetra_count <= 0:
                        raise RuntimeError(
                            "Gmsh generated no supported tetrahedral elements in the volume.")

                    gmsh.option.setNumber("Mesh.MshFileVersion", 4.1)
                    gmsh.option.setNumber("Mesh.Binary", 0)
                    gmsh.write(output_path)
                    created_output = True
                finally:
                    for name, value in previous_options.items():
                        gmsh.option.setNumber(name, value)

            # Re-read the artifact after the temporary Gmsh model is removed.
            connectivity = self.connectivity_reader(output_path)
            if not isinstance(connectivity, dict) or len(connectivity) != tetra_count:
                raise ValueError(
                    "Written MSH artifact does not contain the expected tetrahedron count.")
            actual_node_tags = {
                int(node) for cell in connectivity.values() for node in cell
            }
            if not actual_node_tags:
                raise ValueError("Written MSH artifact has no tetrahedron node references.")
            boundary_report = validate_tetrahedral_boundary(
                connectivity, repair_surface.get("triangles", []))
            if not boundary_report.passed:
                raise ValueError(
                    "Generated tetrahedral boundary does not match the imported repair shell: " +
                    ", ".join(boundary_report.warnings))

            return GmshVolumeMeshResult(
                output_path, self._sha256(output_path), int(volume.entity_tag),
                int(boundary_surface_tags[0]), len(connectivity),
                len(actual_node_tags), tuple(sorted(node_counts)),
                coordinate_unit, mesh_size_min, mesh_size_max,
                classification_angle_degrees, curve_angle_degrees,
                boundary_report.actual_boundary_face_count, boundary_report.to_dict(),
                "generated_unvalidated",
                (
                    "Gmsh classified the shell into discrete patches and generated a 3D tetrahedral mesh.",
                    "The MSH file was independently re-read after generation.",
                    "Its tetrahedral boundary exactly matches the imported shell triangle set.",
                    "Boundary conformity to the source mesh has not been measured.",
                    "Mesh size bounds use the same coordinate unit as the imported shell.",
                    "Element geometric quality and inversion checks remain pending.",
                    "No source mesh was modified or merged.",
                ),
            )
        except Exception:
            if created_output and os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except OSError:
                    pass
            raise
