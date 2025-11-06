# EOP Convoy Controller

This document proposes the `EOPConvoyController`, a user-triggered convoy mode that locks onto the current lead vehicle and shadows it longitudinally and laterally. The feature bypasses navigation-driven path adjustments (`navd`/`pathd`) while active, prioritizing the real-time pose of the observed lead car and ensuring a smooth reversion to standard openpilot behavior when the lead is lost or the driver cancels. The design references upstream openpilot commit `97db26b6a` (last release with Navigation On openpilot) and community forks (FrogPilot/DragonPilot) to stay aligned with proven on-road patterns while keeping the implementation rule-based and lightweight.

## Purpose
- Mirror the motion of a lead vehicle on highways or in traffic without reacting to navigation offsets.
- Allow drivers to toggle convoy mode with a single steering-wheel button event sourced from CAN.
- Maintain upstream compatibility by layering on top of existing planner infrastructure rather than forking new pipelines.

## Driver Experience
- **Activation**: Short press of the configured convoy button (maps to `ButtonType.convoy`; until ports are updated, `ButtonType.altButton2` is also accepted). Requires openpilot to be engaged, longitudinal control active, and a valid lead tracked within 60 m.
- **Confirmation**: HUD banner `CONVOY MODE` and green steering-wheel icon; chime similar to engage.
- **Operation**: Vehicle maintains a tight but safe following distance (configurable via `ConvoyGapSetting`, default 0.8 s headway) and aligns lateral control to the lead's path.
- **Cancellation**: Any cancel/brake event, second convoy button press, disengage, or lead loss > 1.5 s returns to standard control with an audible disengage chime.
- **Fallback UX**: If convoy cannot start (e.g., no lead), display `CONVOY UNAVAILABLE` toast and keep standard control active.

## System Architecture
```
carState.buttonEvents ─┐
radarState.leadOne      │
trackd/predictd leads   ├─▶ pathd.EOPConvoyController ─▶ convoyTrajectory overlay
modelV2                 │                    │
navd / NOO overlays ────┘                    ├─▶ enhancedTrajectory (convoy-adjusted)
                                            └─▶ convoy suppression flag → NOO controller
```

- **ConvoyController (new)**: Embedded module inside `pathd` that manages activation, lead tracking, and override outputs (no `controlsd` changes required to produce convoy paths).
- **LeadShadowTracker (new)**: Utility class within `pathd` that fuses `radarState.leadOne` with `trackd/predictd` objects to maintain a stable lead ID, pose, and velocity vector.
- **ConvoyTrajectoryPublisher (new)**: Resides in `pathd`; it generates a short-horizon lateral path aligned to the lead's predicted motion using `trackd`/`predictd` trajectories and emits it through the existing `enhancedTrajectory` message.
- **EOP NOO Interlock (existing)**: Reuses the Navigation On Openpilot (`noo.py`) selector inside `pathd` so convoy temporarily suppresses NOO overlays without altering the underlying path planner logic.
- **Longitudinal Override Hook (existing)**: Hooks into `longitudinal_planner` to supply convoy-specific cruise limits when active.

### Activation & State Machine

| State | Entry Conditions | Exit Conditions | Notes |
|-------|------------------|-----------------|-------|
| `inactive` | Default | Convoy button press with requirements met | Publishes `convoyStatus: NONE` |
| `arming` | Button pressed, validating | Lead detected, ego stable | Validates lead distance, relative yaw, and driver torque |
| `tracking` | Lead valid, controller locked | Lead lost, cancel event, or driver torque override | Publishes `convoyStatus: ACTIVE` and overrides planners |
| `hold` | Lead temporarily occluded (<1.5 s) | Lead reacquired or timeout | Maintains last command, slowly relaxes to stock planners |
| `fallback` | Timeout, fault, or major discrepancy | Driver input or automatic resume after diagnostics | Announces `CONVOY FAULT` via HUD |

## Planner Integration

### Interaction with Navigation On Openpilot (NOO)
- Convoy mode and NOO are **mutually exclusive** overlays. When `ConvoyController` enters `tracking`, it asserts the same suppression flag that the NOO toggle drives (`pathd.noo_suppressed = True`), ensuring navigation offsets stop publishing while convoy is live.
- Suppression clears automatically once convoy leaves `tracking`/`hold`, restoring the driver's previous NOO selection without requiring an extra button press.
- Navigation metadata continues streaming into `pathd` during suppression so convoy can hand control back cleanly; only the NOO-generated trajectory is masked.
- `pathd` consumes both `EOPNOOController` and `EOPConvoyController` instances through a simple selector: if convoy publishes an active trajectory, it is forwarded downstream and NOO is suppressed; otherwise, the NOO controller resumes its normal enhancements. No additional branching is required inside `pathd`.
- Current stub (`selfdrive/pathd/convoy.py`) only exports activation/suppression state; trajectory emission will be wired in once controlsd exposes `convoyTrajectory`.

### Longitudinal Shadowing
- `ConvoyController` computes a desired gap `d_target = max(d_min, gap_time * v_lead + k_rel * v_rel)` where:
  - `d_min = 7 m` (safety buffer)
  - `gap_time = ConvoyGapSetting` (0.8–1.2 s)
  - `k_rel = 0.2 s` (anticipatory gain on relative speed)
- The controller outputs a `ConvoyLongitudinalTarget` containing:
  - `v_target` (lead speed clamped to `v_lead + accel_buffer`)
  - `a_target` (feed-forward acceleration from lead jerk, capped at ±1.5 m/s²)
  - `distance_setpoint`
  - `valid_until`
- `longitudinal_planner.py` consumes this message first; if stale or invalid it falls back to stock MPC goals.
- Cruise overrides never exceed legal speed limits and respect existing `ObjectSpeedControl` reductions.

### Lateral Lead Shadow Path
- `ConvoyTrajectoryPublisher` (inside `pathd`) fits a quintic polynomial through:
  - Ego pose at `t=0`
  - Lead pose transformed into ego frame over the next 3 s (using `trackd` fused positions, optional `predictd` forecasts, and radar velocity)
  - Optional curvature smoothing using `modelV2.laneLines` when the lead is co-linear.
- The resulting path is serialized directly into `enhancedTrajectory` (`t`, `x`, `y`, `v`, `lateralAdjustment`) so `controlsd` continues consuming a single stream; no new subscriber is required.
- If convoy data stales out (>0.2 s) or loses the lead, `pathd` reverts to the upstream `modelV2` path ensuring a graceful fallback.
- Convoy remains **lateral-only**: longitudinal planners (`longitudinal_planner`, DEC/RED) continue to govern speed. Pathd never modifies desired acceleration while convoy is active.

### Controls Coordination
- `controlsd` already consumes `enhancedTrajectory`; convoy mode simply overrides that publisher with lead-aligned waypoints. No additional controlsd changes are needed to receive convoy trajectories.
- A lightweight `convoyLaneChangeHint` (enum: `none`, `followLeft`, `followRight`, `abort`) plus confirmation flags (`convoyRequiresSignal`, `convoyRequiresTorque`, `convoyBlocked`) are embedded in the `enhancedTrajectory` metadata. Pathd sets these when the tracked lead begins or completes a lane shift.
- When a convoy lane change is requested, the UI raises a HUD/sound prompt (“confirm convoy lane change left/right”) while holding the offset at zero. The driver must activate the matching stalk before the lateral offset is applied. If the blind-spot check fails the controller publishes `abort` and continues tracking in-lane until conditions clear.
- If side-camera coverage is unavailable, the controller additionally requires a steering nudge (similar to LCA). Metadata (`convoyRequiresTorque`, `convoyTorqueConfirmed`) tells the UI when to request that manual confirmation.
- Because DesireHelper already gates on lateral-active state and driver overrides, this mechanism preserves driver authority and maintains current longitudinal behavior. Lane-change execution still flows through the familiar stalk confirmation pathway used by FrogPilot/DragonPilot.
- If the lane-change hint is ignored (e.g., older controlsd/UI builds), convoy still operates: the lateral offset remains zero until the lead returns to our lane or drops out, keeping behaviour safe without extra branching in controlsd.
- Smart Offset Controller automatically pauses its offsets whenever `|steeringAngle| > 12.5°`, preventing intersection turns or tight bends from layering additional offsets onto the convoy trajectory.
- Lead **turns vs. lane changes**: pathd emits `followLeft/right` only when the lead’s trajectory shifts to an adjacent lane (lateral translation with minimal heading change). For intersection turns or exit ramps (large heading change, minimal lateral offset relative to lane center), convoy simply provides the curved trajectory and leaves `convoyLaneChangeHint = none`; DesireHelper continues to treat the maneuver as a standard turn, so the car follows the path without toggling lane-change state.
- Signal support: if the lead’s blinkers are observable (via CAN share or vision classification), hints can be gated on matching turn-signal direction to reduce false positives; otherwise the geometric lane-change detector alone drives hints.
- Priority & fallback: convoy overrides NOO only while `convoyActive == True`. If the feature cancels (driver input), fails to arm, or loses the lead (e.g., adjacent vehicle cuts in and steals the target), the controller returns `convoyActive = False`, releases the suppression flag, and pathd resumes publishing the standard NOO-enhanced trajectory on the very next cycle.
- **Driver confirmation**: convoy does not control the turn signal. When a lane change hint is raised it posts a HUD/audio reminder (“Confirm convoy lane change left/right”). Until the driver toggles the stalk in the requested direction, the controller holds position in the current lane (offset stays near zero) while still tracking the lead. If the stalk is confirmed and LCA checks report clear, convoy applies the lateral offset; otherwise it continues shadowing without changing lanes and will cancel if the lead leaves the camera FOV.
- **LCA integration**: While convoy is active, DesireHelper’s stalk-fed lane-change desire is disabled to avoid conflicting pulses. Convoy reuses the LCA blind-spot / availability checks internally; if clearance fails, the controller emits an `abort` hint and waits for a safer opportunity, keeping convoy engaged without executing the maneuver.

## Message & Interface Changes
- `cereal/log.capnp`
  - Add `enum ButtonType` entry `convoy`.
  - Define `struct ConvoyState { status @0 :ConvoyStatus; targetDistance @1 :Float32; leadId @2 :UInt32; timeSinceLeadSeen @3 :Float32; suppressedNOO @4 :Bool; }`.
  - Add `ConvoyState convoyState` to `ControlsState`.
  - Extend `EnhancedTrajectory` with metadata: `convoyActive` (Bool), `convoyLaneChangeHint` (enum), `convoyConfidence` (Float32), `convoyRequiresSignal` (Bool), `convoyRequiresTorque` (Bool), `convoyTorqueConfirmed` (Bool), and `convoyBlocked` (Bool) so downstream consumers can alert the driver and suppress NOO when needed.
- `selfdrive/ui/uiState.py`: Display convoy status banner and icon; log events for review.
- `selfdrive/pathd/convoy.py`: Host the convoy-vs-NOO arbitration logic consumed by `pathd`, including state tracking and lane change hint generation fed by `trackd/predictd`.
- `selfdrive/car/interfaces.py`: Map the chosen hardware button to `ButtonType.convoy`.
- `selfdrive/enhanced/noo.py`: Accept a `ConvoySuppression` input so convoy can suspend and resume NOO cleanly without conflicting with the UI toggle.
- `selfdrive/controls/state_machine.py`: Handle new `EventName.convoyUnavailable`, `EventName.convoyFault`.
- `cereal/log.capnp` (`EnhancedTrajectory`): metadata for convoy (`convoyActive`, `convoyLaneChangeHint`, `convoyRequiresSignal`, `convoyRequiresTorque`, `convoyTorqueConfirmed`, `convoyBlocked`, `convoyConfidence`) and NOO (`nooActive`, `nooLaneChangeHint`, `nooRequiresSignal`, `nooRequiresTorque`, `nooTorqueConfirmed`, `nooBlocked`) so UI can prompt the driver without modifying controlsd.
- `ConvoyLaneChangeHint` values map to `DesireHelper` intents (`laneChangeLeft`, `laneChangeRight`) only for true lane shifts; normal turning retains `log.Desire.none` so modeld remains in lane-follow mode while negotiating intersections or ramps.

## Safety & Fallback Considerations
- **Lead Validation**: Require continuous vision and radar confirmation, consistent lateral offset (<1.5 m), and acceleration within ±3 m/s².
- **Driver Overrides**: Any steering torque > 1.5 Nm sustained for 0.5 s suspends convoy until torque relaxes.
- **Lead Loss**: Enter `hold` for up to 1.5 s; beyond that, disengage convoy and fade back to standard control.
- **Speed Limits**: Always respect `v_cruise`, map limits, and upstream safety controllers (`RED`, `DEC`).
- **Diagnostic Logging**: Emit `CONVOY_HEALTH` events (lead distance, relative velocity, state) at 10 Hz for log replay.

## Telemetry & Tooling
- Extend `cabana` panel with a `Convoy` tab showing:
  - Lead ID, distance, relative speed, and confidence.
  - State machine transitions.
  - Active trajectory overlay against `modelV2`.
- Add `tools/convoy_replay.py` for offline analysis, allowing developers to compare convoy trajectory vs. actual path in route logs.

## Implementation Plan
1. **Scaffolding**
   - Add cereal schema updates and UI indicators.
   - Implement button mapping in relevant car interfaces (Toyota, Hyundai, etc.).
2. **Longitudinal MVP**
   - Implement `ConvoyController` with lead fusion and longitudinal target output.
   - Gate activation behind feature flag `EOPConvoyEnabled`.
   - Toggle NOO suppression via the existing NOO controller handshake so navigation overlays are disabled while convoy is active.
   - Populate the `selfdrive/pathd/convoy.py` consumer with convoy state, suppression, and trajectory data flowing from controlsd (`EOPConvoyController.get_trajectory()` placeholder).
3. **Lateral Trajectory**
   - Implement `ConvoyTrajectoryPublisher` and path takeover logic in `pathd`.
   - Add smoothing and divergence detection.
4. **Safety Hardening**
   - Tune thresholds, add runtime diagnostics, and update `SAFETY.md` with convoy-specific notes.
5. **UI Integration**
   - Surface `convoy` / `NOO` lane-change prompts in the on-road UI (consume enhancedTrajectory metadata).
   - Mirror FrogPilot’s “turn-stalk required” reminder so the driver confirms the maneuver before offsets apply.
6. **Replay Validation**
   - Collect convoy drive logs, analyze with `convoy_replay.py`, iterate on tuning before exposing in UI builds.

## Testing Strategy
- **Unit Tests**
  - New tests in `selfdrive/controls/tests/test_convoy_controller.py` covering state transitions and target generation (mirroring the `EOPConvoyController` interface).
  - Lead fusion tests in `selfdrive/controls/tests/test_lead_shadow_tracker.py`.
- **Process Replay**
  - Record representative highway routes with stable and erratic leads; replay with convoy enabled to ensure smooth overrides.
- **Integration**
  - Validate `pathd` fallback when convoy data stales and verify no regressions in nav-following routes.
- **HIL/Vehicle**
  - On-vehicle testing with staged lead loss, aggressive braking, and button spam scenarios.
- **UI**
  - Snapshot tests for convoy banner/icon rendering and event logging.

## Open Questions
- Should convoy mode expose adjustable gap settings to the driver UI or rely on profile-level configuration?
- Do we need a dedicated `convoyd` auxiliary process if lead fusion CPU usage grows, or is embedding in `controlsd` sufficient?
- How should convoy interact with multi-lead detection (`leadTwo`) at low speeds—e.g., pick the closest or the lane-aligned target?
- What policy governs convoy when navigation requires an imminent exit or turn that the lead ignores?
- How aggressive should lateral mirroring be when the lead performs lane changes without turn signals?
