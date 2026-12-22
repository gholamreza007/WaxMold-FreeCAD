# WaxMold Workbench for FreeCAD

A semi-automated mold-design workbench for wax injection tooling used in investment casting.

> **Status: early development (0.4.0-dev).** The current baseline provides workbench registration, pattern inspection, B-rep validation, sampled draft screening, directional undercut candidate screening, a bounding-box parting-plane proposal, adjacent-face-normal silhouette edge candidates, separate wax/alloy compensation helpers, planar core geometry proposals, cylindrical feed primitives, and an experimental two-plate mold-blank generator. It is not a production mold-design, moldflow, or casting simulation system.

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
- **Analyze Draft** — samples trimmed faces for a selected pull direction and flags low-draft candidates. It is a screening aid, not a complete release solver.
- **Screen Potential Undercuts** — uses directional ray-occlusion samples to flag possible side-action faces and, when any are found, creates a red review compound on the original face locations. This is a visual marker only; it does not generate a slider or prove a side action is required.
- **Create Parting Plane Proposal** — creates a visible plane at a user-entered distance from the minimum of the shape's projection along a user-selected pull direction.
- **Find Silhouette Edge Candidates** — highlights existing B-rep edges whose adjacent face normals indicate opposed pull sides or a near-tangent boundary. This is useful for prismatic/polyhedral geometry, but it does not reconstruct continuous silhouette curves on curved faces or optimize a parting line.
- **Create Core from Selected Face** — creates a prism insert and swept travel envelope from one selected planar face. Curved cores, shutoffs, retainers and full motion validation are not implemented.
- **Create Mold Blank from Parting Plane** — uses a selected pattern plus its linked WaxMold plane proposal; validates source-pattern identity, pull direction and stored offset before generating the halves.
- **Create Experimental Mold Blank** — creates two oriented mold halves along a user-selected pull vector, with a user-entered distance from the pull-side minimum (or a programmatic split fraction) and separate pattern cuts. The split remains planar and perpendicular to the pull direction; it is not derived from the silhouette candidates. The parting-plane command now passes its stored offset into mold generation and records the source plane link; this does not yet create a curved parting surface.

## Dimensional compensation
Wax shrinkage and alloy casting shrinkage are separate sequential stages. The helper calculates the combined tooling factor from two independently entered percentages; the geometry scaling helper applies a uniform scale about a chosen centre. No material defaults are assumed. Values must be calibrated for the actual wax, alloy, process and foundry.

## Engineering limitations
Core-action metadata and feed-component helpers remain early engineering tools. Limited steady 1-D hydraulic/thermal solvers and a quasi-steady 1-D vented-front filling model now exist for feed networks. They do not constitute transient 3-D mold-cavity filling, air-compression/finite-vent analysis, freeze-off, ejection, cooling or complete moving-part collision. The workbench does not replace Moldflow or casting-process validation.

## Testing
A one-run FreeCAD integration macro is provided at [tests/run_smoke.FCMacro](tests/run_smoke.FCMacro). GitHub Actions checks Python syntax only; it does not execute FreeCAD or validate OpenCascade Boolean operations. Runtime geometry tests must be run in FreeCAD 1.0.x before relying on generated tooling.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/TESTING.md](docs/TESTING.md).

## License
GPL-3.0-or-later. See [LICENSE](LICENSE).

The slider concept now includes a derivative carriage plate with a four-hole core-mount pattern and a separate matching frame flange. These are layout/prototype solids only; mechanical strength and fastener design are not validated.

The slider mounting prototype now includes a matching frame flange and a schematic four-bolt/four-nut set. Fastener threads, washers, locking, preload and structural sizing remain outside the current model.

The workbench now includes sampled full-slider motion analysis. It checks every shaped object in a moving assembly group against every shaped object in a fixed-frame group over the core travel and reports collision/clearance results. This is not a continuous collision proof.

Slider motion setup now separates available core stroke, mechanical limits, home position and working position. Motion analysis can use the configured operating interval instead of assuming the full core travel.

The workbench can now create assembled and exploded visual snapshots of selected slider components. Snapshots use independent shape copies and do not move the source parts; they are not a constraint-based assembly or kinematic animation.

The workbench can generate separate closed/home and open/working geometry snapshots for a slider. All moving parts translate together while fixed-frame parts remain stationary; source geometry is preserved. These are static states, not a live animation.


## Machining analysis and tool-motion screening

The workbench includes cutter/holder/neck access screening, cylindrical-bore and narrow-gap candidate detection, internal-radius checks, approximate helical cutter geometry, conservative tool-assembly envelopes, linear approach sweeps, fixed-axis polyline feed sweeps, discrete tool-pose sequences and a fixed-axis continuous rotary sweep. The **Run Comprehensive Machining Assessment** command combines full-sphere sampled direction screening with the cylindrical, narrow-gap and internal-radius reports, then ranks the sampled approach axes.

The direction field is a finite Fibonacci-sphere sample (6–512 axes), not exhaustive optimization over the continuum. This is a geometry-analysis subsystem, not a complete CAM package: it does not generate production NC/G-code, provide simultaneous continuous five-axis collision proof, calculate feeds/speeds or cutting forces, or postprocess for a particular machine. No machine model is required; optional obstacle solids can be selected from the part/setup geometry.


## Geometry-driven CAM planning (experimental)

- **Create CAM Tool Definition** builds a user-dimensioned library record for flat/ball/bullnose endmills, drills, reamers, taps, chamfer mills, lollipop, dovetail, T-slot and spot-drill tools. Dimensions are entered by the user; no manufacturer data or cutting parameters are invented.
- **Build Integrated CAM Plan** performs full-sphere sampled planar-face accessibility screening, B-rep feature recognition, per-feature tool matching, fixed-axis 3-axis planar finishing and sampled surface-normal 5-axis finishing, plus depth-matched drill/reamer centerline candidates for recognized full cylindrical bores, explicit face-index/thread-assignment tap centerlines, and narrow-gap matching to selected flat endmills.
- When a raw-stock solid and a flat endmill are supplied, the planner can generate a coarse 2.5D raster stock-roughing candidate. It then estimates remaining stock by Boolean subtraction of the generated nominal cutter sweeps.
- Cutter, shank and optional holder envelopes are swept along generated path segments. Variable tool-axis changes are subdivided and guarded by a conservative angular-displacement margin; selected obstacle solids and shank/holder interference with the target and remaining stock are checked. Finishing/drilling cutter engagement is intentional; raster roughing overlap with the final part is separately flagged.
- An optional user-entered stock allowance creates a separate semi-finishing pass before the final surface pass. A greedy nearest-endpoint optimizer orders paths and reverses individual paths within each operation/tool group to reduce estimated inter-path transfer distance.

**Important scope boundary:** this is an experimental geometry-driven CAM planner, not a production CAM/postprocessor. It does not yet generate adaptive pocket clearing, offset-contour roughing, safe linking/retract/ramp moves, synchronized tapping cycles (only explicitly assigned tap centerlines), automatic chamfer/dovetail/T-slot paths, or machine-specific NC/G-code. 5-axis surface paths use sampled surface normals; the collision check bounds the orientation change between samples with a conservative clearance margin rather than constructing an exact continuous rotary B-rep. Cutter sweeps use simplified nominal cylinder, cone, frustum or spherical-head geometry, not measured flute profiles. Feeds/speeds, cutting forces, deflection, chatter, thermal effects and surface quality are not predicted. Verify all paths in FreeCAD and a suitable CAM simulation before any physical machining.


## Product scope and roadmap

The long-term target is a professional engineering suite for wax-injection tooling and the complete investment-casting chain, including wax process CAE, tree assembly, ceramic shell, dewax/burnout, metal casting, post-casting, quality/metrology and machine-aware CAM. Sand casting is out of scope and is planned as a separate workbench. These are roadmap targets, not claims about current implementation.

See [docs/ROADMAP.md](docs/ROADMAP.md) for the complete product definition, engine boundaries and phased delivery plan. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for current module notes and target architecture, and [docs/TESTING.md](docs/TESTING.md) for validation and release gates.


## Shared engineering core (initial implementation)

The first FreeCAD-independent Core Platform modules are implemented: explicit unit-aware quantities, provenance-aware material property/record contracts, and engineering-result maturity and validation metadata. A standard-Python unit-test suite covers these contracts. The shared core is foundational infrastructure rather than a populated material database; a limited transient thermal-conduction solver prototype is described below.

Run the pure-Python tests with:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```


The shared core also includes a versioned project data model with stable IDs, object revisions, JSON serialization and reference-integrity checks, plus unit definitions for common casting and thermal calculations. Project persistence inside FreeCAD documents and automatic schema migration are still planned.


The first FreeCAD persistence adapter is available in `WaxMold.freecad_project`. It stores versioned project metadata and engineering objects as native FreeCAD document objects, including persistent IDs and dependency links. The integration macro is `tests/test_freecad_project.FCMacro`; it must be run inside FreeCAD to verify actual FCStd save/reopen behaviour.


### Versioned material library (initial data layer)

`WaxMold.material_library` provides stable material IDs, per-entry revisions, JSON import/export, searchable categories (wax, alloy, ceramic, mold material, binder, tooling and equipment), provenance-status filtering, tags and reference-protected deletion. It deliberately contains no invented default material properties. Populate it only with sourced, measured or calibrated data and preserve the stated validity range and units.


Material entries can also be stored inside a FreeCAD project: `WaxMold.freecad_project.add_material_to_project` and `read_material_from_project` preserve the material ID, revision and typed property provenance in the `.FCStd` document. The FreeCAD integration macro now covers this path, but must still be run inside FreeCAD for runtime verification.


### Wax injection process model (initial data contract)

WaxMold now includes `WaxProcessRecipe` and `ProcessParameter` for traceable wax-injection cycle definitions. Settings are unit-checked and retain provenance, data status, uncertainty and optional operating ranges. Drafts can be incomplete and explicitly report missing required settings. Recipes can be saved into a FreeCAD project and linked to material records. This is process-data management only; it does not yet simulate wax flow, injection heat transfer, air traps, solidification or ejection.


### Parametric wax-feed network (geometry contract)

The new WaxMold.feed_network module models branched sprue/runner/gate/vent networks with explicit coordinate units, 3D polylines, constant or variable circular/rectangular/trapezoidal cross-sections, geometric volume accounting and connectivity diagnostics. Feed networks persist in FreeCAD projects and can link to material records. The reported volumes and hydraulic diameters are geometric quantities. The separate `WaxMold.feed_network_flow` module now solves steady 1-D Newtonian laminar pressure-flow networks with junction pressure balance. It is a screening model, not transient 3-D mold filling. The `WaxMold.feed_network_thermal` module additionally transports sensible/latent enthalpy through a fully filled steady network using adaptive axial integration and mass-weighted junction mixing. This is not a moving-front or conjugate mold/wax simulation. The `WaxMold.feed_network_coupled` coordinator iterates the hydraulic viscosity and thermal enthalpy solution to declared steady fixed-point tolerances and stores a reproducible snapshot of the geometry, material models, boundary data and solver controls; it is still 1-D screening, not transient 3-D injection CAE. The `WaxMold.feed_network_filling` model additionally advances fronts through a directed acyclic, vented feed network using quasi-steady pressure redistribution, event-limited time steps and inlet = filled + vented volume conservation. It supports either ideal uniform-pressure vents or optional explicit compressible laminar vent ducts coupled to each moving front; the latter requires caller-supplied gas properties and an absolute outlet pressure. It enforces a laminar Reynolds-number validity gate and stores full model/input provenance. Wax rheology may be a Newtonian temperature curve or a bounded apparent-viscosity temperature/shear surface, iterated with a damped fixed-point solver using an approximate hydraulic shear-rate estimate. The solver also supports a shared gas-vent duct graph in which multiple moving fronts inject into common manifolds; source-node mapping is explicit and gas pressure is coupled iteratively to the wax network. A residual feed-network gas-compartment tracker identifies vented/trapped pockets, tracks mass through topology splits, and records vent mass exchange; a separate polytropic calculator estimates sealed-gas pressure rise. The transient filling solver can optionally couple tracked trapped-pocket mass and isothermal ideal-gas pressure back to active wax fronts, with adaptive residual-volume limits and explicit air-lock rejection. This remains feed-network-only screening and is not coupled to CAD cavity volumes or gas thermal transfer. A new `WaxMold.freecad_cavity_geometry` adapter extracts explicitly selected closed FreeCAD solids into a versioned SI manifest (volume, area, centroid, bounds, topology counts), can spatially verify an explicitly supplied gate point against a feed-network node within a caller-declared tolerance, and persists the manifest in native `.FCStd` project records. Without the optional gate-point check, the node association remains unverified; it does not yet add cavity volume to the filling solver. CAD-inferred cavity gas topology and 3-D pocket evolution are not modelled. It only fills the network segments supplied; it is not a mold-cavity 3-D simulation. A versioned `WaxMold.feed_filling_request` contract binds exact feed-network and rheology revisions, material/process references, boundary data and solver controls before execution.


### Wax rheology data

WaxMold now has traceable rheology datasets for Newtonian temperature curves and apparent-viscosity surfaces over temperature and shear rate. Data points preserve source, status and optional uncertainty. Interpolation is bounded by supplied measurements; extrapolation is rejected. This is a material-data and interpolation contract. The 1-D hydraulic solver also supports apparent-viscosity surfaces through a damped fixed-point coupling to an approximate pipe-wall shear-rate estimate; it rejects queries outside measured temperature/shear-rate bounds.


### Wax-flow analysis request contract

A solver-neutral request model now connects the feed network, wax material, rheology data and process recipe. It validates mesh sizing, inlet/outlet/wall boundary conditions, units and geometry tags, and persists with native dependencies in .FCStd. The request contract still prepares the external/embedded CAE adapter layer. A separate limited 1-D hydraulic network solver is implemented; the request contract is not yet wired to transient 3-D flow simulation.


### Transient thermal conduction prototype

A first transient thermal solver is now implemented in `WaxMold.transient_thermal_solver`. It supports linear tetrahedral meshes, homogeneous or explicit elementwise materials, sourced enthalpy and isotropic conductivity models, backward-Euler/Picard/PCG integration, fixed-temperature, heat-flux, convection, radiation and adiabatic boundaries. Thermal contacts are explicitly classified as perfect-bonded (conformal shared nodes), finite-resistance (duplicated coincident triangular faces with constant or temperature-dependent conductance), or undefined; undefined contacts are rejected before solving.

Optional adaptive time integration uses one full backward-Euler step versus two half steps, a maximum scaled nodal temperature-error estimate, bounded safety-factor step control, rejection/retry, and explicit minimum/maximum step and attempt limits. The solver returns `computed_unvalidated`; temporal error control is not spatial error control or physical validation. Current limits include linear tetrahedra/triangles, isotropic conductivity, lumped capacity, conforming contacts, no mortar/gap-radiation model, and no independent or experimental benchmark. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/TESTING.md](docs/TESTING.md).

### Mesh artifact contract

WaxMold now has a typed mesh-artifact record with topology/format, generator provenance, source geometry references, physical groups, counts, checksum field and quality metrics. It rejects incomplete validated-mesh records and persists in FCStd. Mesh generation, file inspection and automatic quality measurement are not implemented yet; this is the data contract for those adapters.


### Geometry-to-mesh mapping

The mesh adapter now models stable document/object/Face/Edge/Solid references, fluid-volume and boundary physical groups, and a versioned mesh-generation request tied to a wax-flow analysis. It validates required region roles and boundary mappings. Actual B-Rep extraction, fluid-domain construction and mesh generation are still pending.


### Gmsh mesh generation backend

An optional Gmsh Python API backend now generates tetrahedral volume meshes from an exported CAD file, creates named physical groups from explicitly resolved Gmsh entity tags, applies mesh-size/curvature controls, writes MSH output and records counts, version, checksum and minimum scaled-Jacobian diagnostics. It requires an explicit geometry-entity resolver and refuses unsupported boundary-layer requests. It does not yet resolve FreeCAD Face references automatically; generated meshes are not automatically marked validated.


### FreeCAD-to-Gmsh entity resolution

A strict resolver now maps live FreeCAD Face/Solid references to imported Gmsh OCC entities using area/volume, center-of-mass and bounding-box signatures. It requires an explicit tolerance and rejects zero or multiple matches. Current implementation assumes millimetre STEP coordinates and single-solid objects; it does not silently guess ambiguous face identities.


### FreeCAD geometry export

The mesh pipeline can now export only the CAD objects referenced by a mesh request to STEP, validating object/face references and single-solid requirements and recording the output SHA-256. This provides the geometry hand-off to the Gmsh backend; live FreeCAD/Gmsh execution still needs environment validation.


A live integration smoke macro (`tests/test_gmsh_live.FCMacro`) exercises FreeCAD STEP export, geometric entity resolution and Gmsh tetrahedral meshing when run in a FreeCAD Python environment with Gmsh installed.

The Gmsh backend records the requested size-growth factor but currently flags it as unapplied; it does not claim a calibrated element-growth constraint.


The mesh request can optionally define local refinement size and distance. Gmsh applies a distance/threshold background field around resolved inlet and outlet surfaces, refining injection and vent regions without changing the global target size. Both controls are explicit, unit-aware inputs and are recorded in the generated artifact metadata.


The Gmsh pipeline now performs tetrahedral connectivity screening: isolated nodes, duplicate and degenerate elements, boundary/non-manifold face incidence, and minimum Gmsh SICN. Detailed findings are stored with the artifact; only meshes passing the configured screening criteria receive `validated` status. This is not a claim of solver or engineering validation.


### Geometric mesh screening

The Gmsh path now additionally computes signed tetrahedron volume, detects inverted/zero-volume cells, reports edge-length extrema and a transparent edge-to-minimum-altitude aspect ratio. Aspect-ratio acceptance remains opt-in; no universal threshold is assumed. This remains mesh screening, not solver or engineering validation.
