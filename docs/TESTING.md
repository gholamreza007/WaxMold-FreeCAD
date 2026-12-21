# Testing

## Required manual smoke test in FreeCAD 1.0.x
1. Copy `Mod/WaxMold` into the FreeCAD user `Mod` directory.
2. Restart FreeCAD and select the **WaxMold** workbench.
3. Create or import a single closed solid.
4. Select it and run **Analyze Pattern**.
5. Run **Validate Shape** and inspect warnings.
6. Run **Create Experimental Mold Blank** with conservative dimensions.
7. Confirm the two plate objects appear, inspect their Boolean faces and verify the source pattern was not changed.

## Automated testing status
No FreeCAD runtime is available in the GitHub connector environment. These commands have not yet been executed inside the user's FreeCAD 1.0.0 installation. The first integration test must be performed there.

## Known prototype limitations
- Assumes a global XY parting plane.
- Uses a global Z mid-plane split; no pull-direction analysis.
- Requires exactly one valid solid.
- Does not calculate draft, undercuts, shutoffs, cores, slides, gates, vents, cooling or ejectors.
- Does not simulate wax flow, pressure, thermal behavior or casting solidification.
