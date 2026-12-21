# WaxMold Workbench for FreeCAD

A parametric, semi-automated mold-design workbench for wax injection tooling used in investment casting.

> **Status: early development (0.3.0-dev).** The current baseline provides workbench registration, pattern inspection, basic B-rep validation, approximate face-normal draft screening, a reviewable parting-plane proposal, separate wax/alloy compensation factors, core-action planning metadata, feed-component geometry helpers, and an experimental two-plate mold-blank generator. It is not yet a production mold-design or flow-simulation system.

## Target platform
- FreeCAD 1.0.x
- Python bundled with FreeCAD
- Part workbench / OpenCascade geometry

## Install
Copy the `Mod/WaxMold` directory into your FreeCAD user Mod directory, then restart FreeCAD. The workbench should appear as **WaxMold**.

Typical locations:
- Linux: `~/.local/share/FreeCAD/Mod/WaxMold`
- Windows: `%APPDATA%/FreeCAD/Mod/WaxMold`

## Current commands
- **Analyze Pattern** — reports solid count, validity, volume, surface area, bounding box and topology counts.
- **Validate Shape** — checks basic B-rep validity and reports common geometry conditions.
- **Analyze Draft** — samples one normal per face for a selected pull direction and flags faces whose sampled draft is below a user threshold. It is a screening aid, not a true undercut solver.
- **Create Parting Plane Proposal** — creates a visible plane at the midpoint of the shape's bounding-box projection along a user-selected direction. It is a proposal only; it does not find an optimal parting line or shutoff surface.
- **Create Experimental Mold Blank** — creates two touching mold plates around the selected pattern and subtracts the pattern from each plate. This remains a global-Z prototype and is not suitable for manufacturing without substantial review.

## Engineering notes
Wax shrinkage and alloy casting shrinkage are separate sequential stages. The compensation helper calculates the combined tooling factor from two independently entered percentages; no material defaults are assumed. Values must be calibrated for the actual wax, alloy, process and foundry.

Core-action metadata and cylindrical feed-component helpers are currently planning utilities; they do not yet solve core geometry, feed sizing, wax flow, venting, or moving-part collision.

## Development
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/TESTING.md](docs/TESTING.md). A one-run integration macro is provided at [tests/run_smoke.FCMacro](tests/run_smoke.FCMacro).

## License
GPL-3.0-or-later. See [LICENSE](LICENSE).
