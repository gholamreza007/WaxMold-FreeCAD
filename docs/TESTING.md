# Focused WaxMold testing

## CI checks

GitHub Actions runs:

```bash
python -m compileall -q Mod/WaxMold
python -m py_compile tests/focused_mold_smoke.FCMacro
python -m unittest discover -s tests -p "test_*.py" -v
```

Pure-Python tests cover the active scope guard and connected feed graph contracts (branched topology, serialization, isolated nodes, endpoint consistency and unit/section validation).

## FreeCAD runtime smoke test

Run `tests/focused_mold_smoke.FCMacro` inside the supported FreeCAD 1.0.x runtime. It exercises:
- cube pattern inspection and planar split proposal,
- two-half mold generation and pattern split-volume conservation,
- a straight feed primitive,
- a branched Sprue/Runner/Gate feed CAD sweep and single-solid check,
- a rectangular vent groove cut into a copied mold solid, including surface and outlet-edge checks.

CI only syntax-compiles this macro; it does not execute FreeCAD/OpenCascade. Record a runtime pass only after running it in FreeCAD and inspecting the resulting geometry.

## Required pre-manufacture validation

- Inspect all generated B-rep geometry, section transitions, branch bulbs, clearances and wall thickness.
- Verify every Gate actually connects to the intended cavity and does not create unintended leakage paths.
- Verify feed channel subtraction intersects the intended mold half and does not fragment it.
- Verify vent grooves lie on the intended parting surface, open to the exterior and do not weaken critical mold regions.
- Export STEP, reopen in a clean document and compare geometry/solid count.
- Test representative complex parts, high-face-count geometry and multi-piece layouts.
- Geometric checks do not replace process validation for wax filling, trapped-air removal or production sizing.
