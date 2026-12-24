"""Register WaxMold with task-oriented menus and focused toolbars."""
import os
import FreeCADGui as Gui


_ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "Resources", "icons", "waxmold.svg")


class WaxMoldWorkbench(Gui.Workbench):
    MenuText = "WaxMold"
    ToolTip = "Professional wax-injection mold design, analysis and manufacturing preparation"
    Icon = _ICON

    def Initialize(self):
        # Import registers every Gui command before menus/toolbars are built.
        from WaxMold import Commands  # noqa: F401

        menus = {
            "Mesh Quality": [
                "WaxMold_VisualizeMeshDefects",
            ],
            "Pattern & Geometry": [
                "WaxMold_AnalyzePattern",
                "WaxMold_ValidateShape",
                "WaxMold_AnalyzeDraft",
                "WaxMold_AnalyzeUndercuts",
                "WaxMold_RankAutomaticPullDirections",
                "WaxMold_RankAutomaticPartingCandidates",
                "WaxMold_CreatePartingPlane",
                "WaxMold_SplitPatternByPartingPlane",
                "WaxMold_PreviewPartingInterface",
                "WaxMold_CreateManualPartingPlaneFromFace",
                "WaxMold_CreateSilhouetteCandidates",
            ],
            "Mold Design": [
                "WaxMold_CreateMoldBlank",
                "WaxMold_CreateMoldBlankFromPartingPlane",
                "WaxMold_CreateMultiPieceMoldBody",
            ],
            "Cores & Side Actions": [
                "WaxMold_CreatePlanarCore",
                "WaxMold_AnalyzeCoreTravel",
                "WaxMold_CreateSliderGuideRods",
                "WaxMold_CreateSliderRearRetainer",
                "WaxMold_CreateSliderCarriage",
                "WaxMold_CreateCoreMountCarriage",
                "WaxMold_CreateCoreMountFlange",
                "WaxMold_CreateCoreMountFasteners",
                "WaxMold_CreateSliderGuideBushings",
                "WaxMold_CreateSliderStopCollars",
                "WaxMold_CreateSplitSliderStopCollars",
            ],
            "Motion & Opening": [
                "WaxMold_AnalyzeMoldTranslationMotion",
                "WaxMold_AnalyzeMoldPolylineMotion",
                "WaxMold_PlanMoldOpeningSequence",
                "WaxMold_PlanMechanismDependencySequence",
                "WaxMold_AnalyzeMoldMechanismSequenceMotion",
                "WaxMold_AnalyzePartEjectionPath",
                "WaxMold_PlanSideActionReleaseSequence",
                "WaxMold_CreateSideActionEnvelopes",
                "WaxMold_CreateSideActionInsertBlanks",
                "WaxMold_AnalyzeSynchronizedSliderMotion",
                "WaxMold_AnalyzeRigidMultiAxisMotion",
                "WaxMold_AnalyzeTimeSynchronizedMultiAxisMotion",
                "WaxMold_AnalyzeSliderAssemblyMotion",
                "WaxMold_CreateSliderSCurveMotionProfile",
                "WaxMold_CreateSliderMotionSetup",
                "WaxMold_CreateSliderAssemblySnapshot",
                "WaxMold_CreateSliderMotionStates",
                "WaxMold_LiveSliderMotionPreview",
                "WaxMold_ExportSliderAssemblySTEP",
            ],
            "Slider Engineering": [
                "WaxMold_CreateSliderGuideAssembly",
                "WaxMold_ValidateSliderHardwareInterference",
                "WaxMold_AnalyzeSliderGuideAlignment",
                "WaxMold_AnalyzeCoreMountFastenerFit",
                "WaxMold_AnalyzeCoreMountSocketAccess",
                "WaxMold_AnalyzeAssemblyServiceSequence",
                "WaxMold_AnalyzeCoreRemovalServiceability",
                "WaxMold_AssessSliderStructuralCapacity",
                "WaxMold_AssessSliderAssemblyStiffness",
                "WaxMold_AnalyzeSliderBushingSupportRigidity",
                "WaxMold_AnalyzeSliderBoltGroup",
                "WaxMold_AnalyzePreloadedSliderJoint",
                "WaxMold_AssessSliderPlateBending",
                "WaxMold_AnalyzeCoupledSliderPlateBolt",
                "WaxMold_AnalyzeFlexiblePreloadedJoint",
                "WaxMold_AnalyzeCombinedSliderJoint",
                "WaxMold_AssessSliderFastenerStrength",
                "WaxMold_AssessSliderFastenerFatigue",
                "WaxMold_AssessSliderFastenerFatigueHistory",
                "WaxMold_AssessBoltedPlateLimitStates",
                "WaxMold_AssessSliderThermalExpansion",
                "WaxMold_AssessSliderClearanceTolerances",
                "WaxMold_CalculateSliderActuatorSizing",
            ],
            "Machining & CAM": [
                "WaxMold_ScreenPlanarMachiningAccess",
                "WaxMold_RunComprehensiveMachiningAssessment",
                "WaxMold_CreateCAMToolDefinition",
                "WaxMold_BuildIntegratedCAMPlan",
                "WaxMold_CreateHelicalFlutePreview",
                "WaxMold_CreateHelicalFlutedCutter",
                "WaxMold_CreateConservativeToolEnvelope",
                "WaxMold_CreateConservativeToolAssemblyEnvelope",
                "WaxMold_AnalyzeToolAssemblyApproachSweep",
                "WaxMold_AnalyzeToolAssemblyPolylineFeed",
                "WaxMold_AnalyzeToolAssemblyPoseSequence",
                "WaxMold_AnalyzeToolAssemblyRotarySweep",
                "WaxMold_AnalyzeHelicalFlutedCutter",
                "WaxMold_CompareSixMachiningDirections",
                "WaxMold_AnalyzeCylindricalMachiningFeatures",
                "WaxMold_AnalyzeNarrowMachiningGaps",
                "WaxMold_AnalyzeInternalRadiusCandidates",
            ],
        }

        # Keep the primary toolbar short; specialist commands remain available
        # in dedicated toolbars and their matching menus.
        toolbars = {
            "WaxMold — Mesh Quality": menus["Mesh Quality"],
            "WaxMold — Core": [
                "WaxMold_AnalyzePattern",
                "WaxMold_ValidateShape",
                "WaxMold_CreatePartingPlane",
                "WaxMold_SplitPatternByPartingPlane",
                "WaxMold_CreateMoldBlank",
                "WaxMold_CreateMultiPieceMoldBody",
            ],
            "WaxMold — Geometry": menus["Pattern & Geometry"],
            "WaxMold — Mold & Cores": menus["Mold Design"] + menus["Cores & Side Actions"],
            "WaxMold — Motion": menus["Motion & Opening"],
            "WaxMold — Slider Engineering": menus["Slider Engineering"],
            "WaxMold — CAM": menus["Machining & CAM"],
        }

        for name, commands in menus.items():
            self.appendMenu(["WaxMold", name], commands)
        for name, commands in toolbars.items():
            self.appendToolbar(name, commands)

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(WaxMoldWorkbench())
