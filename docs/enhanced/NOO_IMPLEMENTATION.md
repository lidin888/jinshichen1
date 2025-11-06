# NOO (Navigation On Openpilot) Implementation

## Overview

NOO (Navigation On Openpilot) is a **rule-based overlay** that biases the existing `modelV2` policy trajectory inside `selfdrive/pathd/pathd.py`. It consumes `navInstruction` from `navd` (ported from FrogPilot) and turns upcoming maneuvers into metadata plus small lateral/speed adjustments. No nav-aware neural model is required; navigation cues stay outside modeld and can be suppressed (e.g., when convoy mode is active).

## Implementation Details

### Reference Architecture
- Upstream reference commit: `openpilot` @ `97db26b6a` (parent of #32106 “disable navigate on openpilot”). That revision still shipped `navd`, `navmodeld`, and navigation-aware model inputs; we reference it only for **message formats and UI behaviour**.
- Community derivations (FrogPilot / DragonPilot) removed the dependency on navmodeld by treating navigation as a rule-based overlay. EnhancedOpenpilot adopts the same philosophy so we can keep the RK3588 RKNN stack untouched.

### Module Layout (rule-based adaptation)
- `selfdrive/pathd/noo.py` — encapsulates NOO state management (enable flag, navigation message parsing, suppression). We only consume `navInstruction`/`navigationData`.
- `selfdrive/pathd/pathd.py` — applies bounded lateral/speed nudges through `enhancedTrajectory` when NOO is active and not suppressed (e.g., by convoy mode).

All navigation behaviour lives inside `pathd`, so `controlsd` continues reading a single `enhancedTrajectory` topic. Convoy (or any other overlay) can suspend NOO simply by setting the suppression flag.

### Message & Interface updates
- `cereal/log.capnp` (`EnhancedTrajectory`) now carries NOO metadata: `nooActive`, `nooLaneChangeHint`, `nooRequiresSignal`, `nooRequiresTorque`, `nooTorqueConfirmed`, and `nooBlocked`. These mirror the convoy fields so UI modules can display lane-change prompts or warning banners without new controlsd plumbing.
- UI/alert surfacing is deferred to the existing events/overlay path by reading the above fields; no controlsd modifications are required.

### Parameter Configuration

**Parameter:**
```cpp
// In common/params_keys.h
{"EOPNOOEnabled", {PERSISTENT, BOOL, "0"}}
```

**UI Toggle:**
- Located in EOP Panel → Longitudinal Control section
- Label: "Navigation On Openpilot (NOO)"
- Description: "Enable navigation-aware lane-change prompts and trajectory nudges (rule-based)."

### Architecture

```
Mapbox (navd) ──► navInstruction/navRoute/navigationData
                          │
                          ▼
                 pathd.EOPNOOController (state + gating)
                          │
                 Navigation nudge logic in pathd
                          │
                enhancedTrajectory metadata/offsets ──► controlsd + UI
```

### Key Components

#### 1. NOO State Management (pathd.py)

Core state mirrors the upstream nav pipeline but remains light-weight:
```python
self.noo_enabled = False           # Toggle state
self.noo_available = False         # navInstruction presence/freshness
self.noo_maneuver_type = None      # e.g. 'turn', 'merge'
self.noo_maneuver_modifier = None  # e.g. 'left', 'slight right'
self.noo_distance_remaining = 0.0
self.noo_time_remaining = 0.0
self.noo_speed_limit = 0.0
self.noo_stop_signs_ahead = []
```
We intentionally omit navmodeld / ML-derived desire predictions to keep maintenance simple and RKNN-compatible.

#### 2. Navigation Command Processing

**Maneuver Types Supported:**
- `turn` - Standard turns with left/right modifiers
- `uturn` - U-turn maneuvers  
- `fork` - Highway forks and splits
- `merge` - Highway merging
- `ramp` - On/off ramp navigation
- `roundabout` - Roundabout navigation

**Enhanced Features:**
- **Proactive Maneuver Anticipation**: 60-second advance warning system
- **Speed Limit Transitions**: Smooth braking for upcoming speed changes
- **Stop Sign Approach**: Gradual deceleration for stop signs
- **Turn Intensity Detection**: Sharp vs. gradual turn differentiation

#### 3. Integration with Existing Systems

**Navigation Data Sources:**
- `navInstruction` - Primary navigation commands from navd.
- `navigationData` - Auxiliary data (speed limits, stop signs).
- `modelV2` - Still the source of the base trajectory; used only for validation.

**Safety Integration:**
- Works with existing Smart Offset Controller (SOC)
- Integrates with object-based speed control
- Maintains compatibility with stock longitudinal control

### Rule-Based Maneuver Handling

- **Maneuver anticipation (≤ 60 s lookahead)**: apply a tiered speed offset when `maneuverDistance` drops below 60 m, with clamps to avoid abrupt braking.
- **Speed limit transitions**: blend toward upcoming limits using linear ramps (`delta_v / 3`), capped to −1.0 m/s².
- **Stop signs / intersections**: detect `stopSignsAhead` or low-speed maneuvers and apply a short-horizon decel profile (heavy braking inside 15 m, moderate 15–40 m).
- **Trajectory shaping**: NOO never injects a new path—`modelV2` remains the source of the trajectory. Metadata + `lateralAdjustment` instruct downstream consumers/ UI.
- **Alerts & confirmation**: NOO respects the same safety gates as convoy. Offsets remain zero until turn stalk confirmation, steering torque (when required), and blind-spot clearance succeed. Metadata (`nooLaneChangeHint`, `nooRequiresSignal`, `nooRequiresTorque`, `nooBlocked`) drives UI prompts.
- **Sensor fallback**: if side-camera data is unavailable, the driver must provide a steering nudge before NOO clears the maneuver (`nooRequiresTorque`), mirroring FrogPilot’s conservative behaviour.

### Safety Features

#### 1. Graceful Degradation
- **Standalone Mode**: Works without navigation (existing functionality preserved)
- **Navigation Fallback**: Automatic fallback if navigation data unavailable
- **Error Recovery**: Continues operation if individual navigation messages fail

#### 2. Validation Systems
- **Road Geometry Validation**: Cross-references navigation with vision model
- **Speed Limit Sanity Checks**: Validates against reasonable road speeds
- **Maneuver Feasibility**: Checks if maneuvers are physically possible

#### 3. Driver Override
- **Instant Disable**: Brake pedal or cancel button immediately disables NOO
- **Manual Control**: Driver steering overrides navigation commands
- **Clear Indication**: UI shows when NOO is active/inactive

### Performance Characteristics

#### Response Times
- Keep parity with upstream navd publishing rates (10 Hz). pathd reacts within a single 20 Hz update loop.
- Speed adjustments respect existing filters (low-pass on speed reduction).

#### Accuracy
- Relies on navd geometry; no additional AI inference. Validity hinges on navInstruction freshness and navRoute map accuracy.

## Usage

### Enabling NOO
1. Navigate to EOP Panel → Longitudinal Control
2. Enable "Navigation On Openpilot (NOO)" toggle
3. Ensure navigation system is active and providing instructions

### Operation Modes

#### Active Navigation Mode
- NOO enabled + navInstruction alive
- Maneuver anticipation, speed management, lane-change prompts active

#### Standby Mode  
- NOO enabled + navInstruction stale/missing
- Pathd behaves as baseline (SOC + object-based speed)

#### Disabled Mode
- NOO toggle disabled
- Standard pathd behaviour only (no navigation inputs)

### Monitoring

**Key Metrics:**
- Navigation availability status
- Current maneuver type and distance
- Speed limit transitions
- Stop sign detections

**Logging:**
- Navigation message processing
- Maneuver detection events
- Speed adjustment applications
- Error conditions and recovery

### Setting Destinations

- Run `python selfdrive/navd/set_destination.py "<google maps url>"` to write the `NavDestination`/`NavDestinationWaypoints` params that navd consumes. This mirrors the upstream/FrogPilot tooling and requires no extra services.
- Any external front-end (e.g., FrogPilot’s The Pond) only needs to populate those params; once set, navd and the rule-based NOO layer will react automatically.

## Future Enhancements

### Planned Features
1. **Traffic Light Integration**: Explore rule-based heuristics using `navInstruction` metadata; avoid ML dependencies.
2. **Highway Exit Anticipation**: Extend maneuver anticipation to multi-step instructions (similar to FrogPilot “approaching intersection” flags).
3. **Construction Zone Handling**: Use map annotations when available; otherwise leave to default planners.
4. **Traffic-Based Adjustments**: Optional, but only if map speed annotations are reliable.

### Architecture Improvements
1. **Dedicated NOO Service**: Keep navd upstream-compatible; avoid forking.
2. **Rule-Based Enhancements**: Prefer deterministic logic (speed ramps, lateral nudges) over ML to simplify maintenance.
3. **Cloud Integration**: Optional; keep navd’s Mapbox integration intact.
4. **Enhanced Mapping**: Evaluate high-definition map overlays later without entangling core controls.

## Troubleshooting

### Common Issues

**NOO Not Activating:**
- Check navigation system is providing valid instructions
- Verify `EOPNOOEnabled` parameter is set to true
- Ensure pathd daemon is running and processing messages

**Maneuver Detection Issues:**
- Verify navInstruction message format compatibility
- Check navigation data source (SunnyPilot UI recommended)
- Validate road geometry alignment with vision model

**Performance / Alert Issues:**
- Monitor CPU usage during navigation processing.
- Check memory usage for state management.
- Verify messaging system performance.
- If lane-change prompts don’t appear, confirm the UI consumes `enhancedTrajectory.nooLaneChangeHint` and related flags.
- If NOO lane changes remain blocked, inspect replay logs to see whether side-camera tracks or nav instructions are stale. `nooRequiresTorque` staying true indicates the fallback to driver steering confirmation is active.

### Debug Information

**Key Logs:**
- Navigation message receipt and processing
- Maneuver detection and classification
- Speed adjustment calculations
- Error conditions and recovery actions

**Parameters:**
- `EOPNOOEnabled` - Feature toggle
- Navigation system configuration
- Pathd daemon status and performance

## Technical Specifications

### Message Dependencies
- `navInstruction` - Primary navigation commands
- `navigationData` - Speed limits and stop signs
- `modelV2` - Vision model for validation
- `carState` - Vehicle state information
- `trackedObjects` - Object detection data

### Resource Requirements
- **CPU**: < 5% additional load when active
- **Memory**: < 50MB for state management
- **Network**: Minimal (navigation data only)
- **Storage**: No additional storage requirements

### Compatibility
- **Navigation Systems**: SunnyPilot UI recommended
- **Vehicle Platforms**: All EnhancedOpenpilot supported vehicles
- **Hardware**: Requires multi-camera setup for full functionality
- **Software**: Compatible with existing EnhancedOpenpilot features
