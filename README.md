# WaxMold Workbench for FreeCAD

A parametric, semi-automated mold-design workbench for wax injection tooling used in investment casting.

> **Status: early development (0.1.0-dev).** The current baseline provides workbench registration, pattern inspection, geometry validation, configurable shrinkage data, and an experimental two-plate mold-blank generator. It is not yet a production mold-design or flow-simulation system.

## Target platform
- FreeCAD 1.0.x
- Python bundled with FreeCAD
- Part workbench / OpenCascade geometry

## Install
Copy the `Mod/WaxMold` directory into your FreeCAD user Mod directory, then restart FreeCAD. The workbench should appear as **WaxMold**.

Typical locations:
- Linux: `~/.local/share/FreeCAD/Mod/WaxMold`
- Windows: `%APPDATA%/FreeCAD/Mod/WaxMold`

## Initial commands
- **Analyze Pattern** — reports solid count, validity, volume, surface area, bounding box and topology counts.
- **Validate Shape** — checks basic B-rep validity and reports common geometry conditions.
- **Create Experimental Mold Blank** — creates two touching mold plates around the selected pattern and subtracts the pattern from each plate. This is a geometric starting point only; it does not determine a production parting line, draft, shutoffs, slides, cores, gates, vents, or ejection strategy.

## Engineering notes
Wax shrinkage and alloy casting shrinkage are separate parameters. They must be measured and calibrated for the actual wax, process, alloy, tooling temperature, and foundry practice. Do not treat defaults as validated process values.

The mold blank generator assumes the global XY plane as the initial parting plane and uses the selected pattern's global bounding box. Reorient the pattern before use if needed. Always inspect Boolean results and clearances before machining.

## Development
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/TESTING.md](docs/TESTING.md).

## License
GPL-3.0-or-later. See [LICENSE](LICENSE).
