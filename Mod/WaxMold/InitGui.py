"""Register the focused WaxMold mold/feed/vent workbench."""
import os
import FreeCADGui as Gui


_ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "Resources", "icons", "waxmold.svg")


class WaxMoldWorkbench(Gui.Workbench):
    MenuText = "WaxMold"
    ToolTip = "Mold construction, wax feed channels and air vent design"
    Icon = _ICON

    def Initialize(self):
        # Only the focused command module is imported. Deferred CAE/CAM,
        # mesh-repair and slider-engineering commands remain in the archive.
        from WaxMold import FocusedCommands  # noqa: F401

        menus = {
            "Pattern & Parting": [
                "WaxMold_InspectPattern",
                "WaxMold_ValidatePattern",
                "WaxMold_AnalyzeDraft",
                "WaxMold_FindSilhouette",
                "WaxMold_RankPartingCandidates",
                "WaxMold_ScreenUndercuts",
                "WaxMold_CreatePartingPlane",
                "WaxMold_CreateManualPartingFace",
            ],
            "Mold Construction": [
                "WaxMold_CreateTwoHalfMold",
                "WaxMold_CreateMultiPieceMold",
            ],
            "Feed & Air Vent": [
                "WaxMold_CreateFeedPrimitive",
                "WaxMold_CreateFeedNetwork",
                "WaxMold_RebuildFeedNetwork",
                "WaxMold_CreateVentGroove",
                "WaxMold_ScreenAirTraps",
                "WaxMold_ExportSTEP",
            ],
        }
        toolbars = {
            "WaxMold — Mold": menus["Pattern & Parting"] + menus["Mold Construction"],
            "WaxMold — Feed & Vent": menus["Feed & Air Vent"],
        }
        for name, commands in menus.items():
            self.appendMenu(["WaxMold", name], commands)
        for name, commands in toolbars.items():
            self.appendToolbar(name, commands)

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(WaxMoldWorkbench())
