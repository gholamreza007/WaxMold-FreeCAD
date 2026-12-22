"""Contract tests for the Gmsh discrete repair-surface adapter."""
import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.gmsh_discrete_surface import GmshDiscreteSurfaceAdapter


class FakeMesh:
    def __init__(self):
        self.nodes = []
        self.elements = []
        self.calls = []
        self.fail_after_element_insert = False

    def getNodes(self):
        return ([], [list(self.nodes)] if self.nodes else [], [])

    def getElements(self, dim=-1, tag=-1):
        return ([], [list(self.elements)] if self.elements else [], [])

    def addNodes(self, dim, tag, node_tags, coordinates):
        self.calls.append(("addNodes", dim, tag, list(node_tags), list(coordinates)))
        self.nodes.extend(node_tags)

    def addElementsByType(self, tag, element_type, element_tags, connectivity):
        self.calls.append(("addElementsByType", tag, element_type,
                           list(element_tags), list(connectivity)))
        self.elements.extend(element_tags)
        if self.fail_after_element_insert:
            raise RuntimeError('simulated Gmsh element insertion failure')

    def removeElements(self, dim, tag, element_tags):
        self.elements = [value for value in self.elements if value not in element_tags]

    def removeNodes(self, dim, tag, node_tags):
        self.nodes = [value for value in self.nodes if value not in node_tags]


class FakeModel:
    def __init__(self):
        self.mesh = FakeMesh()
        self.entities = []
        self.calls = []

    def getEntities(self, dim=-1):
        return [(d, tag) for d, tag in self.entities if dim < 0 or d == dim]

    def removeEntities(self, entities, recursive=False):
        self.entities = [item for item in self.entities if item not in entities]

    def addDiscreteEntity(self, dim, tag=-1, boundary=()):
        actual = tag if tag > 0 else (max(
            [value for d, value in self.entities if d == dim] or [0]) + 1)
        self.entities.append((dim, actual))
        self.calls.append(("addDiscreteEntity", dim, actual))
        return actual


class GmshDiscreteSurfaceTests(unittest.TestCase):
    def setUp(self):
        self.gmsh = SimpleNamespace(model=FakeModel())
        self.adapter = GmshDiscreteSurfaceAdapter(self.gmsh)
        self.surface = {
            "status": "closed_oriented_surface",
            "triangles": [[1, 3, 2], [1, 2, 4], [2, 3, 4], [3, 1, 4]],
            "connected_components": [[0, 1, 2, 3]],
        }
        self.coordinates = {
            "1": [0.0, 0.0, 0.0], "2": [1.0, 0.0, 0.0],
            "3": [0.0, 1.0, 0.0], "4": [0.0, 0.0, 1.0],
        }

    def test_preserves_node_tags_coordinates_and_triangle_order(self):
        result = self.adapter.import_surface(
            self.surface, self.coordinates, entity_tag=17, first_element_tag=50)
        self.assertEqual(result.entity_tag, 17)
        self.assertEqual(result.node_tags, (1, 2, 3, 4))
        self.assertEqual(result.element_tags, (50, 51, 52, 53))
        self.assertEqual(result.status, "discrete_surface_imported")
        add_nodes = self.gmsh.model.mesh.calls[0]
        self.assertEqual(add_nodes[3], [1, 2, 3, 4])
        self.assertEqual(add_nodes[4], [
            0.0, 0.0, 0.0, 1.0, 0.0, 0.0,
            0.0, 1.0, 0.0, 0.0, 0.0, 1.0])
        add_elements = self.gmsh.model.mesh.calls[1]
        self.assertEqual(add_elements[2], 2)
        self.assertEqual(add_elements[4], [1, 3, 2, 1, 2, 4, 2, 3, 4, 3, 1, 4])

    def test_rejects_nonclosed_surface_status(self):
        surface = dict(self.surface, status="open")
        with self.assertRaisesRegex(ValueError, "closed, oriented"):
            self.adapter.import_surface(surface, self.coordinates)

    def test_rejects_open_surface_even_if_status_claims_closed(self):
        surface = dict(self.surface)
        surface["triangles"] = surface["triangles"][:-1]
        surface["connected_components"] = [[0, 1, 2]]
        with self.assertRaisesRegex(ValueError, "closed 2-manifold"):
            self.adapter.import_surface(surface, self.coordinates)

    def test_rejects_inward_oriented_component(self):
        surface = dict(self.surface)
        surface["triangles"] = [[a, c, b] for a, b, c in surface["triangles"]]
        with self.assertRaisesRegex(ValueError, "positive outward volume"):
            self.adapter.import_surface(surface, self.coordinates)

    def test_rejects_missing_coordinate(self):
        coordinates = dict(self.coordinates)
        del coordinates["4"]
        with self.assertRaisesRegex(ValueError, "without coordinates"):
            self.adapter.import_surface(self.surface, coordinates)

    def test_rejects_duplicate_triangles(self):
        surface = dict(self.surface)
        surface["triangles"] = surface["triangles"] + [surface["triangles"][0]]
        surface["connected_components"] = [[0, 1, 2, 3, 4]]
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.adapter.import_surface(surface, self.coordinates)

    def test_rejects_component_manifest_gap(self):
        surface = dict(self.surface, connected_components=[[0, 1, 2]])
        with self.assertRaisesRegex(ValueError, "cover every"):
            self.adapter.import_surface(surface, self.coordinates)

    def test_rejects_disconnected_shells_claimed_as_one_component(self):
        triangles = [list(face) for face in self.surface["triangles"]]
        triangles.extend([[node + 4 for node in face] for face in self.surface["triangles"]])
        coordinates = dict(self.coordinates)
        coordinates.update({
            str(node + 4): [point[0] + 3.0, point[1], point[2]]
            for node, point in ((int(key), value) for key, value in self.coordinates.items())
        })
        surface = {
            "status": "closed_oriented_surface",
            "triangles": triangles,
            "connected_components": [list(range(8))],
        }
        with self.assertRaisesRegex(ValueError, "not edge-connected"):
            self.adapter.import_surface(surface, coordinates)

    def test_rejects_existing_node_tag_collision_before_mutation(self):
        self.gmsh.model.mesh.nodes.append(1)
        with self.assertRaisesRegex(ValueError, "already contains source node"):
            self.adapter.import_surface(self.surface, self.coordinates)
        self.assertEqual(self.gmsh.model.entities, [])
        self.assertEqual(self.gmsh.model.mesh.calls, [])

    def test_rejects_existing_element_tag_collision_before_mutation(self):
        self.gmsh.model.mesh.elements.append(1)
        with self.assertRaisesRegex(ValueError, "already contains requested element"):
            self.adapter.import_surface(self.surface, self.coordinates)
        self.assertEqual(self.gmsh.model.entities, [])

    def test_rolls_back_partial_entity_when_element_insertion_fails(self):
        self.gmsh.model.mesh.fail_after_element_insert = True
        with self.assertRaisesRegex(RuntimeError, 'rolled back'):
            self.adapter.import_surface(self.surface, self.coordinates)
        self.assertEqual(self.gmsh.model.mesh.nodes, [])
        self.assertEqual(self.gmsh.model.mesh.elements, [])
        self.assertEqual(self.gmsh.model.entities, [])
    def test_rejects_invalid_coordinate(self):
        coordinates = dict(self.coordinates)
        coordinates["2"] = [float("nan"), 0.0, 0.0]
        with self.assertRaisesRegex(ValueError, "finite"):
            self.adapter.import_surface(self.surface, coordinates)


if __name__ == "__main__":
    unittest.main()
