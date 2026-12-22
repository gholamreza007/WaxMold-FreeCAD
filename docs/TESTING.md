# Testing

## Single-run integration test in FreeCAD 1.0.x
The repository includes `tests/run_smoke.FCMacro`. It creates a temporary document and exercises the current geometry/planning modules in one run.

1. Download or clone the complete repository.
2. Open FreeCAD 1.0.x.
3. Run `tests/run_smoke.FCMacro` from the FreeCAD Macro dialog.
4. A successful run prints `WaxMold smoke test: PASS` in the Report view.
5. If it fails, copy the complete Python traceback from the Report view.

The macro checks:
- Part shape analysis and basic validation.
- Pull-direction draft screening and directional undercut candidate screening, including deterministic edge-connected region grouping, source-linked review compounds, conservative lateral-direction screening, and vertex-projected region-span metadata. A pull-aligned box-bottom face is explicitly prevented from receiving a false lateral direction.
- Parting-plane preview, source-pattern association, and B-rep silhouette edge candidate generation. It also passes a positioned plane into mold generation and checks the retained source link and valid halves.
- Two-plate blank Boolean operations, split-volume conservation, non-overlap and explicit split distance.
- Shrinkage arithmetic and uniform geometry scaling about the shape centre.
- Core-action planning metadata, a planar core/travel-envelope proposal, guide rods, rear retainer, two-bore carriage plate, two plain guide bushings, two adjustable stop-collar layout solids and swept-envelope collision/clearance checks.
- Live slider motion preview geometry: moving and fixed display copies start at the configured home position; changing a preview copy does not modify source geometry. GUI timer playback, Qt binding compatibility and frame-rate behavior require manual verification in FreeCAD 1.0.x.
- Slider STEP component collection, including nested group expansion, duplicate removal and source-geometry preservation.
- Cylindrical feed primitive creation.

## Manual GUI smoke test
1. Copy `Mod/WaxMold` into the FreeCAD user `Mod` directory.
2. Restart FreeCAD and select the **WaxMold** workbench.
3. Create or import a single closed solid and select it.
4. Run **Analyze Pattern** and **Validate Shape**.
5. Run **Analyze Draft**, enter a pull vector and minimum draft angle.
6. Run **Screen Potential Undercuts** and review the flagged faces as heuristic candidates.
7. Run **Create Parting Plane Proposal**, enter a distance from the pull-side minimum, and inspect its position and normal.
8. Run **Find Silhouette Edge Candidates** and inspect the highlighted B-rep edges.
9. Run **Create Experimental Mold Blank** with conservative dimensions.
10. To use a specific plane proposal, select both the source pattern and its WaxMold parting-plane object, then run **Create Mold Blank from Parting Plane**. Confirm generated objects appear and the source pattern was not changed.
11. For a generated planar core, select the core and run **Create Slider Guide Rod Layout**; enter rod diameter, lateral margin and engagement length. Inspect the two conceptual guide rods and their clearances.
12. Select the guide-layout group and run **Create Slider Rear Retainer Plate**; enter plate thickness and margins, then inspect the rear cross-plate.
14. For a generated core travel envelope, select that envelope and one or more obstacle solids, then run **Check Core Travel vs Obstacles** and enter the required minimum clearance.

## Automated testing status
The smoke macro is an integration test intended for a real FreeCAD 1.0.x runtime. It has not yet been executed in FreeCAD in this development session. GitHub Actions runs the pure-Python unit suite and syntax-compiles the workbench Python files; passing tests do not validate FreeCAD APIs, OpenCascade geometry, Boolean robustness or manufacturing suitability. Run the macro once at the integrated milestone before relying on any generated geometry.

## Known prototype limitations
- Draft screening uses finite UV sampling and is not a complete release solver.
- Undercut screening uses heuristic ray occlusion. Connected review regions and normal-derived lateral directions are review aids only; vertex-projected spans are not required release strokes (curved-edge extrema may lie between vertices). None of these checks prove mold release, establish collision-free travel, or generate slider geometry.
- Parting-plane proposal is a user-positioned plane perpendicular to the selected pull direction; its coordinate is based on the pattern's bounding-box projection.
- Silhouette candidate screening classifies existing B-rep edges using adjacent face normals. It does not generate analytic silhouette curves on smooth curved faces, solve the optimal parting line or create shutoff surfaces.
- Mold blank supports a user-selected pull direction and either a split fraction, an explicit distance from the minimum projected coordinate, or a validated WaxMold parting-plane proposal linked to the same source pattern. The split remains a plane perpendicular to pull and is not yet derived from silhouette candidates.
- Mold blank requires exactly one valid solid.
- Core geometry currently supports a selected planar face. A conceptual pair of guide-rod envelopes can be generated from a core using **Create Slider Guide Rod Layout**; it does not create mating bores or bushings. **Create Slider Rear Retainer Plate** adds a conceptual rear cross-plate using user-entered thickness and margins; it has no bolt pattern or structural verification. Swept-envelope checks are available for explicitly supplied obstacle solids, but GUI obstacle selection is available through **Check Core Travel vs Obstacles**; multi-component assembly kinematics, guides, retainers and shutoffs are not implemented. A clear result only applies to the supplied shapes and modeled sweep.
- Feed components are geometric primitives without validated sizing or flow simulation.
- A prototype transient thermal-conduction solver is implemented for linear tetrahedra, isotropic material properties, enthalpy-based capacity, selected thermal boundaries, and perfect/finite-resistance contacts. It is not yet validated against an independent solver or experiments. Wax-flow, pressure, solidification, fluid coupling and structural simulation remain unimplemented.

- The carriage is a conceptual cross-plate with two guide bores. Core attachment bolts, bushings, load rating and stress/deflection verification are not implemented.

- **Create Slider Guide Bushings**: select the generated carriage plate and enter radial running clearance to the rod, radial clearance to the carriage bore and optional axial extension. The result is a pair of conceptual annular bushings, not a production bearing specification.

- **Create Slider Stroke Stop Collars**: select the guide-layout group and enter collar width, radial wall, rod clearance and offset beyond the modeled full stroke. The pair is a geometric stop-position proposal only; no locking mechanism or impact rating is included.

- **Create Split-Clamp Slider Stops**: select the guide-layout group and enter collar width, radial wall, rod clearance, post-stroke offset, slit width, lug dimensions, bolt diameter and hole clearance. The macro checks that each collar and schematic fastener is a valid single solid and that document links are preserved. It does not validate clamp force, threads, material strength or impact loading.

- **Add Core-Mount Bolt Pattern**: select a carriage plate and enter nominal bolt diameter, radial hole clearance, offset from the projected core bounds and minimum plate-edge distance. The command creates a derivative plate with four through-holes and preserves links to the source carriage, core and guide layout. Increase the original carriage margins if the requested pattern does not fit. The mating flange and structural/fastener calculations are not included.

- **Create Matching Core-Mount Flange**: select the derivative carriage with its four-hole pattern. The command creates a frame flange with matching through-hole centers, a rectangular core aperture, configurable thickness, aperture clearance, outer edge margin and minimum web. Smoke tests check one-solid validity, links, hole count and the flange-to-carriage contact plane. Vertex-projection aperture sizing and all structural/fastener checks remain unverified.
- The smoke test also checks that the carriage bolt-hole centers lie on the actual carriage plate mid-plane.

- **Create Core-Mount Bolts and Nuts**: select the derivative carriage and its matching flange together. The command creates four hex-head bolt solids and four nut solids. Smoke checks cover object count, individual solid validity, source links and nominal shank diameter. This is not a thread, preload, torque, fatigue or strength test.

- **Analyze Full Slider Motion**: select two document groups and one generated WaxMold core. Choose which group is the moving assembly; the other is the fixed frame. The moving group should contain the core, carriage, flange, bushings and all fasteners that move with them. The fixed group should contain guide rods, rear retainer and other stationary frame parts. Choose position-refinement iterations and required clearance. Each moving component is converted to a linear swept solid over the configured home-to-working interval and checked against every fixed component. This catches interference anywhere along a straight translation, including between endpoint poses; the first issue position is binary-refined. The input now controls position-refinement iterations, not motion samples. Moving/moving pairs are checked once because all moving components share the same rigid translation. The API argument `check_fixed_fixed=True` optionally checks pairs inside the stationary frame. The report separates minimum swept-path clearance from moving/moving and fixed/fixed minimum separation. Smoke tests cover a known mid-stroke collision and a collision located between the two endpoint poses, plus persistent moving/moving and optional fixed/fixed interference. The sweep assumes rigid components with translation along one fixed vector; rotation, deformation, dynamics and multi-axis motion are not modeled.

- **Configure Slider Home / Working Positions**: select a generated core and enter mechanical minimum/maximum plus home/working positions. All positions must lie within the available core travel and home must differ from working. To analyze only this operating interval, select both motion groups, the core and the generated motion-setup object before running **Analyze Full Slider Motion**. The smoke test checks configured positions and verifies the analyzer uses them.

- **Create Slider Assembly / Exploded Snapshot**: select at least two valid solid components and run the command. Choose `assembled` or `exploded`; the latter asks for a visual separation distance. The generated copies retain source links and visual-offset metadata. The smoke macro checks both modes and verifies source shape centers and volume remain unchanged. These are display snapshots, not a motion-capable assembly.

- **Create Closed / Open Slider States**: select moving group, fixed group, generated core and optionally a motion setup. The command creates two groups of independent shape copies. Check that all moving parts receive the same translation, fixed-frame copies remain in place, and source objects are unchanged. The smoke macro verifies both configured positions and fixed-frame preservation.


- **Export Slider Assembly as STEP**: select one or more solid components and/or assembly groups, then run the command and choose a new `.step` or `.stp` filename. Nested groups are expanded and duplicate source objects are exported once. Existing files are not overwritten. The smoke test checks component collection only; the actual STEP file export must be verified in the target FreeCAD 1.0.x runtime and in the receiving CAD system.

- Slider hardware pair checker: a known overlapping pair must be reported as a collision; a measured 0.1 mm gap with 0.2 mm required clearance must be reported as a clearance violation. This is geometric pair screening, not an engineering fit or strength validation.

- Slider fit-rule coverage: generated rods, bushings and carriage are checked together with a deliberately larger global fallback. The three linked interfaces must use their own stored radial clearance and produce no false clearance violations; the report must identify each recognized interface rule.

- Guide alignment test: generated guide rods must pass angular, centerline-spacing and nominal cylinder checks. Stop collar fit test: a 0.05 mm radial gap must override a larger global fallback. Flange contact test: the linked flange/carriage pair uses zero required separation and must not be flagged for clearance violation.

- Core-mount fastener fit test: checks four bolt/nut pairs, actual cylindrical bolt-hole faces and axes in both plates, nominal shank-to-hole radial gap, and nut-bore radial gap. Expected smoke dimensions are 0.20 mm bolt-hole radial gap and 0.20 mm nut-bore radial gap.

- Core-mount socket access smoke test: eight annular tool envelopes (four heads and four nuts) must clear the mounting plates. A synthetic obstacle copied from an envelope must be detected as a blocked access condition. The test does not validate handle swing or real tool standards.

- Assembly/service sequence smoke test: a two-box case must pass when the selected approach direction is clear and fail when the earlier-installed box blocks the later part's swept approach corridor. The test also verifies reverse disassembly ordering.
\n\n- **Analyze Core Removal / Serviceability**: select a generated WaxMold core and any surrounding obstacle solids/groups; optionally include its core-mount fastener group to record the four bolts and four nuts as assumed removed. Enter a straight extraction vector, distance and initial seated-zone exclusion. The smoke test checks a clear corridor and a known obstructed corridor. This is a rigid single-axis extraction screen only; fastener removal, tool access, lifting, rotation and operator handling are not simulated.\n\n\n- **Screen Planar Machining Access**: select one source solid and optional obstacle solids/groups; specify tool approach, cutter diameter, reach, face-normal angular tolerance and radial clearance. Smoke tests cover a clear top-face approach and a known obstruction. The result is a preliminary planar-face-centre screen, not CAM validation.\n

- **Analyze Cylindrical Machining Features**: select one source solid and choose the deep-bore L/D threshold and normal tolerance. Smoke test uses a box with a cylindrical through-bore and checks that a probable internal cylindrical face is identified. This does not prove blind/through-hole classification or tool reachability.\n
- Cylindrical feature smoke cases include a simple through-bore, a simple blind bore, and a cutter-diameter mismatch. These tests are authored for FreeCAD execution; they have not been run in this environment.

- **Analyze Narrow Machining Gaps**: a synthetic side-open narrow slot is used to check detection of opposing planar walls closer than the selected cutter envelope. This is a geometric screening test, not full slot or tool-access validation.

- **Analyze Internal Corner Radii**: a full cylindrical through-bore is used as a negative case and should not be reported as a partial internal corner-radius candidate. Runtime FreeCAD geometry behavior remains to be verified.

- **Planar machining holder collision**: a test obstacle is placed in the holder envelope while remaining outside the exposed cutter corridor; the report should count a holder-blocked face.

- **Six-direction machining comparison**: a rectangular solid is screened from the six principal axes. The smoke test expects six unique directions, no failed direction checks, and at least one accessible planar face per axis. This remains a FreeCAD runtime test and has not been executed here.

- **Non-flat cutter profiles**: ball-nose and bullnose profiles are tested on the simple top-face access case; the generated cutter envelopes must be valid and the planar face remains accessible when no obstacles are supplied. Actual FreeCAD B-rep execution is still required.

- **Sampled planar-face access**: the unobstructed block should retain fully accessible faces. Cutter and holder obstacles intersect the sample grid, so tests assert sample-level blockage and partial face accessibility rather than requiring an entire face to be classified blocked. The 3×3 grid is only a sampling approximation.


## Cutter-profile internal-radius checks
- The smoke macro confirms that flat, ball and bullnose profiles expose the expected corner-contact radii, while a full cylindrical through-bore remains excluded. It does not establish actual machining accessibility or shank clearance.


## Tool-neck interference smoke test
- A synthetic obstacle placed behind the exposed cutter corridor must be classified as a neck collision, separately from cutter and holder collisions. This validates modeled cylinder placement only; the macro must run inside FreeCAD for runtime validation.


- **Six-direction tool-neck screening**: the smoke macro repeats a two-axis comparison with a known neck obstacle and checks that neck parameters reach each child report and at least one direction reports a neck-blocked face. The macro has not been executed in FreeCAD in this development session.


## Neck-to-part interference
- The smoke macro creates a blind pocket and uses a deliberately short exposed cutter reach with an oversized neck. The neck must be reported as interfering with the finished pocket walls. Cutter-to-source overlap is deliberately not classified as a collision because that volume represents material to be removed.


- **Effective cutting length metadata**: the planar access smoke test checks that `EffectiveCuttingLength` defaults to the legacy `ToolReach` when no separate flute length is supplied, and explicitly states that it is not a measured cavity depth. When flute length is entered separately, the property records that cutting-edge length while `ToolReach` remains total exposed tool length.


- **Separate flute and shank screening**: a smoke case uses a short flute and a wider shank behind it; the shank must collide with the synthetic blind-pocket walls and block access. This test is authored for FreeCAD execution and has not been run in this environment.


- **Flute/shank parameter semantics**: the blind-pocket shank smoke test checks flute length, remaining shank length, shank diameter and shank interference. The multi-direction report exposes aggregate shank-blocked face counts. These are FreeCAD macro tests, not executed in this environment.


- **Conical flute-to-shank transition**: the blind-pocket test includes a conical transition and checks its length and separate collision count, as well as the remaining cylindrical shank. This is a FreeCAD macro test authored but not executed in the current environment.


- **Multi-direction transition propagation**: the multi-direction smoke case supplies a nonzero transition length and checks that the parent report preserves the transition and remaining shank dimensions. Transition blocked counts are aggregated across child directions; these totals are not unique-face counts.


- **Tapered neck transition**: the smoke macro creates a neck with a cylindrical segment and a conical transition, then checks its dimensions and blocked status against a pocketed source solid. This test is authored but has not been executed in FreeCAD in this environment.


- **Reduced-diameter neck relief**: the neck-transition smoke case now includes a one-millimetre reduced-diameter segment and verifies the relief dimensions and overall neck interference classification. The macro is syntax-checked by CI but has not been executed in FreeCAD here.


- **Relief parameter validation and multi-direction propagation**: the macro checks a relief section in the multi-direction report and its parent metadata. Relief diameter and length must both be zero (disabled) or both positive; the relief must fit inside the cylindrical neck portion remaining after the taper.


- **Rounded relief shoulders**: the neck smoke cases request a positive B-rep fillet radius and verify the radius metadata. Actual OpenCascade fillet success is only verified when the macro is run in FreeCAD; Python syntax CI does not exercise this geometry operation.


- **Relief fillet execution counters**: the smoke macro now requires at least one successful B-rep shoulder fillet in both single-direction and multi-direction machining screening, and zero failed fillet attempts. This is intended to detect a case where metadata exists but the OpenCascade operation silently falls back or fails. CI still only syntax-compiles the macro; execute it in FreeCAD to validate the kernel operation.


- **Independent neck-relief location**: the smoke macro sets a non-default axial offset and checks that both single-direction and multi-direction reports preserve it. The relief must remain entirely within the cylindrical neck portion before the neck-to-shank taper. CI syntax compilation does not execute the FreeCAD B-rep fillet or collision operations.

- Invalid relief configuration coverage: negative axial offset and a nonzero relief fillet without an enabled relief section must both raise `ValueError` before any B-rep access analysis is created.


- **Helical flute preview**: create a preview from a clear planar machining report; verify the requested number of separate wires, positive pitch metadata, no solid geometry, and rejection of an invalid flute count. This is a syntax/smoke test definition; actual FreeCAD execution is required to validate the Part helix kernel behavior and display placement.


- **Approximate helical-fluted cutter**: from a flat-profile machining report, create a two-flute cutter and verify valid B-rep, exactly one solid, positive volume and groove metadata. Also verify that a ball-end report is rejected. This macro's syntax is checked in CI; actual `makeHelix`, `makePipeShell` and sequential Boolean behavior must still be exercised in FreeCAD 1.0.x on the target installation.


- **Helical-fluted cutter integrity**: after generating the approximate cutter, create its integrity report. The smoke test checks source linking, one-solid validity, positive removed volume, and a removed-volume fraction strictly between zero and one. It does not validate cutting performance, minimum web thickness or tool strength; actual FreeCAD/OpenCascade execution is still required.


- **Conservative cutter collision envelope**: create an envelope from a machining-access report and verify valid single-solid geometry, source-report link, full nominal radius plus radial clearance, and retained tool reach. The test does not assess holder/spindle interference or a swept toolpath.


- **Conservative tool assembly envelope**: create a machining-access report with cutter, optional shank transition, shank, neck and holder dimensions, then run **Create Conservative Tool Assembly Envelope**. The smoke macro checks the five-component compound and stored dimensions. The envelope fills flute valleys and neck relief/taper reductions intentionally. It is a final-position axial compound only; it does not represent a swept toolpath, spindle or machine head. The macro must run in FreeCAD 1.0.x to validate the Part B-rep operations.


- **Linear tool-assembly approach sweep**: create a conservative tool assembly envelope, select it plus any additional solid obstacles, and run **Analyze Tool Assembly Approach Sweep**. Enter the retraction distance and required clearance. The linked source part is checked automatically. The smoke macro places a known obstacle in the cutter's axial approach corridor and expects a component-labelled collision with no unavailable checks. The sweep is a rigid straight-line translation only; it is not a CAM toolpath or machine-wide collision simulation. Run the macro in FreeCAD 1.0.x to validate OpenCascade Boolean and extrusion behavior.


- **Polyline tool feed sweep**: create a conservative tool assembly envelope and an open Part wire containing connected straight or curved B-rep edges. The wire's first vertex must match the machining report preview tip. The command asks for maximum chord deflection (default 0.25 mm), discretizes curved edges and caps the resulting path at 10,000 points. The chord deflection is added to the requested clearance threshold as a conservative approximation margin. Select the envelope, wire and any extra solid obstacles, then run **Analyze Tool Assembly Polyline Feed**. The linked source part is included automatically. The smoke macro creates a two-segment path and an obstacle in the cutter corridor; it expects a component-labelled collision, verifies a curved arc is discretized and the approximation margin is recorded, and rejects a disconnected path. This does not simulate curved interpolation, cutter engagement, rotation or machine kinematics. Run in FreeCAD 1.0.x to validate ordered-wire access and OpenCascade sweep/Boolean behavior.


- **Discrete tool pose sequence**: create a conservative assembly envelope, provide multiple pose rows in `dx,dy,dz,axisX,axisY,axisZ,angleDegrees` format, and select any external solid obstacles. Verify per-pose collision/clearance reporting and that cutter-to-source engagement is excluded while non-cutting components are still checked. This is a discrete-pose screen only; it does not prove clearance between poses. Actual FreeCAD B-rep transform and Boolean behavior must be exercised in FreeCAD 1.0.x.


- **Continuous rotary sweep**: create a conservative tool assembly envelope and analyze a non-zero angle about a fixed pivot/axis. Confirm one swept B-rep is generated per component, cutter-to-source engagement is excluded, and non-cutting components plus external obstacles are checked. Exercise positive and negative angles and invalid zero-axis input in FreeCAD 1.0.x. CI syntax compilation alone does not validate the OpenCascade revolve result.


- Integrated machining suite smoke coverage: deterministic Fibonacci-sphere vectors must be unit length and cover both hemispheres; a simple block then runs the combined multi-direction, cylindrical-feature, narrow-gap and internal-radius screens and verifies all child reports are linked and a best sampled axis is recorded. The macro must be executed in FreeCAD 1.0.x; CI syntax compilation does not exercise Part/OpenCascade geometry.


## CAM planner smoke coverage

- Create a user-dimensioned flat-endmill tool record and verify its enumeration and dimensions.
- Generate fixed-axis planar surface-finishing paths on a test block.
- Create a nominal cutter sweep and separate cutter/shank/holder swept envelopes; verify that the collision report completes.
- Generate a bounded-sample 2.5D raster roughing candidate from a larger stock block around the test part.
- Run the remaining-stock Boolean estimate and verify nonnegative volume properties.

The macro must be executed inside FreeCAD 1.0.x. GitHub Actions only compiles Python syntax; it does not exercise FreeCAD properties, B-rep booleans, surface sampling or geometric collision calculations. The CAM planner remains experimental until this runtime macro passes and the resulting paths are independently simulated.

- Integrated CAM smoke coverage includes an allowance-based semi-finishing pass before final finishing, with the allowance stored on the plan.

- Verify that the optimizer records path counts and nonnegative inter-path transfer reduction, and that path endpoint reversal preserves vector-list and wire geometry consistency.

- Specialty tool profile smoke checks: drill and spot-drill cones, chamfer cone, lollipop spherical head/neck, dovetail frustum/neck, T-slot head/neck and tap cylinder must all produce valid nominal B-rep solids.

- Verify that an explicit face-index/thread-designation assignment creates a tapping centerline with matching thread designation and pitch metadata; this is not a synchronized tapping cycle.


## Transient thermal solver verification

The pure-Python thermal suite exercises the solver without FreeCAD:

- Single- and multi-material linear-tetra conduction, uniform-state preservation and backward-Euler time-step refinement.
- Heat-flux, convection, radiation and fixed-temperature energy accounting.
- Perfect-bonded contact through conformal shared nodes and finite-resistance contact through duplicated, coincident triangular faces; contact conductance may be constant or temperature-dependent.
- Contact-mode contract round trips for `perfect_bonded`, `finite_resistance` and `undefined`; undefined contacts must be classified before solver preparation.
- MSH 2.x/4.x surface-group parsing, exact volume-region face ownership, shared-node versus duplicated-node topology, per-interface coordinate tolerances and mesh checksum verification.
- Adaptive backward-Euler step doubling (one full step versus two half steps), maximum scaled nodal temperature-error control, step growth/shrink, nonlinear-trial rejection without state advancement, minimum-step failure and requested-output interpolation.
- End-to-end request-to-MSH preparation for material assignment, initial temperatures, external boundary faces and contact pairing.

Adaptive integration controls temporal truncation error only. It is not a spatial error estimator, does not establish mesh independence, and does not make a computed result an engineering-validated prediction. The tests use synthetic property models and small meshes. Material data must be supplied with valid provenance and temperature coverage for real analyses.

The transient solver remains limited to linear 4-node tetrahedra, linear triangular boundary/contact faces, isotropic scalar conductivity, lumped thermal capacity and the documented boundary/contact laws. Nonconforming/mortar contact, gaps, enclosure radiation/view factors, adaptive mesh refinement, and live FreeCAD+Gmsh execution are not covered by these pure-Python tests.

## Product-wide engineering validation policy

The full investment-casting roadmap is defined in [ROADMAP.md](ROADMAP.md). Testing must follow the maturity of each feature and must not confuse Python syntax checks with geometry, numerical or physical validation.

### Required validation layers

1. **Static and unit checks**: syntax, imports where available, input validation, dimensional/unit conversions, deterministic calculations and schema compatibility.
2. **FreeCAD/OpenCascade integration**: execute macros in the supported FreeCAD version; verify B-rep validity, solid counts, volume/area invariants, Boolean results, topology links, placements and document persistence.
3. **Numerical verification**: analytical limiting cases, conservation checks, mesh/time-step sensitivity, convergence criteria, residual reporting and regression benchmarks appropriate to each solver.
4. **Physical or independent validation**: compare against measured process data or a trusted independent solver. Record material grade/condition, machine and process settings, instrumentation uncertainty, calibration, repeatability and acceptance criteria.
5. **Workflow validation**: exercise complete project handoffs between mold, wax, tree, shell, thermal-cycle, casting, post-process, quality and CAM domains, including missing/invalid data and version migration.

### Result classification

Every engineering report should identify itself as screening, engineering estimate, simulation, or validated prediction. Include assumptions, units, input provenance, model/solver version, warnings and convergence status. If required physical data or boundary conditions are unavailable, the report must say so and avoid unsupported precision.

### Release gates

- A GUI command is not complete merely because it appears in a menu or creates a preview object.
- A geometry feature requires runtime FreeCAD/OpenCascade tests, not only compile checks.
- A CAE feature requires verification and benchmark cases before it is described as predictive.
- A validated-prediction claim requires traceable experimental or independent-reference evidence.
- CAM/NC release requires machine-specific postprocessor tests, machine kinematics, safe-motion checks and independent simulation for the target machine.
- Do not mark a test as passed unless it has actually been executed; record environment and version for runtime results.


## Shared Core Platform unit tests

The pure-Python engineering contracts are tested without importing FreeCAD:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

`tests/test_core_platform.py` covers compatible/incompatible unit conversions, Celsius/Kelvin offsets, quantity arithmetic, material-property and material-record serialization, provenance requirements, temperature applicability ranges, and result maturity/convergence/evidence gates.

These tests do not replace the FreeCAD integration macro. They verify the shared data layer only; B-rep, document persistence and GUI behaviour still require execution inside the supported FreeCAD runtime.


The shared-core test suite also covers casting/thermal unit conversions, project JSON round trips, revision increments, broken-link rejection, referenced-object deletion protection and unsupported schema rejection. The Python syntax workflow runs this suite automatically on pushes and pull requests.


## FreeCAD project persistence integration macro

Run `tests/test_freecad_project.FCMacro` inside the supported FreeCAD 1.0.x runtime. It creates a project, adds linked engineering objects, checks metadata and link reconstruction, saves an `.FCStd` file, closes and reopens it, validates persistence, and checks safe object removal.

The macro is syntax-checked in CI, but its FreeCAD runtime assertions are not executed by the hosted Python-only workflow. Record a runtime pass only after executing it in FreeCAD.


The FreeCAD project integration macro also exercises typed material-library entry persistence through `add_material_to_project` / `read_material_from_project`, including property units and provenance. Syntax compilation in CI is not a substitute for running the macro inside FreeCAD and checking an actual `.FCStd` save/reopen cycle.


The pure-Python test suite includes wax-process schema, dimensional validation, operating ranges, incomplete draft handling, material-link checks, serialization and optimistic revision updates. The FreeCAD integration macro now exercises typed material and wax-recipe persistence. CI syntax compilation does not execute FreeCAD; run `tests/test_freecad_project.FCMacro` inside the supported FreeCAD runtime to validate native document save/reopen behaviour.


Pure-Python feed-network tests cover branched topology, section areas, variable-section volume integration, explicit coordinate units, JSON round-tripping, duplicate IDs, endpoint/node consistency and disconnected/isolated-node diagnostics. The FreeCAD integration macro additionally exercises feed-network project persistence and native material dependencies; it still requires execution inside FreeCAD to validate FCStd runtime behaviour.


Wax rheology tests cover unit validation, provenance, positive viscosity, unique coordinates, complete temperature/shear grids, bounded interpolation, extrapolation rejection and JSON round-tripping. The FreeCAD persistence macro checks the wax rheology object's material dependency and project save/reopen path; actual macro execution remains a separate FreeCAD runtime test.


Solver-interface tests cover mesh constraints, dimensional validation, exclusive inlet controls, mandatory inlet/outlet/wall conditions, thermal wall models, unique geometry tags, schema validation and JSON round-tripping. The FreeCAD persistence macro also verifies the request's four native engineering dependencies survive FCStd save/reopen. Actual macro execution and external solver integration remain pending runtime validation.


Mesh-model tests cover artifact metadata round-trip, requested-vs-generated states, required generated artifact/counts, validated-mesh quality requirements, quality metric ranges, topology defect rejection, element-count consistency, checksum shape and unique source geometry references. The FreeCAD persistence macro includes a mesh artifact linked to its analysis request and checks save/reopen reconstruction. This fixture tests metadata persistence only; it does not validate a real mesh file or run a mesher.


Mesh-adapter tests cover geometry reference validity, required fluid/inlet/outlet/wall regions, unique physical-group IDs/names, unique boundary-condition mappings, document ownership, checksum format and JSON round-trip. The FreeCAD persistence macro verifies that a mesh-generation request links to its analysis request and that the resulting mesh artifact links to the mesh request. It uses metadata fixtures, not live geometry resolution or mesher execution.


Gmsh backend tests use an API test double to verify the generation call sequence, physical-region resolution, entity-tag validation, mesh output artifact metadata/checksum, element counts and quality sampling, session ownership/finalization, overwrite protection, and explicit rejection of unsupported boundary-layer requests. These tests validate adapter behavior, not compatibility with a live installed Gmsh build or a real STEP model. A live Gmsh/FreeCAD integration test remains required.


FreeCAD/Gmsh resolver tests use mock B-rep and OCC signatures to verify unique matching, ambiguity rejection, missing-object handling and positive explicit tolerance. These tests do not run FreeCAD or Gmsh; STEP import tolerance, OCC healing and real B-rep matching require a live integration test on representative parts.


FreeCAD mesh-export tests use a Part exporter test double to verify unique-object export, output checksum/size, missing-object and stale-face rejection, checksum mismatch handling and overwrite protection. A live FreeCAD Part STEP export and subsequent Gmsh import/mesh run remain integration tests to execute in a FreeCAD installation.


A live integration macro is provided at `tests/test_gmsh_live.FCMacro`. Run it inside FreeCAD with the Gmsh Python module installed in the same interpreter. It creates a temporary 10 mm cube, exports the referenced geometry to STEP, resolves six boundary faces and the volume against imported Gmsh OCC entities, generates a tetrahedral MSH file, and checks node/element counts and physical groups. The macro is syntax-checked by CI but is not executed on GitHub runners because they do not provide the target FreeCAD+Gmsh runtime. It leaves its temporary STEP and MSH files in a temporary directory for inspection.

The Gmsh artifact test also verifies that controls not yet mapped to a Gmsh option (currently size growth rate) are explicitly listed as unapplied metadata rather than silently treated as enforced.


Mesh specification tests cover local-refinement paired-input requirements, size bounds and JSON round-trip. Gmsh backend tests verify that the Distance/Threshold field chain is created from resolved inlet/outlet surfaces with the requested local size and transition distance, and that the artifact reports the applied field. The fake API verifies configuration only; real mesh gradation and resulting element distribution must be inspected in a live Gmsh run.


`test_mesh_validation.py` covers valid tetrahedra, shared/boundary faces, non-manifold faces, duplicate elements, isolated nodes, repeated-node degeneracy and low SICN. Gmsh backend tests exercise connectivity extraction and artifact status. These unit tests use deterministic API doubles; actual STEP/Gmsh output still requires the live integration macro and inspection of a representative production geometry.


### Geometric mesh checks

`test_mesh_geometry_quality.py` covers positive/inverted orientation, an explicit minimum-volume threshold, aspect-ratio screening and missing node coordinates. The Gmsh API double now supplies actual coordinates so backend integration exercises the geometric checks. Live Gmsh/FreeCAD execution is still required to validate API behavior and mesh results on exported CAD.


### Mesh revision history

`test_mesh_revision.py` verifies append-only revision creation, actual artifact checksum validation, optimistic revision conflicts, rollback as a new history entry, preservation of prior artifact files, tamper detection, invalid parent/operation rejection and manifest sequence validation. These tests exercise filesystem-backed bookkeeping only; they do not execute remeshing or prove mesh quality improvement.
