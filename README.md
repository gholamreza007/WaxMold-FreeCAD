# WaxMold — FreeCAD Workbench

**Active scope:** construction of wax-pattern molds, Sprue / Runner / Gate feed channels, and air-vent grooves. See [docs/ACTIVE_SCOPE.md](docs/ACTIVE_SCOPE.md).

## Current workflows

- Pattern inspection, B-rep validation, draft and potential-undercut screening.
- Manual and heuristic planar parting proposals.
- Two-half and planar multi-piece mold stock generation.
- Connected branched/curved feed network definition using editable JSON with unit-aware cross-sections.
- Feed network CAD sweep, junction joining, one-solid validation, and optional subtractive channel cutting into a selected mold half (source preserved).
- High-point air-trap candidate screening markers along a user-selected air-rise direction (geometric heuristic only).
- Vent groove CAD sweep with adjustable width/depth, planar parting-surface route sampling, optional cavity-inlet contact check, exterior B-rep-edge outlet check, and subtractive output (source preserved).
- STEP export for selected mold/feed components.

## Feed-network authoring

Use **Feed & Air Vent → Create Connected Sprue / Runner / Gate Network**. The editor opens a JSON definition containing nodes, segments, centerlines and explicit cross-section dimensions. Coordinates are in the declared network unit; section dimensions carry their own units. A connected network must include at least one Sprue and one Gate. Branches are supported. Select no object to create a standalone positive feed solid; select a mold half to cut the feed passage into a copied mold solid; select mold half first and cavity/pattern reference second to also validate each Gate outlet against the cavity surface.

The network is stored in the feature's `NetworkJSON` property. Edit that JSON and recompute, or use **Rebuild Selected Feed Network**. Junction spheres provide boolean overlap; this intentionally creates rounded junction bulbs that must be reviewed and blended/designed for the actual process.

## Vent-groove authoring

Select one mold half (and optionally the cavity/pattern reference second) and use **Create Vent Groove in Mold Half**. Edit the JSON route points, surface normal, width and depth. The current vent route must remain on a planar parting surface, its first point can be checked against the cavity reference, and its final point must lie on a B-rep edge within tolerance and `outlet_reaches_exterior` must be explicitly confirmed. The command creates a new vented-mold object and preserves the source. It checks geometric cutting only; it does not prove that the vent evacuates air adequately.

## Important limitations

- Parting surfaces remain planar proposals; multi-piece splitting is not a globally optimized arbitrary-surface solver.
- The connected feed sweep uses FreeCAD/OpenCascade pipe-shell and Boolean operations. It validates one connected solid but does not automatically optimize runner/gate dimensions, pressure drop, fill balance, cooling, or cavity contact.
- Junction spheres make robust unions but can produce bulbous local passages. Inspect branch flow geometry and apply designed transitions.
- Feed channel cutting requires the route to intersect the selected mold half. Check cavity continuity and wall thickness manually.
- Vent routes must lie on the selected mold surface within tolerance and exit at a B-rep edge. A geometric outlet does not establish process sufficiency, vent resistance or air-trap elimination.
- No live FreeCAD/OpenCascade runtime test is claimed until the smoke macro is run in the target FreeCAD installation.

The full earlier project is preserved in [docs/project_archive](docs/project_archive/README.md) and branch [archive/full-project-2026-12-23](https://github.com/gholamreza007/WaxMold-FreeCAD/tree/archive/full-project-2026-12-23).
