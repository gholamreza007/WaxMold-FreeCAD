"""Tests for single-shell Gmsh discrete volume boundary association."""
import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.gmsh_discrete_volume import GmshDiscreteVolumeAdapter


class FakeModel:
    def __init__(self):
        self.entities = [(2, 17)]
        self.calls = []
        self.fail_postcondition = False
        self.entity_queries = 0

    def getEntities(self, dim=-1):
        self.entity_queries += 1
        if self.fail_postcondition and dim == 3 and self.entity_queries >= 3:
            return []
        return [(d, tag) for d, tag in self.entities if dim < 0 or d == dim]

    def addDiscreteEntity(self, dim, tag=-1, boundary=()):
        actual = tag if tag > 0 else max(
            [value for d, value in self.entities if d == dim] or [0]) + 1
        self.entities.append((dim, actual))
        self.calls.append(("addDiscreteEntity", dim, actual, list(boundary)))
        return actual

    def removeEntities(self, entities, recursive=False):
        self.entities = [item for item in self.entities if item not in entities]


class GmshDiscreteVolumeTests(unittest.TestCase):
    def setUp(self):
        self.model = FakeModel()
        # Wrap getEntities to simulate a Gmsh API postcondition failure.
        self.gmsh = SimpleNamespace(model=self.model)
        self.adapter = GmshDiscreteVolumeAdapter(self.gmsh)
        self.surface = {
            "entity_tag": 17,
            "connected_components": [[0, 1, 2, 3]],
            "status": "discrete_surface_imported",
        }

    def test_creates_volume_referencing_surface(self):
        result = self.adapter.create_volume_boundary(self.surface, volume_tag=31)
        self.assertEqual(result.entity_tag, 31)
        self.assertEqual(result.boundary_surface_tags, (17,))
        self.assertEqual(result.status, "discrete_volume_boundary_created")
        self.assertEqual(self.model.calls, [
            ("addDiscreteEntity", 3, 31, [17])
        ])

    def test_allocates_volume_tag_when_unspecified(self):
        result = self.adapter.create_volume_boundary(self.surface)
        self.assertEqual(result.entity_tag, 1)

    def test_one_connected_shell_can_use_multiple_parametrized_patches(self):
        self.model.entities.append((2, 18))
        surface = dict(self.surface, boundary_surface_tags=[17, 18])
        result = self.adapter.create_volume_boundary(surface, volume_tag=32)
        self.assertEqual(result.boundary_surface_tags, (17, 18))
        self.assertEqual(self.model.calls[-1],
                         ("addDiscreteEntity", 3, 32, [17, 18]))

    def test_rejects_missing_patch_in_multi_surface_boundary(self):
        surface = dict(self.surface, boundary_surface_tags=[17, 99])
        with self.assertRaisesRegex(ValueError, "do not exist"):
            self.adapter.create_volume_boundary(surface)
    def test_rejects_multiple_shells(self):
        surface = dict(self.surface, connected_components=[[0], [1]])
        with self.assertRaisesRegex(NotImplementedError, "exactly one"):
            self.adapter.create_volume_boundary(surface)
        self.assertEqual(self.model.calls, [])

    def test_rejects_surface_not_imported(self):
        surface = dict(self.surface, status="closed_oriented_surface")
        with self.assertRaisesRegex(ValueError, "successfully imported"):
            self.adapter.create_volume_boundary(surface)

    def test_rejects_missing_surface_entity(self):
        self.model.entities = []
        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.adapter.create_volume_boundary(self.surface)

    def test_rejects_duplicate_requested_volume_tag(self):
        self.model.entities.append((3, 31))
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.adapter.create_volume_boundary(self.surface, volume_tag=31)

    def test_rejects_invalid_requested_volume_tag(self):
        with self.assertRaisesRegex(ValueError, "must be positive"):
            self.adapter.create_volume_boundary(self.surface, volume_tag=0)

    def test_rolls_back_volume_entity_when_postcondition_fails(self):
        self.model.fail_postcondition = True
        with self.assertRaisesRegex(RuntimeError, "did not register"):
            self.adapter.create_volume_boundary(self.surface, volume_tag=44)
        self.assertNotIn((3, 44), self.model.entities)
    def test_rejects_empty_component(self):
        surface = dict(self.surface, connected_components=[[]])
        with self.assertRaisesRegex(ValueError, "cannot be empty"):
            self.adapter.create_volume_boundary(surface)


if __name__ == "__main__":
    unittest.main()
