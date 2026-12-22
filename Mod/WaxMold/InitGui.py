"""Register the WaxMold workbench in FreeCAD."""
import FreeCADGui as Gui


class WaxMoldWorkbench(Gui.Workbench):
    MenuText = "WaxMold"
    ToolTip = "Semi-automated wax injection mold design tools"
    Icon = "/usr/share/freecad/Mod/WaxMold/Resources/icons/waxmold.svg"

    def Initialize(self):
        from WaxMold import Commands  # noqa: F401
        commands = [
            "WaxMold_AnalyzePattern",
            "WaxMold_ValidateShape",
            "WaxMold_AnalyzeDraft",
            "WaxMold_AnalyzeUndercuts",
            "WaxMold_AnalyzeMoldTranslationMotion",
            "WaxMold_AnalyzeMoldPolylineMotion",
            "WaxMold_PlanMoldOpeningSequence",
            "WaxMold_AnalyzeSliderAssemblyMotion",
            "WaxMold_ValidateSliderHardwareInterference",
            "WaxMold_AnalyzeSliderGuideAlignment",
            "WaxMold_AnalyzeCoreMountFastenerFit",
            "WaxMold_AnalyzeCoreMountSocketAccess",
            "WaxMold_AnalyzeAssemblyServiceSequence",
            "WaxMold_AnalyzeCoreRemovalServiceability",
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
            "WaxMold_AssessSliderStructuralCapacity",
            "WaxMold_AssessSliderAssemblyStiffness",
            "WaxMold_AnalyzeSliderBushingSupportRigidity",
            "WaxMold_AnalyzeSliderBoltGroup",
            "WaxMold_AnalyzePreloadedSliderJoint",
            "WaxMold_AssessSliderPlateBending",
            "WaxMold_AnalyzeCoupledSliderPlateBolt",
            "WaxMold_AnalyzeFlexiblePreloadedJoint",
            "WaxMold_AnalyzeCombinedSliderJoint",
            "WaxMold_AssessBoltedPlateLimitStates",
            "WaxMold_AssessSliderThermalExpansion",
            "WaxMold_AssessSliderClearanceTolerances",
            "WaxMold_CalculateSliderActuatorSizing",
            "WaxMold_CreateSliderSCurveMotionProfile",
            "WaxMold_CreateSliderMotionSetup",
            "WaxMold_CreateSliderAssemblySnapshot",
            "WaxMold_CreateSliderMotionStates",
            "WaxMold_LiveSliderMotionPreview",
            "WaxMold_ExportSliderAssemblySTEP",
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
            "WaxMold_CreatePartingPlane",
            "WaxMold_CreateManualPartingPlaneFromFace",
            "WaxMold_RankAutomaticPullDirections",
            "WaxMold_RankAutomaticPartingCandidates",
            "WaxMold_CreateSilhouetteCandidates",
            "WaxMold_CreateMoldBlank",
            "WaxMold_CreateMoldBlankFromPartingPlane",
            "WaxMold_CreateMultiPieceMoldBody",
        ]
        self.appendToolbar("WaxMold", commands)
        self.appendMenu("WaxMold", commands)

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(WaxMoldWorkbench())
