# Testing

## Single-run integration test in FreeCAD 1.0.x
The repository includes `tests/run_smoke.FCMacro`. It creates a temporary document and exercises the initial geometry/planning modules in one run.

1. Download or clone the complete repository.
2. Open FreeCAD 1.0.x.
3. Run `tests/run_smoke.FCMacro` from the FreeCAD Macro dialog.
4. A successful run prints `WaxMold smoke test: PASS` in the Report view.
5. If it fails, copy the complete Python traceback from the Report view.

The macro checks:
- Part shape analysis and basic validation.
- Pull-direction draft screening.
- Parting-plane preview creation.
- Experimental two-plate blank Boolean operations.
- Separate wax/alloy shrinkage compensation arithmetic.
- Core-action planning metadata.
- Cylindrical feed primitive creation.

## Manual GUI smoke test
1. Copy `Mod/WaxMold` into the FreeCAD user `Mod` directory.
2. Restart FreeCAD and select the **WaxMold** workbench.
3. Create or import a single closed solid and select it.
4. Run **Analyze Pattern** and **Validate Shape**.
5. Run **Analyze Draft**, enter a pull vector and minimum draft angle.
6. Run **Create Parting Plane Proposal** and inspect its position and normal.
7. Run **Create Experimental Mold Blank** with conservative dimensions.
8. Confirm the generated objects appear and the source pattern was not changed.

## Automated testing status
The macro has been added but has not yet been executed in a FreeCAD runtime. Integration testing is intentionally deferred until the workbench reaches a coherent milestone.

## Known prototype limitations
- Draft screening samples only one normal per face; it does not detect visibility-based undercuts or local variation on curved faces.
- Parting plane is based on a bounding-box projection midpoint, not geometric optimization.
- Mold blank assumes a global XY parting plane and uses a global Z split; it does not yet use the proposed plane.
- Mold blank requires exactly one valid solid.
- Core and feed helpers create planning metadata / primitives only.
- No wax-flow, pressure, thermal, solidification or structural simulation is implemented.
