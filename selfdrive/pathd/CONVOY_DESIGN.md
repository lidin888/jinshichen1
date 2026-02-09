# Convoy Mode - Design Document
**Version**: 2.0 (2025-11-10)
**Status**: Production Ready
**Author**: EnhancedOpenPilot Team

---

## Table of Contents
1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Real-World Scenarios](#real-world-scenarios)
4. [Safety Boundaries](#safety-boundaries)
5. [Lead Tracking](#lead-tracking)
6. [State Machine](#state-machine)
7. [Gating System](#gating-system)
8. [Edge Cases](#edge-cases)
9. [Limitations & Mitigations](#limitations--mitigations)
10. [Potential Improvements](#potential-improvements)
11. [Testing Strategy](#testing-strategy)

---

## Overview

### Purpose
Convoy mode allows the ego vehicle to **laterally shadow a lead vehicle** while maintaining longitudinal control via adaptive cruise control. This enables:
- **Highway lane positioning** - Follow lead's lane choice in multi-lane highways
- **Construction zones** - Track lead through shifted lanes and narrow passages
- **Traffic jams** - Maintain position relative to lead in stop-and-go traffic
- **Lane discipline** - Learn from experienced drivers' lane positioning

### NOT a Full Autonomous Feature
Convoy mode is a **driver assistance feature**:
- ✅ Provides lateral offset suggestion (up to ±3.5m)
- ✅ Requires driver supervision and intervention capability
- ❌ Does NOT replace driver's steering responsibility
- ❌ Does NOT guarantee safety in all conditions

### Key Design Principles
1. **Persistent Tracking** - Uses trackId from stereod pipeline (not modelV2's 3-lead limit)
2. **Safety Boundaries** - Constrains offset to lane lines or drivable area
3. **Adaptive Gating** - Different requirements based on road geometry (lane lines vs open road)
4. **Fail-Safe Defaults** - Conservative behavior when data unavailable
5. **Driver Override** - Instant deactivation on steering/brake input

---

## Architecture

### Data Flow

```
┌────────────────────────────────────────────────────────────────┐
│ MULTI-CAMERA TRACKING PIPELINE                                 │
└────────────────────────────────────────────────────────────────┘

stereod (stereo cameras - frontal)
  ├─> YOLOv8n-seg: Vehicle detection with segmentation masks
  ├─> PP-LiteSeg: Road surface segmentation
  └─> Stereo depth: Accurate 3D positioning
          ↓
      stereoObjects (vehicles, lanes, drivable area)

leftd/rightd (side cameras - adjacent lanes)
  ├─> YOLOv8n-seg: Adjacent lane vehicle detection
  └─> DepthAnything v2: Monocular depth estimation
          ↓
      {left/right}Objects (adjacent lane coverage)

          ↓
┌────────────────────────────────────────────────────────────────┐
│ TRACKING & PREDICTION                                          │
└────────────────────────────────────────────────────────────────┘

trackd (Kalman filter multi-object tracking)
  ├─> Fuses stereo + side camera detections
  ├─> Assigns persistent trackIds
  ├─> Handles occlusions (maintains tracks during brief losses)
  ├─> Predicts future positions
  └─> NO LIMIT on number of tracked objects (vs modelV2's 3 leads)
          ↓
      trackedObjects (unlimited vehicles with persistent IDs)

predictd (trajectory prediction)
  └─> predictedObjects (future trajectories)

          ↓
┌────────────────────────────────────────────────────────────────┐
│ ROAD GEOMETRY EXTRACTION                                       │
└────────────────────────────────────────────────────────────────┘

groundd (road surface analysis)
  ├─> Lane line detection (Hough + road mask constraint)
  ├─> Road edge extraction (PP-LiteSeg + depth fusion)
  ├─> Stop line detection (for TLSC)
  └─> Road surface quality assessment
          ↓
      groundObjects.roadGeometry
          ├─> laneLines: [left, right, ...] (ALL detected lanes, sorted L→R)
          ├─> laneLineConfidence: [0.0-1.0, ...]
          ├─> roadEdges: [left, right] (drivable area boundaries)
          └─> roadEdgeConfidence: 0.0-1.0

          ↓
┌────────────────────────────────────────────────────────────────┐
│ CONVOY CONTROLLER                                              │
└────────────────────────────────────────────────────────────────┘

pathd.StarD.update()
  ├─> Reads trackedObjects (from trackd)
  ├─> Reads groundObjects (from groundd)
  ├─> Reads carState (CAN bus)
  └─> Passes to convoy.update()
          ↓
convoy.ConvoyController.update()
  ├─> Lead selection (_select_lead)
  │   ├─> Prioritize existing trackId (sticky tracking!)
  │   └─> Select best candidate if no existing lead
  ├─> Safety boundaries (compute_safety_boundaries)
  │   ├─> Try lane lines (0.3m margin, conf >= 0.4)
  │   ├─> Fallback to drivable area (0.5m margin, conf >= 0.5)
  │   └─> Default to ±1.5m if no data
  ├─> Offset constraint
  │   └─> constrained_offset = clamp(lead.yRel, right_limit, left_limit)
  ├─> Adaptive gating
  │   ├─> Lane lines: require turn signal for crossing
  │   ├─> Drivable area: require driver torque for large movements
  │   └─> No data: require both signal AND torque
  └─> Rate limiting (0.45 m/s max rate of change)
          ↓
      ConvoyCommand
          ├─> offset: lateral adjustment (meters)
          ├─> active: tracking state
          ├─> lane_change_hint: 'followLeft' | 'followRight' | 'abort' | 'none'
          ├─> requires_signal, requires_torque: gating flags
          └─> lead_track_id: persistent tracking ID

          ↓
pathd applies offset to modelV2 trajectory
          ↓
      enhancedTrajectory → controlsd → steering actuator
```

### Why trackedObjects (Not modelV2)?

**Critical Architectural Decision**: Convoy uses `trackedObjects` from the stereod→trackd pipeline, NOT `modelV2.leadsV3`.

| Aspect | modelV2.leadsV3 ❌ | trackedObjects ✅ |
|--------|-------------------|------------------|
| **Max objects** | 3 leads only | Unlimited |
| **Persistent tracking** | No trackId | Persistent trackId |
| **Lane change tracking** | Loses lead when exiting frontal view | Side cameras maintain tracking |
| **Multi-camera** | Frontal only | Stereo + leftd + rightd |
| **Occlusion handling** | Poor | Kalman prediction maintains tracks |
| **Depth accuracy** | Vision estimation | Stereo depth (high accuracy) |

**Real-world impact**:
```
Scenario: Lead changes from left lane to right lane

modelV2 ❌:
t=0s: Tracking lead in front
t=2s: Lead starts moving right
t=3s: Lead exits frontal camera → LOSES TRACKING
t=4s: Picks up different vehicle in front
Result: Convoy switches to wrong vehicle!

trackedObjects ✅:
t=0s: Tracking lead (trackId=42)
t=2s: Lead starts moving right
t=3s: rightd (side camera) picks up trackId=42
t=4s: trackd maintains trackId=42 via Kalman filter
t=5s: Convoy continues following trackId=42
Result: Successfully follows same vehicle across lane change!
```

---

## Real-World Scenarios

### 1. Highway Multi-Lane Following ✅

**Scenario**: Following a vehicle on a 3-lane highway

**Behavior**:
1. Driver activates convoy behind lead vehicle (trackId=42)
2. Lead changes from center lane to right lane
3. Convoy detects lane change: `lane_change_hint = 'followRight'`
4. **Safety check**: groundd provides lane lines with high confidence (0.85)
5. **Gating**: Requires turn signal (lane lines detected)
6. Driver activates right turn signal
7. Convoy applies lateral offset: 0m → +3.2m (rate-limited)
8. **Boundary constraint**: Offset clamped to right lane boundary (3.0m)
9. Side camera (rightd) maintains tracking as lead moves right
10. Convoy smoothly follows lead into right lane

**Safety guarantees**:
- ✅ Constrained to lane boundaries (won't cross into shoulder)
- ✅ Requires turn signal (driver awareness)
- ✅ Persistent tracking (same vehicle, not random car in target lane)
- ✅ Rate-limited offset (0.45 m/s, smooth transition)

### 2. Construction Zone (Shifted Lanes) ✅

**Scenario**: Construction zone with cones forcing lane shift

**Behavior**:
1. Lead navigates around construction cones
2. groundd detects **no lane lines** (construction zone)
3. groundd provides **drivable area** from PP-LiteSeg (confidence 0.72)
4. Convoy uses drivable area boundaries: left=+2.5m, right=-2.5m
5. **Adaptive gating**: Requires driver torque (no clear lanes)
6. Lead shifts 1.5m left to avoid cones
7. Driver provides steering input (torque confirmation)
8. Convoy applies offset within drivable area boundaries
9. Successfully navigates construction zone

**Safety guarantees**:
- ✅ Uses drivable area (not rigid lane assumptions)
- ✅ Requires driver participation (torque)
- ✅ Wider safety margin (0.5m vs 0.3m for lanes)
- ✅ Adapts to unusual road geometry

### 3. Traffic Jam (Stop-and-Go) ✅

**Scenario**: Dense traffic with frequent stops

**Behavior**:
1. Convoy tracking lead (trackId=42) at 5 m/s
2. Lead brakes → longitudinal_planner handles braking
3. Traffic stops → convoy maintains lateral offset
4. Lead car occludes behind truck → trackd maintains track via prediction
5. Traffic resumes → convoy re-acquires visual on lead
6. trackId=42 preserved throughout (persistent tracking)

**Safety guarantees**:
- ✅ Occlusion handling (Kalman prediction)
- ✅ Longitudinal control separate (ACC handles braking)
- ✅ Hold state (1.5s timeout if lead temporarily lost)

### 4. Lead Exits Highway ⚠️

**Scenario**: Lead takes exit ramp, ego should continue straight

**Behavior**:
1. Convoy tracking lead (trackId=42)
2. Lead signals right and moves toward exit
3. Convoy: `lane_change_hint = 'followRight'`
4. **Driver does NOT activate turn signal**
5. Gating blocks offset: `convoy_blocked = True`
6. Convoy maintains 0 offset (stays in current lane)
7. Lead exits → distance > 60m → lead lost
8. Convoy: `state = HOLD` → `INACTIVE` after 1.5s timeout
9. Driver continues straight on highway

**Safety guarantees**:
- ✅ Requires driver confirmation (turn signal)
- ✅ Won't blindly follow lead off highway
- ✅ Timeout deactivation (1.5s hold)

### 5. Lead Goes Off-Road (CRITICAL) ✅

**Scenario**: Lead vehicle leaves road (emergency, shoulder pull-over)

**Behavior**:
1. Convoy tracking lead at highway speed
2. Lead moves right onto shoulder: yRel = +4.2m
3. groundd provides lane boundaries: right_limit = -3.0m, left_limit = +3.0m
4. **Offset constraint**: `constrained_offset = max(-3.0, min(4.2, 3.0)) = 3.0m`
5. Convoy DOES NOT follow lead off-road
6. Offset limited to lane boundary (3.0m, not 4.2m)
7. Warning logged: `"convoy_safety: Offset constrained! target=4.2m → 3.0m"`
8. Driver sees convoy NOT following lead → intervenes if needed

**Safety guarantees**:
- ✅ CRITICAL: Prevents off-road following
- ✅ Boundary constraint enforced
- ✅ Logged for telemetry review
- ✅ Driver remains in control

### 6. Narrow Road (Rural) ⚠️

**Scenario**: Single-lane rural road with oncoming traffic

**Behavior**:
1. groundd detects **narrow drivable area**: left=+1.8m, right=-1.8m
2. Convoy applies conservative margins (0.5m)
3. **Boundary validation**: width = 3.6m - 1.0m = 2.6m (valid)
4. Lead shifts slightly left to avoid pothole: yRel = +0.8m
5. Convoy follows within boundaries
6. Oncoming traffic detected by stereod → emergency braking (separate system)

**Safety guarantees**:
- ✅ Adapts to narrow roads
- ✅ Validation rejects unrealistic widths (<1.0m)
- ✅ Emergency braking separate from convoy

### 7. Curved Road (Highway On-Ramp) ⚠️

**Scenario**: Following lead through curved on-ramp

**Behavior**:
1. Lead takes on-ramp curve
2. modelV2 provides curved trajectory (base path)
3. Convoy adds lateral offset to modelV2 curve
4. **Issue**: Offset is constant (doesn't adapt to curvature)
5. Result: May track slightly inside/outside of lead's actual path on tight curves

**Limitation**:
- ⚠️ Convoy offset is curve-agnostic (constant lateral shift)
- ⚠️ Works well on straight/gentle curves
- ⚠️ May need refinement for very tight curves (see Improvements section)

### 8. Multiple Leads (Dense Traffic) ✅

**Scenario**: 5+ vehicles in front, need to track specific one

**Behavior**:
1. trackedObjects contains:
   - trackId=10: Car A (50m ahead)
   - trackId=11: Car B (30m ahead, left lane)
   - trackId=12: Car C (20m ahead) ← Selected
   - trackId=13: Car D (15m ahead, right lane)
   - trackId=14: Car E (60m ahead)
2. Convoy selects trackId=12 (closest in criteria)
3. Driver activates convoy → locks to trackId=12
4. Car D (trackId=13) merges in front → distance now 10m
5. Convoy **maintains trackId=12** (existing candidate priority)
6. Continues tracking Car C even though Car D is closer

**Safety guarantees**:
- ✅ Sticky tracking (doesn't switch to closest)
- ✅ No limit on tracked objects (vs modelV2's 3-lead limit)
- ✅ Predictable behavior (won't randomly switch leads)

---

## Safety Boundaries

### Two-Mode Adaptive System

**Mode 1: Lane Lines** (Highest Precision)
```python
Source: groundd.roadGeometry.laneLines
Margin: 0.3m inside lane lines
Min Confidence: 0.4
Width Validation: 1.5m - 6.0m (realistic lane width)

Example:
Lane lines detected at ±2.8m → boundaries = ±2.5m
Convoy offset constrained to [-2.5m, +2.5m]
```

**Mode 2: Drivable Area** (Fallback)
```python
Source: groundd.roadGeometry.roadEdges (PP-LiteSeg)
Margin: 0.5m inside drivable edges
Min Confidence: 0.5
Width Validation: 1.0m - 10.0m (includes wide rural roads)

Example:
Drivable area at ±3.5m → boundaries = ±3.0m
Convoy offset constrained to [-3.0m, +3.0m]
```

**Mode 3: Conservative Default** (Last Resort)
```python
Source: No data available
Boundaries: ±1.5m
Confidence: 0.3

When used:
- groundd not publishing
- Low confidence detections
- Sensor failure
```

### Ego Lane Identification

groundd publishes **ALL detected lanes** (2-4 lanes), sorted left-to-right. Convoy must identify which two lanes bound the ego vehicle.

**Algorithm**:
```python
if num_lanes == 2:
    ego_lane = lanes[0:2]  # [left, right]

elif num_lanes == 3:
    # Could be [LL, L, R] or [L, R, RR]
    # Heuristic: Pick pair closest to vehicle center (x=0)
    avg_01 = (abs(lanes[0].x) + abs(lanes[1].x)) / 2
    avg_12 = (abs(lanes[1].x) + abs(lanes[2].x)) / 2
    ego_lane = lanes[0:2] if avg_01 < avg_12 else lanes[1:3]

elif num_lanes >= 4:
    # [LL, L, R, RR, ...]
    # Ego lane is always center two
    mid = num_lanes // 2
    ego_lane = lanes[mid-1:mid+1]
```

**Validation**:
1. Check finite values
2. Validate left > right (not inverted)
3. Check realistic width (1.5-6.0m for lanes, 1.0-10.0m for drivable)
4. Minimum confidence threshold

**Fallback**: If validation fails → next mode (drivable area → default)

---

## Lead Tracking

### Selection Algorithm

**Priority Order**:
1. **Existing lead** (by trackId) - Sticky tracking
2. **Closest candidate** (meeting criteria)

**Candidate Criteria**:
```python
def _is_candidate(obj):
    distance: 4m - 60m  # Not too close, not too far
    lateral: ±4.0m      # Within reasonable offset
    probability: >= 0.45 # Confident detection
    return all_criteria_met
```

**Selection Logic**:
```python
def _select_lead(tracked_objects):
    # Priority 1: Existing lead (sticky)
    for obj in tracked_objects:
        if obj.trackId == self._lead_track_id:
            return obj  # Found existing lead!

    # Priority 2: Closest candidate
    best = None
    min_dist = inf
    for obj in tracked_objects:
        if _is_candidate(obj) and obj.dRel < min_dist:
            best = obj
            min_dist = obj.dRel

    return best
```

**Benefits**:
- ✅ **Sticky tracking**: Won't switch to closer vehicle that cuts in
- ✅ **Multi-camera coverage**: trackd fuses stereo + side cameras
- ✅ **Occlusion handling**: Kalman filter predicts during brief losses
- ✅ **Unlimited tracking**: No 3-lead limit (vs modelV2)

### Hold State (Temporary Loss)

```
Lead detected → TRACKING
Lead lost (occlusion/brief loss) → HOLD (1.5s timeout)
    ├─> Lead re-acquired → TRACKING
    └─> Timeout expires → INACTIVE
```

**Purpose**: Prevents deactivation during brief occlusions (truck passing between ego and lead, underpasses, etc.)

---

## State Machine

```
┌──────────┐
│ INACTIVE │ ◄─────────────────────────┐
└──────────┘                           │
     │                                 │
     │ Button press                    │
     │ + can_arm()                     │
     ▼                                 │
┌──────────┐                           │
│  ARMING  │ (1.0s timeout)            │
└──────────┘                           │
     │                                 │
     │ Lead detected                   │
     │                                 │
     ▼                                 │
┌──────────┐                           │
│ TRACKING │ ◄─────────┐               │
└──────────┘           │               │
     │                 │               │
     │ Lead lost       │ Lead          │
     │                 │ re-acquired   │
     ▼                 │               │
┌──────────┐           │               │
│   HOLD   │ ──────────┘               │
└──────────┘ (1.5s timeout)            │
     │                                 │
     │ Timeout                         │
     │ Button press                    │
     │ Driver override                 │
     └─────────────────────────────────┘
```

### State Transitions

**INACTIVE → ARMING**:
- Trigger: Button press (convoy button or altButton2)
- Conditions: `can_arm()` checks:
  - Cruise control enabled
  - No brake/gas pressed
  - Speed >= 1.0 m/s
  - Feature enabled (EPConvoyEnabled param)

**ARMING → TRACKING**:
- Trigger: Lead detected (within criteria)
- Timeout: 1.0s (if no lead found → INACTIVE)

**TRACKING → HOLD**:
- Trigger: Lead lost (doesn't meet criteria anymore)
- Maintains offset for 1.5s

**HOLD → TRACKING**:
- Trigger: Lead re-acquired (same or new trackId)

**HOLD → INACTIVE**:
- Trigger: Timeout (1.5s without lead)

**Any → INACTIVE**:
- Trigger: Button press (manual cancel)
- Trigger: Driver override (steering torque > 1.5 Nm, brake, cruise disabled)
- Trigger: Feature disabled

---

## Gating System

### Adaptive Gating (Based on Road Geometry)

**Lane Lines Detected**:
```python
# Clear lane structure exists
requires_signal = (abs(offset) > 0.8 * lane_width)  # Crossing lane
requires_torque = False  # Trust lane lines
```

**Drivable Area Only** (No Lane Lines):
```python
# No clear lane structure (construction, rural, etc.)
requires_signal = False  # No lanes to "cross"
requires_torque = (abs(offset) > 1.0m)  # Significant movement needs driver
```

**No Data** (Conservative Fallback):
```python
# Sensor failure or low confidence
requires_signal = True  # Maximum safety
requires_torque = True
```

### Lane Change Gate

Uses `evaluate_lane_change_gate()` from `lane_change.py`:

**Checks**:
1. **Turn signal confirmation** (if required)
2. **Driver torque confirmation** (if required)
3. **Blind spot safety** (predicted objects in target lane)
4. **Speed check** (minimum speed for lane changes)

**Blocking Conditions**:
- Blind spot occupied (predictedObjects in target path)
- Missing turn signal (when lane lines detected)
- Missing driver torque (when drivable area only)
- Speed too low

### Offset Application

```python
# Compute offset
if active:
    tgt = lead.yRel
    constrained = clamp(tgt, right_limit, left_limit)  # Safety boundary
    rate_limited = smooth(constrained, 0.45 m/s)       # Smooth transition

    # Check gate
    if blocked:
        offset = 0.0  # Don't apply if gated
    else:
        offset = rate_limited
else:
    offset = 0.0
```

---

## Edge Cases

### 1. Lane Line Confidence Drops Mid-Tracking

**Scenario**: Clear highway → construction zone (lane lines fade)

**Behavior**:
1. Mode 1 (lane lines, conf=0.85) → offset = ±2.5m
2. Construction zone → lane line confidence drops to 0.35
3. **Validation fails** (conf < 0.4 threshold)
4. **Automatic fallback** to Mode 2 (drivable area)
5. Drivable area detected (conf=0.68) → offset = ±3.0m
6. **Adaptive gating**: Switch from "turn signal" to "driver torque"
7. Continue tracking with wider boundaries

**Safety**:
- ✅ Seamless mode transition
- ✅ No deactivation
- ✅ More conservative gating (requires torque)

### 2. Lead Rapidly Oscillates (Drunk/Distracted Driver)

**Scenario**: Lead weaving ±1.5m with 0.5Hz frequency

**Behavior**:
1. Lead yRel oscillates: 0 → +1.5m → 0 → -1.5m → 0
2. Convoy offset target follows: 0 → +1.5m → 0 → -1.5m → 0
3. **Rate limiting** smooths response: 0 → +0.45m → +0.9m → +0.45m → 0
4. Convoy oscillates ±0.9m (not ±1.5m)
5. **Result**: Smoother than lead, but still oscillates

**Limitation**:
- ⚠️ Will follow lead's weaving (no low-pass filtering beyond rate limit)
- ⚠️ Driver may need to override if lead behavior is erratic

**Potential Fix**: Add low-pass filter to offset target (see Improvements)

### 3. Multiple Lane Changes in Quick Succession

**Scenario**: Lead changes left → right → left in 10 seconds

**Behavior**:
1. Lead moves left: hint = 'followLeft'
2. Driver activates left signal → gate clears
3. Convoy starts following left
4. Lead immediately moves right: hint = 'abort' → 'followRight'
5. Convoy: abort signal for 0.5s
6. Driver must activate right signal
7. If driver doesn't signal → offset blocked at 0

**Safety**:
- ✅ Requires driver re-confirmation for each lane change
- ✅ Abort period prevents automatic following of rapid changes

### 4. trackId Handoff (Lead Vehicle Swapped)

**Scenario**: trackd loses track, assigns new trackId to same physical vehicle

**Behavior**:
1. Tracking trackId=42 (Car A)
2. Brief occlusion → trackd confidence drops
3. trackd drops trackId=42, assigns trackId=58 to same car
4. Convoy: `existing_candidate = None` (trackId changed)
5. Convoy: selects trackId=58 as `best_candidate` (closest)
6. **Hold state avoided** (new trackId found immediately)
7. Smooth transition to trackId=58

**Safety**:
- ✅ Sticky tracking by trackId
- ✅ Fallback to proximity if trackId lost
- ⚠️ May briefly hold if timing aligns poorly

### 5. Lead Suddenly Brakes (Emergency)

**Scenario**: Lead hard brakes, distance drops rapidly

**Behavior**:
1. Convoy tracking lead at 60m, 25 m/s
2. Lead brakes hard → distance drops to 20m
3. **Longitudinal control** (ACC/longitudinal_planner) handles braking
4. **Convoy lateral offset unaffected** (independent systems)
5. Both systems run in parallel

**Separation of Concerns**:
- ✅ Convoy: Lateral offset only
- ✅ ACC: Longitudinal control
- ✅ No coupling between systems

### 6. Sensor Failure (groundd Stops Publishing)

**Scenario**: groundd daemon crashes or camera failure

**Behavior**:
1. Convoy tracking with lane line boundaries
2. groundd stops publishing → `ground_objects = None`
3. **Automatic fallback** to Mode 3 (default ±1.5m)
4. **Conservative gating**: requires signal AND torque
5. Continue tracking with very conservative boundaries
6. Warning logged every 5s

**Safety**:
- ✅ Fail-safe to most conservative mode
- ✅ Doesn't crash or deactivate
- ✅ Telemetry alerts of degraded mode

### 7. Lead Enters Tunnel (Depth Unreliable)

**Scenario**: Stereo depth quality drops in low-light tunnel

**Behavior**:
1. Tunnel entrance → lighting changes drastically
2. Stereo depth confidence may drop
3. trackd still maintains track via **prediction** (Kalman filter)
4. Lead yRel from last known position + velocity prediction
5. Convoy continues with **predicted offset**
6. Tunnel exit → depth re-acquires → tracking resumes

**Safety**:
- ✅ Kalman prediction bridges brief quality drops
- ⚠️ Extended tunnel (>2-3s) may trigger HOLD state
- ✅ Driver can override if behavior seems wrong

---

## Limitations & Mitigations

### Limitation 1: Curve-Agnostic Offset ⚠️

**Issue**: Convoy applies constant lateral offset, doesn't adapt to curve radius

**Example**:
```
Straight road:
Lead at yRel=+2.0m → Convoy at +2.0m ✅ (parallel)

Tight right curve:
Lead at yRel=+2.0m (outside of curve)
Convoy at +2.0m (actually inside lead's path due to curve) ⚠️
```

**Mitigation**:
- Use on gentle curves and straights primarily
- Driver supervision required
- modelV2 trajectory handles curve (base path is curved)
- Offset is added to curved path, not straight line

**Potential Fix**: Curve-aware offset scaling (see Improvements)

### Limitation 2: Lead Behavior Not Validated ⚠️

**Issue**: Convoy will follow lead's lateral position without questioning if it's reasonable

**Example**:
- Lead swerves to avoid debris → Convoy follows swerve
- Lead is drunk and weaving → Convoy weaves (dampened by rate limit)
- Lead goes onto shoulder → Convoy constrained by boundaries (SAFE)

**Mitigation**:
- Safety boundaries prevent off-road following ✅
- Rate limiting reduces rapid oscillations
- Driver can override instantly

**Potential Fix**: Lead behavior validation (detect erratic movement, see Improvements)

### Limitation 3: Single Lead Only

**Issue**: Can only track one lead at a time, can't coordinate multi-vehicle platoons

**Example**:
- Lead A and Lead B coordinate lane change together
- Convoy only tracks Lead A
- May not anticipate Lead B's movement

**Mitigation**:
- Single-lead tracking is sufficient for driver assistance
- Multi-vehicle platoons rare in practice

**Potential Fix**: V2V communication for true platooning (future feature)

### Limitation 4: No Predictive Lane Change

**Issue**: Reactive to lead's movement, not predictive of lead's intent

**Example**:
- Lead activates turn signal 3s before moving
- Convoy waits until lead actually moves before responding
- Results in delayed response

**Mitigation**:
- Rate limiting (0.45 m/s) allows smooth catch-up
- Safety boundaries prevent overshoot

**Potential Fix**: Monitor lead's turn signals (requires additional detection, see Improvements)

### Limitation 5: Weather/Visibility

**Issue**: Stereo depth and lane detection degrade in rain, fog, snow

**Behavior**:
- Lane line confidence drops → fallback to drivable area
- Drivable area confidence drops → fallback to default
- Very poor visibility → driver must take over

**Mitigation**:
- Graceful degradation through fallback modes ✅
- Conservative defaults when sensor quality poor ✅
- Driver supervision required ✅

### Limitation 6: Road Edge Cases

**Not Handled Well**:
- Unmarked dirt roads (no lanes, poor segmentation)
- Parking lots (no clear structure)
- Roundabouts (complex geometry)
- Intersections (multiple valid paths)

**Recommendation**: Deactivate convoy in these scenarios (driver responsibility)

---

## Potential Improvements

### 1. Curve-Aware Offset Scaling

**Current**: Offset is constant (lateral shift perpendicular to heading)

**Proposed**: Scale offset based on curve radius

```python
# Get curve radius from modelV2.orientation or dedicated estimator
curve_radius = estimate_curve_radius(modelV2.orientation)

if curve_radius < 100m:  # Tight curve
    # On tight curve, inside track needs less offset than outside
    # Determine if we're on inside or outside of curve
    if is_outside_of_curve(lead.yRel, curve_direction):
        offset_scale = 1.0  # Full offset (lead on outside)
    else:
        offset_scale = 0.7  # Reduced offset (lead on inside, we're outside)
else:
    offset_scale = 1.0  # Straight or gentle curve

final_offset = lead.yRel * offset_scale
```

**Benefit**: Better tracking through curves, more natural following

**Complexity**: Medium (need curve radius estimation)

### 2. Low-Pass Filter on Offset Target

**Current**: Rate limiter smooths offset change rate

**Issue**: Doesn't filter high-frequency oscillations from lead

**Proposed**: Add exponential moving average

```python
# Low-pass filter (exponential moving average)
ALPHA = 0.3  # Smoothing factor (0=smooth, 1=instant)

filtered_target = ALPHA * lead.yRel + (1 - ALPHA) * self._last_filtered_target
self._last_filtered_target = filtered_target

# Then apply rate limiting to filtered target
self._rate_limit_offset(filtered_target, dt)
```

**Benefit**: Smooths out lead's erratic weaving, more comfortable ride

**Complexity**: Low

### 3. Lead Behavior Validation

**Current**: Blindly follows lead's lateral position (within boundaries)

**Proposed**: Detect and reject erratic lead behavior

```python
def _validate_lead_behavior(self, lead_y_history):
    # Check for excessive oscillation
    if has_high_frequency_oscillation(lead_y_history, freq_threshold=0.5):
        return False  # Reject erratic lead

    # Check for unrealistic acceleration
    lateral_accel = compute_lateral_accel(lead_y_history)
    if abs(lateral_accel) > 2.0:  # m/s² (car can't accelerate this fast laterally)
        return False  # Reject unrealistic movement

    return True

# In update():
if not _validate_lead_behavior(self._lead_y_history):
    # Freeze offset or deactivate
    cloudlog.warning("convoy: Lead behavior erratic, freezing offset")
    target_offset = self._current_offset  # Hold current position
```

**Benefit**: Prevents following drunk/distracted drivers' erratic movements

**Complexity**: Medium (need behavior history tracking)

### 4. Multi-Hypothesis Lead Tracking

**Current**: Single lead selection

**Proposed**: Track multiple hypothesis, switch if primary lead intent changes

```python
# Track top 3 candidates
candidates = [
    (trackId=42, distance=20m, yRel=0.5m, score=0.95),  # Primary
    (trackId=43, distance=25m, yRel=-1.2m, score=0.82), # Backup left
    (trackId=44, distance=22m, yRel=2.1m, score=0.78),  # Backup right
]

# If primary changes lane and backup is better aligned:
if primary.yRel > 3.0 and backup.yRel < 1.0:
    # Switch to backup (stay in original lane)
    self._lead_track_id = backup.trackId
```

**Benefit**: Smarter lead selection in dense traffic

**Complexity**: High

### 5. Lead Turn Signal Detection

**Current**: Reactive (wait for lead to move)

**Proposed**: Detect lead's turn signals, anticipate lane change

```python
# Add turn signal detection to YOLO or dedicated classifier
lead_blinker_left = detect_turn_signal(lead_object, direction='left')

if lead_blinker_left and not lead_actually_moving_yet:
    # Pre-arm lane change
    self._lane_hint = 'followLeft_pending'
    # Notify driver with UI hint

# When lead actually moves:
if lead.yRel > LANE_CHANGE_THRESHOLD:
    self._lane_hint = 'followLeft'  # Activate
```

**Benefit**: Smoother, more anticipatory following

**Complexity**: High (requires turn signal detection model)

### 6. Confidence-Based Offset Scaling

**Current**: Binary confidence threshold (use boundary or fallback)

**Proposed**: Scale offset based on detection confidence

```python
# Scale offset conservatism based on confidence
if safety_boundary.confidence > 0.8:
    safety_scale = 1.0  # Full offset allowed
elif safety_boundary.confidence > 0.6:
    safety_scale = 0.8  # 80% of boundary
elif safety_boundary.confidence > 0.4:
    safety_scale = 0.6  # 60% of boundary
else:
    safety_scale = 0.4  # Very conservative

scaled_limit = safety_boundary.left_limit * safety_scale
```

**Benefit**: Graceful degradation, less binary behavior

**Complexity**: Low

### 7. V2V Integration (Future)

**Proposed**: Receive lead vehicle's planned trajectory via V2V

```python
# If V2V available:
if lead_v2v_data:
    planned_trajectory = lead_v2v_data.planned_path
    # Use planned trajectory instead of reactive position
    # Enables true platooning with predictive following
```

**Benefit**: Predictive following, smoother, safer

**Complexity**: Very high (requires V2V infrastructure)

---

## Testing Strategy

### Unit Tests ✅ (Implemented)
- 26 tests, 100% coverage
- Lane boundary extraction (all scenarios)
- Drivable area extraction
- Boundary computation fallbacks
- Offset constraint logic
- Critical scenario: lead goes off-road

### Integration Tests (Recommended)

**Test 1: Highway Lane Change Following**
```
Setup: Straight 3-lane highway, clear lane lines
Actions:
  1. Activate convoy behind lead
  2. Lead changes left lane → right lane
  3. Driver activates turn signal
Expected:
  - Convoy follows with smooth offset transition
  - trackId maintained across lane change
  - Side camera provides continuous tracking
```

**Test 2: Construction Zone Navigation**
```
Setup: Construction zone, cones, no lane lines
Actions:
  1. Activate convoy behind lead
  2. Lead navigates around cones (offset +2m)
  3. Driver provides steering torque
Expected:
  - Drivable area boundaries used
  - Gating requires torque (not turn signal)
  - Offset constrained to drivable area
```

**Test 3: Lead Goes Off-Road**
```
Setup: Highway with clear lane lines
Actions:
  1. Activate convoy behind lead
  2. Lead exits onto shoulder (yRel > 4m)
Expected:
  - Offset constrained to lane boundary (~3m)
  - Warning logged
  - Convoy does NOT follow lead off-road
```

**Test 4: Sensor Failure Recovery**
```
Setup: Highway, groundd publishing
Actions:
  1. Activate convoy
  2. Kill groundd daemon
  3. Observe fallback behavior
Expected:
  - Fallback to default boundaries (±1.5m)
  - Conservative gating (signal + torque)
  - No crash, continue tracking
```

### Real-World Validation

**Telemetry Metrics**:
- Constraint frequency (how often offset limited?)
- Boundary source distribution (lane_lines vs drivable vs default)
- Average confidence levels
- trackId stability (how often does trackId change?)
- Hold state frequency (temporary losses)
- Deactivation reasons (user cancel vs timeout vs override)

**Driver Feedback**:
- Comfort (is following smooth?)
- Safety (any close calls?)
- Usefulness (does it help in traffic?)
- Trust (confident in system?)

---

## Summary

### Strengths ✅
1. **Persistent tracking** - trackedObjects with unlimited capacity, sticky trackId
2. **Multi-camera coverage** - Stereo + side cameras maintain tracking across lane changes
3. **Adaptive safety** - Two-mode boundaries (lane lines → drivable area → default)
4. **Graceful degradation** - Fallback modes for sensor failure
5. **Driver-centric** - Requires confirmation (signals/torque), instant override
6. **Well-tested** - 26 unit tests, critical scenarios covered

### Known Limitations ⚠️
1. **Curve-agnostic** - Constant offset, doesn't adapt to curve radius
2. **Reactive** - Follows lead's movement, not predictive of intent
3. **Single lead** - Can't coordinate multi-vehicle platoons
4. **Weather-sensitive** - Degrades in poor visibility (like all vision systems)
5. **Road type limits** - Not ideal for parking lots, roundabouts, intersections

### Deployment Readiness ✅
- **Production ready** for highway and clear road scenarios
- **Requires driver supervision** (as designed)
- **Graceful failure modes** prevent dangerous behavior
- **Telemetry in place** for real-world validation

### Recommended Next Steps
1. **Real-world testing** - Collect telemetry on highway drives
2. **Low-pass filter** - Implement offset smoothing (Improvement #2)
3. **Curve awareness** - Add curve-based offset scaling (Improvement #1)
4. **UI integration** - Display convoy status, boundaries, gating requirements
5. **Long-term** - Monitor crash data, driver feedback, edge case frequency

---

**End of Design Document**
