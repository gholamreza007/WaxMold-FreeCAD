# WaxMold — FreeCAD Workbench

**Current active scope:** mold construction, wax feed channels (Sprue / Runner / Gate), and air vent paths. See [docs/ACTIVE_SCOPE.md](docs/ACTIVE_SCOPE.md).

The workbench UI is intentionally narrowed to the mold/feed/vent workflow. Earlier mesh, thermal, solver, CAM, slider-engineering and downstream investment-casting research is preserved in the [project archive](docs/project_archive/README.md) and on branch [archive/full-project-2026-12-23](https://github.com/gholamreza007/WaxMold-FreeCAD/tree/archive/full-project-2026-12-23).

## Current functional baseline

- Pattern inspection, B-rep validation and draft screening.
- Planar parting proposals, manual planar-face proposals and edge-based silhouette candidates.
- Prototype two-half mold blank and multi-piece planar stock partitioning.
- Straight cylindrical Sprue / Runner / Gate / Vent primitives.

## Important limitations

The current feed command creates isolated straight cylinders; it is not yet a connected curved/branched route editor. Vent-path detection and full parametric vent-groove generation are not yet implemented. Parting proposals remain planar/edge-screening prototypes; multi-piece splitting is not a validated automatic optimizer. All generated geometry must be inspected and runtime-tested in FreeCAD/OpenCascade before manufacture.

The target design requirements include up to 200 parting locations and 200 independent pieces, automatic candidate ranking with manual editing, connected curved/branched feed paths, and editable vent channels. These are development targets, not claims about current implementation.

## Installation and tests

Install the `Mod/WaxMold` directory in the FreeCAD Mod folder and restart FreeCAD. Pure-Python tests can be run with:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

This suite does not replace FreeCAD runtime testing. See [docs/TESTING.md](docs/TESTING.md).
