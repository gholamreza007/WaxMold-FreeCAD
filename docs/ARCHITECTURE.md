# WaxMold focused architecture

Current active scope: mold construction, connected feed channels and vent grooves. Historical architecture is preserved in [project_archive](project_archive/README.md) and branch [archive/full-project-2026-12-23](https://github.com/gholamreza007/WaxMold-FreeCAD/tree/archive/full-project-2026-12-23).

## Runtime entry points

- `Init.py`: FreeCAD module hook.
- `InitGui.py`: focused menus/toolbars only; imports `WaxMold.FocusedCommands`.
- `FocusedCommands.py`: pattern, parting, mold stock, feed-network, vent-groove and STEP commands.

## Active modules

- `analysis.py`, `validation.py`: pattern B-rep inspection and integrity checks.
- `pull_direction.py`, `draft_analysis.py`, `undercut_analysis.py`: pull direction and geometric screening.
- `parting.py`, `parting_optimizer.py`: manual/planar parting proposals and heuristic candidate ranking.
- `mold_blank.py`, `multi_piece_mold.py`: two-half and planar multi-piece stock generation.
- `feed_network.py`: unit-aware directed graph, nodes, centerlines, sections and topology metrics.
- `feed_cad.py`: FreeCAD pipe-shell sweeps, node junctions, Boolean union, optional gate-to-cavity contact, mold channel subtraction, parametric JSON feature and planar vent-groove subtraction with optional cavity-inlet contact.
- `vent_screening.py`: upward-facing high-point candidate ranking and selectable FreeCAD markers; screening only.
- `feed_system.py`: simple standalone cylindrical component primitive.
- `step_export.py`: export selected solid mold/feed components as STEP.

## Geometry integrity

Feed generation requires one connected graph with Sprue and Gate segments, finite node/route coordinates, consistent node endpoints and valid section dimensions. CAD generation must resolve to one valid solid. The node overlap spheres are explicit geometry, not invisible topology; inspect and blend their bulbs.

Vent generation requires finite path points, positive dimensions, a nonzero surface normal, route samples within tolerance of the selected mold surface, a final point near a B-rep edge, measurable material removal, and a valid one-solid result. The source mold object is unchanged.

## Current limitations

Arbitrary curved parting surfaces, globally optimized multi-piece topology, automatic Gate sizing, cavity connectivity inference, wall-thickness optimization, moving-front air-trap prediction, automatic outlet routing, vent sizing/flow prediction and physical process validation remain open. No industrial readiness claim is made.
