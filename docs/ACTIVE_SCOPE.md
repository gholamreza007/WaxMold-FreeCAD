# Active Scope — WaxMold Mold / Feed / Vent

Effective date: 2026-12-23

## Current product boundary

1. **Mold construction:** pattern inspection, pull direction, draft/undercut screening, parting proposals, mold blanks, planar multi-piece stock splitting and STEP export. Target scale is capped at 200 candidate parting locations and 200 generated pieces per build, subject to CAD-kernel stability; candidate ranking is heuristic and manually reviewable.
2. **Wax feed:** Sprue, Runner and Gate as a connected directed 3D graph. Nodes and curved centerlines, branched routes, unit-aware circular/rectangular/trapezoidal sections, swept CAD solids, junction joining, editable JSON source and optional channel subtraction into a mold-half copy.
3. **Air vents:** manually specified centerline routes on mold surfaces, adjustable rectangular groove width/depth, outlet-to-B-rep-edge check and subtractive generation into a copied mold half. Automatic air-trap suggestions are a later step in this same scope.

## Current implementation details

- `feed_network.py` is the solver-neutral graph and dimensional contract.
- `feed_cad.py` builds connected FreeCAD pipe-shell geometry, adds node junction overlaps, verifies a single valid solid, and stores the editable graph in `NetworkJSON`.
- Feed geometry can be generated standalone or subtracted from a selected mold half without modifying the source object.
- Vent CAD uses a rectangular swept cutter on a planar parting surface, samples the centerline against the selected mold surface, requires the outlet point to lie on a B-rep edge within tolerance, optionally verifies the inlet against a selected cavity reference, and verifies that the result remains one valid solid.
- High-point air-trap screening ranks upward-facing high faces along a user-specified air-rise direction and creates selectable markers. It is a geometry heuristic, not a fill-front simulation.
- GUI commands: Create Connected Feed Network, Rebuild Selected Feed Network, Screen Likely Air-Trap High Points, and Create Vent Groove in Mold Half. Selecting the mold half and then a cavity reference enables gate/inlet contact checks.

## Explicitly out of active scope

Thermal/solidification CAE, general CFD, Gmsh meshing/repair, downstream tree/shell/dewax/casting workflows, post-casting, metrology, CAM and unrelated slider mechanical engineering remain deferred and absent from the active GUI. The full historical code is preserved on `archive/full-project-2026-12-23`.

## Engineering rules

- Never invent material/process values. Require explicit units and source for engineering inputs.
- Separate geometric validity from process adequacy.
- A valid fused feed solid is not proof of correct fill balance or gate sizing.
- A vent groove reaching an external edge is not proof of successful air evacuation.
- Preserve source pattern/mold objects during Boolean generation.
- Treat multi-object mold generation as a document transaction: on any object/property/recompute failure, remove all partial output objects and retain the original document geometry.
- Validate solid count, shape validity, removed volume and STEP round-trip before manufacture.
- Keep desktop-grade algorithms; do not reduce scope for phone hardware.
