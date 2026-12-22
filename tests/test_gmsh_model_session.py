"""Tests for isolated Gmsh model lifecycle management."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from WaxMold.gmsh_model_session import GmshModelSession


class FakeModel:
    def __init__(self):
        self.names = []
        self.current = ""
        self.add_calls = []
        self.remove_calls = []
        self.fail_add = False

    def list(self):
        return list(self.names)

    def getCurrent(self):
        return self.current

    def setCurrent(self, name):
        if name not in self.names:
            raise ValueError("unknown model")
        self.current = name

    def add(self, name):
        self.add_calls.append(name)
        if self.fail_add:
            raise RuntimeError("simulated add failure")
        if name in self.names:
            raise ValueError("duplicate model")
        self.names.append(name)
        self.current = name

    def remove(self):
        self.remove_calls.append(self.current)
        self.names.remove(self.current)
        self.current = self.names[-1] if self.names else ""


class FakeGmsh:
    def __init__(self, initialized=False):
        self.initialized = initialized
        self.initialize_calls = 0
        self.finalize_calls = 0
        self.model = FakeModel()

    def isInitialized(self):
        return self.initialized

    def initialize(self):
        self.initialize_calls += 1
        self.initialized = True

    def finalize(self):
        self.finalize_calls += 1
        self.initialized = False
        self.model.names = []
        self.model.current = ""


class GmshModelSessionTests(unittest.TestCase):
    def test_restores_existing_current_model_and_preserves_other_models(self):
        gmsh = FakeGmsh(initialized=True)
        gmsh.model.names = ["UserModel", "WaxMoldRepair"]
        gmsh.model.current = "UserModel"
        with GmshModelSession(gmsh) as session:
            self.assertEqual(session.model_name, "WaxMoldRepair_1")
            self.assertEqual(gmsh.model.current, "WaxMoldRepair_1")
            self.assertIn("UserModel", gmsh.model.names)
        self.assertEqual(gmsh.model.names, ["UserModel", "WaxMoldRepair"])
        self.assertEqual(gmsh.model.current, "UserModel")
        self.assertEqual(gmsh.finalize_calls, 0)

    def test_initializes_and_finalizes_only_owned_gmsh_session(self):
        gmsh = FakeGmsh(initialized=False)
        with GmshModelSession(gmsh):
            self.assertTrue(gmsh.initialized)
            self.assertEqual(gmsh.model.names, ["WaxMoldRepair"])
        self.assertFalse(gmsh.initialized)
        self.assertEqual(gmsh.initialize_calls, 1)
        self.assertEqual(gmsh.finalize_calls, 1)

    def test_cleans_up_temporary_model_when_body_raises(self):
        gmsh = FakeGmsh(initialized=True)
        gmsh.model.names = ["Existing"]
        gmsh.model.current = "Existing"
        with self.assertRaisesRegex(RuntimeError, "body failure"):
            with GmshModelSession(gmsh):
                raise RuntimeError("body failure")
        self.assertEqual(gmsh.model.names, ["Existing"])
        self.assertEqual(gmsh.model.current, "Existing")

    def test_add_failure_does_not_remove_existing_models(self):
        gmsh = FakeGmsh(initialized=True)
        gmsh.model.names = ["Existing"]
        gmsh.model.current = "Existing"
        gmsh.model.fail_add = True
        with self.assertRaisesRegex(RuntimeError, "add failure"):
            with GmshModelSession(gmsh):
                pass
        self.assertEqual(gmsh.model.names, ["Existing"])
        self.assertEqual(gmsh.model.current, "Existing")

    def test_rejects_invalid_model_name(self):
        with self.assertRaisesRegex(ValueError, "invalid characters"):
            GmshModelSession(FakeGmsh(), "bad model/name")

    def test_session_instance_cannot_be_reentered(self):
        gmsh = FakeGmsh(initialized=True)
        session = GmshModelSession(gmsh)
        with session:
            with self.assertRaisesRegex(RuntimeError, "cannot be entered twice"):
                session.__enter__()


if __name__ == "__main__":
    unittest.main()
