# Architecture

## Principles
- Keep geometry operations separate from GUI commands.
- Never silently modify the source pattern; create new document objects.
- Keep wax shrinkage and alloy casting shrinkage as separate process inputs.
- Treat automated suggestions as reviewable proposals, not manufacturing approval.
- Use FreeCAD document properties for persistent, editable design parameters as the workbench matures.

## Current modules
- `analysis.py`: read-only topology and bounding-box inspection.
- `validation.py`: basic solid and B-rep checks.
- `pull_direction.py`: vector normalization, face-normal sampling and projection helpers.
- `draft_analysis.py`: approximate per-face draft screening.
- `parting.py`: bounding-box mid-projection plane proposal.
- `shrinkage.py`: explicit, independent linear scaling helpers; no process defaults.
- `cores.py`: typed planning metadata for side cores, sliders, lifters and moving cores.
- `feed_system.py`: standalone cylindrical sprue, runner, gate or vent layout primitives.
- `mold_blank.py`: deliberately limited two-plate geometric prototype.
- `Commands.py`: FreeCAD GUI command layer.

## Planned subsystem boundaries
1. Pattern import, topology diagnostics and healing suggestions.
2. Visibility-aware pull-direction, draft and undercut analysis.
3. Parting-line / parting-surface proposals with user-editable boundaries.
4. Core, side-core, slider and lifter geometry with travel envelopes.
5. Wax feed system: sprue, runner, gate and vent sizing/layout.
6. Ejection and cooling layout.
7. Mold base, guides, fasteners and tolerances.
8. Motion, collision and assembly validation.
9. Drawings, BOM and STEP export.

The data model will distinguish the wax pattern scale from the alloy casting scale. The actual workflow must establish whether each scale is applied at the pattern, tooling, or downstream process stage to avoid double compensation.
