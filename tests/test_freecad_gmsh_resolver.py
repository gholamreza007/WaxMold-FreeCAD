"""Tests for strict FreeCAD-to-Gmsh geometric entity matching."""
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.mesh_adapter import GeometryEntityReference, MeshGenerationRequest, PhysicalRegion, RegionRole
from WaxMold.solver_interface import MeshSpecification
from WaxMold.freecad_gmsh_resolver import FreeCADGmshEntityResolver


class Vec:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z


class Box:
    def __init__(self, center):
        self.XMin=center[0]-1; self.YMin=center[1]-1; self.ZMin=center[2]-1
        self.XMax=center[0]+1; self.YMax=center[1]+1; self.ZMax=center[2]+1


class Shape:
    def __init__(self, measure, center=(5, 5, 5)):
        self.Area = measure
        self.Volume = measure
        self.CenterOfMass = Vec(*center)
        self.BoundBox = Box(center)

    def isNull(self):
        return False

    def isValid(self):
        return True


class SolidShape(Shape):
    def __init__(self, measure, face_center):
        super().__init__(measure)
        self.Solids = [self]
        self.Faces = [Shape(100.0, face_center)]


class Obj:
    def __init__(self, name):
        face_centers = {"Cavity": (5, 0, 5), "Gate": (1, 5, 5), "Vent": (9, 5, 5)}
        self.Shape = SolidShape(1000.0, face_centers[name])


class Doc:
    def getObject(self, name):
        return Obj(name) if name in ("Cavity", "Gate", "Vent") else None


class Occ:
    def __init__(self, entities):
        self.entities = entities

    def synchronize(self):
        pass

    def getMass(self, dim, tag):
        return self.entities[(dim, tag)][0]

    def getCenterOfMass(self, dim, tag):
        return self.entities[(dim, tag)][1]

class Model:
    def __init__(self, entities):
        self.occ = Occ(entities)
        self.entities = entities

    def getEntities(self, dim):
        return [(d, tag) for d, tag in self.entities if d == dim]

    def getBoundingBox(self, dim, tag):
        center = self.entities[(dim, tag)][1]
        return (center[0]-1, center[1]-1, center[2]-1,
                center[0]+1, center[1]+1, center[2]+1)


class FakeGmsh:
    def __init__(self):
        self.model = Model({
            (3, 21): (1000.0, (5, 5, 5)),
            (2, 11): (100.0, (1, 5, 5)),
            (2, 12): (100.0, (9, 5, 5)),
            (2, 13): (100.0, (5, 0, 5)),
        })


def request():
    doc = "model.FCStd"
    return MeshGenerationRequest("Resolver test", "analysis", doc,
        MeshSpecification(Quantity(1, "mm"), Quantity(0.1, "mm")),
        [
            PhysicalRegion("Fluid", "fluid_volume",
                [GeometryEntityReference(doc, "Cavity", "solid")]),
            PhysicalRegion("Inlet", "inlet",
                [GeometryEntityReference(doc, "Gate", "face", "Face1")],
                boundary_condition_name="Injection"),
            PhysicalRegion("Outlet", "outlet",
                [GeometryEntityReference(doc, "Vent", "face", "Face1")],
                boundary_condition_name="Vent"),
            PhysicalRegion("Wall", "wall",
                [GeometryEntityReference(doc, "Cavity", "face", "Face1")],
                boundary_condition_name="Wall"),
        ])


class FreeCADGmshResolverTests(unittest.TestCase):
    def test_resolves_unique_geometry_signatures(self):
        resolver = FreeCADGmshEntityResolver(Doc(), Quantity(0.01, "mm"))
        mapping = resolver(FakeGmsh(), request())
        self.assertEqual(mapping, {"Fluid": [21], "Inlet": [11],
                                   "Outlet": [12], "Wall": [13]})

    def test_ambiguous_matches_are_rejected(self):
        gmsh = FakeGmsh()
        gmsh.model.entities[(2, 14)] = (100.0, (1, 5, 5))
        with self.assertRaises(ValueError):
            FreeCADGmshEntityResolver(Doc(), Quantity(0.01, "mm"))(gmsh, request())

    def test_missing_object_is_rejected(self):
        class EmptyDoc:
            def getObject(self, name):
                return None
        with self.assertRaises(ValueError):
            FreeCADGmshEntityResolver(EmptyDoc(), Quantity(0.01, "mm"))(
                FakeGmsh(), request())

    def test_match_tolerance_must_be_explicit_and_positive(self):
        with self.assertRaises(ValueError):
            FreeCADGmshEntityResolver(Doc(), Quantity(0, "mm"))


if __name__ == "__main__":
    unittest.main()
