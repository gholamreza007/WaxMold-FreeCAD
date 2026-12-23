# WaxMold — Project Archive and Handoff

Snapshot date: 2026-12-23  
Repository: `gholamreza007/WaxMold-FreeCAD`  
Pre-scope-narrowing commit: `912a7a43b845505a2ab57d6a4284d6653f1fce3e`  
Immutable code snapshot branch: `archive/full-project-2026-12-23`

## Purpose

This folder is the handoff record for all work completed before narrowing the active product to **mold construction, wax feed/runner channels, and air-vent paths**. It records architecture, implemented subsystems, known limitations, validation status, user requirements, and deferred roadmap. The complete source snapshot is preserved on the archive branch above; the Git history also retains the original commits. The active `main` branch is being simplified for the immediate mold-design task.

## User requirements captured

- Professional FreeCAD workbench for designing molds used in wax pattern / investment-casting workflows.
- Current active task only: mold construction, feed channels (Sprue / Runner / Gate), and air venting paths.
- Do not spend current development effort on casting simulation, thermal CAE, mesh repair, CAM, post-casting, quality systems, or other downstream workflows.
- Mold layout should support up to **200 parting surfaces/locations** and up to **200 independent mold pieces**, subject to geometric-kernel limits and validation. The software should rank/propose a good arrangement automatically, while allowing manual selection, editing, deletion and combination of parting locations.
- Feed layout should support Sprue, Runner and Gate, including branched and curved connected paths that connect to the cavity.
- Venting should identify likely trapped-air regions, propose exhaust routes, create adjustable vent grooves/channels (width/depth), and check their relation to parting surfaces.
- Keep engineering limitations explicit. A preview or heuristic is not an optimized/validated design.
- No algorithmic capability reductions merely because the current development device is an Android phone; the intended future runtime includes desktop systems.

## Previous architecture and implemented areas

The pre-narrowing codebase included the following substantial work. This list describes code/contracts that existed; it does not imply production readiness.

### Core platform and data integrity
- Unit-aware quantities, conversions and dimensional checks.
- Engineering data records with provenance categories: user-entered, literature, supplier, measured, calibrated and approved; validity ranges and uncertainty.
- Engineering result maturity/status levels; validated predictions require evidence.
- Project model with UUIDs, revisions, serialization, schema versioning and links.
- FreeCAD native project persistence adapter with save/reopen integration macro.
- Versioned material library with provenance and no fabricated default material properties.
- Typed wax process recipes and rheology data contracts.

### Mold and geometry
- Pattern inspection and basic shape validation.
- Draft and undercut screening.
- Pull-direction ranking and planar parting candidate ranking.
- User-positioned planar parting plane and manual planar-face proposal.
- Silhouette-edge candidates based on adjacent-face normals (screening only).
- Two-plate mold blank generation with separate pattern-half cuts and volume checks.
- Multi-piece stock partitioning from multiple planar proposals; rectangular/cylindrical/polygonal/custom stock options.
- Core/slider geometry and extensive slider hardware/motion/structural tools.
- STEP export helpers.

### Feed and wax process research
- `feed_system.py`: simple standalone cylindrical Sprue/Runner/Gate/Vent component generator. This is only a primitive geometry helper, not a connected route-network editor.
- Feed network data model with 3D nodes/segments, sections, topology and volume/length screening.
- Steady 1D feed-network hydraulics; Newtonian circular Hagen–Poiseuille solution and documented approximations for non-circular/tapered sections.
- Quasi-steady 1D filling front with apparent viscosity updates, trapped gas ideal/polytropic compression, compartment split/merge and simplified vent resistance.
- Typed requests binding network/rheology revisions, process parameters and units.
- Wax rheology temperature/shear data surfaces with bounded interpolation and no extrapolation.

### Mesh and numerical infrastructure (deferred)
- Gmsh backend contracts, STEP import/physical regions/tetra mesh generation and local refinement.
- Mesh quality validation, defect localization and compressed checksummed diagnostic sidecars.
- Mesh revision history, conservative repair planning, repair contracts, preflight, discrete surfaces/volumes, local remesh/stitching, boundary conformity, field transfer and conservation audits.
- Cavity CAD-to-mesh volume and sampled surface audits, regional mapping and geometry gate.
- Live FreeCAD/Gmsh smoke macro exists, but live runtime was not executed in the documented CI checks.

### Thermal and other CAE (deferred)
- Data-driven enthalpy, phase change, conductivity and contact conductance models.
- Linear tetra transient thermal conduction solver with adaptive time stepping and energy audit.
- Thermal convergence and spatial error screening.
- Extensive CAM/machining, slider engineering, motion and assembly-analysis modules.

## Validation evidence at handoff

- Latest recorded main-branch commit before narrowing: `912a7a43b845505a2ab57d6a4284d6653f1fce3e`.
- Latest recorded Python unit-test run: **674 tests passed**.
- Recorded CI workflows for Python syntax/tests and FreeCAD install-package build succeeded at that point.
- These results are historical handoff evidence, not proof that the current focused branch still passes after changes.
- Pure-Python tests do not validate FreeCAD GUI, OpenCascade booleans, Gmsh integration or physical process performance.
- FreeCAD and Gmsh live runtime tests had not been executed at handoff.
- No feature should be called industrially validated without geometry-kernel runtime tests and independent/physical evidence.

## Deferred product roadmap (preserved for later)

0. Core architecture and project/data platform  
1. Mold CAD completion  
2. Mold assembly  
3. Wax feeding  
4. Wax process CAE  
5. Wax thermal behaviour and ejection  
6. Tree assembly  
7. Ceramic shell  
8. Dewax and burnout  
9. Casting system  
10. Casting CAE  
11. Post-casting  
12. Quality and metrology  
13. CAM completion  
14. Industrial validation

For the immediate work, only the mold CAD, mold partitioning, feed-channel geometry and vent-path design parts of phases 1–3 are active. All downstream phases remain deferred, not discarded from the historical archive.

## Important known limitations at handoff

- Existing parting methods were planar proposals; curved analytic parting-surface reconstruction and globally optimal parting topology were not solved.
- Existing multi-piece mold algorithm partitioned stock with planar half-spaces. It did not establish arbitrary curved parting surfaces or robust automatic 200-piece optimization.
- Existing feed geometry command was only a cylindrical primitive. It did not provide a connected editable route graph, smooth multi-segment sweeps, junction blending, cavity connectivity validation or automatic sizing.
- Existing venting code and gas-network models were research-level simplified models; they were not a complete CAD vent-groove design workflow.
- Mesh repair, thermal, and flow numerical components were not integrated into a validated end-to-end production workflow.
- FreeCAD/OpenCascade runtime and real project geometry testing remain essential.

## Resume instructions

1. Read `ACTIVE_SCOPE.md` first for the current focused product scope.
2. Read this archive document for the complete pre-narrowing handoff.
3. For the complete pre-narrowing source, inspect branch `archive/full-project-2026-12-23`.
4. Continue active work on `main`; do not cherry-pick deferred CAE/CAM subsystems into the focused UI unless the user explicitly reopens that scope.
5. Keep the historical archive branch intact.
