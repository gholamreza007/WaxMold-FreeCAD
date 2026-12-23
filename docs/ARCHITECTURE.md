# WaxMold focused architecture

Current active scope: mold construction, feed channels and air vent paths. The complete historical architecture is preserved in [project_archive](project_archive/README.md) and branch [archive/full-project-2026-12-23](https://github.com/gholamreza007/WaxMold-FreeCAD/tree/archive/full-project-2026-12-23).

## Runtime entry points

- `Init.py`: FreeCAD workbench package initialization.
- `InitGui.py`: focused menu and toolbar registration; imports only `WaxMold.FocusedCommands`.
- `FocusedCommands.py`: GUI actions for pattern inspection/validation, draft and undercut screening, parting proposals, mold stock creation, feed/vent primitives and STEP export.

## Active geometry modules

- `analysis.py`, `validation.py`: pattern B-rep inspection and basic integrity checks.
- `pull_direction.py`, `draft_analysis.py`, `undercut_analysis.py`: pull-axis utilities and screening.
- `parting.py`, `parting_optimizer.py`: manual/planar parting proposals and heuristic candidate ranking.
- `mold_blank.py`, `multi_piece_mold.py`: two-half and planar multi-piece stock generation.
- `feed_system.py`: straight cylindrical Sprue / Runner / Gate / Vent primitive.
- `step_export.py`: export selected solid mold/feed components as STEP.

## Current limitations

The current GUI is a focused prototype, not a complete industrial mold CAD suite. Curved parting reconstruction, globally optimized multi-piece topology, connected editable curved/branched feed routes, automated air-trap detection, parametric vent-groove routing and manufacturing validation remain development tasks. The primitive feed/vent command does not yet construct a connected network.

No GUI command should be described as production-ready solely because it registers successfully. FreeCAD/OpenCascade runtime macros and representative real-part testing are required.
