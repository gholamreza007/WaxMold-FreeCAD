# Product Scope and Development Roadmap

## Product definition

WaxMold is intended to become a professional engineering workbench for **wax-injection tooling and the complete investment-casting process chain**. It is not a general-purpose plastic-injection package and does not include sand casting. Sand-casting tooling is explicitly reserved for a separate workbench.

The roadmap describes target capabilities, not current implementation status. A subsystem is not production-ready merely because its interface, data model, geometric preview, or preliminary estimator exists.

## Mechanism dependency sequencing

- A dependency-graph planner accepts selected mold mechanism components (fixed/moving plates, sliders, lifters, cores, ejectors or user-defined component kinds) and explicit prerequisite identifiers.
- It validates unique IDs, prerequisite existence, self-dependencies and duplicate edges, then produces deterministic topological stages. Independent nodes in a stage are only logically eligible for parallel consideration; this does not establish collision-free concurrent motion.
- The GUI persists the stage plan and dependency graph in a document report object. Geometry-aware motion validation remains a separate required step before machine use.
- Smoke coverage includes staged ordering, independent mechanisms, missing prerequisites and cyclic dependency rejection. FreeCAD runtime execution remains required.

## Complete mechanism-sequence motion validation

- Added a sequence-level geometry analyzer that consumes a dependency plan and one motion-path mapping per stage.
- Every stage checks every selected mold component against every other component. Components without a path are stationary; active paths that finish before the stage duration hold their final pose.
- Completed stage poses are carried forward as the initial geometry for the next stage, so later-stage checks use the accumulated opening configuration rather than restarting from the original assembly.
- The GUI command `WaxMold_AnalyzeMoldMechanismSequenceMotion` creates a persistent report containing stage status, moving IDs and geometry-evaluation counts.
- Smoke coverage includes stationary prerequisite stages, collision-free staged motion, a collision during an ordered stage and invalid stage-count input.
- This remains a rigid-body geometric screening model. It does not prove actuator synchronization tolerances, elastic deflection, contact dynamics, physical interlocks or machine safety. FreeCAD runtime smoke execution is still required.

## Product domains

1. **CAD and mold design** — pattern diagnostics and repair proposals; pull direction, draft, undercuts, true curved-surface silhouette and parting; parting surfaces and topology-safe separation; cores, sliders, lifters, inserts, multi-piece and multicavity molds; mold bases, guides, hardware, tolerances, assembly and drawings.
2. **Wax injection engineering and CAE** — wax-specific material data; shrinkage compensation; sprue, runner, gate and vent design; fill, pressure, temperature, air traps, weld/merge fronts, cooling and solidification; ejection, friction, deformation and process recipes.
3. **Wax tree assembly** — sprue and branch layout, pattern attachment, spacing, orientation, centre of gravity, mass, capacity and ceramic-coating accessibility.
4. **Ceramic shell engineering** — slurry and stucco materials, layer build-up, thickness, drying, shell mass, dimensional change, heat transfer and cracking-risk assessment.
5. **Dewax and burnout** — autoclave pressure/temperature cycles, wax melting and drainage, expansion loading, shell heating, burnout schedules and residue assessment.
6. **Metal casting system and CAE** — alloy-specific pouring systems, filters, gates and feeders; filling, thermal loss, turbulence and gas entrapment; solidification, feeding, hot spots, shrinkage porosity, stress and distortion.
7. **Post-casting** — knockout, cut-off, gate removal, grinding, finishing, machining and heat treatment records.
8. **Quality and metrology** — CAD-to-scan comparison, deviation maps, dimensions, wall thickness, shrinkage calibration, CMM results, defect tracking and batch traceability.
9. **CAM and manufacturing** — validated 2.5D/3D and multi-axis machining workflows, stock and machine simulation, tool/holder/machine collision checks, feeds and speeds, postprocessors and controlled NC output.
10. **Shared engineering data** — materials, machines, tooling, process recipes, units, provenance, calibration and project/batch records.

## Architecture boundaries

Keep the following domains independently testable and loosely coupled:

- **Core Platform**: project identity, persistent schema/versioning, units, quantities, validation results, provenance, configuration, logging and common interfaces.
- **CAD Engine**: FreeCAD document integration, OpenCascade shape operations, topology inspection, geometry construction and neutral exchange.
- **Mold Design Engine**: parting, cores, sliders, lifters, mold base, hardware, tolerances and assembly.
- **Wax Process Engine**: wax properties, injection process, feeding, venting, filling, cooling and ejection.
- **Tree Assembly Engine**: tree topology, attachment and layout constraints.
- **Ceramic Shell Engine**: slurry/stucco, coating layers, drying and shell properties.
- **Thermal Cycle Engine**: dewax, burnout and kiln/autoclave cycle definitions and calculations.
- **Casting Engine**: metal delivery system, alloy data, filling and solidification.
- **Post-process Engine**: knockout, cut-off, finishing, heat treatment and machining handoff.
- **Quality Engine**: inspection plans, measurements, deviation analysis, calibration and traceability.
- **CAM Engine**: machine/tool models, toolpaths, simulation, postprocessor interfaces and NC validation.
- **Data Engine**: versioned material, machine, tool and process libraries with source and approval metadata.
- **Solver Adapters**: explicit interfaces to internal numerical methods and optional external solvers. A solver adapter must declare supported physics, dimensions, assumptions, limitations and input/output schema.

Do not place domain calculations in GUI command classes. GUI commands should collect validated inputs, call domain services, and create inspectable FreeCAD objects/reports. Cross-domain workflows should exchange versioned data contracts rather than reaching into another engine's private implementation.

## Shared data and engineering contracts

- Use explicit units for every physical quantity. Internal calculations should use a documented canonical unit system; conversions belong at input/output boundaries.
- Distinguish geometry, material properties, process settings, machine settings, measured observations and calculated results.
- Every material or process value must carry its source, units, valid temperature/pressure/range, applicable material grade or condition, and status (user-entered, literature, supplier, measured, calibrated, or approved). Never silently invent production defaults.
- Preserve the provenance of derived values: input identifiers and revisions, method/solver version, assumptions, warnings and timestamp.
- Keep wax-pattern shrinkage and alloy-casting shrinkage as separate stages. Support future anisotropic and spatial compensation without silently applying a factor twice.
- Use explicit statuses for results: **screening**, **engineering estimate**, **simulation**, and **validated prediction**. Do not label a result validated without documented comparison against measurements or a trusted reference.
- A failed, unsupported or numerically unconverged calculation must return a clear failure/unknown state, not a plausible-looking number.
- Store persistent object links and schema versions. Provide migration paths when stored project data changes.
- Prefer deterministic calculations and tests. Record random seeds and solver settings where stochastic or iterative methods are used.

## Simulation maturity and safety boundaries

Simulation features must be introduced in layers: geometry-based screening, engineering estimates, numerical simulation, then validation against physical measurements or independently trusted solvers. Each result must state which layer it belongs to.

Physical models must be selected per process and material. Wax rheology is not interchangeable with molten-alloy flow; ceramic shell drying is not equivalent to metal solidification. Temperature-dependent properties, phase change, latent heat, boundary conditions and mesh/time-step convergence must be represented when relevant. Where data or physics are missing, expose the limitation and do not imply predictive accuracy.

CAM output must remain disabled or clearly marked as non-production until machine kinematics, tool/holder geometry, safe motion, postprocessor behaviour and collision validation are configured for the target machine. A geometrically plausible path is not proof of a safe machining operation.

## Development sequence

| Phase | Focus | Exit evidence |
|---|---|---|
| 0 | Core architecture and shared contracts | Documented module boundaries, unit/provenance/result schemas, versioning and test strategy |
| 1 | Mold CAD completion | Robust curved-surface parting, topology-safe split, core/cavity and geometry validation tests |
| 2 | Mold assembly and hardware | Parametric components, fit/tolerance checks, assembly and motion/interference tests |
| 3 | Wax feed and vent design | Parameterized feed network, sizing assumptions, flow-region and vent validation |
| 4 | Wax injection CAE | Wax-specific fill/pressure/temperature model with convergence and benchmark cases |
| 5 | Wax cooling and ejection | Cooling/solidification and ejection models with measurable validation cases |
| 6 | Tree assembly | Constraint-based layout, mass/centre-of-gravity and accessibility checks |
| 7 | Ceramic shell | Layer/material model, drying and shell thermal/mechanical assessment |
| 8 | Dewax and burnout | Cycle modelling, wax drainage and shell thermal-stress validation |
| 9 | Metal casting system | Feed/gate/runner/filter/feeder design and alloy-aware constraints |
| 10 | Casting CAE | Filling, solidification, feeding, porosity-risk and stress/distortion validation |
| 11 | Post-casting | Traceable finishing, cut-off, heat-treatment and machining workflows |
| 12 | Quality and metrology | Measurement import, CAD comparison, calibration and batch traceability |
| 13 | CAM completion | Machine-aware paths, simulation, postprocessors and validated NC workflow |
| 14 | Industrial validation | Documented physical trials, repeatability, acceptance criteria and release process |

## Scope exclusions

- Sand casting and sand-mold design.
- Generic plastic injection molding as a product domain.
- Unrelated general-purpose mechanical design features without a direct investment-casting workflow.
- Unsupported claims of solver accuracy or industrial certification.
- Production NC/G-code generation without a defined and validated machine/postprocessor configuration.

## Current baseline

The existing workbench is an early-development geometry and planning baseline. Existing modules such as pattern analysis, draft/undercut screening, parting proposals, core and slider geometry, compensation helpers and experimental CAM planning must retain their documented limitations. This roadmap does not imply that the planned process engines or CAE solvers already exist.


## Implementation status snapshot
- Planar pattern split: added an OpenCascade half-space B-rep split service for one-solid patterns, with world-coordinate restoration, per-side topology counts, volume-conservation checks, linked FreeCAD result objects, and a GUI command operating on a selected pattern plus its parting-plane proposal. This is a geometric plane split only; it does not solve curved parting surfaces, shutoffs, draft, demolding, or mold manufacturability. FreeCAD runtime validation remains pending.

- Wax feed hydraulics: added a steady 1-D Newtonian laminar pressure-flow screening solver for connected sprue/runner/gate networks, including junction pressure solution, branch flow balance, Reynolds validity flagging, Newtonian temperature curves and damped apparent-viscosity/shear coupling inside supplied data bounds. This does not replace transient 3-D wax injection CAE.
- Wax feed thermal transport: added steady 1-D enthalpy transport over the signed hydraulic network, including adaptive axial RK4 integration, latent-heat-aware enthalpy inversion, mass-weighted junction mixing and global energy-rate balance. It assumes a fully filled network and does not model moving fronts, mold conjugate heat transfer or freeze-off blockage.
- Coupled wax feed thermo-hydraulics: added an outer fixed-point iteration between hydraulic rheology and thermal enthalpy transport, with explicit temperature/flow convergence criteria and fail-closed iteration limits. This remains steady, fully filled 1-D screening.
- Transient wax feed-network filling: added quasi-steady pressure-driven front advancement over directed acyclic feed networks, branch flow splitting, vent breakthrough/discharge, event-limited time stepping and inlet = filled + vented volume conservation. The model assumes uniform-pressure, negligible-resistance gas venting and does not simulate mold-cavity 3-D filling, air compression or freeze-off. The filling solver now also supports a bounded apparent-viscosity temperature/shear surface through a damped per-step fixed-point coupling between shear-rate estimates, viscosity and pressure-flow.
- Feed-filling analysis contract: added versioned JSON requests bound to exact feed-network and rheology revisions, density, segment temperatures, inlet/vent pressures and transient controls. Execution rejects stale links and unsupported rheology; a GUI workflow and material/process-library resolver remain future integration work.
- Compressible gas venting and compartment topology: added explicit per-front compressible vent paths and a shared-manifold gas duct graph, coupled to wax-front pressure with gas Reynolds and independent mass-balance checks. A residual-gas topology tracker now splits pockets at liquid-wetted junctions, detects downstream gas-pocket connections, computes residual feed-network gas volume, and rejects trapped active fronts until sealed-gas compression is available. A first FreeCAD B-rep cavity extraction adapter now measures explicitly selected closed solids in SI units, rejects invalid/open/overlapping solids, records explicit feed-node associations, optionally verifies caller-supplied gate points against network nodes in a declared tolerance, and persists a schema-checked manifest in the native FCStd project. This is geometry metadata only: it does not yet establish complete gate-face connectivity or contribute cavity volume to the gas-state solver. CAD-inferred cavity void connectivity, 3-D pocket evolution, gas thermal coupling and porous vent physics remain future work. A separate sealed-gas polytropic calculator and a gas-compartment state tracker now evaluate fixed-mass pressure rise, split/merge mass inheritance, vent mass exchange and conservation across topology snapshots. The state tracker is now optionally connected to the transient wax time loop using an isothermal ideal-gas pressure feedback model, adaptive residual-volume step limits and explicit air-lock detection. CAD cavity volumes, gas thermal coupling, leakage/dissolution and 3-D gas-pocket evolution remain future work.


The roadmap phases remain the complete product scope; the table above is not a claim that every phase is complete. Existing implementation includes substantial shared core/data contracts, early mold geometry tools, experimental wax-feed/rheology foundations, and research-grade thermal/mesh infrastructure. The thermal branch now includes transient conduction, adaptive time stepping, spatial error screening, and a bounded callback-driven spatial-adaptation controller. That controller still requires a concrete, validated remesh/solve integration and is not an automatic end-to-end adaptive CAE workflow.

The remaining product work is dominated by completing mold CAD and assembly, wax injection/cooling/ejection physics, tree and ceramic-shell engineering, dewax/burnout cycles, alloy-specific casting and solidification CAE, post-casting, metrology/quality, machine-aware CAM, and physical validation. Percent-complete estimates are planning estimates only and must be recalculated from implemented acceptance evidence, not file counts.

## Recent CAD / planar parting implementation

- Implemented a planar B-rep split service for one-solid patterns, with explicit pull-frame transformation, strict interior-plane checks, independent half-space intersections, validity checks and volume conservation reporting.
- Added planar section-contour diagnostics: edge and wire counts, open/closed wire classification, total/minimum/maximum contour edge lengths and section bounds. Degenerate edges and empty sections are rejected.
- Added persistent FreeCAD contour-preview objects and split-half objects carrying source links and measured contour metadata; exposed preview and split commands in the Pattern & Geometry menu and core toolbar.
- Added FreeCAD integration-smoke assertions for rectangular section perimeter, closed-wire classification, split-volume conservation, oblique split, boundary-plane rejection and persistent result objects.
- This remains a planar geometry workflow. Curved parting-surface reconstruction, shutoff-face construction and sealing checks, draft/undercut-aware parting optimization, slider/lifter closure, mold-opening simulation and manufacturing validation remain open. The FreeCAD runtime macro must be executed in FreeCAD before this subsystem can be called runtime-validated.

- Planar candidate ranking now consumes the measured section topology and contour complexity. It records edge/wire counts, closed/open wire counts and normalized contour complexity on each candidate, and exposes validated non-negative scoring weights for contour complexity, open wires and multiple loops. This remains a heuristic ranking, not a moldability proof.
- Two-plate mold blank generation now delegates pattern separation to the shared topology-checked split service rather than maintaining a second independent half-space Boolean implementation. The generated mold group persists contour length, edge count and open/closed wire counts from the exact split plane.
- The shared split service now additionally computes the common boundary of the two regions, rejects any volumetric overlap above the split tolerance, and reports the shared planar boundary area. The result objects and two-plate mold group retain these metrics for inspection.

- Directional undercut screening now classifies each sampled face using separate blocked/accessibility thresholds from both opening directions. It distinguishes one-sided side-action candidates from faces blocked in both directions, records accessible-face sets and area-weighted summary metrics, and persists the key thresholds and area totals on the review object. A separate purple review compound and GUI report distinguish faces blocked from both directions from conventional side-action candidates. These are sample-based visibility indicators, not exact visible-area calculations or a collision-free release proof.
- Draft screening now retains signed normal orientation and per-face minimum/mean/percentile draft, threshold margin, low-draft sample ratio and full flagged-face area. The GUI creates a linked amber review compound with persistent face metrics. Flagged full-face area is a conservative review indicator, not the exact area below the draft threshold; this remains a screening tool rather than a release proof.


## Undercut-to-side-action release sequencing
## Preliminary side-action packaging envelopes
## Boolean-matched preliminary side-action insert blanks

- Added `create_side_action_insert_blank`: constructs a direction-aligned stock prism around a connected candidate region, with independently controlled lateral allowance, inward insert depth and outward backing thickness.
- Candidate surface normals are area-weighted and checked against the proposed outward travel direction. Reversed or poorly aligned travel vectors are rejected before stock creation.
- The source pattern is Boolean-subtracted from the stock to create a local complementary impression. The resulting valid solid(s) retain source link, region/face provenance, travel vector, dimensions, stock/overlap/remaining volumes, normal alignment and solid count. The user-entered provisional stroke is stored as `Travel`, making the insert blank compatible with the existing conceptual slider guide-rod layout command.
- Added GUI command `WaxMold_CreateSideActionInsertBlanks` to the Motion & Opening menu. It screens undercuts, groups edge-connected candidate faces, derives conservative direction proposals and creates blanks only for coherent candidate groups.
- Smoke macro assertions cover valid positive-volume output, source traceability, measured overlap, sizing/provenance properties and rejection of reversed direction. The stored `Travel` property also allows the existing guide-rod generator to consume the insert blank directly; an integration assertion verifies two linked rods and axis consistency.
- This is a preliminary local insert blank with a Boolean-matched impression, not a finished slider assembly. Shutoff boundaries, mating split surfaces, fit/wear allowances, guide and retainer geometry, actuation, strength, full swept clearance and ejection remain separate engineering tasks.

- Added `create_side_action_envelope`: each edge-connected undercut candidate region with a coherent lateral normal-derived direction can be wrapped in a prismatic, direction-aligned 3D envelope. The local orthonormal frame is built from the proposed travel vector; the section bounds use both face vertices and trimmed-face samples.
- Lateral packaging padding and axial end extension are user-controlled and persisted with the source link, region ID, face indices, dimensions, sample counts and explicit preliminary-geometry role.
- Added the FreeCAD command `WaxMold_CreateSideActionEnvelopes` in Motion & Opening. It runs directional undercut screening, groups connected candidate faces, rejects ambiguous direction groups, and creates transparent envelope solids for the remaining regions.
- Smoke assertions check a valid positive-volume single-solid envelope, source/region traceability, stored sizing allowances, and rejection of a zero travel vector.
- These solids are spatial packaging envelopes only. They are not conformal slider inserts, shutoff surfaces, core interfaces, guide/retention designs, or collision-free motion results. Envelope-to-pattern intersection may be expected; neighboring mold hardware and full swept motion must be checked separately before detailed mechanism design.

- Added `plan_side_action_release_sequence` to connect face-level directional undercut candidates to explicit user-defined slider/lifter mechanism IDs. Every candidate face must be assigned exactly once; unknown faces, duplicate assignments, missing assignments, malformed identifiers and dependency cycles are rejected.
- Side-action precedence is supplied explicitly as prerequisite dependencies and resolved through the existing deterministic topological stage planner. An optional final part-ejection action is automatically made dependent on every listed side action, while allowing additional prerequisites.
- The report carries forward faces blocked from both sampled pull directions as unresolved manual-review items rather than silently treating them as side-action candidates.
- Added the FreeCAD command `WaxMold_PlanSideActionReleaseSequence` in Motion & Opening. It screens the selected single-solid pattern, presents candidate face indices, accepts a user-edited JSON face-to-mechanism mapping, and stores both the undercut screening and release-order plan in a persistent document report.
- Smoke coverage checks explicit serial dependencies, final ejection ordering, incomplete face coverage, duplicate face assignment and dependency-cycle rejection.
- Release plans now accept explicit `stationary_components` so fixed plates and other non-moving solids are included in the exact component set required by full-assembly motion validation. They remain stationary unless explicitly assigned a stage path.
- Added `analyze_side_action_release_motion` to feed the explicit release plan directly into the complete-assembly, stage-by-stage adaptive rigid-motion clearance analyzer. The result carries the candidate-face mapping and unresolved bidirectional-blockage markers alongside per-stage motion outcomes; actual motion paths remain user-supplied.
- The planner does not infer slider geometry, travel vectors, strokes, physical release precedence or collision-free motion from ray-visibility samples. Use the staged whole-mold motion analyzer and part-ejection path analyzer with actual mechanism solids and trajectories before treating the proposed sequence as geometrically feasible.
## Part ejection path assessment
- Added `estimate_part_ejection_stroke` using projected world-AABB corners along the normalized ejection direction. It estimates a conservative axial travel that moves the part's trailing projection beyond the furthest supplied obstacle projection plus requested clearance; transverse separation is ignored, so the estimate can be substantially excessive.
- The ejection-path API now embeds this estimate in its result. The FreeCAD command uses it as the initial editable stroke value and persists `SuggestedStrokeMM` beside the actual analyzed stroke. The user can override the estimate before running the full adaptive swept-path clearance assessment.
- Smoke assertions cover a known axial estimate, normalized non-axis-aligned directions, and invalid zero direction. The AABB estimate is not a substitute for the actual B-rep swept-path analysis and says nothing about demolding forces or physical release.

- Added `analyze_part_ejection_path` for a selected wax/casting part and all relevant opened-mold obstacle solids. The supplied world-coordinate ejection vector is normalized and the requested stroke is evaluated with the adaptive synchronized rigid-motion clearance analyzer.
- All obstacle solids are held stationary while the part follows the full straight-line stroke. The result reports the normalized direction, stroke, duration, start/end center projection, obstacle IDs and the underlying continuous-clearance analysis.
- Added the FreeCAD command `WaxMold_AnalyzePartEjectionPath` under Motion & Opening. It accepts selected part/obstacle solids, direction, stroke, duration and minimum clearance, then stores a persistent document report.
- Smoke coverage includes a certified clear ejection path, a collision along the stroke, and rejection of a zero direction vector. Actual FreeCAD macro execution remains required.
- Scope is geometric only: it does not predict wax adhesion, demolding force, shrinkage, elastic deformation, friction, draft-related sticking or surface damage. The supplied obstacle configuration must represent the opened mold at the intended ejection phase.

## Dependency-staged whole-mold motion validation

- Connected the dependency DAG planner to stage-by-stage synchronized rigid-body motion analysis across the complete mold component set. Components outside the active stage are held stationary; active paths that finish early hold their final pose.
- Completed rigid poses are carried forward between stages so later stages are checked against the updated assembly rather than the original geometry.
- Hardened plan integrity checks: every supplied component must occur exactly once across the ordered stages, stage indices must be consecutive, flattened stage order must match the declared sequence, and malformed/empty stages are rejected.
- A stage with collision, clearance violation, unavailable geometry checks, or unresolved continuous-clearance intervals now stops the sequence. Uncertain geometry is not propagated as though it were a known final pose.
- Smoke coverage includes a certified two-stage sequence, an in-stage collision, missing stage definitions, and duplicated/omitted component membership. FreeCAD runtime smoke execution remains required; the analysis is geometric and does not validate actuator synchronization error, machine compliance, interlocks or physical safety.

## Synchronized multi-slider motion validation

- Added pairwise synchronized-motion screening for multiple rigid slider components. Each component path is represented by incremental translation legs; the legs are assumed to occupy equal fractions of normalized motion time. The union of all component breakpoints partitions the motion into intervals where pairwise relative translation is linear.
- Each relative-motion interval is checked with an OpenCascade swept envelope against the other component's stationary reference shape. Reports retain per-interval phase bounds, relative displacement, overlap volume, minimum separation and unavailable geometry checks.
- Added FreeCAD smoke cases for two sliders that cross during synchronized motion and for equal-direction/equal-displacement motion that preserves their separation.
- Added a GUI command in the Motion & Opening menu. It accepts a separate incremental polyline for each selected solid, requests a minimum clearance, runs the pairwise synchronized analysis, and stores the complete JSON result and assumptions in a persistent document report group without reparenting the source components. Invalid, zero-length and non-finite path segments and missing paths are rejected by the analysis API and covered by smoke assertions. The API also rejects malformed component tuples, text-valued paths, and path-map entries that do not correspond to selected components.
- Added `analyze_rigid_multiaxis_motion_paths` for ordered rigid-body translation and fixed-axis rotation legs.
- Added `analyze_time_synchronized_multiaxis_paths`: each component supplies sequential translation/rotation legs with explicit positive durations; all components are evaluated at shared global timestamps, including each path's leg boundaries. Components that finish early hold their final pose.
- Added a GUI command for timed multi-axis motion. The report stores sample count, total duration, per-pair sampled distances and collision/clearance outcomes. The normalized sampling step is configurable and capped by a maximum sample count.
- Timed motion legs now optionally accept a rest-to-rest `trapezoidal` profile with `max_speed`, `max_acceleration` and `max_deceleration`. The requested leg duration is checked for feasibility; translation distance or absolute rotation angle is used as the scalar travel coordinate. Linear interpolation remains the default. Adaptive displacement bounds use the actual profile progress at interval endpoints, so acceleration/deceleration is included in the conservative motion bound.
- The timed trajectory analyzer now adaptively subdivides each shared-time interval. Its conservative rigid-body displacement bound combines translational travel with rotational chord displacement computed from the midpoint bounding-box corners relative to the fixed world pivot.
- An interval is marked certified only when midpoint separation is greater than the required clearance plus both bodies' maximum displacement bounds. If the depth, minimum interval or sample budget is exhausted before certification, the interval is explicitly reported as unresolved; it is never silently considered clear.
- This is a geometric clearance certificate for the specified piecewise constant-rate rigid trajectories and the implemented bound assumptions. It does not model acceleration/jerk laws, actuator lag, flexible bodies, contact dynamics or machine interlocks. FreeCAD runtime smoke execution remains required. A collision between sample instants can be missed; a sampled-clear result must never be interpreted as proof of a safe mechanism. Acceleration/jerk laws, actuator lag, elastic/contact dynamics and machine interlocks remain outside the model. Translation legs use OpenCascade extrusion sweeps; rotation legs use B-rep revolution sweeps, and subsequent legs start from the preceding transformed pose.
- Added a GUI command that accepts JSON motion-leg arrays for each selected solid and stores a persistent analysis report. Smoke cases cover a known rotary path-envelope intersection, sequential translation-plus-rotation, and invalid zero-length rotation axes.
- Pairwise checks compare complete path envelopes. This is intentionally conservative and can flag false positives when two components pass through the same region at different times; it does not determine synchronized time-of-contact, actuator profiles, or machine interlocks. FreeCAD runtime execution remains required.

## Slider motion validation update

- Full slider assembly motion analysis checks moving/fixed pairs against exact OpenCascade linear-translation swept solids and refines the first issue location by binary search. This is stronger than endpoint or sparse-position collision checks, but remains limited to rigid straight translation; rotation, elastic deformation, contact, dynamic loads and multi-axis motion are not represented.
- The GUI tooltip now describes the exact swept-volume method. The FreeCAD integration smoke assertion was corrected to the current `clear-over-linear-swept-path` status and `MinimumSweptPathClearance` property; the prior assertion referred to a superseded sampled-position API.

## Transactional slider guide assembly generation

- Added `create_slider_guide_assembly` to build a linked conceptual assembly from a generated side-action insert: two guide-rod envelopes, a two-bore carriage plate, two plain guide bushings and a rear retainer plate.
- The function validates dimensions and source geometry, records direct component links and counts on a parent assembly group, and rolls back all objects created by the operation if any component-generation step fails.
- Added GUI command `WaxMold_CreateSliderGuideAssembly` to the Slider Engineering menu. It collects the assembly dimensions and creates the complete packaging layout in one operation.
- Assembly creation now runs `analyze_slider_guide_alignment` automatically and stores the linked report plus its status on the parent assembly. The GUI displays the alignment result; smoke assertions require the two rods to satisfy the configured nominal axis/spacing checks.
- Added `analyze_slider_guide_bushing_fit`, which reads cylindrical B-rep faces from both guide rods, the carriage bores and the bushings; pairs the components by measured axis proximity; and checks axis angle, concentricity and actual radial clearances against the stored design values. Assembly generation runs this check and stores its report/status alongside the guide alignment report.
- Assembly generation now creates explicit moving and fixed-frame groups: the insert, carriage and bushing set move together; guide rods and rear retainer remain fixed. It runs `analyze_slider_assembly_motion` across the full configured core travel using exact linear swept B-rep envelopes, with fixed/fixed checks enabled, and stores the report/status on the parent assembly. This is a straight-line rigid-body screening only; it does not establish attachment strength, contact mechanics, multi-axis kinematics, or machine safety.
- Added `analyze_slider_guide_assembly_integrity` and run it automatically during assembly generation. It audits required links, solid B-rep validity, two-rod/two-bushing counts, source/layout relationships, moving/fixed group membership, and the alignment/fit/motion report states. Crucially, it does not treat grouping as fastening: it explicitly reports the missing core-to-carriage attachment, guide-rod frame supports, bushing axial retention and rear-retainer fastener pattern as unresolved mechanical interfaces. The GUI exposes the audit status and unresolved-interface count; smoke tests require zero geometry/link errors while expecting the mechanical design to remain incomplete.
- Smoke macro coverage checks parent/component links, component counts, valid solid geometry and the automatic alignment report. This macro is compiled by CI; actual FreeCAD geometry execution remains a separate runtime validation requirement.
- This remains a conceptual guide mechanism: structural capacity, fastener sizing, lubrication, material selection, tolerance stack, thermal effects, actuator integration, shutoff design and continuous full-stroke collision clearance are not certified by this generator.

## Slider fastener strength screening

- Added `assess_elastic_bolt_group_strength` to consume the per-bolt spring reactions from the existing six-DOF elastic bolt-group model.
- The check uses explicitly supplied tensile stress area and shear-plane area, user-entered proof/yield strengths, preload and design factor. It reports per-bolt tensile force, vector shear, tensile/shear stress, von-Mises equivalent stress and utilization.
- Added pure-Python tests for combined tension/shear, preload treatment, overload rejection and invalid input handling.
- Added persistent FreeCAD report objects and GUI command `WaxMold_AssessSliderFastenerStrength`. Select the saved elastic bolt-group assessment, enter actual tensile/shear effective areas, proof/yield strength, preload and design factor, then create a linked per-bolt report.
- The command is registered in the Slider Engineering menu. Default dialog values are examples only and must be replaced with the actual fastener specification before interpreting results.
- This is preliminary screening only: joint separation, prying, preload scatter/loss, thread stripping, bearing, fatigue, bolt bending, thermal derating and code-specific interaction rules remain outside the model. The assumed areas and material strengths must come from the actual fastener specification and joint geometry.

## Slider fastener fatigue screening

- Added `assess_bolt_fatigue_miner` for user-supplied stress-cycle bins. It applies a tensile-mean Goodman correction, a Basquin S-N relation and linear Miner cumulative damage; optional endurance-limit handling is explicit and only used when the user supplies a justified value.
- Added a persistent linked FreeCAD fatigue report and GUI command `WaxMold_AssessSliderFastenerFatigue`, registered in Slider Engineering. The command accepts cycle bins as JSON and requests the material S-N inputs and design factor.
- The cycle history must already represent valid local bolt stress ranges and means. The tool does not generate the history, perform rainflow counting, calculate thread-root stress concentration, or certify fatigue life. Material S-N data and design rules must be validated for the selected fastener, environment and temperature.

## Force-history-based slider fastener fatigue screening

- Added `rainflow_count` with turning-point extraction and full/half-cycle accounting for ordered scalar stress histories.
- Added `assess_bolt_fatigue_history`: converts ordered per-bolt axial and two-axis shear force samples into a local scalar von-Mises stress history using explicit user-supplied axial `Kf` and shear `Kfs` factors, rainflow-counts the resulting history, then applies the existing Goodman/Basquin/Miner screening.
- Individual history samples may override installed preload, allowing measured or modeled preload variation to contribute to the stress history instead of assuming a fixed preload throughout the cycle record.
- Added a persistent linked report and GUI command `WaxMold_AssessSliderFastenerFatigueHistory` under Slider Engineering. The command accepts ordered sample JSON and requests actual fastener areas, preload, concentration factors and material S-N inputs.
- Pure-Python tests cover reversal half cycles, flat/repeated samples, force-to-stress conversion, damage handoff, bolt identity and invalid concentration factors.
- Important limitation: this scalar von-Mises reduction discards tensor direction/phase and is not a multiaxial critical-plane fatigue solution. Sampling must capture the true peaks; `Kf`/`Kfs` and S-N data must be independently validated for the exact thread, material, finish, environment and temperature. No transient FEA, local thread-root field, fretting, corrosion fatigue, preload relaxation or fatigue scatter is certified.

## Nonlinear joint load-path to bolt fatigue bridge

- Added `build_bolt_force_histories_from_joint_path` in `slider_fastener_fatigue.py`. It evaluates each chronological separating-force/overturning-moment step with the existing unilateral-contact nonlinear preloaded-joint solver.
- Per-bolt axial fatigue samples are derived from the nonlinear solver's actual bolt tension relative to the initial preload; per-step member clamp and local separation state are retained as metadata.
- Optional per-step/per-bolt in-plane shear histories can be supplied and are passed through to the fatigue history assessment. The normal-contact solver does not synthesize shear or frictional redistribution.
- Added tests for per-bolt history generation, fatigue handoff, contact-separation metadata and malformed shear histories.
- The bridge does not interpolate between load steps. Histories must be chronological and include all extrema; the underlying normal-contact solver remains a rigid-plate model without plate bending, prying, thread-root stress, bolt bending or frictional coupling.
## Flexible slider support-plate contact screening

- Added a reduced-order nonlinear flexible-plate model using a Kirchhoff-Love thin-plate formulation and a Navier sine-series basis for a rectangular plate with four ideal simply-supported edges.
- The model couples modal plate deflection to discrete tension-only bolt springs and compression-only member springs at bolt coordinates. An active-set Newton iteration with backtracking solves contact redistribution after local spring release; a Woodbury-form update avoids repeatedly factoring the full modal tangent matrix.
- A finite rectangular uniform pressure patch supplies the separating load. The solver reports per-bolt tension/clamp, first separation under proportional load ramping, grid-sampled deflection and bending-stress estimates, and equilibrium residual.
- Added independent pure-Python tests for unloaded preload equilibrium, symmetric bolt response, pre-separation load scaling, finite refined modal/grid results, and invalid patch/bolt/material inputs.
- Important model boundary: this is not a general contact FEA model. It assumes a homogeneous isotropic thin plate, small deflection, ideal simply-supported perimeter, and discrete normal springs only at bolt positions. The member contact field is not spatially resolved between bolts; no local pressure distribution, prying, bolt bending, shear/friction, gasket, ribs/welds, plasticity or thermal effects are solved. Stress maxima are sampled on a finite grid and require grid/modal convergence studies. Validate boundary conditions and benchmark against a trusted plate/contact solution before design release.
### Distributed unilateral contact foundation (incremental)

- `analyze_flexible_preloaded_joint` now accepts independent `contact_positions_mm`, `contact_preload_n`, and `contact_stiffness_n_mm` arrays/scalars. Bolt tension springs remain at the bolt coordinates; compression-only contact springs can be distributed on a separate plate-surface support grid.
- The modal Newton tangent includes both spring populations through a combined low-rank update. Reports include each contact node's opening, remaining clamp force, active/separated state, and coordinates; the first separation factor is based on proportional loading.
- Legacy behavior is retained when distributed contact coordinates are omitted, including the historical per-bolt `member_clamp_n` and contact-state fields.
- Added tests for independent bolt/contact coordinates, nonuniform reactions under an eccentric pressure patch, required property data, array-size validation, and coordinate bounds.
- Interpretation: this is a discrete compression-spring foundation approximation to distributed contact, not a continuous pressure field or surface-to-surface contact solver. Contact grid refinement and spring calibration are essential. The simply-supported plate perimeter can carry reactions; the result is sensitive to this idealized boundary condition. No frictional shear transfer, local asperity/contact stress, gasket constitutive law, prying geometry or 3D contact FEA is included.
- The FreeCAD command now exposes both contact modes. The distributed option generates an interior rectangular grid and requests initial clamp force and compression stiffness per node; these are explicit user inputs, not silently inferred material properties. The report lists each node's remaining clamp and separation state.
- The GUI's default reference values are only starting prompts. A user must calibrate total clamp distribution and per-node stiffness from the actual mating geometry, fastener preload, gasket/member properties, or a validated higher-fidelity model. Uniform grid springs do not reproduce edge effects or a true continuum pressure law by themselves.
### Area-weighted unilateral contact foundation

- Extended `analyze_flexible_preloaded_joint` with an area-weighted contact mode. Each discrete contact node receives a tributary area (mm²), initial preload pressure (MPa = N/mm²), and normal foundation stiffness per area (N/mm³). The solver converts these to nodal preload force and nodal spring stiffness using the supplied tributary area.
- Area-based mode rejects incomplete property sets, mixed per-node force/stiffness inputs, non-positive areas/pressures/stiffnesses, and arrays with mismatched lengths. Reports preserve each node's area, initial pressure, foundation stiffness, initial clamp force and current remaining clamp force.
- The FreeCAD GUI now offers legacy colocated springs, directly specified discrete springs, and an area-weighted foundation grid. In the area-weighted mode the user defines the rectangular support footprint, grid density, initial contact pressure and foundation stiffness; the GUI assigns equal tributary area to each cell-center node.
- Report fields now distinguish `separated_contact_indices` from actual `separated_bolt_indices`; the latter is retained for compatibility and only reports bolt separation where bolt-contact nodes are colocated.
- Added independent tests for pressure-to-force conversion, area scaling, scalar/array inputs, incomplete or mixed inputs, and invalid tributary areas.
- Engineering boundary: area weighting gives nodal spring forces and stiffnesses a consistent tributary-area basis, but it is still a lumped Winkler-type normal foundation. It does not integrate a true continuous contact law, infer stiffness from material/geometry, reconstruct CAD face contact boundaries, or solve surface pressure peaks, frictional slip, gasket constitutive behavior, prying or 3D contact. The rectangular footprint is user-defined and must be matched to actual mating surfaces. Grid refinement and calibration against a higher-fidelity solution remain mandatory.
### CAD triangulated support-face contact mapping (incremental)

- Added `slider_contact_mesh.py` to convert a triangulated planar support face into one discrete contact spring per triangle. Each spring is located at the triangle centroid projected into the plate's local XY frame; its tributary area is the actual 3D triangle area.
- The mapper validates a right-handed orthonormal local frame, finite coordinates, coplanarity tolerance, triangle indices, degenerate facets, and that all mesh vertices remain within the rectangular plate coordinate bounds. It rejects out-of-plane or out-of-bounds meshes rather than silently clipping them.
- Added `analyze_flexible_joint_with_contact_mesh(...)`, which passes mesh-derived centroids and true triangle areas into the area-weighted flexible plate/contact solver and records triangle count, total mesh area, and method provenance in the result.
- The reduced tangent solver now switches to modal-space dense solution when the active contact-node count exceeds the number of modal degrees of freedom. This avoids building a larger contact-space Woodbury matrix for dense contact meshes; the equivalent matrix is assembled in modal space.
- Added tests for planar and rotated frames, true 3D triangle area, total-area conservation, invalid frames, non-planarity, degenerate/invalid facets, bounds, solver integration, and numerical equivalence of the modal-space tangent path.
- Scope remains deliberately bounded: this adapter consumes an already triangulated single planar face. It does not yet extract selected FreeCAD subfaces, find opposing-face overlap, clip partial triangle intersections, merge duplicate/overlapping facets, handle curved or non-coplanar interfaces, or run a continuous contact finite-element formulation. A triangle-centroid spring is a lumped approximation; refine the mesh and check convergence before relying on the result.
- The flexible-joint GUI now exposes a `Triangulated CAD contact face` mode. Select the guide layout, support plate, and exactly one planar subface belonging to that plate. The command tessellates that selected face, maps mesh vertices into the plate's local frame, computes triangle-centroid contact nodes and true 3D triangle areas, then asks for preload pressure and foundation stiffness before running the existing flexible-plate solver.
- GUI extraction is intentionally strict: it requires one selected face, non-empty tessellation, and a face planar and contained within the rectangular plate model. The tessellation deflection is user-controlled and also contributes to the coplanarity tolerance; the resulting node count can affect solve cost. This is not an automatic mating-face intersection/contact-pair finder.
### Contact-face mesh integrity and quality checks (incremental)

- The CAD contact-mesh mapper now rejects duplicate triangles even when vertex winding is reversed, non-integer/fractional indices, and non-manifold edges shared by more than two facets. Edge-connected facet components are counted; boundary edges are distinguished from non-manifold topology because open boundaries are expected for ordinary trimmed faces and holes.
- Each facet receives a shape-quality metric: sqrt(3) times longest-edge squared divided by four times triangle area (1 for an equilateral triangle). The mapper reports minimum/maximum triangle area, maximum aspect ratio, boundary-edge count/status, and connected-component count.
- The FreeCAD command includes topology and quality metrics in its contact-model description and flags disconnected contact islands. These diagnostics do not repair meshes or guarantee convergence; poor aspect ratio and disconnected regions require review of the source face and tessellation settings.
- Added tests for duplicate facets, non-manifold edges, fractional indices, boundary topology, disconnected components, and triangle quality metrics.
- CAD contact tessellation coverage is now checked against the exact selected FreeCAD face area (`Face.Area`). The mapper reports signed relative area error and rejects a mismatch beyond the configured tolerance (GUI default 2%). This catches incomplete/overlapping tessellation coverage that basic triangle validity checks cannot detect.
- The area comparison is a scalar coverage check, not a geometric proof that every triangle lies inside the true face boundary or that the selected face is the correct mating surface. For curved surfaces the current planarity requirement still rejects the mesh; exact opposing-face intersection and overlap mapping remain future work.
### Contact mesh positive-area overlap detection

- The planar CAD contact-mesh mapper now performs a projected 2D triangle-intersection check after basic facet/topology validation. A sweep over triangle X-bounds prunes distant candidates; convex clipping computes positive-area intersections for candidate pairs. Shared edges and shared vertices are permitted, while overlapping triangle interiors are rejected.
- The result records how many bounding-box candidate pairs were checked. This is a mesh-integrity check, not a proof of exact face-boundary coverage: the CAD face area comparison remains a separate scalar check, and matching area plus no triangle overlap still does not establish exact geometric coincidence with the intended mating face.
- Added regression tests for overlapping facets with distinct vertex IDs and legitimate adjacent triangles sharing an edge. The pairwise stage can still be expensive for pathological meshes with heavily overlapping bounding boxes; very large production meshes should be benchmarked.
- The FreeCAD flexible-joint assessment object now persists a compact `contact_mesh` provenance block for CAD-face mode: exact face area, tessellated area/error, deflection, triangle/topology/quality metrics, overlap-candidate count, preload pressure and foundation stiffness. Per-triangle arrays are deliberately not duplicated in the document JSON; the solver's actual contact result arrays remain in the assessment output.


### CAD contact mesh winding consistency

- The planar contact mapper now checks the signed projected area of every facet and rejects meshes whose triangles mix clockwise and counter-clockwise winding. A globally reversed but internally consistent tessellation remains valid; winding is reported as provenance.
- This catches malformed/inconsistently oriented triangle sets before they are converted to contact springs. It does not establish outward-face identity or mating-surface orientation, because the spring formulation uses unsigned area and normal-only compression.
- Added regression coverage for mixed winding rejection and globally reversed consistent winding.

### Trimmed CAD face membership sampling

- The FreeCAD CAD-contact workflow now classifies each tessellation triangle's three vertices, three edge interiors (at quarter, midpoint and three-quarter positions), and centroid against the original selected trimmed face using the CAD face point-inclusion API.
- This catches common cases where a tessellated triangle crosses a trimmed boundary or hole even though the mesh total area happens to match the face area. The report stores the sample count, method, and tolerance.
- This is a sampling check, not an exact geometric coverage proof. Narrow slivers or complex trim boundaries can still fall between samples; exact face/mesh intersection or boundary-curve equivalence remains future work. FreeCAD runtime behavior and object-placement conventions still need validation on the target installation.
- Added pure-Python tests for sample accounting, trimmed-boundary rejection, and CAD classifier error handling.
### Sampled CAD wire-to-mesh boundary correspondence
- The triangulated contact-face mapper now exposes its world-coordinate boundary segments (edges used by exactly one triangle).
- The flexible-joint GUI discretizes each selected CAD face edge and compares the mesh and CAD boundaries symmetrically using quarter-point-to-segment distances.
- The check records both directed maximum deviations, segment counts, perimeter lengths/error, tolerance, and an explicit non-exact-proof limitation; mismatches stop the assessment.
- This is a sampled geometric correspondence screen, not exact B-rep wire topology equivalence. Loop nesting/orientation, tiny defects between samples, edge discretization API behavior, and FreeCAD object/subobject placement still require runtime validation.
### Opposing contact-surface gap screening
- Added a pure-Python symmetric mesh-pair proximity analyzer for two triangulated contact faces.
- Samples each triangle at its three vertices, three edge midpoints, and centroid; each sample is projected to the nearest triangle on the opposing mesh.
- Reports signed normal gap range/mean, gap spread, maximum nearest-surface distance, lateral offset, sample count, and tolerance pass/fail. Negative signed gaps flag sampled interference relative to the supplied reference normal.
- Input meshes and reference normal are validated; the analyzer explicitly labels its result as a sampled screen, not exact intersection detection or continuous contact mechanics.
- Current implementation is a callable analysis API; selection/UI integration for choosing and mapping both opposing CAD faces remains pending. Mesh density and nearest-triangle search cost also need practical benchmarking.
### GUI: opposing CAD contact-face pair
- Added `WaxMold_AnalyzeOpposingContactFaces`: select exactly two CAD faces, specify/confirm the first-to-second reference normal, tessellation deflection, maximum absolute gap, and maximum lateral offset.
- The command tessellates both faces, runs the symmetric mesh-pair screen, and reports signed gap min/mean/max, spread, nearest-surface distance, lateral offset, sample count, and pass/review status.
- A default cap of 2,000 triangles per face bounds the current exhaustive nearest-triangle search. Increase tessellation deflection for larger faces; changing the API limit should be deliberate because work grows approximately with the product of the two triangle counts.
- The command currently assumes selected subface tessellation coordinates are already in a common world coordinate frame. FreeCAD subobject placement/transform behavior must be confirmed in a live document before using results for engineering release.
### BVH-accelerated opposing-face gap field
- Replaced exhaustive nearest-triangle scans with a median-split AABB bounding-volume hierarchy (BVH), using point-to-node lower bounds to prune triangles that cannot be nearest.
- The analyzer retains every sampled source point, nearest point on the opposing mesh, signed normal gap, Euclidean nearest distance, and lateral offset. It also reports BVH node visits and exact triangle-test counts for performance diagnostics.
- Added 95th-percentile absolute gap and the source locations of minimum/maximum signed gap; the GUI summary now exposes these values and BVH work counts.
- Added regression tests comparing BVH nearest points against brute-force search on a separated multi-triangle case and verifying gap-map sample records on parallel faces.
- Limitations: still a sampled mesh-to-mesh proximity field, not exact B-rep distance, continuous surface integration, collision proof, or contact pressure solution. Memory grows with the number of samples because the spatial field is retained. Benchmarking with representative FreeCAD meshes and live placement verification remain necessary.

### 3D contact gap map visualization
- Added a pure tolerance-driven classifier for opposing-face gap samples: interference, within-tolerance gap, excessive gap, and lateral mismatch. Lateral mismatch takes precedence so tangential misalignment is not hidden by a normal-gap classification.
- The opposing-face GUI command now creates a persistent FreeCAD document group with four independently colored point-cloud layers, sample counts, analysis status, and JSON provenance containing the exact thresholds, reference normal, tessellation deflection, BVH method, and classification counts.
- Point-cloud creation is transactional: if a Points workbench feature fails to create, all objects created by the command are rolled back.
- Added tests for each classification, precedence, and malformed input.
- Limitations: this is a sampled point map, not a continuous scalar field or interpolated surface heat map. It displays source-side sample locations only; the second face is not painted, and no exact B-rep contact/intersection or pressure solution is implied. FreeCAD Points workbench availability, point-cloud rendering, object persistence and face coordinate transforms still require runtime verification in FreeCAD.


### Triangle-area-weighted opposing-face gap statistics
- Every opposing-face sample now carries the area of its source triangle. A seven-sample-per-triangle area attribution assigns one seventh of that triangle's area to each vertex, edge-midpoint and centroid sample.
- Added area-weighted category totals and percentages for interference, within-tolerance, excessive gap and lateral mismatch, plus area-weighted signed/absolute mean gap. The GUI persists these statistics alongside the point-cloud classification counts.
- The reported total is the sum of the two sampled face areas (both directions), not a unique interface area. It is a discrete sampling attribution, not a continuous surface-area integral; category boundaries and unsampled defects can be missed. Mesh refinement/convergence and independent geometric validation remain necessary.
- Added tests proving unequal triangle areas affect percentages by area rather than sample count, rejecting missing/invalid area metadata, and checking the parallel-face area total.


### Contact gap sample CSV export
- Opposing-face screening records now identify the source face, source triangle, sample location, nearest opposing point, signed normal projection, Euclidean nearest distance, lateral offset, classification and one-seventh triangle-area attribution.
- The analysis command offers an optional CSV export after generating the point map. Canceling the file dialog leaves the CAD analysis intact.
- CSV values use invariant decimal formatting and explicit millimetre column names. Export is a record of the discrete samples, not a continuous field or exact contact solution.


### Piecewise-linear VTK contact gap field
- Added VTK legacy POLYDATA export from the two directional opposing-face meshes. Each source triangle is reconstructed from its three sampled vertex values; signed gap, lateral offset and Euclidean nearest distance are point scalars.
- Edge-midpoint and centroid samples are not fitted into a higher-order surface. They independently estimate the maximum interpolation residual per triangle, exported as cell data with source triangle area and source-face/triangle identifiers.
- The GUI export dialog supports VTK surface field or the original detailed CSV sample table.
- The residual is a finite set of checks, not a mathematical error bound; piecewise-linear values are approximate and nearest-point correspondence may be discontinuous. No exact B-rep contact, continuous pressure solution or FEA is claimed.


### Interpolated contact-gap area classification
- Added per-triangle barycentric piecewise-linear fields fitted from the three vertex nearest-surface samples.
- The triangle is clipped by affine half-planes for lateral-offset acceptance and signed-gap thresholds. The resulting polygon areas provide mutually exclusive estimated areas for interference, excessive gap, within-tolerance and lateral-mismatch categories; lateral mismatch retains precedence.
- Category areas partition the full triangulated area exactly for the selected piecewise-linear model. This is not an exact classification of the underlying CAD surfaces.
- Edge-midpoint and centroid samples remain independent residual checks and are not used to fit the field. High residuals indicate that refinement or denser tessellation may be needed.
- Both directional face meshes are counted, so total area is the sum of both faces rather than unique interface area.


### Residual-driven CAD contact-mesh refinement planning
- Added a per-triangle planner that compares the three edge-midpoint and centroid nearest-surface samples against the vertex-fitted piecewise-linear gap and lateral fields.
- Triangles are prioritized by normalized residual and by sampled crossings between interference, excessive-gap, within-tolerance and lateral-mismatch classes. The plan records reasons, residuals, priority and a bounded recommended refinement level.
- The GUI asks for explicit gap/lateral residual limits, persists the complete compact plan in the contact-map provenance, and reports how many source triangles require attention.
- Added a separate CSV export for the ranked triangle list so the plan can be used to target CAD re-tessellation and inspection.
- Important limitation: this is a refinement recommendation, not a mesh edit. The original CAD faces must be re-tessellated at a smaller deflection and the full opposing-face analysis rerun. Subdividing existing planar facets cannot recover CAD curvature omitted by the original tessellation. Residuals are indicators, not guaranteed error bounds.
- Regression tests cover uniform fields, nonlinear residuals, classification crossings, priority ranking, incomplete samples, limits, CSV output and malformed/duplicate recommendations.

### Iterative original-CAD contact-face re-tessellation
- Added an adaptive opposing-face analysis coordinator that calls both original CAD-face tessellators at progressively smaller linear deflections, reruns the symmetric BVH proximity analysis, and reevaluates gap/lateral interpolation residuals and classification-crossing flags after each pass.
- The run records every deflection, per-face triangle counts, sample count, residual maxima and flagged-triangle count. Convergence additionally compares minimum/maximum/mean signed gap, maximum lateral offset and all four interpolated classification-area percentages between consecutive tessellations. It stops only when within-mesh residual limits, classification checks and inter-pass metric-change tolerances are all met; a single pass is explicitly insufficient to establish inter-pass stability.
- The opposing-contact GUI now exposes this loop and stores its iteration history and final deflection in the persistent contact-map provenance. VTK/CSV exports use the final re-tessellated analysis result.
- This is genuine re-tessellation of the selected CAD faces, not subdivision of the previous planar mesh. It is still globally uniform per pass rather than locally adaptive: the per-triangle plan ranks where refinement is needed, but the current FreeCAD face tessellation API is rerun for each whole selected face.
- The convergence status is limited to the configured finite sample/residual and inter-pass summary-metric criteria. Tessellation deflection is not a guaranteed global distance bound; nearest-point correspondence can change discontinuously. Triangle budgets, FreeCAD face placement, and the live tessellation API still require runtime verification.
- Regression tests cover convergence after a finer CAD tessellation, exhausted refinement passes, invalid controls, and callback failures.

### CAD object-placement handling for opposing contact faces
- Added a pure-Python mesh transform helper that validates finite input/output coordinates and triangle connectivity while applying an explicit point transform.
- The opposing-contact GUI now retains the owning document object for each selected subface, applies that object's Placement to tessellated local vertices exactly once before building the opposing-face BVH, and rotates the default surface-axis normal through the first object's placement rotation.
- Both faces are consequently compared in a common world coordinate frame when FreeCAD supplies subface tessellation in object-local coordinates. This assumption must still be confirmed against the exact FreeCAD 1.0 selection/subshape API in a live document; do not apply the helper again to already-world-space vertices.
- Regression tests cover translated coordinates, topology preservation, invalid connectivity, non-finite transformed coordinates and transform callback failures.
- Contact-map provenance now records both selected owner object names/labels, placement translation and rotation quaternion, the common world-coordinate convention, and the final (not merely initial) tessellation deflection. This makes the placement assumptions auditable when reopening a saved analysis.

### Local contact-gap diagnostic refinement
- Added `refine_contact_gap_samples_locally(...)`: rebuilds each source triangle from its original three vertex samples, recursively subdivides only planner-flagged triangles into four children per level, and samples each child at vertices, edge midpoints and centroid against the original opposing-face BVH.
- The output records child path/index, local level, area attribution, nearest point, signed normal gap, nearest distance and lateral offset. It validates source references, complete seven-point input records, unit reference normals, generated-triangle budget and level limits.
- The GUI optionally runs this second-stage diagnostic after global CAD re-tessellation. The operator chooses maximum local level and child-triangle budget; highest-priority recommendations are selected first and any deferred flagged regions are reported. Full refined sample arrays are not embedded in the saved document metadata; only compact provenance/counts are stored.
- This stage refines sampling on the existing piecewise-planar source mesh only. The opposing search still uses the original opposing mesh. It does not recover CAD curvature, re-tessellate B-rep patches, prove continuous clearance, or calculate contact pressure. It is not a replacement for the global original-CAD-face re-tessellation pass.
- Added `local_contact_gap_refinement_csv(...)` and a conditional GUI export filter for locally refined diagnostic samples. The CSV includes original/refined triangle IDs and paths, sample coordinates, nearest points, area attribution, signed gap, nearest distance and lateral offset. Saved document metadata remains compact; the detailed point rows are exported only when explicitly requested.
- Local child samples now use the same bidirectional normal-ray intersection against the original opposing-mesh BVH as the parent analysis, with explicitly tagged nearest-projection fallback when neither ray hits. Both normal-ray and nearest-projection metrics are retained in the detailed local sample records and CSV; compact local results also report ray-hit and fallback counts. Local child samples are classified with the same configured gap and lateral-offset thresholds as the parent surface-pair analysis. Saved compact metadata records category counts and the thresholds used.

### Bidirectional normal-ray contact-gap measurement

- The symmetric opposing-face sampler now casts rays in both directions along the configured reference normal against the opposing triangle BVH. When a ray intersects, the reported signed gap comes from the nearest absolute normal-ray hit, and lateral offset is zero by construction for that correspondence.
- If neither ray direction intersects the opposing mesh, the sampler explicitly falls back to the previous nearest-triangle projection. Every sample retains the nearest-point distance and nearest-point projected gap/lateral offset separately, plus a method tag and optional normal-ray hit point.
- The result reports normal-ray hit and fallback counts. BVH work counters include both nearest-point and ray-intersection traversal.
- Regression tests cover a tilted opposing plane (normal-ray distance differs from nearest-point projection), a lateral miss with explicit fallback, and forward-ray hit selection.
- This improves the meaning of the sampled normal gap but remains a triangulated-mesh method. A ray can miss because of finite face boundaries, tessellation gaps, or mesh defects; nearest-projection fallback is not a normal intersection. It is not exact B-rep distance/intersection, continuous surface validation, or contact mechanics. Curved-surface accuracy remains dependent on CAD tessellation and convergence.

## Triangle-mesh self-intersection screening

- Added `analyze_triangle_mesh_self_intersections(...)` as a pure-Python geometry service for detecting non-adjacent triangle intersections in triangulated CAD surfaces.
- Broad phase: sweep over triangle AABBs with a configurable candidate-pair budget. Narrow phase: 3D separating-axis testing using both face normals, edge-cross-edge axes and in-plane edge/normal axes; coplanar overlap is included.
- Indexed topological neighbours sharing one or more vertex indices are excluded from the non-adjacent intersection count by default, because their shared edge/vertex is expected. They can be included in the test and are reported separately as topological-neighbour contacts.
- Reports candidate and tested pair counts, intersecting triangle IDs, shared topology, tolerance and method provenance. A hard candidate budget prevents uncontrolled pair explosion.
- Regression tests cover non-coplanar crossing, coplanar overlap, ordinary shared-edge neighbours, and budget/input validation.
- The opposing-contact-face GUI command now re-tessellates both selected CAD faces at the final adaptive deflection, runs this screen on each face, and stores the complete diagnostics in the persistent ContactGapMap metadata. The report shows each face's intersection and candidate-pair counts and warns when non-adjacent intersections are found. A per-face candidate-pair budget is user-configurable.
- This is a tessellated-mesh screen, not an exact OpenCascade B-rep self-intersection proof. Excluding indexed neighbours can miss folded overlap between adjacent facets; duplicated geometric vertices with different indices are treated as non-neighbours. Tessellation density and tolerance affect results. It is now integrated into opposing-face review, but not yet a complete mold shut-off/sealing-zone solver.

### Multiple normal-ray intersections and layered-surface warning

- The normal-ray BVH traversal now gathers all distinct forward intersections in both reference-normal directions, not only the nearest hit. Coincident hits at shared triangulation edges are merged by ray-parameter tolerance while preserving all contributing triangle IDs.
- Every surface-pair sample stores the complete signed intersection list, hit count and a multiple-hit flag. The primary gap remains the closest absolute normal-ray hit; nearest-point projection remains an explicitly tagged fallback only when no ray intersects.
- Summary metrics report samples with multiple distinct intersections and total distinct ray intersections. Local refinement uses the same all-hit traversal, and its CSV includes the complete intersection list as compact JSON.
- Multiple hits can indicate layered, folded or self-overlapping geometry along the chosen normal, but do not by themselves prove a defect: the ray may legitimately cross multiple disconnected surface regions. They are diagnostic flags for review, not automatic rejection criteria.

## Shut-off boundary loop diagnostics

- Added `analyze_triangle_mesh_boundaries(...)` to extract boundary edges from indexed triangle topology, traverse closed loops/open chains, and detect branch vertices and non-manifold edges.
- Each closed loop reports ordered vertex IDs and world points, perimeter, 3D vector polygon area, a resulting polygon normal, and maximum deviation from the resulting plane against a configurable tolerance.
- The opposing-contact-face GUI review now runs boundary analysis on both final adaptively tessellated faces and stores full loop records in the persistent ContactGapMap metadata. The report shows loop counts, topology status and total closed-loop perimeter for each face.
- Tests cover a square loop, multiple disconnected boundary loops, a branched boundary vertex, and invalid input/tolerance.
- These loops provide measurable boundary evidence for future shut-off design, but do not yet identify mating loop pairs, classify outer loops versus holes, verify nesting/orientation, measure CAD B-rep wire correspondence, or establish sealing contact pressure. The computed polygon area is a 3D vector-area measure and planarity is checked against its resulting normal; exact B-rep wire topology is not proven.


### Planar shut-off sealing-land width assessment

- Added `analyze_shutoff_land_geometry(...)` for an explicitly supplied inner/outer pair of closed boundary loops. It constructs a local plane frame from the reference normal, checks both loops against a common planarity tolerance, rejects self-intersecting loops, verifies strict nesting and rejects boundary crossings/tangencies.
- Reports projected inner/outer areas, annular land area, symmetric sampled nearest-segment width statistics (minimum, mean and 5th/50th/95th percentiles), sample count and a configurable minimum-width screening status.
- Regression tests cover a constant-width square annulus, a narrow-land warning, non-nested/crossing contours, non-planarity, invalid normal and sampling controls.
- This is a polygonal sampled geometry screen, not a continuous minimum-width proof or exact B-rep analysis. It does not calculate contact pressure, deformation, process capability, leakage rate or leak-tightness. The opposing-contact-face GUI workflow now evaluates all ordered pairs of closed boundary loops on each selected face, filters them through the planar nesting checks, asks for a minimum-width screening threshold, reports the narrowest candidate per face, and persists candidate diagnostics in the contact-map metadata. This is tessellation-derived loop extraction. The width solver now retains each sampled source location, nearest opposing-boundary point and local width. The GUI adds red point markers below the configured width and green markers at/above it inside ContactGapMap; these are discrete diagnostic samples, not a continuous width heat map. FreeCAD runtime behavior, face-normal alignment and display-object compatibility still require validation.

### Shut-off land triangulated-face continuity screening

- Added `analyze_shutoff_land_mesh_continuity(...)` to screen whether a selected planar face mesh is consistent with one annular land candidate. It checks edge-connected triangle components, non-manifold edges, open chains, exactly two boundary loops, identity of the selected inner/outer indexed loops, planarity, consistent triangle winding and projected triangle-area agreement against the polygonal annular area.
- Strengthened the screen with a projected-triangle overlap test using an X-axis sweep broad phase. It records candidate-pair count, positive-area overlap-pair count, accumulated pairwise overlap area and maximum pair overlap. Positive-area overlap now yields `overlapping_projected_triangles` when higher-priority topology failures are absent.
- Boundary validation now compares the exact undirected indexed edge set from the selected inner/outer loops against every one-use mesh boundary edge. This prevents a reordered contour with the same vertex set from passing the previous set-only identity check.
- Integrated overlap diagnostics into the GUI candidate metadata and report. Regression tests cover a connected square annulus, projected-area mismatch, a disconnected extra mesh component and duplicated projected coverage.
- Added interval-length-weighted width qualification on both polygon boundaries. The analysis now reports qualified and deficient boundary lengths, percentages, contiguous sampled deficient runs, run endpoints, minimum/mean sampled width and a conservative qualified length (the smaller of the two boundary values). GUI point colors are assigned per sample, and the report summarizes each candidate's qualified lengths and deficient-section count.
- A pass combines indexed annular boundary topology, no detected positive-area triangle overlap, planarity and projected-area agreement. It is stronger than area-only screening, but still not an exact CAD B-rep coverage proof: sub-tolerance defects, tessellation deviation, curved-surface coverage and contact pressure remain unproven. FreeCAD GUI execution remains unverified.

### One-to-one shut-off boundary loop matching

- Added `match_shutoff_boundary_loops(...)` to pair closed loops from two opposing face meshes. It samples each loop's vertices and quarter points along every edge, projects contours into the plane normal to the chosen pull/reference direction, and measures symmetric lateral deviation plus absolute normal separation.
- Candidate loop pairs are assigned with a rectangular Hungarian algorithm using a documented normalized weighted objective: lateral deviation, then normal separation, then perimeter difference. This avoids order-dependent greedy matches; the result reports matched/mismatched pairs and unmatched loops on either face.
- The opposing-face GUI workflow now runs this matching using the configured lateral and normal-gap tolerances, persists the full pair diagnostics and displays the match status and maximum deviations.
- Regression tests cover matching equal contours separated along the normal, a lateral contour shift, unmatched loops and invalid tolerances.
- The assignment is globally minimum-cost for that normalized weighted objective, but the underlying metric remains a sampled polyline correspondence heuristic, not exact CAD-wire matching. It does not establish loop nesting, outer/inner loop orientation, continuous curve Hausdorff bounds, shut-off land width, surface contact pressure or leak-tightness.
