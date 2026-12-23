# Architecture

## FreeCAD cavity B-rep geometry manifest

`freecad_cavity_geometry.py` extracts explicitly selected closed FreeCAD solids as a versioned, serializable SI manifest. Each solid is recorded separately with its B-rep kernel volume and surface area, center of mass, axis-aligned bounds, topology counts, source document/object identity, and an explicit associated feed-network node. Optionally, the caller supplies an explicit CAD gate/connection point in millimetres and a length tolerance; the adapter converts the point and feed-node coordinates to SI and verifies their spatial coincidence. Without that optional point check, the association remains explicitly spatially unverified. FreeCAD internal millimetres are converted to metres, square metres, and cubic metres.

The adapter rejects null/invalid shapes, open or invalid solids, empty solid sets, overlapping solids within one selected object (using B-rep boolean common-volume checks to prevent double-counting), non-finite or non-positive measurements, unknown feed nodes, stale feed-network revisions, and supplied connection points outside the declared tolerance. Multiple solids in one selected object remain separate regions; their volumes are not silently fused. The manifest carries its own deterministic SHA-256 over the serialized measurements and explicit associations, supports strict schema-checked JSON round-tripping, and can be persisted as a native versioned `cavity_geometry_manifest` object inside an existing WaxMold `.FCStd` project. This digest identifies the manifest content, not the underlying B-rep file or a certified geometry identity.

This is the first CAD-to-feed-network geometry bridge, not cavity filling physics. A feed-node association is user-declared and does not prove that a gate actually opens into that cavity. The measured cavity volume is not yet inserted into the gas-compartment state tracker or transient wax solver. No cavity hydraulic resistance, discretization, front propagation, gas escape path, or thermal coupling is inferred. Before those are enabled, the CAD cavity must be partitioned into physically connected regions and mapped to explicit gate/interface surfaces with independently checked connectivity.

## Same-solid CAD region references for cavity mesh audits

Regional cavity surface audits accept explicit FreeCAD references in either legacy single-solid form (`ObjectName`) or indexed form (`ObjectName::SolidN`, with one-based solid numbering). A multi-solid object must use the indexed form; an ambiguous whole-Compound reference is rejected. The selected solid alone is tessellated, and the report records the object name and zero-based solid index. Stale indices and non-closed selected solids fail closed.

`freecad_cavity_mesh_audit_request.py` builds a reproducible geometry-audit request directly from these same solid references. It measures each selected B-rep solid's kernel volume in mm³, converts it to m³, hashes the exact MSH artifact, and binds the resulting volumes to the physical volume/surface maps and solid references. A single solid cannot be assigned to two independent CAD regions. This removes the prior manual-volume versus surface-object mismatch path for callers using the builder.

The builder still depends on the caller's FreeCAD document remaining unchanged between request construction and execution. The request checksum protects the MSH file, not the CAD document or its B-rep revision; a future document/shape fingerprint and immutable CAD snapshot are still required for fully reproducible CAD-side evidence. The sampled surface comparison remains an approximation, not a certified Hausdorff bound.
## Principles
- Keep geometry operations separate from GUI commands.
- Never silently modify the source pattern; create new document objects.
- Keep wax shrinkage and alloy casting shrinkage as separate process inputs.
- Treat automated suggestions as reviewable proposals, not manufacturing approval.
- Use FreeCAD document properties for persistent, editable design parameters as the workbench matures.

## Current modules
- `analysis.py`: read-only topology and bounding-box inspection.
- `validation.py`: basic solid and B-rep checks.
- `pull_direction.py`: vector normalization, face-normal sampling and projection helpers.
- `draft_analysis.py`: trimmed-face UV-grid draft screening with minimum/maximum sampled angles per face.
- `undercut_analysis.py`: directional ray-occlusion screening, edge-connected grouping, source-linked review compounds, and conservative lateral direction estimates from area-weighted face normals. Review regions also record a vertex-projected span along a proposed lateral axis; this is only a geometric extent descriptor (curved-edge extrema may lie between vertices), not a required release stroke. Direction estimates are rejected when normals cancel or align with the main pull axis; they are not collision-free slider trajectories.
- `parting.py`: user-positioned plane proposal along the pull axis plus B-rep edge-based silhouette/parting-boundary candidates classified from adjacent face normals. Tangent-only edges are filtered unless they adjoin a face with a meaningful pull-facing component. Curved-face silhouette curves are not reconstructed and the candidates are not an optimized parting line.
- `shrinkage.py`: explicit uniform linear scaling helper; no process defaults. The scaling transform is covered by a FreeCAD smoke assertion for dimensions and centre preservation, but requires runtime execution in FreeCAD 1.0.x.
- `compensation.py`: separate sequential wax-pattern and alloy-casting compensation factors.
- `cores.py`: typed planning metadata for side cores, sliders, lifters and moving cores.
- `core_geometry.py`: creates a solid prism core from one selected planar pattern face and a continuous prism travel envelope. It can also create two conceptual guide-rod envelopes beside a generated core, sized from projected bounds, requested lateral margin, travel and engagement length; mating bores, bushings and support hardware are not generated. `analyze_swept_envelope` checks that envelope against supplied obstacle shapes using Boolean common volume and shape-to-shape minimum distance, separating collision from clearance violation. This is geometric interference screening, not full kinematic or manufacturing validation; curved faces, shutoffs, retention and guides remain future work.
- `feed_system.py`: standalone cylindrical sprue, runner, gate or vent layout primitives.
- `mold_blank.py`: oriented two-half mold blank; maps the chosen pull vector to local Z, accepts either a split fraction or an explicit distance from the pull-side minimum, intersects the pattern with each half blank, cuts each half independently, checks for volumetric overlap and conservation of the pattern volume across the two cavity halves, then returns geometry to world coordinates. The split is a plane perpendicular to pull and remains a proposal, not an optimized parting solution. A mold blank can now consume a parting-plane proposal only when its linked source pattern, pull direction and stored projection coordinate validate; the generated group retains a link to that proposal.
- `create_slider_motion_preview` creates isolated display copies for Qt-timer-driven motion preview. The GUI updates only preview Shape objects; source components and their placements remain unchanged. The preview is visualization only and does not provide continuous collision detection, dynamics or a safety interlock.
- `step_export.py`: expands selected assembly groups to unique valid solid leaf objects and exports the original component objects as separate STEP entities; it does not fuse components or modify source geometry. Existing destination files are rejected rather than silently overwritten.
- `Commands.py`: FreeCAD GUI command layer for pattern review, parting proposals, mold blank generation, planar core creation, guide-rod layout, conceptual rear retainer plate, two-bore carriage cross-plate, plain guide-bushing pair, adjustable stop-collar pair and swept-envelope obstacle checks.

## Planned subsystem boundaries
1. Pattern import, topology diagnostics and healing suggestions.
2. Full visibility-aware pull-direction, draft and undercut analysis with robust curved-surface silhouette and topology handling.
3. Parting-line / parting-surface proposals with user-editable boundaries and topology-aware splitting.
4. Core, side-core, slider and lifter geometry with travel envelopes.
5. Wax feed system: sprue, runner, gate and vent sizing/layout.
6. Ejection and cooling layout.
7. Mold base, guides, fasteners and tolerances.
8. Motion, collision and assembly validation.
9. Drawings, BOM and STEP export.

## Dimensional compensation
The initial model assumes sequential contractions from tool cavity to wax pattern and then from wax pattern to final casting. It computes each stage independently and multiplies the two scale factors. Real production may need anisotropic or empirical compensation, and the workflow must prevent applying the same factor twice. No shrinkage percentages are supplied as production defaults; values must come from measured process data.

- `create_slider_rear_retainer_plate`: creates a rear cross-plate at the guide-rod end plane, sized from the linked core and guide layout with user-entered thickness and margins. It is a layout solid only; stress, deflection, bolt pattern and mold-load checks are not performed.

- `create_slider_carriage_plate`: creates a perforated carriage cross-plate with two guide bores derived from the guide layout and explicit radial clearance. It is linked to the core and guide set; core attachment hardware, bushings and structural verification are not included.

- `create_slider_guide_bushings`: creates two separate annular plain-bushing solids at the carriage guide bores. Inner and outer radial clearances and axial extension are explicit inputs. Material, lubrication, retention, wear, tolerance class and structural validation remain unspecified.

- `create_slider_stop_collars`: lays out two annular stop-collar solids on the guide rods, positioned from the core's full-stroke endpoint plus a user offset. They are not clamped and do not include set screws, split clamps or impact-load validation.

- `create_split_slider_stop_collars`: creates two split annular stop collars with paired clamp ears, radial slit, bolt clearance holes and schematic shank/head/nut solids. The fastener is a visual concept only; threads, preload, clamp force, material strength and impact capacity are not evaluated.

- `create_core_mount_carriage`: creates a derivative carriage plate with four through-holes located outside the core's projected bounding rectangle. Hole diameter, radial clearance, pattern offset and minimum edge distance are explicit. It checks plate-edge and guide-bore spacing, but does not create the mating core flange or validate fasteners, preload, strength or fatigue.

- `create_core_mount_flange`: builds a separate rectangular frame flange around the projected core envelope. It uses the same four-hole centers as the derivative carriage plate and places its contact face against the carriage plate. The aperture is based on projected core vertices; it is not fused to the core and does not validate curved-surface clearance, bolt preload, material strength or fit.
- The core-mount bolt-center axial coordinate is tied to the actual carriage plate mid-plane (`max(core projection) + axial offset + half plate thickness`), not the midpoint of the core depth.

- `create_core_mount_fasteners`: creates four separate schematic hex-head bolt solids and four separate hex-nut solids. Shanks span the flange and carriage plate and protrude beyond the nuts. The geometry is linked to the selected carriage/flange pair; threads, washers, preload, torque, locking and structural capacity are not modelled.

- `analyze_slider_assembly_motion`: constructs a linear swept solid for every moving component over the configured home-to-working interval and checks each envelope against every fixed component. For rigid translation without rotation, the extrusion represents the complete path rather than sampled poses. It also checks moving/moving pairs once because their relative geometry is invariant; optional fixed/fixed checks screen the stationary frame. When an issue exists, binary refinement estimates its earliest position. The report records category-specific collisions, clearance violations, unavailable checks, collision markers and minimum swept-path separation. This is not a general multi-axis, rotating, deformable or dynamic collision solver.

- `create_slider_motion_setup`: stores validated mechanical minimum/maximum, home and working translation positions for a generated core. The operating range is separate from the core's available stroke. The setup is metadata only and does not create physical end stops, sensors, actuator or force limits. `analyze_slider_assembly_motion` consumes this setup to build swept envelopes only across the configured home-to-working interval.

- `create_slider_assembly_snapshot`: creates display-only copies of selected valid slider solids in assembled or radially exploded layout. Each copy links back to its source component and records its visual offset. Source geometry and placements are never changed. These snapshots are not associative assemblies, constraint solvers or kinematic simulations.

- `create_slider_motion_state_snapshots`: creates two static display states (home/closed and working/open) from moving and fixed component groups. Every moving component is translated by the same travel-axis displacement; fixed components retain their source coordinates. Optional motion setup controls both positions. Source objects are never modified; this is not a time-based animation or constrained assembly.


- `Export Slider Assembly as STEP`: exports selected solids and/or nested groups as separate STEP components. This is a neutral-format geometry handoff, not a validated manufacturing assembly; colors, constraints, metadata and all downstream CAD semantics depend on the receiving application and STEP exporter.


- `analyze_slider_hardware_interference`: expands selected nested component groups, deduplicates leaf solids and checks every unique pair for volumetric overlap and minimum separation. It creates a report group and red collision markers for positive-volume intersections. The check is geometric screening only; it does not classify intended contact fits or validate tolerance stacks, preload, material strength, deflection, wear or operating loads.


- The slider hardware interference checker recognizes linked guide-rod/bushing, bushing/carriage and rod/carriage interfaces. It uses each generated component's stored **radial** clearance as the required surface-to-surface gap for that interface; unrelated pairs use the user-entered global fallback. Pair reports identify which rule was applied. This remains a geometric fit-screening aid: it does not evaluate ISO fit classes, tolerance stacks, thermal expansion, lubrication, wear, loads or structural behavior.


- `analyze_slider_guide_alignment`: checks the two generated guide rods for mutual angular alignment, deviation from the guide-layout axis, centerline spacing and consistency of their nominal cylindrical geometry. Stop collars and split stop collars now carry role and radial-clearance metadata; the pairwise interference checker recognizes their guide-rod fit. Core-mount flange and carriage roles are tagged so their intended mating contact is not assigned a nonzero minimum clearance.

- Guide alignment is measured from the actual cylindrical B-rep surfaces (axis, centerline point and radius), not only from stored layout vectors. The smoke macro physically shifts one guide rod and verifies that the spacing mismatch is detected. This remains a nominal geometry check and does not validate installed supports, bearing preload or loaded deflection.

- `analyze_core_mount_fastener_fit`: validates the four bolt positions, cylindrical hole faces in both the carriage and flange, hole-axis parallelism/coaxiality, bolt shank diameter and nut-bore radial gap. Bolt/nut roles and fastener center metadata are stored on generated components. This is geometric fit screening only, not a thread, wrench-access, torque or structural calculation.

- `analyze_core_mount_socket_access`: creates annular 3D socket-wall envelopes around all four bolt heads and nuts, extending them along their axial approach corridors. The envelopes are checked against the mounting flange, carriage and any additional selected obstacle groups. Red markers identify intersecting geometry. This is an axial socket-access screen, not a wrench-handle sweep or ergonomic/torque validation.

- `analyze_assembly_service_sequence`: accepts components in installation order, creates a straight-line swept approach envelope for each part, and checks it against components installed earlier. It records the reverse disassembly order and reports blocked steps with red intersection markers. A configurable final engagement zone is excluded to avoid treating designed final seating/contact as an insertion-path obstruction. This is a one-axis sequence screen, not a full assembly planner.
\n\n- `analyze_core_removal_serviceability`: builds a straight-line swept envelope for a generated core after its mounting fasteners are assumed removed, then checks the envelope against supplied surrounding component groups. It records obstruction markers, the assumed-removed fastener count when a matching four-bolt/four-nut group is supplied, and a clear/blocked/incomplete status. This does not simulate fastener loosening or removal, lifting, rotation, multi-axis extraction, handling, temporary supports or alternative service paths.\n\n\n- `analyze_planar_machining_access`: screens planar face centres against straight cylindrical cutter approach envelopes and selected obstacle solids/groups. It reports clear/blocked/skipped faces and visualizes tool envelopes and intersections. This is not CAM, full-face coverage, pocket/slot reachability, holder collision, cutting-force, fixturing or multi-axis machinability validation.\n

- `analyze_cylindrical_machining_features`: identifies cylindrical B-rep faces, classifies likely internal bores by face-normal/radial orientation, and reports diameter, axial vertex span and L/D ratio. The classification is heuristic and cannot reliably determine blind/through-hole topology or prove drill accessibility.\n
- Cylindrical machining feature screening now attempts conservative blind/through classification from adjacent planar end faces and checks an optional cutter diameter against bore diameter minus radial clearance. Complex intersecting/counterbored features remain ambiguous.

- `analyze_narrow_machining_gaps`: screens opposing planar face pairs for gaps smaller than a selected cutter diameter plus radial-clearance envelope. It reports narrow-gap candidates, not definitive slot features; thin walls and other opposing geometry may also qualify.

- `analyze_internal_radius_candidates`: screens concave partial cylindrical faces as possible internal corner radii and compares their radius with the selected cutter's effective radius. Full cylindrical bores are excluded; partial grooves and other curved cavities may still be reported, so results are candidates rather than confirmed fillets.

- `analyze_planar_machining_access` now optionally checks a simplified cylindrical holder envelope behind the exposed cutter length against supplied obstacle solids. Holder collisions are reported separately and included in blocked-face status; this is not a spindle/collet assembly model.

- `analyze_planar_machining_directions`: runs the planar cutter/optional-holder corridor screen over a set of candidate approach vectors and stores one child report per unique normalized direction. The GUI exposes the six principal machine axes. Aggregate face counts are sums across directions, not unique-face counts; this is candidate-axis comparison rather than arbitrary orientation optimization or CAM verification.

- `analyze_planar_machining_access` now supports simplified flat-end, ball-nose and bullnose cutter bodies. Ball-nose geometry uses a spherical nose joined to a cylindrical shank; bullnose geometry uses a cylindrical shank and toroidal corner transition. These are nominal simplified cutter solids, not flute/tooth geometry or swept CAM toolpaths. The optional holder remains a separate cylindrical envelope.

- **Sampled planar-face access**: each qualifying trimmed planar face is sampled on a 3×3 UV grid. Cutter and optional holder envelopes are tested at each in-face sample against supplied obstacle solids. Results distinguish fully accessible, partially accessible and fully blocked faces, with sample-level counts. This is a discrete coverage estimate; it does not prove continuous access between samples, and the source part is intentionally not treated as an obstacle because the intended cutting/contact region needs a separate stock/removal model.


## Cutter-profile-aware internal radius screening
- `analyze_internal_radius_candidates` accepts flat, ball and bullnose profiles. Concave partial cylindrical candidates are compared against the local corner-contact radius: zero for a nominal sharp flat end mill, effective cutter radius for a ball end mill, and bullnose corner radius. Radial clearance is included for ball/bullnose contact. The report explicitly leaves shank/neck and holder interference unresolved; full cylindrical bores remain excluded.


## Tool-neck interference screening
- `analyze_planar_machining_access` optionally models a coaxial cylindrical neck immediately behind the exposed cutter reach and before the holder. Neck diameter, length and radial clearance are independent inputs. Neck collision counts and markers are reported separately from cutter and holder collisions. The neck and holder remain simplified cylinders and are checked only against supplied obstacles.


- **Multi-direction neck screening**: `analyze_planar_machining_directions` and **Compare Six Machining Directions** now accept the same optional neck diameter, length and radial clearance as the single-direction command. Each child report retains independent neck collision markers/counts, and the parent stores the aggregate neck-blocked face count. This remains a discrete six-axis comparison with simplified cylindrical neck geometry.


## Tool assembly versus finished-part geometry
- Planar access screening intentionally does not treat the source solid as an obstacle for the cutter envelope, because the cutter is expected to remove stock. The optional neck and holder envelopes are additionally checked against the source solid itself. This detects shank/holder interference with pocket walls and finished geometry, separately from external fixture/obstacle interference. A Boolean failure is treated as an unavailable/blocked check, not as clearance. This is still a sampled planar-face analysis with simplified cylindrical neck/holder shapes.


## Effective cutting-length metadata
- Planar machining access preserves the legacy `ToolReach` input as total exposed axial tool length. `FluteLength` / `EffectiveCuttingLength` now identify the cutting-edge portion and default to the full legacy reach when omitted. When flute length is shorter, a separate shank segment fills the remaining exposed length. Neither value is an independently measured cavity depth or a manufacturer specification.


## Separate flute and shank envelopes
- Planar machining access now accepts an optional flute length independent of the total exposed axial tool reach. When the flute is shorter than the exposed reach, a separate coaxial shank cylinder fills the remaining axial segment; its diameter and radial clearance are independent of the cutter diameter. The flute envelope is checked against selected external obstacles, while the shank is checked against both obstacles and the source part because it must not intersect finished pocket walls. The existing neck and holder remain further back in the tool stack. A zero shank diameter is accepted only when flute length equals exposed reach. These are simplified cylindrical envelopes, not helical flute/tooth geometry, transitions, taper, collet or spindle geometry.


## Flute and shank parameter semantics
- `ToolReach` is the total exposed axial tool length from the sampled contact point to the neck/holder transition. `FluteLength` is the cutting-edge portion measured from the contact point back toward the approach side. The optional shank occupies the remaining segment `ToolReach - FluteLength`. A separate shank diameter and radial clearance are used for interference checks. The multi-direction parent report aggregates shank-blocked face counts from its child directions; aggregate counts are sums, not unique-face totals.


## Conical flute-to-shank transition
- Optional `ShankTransitionLength` reserves part of the total exposed `ToolReach` for a conical transition from the cutter's effective envelope radius to the shank's effective radius. The remaining cylindrical shank length is `ToolReach - FluteLength - ShankTransitionLength`. The transition is checked separately against surrounding obstacles and the source part, with independent collision markers and blocked counts. It is a simple frustum, not a manufacturer-specific neck relief, flute runout, fillet or grinding geometry.


- The multi-direction parent report exposes both the configured transition length and aggregate transition-blocked face/sample counts. Its `ShankLength` property excludes both flute and transition lengths. Counts are sums across direction reports, not unique faces.


## Tapered neck transition
- Optional `NeckTransitionLength` reserves part of the overall neck length for a conical transition from the neck's effective radius to the shank's effective radius. The remaining cylindrical neck length is `NeckLength - NeckTransitionLength`; the full neck envelope is checked against the source part and external obstacles. The taper is a simple frustum and does not represent a manufacturer's relief groove, flute runout, blend radius, or grinding details.


## Reduced-diameter neck relief section
- Optional `NeckReliefDiameter` and `NeckReliefLength` describe a short reduced-diameter axial section at the cutting-side end of the cylindrical neck, immediately before the neck-to-shank transition. The section uses the neck radial clearance and is included in the compound neck envelope, so collision checks cover the reduced segment and adjacent neck portions. The relief diameter must be positive and smaller than the nominal neck diameter; its length must fit within the cylindrical neck portion. This is a simplified stepped relief section, not a fully modeled annular groove with radiused roots, manufacturing runout, or toolmaker-specific profile.


- Relief diameter and relief length are an all-or-nothing pair. The multi-direction parent report carries the relief dimensions and radial clearance; child direction reports retain the same values. The relief is part of the neck's overall compound envelope, so it does not receive an independent collision count.


## Rounded relief shoulders
- Optional `NeckReliefBlendRadius` applies a native OpenCascade/FreeCAD B-rep fillet to the smaller-radius circular shoulder edges where the reduced-diameter relief meets the main neck and, when present, the neck-to-shank taper. The coaxial segments are fused before edge selection. If the requested circular edges cannot be identified or the kernel cannot create a valid fillet, that sample is marked as neck-envelope unavailable/blocked rather than being reported clear. This is a geometric edge fillet, not a manufacturer-specific grinding profile; its maximum usable radius is constrained by the radial step and adjacent axial lengths.


## Independent neck-relief placement
- Optional `NeckReliefOffset` positions the reduced-diameter section from the start of the modeled neck, measured along the tool axis toward the holder. The section may be located anywhere within the cylindrical neck length remaining before the neck-to-shank taper. When omitted by API callers, the legacy end-adjacent placement is retained.
- The relieved segment can therefore have a full-diameter neck section on either side. The optional shoulder fillet is applied to the actual circular shoulder(s) bordering the reduced segment; geometry construction or fillet failure remains a blocked/unavailable neck check, never a clear result.
- This remains a simplified coaxial relief model. It does not reproduce grinding wheel runout, manufacturer-specific relief profiles, flute runout, or measured tool geometry.


## Helical flute reference preview
- A machining-access report stores the first valid sampled tip point, tool axis, cutter diameter and effective flute length for optional visualization.
- `Create Helical Flute Centerline Preview` creates a selectable group-like Part feature containing separate helical wire centerlines. Flute count, pitch and centerline radius are user inputs.
- The curves are reference geometry only: they do not subtract grooves, model flute cross-sections, cutting lips, rake/relief angles, runout, or manufacturer-specific tool grinding.
- Critical safety boundary: access and collision checks continue to use the conservative full cutter envelope. The empty regions between helix centerlines are never treated as available clearance.


## Approximate helical-fluted cutter B-rep
- `Create Approximate Helical-Fluted Cutter` builds a flat-end cylindrical cutter blank and subtracts one swept circular tube per flute. Each tube follows a helical spine generated with `Part.makeHelix` and a solid `Part.Wire.makePipeShell` sweep.
- Inputs are flute count, helix pitch, groove-tool radius and approximate radial groove depth. The result is a single-solid B-rep only if every sweep and Boolean subtraction succeeds; otherwise creation aborts and does not return a purported valid cutter.
- The first implementation is restricted to flat-end cylindrical tools. Ball-end and bullnose profiles are rejected rather than silently represented incorrectly.
- This is an approximate groove geometry, not a production end mill. Rake/relief faces, true cutting lips, edge honing, flute runout, variable helix, variable pitch, material, strength and cutting-load checks are absent.
- This generated shape is a visualization/concept object. It does not replace the full conservative cutter collision envelope used by machining-access analysis; no clearance is inferred from the flute valleys.


## Helical-fluted cutter integrity report
- `analyze_helical_fluted_cutter` checks that the selected approximate cutter is one valid solid and compares its B-rep volume with an ideal cylindrical blank of the same nominal diameter and flute length.
- The report records actual/blank/removed volume, removed-volume fraction, vertex-projected axial span and bounding-box dimensions, with a source link to the cutter.
- This is a geometry sanity check only. It does not calculate minimum web thickness, cutting-edge geometry, tool strength, balance, runout or manufacturing conformity.


## Conservative cutter collision envelope
- `create_conservative_tool_collision_envelope` creates a separate final-position collision solid from a machining-access report. It uses the full nominal cutter radius plus the report's radial clearance and deliberately ignores flute valleys.
- The envelope retains a link to its machining report and records profile, effective radius, clearance, reach, axis and preview tip point. It is displayed translucent to distinguish it from the approximate helical-fluted visual B-rep.
- Scope is intentionally limited to the cutter body at one preview position. It does not include shank transitions, neck, holder, spindle or a swept toolpath. It must not be described as a complete machine collision model.


## Conservative tool assembly collision envelope

The **Create Conservative Tool Assembly Envelope** command builds a final-position compound from the selected planar machining-access report. It includes the full-radius cutter envelope, optional flute-to-shank transition, shank, neck and holder using the report's stored dimensions and radial clearances. It deliberately fills helical flute valleys and neck relief/taper reductions so those details cannot create optimistic collision clearance. The compound is coaxial and located at the report's preview sample.

This is not a swept approach path, surface-following CAM toolpath, rotary simulation or machine-wide collision check. No spindle nose, collet, toolholder taper, spindle head, fixtures not supplied as obstacles, or machine axes are inferred. A missing or inconsistent dimension aborts envelope creation rather than silently inventing geometry.


## Linear tool-assembly approach sweep

The **Analyze Tool Assembly Approach Sweep** command takes a generated conservative tool assembly envelope and checks each component separately while translating it from a retracted position to the final preview position along the report's approach axis. The linked source part is always checked; additional selected solid obstacles are included. The result contains one swept-envelope object per component, pairwise collision/clearance results, and red overlap markers where OpenCascade returns a valid common solid. The cutter, transition, shank, neck and holder remain separately identifiable.

The path is a rigid, straight axial translation only. It does not simulate lateral cutting feed, rotation, toolpath coverage, spindle nose, machine head, unselected fixtures or machine kinematics. A clear result applies only to the selected geometry and this single approach segment. Boolean or distance failures are reported as incomplete, never as clear.


## Polyline tool feed sweep

The **Analyze Tool Assembly Polyline Feed** command checks each conservative tool-assembly component along a selected open Part wire. The wire must contain exactly one connected open wire, and its first vertex must coincide with the machining report's preview tip. Straight and curved B-rep edges are discretized into connected linear chords using a user-selected maximum chord deflection (default 0.25 mm); disconnected, closed and duplicate-point paths are rejected. The discretized path is capped at 10,000 points. For curved edges, the requested chord deflection is also added to the required clearance as a conservative approximation margin; the report records both the requested clearance and effective threshold. The tool axis remains fixed while the full cutter/shank/neck/holder envelope is translated along every chord.

The linked source part is checked automatically; other selected solid objects are additional obstacles. Each component receives its own compound swept envelope and pairwise collision/clearance result. This is geometric path screening, not a CAM cutting simulation: it does not model engagement, chip load, rotation, acceleration, rotary axes, machine head/spindle, fixtures not selected, or continuous machine kinematics. A clear result applies only to the exact selected polyline and modeled solids.


## Discrete tool pose-sequence analysis
- **Analyze Tool Assembly Pose Sequence** accepts one pose per line as `dx,dy,dz,axisX,axisY,axisZ,angleDegrees`. Offsets are relative to the machining report preview tip; the axis is the desired tool axis and the angle adds roll about that axis. The conservative cutter, transition, shank, neck and holder components are transformed and checked at every supplied pose.
- The linked source part is checked automatically. Cutter-to-source overlap is excluded as intentional material engagement; transition, shank, neck and holder remain checked. All components are checked against separately selected obstacle solids.
- This is a **discrete pose check**, not a continuous 5-axis swept-volume solver. Collisions between supplied poses can be missed. It does not model rotary-axis limits, interpolation, machine head/spindle, dynamics, fixtures not selected, or full machine kinematics. A clear result applies only to the supplied poses and modeled obstacles.


## Continuous fixed-axis rotary tool sweep
- **Analyze Tool Assembly Rotary Sweep** revolves every conservative assembly component about one specified world-space pivot and fixed axis using the B-rep rotational sweep operation. It checks the resulting swept solids against the linked source part and selected obstacle solids.
- Cutter-to-source intersection is excluded as intentional cutting engagement; transition, shank, neck and holder remain checked against the source. All components are checked against external obstacles.
- This is continuous angular coverage for a **single fixed-axis rotary move**. It does not combine translation with rotation, change the rotary axis during the move, model machine head/spindle, enforce rotary limits, or provide full machine kinematics. FreeCAD/OpenCascade runtime validation is still required.


## Integrated machining assessment

- `machining_suite.py` provides **Run Comprehensive Machining Assessment** as a single entry point. It generates a deterministic Fibonacci-sphere field of 6–512 candidate tool axes, runs the existing planar-access analyzer for each direction, and ranks successful directions using accessible/partial face counts, sampled access ratio and reported interference counts.
- The same run links cylindrical-feature/bore screening, narrow opposing-planar-gap screening and internal-radius candidate screening into one document report. It records the best *sampled* direction and the ranked candidates; the score is explicitly heuristic and is not a cycle-time or process optimizer.
- The direction field covers the full sphere, including both hemispheres. It is finite sampling, not exhaustive continuous orientation optimization. The planar analyzer retains its UV sampling, face-normal and simplified cutter/holder/neck envelope limitations.
- The integrated command does not require a machine model. User-selected obstacle solids are optional and are only used as geometric obstructions.
- Existing linear approach, polyline feed, discrete pose and fixed-axis rotary sweep tools remain available as separate path checks. This release does **not** claim a complete simultaneous five-axis swept-volume solver, automatic collision-free CAM path generation, NC/G-code output, feeds/speeds optimization, machine postprocessing, cutting-force/chatter/deflection analysis or manufacturing sign-off. These require capabilities and machine/process data beyond a generic FreeCAD geometry workbench.


## CAM planner module

- `cam_planner.py` defines user-entered tool records for common cutter families. The tool record stores nominal dimensions, reach, flute count, corner radius, drill/chamfer angles, optional head/neck dimensions, thread designation/pitch, holder envelope and planning stepover/stepdown fractions. Nominal B-rep envelopes are generated for cylinders, cones, dovetail frusta, spherical heads and T-slot heads. It is not a vendor catalogue or exact flute model.
- Feature inventory distinguishes planar and curved faces, probable full cylindrical bores and partial concave cylindrical radii. Opposing planar narrow gaps are screened and matched to the smallest selected flat endmill that fits the measured gap. Tool selection is rule-based and returns candidates; it is not a cutting-process optimizer.
- Surface finishing paths are generated by sampling trimmed B-rep faces in UV rows. Fixed-axis 3-axis mode only accepts planar faces whose outward normal aligns with the selected axis. 5-axis mode records sampled face normals as tool-axis poses and requires ball/lollipop-type tool definitions.
- Bore candidates produce axial drill/ream centerlines where a compatible tool exists, with cutting-length screening and drill-before-ream ordering. Tapping centerlines are added only when the user explicitly maps a bore face index to a matching thread-designation tool. Entry approach, drill point, pecking, breakthrough, reamer allowance and synchronized spindle/feed tapping are not solved.
- With a stock solid, a flat endmill and 3-axis mode, a coarse sampled 2.5D raster roughing path is generated from stock-minus-part occupancy. Grid density is bounded by a sample budget. It is not adaptive pocket clearing and may leave residual stock.
- A user-entered semi-finishing allowance creates a separate offset surface pass before the final surface pass. Cutter volume estimates use nominal cylindrical or spherical-head envelopes. Separate swept cutter/shank/holder components are checked against the target, selected obstacles and (when stock is supplied) the estimated remaining uncut stock. Variable tool-axis changes are subdivided; a conservative angular margin is applied to clearance checks. This is not an exact continuous simultaneous-axis swept volume.
- Remaining stock is estimated with B-rep Boolean subtraction: selected stock minus target part minus generated cutter sweeps. Accuracy is limited by the coarse path and simplified tool envelope.
- The integrated plan stores selected tools, candidate operations, generated paths, collision reports and a proposed operation sequence. It does not produce machine-specific NC/G-code, safe linking/retract strategies, feeds/speeds, cutting-force or tool-life predictions.

- The planner applies a greedy nearest-endpoint ordering within each tool/operation group, reversing individual paths when the opposite endpoint is closer. It reports the estimated inter-path transfer reduction. This is not safe rapid/retract planning and does not check non-cutting travel against fixtures.


## Target platform architecture (roadmap)

The product-level scope, engine boundaries, shared data contracts, simulation maturity rules and staged delivery plan are maintained in [Product Scope and Development Roadmap](ROADMAP.md). That document defines target architecture, not delivered functionality.

The implementation should converge on independently testable Core Platform, CAD, Mold Design, Wax Process, Tree Assembly, Ceramic Shell, Thermal Cycle, Casting, Post-process, Quality, CAM and Data domains, with explicit solver adapters. Keep GUI commands as orchestration/presentation code; keep calculations in domain modules.

### Shared contract requirements

- Every physical input and output has an explicit unit and documented conversion boundary.
- Material and process values retain provenance, applicability range and approval/calibration status.
- Calculated results retain input revisions, method/solver version, assumptions, warnings and convergence state.
- Unsupported physics, missing material data and failed calculations are reported explicitly; they must not silently fall back to fabricated defaults.
- Wax and alloy shrinkage remain separate process stages.
- Screening, engineering estimates, simulation and validated prediction are distinct result classes. Validation requires documented benchmark or experimental evidence.
- Persistent FreeCAD objects and project records require schema versions and a migration strategy.

These requirements are architectural acceptance criteria for new modules. They do not retroactively upgrade the maturity of existing geometry helpers or experimental CAM features.


## Core Platform implementation status

The first shared, FreeCAD-independent engineering contracts are now present:

- `units.py`: explicit unit registry and scalar `Quantity` conversion/arithmetic, including absolute-temperature conversion and rejection of unknown or dimensionally incompatible units.
- `engineering_data.py`: versioned material records and properties, source/provenance, data-status classification, uncertainty and optional temperature applicability ranges.
- `engineering_results.py`: traceable result envelope with maturity/status classes, assumptions, warnings, input references, method version, convergence metadata and evidence requirements for validated predictions.

These modules are deliberately independent of FreeCAD so their data contracts can be tested with standard Python. They are foundational schemas and utilities, not a material database, thermophysical-property model, solver, or project-persistence implementation. Persistent FreeCAD document integration, schema migration, richer compound units and domain-specific material models remain subsequent work.


### Project identity and persistent data model

- `project_model.py` defines a FreeCAD-independent, JSON-serializable project document with stable project/object IDs, schema versions, revisions, timestamps and metadata.
- Domain objects carry typed object labels, revision numbers, payload dictionaries and explicit object links. Broken links and deletion of referenced objects are rejected.
- Project serialization is deterministic and rejects non-JSON numeric values. Schema versions are checked on load; migration handlers for future schema revisions are not implemented yet.
- The project model is a domain contract only. Binding it to FreeCAD document properties, autosave, transactions and migration UI is a later integration task.

The unit registry now also includes common casting/thermal quantities such as force, torque, mass/volumetric flow, thermal conductivity, heat-transfer coefficient, heat flux, specific heat, specific energy and thermal diffusivity. Compound-unit algebra and uncertainty propagation are not yet implemented.


## FreeCAD document persistence adapter

`freecad_project.py` connects the pure-Python project contracts to native FreeCAD documents:

- Creates one identifiable project-root `App::DocumentObjectGroup` with persistent project ID, name, schema/adapter versions, revision, timestamps and JSON metadata.
- Stores engineering records as `App::FeaturePython` document objects with stable object IDs, domain type, schema/revision, JSON payload and native `App::PropertyLinkList` dependencies.
- Reconstructs the pure-Python `ProjectDocument` from document properties and validates schema versions, unique IDs, JSON payloads and dependency integrity.
- Prevents deletion of a project object while another engineering object depends on it.
- Stores metadata in native document properties, so it is included in ordinary `.FCStd` save/reopen operations.

This is the first persistence adapter, not yet a complete parametric-object proxy framework, autosave/transaction manager, migration system, or GUI project manager. Geometry remains stored by FreeCAD's native document model; the adapter stores engineering metadata and links.


### Material library repository

`material_library.py` adds an independent, versioned material repository for waxes, alloys, ceramics, mold materials, binders, tooling, equipment and explicitly classified other records. Entries have stable UUIDs, their own revisions and timestamps; updates use optimistic revision checks. Search supports text, category, grade, property-data status and tags. External project/process owners can register references, preventing deletion while a material is in use. JSON import/export preserves IDs and references.

The repository intentionally ships with no populated physical-property catalogue. A material record is only as trustworthy as its supplied property data: each property must retain units, source, status, uncertainty where known and applicable temperature range where known. Category classification is not evidence of material qualification. The repository is an initial data-management layer, not yet a vendor-data importer, approval workflow, database migration service or FreeCAD GUI browser.


The material repository now has a FreeCAD project bridge: `add_material_to_project` stores a typed `MaterialLibraryEntry` in the `.FCStd` project using the same stable material ID and entry revision; `read_material_from_project` reconstructs the typed record. This allows project objects to depend on material records through native document links. The integration macro now exercises typed material-property round-tripping. It still requires an actual FreeCAD runtime run to validate FCStd behaviour.


### Wax injection process contract

`wax_process.py` defines typed, unit-aware wax-injection recipes with stable IDs, revisions, material references, machine identity, ordered cycle stages, and per-setting provenance/status/uncertainty/operating range. Core settings cover wax and mold temperature, injection and holding pressure, fill/hold/cooling durations; optional fields include ejection temperature, injection rate/speed, charge mass and cycle/open time. Incomplete draft recipes remain representable and report missing required settings rather than receiving fabricated defaults. Recipe persistence uses native FreeCAD project links to the wax and (when supplied) mold material records.

This is a recipe/data contract, not a process solver. No flow-front, pressure-drop, air-entrapment, temperature-field, crystallization or ejection-force predictions are made by this module. Those require separately implemented and verified physical models, geometry/mesh interfaces, boundary conditions and material-property curves.


### Wax-feed network geometry contract

The feed_network.py module introduces a FreeCAD-independent directed feed-network model: named 3D nodes; sprue, runner, gate, vent, manifold and custom segments; polyline centerlines; and circular, rectangular or trapezoidal sections. A segment may use a constant section or a section at each centerline point for linearly interpolated area-volume screening. Coordinate units are explicit and persisted (default mm); cross-section dimensions are typed length quantities. The model reports segment/network lengths, idealized geometric volumes, component volume totals, hydraulic diameter and topology diagnostics (isolated nodes and disconnected components). Duplicate identities, missing endpoints, endpoint/centerline mismatch, invalid dimensions and inconsistent units are rejected.

Feed networks can be stored in .FCStd project metadata through add_feed_network_to_project and restored through read_feed_network_from_project; optional native dependencies can point to material records. These geometric metrics are not pressure-drop, filling-time, flow-front or thermal predictions. Junction losses, non-circular section effects, non-Newtonian wax rheology, transient boundary conditions and mesh convergence are outside this model and must be handled by a separately validated CAE solver.


### Wax rheology data contract

The wax_rheology.py module stores provenance-bearing viscosity measurements for two bounded model forms: a Newtonian temperature curve and an apparent-viscosity temperature/shear-rate surface. Every point carries temperature, positive dynamic viscosity, source and DataStatus; uncertainty is optional. Surface data must form a complete rectangular grid with unique coordinates. The interpolation API returns Pa.s and rejects temperature/shear-rate extrapolation. Surface interpolation is linear in temperature and linear in viscosity against logarithmic shear rate; this is an explicit interpolation convention, not a constitutive law or a substitute for a calibrated rheological model. The Newtonian form represents viscosity as a temperature-only curve.

Rheology records persist in .FCStd projects and link to the wax material record. They are input data for later CAE work; no flow, pressure-drop, fill-front, cooling or crystallization solver is implemented by this module.


### Solver-neutral wax-flow request contract

The solver_interface.py module defines a serializable analysis request without embedding a numerical solver or mesher. It binds a wax-feed network, wax material, rheology model and process recipe by stable project IDs; carries FreeCAD document/object references; specifies target/minimum mesh size, growth, element order and optional boundary-layer controls; and defines tagged inlet, outlet and wall boundary conditions. Inlet control is exactly one of pressure, mass flow or volumetric flow and requires an inlet temperature. Outlet pressure is explicit. Wall thermal conditions are explicit: fixed temperature, heat flux, convection or adiabatic. Dimensional validation rejects incompatible quantities and duplicate boundary tags. Requests persist in .FCStd with native links to all four dependencies.

This is a solver input contract only. It does not create a mesh, select a turbulence/laminar regime, solve non-Newtonian equations, compute flow fronts, or claim convergence. A future adapter must declare supported physics and mesh formats, map geometry tags unambiguously, record solver/version/settings, and return convergence and verification evidence through the EngineeringResult envelope.


### Mesh artifact contract

`mesh_model.py` records solver-neutral mesh artifact metadata: topology and file format, generator/version, coordinate units, source geometry references, node/element totals, element-type counts, named physical groups, artifact URI, optional SHA-256 checksum, and quality metrics. Quality metrics explicitly distinguish signed Jacobian, scaled Jacobian, aspect ratio, skewness, orthogonal quality, element quality, and invalid-topology counts. A mesh cannot be marked validated without quality metrics; known inverted, degenerate, duplicate, or non-manifold defects prevent validated status. Mesh artifacts persist in FCStd and may link to their originating analysis request.

The module does not create meshes, inspect mesh files, calculate quality metrics, or independently verify checksums. Those values must be supplied by a real mesh generator/validator adapter. `REQUESTED` records can exist before an artifact is generated.


### Geometry-to-mesh request and physical groups

`mesh_adapter.py` adds stable geometry entity references (document, object, entity kind and subelement), named physical regions and a mesh-generation request linked to a wax-flow analysis. A wax-fill request requires exactly one fluid-volume region and explicit inlet, outlet and wall regions. Boundary regions map to named boundary conditions; entity references must belong to the declared geometry document. An `INTERNAL_INTERFACE` role is also available for explicitly referenced internal surface pairs; it maps to a dimension-2 Gmsh physical group without requiring an external boundary-condition name. `physical_region_dimension` is the single source of truth for role-to-entity dimension. Geometry revision/checksum fields allow a backend to detect stale inputs. The request persists in FCStd and links to its analysis record.

This remains an adapter contract: it does not inspect FreeCAD topology, prove face identity stability across geometry edits, extract a fluid volume, perform Boolean operations, or invoke Gmsh/Netgen. A future FreeCAD adapter must resolve and validate every reference against the live document and reject stale or ambiguous subelements before meshing.


### End-to-end transient thermal analysis preparation

`thermal_analysis_preparation.py` assembles a `TransientThermalAnalysisRequest` and one ASCII MSH artifact into a `PreparedThermalAnalysis`. It verifies the request SHA-256, reads tetrahedron connectivity, volume-region metadata and surface groups, resolves every tetrahedron to an explicit material region, assigns initial temperatures to every volume node, resolves declared contacts, and maps boundary-condition records to exact external triangle faces. Every external boundary face must be owned by exactly one tetrahedron in its declared geometry region. Finite-resistance contact faces must each be external to one tetrahedron; a perfect-bonded contact face is shared by exactly two tetrahedra, one from each declared region. Contact groups cannot also receive external boundary conditions. Ambiguous boundary-group selection requires an explicit `boundary_surface_group_map`. Unknown solver preferences are rejected rather than ignored. The returned state is `prepared_not_solved`; calling `solve()` runs either fixed-step integration or the request's adaptive backward-Euler step-doubling controller. This preparation adapter supports linear tetrahedra and linear triangular surfaces only and does not replace live FreeCAD/Gmsh validation.

### Named surface groups and thermal contact face resolution

`gmsh_msh_surface_regions.py` reads named, linear triangular surface Physical Groups and their node coordinates from ASCII MSH 2.x/4.x. `resolve_contact_surface_pairs` requires an explicit mapping from each physical surface name to a geometry-region identifier and resolves each declared `ThermalContactInterface` by one-to-one vertex matching within that interface's SI length tolerance. It rejects absent groups, ambiguous or unmatched triangles, duplicate element tags and duplicate triangles within a physical group, duplicate group-pairs, unresolved temperature-dependent conductance models, and incomplete surface coverage. Any non-triangular or higher-order element in a named contact surface group is rejected rather than silently omitted. When multiple contact patches exist between the same two geometry regions, `contact_surface_group_map` explicitly selects the two Physical Group names for each interface; no ambiguous automatic selection is attempted. It returns solver-ready contact-face pairs with an explicit mode: perfect-bonded contacts require the same shared node tags and need no separate coupling matrix; finite-resistance contacts require duplicated node tags and a declared conductance; undefined contacts remain explicitly unresolved and are rejected by solver preparation. The `resolve_contact_surface_pairs_from_msh` entry point additionally reads connectivity and volume-region metadata from the same MSH artifact, optionally verifies the analysis-request SHA-256, and proves contact-face ownership against the actual tetrahedral regions. Finite-resistance faces must each be external to exactly one tetrahedron in their respective bodies; perfect-bonded faces must be shared by exactly one tetrahedron from each declared region. The solver requires linear tetrahedra and duplicated-node faces only for finite-resistance contact; conformal shared-node interfaces are handled naturally by the common degrees of freedom. Higher-order surface triangles are explicitly unsupported; this reader does not infer contact from proximity alone or discover interfaces that were not declared.

The transient thermal solver now honors `coordinate_tolerance_m` per contact pair instead of forcing all interfaces to share one global tolerance. The geometric pairing remains an approximation bounded by the user-declared tolerance; it is not a CAD contact proof or a nonconforming mortar coupling.

### Gmsh tetrahedral generation backend

`gmsh_backend.py` adds an optional adapter around the Gmsh Python API. It opens an exported CAD geometry, asks a caller-provided resolver to map the request's named physical regions to actual Gmsh entity tags, requires the resolver's region-name set to exactly match the request, validates dimensions and unique positive entity tags without silently deduplicating, creates named physical groups for all declared regions, including internal-interface surfaces, applies explicit minimum/target element sizes and curvature refinement, generates a 3D tetrahedral mesh, optionally upgrades element order, and writes an MSH artifact. It records node/element counts, element-type counts, Gmsh version, SHA-256 of the written file, physical group IDs and sampled minimum scaled-Jacobian values. A `physical_group_manifest` also persists each request's stable physical-group UUID, semantic role, entity dimension, resolved Gmsh entity tags and generated Gmsh physical tag in the artifact metadata and generation report. It respects an already-running Gmsh session and finalizes only a session it initialized.

This backend deliberately refuses boundary-layer requests and unsupported topology/format choices rather than silently ignoring them. The entity resolver is a required integration seam: the backend does not infer that a stale FreeCAD `FaceN` still identifies the same geometric face after CAD edits. A future FreeCAD bridge must resolve references against the live B-rep and verify geometry revision/checksum before returning Gmsh tags. Gmsh must be installed in the Python environment used by FreeCAD; no bundled Gmsh binary or automatic installation is provided.

Generated quality metrics are diagnostic samples, not a full mesh acceptance certificate. The backend reports status `generated`, never `validated`; engineering validation must add domain-specific criteria and topology checks.


### Live FreeCAD geometry resolver

`freecad_gmsh_resolver.py` implements a strict resolver for live FreeCAD documents. It resolves named objects and `FaceN` subelements to B-rep faces/solids, computes area or volume, center of mass and bounding box, then compares those signatures with imported Gmsh OCC entities. The caller must provide a positive geometric match tolerance. A match is accepted only when exactly one Gmsh entity satisfies the measure, center and bounding-box tolerances; missing and ambiguous matches fail closed. This is intended for STEP round-trip mapping, where original FreeCAD `FaceN` names do not equal Gmsh entity tags.

The current resolver assumes FreeCAD STEP geometry and Gmsh imported coordinates use millimetres. It supports face and single-solid references; edges, multi-solid objects, healing-induced geometric changes and non-mm import conventions are rejected/not supported. Matching by geometric signature is not a persistent topological naming solution: symmetric or duplicate faces may be ambiguous, intentionally. The full integration must compare geometry revisions/checksums and let the user repair mappings rather than guess.


### FreeCAD STEP export bridge

`freecad_mesh_export.py` exports only the unique FreeCAD objects referenced by a mesh-generation request. Before export it validates object existence, non-null/valid B-reps, requested FaceN indices and single-solid requirements. It returns the STEP path, byte count, object names and SHA-256 digest; if the request contains an expected geometry checksum, a mismatch aborts the pipeline. The resulting STEP path is suitable as input to `GmshMeshGenerator`, with `FreeCADGmshEntityResolver` used after import to map physical regions.

The bridge requires the FreeCAD `Part` module at runtime and does not itself invoke Gmsh. A checksum mismatch may leave the exported file for inspection; it must not be used for analysis. STEP export/import can alter topology identifiers, which is why the geometric resolver independently validates the mapped entities.

The current Gmsh adapter applies target/minimum element sizes, curvature refinement, geometry tolerance and element order. The request's growth-rate control is recorded in artifact metadata as unapplied because this backend does not yet translate it to a calibrated Gmsh size field. It must not be interpreted as enforced mesh gradation.


### Explicit local mesh refinement

`MeshSpecification` now supports an optional pair of unit-aware controls: `local_refinement_size` and `local_refinement_distance`. Both must be supplied together; the local size must lie between the global minimum and target sizes, and the transition distance must be positive. The Gmsh backend applies these controls through a `Distance` field on the resolved inlet and outlet surfaces and a `Threshold` background field. This gives a user-controlled refinement zone near injection and vent boundaries while preserving the global target size farther away. The artifact records whether the field was applied and which region roles were selected. Curvature refinement remains a separate Gmsh size source. The global growth-rate parameter remains explicitly unapplied; it is not the same as the distance-field transition and is not silently inferred from it.


### Tetrahedral mesh connectivity validation

`mesh_validation.py` provides a solver-neutral connectivity validator for tetrahedral volume meshes. It counts isolated nodes, duplicate tetrahedra (orientation-independent corner-node sets), degenerate repeated-node elements, boundary faces and non-manifold faces (face incidence greater than two). It also evaluates the minimum Gmsh SICN sample against an explicit threshold. The Gmsh backend extracts the corner connectivity from linear or quadratic tetrahedra (first four corner nodes), calls this validator, stores the detailed report in artifact metadata, and only marks the artifact `validated` when the defined checks pass. The quality metric is named `minimum_gmsh_sicn`; it is not mislabeled as scaled Jacobian.

This validation level is a connectivity and mesher-quality screening, not proof of physical adequacy, mesh convergence, boundary-condition correctness, geometric fidelity, or solver convergence. Quadratic midside-node quality is not independently evaluated by the connectivity validator. A mesh with failing checks remains `generated` and includes the failed checks in its metadata.


### Coordinate-based tetrahedron geometry checks

`mesh_geometry_quality.py` evaluates tetrahedron coordinates rather than relying solely on quality values supplied by the mesher. It computes signed volume (orientation/inversion), absolute volume, edge-length extrema and a documented aspect-ratio measure: longest edge divided by the shortest vertex altitude. The optional `maximum_aspect_ratio` criterion is deliberately unset unless explicitly configured. An optional `minimum_volume` is available at the geometry-validation API; zero detects exact zero-volume cells only. Coordinate and volume units must be consistent. These are tetrahedral geometric checks, not a general-purpose skewness or orthogonal-quality implementation.

## Mesh defect localization

- `mesh_defect_localization.py` maps tetrahedral quality findings to stable mesh element tags, centroids and axis-aligned bounds. It supports linear and quadratic tetrahedral corner geometry, combines explicit SICN/volume/aspect-ratio criteria, and returns a serializable report suitable for a FreeCAD visualization adapter.
- Defect localization is diagnostic only: it does not alter the source mesh or claim to repair it. Coordinates and volume thresholds must use consistent caller-defined units. A later GUI adapter can create selectable highlight objects from the returned element tags and bounds.


- \`mesh_defect_localization.py\`: solver-neutral element-level defect report with stable element tags, reasons, centroids and bounds for tetrahedral meshes.
- \`freecad_mesh_defects.py\`: FreeCAD visualization adapter that creates one selectable diagnostic surface object per defective tetrahedron and retains source links and metric JSON. The source mesh is never modified.
- \`WaxMold_VisualizeMeshDefects\`: GUI command for mesh result objects exposing \`DefectReportJSON\`, \`NodeCoordinatesJSON\`, and \`ElementConnectivityJSON\`. The command creates a review group and highlights each defective cell. This is a visualization adapter; the current Gmsh generation report is not yet automatically materialized into this GUI data-bearing object, and automatic remeshing is not implemented.


- Gmsh generation now returns the element-level defect report plus node-coordinate and element-connectivity maps keyed by Gmsh element tag. The same report is included in MeshArtifact metadata. \`create_mesh_diagnostic_source()\` materializes these outputs in a FreeCAD feature so the existing visualization command can consume real generated-mesh data. This payload can be large; for very large meshes, a later external sidecar storage adapter should replace document-embedded JSON.

### Mesh diagnostics sidecar storage

Gmsh generation writes a deterministic gzip-JSON diagnostics sidecar beside the MSH artifact, using the suffix .diagnostics.json.gz. The sidecar contains the element-level defect report, node coordinates, element connectivity, coordinate unit, mesh ID and source MSH checksum. It is written atomically and has its own SHA-256 checksum. FreeCAD diagnostic source objects store only the sidecar URI, sidecar checksum, mesh checksum and compact artifact metadata; the visualization command verifies both checksums before loading the payload. Large per-element arrays are deliberately excluded from the FCStd document and from the mesh metadata summary. Moving the MSH and sidecar to another machine requires updating the sidecar URI/reference; portable project-relative artifact management remains future work.


### Mesh revision history and rollback

- `mesh_revision.py` provides an append-only JSON manifest for generated/imported/remeshed/repaired mesh artifacts. Each revision records the artifact URI and SHA-256, source geometry references, generator/version, topology, coordinate unit, counts, status and available quality metrics.
- Appending verifies the actual artifact file checksum before recording it. An optional expected-current-revision provides optimistic concurrency protection; manifest read-modify-write operations are serialized with a portable lock file.
- Rollback does not overwrite or delete any mesh. It appends a new revision whose artifact reference and checksum point to the selected historical mesh, while its parent points to the revision being rolled back from. This preserves a complete audit trail.
- Verification detects missing or modified artifacts. The manifest and referenced mesh files must be kept together; moving a project requires relocating artifacts and updating stored URIs. Stale lock files left by an interrupted process may require manual removal after confirming no writer is active.
- This is revision bookkeeping, not an automatic repair/remeshing algorithm. No claim is made that a mesh is improved until a new artifact is generated and independently validated.

- The history comparison API reports raw changes in node/element counts, topology, units, source references and numeric quality fields. It deliberately does not label a result as improved; engineering interpretation requires consistent criteria, mesh strategy and geometry identity.


### Conservative mesh repair planning

`mesh_repair.py` builds face-sharing adjacency for linear and quadratic tetrahedra, groups connected defective elements into zones, optionally expands each zone by a configurable number of neighboring cell rings, and extracts the faces/nodes separating the proposed repair region from unaffected cells. Those interface faces are designated as protected constraints for a future remesher.

The planner classifies candidate operations from reported defect reasons (orientation correction candidate, local remesh candidate, or topology reconstruction candidate). It does not reorder nodes, move coordinates, delete cells, or generate replacement elements. Non-manifold topology in the neighborhood is explicitly blocked for manual review; external boundaries require a CAD-aware geometry-conformance check. A downstream repair backend must preserve interfaces, verify CAD boundary deviation, run complete topology and element-quality validation, and only then register a new artifact revision.


### Mesh repair backend contracts and execution gate

`mesh_repair_contracts.py` defines solver-neutral repair strategies, immutable request/result records, and a backend interface. A request binds repair intent to the exact source mesh SHA-256, source CAD references, planning-only zones, coordinate units, interface-preservation policy, boundary-deviation tolerance, zone-size limit and post-repair validation criteria.

`MeshRepairCoordinator` is the execution gate: it verifies the source checksum before dispatch, checks that the backend did not mutate the source (also when the backend raises), rejects source/output path aliasing, verifies the output artifact checksum, matches request/source identities, and for a validated result requires a passing validation report, measured boundary deviation within the request tolerance, and an exact match of protected interface faces. Backend output marked repaired-but-unvalidated remains explicitly distinct from validated output.

No concrete repair backend is registered yet. The contracts and coordinator are infrastructure only; local element replacement, CAD surface projection, node conformity and actual Gmsh remeshing remain unimplemented. A backend must subclass `MeshRepairBackend` and provide its own tests before it can be used.


### Gmsh local-repair preflight

`mesh_repair_boundary.py` extracts the topological boundary of a selected tetrahedral repair region: faces shared with unaffected elements, external boundary faces, and faces internal to the selected region. It supports linear and quadratic tetrahedral incidence using corner nodes; quadratic midside-node geometry is explicitly not reconstructed.

`gmsh_repair_preflight.py` consumes the compressed, checksummed diagnostics sidecar produced by `gmsh_backend.py`. It verifies the sidecar checksum and source MSH checksum, confirms repair-plan interface faces against the actual element connectivity, rejects overlapping repair zones, and gathers the boundary-node coordinates required by a future local remesher. This is a deterministic preflight artifact only. It does not call Gmsh to generate replacement elements, project nodes to CAD surfaces, or modify the source mesh.


### Oriented repair-region surface

`mesh_repair_surface.py` reconstructs the triangular boundary of a selected region made of linear tetrahedra. It orients each face outward from its owning selected cell, omits faces internal to the selected region, and validates that every boundary edge is incident to exactly two triangles with opposite directed use. It also reports connected surface components, minimum triangle area and enclosed signed volume. Degenerate tetrahedra, non-manifold faces, open/inconsistently oriented shells and non-positive enclosed volume are rejected.

The Gmsh repair preflight now includes this oriented surface manifest per zone. This establishes a closed, consistently oriented *mesh boundary*, not a CAD-conforming replacement surface. Quadratic tetrahedra are explicitly unsupported by this surface reconstruction until midside-node curvature is handled. No remeshing, CAD projection or source mutation occurs in this stage.



### Gmsh discrete repair-surface adapter

`gmsh_discrete_surface.py` adds a narrow adapter from the validated oriented repair-surface manifest to Gmsh's discrete-mesh API. It validates the closed/oriented status, triangle indices, component coverage, finite coordinates, unique positive node tags, and collisions with node/element tags already present in the target model. It then creates one 2D discrete entity, inserts the original node tags and coordinates unchanged, and inserts 3-node triangle elements with explicit element tags. If node or element insertion raises an API error, the adapter attempts to remove the partially inserted elements, nodes and entity before raising a failure; cleanup failures are included in the exception rather than being hidden.

All connected components in the supplied surface are currently placed on one discrete entity; the component manifest is retained in the result. The target Gmsh model must not already contain the source node tags or allocated element tags. This operation creates a discrete mesh entity only: it does not create a parametrized CAD surface, a surface loop or volume, replacement tetrahedra, or a CAD-conformity proof. The adapter has fake-API contract tests; live Gmsh integration and volume reconstruction are not yet verified. `mesh_repair_validation.py` adds an independent post-meshing topology gate: it checks that each protected interface triangle appears exactly once on the replacement-region boundary, rejects protected faces internalized between replacement cells, and can compare all open faces against an explicit allowed-boundary manifest. It also rejects nonmanifold faces and duplicate tetrahedra. Quadratic tetrahedra are currently checked using corner-node topology only; this is not a curved-face geometric conformity check. `MeshRepairCoordinator` now requires an injected independent `connectivity_reader` before it accepts any backend result marked `VALIDATED`. The reader must parse the written output artifact and return its tetrahedral connectivity; backend-supplied connectivity is not accepted as proof. The default reader is `GmshMshConnectivityReader`, a strict ASCII MSH 2.x/4.x parser that extracts node and tetrahedron tags directly from the output file, validates declared counts and node references, and supports 4-node and 10-node tetrahedra. Binary MSH and higher-order tetrahedra beyond 10 nodes are explicitly rejected. Other mesh formats require an explicitly injected format-specific reader. The coordinator applies the independent protected-interface, nonmanifold and duplicate-element checks, and also verifies that `supports()` did not mutate the source artifact. When the request specifies an output URI, the coordinator also requires the backend to write to that exact normalized path; it rejects alternate output paths.
### Gmsh discrete repair-volume boundary association

`gmsh_discrete_volume.py` adds a narrowly scoped adapter that creates a dimension-3 discrete entity referencing an imported discrete surface through Gmsh's boundary list. It currently accepts exactly one connected, closed, outward-oriented shell and verifies that the referenced surface exists and that Gmsh registered the created volume entity. If the postcondition fails, it attempts to remove the partial volume entity.

This is a topological association only. It does not create a parametrized CAD volume, classify or reparametrize the discrete surface, generate tetrahedra, prove geometric conformity to the original CAD, or validate nested cavity shells. Multi-shell regions are explicitly rejected until cavity orientation and shell containment are implemented. Fake-API contract tests cover tag allocation, missing surfaces, duplicate tags, multi-shell rejection and rollback. Live Gmsh behavior remains unverified.


### Discrete-shell tetrahedral volume meshing

`gmsh_discrete_volume_mesher.py` now orchestrates the first end-to-end discrete-shell volume-mesh attempt. It imports the validated triangle shell into an isolated Gmsh model, calls `model.mesh.classifySurfaces()` with explicit angle controls to split the shell into parametrizable patches, calls `model.mesh.createGeometry()` for the classified discrete entities, creates a discrete volume bounded by all resulting surface patches, calls `model.mesh.generate(3)`, and writes an ASCII MSH 4.1 artifact. An explicit coordinate unit and positive minimum/maximum mesh sizes are mandatory; mesh sizes use that same coordinate unit. The result records the unit, size bounds and classification angles for traceability. It rejects unsupported 3D element types and empty tetrahedral output, then independently re-reads the written MSH file, checks the tetrahedron count and node references, and compares the complete tetrahedral boundary-face set against the original repair-shell triangles. The boundary comparison is topological (node-tag exact); it does not measure geometric deviation or face orientation.

The result status is always `generated_unvalidated`. The classification/reparametrization path follows Gmsh’s documented discrete-mesh workflow; complex shells can still fail if Gmsh cannot construct suitable parametrizable patches. This stage does not prove that Gmsh preserved the original shell triangulation, that the generated boundary matches the surrounding mesh, or that tetrahedra are non-inverted and sufficiently well-shaped. It does not merge the replacement cells into the source mesh. Output paths are never overwritten; partial output is removed on failure. Contract tests use a fake Gmsh API and therefore do not establish live Gmsh runtime compatibility. The next gates are live Gmsh execution, boundary-face extraction/comparison, geometric quality validation and only then controlled mesh stitching.

### Gmsh local remesh backend integration

`gmsh_local_remesh_backend.py` connects the planning/preflight contracts to the discrete-shell mesher for exactly one eligible local zone. It requires a verified diagnostics sidecar, explicit mesh-size bounds and coordinate-unit agreement, and rejects blocked zones or regions touching the source external boundary. The backend generates a temporary replacement-region MSH artifact, then invokes `gmsh_native_mesh_stitch.py` to edit an isolated Gmsh model loaded from the original source MSH. The selected tetrahedra are removed from their original volume entity; replacement tetrahedra and fresh interior nodes are inserted into that same entity. The original source file remains unchanged.

### Gmsh-native mesh stitching

`gmsh_native_mesh_stitch.py` uses Gmsh model operations rather than rebuilding the source MSH from a reduced node/element dictionary. It preserves source model entities, lower-dimensional mesh elements and physical group definitions by retaining the loaded model and changing only the selected volume tetrahedra. It verifies selected-cell ownership, one-volume-entity scope, exact repair-shell topology, source/replacement shell node identity and coordinate agreement within an explicit tolerance, protected interface incidence, and unchanged global external tetrahedral boundary. It assigns new global tags to replacement interior nodes and replacement tetrahedra, reclassifies nodes, writes a temporary MSH 4.1 artifact, then reopens that artifact in a second isolated Gmsh model to verify tetrahedron counts and physical-group definitions before atomic publication.

The current implementation deliberately requires linear tetrahedra throughout the loaded volume mesh and a single-volume-entity repair zone. Before publication, replacement tetrahedra are evaluated from actual merged node coordinates: signed volume detects inverted cells, zero-volume checks detect mathematical degeneracy, and a separating-axis test checks positive-volume intersections between replacement cells and retained source cells, and among replacement cells. Sweep-line/AABB pruning limits unnecessary intersection tests. The geometry gate supports explicitly configured minimum-volume and maximum edge/altitude aspect-ratio thresholds; it does not silently assume application-specific acceptance values.

`mesh_surface_deviation.py` adds a bidirectional sampled surface-distance metric. It samples every triangle at its three vertices, three edge midpoints and centroid, and uses a triangle BVH to find nearest points on the opposite surface. The symmetric maximum, directional maxima, means and RMS values are reported. This is a sampled approximation, not a mathematically certified Hausdorff-distance bound. `freecad_surface_tessellation.py` extracts triangle approximations from FreeCAD B-rep shapes using an explicit linear deflection. `make_freecad_cad_surface_provider(document, deflection)` creates a provider for the referenced FreeCAD objects; it currently requires millimetre coordinates. When injected into `GmshLocalRemeshBackend` and paired with `maximum_cad_deviation` metadata, the native stitcher compares the merged mesh's complete external boundary against the CAD tessellation and rejects the output if the sampled deviation exceeds the limit. The report records the requested tessellation deflection, threshold and directional deviation metrics. The FreeCAD tessellation deflection is an approximation setting, not a certified error bound.

This external-surface comparison is distinct from the internal repair-shell conformity check: internal interfaces are not compared to the CAD exterior. Without a configured CAD surface provider, CAD deviation remains explicitly `not_measured`. High-order elements, multi-volume repair zones, repair zones touching the source external boundary, CAD projection of a repair patch, curved-element Jacobian validation and independent solver-level equivalence remain unsupported. Field-data preservation and explicit provider-based transfer contracts are implemented, but solver-specific interpolation and validated physical reconstruction remain unsupported. The result remains `REPAIRED_UNVALIDATED`; geometric screening and topology preservation are not equivalent to engineering validation. Fake-API tests do not establish live Gmsh runtime compatibility; a live FreeCAD/Gmsh smoke test remains mandatory before production use.

### Isolated Gmsh model lifecycle

`gmsh_model_session.py` provides a context manager that creates a uniquely named temporary Gmsh model without clearing models already present in the process. On exit it removes only its own model and restores the previously active model. It initializes/finalizes Gmsh only when it owns that lifecycle, and setup rollback is attempted if model creation fails. Gmsh remains process-global and is not thread-safe; callers must serialize concurrent access. The manager has fake-API lifecycle tests, but no live Gmsh runtime test has yet been performed.



### Independent whole-mesh post-repair audit

`mesh_whole_audit.py` compares the source and merged tetrahedral meshes independently of the remesher report. It checks every linear tetrahedron for signed orientation, volume against the explicitly supplied minimum, and edge-length/minimum-altitude aspect ratio when a threshold is configured. It compares retained element connectivity and common-node coordinates, verifies that the global boundary triangle set is unchanged, and detects duplicate tetrahedra, nonmanifold faces and newly isolated nodes. Pre-existing inverted, degenerate, poor-aspect-ratio, duplicate and nonmanifold findings are reported separately from newly introduced findings; they are not silently attributed to the repair. The native stitcher now runs this audit before writing its temporary output and refuses publication if the repair introduces defects or changes the global boundary. The audit is currently restricted to linear tetrahedra and does not replace curved-element Jacobian analysis, field transfer, or a solver-level verification.


### MSH nodal and elemental field-data preservation

`msh_field_data.py` reads and writes ASCII MSH `$NodeData`, `$ElementData` and `$ElementNodeData` sections. Values on surviving source nodes/elements are copied by their original tags; values for every newly created node and tetrahedron must be supplied by an explicit `field_data_provider` callback. Element-local nodal vectors retain their exact local-node ordering and are checked against actual tetra connectivity. The callback receives source and merged coordinates/connectivity, retained and inserted tag sets, source datasets and coordinate units. Missing, extra, malformed, non-finite or component-count-mismatched values are rejected. The native stitcher refuses to process a source containing field datasets when no provider is supplied, preventing silent loss or fabricated interpolation. WaxMold does not infer a physically valid interpolation/projection algorithm; the provider must respect each field's physical meaning and solver semantics.


### Preservation audit for lower-dimensional mesh entities

The native stitcher now snapshots all point-, curve- and surface-dimensional mesh elements before editing, including their entity association, element type, element tags and node connectivity. It also snapshots exact element membership for point-, curve- and surface-dimensional physical groups using Gmsh's physical-group element query; preserving only physical-group names and entity links is not considered sufficient. Three-dimensional physical groups are entity-based in this workflow: their entity links are checked unchanged, while their tetrahedron tag membership is expected to change when selected cells are replaced on that same volume entity. Both manifests are compared immediately after the in-memory volume replacement and again after writing and reopening the serialized MSH artifact. Any changed lower-dimensional element or physical-group membership aborts publication. The current repair operation is deliberately volume-only: it does not remesh or rewrite line/surface elements. This check is implemented against the Gmsh API and covered by fake-API regression tests; live Gmsh serialization still requires the separate runtime smoke test.


### Time-resolved MSH field dataset identity

`msh_field_data.py` now identifies each NodeData/ElementData dataset by its association section, complete string tags, real tags (including physical time), time-step index, component count and any additional integer identity tags. The entry count is excluded from identity because it changes when the mesh is repaired. The transfer provider must key inserted values by this stable `dataset_key` whenever dataset names repeat; a plain dataset name remains accepted only when that name is unique in the source artifact. Duplicate complete identities are rejected as ambiguous. The merged writer preserves the original time-step index, physical time, component count and additional integer metadata while updating only the entry count. This preserves metadata and requires a separate physically meaningful transfer for every time-resolved dataset; it does not interpolate transient fields or validate solver time integration.


### MSH ElementNodeData preservation

The MSH field-data adapter now parses ASCII `$ElementNodeData` sections. Each entry is represented as an element tag mapped to an ordered tuple of local-node component vectors; component count and local-node count are validated independently. During local tetrahedral repair, source entries must reference elements in the supported source volume connectivity and their local-node count must match that element's actual connectivity. Newly created tetrahedra require explicit per-element ordered nodal vectors from the field-data provider, keyed by the dataset identity. The merged artifact is checked against the actual merged tetra connectivity before serialization. No shape-function interpolation, nodal permutation, extrapolation or physical field reconstruction is inferred by WaxMold. Fields attached to non-volume elements remain outside this volume-only transfer path and are rejected rather than silently discarded.


### Conservative field-integral balance audit

`field_conservation.py` adds an explicit conservation contract for remapping. A `FieldConservationSpec` identifies a source dataset by its stable key and declares the conserved physical quantity, unit, integration method, absolute tolerance and relative tolerance. For `integration_method="element_constant_volume_density"`, the built-in audit independently integrates `ElementData` values over actual linear tetrahedron volumes, converting the mesh coordinate unit to cubic metres; this is suitable only when each stored component is explicitly a piecewise-constant volume density (for example kg/m³ or J/m³). For other integration methods, a solver-aware provider supplies per-element integrated contributions for affected source cells and replacement cells. Both paths require exact element-tag coverage, finite vectors and matching component counts, then compare component-wise totals using `absolute_tolerance + relative_tolerance * max(abs(source), abs(replacement))`. A failed balance aborts publication. The stitch report distinguishes independently computed density integrals from provider-supplied integral evidence.

This audit checks the arithmetic balance of provider-supplied integrals; it does not independently integrate raw nodal or elemental field values, prove that the provider used a valid quadrature rule, or establish conservation of a physical model. Point samples and element averages are not acceptable substitutes for integrated contributions. A field is not described as conservative unless a corresponding specification and integral evidence were supplied and passed. For temperature, pressure, velocity and similar primitive fields, the conserved quantity must be chosen from the governing physics (for example mass, species mass, momentum or energy), not assumed to be the field value itself. Solver-level validation and independent integration remain future work.


### Overlap-volume conservative tetrahedral field remapping

`conservative_tetra_remap.py` now computes the convex intersection volume of two linear tetrahedra by intersecting their face half-spaces, reconstructing the feasible convex polyhedron and integrating its oriented triangular facets. A broad-phase sweep/SAT overlap query prunes disjoint pairs before exact intersection-volume evaluation.

`conservative_remap_element_density` transfers piecewise-constant volume-density datasets stored as MSH `ElementData`. For every new tetrahedron, each old-cell density is weighted by the old/new tetrahedron intersection volume and divided by the new-cell volume. Before transfer, it rejects overlapping source or replacement cells and verifies bidirectional coverage: every selected old tetrahedron must be covered by the replacement mesh and every replacement tetrahedron by the old mesh within explicit volume tolerances. This prevents a global balance from concealing local gaps or double coverage.

`make_conservative_element_density_provider(dataset_keys, ...)` creates a callback compatible with the native stitcher's `field_data_provider` interface. It intentionally supports only explicitly selected `ElementData` datasets; it rejects `NodeData`, `ElementNodeData`, unselected datasets and incomplete coverage instead of guessing an interpolation. The provider emits inserted element values and compact per-dataset coverage reports. Pair it with a `FieldConservationSpec` using `integration_method="element_constant_volume_density"` to run a second, independent mass/energy-density integral check against the merged artifact.

Scope and validation limits: only linear tetrahedra and piecewise-constant cell densities are supported. Curved/high-order cells, nodal fields, element-local nodal fields, discontinuous interface reconstruction, conservative projection of vector/tensor fields, and solver-specific state variables require separate transfer operators. The intersection routine uses floating-point plane geometry and explicit tolerances; its results are numerical geometry, not an exact-arithmetic proof. The provider's region-coverage report plus independent integral audit is strong numerical screening, but does not by itself establish solver convergence or engineering validity. Live Gmsh/FreeCAD runtime validation remains outstanding.


### Piecewise-linear interpolation of continuous nodal fields

`linear_nodal_remap.py` adds `interpolate_nodal_dataset` and `make_linear_nodal_field_provider` for MSH `NodeData`. The operator locates each newly inserted mesh node in the original linear tetrahedral mesh, computes barycentric coordinates, and evaluates the source tetrahedron's affine finite-element field. The component vector is treated generically, so scalar, vector and flattened tensor components can be interpolated without assuming a physical tensor layout.

Every inserted node must lie inside the source field coverage. When a point belongs to multiple source tetrahedra (for example, on an old inter-element face), all candidate interpolated values must agree within the explicit value tolerance. Otherwise the transfer is rejected as discontinuous or ambiguous. Degenerate cells, incomplete nodal data, invalid coordinates and high-order tetrahedra are rejected.

This operator is deliberately classified as `piecewise_linear_nodal_interpolation_not_conservative`. It preserves the source P1 field at new node locations but does not guarantee conservation of an integral, flux, momentum, energy or any solver-specific invariant. For a conservative nodal projection, a separate weak-form/L2 projection with appropriate mass matrices and boundary/interface conditions is required. `ElementNodeData` discontinuous fields are also not handled by this operator.

`make_linear_nodal_field_provider(dataset_keys, ...)` plugs into the native Gmsh stitch field-data callback for artifacts containing only the explicitly selected NodeData datasets. Mixed NodeData/ElementData/ElementNodeData artifacts require a composite provider that defines a transfer operator for every association; this factory refuses mixed inputs rather than silently dropping data. The stitch report stores the interpolation evidence separately from overlap-volume conservative remap reports and integral-balance audits.


### Composite transfer for mixed MSH field associations

`composite_field_provider.py` composes the existing field-transfer operators for a single MSH artifact containing multiple association types. The caller must enumerate every source dataset by its stable `dataset_key` and assign exactly one transfer operator:

- `NodeData`: the built-in piecewise-linear tetrahedral interpolation (`linear_nodal_remap.py`). This is interpolation, not a conservative projection.
- `ElementData`: the built-in overlap-volume conservative remapper only for piecewise-constant volume-density datasets (`conservative_tetra_remap.py`). The caller is responsible for selecting fields whose physical meaning and units satisfy that model.
- `ElementNodeData`: a dataset-specific solver-aware callback supplied by the caller. It must return ordered local-node vectors for every inserted tetrahedron; no generic shape-function or discontinuous-field transfer is inferred.

The composite provider rejects duplicate operator assignment, mismatched association types, missing source datasets, unconfigured datasets and incomplete ElementNodeData element coverage. It returns the existing nodal interpolation and conservative remap evidence manifests, so the native stitcher can independently validate report identity and inserted-entity counts before writing field sections. This removes the previous all-or-nothing limitation for mixed association artifacts without pretending that one generic algorithm is valid for every field.

Scope remains linear tetrahedra only. Mixed-field support is composition of explicitly different operators, not a unified conservative multi-physics projection. ElementNodeData transfer remains solver-specific and must preserve local-node ordering and component semantics.

### Consistent L2 projection for continuous nodal fields

`nodal_l2_projection.py` adds a consistent P1-to-P1 L2 projection for `NodeData`. It assembles the target tetrahedral consistent mass matrix and the right-hand side for the source piecewise-linear field, then solves the free target-node system with Jacobi-preconditioned conjugate gradients. Retained/patch-boundary nodes are Dirichlet-constrained to the source interpolant. Multiple components are projected independently.

The original single-source-cell containment restriction has been superseded by the intersection-based method below. Current implementation decomposes convex source/target tetrahedron intersections and integrates each subdomain. Source interface values must be continuous within the declared value tolerance. Linear tetrahedra only.

`make_nodal_l2_projection_provider` exposes the operator to native stitching. The composite provider can select either P1 point interpolation or consistent L2 projection per NodeData dataset, never both. Native stitch validates and records the L2 evidence manifest. This is a true consistent-mass L2 projection under the stated geometric containment restriction; it is not a general overlap-domain projection for arbitrary source/target partitions, and it does not establish conservation of every vector/tensor physical invariant.

### Multi-cell consistent L2 projection using tetrahedron intersections

`tetrahedron_intersection.py` now exposes a convex-intersection decomposition: the half-space intersection of two linear tetrahedra is reconstructed from plane triples, its convex boundary facets are ordered, and the polyhedron is split into centroid-fan tetrahedra. Returned pieces are transformed back to the original coordinate frame. The method uses floating-point plane predicates and explicit tolerances; it is not an exact-predicate geometry kernel.

`nodal_l2_projection.py` integrates the target P1 basis times the source P1 field over every source/target intersection piece. The four-point symmetric tetrahedron rule exactly integrates this quadratic integrand on each linear sub-tetrahedron. The target consistent mass matrix is assembled over full target cells, with retained/interface nodes constrained to source values. Source and target repair-region coverage are checked in both directions before solving. Target cells may now cross multiple source-cell interfaces.

The L2 provider receives only affected source elements and replacement elements in the repair region. Linear tetrahedra only; quadratic tetrahedra remain explicitly unsupported. The overlap construction is floating-point and must be treated as numerically audited, not mathematically exact under arbitrary degeneracy or near-coplanarity. Live Gmsh/FreeCAD integration and independent benchmark comparison remain required before engineering validation.

#### Intersection-volume audit and mesh-overlap guards

Before L2 assembly, the source repair region and replacement region are each checked for positive-volume self-overlap using the sweep-line/AABB broad phase and tetrahedral SAT narrow phase. Shared faces/edges are permitted; positive-volume overlap is rejected.

For every positive source/target tetrahedron intersection, the volume of the centroid-fan decomposition is compared with the separate scalar intersection-volume implementation. The scalar check is evaluated after translating both tetrahedra to a local origin to reduce cancellation for models far from global origin. Relative and absolute tolerances are explicit inputs (`intersection_volume_relative_tolerance`, `intersection_volume_absolute_tolerance`); failed checks abort projection. The report records maximum relative discrepancy and number of intersection pairs. This is a numerical cross-check between two implementations, not a formal exact-geometry proof.

#### A posteriori L2 transfer-quality diagnostics

`NodalL2ProjectionReport` now includes a component-wise relative L2 discrepancy between the transferred target P1 field and the original source P1 field, integrated over the source/target tetrahedron intersection partition. The squared difference and source norm are quadratic on each linear intersection tetrahedron, so the existing symmetric four-point degree-two rule integrates these terms exactly for the represented piecewise-linear fields. This is a transfer discrepancy estimate, not an estimate of the unknown continuum/solver discretization error.

The report also records the maximum nodal difference at target mesh nodes, component-wise source and target nodal extrema, and the number of target nodes outside the global source nodal range. Range overshoot is reported as a warning and is never clamped automatically. Global-range screening does not replace a local maximum-principle or physics-specific admissibility test.

Retained repair-boundary nodes are checked against the source nodal value whenever the same node tag exists in the source field. A discrepancy above the declared value tolerance rejects the projection. The report stores the maximum constrained-boundary discrepancy. This verifies continuity of the transferred trace at the retained nodes; it does not certify flux continuity, traction balance, or other solver-specific interface conditions.

All diagnostics are recorded per dataset through the existing `nodal_l2_projection_reports` manifest. The result remains a numerical transfer-quality report; tolerances and acceptable error levels must be chosen for the field's physical meaning and downstream solver.

### Traceable thermal enthalpy and phase-change properties

`thermal_enthalpy.py` provides a reusable material thermal-property model for wax, alloy and ceramic process work. It stores sourced temperature/specific-heat points with units, data status and optional uncertainty; duplicate coordinates and nonpositive values are rejected. Specific heat is linearly interpolated only inside the measured/supplied temperature range, and sensible enthalpy is integrated exactly for each piecewise-linear segment.

An optional phase-change interval stores explicit solidus, liquidus and latent heat with provenance. The current apparent-heat-capacity formulation distributes latent heat linearly over that interval. Enthalpy is referenced to an explicitly selected temperature, and a bounded bisection inverse maps specific enthalpy back to temperature. Serialization is schema-versioned and a provenance summary reports sources/statuses.

This is a property/constitutive-data foundation, not a transient heat solver. The linear phase-fraction approximation is not a substitute for measured DSC phase fraction, multi-component equilibrium, eutectic reactions, mushy-zone permeability, or alloy-specific thermodynamics. No wax, alloy or ceramic defaults are bundled. Extrapolation is disabled; callers must supply data spanning every simulated temperature. Numerical verification and physical calibration are still required.

### Transient thermal analysis input contract

`thermal_analysis_contract.py` defines a versioned, solver-neutral request for transient heat-transfer studies. A request binds a checksummed mesh artifact and coordinate unit to a primary material identity, enthalpy-model and conductivity-model references, positive density, region-specific initial temperatures, typed thermal boundary conditions, and explicit time controls. Optional `ThermalMaterialRegion` records provide explicit per-geometry-region overrides for material identity, enthalpy model, conductivity model and density. Optional `ThermalContactInterface` records explicitly distinguish three thermal states: `perfect_bonded`, `finite_resistance`, and `undefined`. A perfect-bonded interface requires a conformal shared-node triangular face owned by exactly one tetrahedron from each declared region; no separate contact matrix is assembled because shared degrees of freedom already enforce temperature continuity and heat transfer. A finite-resistance interface requires duplicated node tags, coincident face geometry, and exactly one constant conductance or temperature-dependent contact-model ID; the solver assembles its conservative interface coupling matrix. An undefined interface may be persisted during model construction, but the thermal preparation adapter refuses to solve until the user explicitly classifies it as perfect-bonded or finite-resistance. Geometry regions may participate in multiple differently named contacts, such as a ceramic body contacting both a wax pattern and a core; each contact patch may persist its exact `side_a_surface_group` and `side_b_surface_group` names in the request, or use an explicit adapter mapping. Both names must be supplied together. The mesh adapter checks each selected surface against actual tetrahedral face ownership and declared region identity; it never infers contact physics from proximity alone. Region identifiers must be unique; the contract does not infer material assignments from CAD colors, object names or mesh tags. The downstream mesh adapter must resolve every declared geometry region to exact tetrahedron element tags and prove complete, non-overlapping material coverage before invoking the elementwise solver. `thermal_material_assignment.py` provides this explicit resolution step: the caller supplies the complete element-tag-to-geometry-region map and model registries keyed by the request's model IDs. The resolver rejects missing/extra tetrahedron mappings, stale region overrides and missing/incompatible model interfaces, then emits the exact elementwise material dictionary accepted by `TransientThermalSolver`. Unoverridden regions use the request's primary material. This is a deterministic mapping contract, not an automatic FreeCAD geometric classifier; producing trustworthy element-region tags remains the responsibility of the mesh/geometry adapter. Boundary and initial-region identifiers are unique; mesh checksums, units, dimensions, time-step bounds and adaptive-step requirements are validated before a solver adapter can accept the request.

The contract deliberately distinguishes an input declaration from a solved result (`inputs_declared_not_solved`). It does not implement a heat equation solver, infer geometry-to-mesh region mappings, generate material properties, or certify boundary-condition coverage. A solver adapter must verify that referenced regions exist in the actual mesh, that initial conditions cover the intended computational domain, and that all physical property ranges cover the simulated temperatures. Solver convergence, energy balance, time-step sensitivity and experimental validation remain separate result-evidence requirements.

### Temperature-dependent thermal conductivity

`thermal_conductivity.py` adds a provenance-bearing isotropic scalar conductivity curve. Each temperature point stores a positive conductivity quantity, source, data status and optional uncertainty. The model rejects duplicate temperature coordinates, invalid dimensions, nonpositive conductivity and extrapolation; values are linearly interpolated only within the supplied range. Schema-versioned JSON serialization and a provenance summary support material-library integration.

This model is not a conductivity tensor and does not represent anisotropy, contact resistance, porosity, phase-fraction dependence or evolving microstructure. A transient solver must explicitly choose and document how conductivity is evaluated during nonlinear iterations and must ensure the supplied temperature range covers the full solution.

Adaptive output snapshots are interpolated piecewise along the accepted two-half-step trajectory. If a requested output time coincides with the computed midpoint, the actual first-half solution is emitted rather than interpolating across the entire macro-step. This preserves the time-local trajectory used by the step-doubling estimator; arbitrary output times remain explicitly marked as interpolated.

Adaptive integration is available through `ThermalTimeControl.adaptive`. If the absolute tolerance is omitted, the solver uses 0.001 K; when supplied it must be expressed in K so an absolute Celsius offset cannot be mistaken for a temperature difference. Relative tolerance is dimensionless and bounded to [0, 1]. The error controller uses the maximum normalized nodal temperature difference, not an RMS average, so a localized node error cannot be hidden by many well-behaved nodes. The rejection limit applies to consecutive rejected trials; the maximum-step limit counts all trial attempts. Each trial compares one full backward-Euler step with two half steps, accepts the two-half-step state when the scaled temperature error is within tolerance, and changes the next step using a bounded safety-factor controller. Failed nonlinear/linear trials and excessive estimated error are rejected without advancing the accepted state. Minimum/maximum step bounds, absolute/relative temperature tolerances, safety factor, growth/shrink limits, rejection limit and total-attempt limit are explicit request controls. Requested output times are linearly interpolated between accepted adaptive states and marked as interpolated in snapshot records. This estimator controls temporal truncation error only; it is not a spatial error estimator or a proof of physical accuracy.

### Implicit transient tetrahedral heat-conduction solver

`transient_thermal_solver.py` implements a first solver path for homogeneous or elementwise multi-material isotropic domains on 4-node tetrahedral meshes. In multi-material mode, every tetrahedron must map to an explicit density, enthalpy model and conductivity model; material assignment is not inferred from CAD labels. It converts mesh coordinates to SI, computes tetrahedral volumes and linear shape-function gradients, assembles elementwise conduction stiffness, and uses element-contribution lumped nodal thermal capacity with backward-Euler time integration. Temperature-dependent enthalpy and conductivity are linearized by Picard iterations; each linear system is solved using Jacobi-preconditioned conjugate gradients.

Boundary faces are supplied explicitly by node-tag triples. Adiabatic, fixed-temperature, inward-positive heat-flux, convection and surface-to-surroundings radiation conditions are supported. Radiation uses a Newton-tangent linearization of the Stefan–Boltzmann law at the current mean face temperature and is included in the discrete energy audit. Emissivity and surroundings temperature must be explicitly supplied; view factors, spectral dependence, participating media and enclosure radiosity are not modeled. Heat-flux and convection terms are assembled as powers in the backward-Euler system (not multiplied by the time step a second time); the heat-flux verification case checks the expected integrated energy input. Internal-face boundary assignments, duplicate tetrahedra, non-manifold faces, degenerate cells, isolated nodes, missing initial nodal temperatures and invalid dimensions are rejected. External faces omitted from the boundary map are treated as natural zero-flux (adiabatic) boundaries and counted in the result, so incomplete boundary tagging is visible rather than silently hidden. Optional output intervals control snapshot cadence independently of the integration step. The result includes nodal temperature snapshots, nonlinear/linear iteration counts, stored enthalpy and a discrete backward-Euler energy audit. The audit reconstructs the free-equation residual and estimates the heat exchanged through fixed-temperature nodes from the eliminated Dirichlet reactions; it separately reports heat-flux, convection, radiation and fixed-temperature energy contributions. For finite thermal contact resistance, the solver also accepts explicit pairs of duplicated triangular interface faces. Each pair must have distinct node tags but coincident vertex coordinates within a declared SI tolerance, each face must be an external face of its own body, and both faces must be excluded from external boundary-condition assignments. A positive contact conductance with units W/(m²·K) adds the consistent triangular interface coupling matrix to the global system. Conductance may be constant or supplied by `ThermalContactConductanceModel`, a provenance-aware piecewise-linear (h_c(T)) dataset. Temperature-dependent models require at least two unique temperature points, positive conductance values, source/status metadata and do not extrapolate outside their declared temperature range. The model has versioned JSON serialization and preserves each point's source, data status and optional uncertainty. During each Picard iteration the conductance is evaluated at the mean temperature of the paired interface vertices, so it participates in the nonlinear iteration; model identity and provenance summary are included in solver output. This remains an engineering approximation for interface temperature and requires calibration against measured contact data. This supports conforming coincident faces with duplicated nodes only; nonmatching meshes, mortar coupling, gaps, radiation across gaps and pressure-dependent contact laws are not implemented. Interface coupling is internal and conservative; an insulated two-body verification checks total enthalpy conservation and conductance-dependent heat transfer. Automated tests cover uniform-state preservation, heat transfer across a material interface, and global enthalpy conservation in an insulated heterogeneous two-material mesh. The solver API accepts an explicit element-tag-to-material map. `gmsh_msh_regions.py` now reads tetrahedron ownership from MSH 2.x physical/geometrical tags and MSH 4.x volume entities/physical groups, retaining exact element tags, entity tags and named physical groups. `resolve_element_geometry_regions_from_msh` translates those names through a user-approved physical-name-to-thermal-region mapping, then `resolve_element_material_assignments` resolves the actual material property models. The convenience entry point `resolve_element_material_assignments_from_msh` performs this complete artifact-to-element-material resolution in one call while retaining the explicit approved name map and injectable reader for testing. It cross-checks the tetrahedron tag set against the independent connectivity reader before returning assignments, so missing or inconsistent region metadata cannot silently alter material coverage. Missing, unnamed, unmapped or ambiguous region ownership is rejected. This is a deterministic metadata bridge; the FreeCAD GUI does not yet create or approve the physical-name mapping automatically, and a live FreeCAD/Gmsh end-to-end run is still required. This is a discrete algebraic balance check, not an independent physical validation.

Scope and validation limits: linear tetrahedra only; isotropic scalar conductivity per element; lumped capacity; perfect-contact conforming material interfaces by default, plus explicit finite-resistance paired duplicated-node interfaces; no nonconforming contact meshes, temperature-dependent density, anisotropic properties, phase kinetics, fluid coupling, or automatic geometry/material-region mapping. Adaptive time stepping is implemented separately through full-step/two-half-step error estimation; spatial mesh adaptation remains a separate workflow. Radiation uses a surface-mean Newton tangent and does not model view factors or participating media. Fixed-temperature energy is estimated from Dirichlet reactions; the global balance remains a discrete diagnostic rather than an independently validated conservation certificate. The solver is labelled `computed_unvalidated`; analytical convergence studies, mesh/time-step refinement, independent benchmark comparison and experimental validation are required before engineering prediction.

### Thermal spatial and temporal refinement assessment

thermal_convergence.py evaluates a scalar quantity of interest from three independently completed runs (coarse, medium, fine) with a declared constant refinement ratio. Spatial mesh refinement and temporal-step refinement are assessed separately; the utility rejects oscillatory/non-monotonic sequences and computes observed order, Richardson extrapolation, and an absolute/relative Grid Convergence Index when the sequence is monotonic. It records an explicit numerical-screening evidence label. The caller remains responsible for generating genuinely refined meshes or time steps, holding all other inputs fixed, selecting a physically meaningful quantity of interest, and establishing that the asymptotic range has been reached. Three values cannot prove asymptotic behavior, and this calculation does not establish material-model validity, mesh quality, solver correctness, or experimental agreement. Do not combine spatial and temporal refinement into one sequence.

### Residual-based thermal spatial error screening

thermal_spatial_error.py computes elementwise indicators from normal conductive-flux jumps across interior faces of linear tetrahedra with piecewise-constant isotropic conductivity. Optional boundary screening treats every external face as adiabatic; it must be disabled if prescribed heat flux, convection, radiation, or other nonzero boundary exchange is present because those exact boundary residuals are not yet assembled here. A deterministic Dörfler-style marking pass selects elements contributing a requested fraction of the summed squared indicator. The output is a screening estimate, not a certified upper bound: volumetric source residuals, nonlinear constitutive residuals, convection/radiation/Neumann residuals, goal-oriented dual weighting, and anisotropic or higher-order elements are not included. The module does not mutate meshes or invoke Gmsh. Marked elements can be passed to a separate, explicitly validated remeshing workflow; the repaired mesh must then be re-solved and compared using the spatial/temporal refinement assessment. Adaptive time stepping and spatial error screening are separate controls. The solver's earlier broad limitation statement that adaptive time stepping is absent is superseded by the step-doubling implementation described above.


### Bounded thermal spatial-adaptation orchestration

`thermal_mesh_adaptation.py` coordinates a bounded sequence of thermal solves, spatial error estimates, mesh refinement callbacks, independent mesh validation callbacks, and re-solves. Each iteration records the stable mesh fingerprint, solver status, quantity of interest, relative quantity change, estimator magnitude, and marked element tags. The controller stops when the declared estimator target is met, when both the quantity-of-interest change and estimator-reduction condition are satisfied, when no elements are marked, or when the refinement limit is reached.

The remesher and validator are injected dependencies. The controller checks that refinement did not mutate the source mesh, that a distinct mesh fingerprint was produced, and that the independent validator explicitly passed before another solve is allowed. This is orchestration infrastructure, not a built-in Gmsh refinement algorithm: callers must supply a concrete remesh adapter that preserves CAD boundaries, material interfaces, physical groups, field data and boundary conditions, and a validator that checks the resulting artifact. The solver remains `computed_unvalidated`; neither adaptation convergence nor quantity-of-interest stability proves physical validity. The current Gmsh local-remesh backend is not yet automatically wired into this controller.


The spatial estimator also exposes `estimate_thermal_spatial_error_from_solver`, which consumes a completed `TransientThermalSolver` result and evaluates each element's conductivity model at the arithmetic mean of that element's final nodal temperatures. It fails if the conductivity model cannot supply data at that temperature; no extrapolation is introduced. This adapter estimates the final-time spatial flux-jump indicator only, not a space-time error. Adiabatic boundary residual screening is opt-in and is rejected when non-adiabatic or explicit contact interfaces are present, avoiding the false assumption that convection, radiation, fixed-temperature or contact faces are insulated.


### One-dimensional wax feed-network pressure-flow screening

`feed_network_flow.py` adds a steady hydraulic-network solver over the existing sprue/runner/gate graph. Fixed-pressure boundary nodes are supplied explicitly; internal junction pressures are obtained from the linear nodal conductance system and segment flow follows the pressure difference. Circular constant-section ducts use the exact fully-developed laminar Hagen–Poiseuille resistance. Non-circular and tapered segments use a hydraulic-diameter approximation with segment-wise geometric integration. The solver evaluates the traceable Newtonian wax viscosity curve at the declared uniform temperature for each segment and refuses rheology extrapolation.

The result includes signed segment flow, nodal pressure, mean velocity, Reynolds number and junction/boundary mass-balance residual. A segment with Reynolds number at or above 2000 is flagged as outside the model's laminar validity; the numerical result is not promoted as valid laminar flow. Apparent-viscosity/shear-rate surfaces are now coupled through a damped fixed-point iteration: segment mean velocity supplies an approximate pipe-wall shear rate, the bounded rheology surface updates apparent viscosity, and the pressure network is re-solved until the declared relative viscosity tolerance is met. The coupling refuses out-of-domain temperature/shear queries and fails closed when the iteration limit is reached. The shear-rate relation is an engineering approximation (especially for non-circular ducts), not a generalized non-Newtonian constitutive solution.

This is a one-dimensional steady screening model only. It omits moving fronts, transient filling, air displacement, free-surface effects, compressibility, thermal coupling/solidification, bends and junction losses, entrance/exit losses, contraction/expansion losses, 3-D gate effects and non-Newtonian shear dependence. It must not be used as a validated injection-pressure or fill-time prediction.


### Steady wax feed-network enthalpy transport

`feed_network_thermal.py` adds a steady one-dimensional thermal transport layer on top of a solved `FeedNetworkFlowResult`. It orients segments from the signed hydraulic flow, rejects zero-flow edges and directed cycles, and requires an inlet temperature at every directed source. At junctions, incoming streams are mixed by mass-weighted specific enthalpy, preserving the supplied latent-heat contribution. Along each segment, a plug-flow energy equation is integrated in specific enthalpy with adaptive RK4 step-doubling and explicit absolute/relative error tolerances. The supplied wall temperature and heat-transfer coefficient are held constant per segment; the wax temperature is recovered through the bounded `ThermalEnthalpyModel`, including its declared phase-change interval.

The report includes node and segment temperatures/enthalpies, segment mass flow, heat transfer, axial integration steps and a global steady enthalpy-rate balance. It refuses incomplete maps, invalid properties, unbalanced junction mass flow, out-of-range enthalpy inversion, and nonconvergent integration. No wax material constants or wall coefficients are provided by default.

This is a filled-network steady plug-flow screening model, not transient mold filling. It does not model an advancing free surface, air displacement, conjugate mold conduction, spatial wall-temperature variation, thermal dispersion, pressure/temperature feedback, viscosity feedback, solid-fraction-dependent blockage, crystallization kinetics or 3-D CFD. A segment cooling below the declared solidus is flagged, but the flow solver does not close or obstruct that segment. Results must therefore not be interpreted as validated fill-time or freeze-off predictions.


### Coupled steady wax feed thermo-hydraulics

`feed_network_coupled.py` coordinates the pressure-flow solver and the enthalpy-transport solver in an outer fixed-point loop. Each iteration evaluates rheology at a lumped segment temperature defined by the temperature corresponding to the arithmetic mean of segment inlet/outlet enthalpy, solves the hydraulic network, transports enthalpy through the fully filled network, and relaxes the segment effective temperatures. Convergence requires both the maximum segment-temperature change and maximum relative segment-flow change to meet explicit tolerances. Iteration-limit exhaustion, a segment leaving the laminar validity range, or a thermal/hydraulic subsolver failure is a hard failure; no last-iteration value is silently promoted as converged.

The returned result preserves both subsolver reports, effective segment temperatures, iteration history and convergence metrics. It also embeds a reproducible input provenance snapshot: feed-network revision and geometry, complete rheology and enthalpy model records, density, pressure/temperature/heat-transfer boundary data and solver controls. The lumped enthalpy-midpoint temperature is an explicit approximation for viscosity evaluation; it is not an exact integral of temperature-dependent or shear-dependent viscosity along the segment. The model remains steady, fully filled and one-dimensional. It does not model transient injection, moving fronts, air entrapment, mold conduction, freeze-off blockage, crystallization kinetics or 3-D flow. The coupled result is engineering screening, not a validated prediction.


### Transient vented-front filling of the wax feed network

`feed_network_filling.py` adds a quasi-steady 1-D free-surface advancement model for a directed acyclic sprue/runner/gate network. The caller supplies inlet pressure, a uniform vent pressure, per-segment temperature, density and a measured Newtonian temperature-viscosity curve. At each front-advance step, the solver assembles a resistance network from already-filled segments and partially filled segments. The resistance of a partial segment is scaled by its filled-length fraction; a small configurable minimum front fraction regularizes the zero-length liquid-column singularity at startup. The pressure system is solved for wetted junctions, and branch flows are split by the instantaneous network resistance. For an apparent-viscosity surface, the solver estimates segment shear rate as `8 v / D_h`, updates viscosity with a damped logarithmic fixed-point iteration, and re-solves the coupled pressure network until the declared relative viscosity tolerance is met. Extrapolation outside the supplied temperature/shear domain and rheology nonconvergence are rejected. The shear-rate estimate is a hydraulic approximation, not a full generalized-Newtonian constitutive/velocity-profile solution.

The time step is event-aware: it is limited by a maximum interval, a maximum fill-fraction increment and the predicted arrival of the earliest front at its segment end. The solver also evaluates Reynolds number in every wetted segment at every step and fails closed when the laminar threshold is exceeded. The result carries the full network, rheology, density, segment-temperature, pressure-boundary and numerical-control provenance, plus per-step Reynolds diagnostics. A step shorter than the configured minimum is permitted only when it is required to land exactly on a front-arrival event. When a segment reaches its vent, that node remains fixed at vent pressure; continued flow through that completed branch is counted as vent discharge rather than additional filled volume. The solver checks instantaneous source/front/vent continuity and cumulative inlet-volume = filled-volume + vented-volume conservation.

The air-path check excludes the liquid-filled portion of the currently advancing segment and searches only the remaining dry network for a declared vent. If a front has no dry gas path, the calculation refuses to continue. By default, gas pressure is idealized as the common vent pressure. Optionally, callers can supply explicit per-feed-segment `VentPath` ducts and gas properties; the solver then couples finite compressible gas back-pressure to each front by iteration. Each front's vent network is treated independently; shared manifolds are handled by the separate shared-gas-network mode. Sealed trapped-gas compartments can now optionally be tracked and pressure-coupled using the isothermal ideal-gas law, as described below. Directed cycles, unequal outlet pressures, reverse flow, unfilled unreachable branches and non-laminar regimes remain unsupported.

This remains feed-network-only screening. It does not solve mold-cavity geometry unless represented as explicit network segments; even with finite per-front vent ducts it does not solve shared air compression/entrapment, gas dissolution, 3-D velocity profiles, inertial transients, temperature evolution, wax solidification/blockage, mold heat transfer or moving interfaces on a tetrahedral mesh. Tapered and non-circular sections use hydraulic-diameter approximations. The result is not a validated fill-time prediction. The minimum-front regularization and front-resistance scaling require sensitivity studies before engineering use.


### Versioned transient feed-filling analysis request

`feed_filling_request.py` adds a persistent, schema-versioned request contract for the transient feed-network solver. It binds the exact feed-network ID/revision and rheology-model ID/revision, wax material ID, density, per-segment temperature map, inlet/vent pressure maps and typed time-step/fill-front controls. The request rejects stale geometry or rheology revisions, mismatched segment coverage, invalid pressure/temperature dimensions and apparent-viscosity rheology outside its declared temperature/shear data bounds. JSON round trips preserve all unit-bearing inputs and numerical controls. Executing a request resolves the supplied in-memory network and rheology model against those exact revision links before calling the filling solver. The request is a solver-ready domain contract; it is not yet a FreeCAD GUI workflow or a complete material/process-library resolver.


### Compressible laminar gas vent-path screening

`gas_venting.py` provides an independently testable vent-path pressure solver. A path is an explicit series of circular ducts; multiple paths are parallel and discharge to one declared absolute outlet pressure. The steady isothermal ideal-gas Poiseuille relation is integrated in pressure-squared form. For each circular duct, the diameter-form resistance factor is `K = 256 μ L / (π D⁴)` and `p_in² - p_out² = K Q_in p_in`; the coefficient is independently regression-tested against the incompressible Hagen–Poiseuille limit at low pressure drop. The solver finds the common vent-inlet absolute pressure for a required gas volumetric flow referenced at that pressure, then reports the parallel-path flow split, unnormalized flow-balance residual and per-duct Reynolds numbers. The solver rejects a path when any duct reaches Reynolds number 2000 or higher, rather than silently extrapolating the laminar law into a non-laminar regime. Duct resistance is additive in series; parallel paths reduce to an exact equivalent resistance and a closed-form common inlet pressure.

Gas dynamic viscosity, absolute temperature, specific gas constant and outlet absolute pressure are mandatory caller inputs; the code deliberately does not ship assumed air properties. The temperature and gas constant are retained in provenance and define the ideal-gas interpretation, although temperature cancels from the pressure/volumetric-flow relation when flow is referenced at the inlet state.

The primitive is now optionally coupled to each moving wax front by `simulate_feed_network_filling(vent_paths_by_front=..., gas_dynamic_viscosity=..., gas_temperature=..., gas_specific_gas_constant=..., gas_outlet_absolute_pressure=...)`. Every feed segment must have an explicit one-or-more-path mapping; each path is its own series/parallel duct network and currently discharges independently to the same declared absolute outlet pressure. At each fill step, the wax pressure network and each front's gas vent pressure are iterated to a pressure tolerance with a positivity-preserving relaxation step. The absolute gas outlet pressure is kept separate from the liquid network pressure reference: the calculated gas pressure rise is added to the supplied vent pressure level, so gauge-pressure feed inputs can be used without treating zero gauge pressure as zero absolute pressure. The result records front pressure boundaries (on the same pressure reference as the liquid-network vent inputs), per-front/per-path gas flow splits, coupling iterations and complete gas-path/property provenance. This does not yet identify shared cavity gas volumes or shared vent manifolds, calculate trapped-gas volume evolution, or include porous ceramic, vent inserts, bends, entrances, exits, junction losses, leakage, fouling, inertia, non-isothermal gas, or non-ideal gas behaviour. The laminar fully-developed circular-duct assumption must be checked against actual vent geometry and operating conditions before engineering use. It is not a substitute for measured vent conductance or a validated compressible-flow model.


### Shared-manifold gas vent network and multi-front coupling

`gas_vent_network.py` generalizes the per-front vent-path primitive to a connected graph of circular ducts. Multiple moving fronts inject gas into declared source nodes; one or more outlet nodes share a fixed absolute pressure. Each duct uses the isothermal ideal-gas laminar pressure-squared relation, with mass-flow resistance (R_m=256\mu L R_s T/(\pi D^4)). The network solve uses pressure-squared nodal conductances and iterates source mass flow (\dot m_i=p_i Q_i/(R_s T)) against the resulting absolute node pressures. It reports node pressures, signed duct mass flows, per-duct Reynolds numbers, outlet mass/volume flow and independent node/outlet mass-balance residuals. Non-laminar ducts are rejected.

The transient wax filling solver accepts either (a) independent `vent_paths_by_front` maps or (b) one `shared_gas_vent_network` plus an exact `front_gas_node_by_segment` map. The two modes are mutually exclusive. In shared mode, fronts assigned to the same gas node contribute their displacement flows to that node; manifold pressure therefore couples multiple fronts. The shared gas pressure is iterated with the wax pressure network, with a stricter inner gas tolerance and independent final mass-balance verification. The versioned `FeedNetworkFillingRequest` can serialize and restore the shared gas graph and front-to-node mapping.

This is still a reduced network model. Gas nodes are user-defined compartments; the solver does not infer the cavity topology from CAD, merge gas pockets as fronts meet, split pockets as passages close, model trapped-air compression in isolated cavities, or represent porous vents, shared vent outlets at different pressures, vent inserts, leakage, heat transfer or 3-D compressible CFD. Gas properties are constant and supplied by the caller. Each gas node must remain connected to a declared outlet; loss of that path is not dynamically modelled.


### Residual gas-compartment topology during wax-front advancement

`gas_compartment_topology.py` partitions the remaining gas volume after each front-advance state. Fully unfilled segments remain graph edges between their endpoints. A partially filled segment contributes a synthetic front vertex connected only to its dry downstream endpoint; its liquid-side start node is deliberately excluded so a wax-wetted junction cannot spuriously connect two gas pockets. If the downstream endpoint has already become wax-wetted by another front, that endpoint is treated as a sealed boundary rather than an open gas node, and a vent node already wetted by wax is no longer considered open. When a segment completes, its dry edge disappears. This allows the graph to identify gas pockets that merge through downstream dry passages or split when a wax-filled segment closes a connection.

Each component records deterministic identity, participating feed segments, active fronts, vent nodes, residual geometric gas volume and vented/trapped classification. The filling solver now includes this topology in every time-history record. By default it rejects an advancing front in a trapped compartment; the opt-in sealed-gas mode below tracks its mass and feeds the resulting absolute pressure back to the wax front. If multiple active fronts share one compartment, independent per-front vent-path mode is rejected; callers must use the shared gas-network mode. In shared mode, the front-to-gas-node mapping must be one-to-one with current compartment identity: fronts in one compartment share a gas source node, while distinct compartments cannot be silently merged into one node.

The topology is only as complete as the feed-network geometry supplied. It does not infer mold-cavity voids from CAD, resolve gas pockets in arbitrary 3-D cavities, compute their pressure/temperature/mass evolution, or implement gas-pocket merging/splitting with moving interfaces on a volume mesh. Residual gas volume is the sum of dry feed-segment geometry only.


### Sealed trapped-gas compression primitive

`trapped_gas.py` adds a fixed-mass sealed-compartment calculator using an explicit polytropic law (pV^n=constant). The caller supplies initial absolute pressure, initial connected gas volume, gas temperature, specific gas constant, polytropic exponent and provenance. It reports absolute pressure, pressure rise, compression ratio, conserved gas mass and compression work. The isothermal case (n=1) uses the logarithmic work expression; higher exponents use the corresponding polytropic work integral.

This polytropic utility remains a standalone screening calculator. The transient filling solver uses an isothermal ideal-gas law with tracked feed-network residual volume, not the caller-configured polytropic exponent. Neither path infers complete mold-cavity gas volume from CAD; feed-segment residual volume alone is not a validated cavity pressure prediction.


### Gas compartment mass-state transfer across topology changes

`gas_compartment_state.py` adds a separate state tracker over successive `GasCompartmentTopology` snapshots. It links old and new compartments through overlapping residual segment volumes. Trapped parent compartments conserve their gas mass; when a trapped component splits, its mass is partitioned by overlap volume, and when multiple parents merge their inherited masses are summed. Vented parent compartments remain at the declared outlet absolute pressure, and gas displaced as their volume shrinks is recorded as signed vent mass exchange. If a vented pocket becomes sealed, its remaining gas mass is inherited by the new trapped component; subsequent volume reduction raises its absolute pressure using the fixed-mass ideal-gas relation. A trapped component disappearing without a connected child is rejected.

The state tracker independently audits (m_{new}=m_{old}+m_{vent}) (new trapped components without inherited gas mass are rejected). Its split allocation assumes uniform pressure and temperature at the topology-change instant. The tracker is now optionally connected to the transient filling time loop through `gas_compartment_compression=True`. The solver initializes vented pockets at the declared outlet absolute pressure, requires explicit initial absolute pressures for any initially trapped pockets, updates mass as the topology changes, and maps compartment absolute pressure back onto the liquid pressure reference at each active front. A configurable maximum residual-gas-volume fraction change limits each time step. If the compressed gas pressure removes the positive wax pressure head, the solver fails closed with a `SealedGasAirLockError` carrying machine-readable partial fill fractions, event time, affected front pressures and the gas-state snapshot, rather than claiming completion. This integration is isothermal and ideal-gas only, and it is mutually exclusive with the current finite per-front vent-duct and shared-manifold solvers. It operates only on feed-network residual volumes; CAD cavity volume, gas heat transfer, leakage, dissolution, porous venting, and 3-D pocket evolution remain unmodelled. It is a screening model, not a validated prediction.


### Independent CAD cavity volume versus tetrahedral mesh audit

`cavity_mesh_validation.py` compares a cavity's measured FreeCAD B-rep volume (converted to m³ by the CAD adapter) with the sum of absolute linear-tetrahedron volumes from an independently read mesh artifact. The caller must provide node coordinates in metres and a positive CAD volume. Both absolute and relative tolerances are explicit; no default engineering tolerance is imposed by the audit API.

Before comparing volumes, the audit rejects duplicate tetrahedra, missing node references, unused nodes, degenerate cells, non-manifold tetrahedral faces, and (by default) open/non-manifold external cavity boundaries. It reports inverted tetrahedron orientation separately while using absolute cell volume for the geometric volume sum. Disconnected closed components are counted rather than silently merged.

This is a geometry/mesh consistency gate, not proof of CAD surface conformity: a mesh can have a similar volume while its boundary is locally displaced. It does not establish gate connectivity, mesh quality for a particular solver, cavity filling order, or thermal/flow validity. Surface-deviation checks and physical-region mapping remain separate required gates. The current implementation accepts only four-node linear tetrahedra; quadratic cells are rejected.

### Per-physical-region CAD-to-mesh volume audit

`cavity_region_volume_audit.py` extends the whole-cavity volume gate to named CAD/physical regions. The caller supplies exact CAD region volumes in m³, node coordinates in metres, linear tetra connectivity, and an exact element-tag-to-region mapping (normally sourced from the MSH physical-region reader). Every tetrahedron must map to exactly one declared region; missing, extra, stale, or unknown assignments are rejected.

Each region's tetrahedral volume is summed independently and compared against its own CAD B-rep volume using explicit absolute and relative tolerances. Shared interface faces between regions are permitted, because each region is not expected to be a separately closed volume. Duplicate cells, unused nodes, missing references, degenerate cells, invalid tags, and non-finite coordinates are rejected. Inverted element orientation is reported per region.

This closes an important weakness of a global-only volume comparison: an overfilled cavity region can no longer be hidden by an underfilled adjacent gate/runner region. It still does not prove local surface conformity, interface alignment, gate connectivity, or solver suitability. Physical region identity must be established by a separately reviewed CAD-to-Gmsh mapping; the audit does not infer it from geometric proximity. Only four-node linear tetrahedra are currently supported.
### End-to-end MSH-to-CAD regional volume audit

`gmsh_msh_node_coordinates.py` reads node coordinates from ASCII MSH 2.x/4.x and converts them to metres using an explicit unit argument. `cavity_msh_audit.py` orchestrates the region metadata reader, tetra connectivity reader, coordinate reader, explicit physical-name-to-CAD-region mapping, and per-region volume audit.

The orchestration requires identical tetrahedron tag sets from the metadata and connectivity readers, exactly one named physical volume per tetrahedron, complete explicit mapping coverage, and coordinates for every tetrahedral node. Surface/edge-only nodes may exist in the MSH artifact; they are excluded from the tetrahedral volume calculation after verifying that all referenced volume nodes are present. Multiple physical names may intentionally map to one reviewed CAD region, allowing a CAD region to be meshed as several Gmsh volume entities.

The workflow does not infer CAD region identity from entity tags or proximity. The caller must supply independently reviewed CAD B-rep volumes in m³ and an explicit mapping from physical names to CAD region IDs. MSH binary files, higher-order tetrahedra, unnamed or ambiguously grouped tetrahedra, and unsupported coordinate units are rejected. This audit compares per-region volume only; surface deviation, gate connectivity, mesh quality criteria, and physical simulation validation remain separate gates.
### Per-region CAD-to-MSH boundary surface audit

`cavity_region_surface_audit.py` connects named 2D Gmsh Physical Groups to explicitly mapped FreeCAD CAD regions. It reads the MSH surface triangle groups, reads node coordinates with an explicit length unit, tessellates each referenced FreeCAD B-rep at a caller-selected linear deflection, converts both surfaces to metres, and computes bidirectional sampled triangle-surface deviation per region.

The audit requires exact explicit coverage between mapped CAD region IDs and supplied FreeCAD object references, verifies the MSH artifact SHA-256 when an expected digest is supplied, rejects missing/empty physical groups, duplicate element assignment, missing node references, invalid CAD objects and invalid tolerances. Multiple named surface patches can map to one CAD region and are aggregated before comparison.

The deviation metric samples vertices, edge midpoints and triangle centroids in both directions using a BVH. It is a screening metric, not a certified Hausdorff bound. FreeCAD tessellation deflection is a requested approximation setting, not a certified global surface error. This audit does not prove topological equivalence, watertightness, gate connectivity, surface-normal agreement, or solver accuracy. A passing result must therefore be interpreted alongside volume, topology, and CAD-kernel validity audits.
### Combined fail-closed cavity mesh geometry gate

`cavity_mesh_geometry_gate.py` runs the per-physical-volume CAD/mesh comparison and the bidirectional sampled CAD/mesh boundary-surface comparison against the same MSH artifact. It requires the physical-volume mapping, physical-surface mapping, and FreeCAD object mapping to cover exactly the same declared CAD region set. It hashes the artifact before the volume audit, passes that digest as a mandatory expected checksum to the surface audit, and hashes it again afterward to detect artifact mutation during the combined operation.

The gate reports `geometry_screening_passed` only when every regional volume comparison and every regional sampled surface comparison passes. Volume mismatch remains a fail-closed exception; surface deviation is retained as a structured failed result so the user can inspect the offending region and metrics. The combined result is still geometric screening only: it does not certify watertight topology, interface conformity, gate connectivity, CAD tessellation error, physical model correctness, or manufacturing readiness.
Regional surface auditing also performs an independent tetrahedral face-ownership check before measuring geometry. The caller must provide an explicit physical-volume-name to CAD-region map. Every tetrahedron must resolve to exactly one CAD region, and every named cavity boundary triangle must be an external face owned by exactly one tetrahedron in that same region. Shared internal faces, detached surface triangles, wrong-region assignments, and unsupported quadratic tetrahedra are rejected. This prevents a geometrically coincident but topologically unrelated surface mesh from passing the CAD deviation comparison.
### Immutable cavity mesh geometry audit requests

`cavity_mesh_geometry_request.py` adds a schema-versioned, JSON-serializable audit request with immutable tuple-backed mappings for CAD region volumes, physical volume/surface names, and FreeCAD object references. The request binds the exact MSH URI and SHA-256, explicit coordinate unit, volume tolerances, surface deviation limit, and CAD tessellation deflection. Its canonical JSON representation has a request SHA-256 for reproducibility.

`execute_cavity_mesh_geometry_request` verifies the artifact checksum before analysis, runs the combined geometry gate, and attaches the request ID and request digest to the result. A changed or substituted mesh is rejected before geometry analysis. This creates a reproducible engineering audit input record; it does not persist or freeze the referenced FreeCAD document itself, so the caller must separately preserve the CAD document revision and referenced object state.