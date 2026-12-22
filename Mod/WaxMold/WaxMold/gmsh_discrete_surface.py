"""Transfer a validated repair boundary into a Gmsh discrete surface.

This adapter preserves source node tags and coordinates. It creates a 2D
discrete mesh entity only; it does not create a CAD surface, volume, or
replacement tetrahedra.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class GmshDiscreteSurfaceResult:
    entity_tag: int
    node_tags: tuple
    element_tags: tuple
    triangle_count: int
    connected_components: tuple
    status: str
    warnings: tuple

    def to_dict(self):
        return {
            "entity_tag": self.entity_tag,
            "node_tags": list(self.node_tags),
            "element_tags": list(self.element_tags),
            "triangle_count": self.triangle_count,
            "connected_components": [list(item) for item in self.connected_components],
            "status": self.status,
            "warnings": list(self.warnings),
        }


class GmshDiscreteSurfaceAdapter:
    """Create one Gmsh discrete surface from a validated RepairSurface."""

    TRIANGLE_3 = 2

    def __init__(self, gmsh_module):
        if gmsh_module is None:
            raise TypeError("A Gmsh module/API instance is required.")
        self.gmsh = gmsh_module

    @staticmethod
    def _validate(surface, node_coordinates):
        if not isinstance(surface, dict):
            raise TypeError("surface must be a serialized RepairSurface dictionary.")
        if surface.get("status") != "closed_oriented_surface":
            raise ValueError("Only a closed, oriented repair surface can be imported.")
        triangles = surface.get("triangles")
        components = surface.get("connected_components")
        if not isinstance(triangles, list) or not triangles:
            raise ValueError("Surface must contain at least one triangle.")
        if not isinstance(components, list) or not components:
            raise ValueError("Surface connected-component manifest is missing.")
        if not isinstance(node_coordinates, dict):
            raise TypeError("node_coordinates must be a node-tag mapping.")

        normalized = {}
        for raw_tag, raw_point in node_coordinates.items():
            tag = int(raw_tag)
            point = tuple(float(value) for value in raw_point)
            if tag <= 0 or len(point) != 3 or any(not math.isfinite(v) for v in point):
                raise ValueError("Node tags and coordinates must be valid finite 3D values.")
            if tag in normalized:
                raise ValueError("Duplicate node tag after integer normalization.")
            normalized[tag] = point

        faces = []
        used_nodes = set()
        for raw_face in triangles:
            face = tuple(int(node) for node in raw_face)
            if len(face) != 3 or len(set(face)) != 3 or any(node <= 0 for node in face):
                raise ValueError("Every surface element must be a valid 3-node triangle.")
            if any(node not in normalized for node in face):
                raise ValueError("Triangle references a node without coordinates.")
            faces.append(face)
            used_nodes.update(face)
        if len(set(tuple(sorted(face)) for face in faces)) != len(faces):
            raise ValueError("Duplicate unoriented surface triangles are not allowed.")

        component_faces = []
        seen = set()
        for raw_component in components:
            component = tuple(int(index) for index in raw_component)
            if not component or len(set(component)) != len(component):
                raise ValueError("Connected components must contain unique face indices.")
            if any(index < 0 or index >= len(faces) for index in component):
                raise ValueError("Connected component references an invalid face index.")
            if seen.intersection(component):
                raise ValueError("A surface face appears in multiple components.")
            seen.update(component)
            component_faces.append(component)
        if seen != set(range(len(faces))):
            raise ValueError("Connected components do not cover every surface triangle.")

        # Do not trust the serialized component manifest: independently
        # verify both closure and edge-connected component membership.
        face_component = {}
        for component_index, component in enumerate(component_faces):
            for face_index in component:
                face_component[face_index] = component_index
        edge_face_owners = {}
        for face_index, (a, b, c) in enumerate(faces):
            for start, end in ((a, b), (b, c), (c, a)):
                edge_face_owners.setdefault(tuple(sorted((start, end))), []).append(
                    (face_index, start, end))
        for edge, owners in edge_face_owners.items():
            if len(owners) != 2:
                raise ValueError("Surface is not a closed 2-manifold.")
            if face_component[owners[0][0]] != face_component[owners[1][0]]:
                raise ValueError("Connected-component manifest splits adjacent faces.")
        for component in component_faces:
            edge_owners = {}
            adjacency = {face_index: set() for face_index in component}
            signed_volume = 0.0
            for face_index in component:
                a, b, c = faces[face_index]
                p0, p1, p2 = (normalized[node] for node in (a, b, c))
                cross = (
                    (p1[1] - p0[1]) * (p2[2] - p0[2]) -
                    (p1[2] - p0[2]) * (p2[1] - p0[1]),
                    (p1[2] - p0[2]) * (p2[0] - p0[0]) -
                    (p1[0] - p0[0]) * (p2[2] - p0[2]),
                    (p1[0] - p0[0]) * (p2[1] - p0[1]) -
                    (p1[1] - p0[1]) * (p2[0] - p0[0]),
                )
                area_twice = math.sqrt(sum(value * value for value in cross))
                if area_twice <= 1e-14:
                    raise ValueError("Surface contains a degenerate triangle.")
                signed_volume += (
                    p0[0] * (p1[1] * p2[2] - p1[2] * p2[1]) +
                    p0[1] * (p1[2] * p2[0] - p1[0] * p2[2]) +
                    p0[2] * (p1[0] * p2[1] - p1[1] * p2[0])
                ) / 6.0
                for start, end in ((a, b), (b, c), (c, a)):
                    edge_owners.setdefault(tuple(sorted((start, end))), []).append(
                        (face_index, start, end))
            for owners in edge_owners.values():
                if len(owners) == 2:
                    face_a, face_b = owners[0][0], owners[1][0]
                    adjacency[face_a].add(face_b)
                    adjacency[face_b].add(face_a)
            reached = set()
            pending = [component[0]]
            while pending:
                current = pending.pop()
                if current in reached:
                    continue
                reached.add(current)
                pending.extend(adjacency[current] - reached)
            if reached != set(component):
                raise ValueError("Declared connected component is not edge-connected.")
            invalid_edges = [
                edge for edge, owners in edge_owners.items()
                if len(owners) != 2 or owners[0][1:] != owners[1][1:][::-1]
            ]
            if invalid_edges:
                raise ValueError(
                    "Surface component is not a closed consistently oriented 2-manifold."
                )
            if signed_volume <= 1e-14:
                raise ValueError("Surface component does not have positive outward volume.")

        return (faces, normalized, tuple(sorted(used_nodes)), tuple(component_faces))

    def import_surface(self, surface, node_coordinates, entity_tag=None,
                       first_element_tag=1):
        """Add a discrete surface while retaining exact node tags/coordinates.

        The target Gmsh model must not already contain these node tags. Element
        tags are allocated from first_element_tag and must also be unused.
        """
        faces, coordinates, node_tags, components = self._validate(
            surface, node_coordinates)
        first_element_tag = int(first_element_tag)
        if first_element_tag <= 0:
            raise ValueError("first_element_tag must be positive.")
        element_tags = tuple(range(first_element_tag, first_element_tag + len(faces)))
        if len(set(element_tags)) != len(element_tags):
            raise ValueError("Generated element tags are not unique.")

        gmsh = self.gmsh
        existing_nodes = set()
        node_types, node_tag_blocks, _ = gmsh.model.mesh.getNodes()
        for block in node_tag_blocks:
            existing_nodes.update(int(tag) for tag in block)
        collision = existing_nodes.intersection(node_tags)
        if collision:
            raise ValueError("Gmsh model already contains source node tags: " +
                             repr(sorted(collision)))

        existing_elements = set()
        element_types, element_tag_blocks, _ = gmsh.model.mesh.getElements()
        for block in element_tag_blocks:
            existing_elements.update(int(tag) for tag in block)
        collision = existing_elements.intersection(element_tags)
        if collision:
            raise ValueError("Gmsh model already contains requested element tags: " +
                             repr(sorted(collision)))

        if entity_tag is not None:
            entity_tag = int(entity_tag)
            if entity_tag <= 0:
                raise ValueError("entity_tag must be positive.")
            existing_entities = {int(tag) for dim, tag in gmsh.model.getEntities(2)}
            if entity_tag in existing_entities:
                raise ValueError("Requested discrete surface entity tag already exists.")

        flat_coordinates = [
            value for tag in node_tags for value in coordinates[tag]
        ]
        flat_connectivity = [node for face in faces for node in face]
        actual_entity_tag = gmsh.model.addDiscreteEntity(
            2, -1 if entity_tag is None else entity_tag)
        actual_entity_tag = int(actual_entity_tag)
        if actual_entity_tag <= 0:
            raise RuntimeError("Gmsh returned an invalid discrete surface entity tag.")

        nodes_started = False
        elements_started = False
        try:
            nodes_started = True
            gmsh.model.mesh.addNodes(
                2, actual_entity_tag, list(node_tags), flat_coordinates)
            elements_started = True
            gmsh.model.mesh.addElementsByType(
                actual_entity_tag, self.TRIANGLE_3, list(element_tags),
                flat_connectivity)
        except Exception as insertion_error:
            # Gmsh's model is stateful. Do not leave a partial entity behind.
            cleanup_errors = []
            if elements_started:
                try:
                    gmsh.model.mesh.removeElements(
                        2, actual_entity_tag, list(element_tags))
                except Exception as error:
                    cleanup_errors.append('removeElements: ' + str(error))
            if nodes_started:
                try:
                    gmsh.model.mesh.removeNodes(
                        2, actual_entity_tag, list(node_tags))
                except Exception as error:
                    cleanup_errors.append('removeNodes: ' + str(error))
            try:
                gmsh.model.removeEntities([(2, actual_entity_tag)], True)
            except Exception as error:
                cleanup_errors.append('removeEntities: ' + str(error))
            detail = (
                (' Gmsh rollback was incomplete: ' +
                 '; '.join(cleanup_errors)) if cleanup_errors else
                ' The partial Gmsh entity was rolled back.'
            )
            raise RuntimeError(
                'Discrete surface insertion failed.' + detail
            ) from insertion_error

        return GmshDiscreteSurfaceResult(
            actual_entity_tag, node_tags, element_tags, len(faces), components,
            "discrete_surface_imported",
            (
                "Node tags and coordinates were passed to Gmsh unchanged.",
                "One discrete surface entity contains all listed connected components.",
                "No CAD parametrization, volume construction, remeshing, or interface conformity check was performed.",
            ),
        )
