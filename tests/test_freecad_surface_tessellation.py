"""Contract tests for FreeCAD surface tessellation extraction."""
import os, sys, unittest
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from WaxMold.freecad_surface_tessellation import tessellate_freecad_shape, make_freecad_cad_surface_provider

class Vector:
    def __init__(self, x, y, z): self.values = (x, y, z)
    def __getitem__(self, index): return self.values[index]

class Shape:
    def tessellate(self, deflection):
        self.deflection = deflection
        return ([Vector(0,0,0), Vector(1,0,0), Vector(0,1,0)], [(0,1,2)])

class FreeCADSurfaceTessellationTests(unittest.TestCase):
    def test_extracts_triangle_and_records_deflection(self):
        shape = Shape()
        result = tessellate_freecad_shape(shape, 0.02)
        self.assertEqual(result["triangle_count"], 1)
        self.assertEqual(result["vertex_count"], 3)
        self.assertEqual(result["triangles"][0], ((0,0,0),(1,0,0),(0,1,0)))
        self.assertEqual(result["linear_deflection"], 0.02)
        self.assertEqual(shape.deflection, 0.02)
    def test_provider_combines_referenced_shapes(self):
        class Object:
            Shape = Shape()
        class Document:
            def getObject(self, name): return Object() if name in ("PartA", "PartB") else None
        provider = make_freecad_cad_surface_provider(Document(), 0.02)
        request = type("Request", (), {"source_geometry_refs": ("PartA", "PartB")})()
        preflight = type("Preflight", (), {"coordinate_unit": "mm"})()
        result = provider(request, preflight, {})
        self.assertEqual(result["source_geometry_refs"], ("PartA", "PartB"))
        self.assertEqual(result["triangle_count"] if "triangle_count" in result else len(result["triangles"]), 2)
    def test_provider_rejects_non_mm_coordinates(self):
        class Document:\n            def getObject(self, name): return None\n        provider = make_freecad_cad_surface_provider(Document(), 0.02)
        request = type("Request", (), {"source_geometry_refs": ("PartA",)})()
        preflight = type("Preflight", (), {"coordinate_unit": "m"})()
        with self.assertRaisesRegex(ValueError, "mm coordinates only"):
            provider(request, preflight, {})
    def test_rejects_bad_deflection(self):
        with self.assertRaises(ValueError): tessellate_freecad_shape(Shape(), 0)
    def test_rejects_empty_facets(self):
        class Empty:
            def tessellate(self, deflection): return ([], [])
        with self.assertRaisesRegex(ValueError, "no triangles"):
            tessellate_freecad_shape(Empty(), 0.1)
    def test_rejects_invalid_facet_index(self):
        class Invalid:
            def tessellate(self, deflection):
                return ([Vector(0,0,0)], [(0,1,2)])
        with self.assertRaisesRegex(ValueError, "invalid triangular facet"):
            tessellate_freecad_shape(Invalid(), 0.1)

if __name__ == "__main__": unittest.main()
