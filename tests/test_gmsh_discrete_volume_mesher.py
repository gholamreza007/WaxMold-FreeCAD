"""Contract tests for the discrete-shell volume meshing pipeline."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.gmsh_discrete_volume_mesher import GmshDiscreteVolumeMesher


MSH = """$MeshFormat
4.1 0 8
$EndMeshFormat
$Nodes
1 4 1 4
3 1 0 4
1 2 3 4
0 0 0
1 0 0
0 1 0
0 0 1
$EndNodes
$Elements
1 1 200 200
3 1 4 1
200 1 2 3 4
$EndElements
"""


class FakeMesh:
    def __init__(self):
        self.calls = []
        self.generated = True
        self.element_type = 4

    def getNodes(self):
        return ([], [], [])

    def getElements(self, dim=-1, tag=-1):
        if dim == 3 and tag == 1:
            if not self.generated:
                return ([], [], [])
            return ([self.element_type], [[200]], [[1, 2, 3, 4]])
        return ([], [], [])

    def addNodes(self, dim, tag, node_tags, coordinates):
        self.calls.append(("addNodes", dim, tag, list(node_tags)))

    def addElementsByType(self, tag, element_type, element_tags, connectivity):
        self.calls.append(("addElementsByType", tag, element_type))

    def removeElements(self, dim, tag, element_tags):
        pass

    def removeNodes(self, dim, tag, node_tags):
        pass

    def classifySurfaces(self, angle, boundary, for_reparametrization, curve_angle):
        self.calls.append((
            "classifySurfaces", angle, boundary,
            for_reparametrization, curve_angle))

    def createGeometry(self, dim_tags=()):
        self.calls.append(("createGeometry", list(dim_tags)))

    def generate(self, dimension):
        self.calls.append(("generate", dimension))

    def getElementProperties(self, element_type):
        if element_type == 4:
            return ("Tetrahedron 4", 3, 1, 4, 4, [])
        return ("Unsupported volume cell", 3, 2, 8, 8, [])


class FakeModel:
    def __init__(self):
        self.names = []
        self.current = ""
        self.entities = []
        self.mesh = FakeMesh()

    def list(self):
        return list(self.names)

    def getCurrent(self):
        return self.current

    def setCurrent(self, name):
        self.current = name

    def add(self, name):
        self.names.append(name)
        self.current = name
        self.entities = []

    def remove(self):
        self.names.remove(self.current)
        self.current = self.names[-1] if self.names else ""
        self.entities = []

    def getEntities(self, dim=-1):
        return [(d, tag) for d, tag in self.entities if dim < 0 or d == dim]

    def addDiscreteEntity(self, dim, tag=-1, boundary=()):
        actual = tag if tag > 0 else max(
            [value for d, value in self.entities if d == dim] or [0]) + 1
        self.entities.append((dim, actual))
        return actual

    def removeEntities(self, entities, recursive=False):
        self.entities = [item for item in self.entities if item not in entities]


class FakeOption:
    def __init__(self):
        self.values = {
            "Mesh.MshFileVersion": 2.2,
            "Mesh.Binary": 0.0,
            "Mesh.MeshSizeMin": 0.01,
            "Mesh.MeshSizeMax": 100.0,
        }

    def getNumber(self, name):
        return self.values[name]

    def setNumber(self, name, value):
        self.values[name] = value


class FakeGmsh:
    def __init__(self):
        self.initialized = False
        self.model = FakeModel()
        self.option = FakeOption()
        self.write_calls = []

    def isInitialized(self):
        return self.initialized

    def initialize(self):
        self.initialized = True

    def finalize(self):
        self.initialized = False
        self.model.names = []
        self.model.current = ""
        self.model.entities = []

    def write(self, path):
        self.write_calls.append(path)
        with open(path, "w", encoding="ascii") as stream:
            stream.write(MSH)


class GmshDiscreteVolumeMesherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.output = os.path.join(self.temp.name, "replacement.msh")
        self.gmsh = FakeGmsh()
        self.mesher = GmshDiscreteVolumeMesher(self.gmsh)
        self.surface = {
            "status": "closed_oriented_surface",
            "triangles": [[1, 3, 2], [1, 2, 4], [2, 3, 4], [3, 1, 4]],
            "connected_components": [[0, 1, 2, 3]],
        }
        self.coordinates = {
            1: [0.0, 0.0, 0.0],
            2: [1.0, 0.0, 0.0],
            3: [0.0, 1.0, 0.0],
            4: [0.0, 0.0, 1.0],
        }

    def tearDown(self):
        self.temp.cleanup()

    def generate(self):
        return self.mesher.generate(
            self.surface, self.coordinates, self.output,
            mesh_size_min=0.2, mesh_size_max=1.0, coordinate_unit="mm")

    def test_generates_and_independently_reads_tetrahedral_artifact(self):
        result = self.generate()
        self.assertEqual(result.status, "generated_unvalidated")
        self.assertEqual(result.tetrahedron_count, 1)
        self.assertEqual(result.node_count, 4)
        self.assertEqual(result.tetrahedron_node_counts, (4,))
        self.assertEqual(result.coordinate_unit, "mm")
        self.assertEqual(result.mesh_size_min, 0.2)
        self.assertEqual(result.mesh_size_max, 1.0)
        self.assertEqual(result.boundary_face_count, 4)
        self.assertTrue(result.boundary_conformity_report["passed"])
        self.assertTrue(os.path.isfile(self.output))
        self.assertEqual(self.gmsh.model.names, [])
        calls = self.gmsh.model.mesh.calls
        names = [call[0] for call in calls]
        self.assertLess(names.index("classifySurfaces"), names.index("createGeometry"))
        self.assertLess(names.index("createGeometry"), names.index("generate"))

    def test_rejects_written_mesh_with_different_boundary(self):
        mesher = GmshDiscreteVolumeMesher(
            self.gmsh, connectivity_reader=lambda path: {200: (1, 2, 3, 5)})
        with self.assertRaisesRegex(ValueError, "does not match the imported repair shell"):
            mesher.generate(
                self.surface, self.coordinates, self.output,
                mesh_size_min=0.2, mesh_size_max=1.0, coordinate_unit="mm")
        self.assertFalse(os.path.exists(self.output))
    def test_restores_options_and_existing_model_when_gmsh_is_initialized(self):
        self.gmsh.initialized = True
        self.gmsh.model.names = ["UserModel"]
        self.gmsh.model.current = "UserModel"
        result = self.generate()
        self.assertEqual(result.status, "generated_unvalidated")
        self.assertEqual(self.gmsh.option.values["Mesh.MshFileVersion"], 2.2)
        self.assertEqual(self.gmsh.option.values["Mesh.Binary"], 0.0)
        self.assertEqual(self.gmsh.option.values["Mesh.MeshSizeMin"], 0.01)
        self.assertEqual(self.gmsh.option.values["Mesh.MeshSizeMax"], 100.0)
        self.assertEqual(self.gmsh.model.names, ["UserModel"])
        self.assertEqual(self.gmsh.model.current, "UserModel")
        self.assertTrue(self.gmsh.initialized)

    def test_requires_explicit_positive_mesh_size_bounds(self):
        with self.assertRaisesRegex(ValueError, "Explicit mesh_size_min"):
            self.mesher.generate(self.surface, self.coordinates, self.output)
        with self.assertRaisesRegex(ValueError, "finite, positive and ordered"):
            self.mesher.generate(
                self.surface, self.coordinates, self.output,
                mesh_size_min=2.0, mesh_size_max=1.0)
        self.assertEqual(self.gmsh.model.names, [])

    def test_requires_explicit_coordinate_unit(self):
        with self.assertRaisesRegex(ValueError, "coordinate_unit"):
            self.mesher.generate(
                self.surface, self.coordinates, self.output,
                mesh_size_min=0.2, mesh_size_max=1.0)
    def test_refuses_to_overwrite_existing_output(self):
        with open(self.output, "w", encoding="ascii") as stream:
            stream.write("existing")
        with self.assertRaises(FileExistsError):
            self.generate()
        with open(self.output, encoding="ascii") as stream:
            self.assertEqual(stream.read(), "existing")

    def test_rejects_generation_without_tetrahedra(self):
        self.gmsh.model.mesh.generated = False
        with self.assertRaisesRegex(RuntimeError, "no supported tetrahedral"):
            self.generate()
        self.assertFalse(os.path.exists(self.output))

    def test_rejects_unsupported_volume_element_type(self):
        self.gmsh.model.mesh.element_type = 17
        with self.assertRaisesRegex(NotImplementedError, "Unsupported 3D"):
            self.generate()
        self.assertFalse(os.path.exists(self.output))


if __name__ == "__main__":
    unittest.main()
