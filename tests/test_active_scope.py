"""Static guardrails for the intentionally focused workbench entry points."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ActiveScopeTests(unittest.TestCase):
    def test_workbench_loads_only_focused_command_module(self):
        source = (ROOT / "Mod/WaxMold/InitGui.py").read_text(encoding="utf-8")
        self.assertIn("from WaxMold import FocusedCommands", source)
        self.assertNotIn("from WaxMold import Commands", source)
        self.assertIn("from WaxMold import FocusedCommands", source)

    def test_only_mold_feed_vent_menus_are_registered(self):
        source = (ROOT / "Mod/WaxMold/InitGui.py").read_text(encoding="utf-8")
        for expected in ("Pattern & Parting", "Mold Construction", "Feed & Air Vent"):
            self.assertIn(expected, source)
        self.assertNotIn("WaxMold_CreateFeedPrimitive", source)
        for excluded in ("Machining & CAM", "Slider Engineering", "Mesh Quality", "Thermal Analysis"):
            self.assertNotIn(excluded, source)

    def test_multi_piece_engine_enforces_user_scale_limits(self):
        source = (ROOT / "Mod/WaxMold/WaxMold/multi_piece_mold.py").read_text(encoding="utf-8")
        self.assertIn("MAX_PARTING_PLANES = 200", source)
        self.assertIn("MAX_MOLD_PIECES = 200", source)

    def test_mold_generation_rolls_back_partial_document_objects(self):
        for relative in ("Mod/WaxMold/WaxMold/mold_blank.py", "Mod/WaxMold/WaxMold/multi_piece_mold.py"):
            source = (ROOT / relative).read_text(encoding="utf-8")
            self.assertIn("created_objects = []", source)
            self.assertIn("for created in reversed(created_objects):", source)
            self.assertIn("doc.removeObject(created.Name)", source)
    def test_focused_command_surface_contains_required_workflows(self):
        source = (ROOT / "Mod/WaxMold/WaxMold/FocusedCommands.py").read_text(encoding="utf-8")
        for expected in (
            "WaxMold_CreateTwoHalfMold",
            "WaxMold_CreateMultiPieceMold",
            "WaxMold_RankPartingCandidates",
            "WaxMold_ScreenUndercuts",
            "WaxMold_CreateFeedPrimitive",
            "WaxMold_CreateFeedNetwork",
            "WaxMold_RebuildFeedNetwork",
            "WaxMold_CreateVentGroove",
            "WaxMold_ScreenAirTraps",
            "WaxMold_ExportSTEP",
            '"Vent"',
        ):
            self.assertIn(expected, source)


if __name__ == "__main__":
    unittest.main()
