"""Generate a tetrahedral volume mesh from one discrete repair shell.

This is an experimental Gmsh adapter. It imports the validated shell into an
isolated model, creates a discrete-surface parametrization, associates a
discrete volume, asks Gmsh for a 3D mesh and writes an ASCII MSH artifact.
The result is deliberately NOT marked validated: boundary conformity,
element quality, and compatibility with the surrounding source mesh require
separate independent checks.
"""
from dataclasses import dataclass
import hashlib
import os

from .gmsh_discrete_surface import GmshDiscreteSurfaceAdapter
from .gmsh_discrete_volume import GmshDiscreteVolumeAdapter
from .gmsh_model_session import GmshModelSession
from .gmsh_msh_reader import GmshMshConnectivityReader


@dataclass(frozen=True)
class GmshVolumeMeshResult:
    output_mesh_uri: str
    output_mesh_checksum_sha256: str
    volume_entity_tag: int
    surface_entity_tag: int
    tetrahedron_count: int
    node_count: int
    tetrahedron_node_counts: tuple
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

    def generate(self, repair_surface, node_coordinates, output_mesh_uri,
                 surface_entity_tag=1, volume_entity_tag=1,
                 first_surface_element_tag=1):
        output_path = os.path.abspath(os.fspath(output_mesh_uri))
        if os.path.exists(output_path):
            raise FileExistsError(
                "Refusing to overwrite an existing mesh artifact: " + output_path)
        output_directory = os.path.dirname(output_path)
        if not os.path.isdir(output_directory):
            raise FileNotFoundError(output_directory)

        gmsh = self.gmsh
        option_names = ("Mesh.MshFileVersion", "Mesh.Binary")
        created_output = False
        try:
            with self.session_factory(gmsh) as _session:
                previous_options = {}
                if not self._session_owns_gmsh_initialization(_session):
                    for name in option_names:
                        previous_options[name] = gmsh.option.getNumber(name)
                try:
                    surface = GmshDiscreteSurfaceAdapter(gmsh).import_surface(
                        repair_surface, node_coordinates,
                        entity_tag=surface_entity_tag,
                        first_element_tag=first_surface_element_tag)

                    # Mesh-only discrete surfaces need a parametrization
                    # before they can participate in volume mesh generation.
                    gmsh.model.mesh.createGeometry([(2, surface.entity_tag)])

                    volume = GmshDiscreteVolumeAdapter(gmsh).create_volume_boundary(
                        surface, volume_tag=volume_entity_tag)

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
                        name = str(properties[0]).lower()
                        dimension = int(properties[1])
                        nodes_per_element = int(properties[3])
                        if dimension != 3:
                            continue
                        if int(element_type) not in (4, 11):
                            unsupported_types.append(
                                (int(element_type), name, nodes_per_element))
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

            # Re-read the artifact from disk after the temporary Gmsh model
            # has been removed; do not trust in-memory generation metadata.
            connectivity = self.connectivity_reader(output_path)
            if not isinstance(connectivity, dict) or len(connectivity) != tetra_count:
                raise ValueError(
                    "Written MSH artifact does not contain the expected tetrahedron count.")
            actual_node_tags = {
                int(node) for cell in connectivity.values() for node in cell
            }
            if not actual_node_tags:
                raise ValueError("Written MSH artifact has no tetrahedron node references.")

            checksum = self._sha256(output_path)
            return GmshVolumeMeshResult(
                output_path, checksum, int(volume.entity_tag),
                int(surface.entity_tag), len(connectivity),
                len(actual_node_tags), tuple(sorted(node_counts)),
                "generated_unvalidated",
                (
                    "Gmsh generated a 3D tetrahedral mesh from a discrete shell.",
                    "The MSH file was independently re-read after generation.",
                    "Boundary conformity to the source mesh has not been measured.",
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

    @staticmethod
    def _session_owns_gmsh_initialization(session):
        return bool(getattr(session, "owns_initialization", False))
