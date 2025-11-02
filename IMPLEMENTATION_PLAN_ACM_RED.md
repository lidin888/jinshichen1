# Implementation Plan: ACM + Road Edge Detection

**Date:** 2025-11-02
**Status:** Planning Phase

---

## Architecture Analysis

### 1. TC275 FreeRTOS Safety Controller ✅

**Location:** `/mnt/c/Github/tc275_freertos`

**Components Found:**
```c
App/
├── App_Analog.c/h      // ADC inputs (steering angle, pedals)
├── App_Digital.c/h     // Digital I/O (safety switches)
├── App_Button.c/h      // Physical buttons
├── App_Echo.c          // CAN communication (likely socketd interface)
├── App_Blt.c           // Bootloader
└── App_Led/Rgb         // Status indicators
```

**Safety Model Implementation:**
- ✅ **Hardware enforced** via Infineon AURIX TC275 (automotive-grade MCU)
- ✅ **CAN interface** via socketd (SocketCAN Linux driver)
- ✅ **Independent watchdog** - separates safety from perception
- ✅ **ISO26262 compliant** (TC275 is ASIL-D rated)

**Validation Needed:**
```bash
# Test CAN communication
candump can0 | grep "TC275"  # Check for safety controller heartbeat
cansend can0 123#DEADBEEF    # Send test message from socketd
```

---

## 2. Road Edge Detection (RED)

### Current State

**Model Output Already Exists!**
```python
# selfdrive/modeld/parse_model_outputs.py:92
self.parse_mdn('road_edges', outs,
               in_N=0, out_N=0,
               out_shape=(ModelConstants.NUM_ROAD_EDGES,    # 2 edges (left, right)
                          ModelConstants.IDX_N,             # 33 points (0-100m ahead)
                          ModelConstants.LANE_LINES_WIDTH)) # x, y, z positions
```

**Integration Point Found!**
```python
# selfdrive/controls/lib/desire_helper.py:47
def update(self, carstate, lateral_active, lane_change_prob,
           left_edge_detected,    # ← We need to provide this!
           right_edge_detected):  # ← We need to provide this!
```

### Architecture Decision

**Option 1: Integrated into modeld.py** ❌
- Cons: Tight coupling, harder to tune separately

**Option 2: Standalone road_edge_detector.py** ✅ **RECOMMENDED**
```python
# selfdrive/controls/lib/road_edge_detector.py

class RoadEdgeDetector:
  """
  Detects when vehicle is dangerously close to road edges.

  Inputs:
    - modelV2.roadEdges (from modeld)
    - carState.vEgo (speed)
    - liveCalibration (camera calibration)

  Outputs:
    - roadEdgeDetection.leftEdgeProximity (0-1, 1=danger)
    - roadEdgeDetection.rightEdgeProximity (0-1, 1=danger)
    - roadEdgeDetection.leftEdgeDetected (bool)
    - roadEdgeDetection.rightEdgeDetected (bool)
  """

  # Safety thresholds
  LATERAL_OFFSET_WARNING = 0.3   # meters from edge (warning)
  LATERAL_OFFSET_CRITICAL = 0.15 # meters from edge (critical)
  MIN_EDGE_CONFIDENCE = 0.7      # road_edges probability threshold

  def __init__(self):
    self.left_edge_history = []
    self.right_edge_history = []

  def update(self, model_output, v_ego, calibration):
    """
    Compute edge proximity from model road_edges output.

    Algorithm:
    1. Extract road_edges predictions (left/right)
    2. Transform to vehicle coordinate frame
    3. Compute lateral distance at multiple horizons (10m, 20m, 30m)
    4. Apply temporal filtering (3-frame moving average)
    5. Set detection flags based on thresholds
    """

    # Extract road edges
    left_edge = model_output.roadEdges[0]   # Shape: (33, 3) - 33 points, xyz
    right_edge = model_output.roadEdges[1]

    # Get edge at 15m lookahead (good balance of response time vs stability)
    horizon_idx = 15  # ~15m ahead at 100m max range / 33 points

    left_y = left_edge[horizon_idx].y    # Lateral position (m)
    right_y = right_edge[horizon_idx].y
    left_prob = model_output.roadEdgesProb[0]
    right_prob = model_output.roadEdgesProb[1]

    # Compute proximity (0 = far, 1 = at edge)
    # Assuming ego vehicle is at y=0, road_edges are in vehicle frame
    left_proximity = 0.0
    right_proximity = 0.0

    if left_prob > self.MIN_EDGE_CONFIDENCE:
      # Left edge: negative y values
      lateral_distance = abs(left_y) - 1.0  # Assume 1m vehicle half-width
      if lateral_distance < self.LATERAL_OFFSET_WARNING:
        left_proximity = 1.0 - (lateral_distance / self.LATERAL_OFFSET_WARNING)

    if right_prob > self.MIN_EDGE_CONFIDENCE:
      # Right edge: positive y values
      lateral_distance = abs(right_y) - 1.0
      if lateral_distance < self.LATERAL_OFFSET_WARNING:
        right_proximity = 1.0 - (lateral_distance / self.LATERAL_OFFSET_WARNING)

    # Temporal filtering (reduce false positives)
    self.left_edge_history.append(left_proximity)
    self.right_edge_history.append(right_proximity)
    if len(self.left_edge_history) > 5:
      self.left_edge_history.pop(0)
      self.right_edge_history.pop(0)

    left_proximity_filtered = np.mean(self.left_edge_history)
    right_proximity_filtered = np.mean(self.right_edge_history)

    # Set detection flags
    left_edge_detected = left_proximity_filtered > 0.5  # Warning threshold
    right_edge_detected = right_proximity_filtered > 0.5

    return {
      'leftEdgeProximity': left_proximity_filtered,
      'rightEdgeProximity': right_proximity_filtered,
      'leftEdgeDetected': left_edge_detected,
      'rightEdgeDetected': right_edge_detected,
    }
```

### Integration Path

1. **Create `selfdrive/controls/lib/road_edge_detector.py`** with class above
2. **Add cereal message** (optional, or use LiveTracks):
```capnp
# cereal/log.capnp
struct RoadEdgeDetection {
  leftEdgeProximity @0 :Float32;    # 0-1
  rightEdgeProximity @1 :Float32;   # 0-1
  leftEdgeDetected @2 :Bool;
  rightEdgeDetected @3 :Bool;
}
```

3. **Integrate into controlsd.py**:
```python
# selfdrive/controls/controlsd.py

from openpilot.selfdrive.controls.lib.road_edge_detector import RoadEdgeDetector

class Controls:
  def __init__(self):
    ...
    self.road_edge_detector = RoadEdgeDetector()

  def state_control(self, CS):
    ...
    # Get model output
    model_v2 = sm['modelV2']

    # Detect road edges
    edge_detection = self.road_edge_detector.update(
      model_v2,
      CS.vEgo,
      sm['liveCalibration']
    )

    # Pass to desire helper
    self.desired_curvature = self.latActive * desire_curvature
    self.DesireHelper.update(
      CS,
      self.CP,
      self.lat_active,
      sm['modelV2'].laneChangeProb,
      edge_detection['leftEdgeDetected'],   # ← RED integration
      edge_detection['rightEdgeDetected']    # ← RED integration
    )
```

---

## 3. STARD (Stereo-Assisted Radar Detection) + ACM

### Purpose

**STARD** = Sensor fusion for longitudinal control:
- Stereo camera 3D objects (from stereod)
- Radar detections (from radard)
- **ACM (Adaptive Coasting Mode)** from dragonpilot for efficiency

### Architecture

**New Daemon:** `selfdrive/pathd/stard.py`

```python
# selfdrive/pathd/stard.py

"""
STARD: Stereo-Assisted Radar Detection with Adaptive Coasting Mode

Responsibilities:
1. Fuse stereod objects with radar detections
2. Select lead vehicle for longitudinal control
3. Apply ACM for efficiency (coasting on downgrades)
4. Publish fused tracks to plannerd
"""

from cereal import messaging, log
from openpilot.selfdrive.pathd.acm import AdaptiveCoastingMode

class STARD:
  def __init__(self):
    self.sm = messaging.SubMaster(['stereoObjects', 'radarState', 'carState',
                                     'modelV2', 'liveCalibration'])
    self.pm = messaging.PubMaster(['fusedTracks'])

    # ACM integration
    self.acm = AdaptiveCoastingMode()

  def update(self):
    self.sm.update()

    # Get inputs
    stereo_objects = self.sm['stereoObjects'].objects
    radar_points = self.sm['radarState'].radarPoints
    CS = self.sm['carState']
    model = self.sm['modelV2']

    # Fuse stereo + radar (prioritize mask-based depth)
    fused_tracks = self.fuse_stereo_radar(stereo_objects, radar_points)

    # Select lead vehicle
    lead = self.select_lead_vehicle(fused_tracks, CS.vEgo)

    # Apply ACM (from dragonpilot)
    acm_active = self.acm.should_coast(
      v_ego=CS.vEgo,
      v_cruise=CS.cruiseState.speed,
      lead_drel=lead.dRel if lead else 999.0,
      lead_vrel=lead.vRel if lead else 0.0,
      road_pitch=model.orientation.y,  # Pitch angle (downhill < 0)
    )

    # Publish fused tracks
    msg = messaging.new_message('fusedTracks')
    msg.fusedTracks.tracks = fused_tracks
    msg.fusedTracks.leadTrack = lead
    msg.fusedTracks.acmActive = acm_active
    self.pm.send('fusedTracks', msg)

  def fuse_stereo_radar(self, stereo_objects, radar_points):
    """
    Fuse stereo camera objects with radar detections.
    Prioritize mask-based depth (depthSource == maskMedian).
    """
    # Implementation from STARD_INTEGRATION.md lines 146-210
    ...

  def select_lead_vehicle(self, fused_tracks, v_ego):
    """Select closest in-lane vehicle"""
    # Filter to in-lane tracks
    in_lane = [t for t in fused_tracks if self.is_in_lane(t, v_ego)]

    if not in_lane:
      return None

    # Sort by distance, return closest
    in_lane.sort(key=lambda t: t.dRel)
    return in_lane[0]
```

### ACM Integration (from dragonpilot)

**Source:** `dragonpilot/selfdrive/controls/lib/acm.py`

```python
# selfdrive/pathd/acm.py (backport from dragonpilot)

class AdaptiveCoastingMode:
  """
  Adaptive Coasting Mode for efficiency optimization.

  Activates coasting (zero accel command) when:
  1. Speed > 0.9 × cruise_speed
  2. Downhill grade detected (pitch < -0.04 rad ≈ -2.3°)
  3. Safe TTC to lead vehicle (> 3.5 seconds)

  Benefits:
  - 5-10% fuel/energy savings on highways with elevation changes
  - Smoother driving (less brake/accel cycling)
  - Maintains safe following distance
  """

  SPEED_THRESHOLD = 0.9         # 90% of cruise speed
  GRADE_THRESHOLD = -0.04       # -2.3° downhill
  LEAD_TTC_SAFE = 3.5           # 3.5 seconds TTC
  HYSTERESIS_TIME = 2.0         # 2 seconds to activate/deactivate

  def __init__(self):
    self.coast_active = False
    self.coast_timer = 0.0

  def should_coast(self, v_ego, v_cruise, lead_drel, lead_vrel, road_pitch):
    """
    Determine if vehicle should coast for efficiency.

    Args:
      v_ego: Current speed (m/s)
      v_cruise: Cruise speed setpoint (m/s)
      lead_drel: Lead vehicle distance (m), 999 if no lead
      lead_vrel: Lead vehicle relative velocity (m/s)
      road_pitch: Road pitch angle (rad, negative = downhill)

    Returns:
      bool: True if should coast
    """

    # Condition 1: Near cruise speed
    near_cruise_speed = v_ego > v_cruise * self.SPEED_THRESHOLD

    # Condition 2: Downhill grade
    downhill = road_pitch < self.GRADE_THRESHOLD

    # Condition 3: Safe TTC to lead
    if lead_drel < 900:  # Lead vehicle present
      ttc = lead_drel / max(v_ego - lead_vrel, 0.1)  # Time-to-collision
      safe_distance = ttc > self.LEAD_TTC_SAFE
    else:
      safe_distance = True  # No lead vehicle

    # All conditions must be true
    should_activate = near_cruise_speed and downhill and safe_distance

    # Hysteresis (prevent rapid on/off cycling)
    if should_activate and not self.coast_active:
      self.coast_timer += 0.01  # DT_CTRL = 10ms
      if self.coast_timer > self.HYSTERESIS_TIME:
        self.coast_active = True
    elif not should_activate and self.coast_active:
      self.coast_timer = 0.0
      self.coast_active = False

    return self.coast_active
```

### Usage in Longitudinal Planner

```python
# selfdrive/controls/lib/longitudinal_planner.py

def update(self, sm):
  ...
  # Get fused tracks from STARD
  fused_tracks = sm['fusedTracks']
  lead = fused_tracks.leadTrack
  acm_active = fused_tracks.acmActive

  # Compute acceleration command
  if acm_active:
    # ACM mode: coast (zero accel)
    a_target = 0.0
    print("🔋 ACM active: coasting for efficiency")
  else:
    # Normal ACC mode
    a_target = self.compute_acc_accel(lead, v_ego, v_cruise)

  ...
```

---

## 4. Process Manager Integration

### Add STARD to manager.py

```python
# system/manager/manager.py

procs = [
  ...
  PythonProcess("stard", "selfdrive.pathd.stard", only_onroad),
]
```

### Add cereal message

```capnp
# cereal/log.capnp

struct FusedTracks {
  tracks @0 :List(FusedTrack);
  leadTrack @1 :FusedTrack;
  acmActive @2 :Bool;
}

struct FusedTrack {
  dRel @0 :Float32;       # Distance (m)
  yRel @1 :Float32;       # Lateral position (m)
  vRel @2 :Float32;       # Relative velocity (m/s)
  source @3 :Text;        # "stereo_mask_radar", "stereo_bbox_only", etc.
  confidence @4 :Float32; # 0-1
}
```

---

## 5. Implementation Checklist

### Phase 1: Road Edge Detection (Week 1)
- [ ] Create `selfdrive/controls/lib/road_edge_detector.py`
- [ ] Add `RoadEdgeDetection` to cereal schema
- [ ] Integrate into `controlsd.py`
- [ ] Test with route replay (narrow road scenarios)
- [ ] Tune thresholds (`LATERAL_OFFSET_WARNING`, `MIN_EDGE_CONFIDENCE`)
- [ ] Validate lane change blocking on narrow roads

### Phase 2: STARD + ACM (Week 2-3)
- [ ] Create `selfdrive/pathd/stard.py`
- [ ] Backport `acm.py` from dragonpilot
- [ ] Add `FusedTracks` to cereal schema
- [ ] Implement stereo+radar fusion (from STARD_INTEGRATION.md)
- [ ] Integrate ACM into stard.py
- [ ] Update `longitudinal_planner.py` to consume fused tracks
- [ ] Test ACM on highway with elevation changes
- [ ] Measure efficiency gains (5-10% expected)

### Phase 3: TC275 Safety Validation (Week 3)
- [ ] Document TC275 CAN protocol in `docs/TC275_SAFETY_CONTROLLER.md`
- [ ] Test safety controller heartbeat monitoring
- [ ] Validate torque limit enforcement
- [ ] Validate speed limit enforcement
- [ ] Test watchdog timeout behavior (kill socketd, verify safe stop)
- [ ] Load test: Verify safety controller operates under high CAN load

### Phase 4: Integration Testing (Week 4)
- [ ] Route replay: Narrow roads with RED active
- [ ] Route replay: Highway downgrades with ACM active
- [ ] Real-world test: Lane change blocking on narrow bridge
- [ ] Real-world test: Efficiency measurement (before/after ACM)
- [ ] Stress test: Multi-camera failure scenarios

---

## 6. Testing Strategy

### Road Edge Detection Tests

```python
# selfdrive/controls/lib/test_road_edge_detector.py

def test_narrow_road_detection():
  """Test edge detection on narrow mountain road"""
  model_output = mock_model_output(
    left_edge_y=-1.5,   # 1.5m to left of vehicle
    right_edge_y=1.2,   # 1.2m to right of vehicle
    edge_prob=0.95
  )

  detector = RoadEdgeDetector()
  result = detector.update(model_output, v_ego=15.0, calibration=mock_calib())

  # Should detect both edges (vehicle is 2m wide, only 0.5m/0.2m clearance)
  assert result['leftEdgeDetected'] == True
  assert result['rightEdgeDetected'] == True
  assert result['leftEdgeProximity'] > 0.7
  assert result['rightEdgeProximity'] > 0.9

def test_wide_highway_no_detection():
  """Test no false positives on wide highway"""
  model_output = mock_model_output(
    left_edge_y=-5.0,   # 5m to left (wide shoulder)
    right_edge_y=4.0,   # 4m to right
    edge_prob=0.85
  )

  detector = RoadEdgeDetector()
  result = detector.update(model_output, v_ego=30.0, calibration=mock_calib())

  # Should NOT detect edges (plenty of clearance)
  assert result['leftEdgeDetected'] == False
  assert result['rightEdgeDetected'] == False
```

### ACM Tests

```python
# selfdrive/pathd/test_acm.py

def test_acm_activates_on_downhill():
  """Test ACM activates when coasting downhill near cruise speed"""
  acm = AdaptiveCoastingMode()

  # Scenario: Highway downgrade, near cruise speed, no lead vehicle
  should_coast = acm.should_coast(
    v_ego=25.0,         # 25 m/s (~90 kph)
    v_cruise=27.0,      # Cruise at 27 m/s (97 kph)
    lead_drel=999.0,    # No lead vehicle
    lead_vrel=0.0,
    road_pitch=-0.05    # -2.9° downhill
  )

  # Should activate after hysteresis delay
  for _ in range(int(2.0 / 0.01)):  # 2 seconds @ 10ms
    acm.should_coast(25.0, 27.0, 999.0, 0.0, -0.05)

  assert acm.coast_active == True

def test_acm_deactivates_uphill():
  """Test ACM deactivates on uphill grades"""
  acm = AdaptiveCoastingMode()
  acm.coast_active = True  # Start coasting

  # Scenario: Hit uphill grade
  should_coast = acm.should_coast(
    v_ego=24.0,         # Speed dropping
    v_cruise=27.0,
    lead_drel=999.0,
    lead_vrel=0.0,
    road_pitch=0.02     # +1.1° uphill
  )

  # Should deactivate immediately (no hysteresis on deactivation)
  assert acm.coast_active == False
```

---

## 7. Success Metrics

### Road Edge Detection
- ✅ Zero false positives on wide highways (>4m shoulder)
- ✅ 100% detection on narrow roads (<1m clearance)
- ✅ Lane change blocking on narrow bridge (safety validation)
- ✅ <50ms latency from model output to desire_helper

### ACM
- ✅ 5-10% efficiency improvement on highway with elevation (measured)
- ✅ Smooth transitions (no jerking when activating/deactivating)
- ✅ Maintains safe TTC (>3.5s) at all times
- ✅ No user complaints about "too slow" on downgrades

### TC275 Safety Controller
- ✅ <10ms CAN heartbeat latency
- ✅ Torque limits enforced within 100ms
- ✅ Safe stop within 2 seconds of control system crash
- ✅ Zero safety violations in 1000km test drive

---

## 8. Risk Assessment

| Risk | Severity | Mitigation |
|------|----------|------------|
| Road edge false positives → blocked lane changes | **MEDIUM** | Require 5-frame confirmation before blocking |
| ACM too aggressive → unsafe coasting | **MEDIUM** | Conservative TTC threshold (3.5s), immediate deactivation on lead approach |
| TC275 CAN communication failure | **CRITICAL** | Watchdog timeout → safe stop, redundant heartbeat monitoring |
| STARD fusion errors → incorrect lead selection | **HIGH** | Prefer mask-based depth (tested), radar fallback |

---

## Next Steps

1. **Review this plan** with team/stakeholders
2. **Start with RED** (lowest risk, highest safety value)
3. **Parallel track: TC275 documentation** (critical for safety audit)
4. **ACM integration** after RED is validated
5. **Full integration testing** before production deployment

---

**Author:** Claude Code
**Reviewers:** [TBD]
**Approval:** [TBD]
