# Navigation-Policy Overlay Architecture

This document defines the updated architecture for Navigation On Openpilot (NOO) and the convoy overlay now that EnhancedOpenpilot runs the RK3588 RKNN policy stack (derived from upstream 0.9.9). Without nav-aware neural inputs we must keep navigation logic rule-based and policy-aligned, reusing FrogPilot’s `navd`/MapLibre assets only up to `navInstruction` and `navRoute`.

## Goals & Constraints

| Goal | Notes |
|------|-------|
| Preserve policy-first behaviour | `modelV2` remains the authoritative trajectory; overlays may only bias it via `lateralAdjustment`/`speedAdjustment`. |
| Reuse upstream-proven nav stack | Fork FrogPilot `navd` + map renderer wholesale (Mapbox routing, MapLibre UI) but stop before `navModel`. |
| No RKNN retraining | Current RKNN blobs lack nav tensors; changes must avoid reshaping model inputs. |
| Deterministic safety gating | All nav-induced motions require the same blind-spot, torque, and SOC guards used by convoy. |
| Convoy priority | Convoy mode always suppresses NOO inputs and owns the lateral offset until it disengages. |

## Data Flow

```
Mapbox API ─► navd (FrogPilot port)
             ├─► navRoute (UI map, mapd overlay)
             └─► navInstruction (maneuvers, speed limits)
                                    │
            ┌───────────── pathd.NavigationIntentProcessor ───────┐
trackd/predictd ─────────►│                                       │
leftd/rightd/stereo ─────►│  Shared Safety Gating (blind spot, SOC│
carState (blinkers, torque) │                                      │
                            └──► Navigation Nudge Synthesizer ─┐   │
modelV2 base trajectory ───────────────────────────────────────┴──►│
convoy controller ─────────────────────────────────────────────────►│
                                                                    │
                           ┌───────────────────┐                     │
                           │Trajectory Blender │                     │
                           └─────┬─────────────┘                     │
                                 ▼                                   │
                        enhancedTrajectory (with metadata)───────────┘
```

## Module Breakdown

| Module | Responsibility | Inputs | Outputs |
|--------|----------------|--------|---------|
| **navd (FrogPilot port)** | Fetch Mapbox routes, publish `navInstruction`, `navRoute`, `navigationData`. | GPS pose, `NavDestination`, Mapbox token. | `navInstruction`, `navRoute`, optional `frogpilotNavigation`. |
| **Map renderer (`mapd`)** | Render 2D map tiles for UI. | `navRoute`, assets. | Qt scene graph. |
| **NavigationIntentProcessor** *(new in pathd)* | Parse `navInstruction` into structured intent windows (lane change, intersection arcs, speed hints). | `navInstruction`, car pose/speed. | `NavIntent` objects with timing, curvature, and required confirmations. |
| **Navigation Nudge Synthesizer** *(new)* | Turn intent windows into lateral offset profiles (similar to convoy offset ramp). Optional plug-in A* for complex path segments. | `NavIntent`, base path geometry, optional map-derived lane geometry. | `nav_lateral_profile(t)` (list of offsets), `nav_lane_change_hint`. |
| **Shared Safety Gating** | Blind-spot, torque, steering-angle (SOC) guards. | `trackd`, `predictd`, side cameras, `carState`. | Allow/deny flags, required-signal booleans. |
| **Trajectory Blending Order** | Combine overlays by priority. | Base path + controller outputs. | Final `enhancedTrajectory`. |

### Blending Priority

1. **Convoy** (`EOPConvoyController`): When active, supplies the sole lateral offset. NOO inputs are suppressed via `EOPNOOController.set_suppressed(True)`.
2. **Navigation Nudge**: Active only when NOO is enabled, nav instructions valid, and safety gating passes. Produces offsets or lane-change hints which become `noo*` metadata fields.
3. **Smart Offset Controller (SOC)**: Background bias for large vehicles / road shape; automatically disabled when steering angle exceeds ±12.5° or when higher-priority overlays are active.

## Optional A* Plug-In

To improve intersection handling without touching the RKNN policy, add a detachable planner:

```
NavIntent (turn / fork / exit) ─► Lane-Level Graph Builder ─► Local A* Planner ─► Arc polyline
```

- **Graph Builder**: Use navRoute geometry + HD lane priors (if available) to build a 2D lane graph around the vehicle.
- **A* Planner**: Generate a short-horizon arc constrained by vehicle kinematics.
- **Output Use**: Feed the arc into the Navigation Nudge Synthesizer as a target lateral/time curve; still push it through the safety gates before blending.

This keeps the planner optional while fitting it neatly inside the policy-based pipeline.

## Metadata Contract

| Field | Meaning | Producer |
|-------|---------|----------|
| `nooLaneChangeHint` | `followLeft`, `followRight`, `straight`, `abort`, `none`. | Navigation Nudge Synthesizer |
| `nooRequiresSignal` / `nooRequiresTorque` | Driver confirmations required before applying offsets. | Safety Gating |
| `nooBlocked` | True when gating denies nav nudge. | Safety Gating |
| `convoy*` fields | Existing convoy metadata. | `EOPConvoyController` |
| `navIntentId` *(new optional)* | Integer hash of the current nav maneuver to aid UI and logs. | NavigationIntentProcessor |

## Implementation Phases

1. **navd/mapd Port**  
   - Vendor FrogPilot `selfdrive/navd` and `selfdrive/ui/qt/maps` updates (without navmodel).  
   - Wire `navInstruction`, `navRoute`, `navigationData` publishers and UI consumption.
2. **NavigationIntentProcessor**  
   - Add `pathd/intent.py` helper to parse maneuvers into structured windows.  
   - Include distance/time thresholds, curve severity, and lane-change classification.
3. **Navigation Nudge Synthesizer**  
   - Create `pathd/navigation_nudge.py` to convert intents into offset vectors (rate-limited, similar to convoy).  
   - Share SOC guard/matrix to avoid conflicting offsets.
4. **Safety Gating Consolidation**  
   - Refactor existing lane-change safety checks into a reusable function used by both convoy and NOO.  
   - Extend metadata to expose UI prompts (turn stalk, torque nudge, steering overrides).
5. **Optional Planner Plug-In**  
   - Introduce `pathd/planners/astar.py` implementing the optional arc generator.  
   - Gate its use behind a param (`EOPNavigationPlannerEnabled`) and ensure convoy suppression bypasses it.
6. **UI & Alerts**  
   - Update on-road HUD to show nav prompts, convoy/NOO status, and camera previews during lane changes.  
   - Reuse existing alert sounds for “Confirm lane change” and “Steering nudge required.”
7. **Validation**  
   - Replay nav-heavy routes and convoy drives to verify priority ordering.  
   - Add unit tests for Intent parsing and gating logic.

## Safety Considerations

- **Fallbacks**: If nav data stales (>1 s) or planner fails, pathd immediately reverts to pure policy + SOC; `nooBlocked` stays true so downstream consumers ignore nav hints.
- **Convoy Priority**: Navigation intent modules must always check `convoy_cmd.suppressed_noo` before publishing offsets.
- **Driver Confirmation**: Lane-change nudges never actuate without both a turn stalk (or explicit driver nudge when side cameras unavailable) and blind-spot clearance.
- **Sensor Degradation**: When side cameras or trackd data disappear, navigation nudges degrade to “prompt only” mode (UI guidance without lateral offsets).

This architecture keeps navigation assistance deterministic, policy-friendly, and compatible with the RKNN constraints while giving us clear hooks for future planners (A* or otherwise) and UI improvements.
