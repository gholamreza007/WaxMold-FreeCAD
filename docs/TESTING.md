# Focused WaxMold testing

## Automated checks

GitHub Actions runs:

```bash
python -m compileall -q Mod/WaxMold
python -m py_compile tests/focused_mold_smoke.FCMacro
python -m unittest discover -s tests -p "test_*.py" -v
```

The current pure-Python test `tests/test_active_scope.py` guards the active menu boundary and required mold/feed/vent command surface.

## FreeCAD runtime smoke test

Run `tests/focused_mold_smoke.FCMacro` inside the supported FreeCAD 1.0.x runtime. It creates a cube pattern, creates a planar parting proposal, generates two mold halves, checks B-rep validity/solid counts and split-volume conservation, then creates a cylindrical Runner primitive.

This macro is syntax-compiled by CI but is **not executed on GitHub runners**. Record a runtime pass only after executing it in FreeCAD and inspecting the resulting geometry.

## Required validation before manufacture

- Inspect source and generated B-rep validity, solid counts, placements and clearances.
- Check mold-half split-volume conservation and non-overlap.
- Check feed/vent connectivity, cavity intersection, outlet continuity, junction quality and manufacturable section dimensions.
- Run STEP export and reopen the STEP file in a clean CAD document.
- Exercise multiple parting planes and representative complex patterns, including multi-solid and high-face-count cases.
- Do not interpret heuristic draft/undercut/parting rankings as proof of release or optimality.
- The current straight cylindrical feed/vent primitive is not a connected route design.
