# Testing

## Required manual smoke test in FreeCAD 1.0.x
1. Copy `Mod/WaxMold` into the FreeCAD user `Mod` directory.
2. Restart FreeCAD and select the **WaxMold** workbench.
3. Create or import a single closed solid.
4. Select it and run **Analyze Pattern** and **Validate Shape**.
5. Run **Analyze Draft**, enter a pull vector and a minimum draft angle, and review the flagged face indices.
6. Run **Create Parting Plane Proposal** and inspect its position and normal.
7. Run **Create Experimental Mold Blank** with conservative dimensions.
8. Confirm the generated objects appear and the source pattern was not changed.

## Automated testing status
No FreeCAD runtime is available in the GitHub connector environment. These commands have not yet been executed inside the user's FreeCAD 1.0.0 installation. Integration testing is intentionally deferred until the workbench has reached a coherent milestone.

## Known prototype limitations
- Draft screening samples only one normal per face; it does not detect visibility-based undercuts or local variation on curved faces.
- Parting plane is based on a bounding-box projection midpoint, not geometric optimization.
- Mold blank assumes a global XY parting plane and uses a global Z split; it does not yet use the proposed plane.
- Mold blank requires exactly one valid solid.
- Core and feed helpers create planning metadata / primitives only.
- No wax-flow, pressure, thermal, solidification or structural simulation is implemented.
