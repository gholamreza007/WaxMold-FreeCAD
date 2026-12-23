# Active Scope — WaxMold Mold / Feed / Vent

Effective date: 2026-12-23

## Current product boundary

The active workbench is deliberately focused on exactly three workflows:

1. **Mold construction**
   - Pattern import/inspection and geometric validation.
   - Pull direction, parting-surface/parting-location proposals and manual editing.
   - Mold blank and split-piece generation.
   - Multi-piece mold planning, with target support up to 200 parting locations and 200 independent pieces.
   - Automatic candidate ranking plus manual add/remove/edit/merge controls.
   - Cores and side actions only where necessary to create the requested mold geometry; no separate slider mechanical engineering suite.

2. **Wax feed system**
   - Sprue, Runner and Gate.
   - Connected 3D route graph with branches and curved paths.
   - Editable route nodes, segment geometry, cross-sections and junctions.
   - Cavity connection checks, continuity and geometric interference checks.
   - Parametric CAD generation and STEP export.

3. **Air vent system**
   - Identify likely air-trap regions from cavity/fill direction and geometry.
   - Suggest vent outlets/routes.
   - Create parametric vent grooves/channels with editable width, depth and route.
   - Check connection to exterior, interference and interaction with parting surfaces.
   - Keep gas-flow/air-trap results classified as screening until validated against appropriate process data.

## Explicitly out of active scope

These features must not appear in the focused workbench menus/toolbars and must not consume current implementation effort:
- Thermal CAE and solidification/enthalpy analysis.
- General-purpose CFD/solver infrastructure.
- Gmsh meshing, mesh diagnostics, mesh repair, mesh revision and field remapping.
- Wax process thermal/rheology CAE beyond data needed to size or check the current feed design.
- Tree assembly, ceramic shell, dewax and burnout.
- Casting system and casting CAE.
- Post-casting, quality/metrology and inspection workflows.
- CAM, machining planning and toolpath generation.
- Slider structural/thermal/tolerance engineering and unrelated machine mechanisms.
- General project/material/data platform expansion not needed for mold/feed/vent authoring.

The full historical source is preserved on `archive/full-project-2026-12-23`; scope removal from the active interface is not deletion of the historical work.

## Engineering rules

- Never invent material/process values. Require explicit user/supplier/literature/measured inputs and preserve units, source and validity.
- Distinguish geometric checks, heuristic screening, engineering estimates and validated predictions.
- Do not call a parting layout optimal unless the search space, objective and convergence are stated and verified.
- Do not call a vent path sufficient merely because it reaches the exterior; check manufacturable groove geometry and cavity connection.
- Boolean geometry must be checked for validity, solid count, volume conservation, overlap and source immutability.
- A GUI command is not complete until it has FreeCAD/OpenCascade runtime coverage.
- Keep the implementation desktop-capable and algorithmically complete; do not reduce algorithms for the phone.

## Immediate implementation order

1. Focused workbench UI: mold / feed / vent only.
2. Reliable mold stock and parting workflow; explicit manual controls and robust multi-solid handling.
3. Connected editable Sprue/Runner/Gate route editor and smooth swept geometry.
4. Vent candidate detection and editable vent-channel generation.
5. Geometry validation, clash checks, STEP export and FreeCAD runtime macros.
6. Only after the CAD workflow works end-to-end, add process-informed screening for filling and air evacuation.

## Current baseline limitations

The pre-existing implementation is a prototype:
- Parting surfaces are currently planar proposals.
- Multi-piece mold splitting uses planar half-spaces and is not a robust general 200-piece optimizer.
- Feed CAD helper currently creates isolated cylinders only.
- Vent CAD is not yet a full connected vent-route workflow.
- Existing tests and historical CI do not establish live FreeCAD runtime correctness.

These are explicit work items, not hidden assumptions.
