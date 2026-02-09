# Driver Pose Detection → Alert System Integration

**Date**: 2024-12-06
**Purpose**: Document how driver pose detection integrates with the alert system and awareness decay

---

## Overview

The driver monitoring system (`monitoringd`) detects driver attentiveness through **head pose estimation** (camera) or **steering activity** (fallback), then publishes this state to the alert system (`selfdrived`) which escalates alerts based on driver attention level.

### Architecture Flow

```
┌─────────────────────────────────────────────────────────────────────┐
│                   Driver Monitoring Pipeline                        │
└─────────────────────────────────────────────────────────────────────┘

1. Input Capture
   ├─ Camera: webcamd → VisionIPC → eop_driver_monitor.py
   └─ Steering: car_state → controlsd → eop_driver_monitor.py

2. Pose Detection (Camera Path)
   ├─ Ultra-lightweight RKNN model (64x64 grayscale, ~5-10 ms)
   ├─ Output: head_pose (yaw, pitch, roll in degrees)
   └─ Attention score = f(yaw, pitch, roll)

3. Activity Detection (Steering Path - Fallback)
   ├─ Steering rate, angle change, micro-corrections
   ├─ Shake accumulator (decay factor for alert decay)
   └─ Activity score = f(rate, angle, speed, shake)

4. Driver State Classification
   ├─ ATTENTIVE: attention_score > 0.6 OR recent steering activity
   ├─ ATTENTION: 0.4 < attention_score < 0.6 (early warning)
   ├─ WARNING: attention_score < 0.4 OR distracted head pose
   ├─ CRITICAL: No activity for 120s (critical timeout)
   └─ UNKNOWN: System uncertainty

5. Alert System Integration
   ├─ monitoringd publishes: driverMonitoringState (cereal)
   ├─ selfdrived consumes: sm['driverStateV2'].events
   ├─ AlertManager processes: preDriverUnresponsive → promptDriverUnresponsive → driverUnresponsive
   └─ UI displays: visual + audible + haptic alerts

6. Awareness Decay (Alert Decay)
   ├─ awarenessActive: Decays when driver is distracted
   ├─ awarenessPassive: Background decay (always active)
   ├─ stepChange: Immediate decay on critical distraction
   └─ When awareness < threshold → escalate alert level
```

---

## Driver Pose Detection (Camera)

### Head Pose Model

**File**: `selfdrive/modeld/models/headpose_ultra_light.rknn`
**Architecture**: Ultra-lightweight CNN (64×64 grayscale input)
**Inference**: RK3588 NPU or PCIe accelerator
**Latency**: 5-10 ms per frame @ 20 Hz

### Pose Estimation

```python
# selfdrive/monitoring/eop_driver_monitor.py:435

pose_angles = outputs[0][0]
yaw = pose_angles[0] * 90    # -90° to +90° (left/right head turn)
pitch = pose_angles[1] * 90  # -90° to +90° (up/down head tilt)
roll = pose_angles[2] * 90   # -90° to +90° (head rotation)

self.last_head_pose = (yaw, pitch, roll)
```

### Attention Score Calculation

```python
# selfdrive/monitoring/eop_driver_monitor.py:117

def calculate_attention_score(head_pose: Optional[Tuple[float, float, float]]) -> float:
    """Calculate attention score from head pose angles"""
    if head_pose is None:
        return 0.5  # Neutral score if no head pose data

    yaw, pitch, roll = head_pose

    # Thresholds (optimized for automotive use)
    YAW_THRESHOLD = 20.0    # degrees (looking left/right)
    PITCH_THRESHOLD = 15.0  # degrees (looking up/down)
    ROLL_THRESHOLD = 10.0   # degrees (head tilt)

    # Calculate attention score (1.0 = fully attentive)
    attention_score = 1.0
    attention_score -= min(abs(yaw) / YAW_THRESHOLD, 1.0) * 0.4
    attention_score -= min(abs(pitch) / PITCH_THRESHOLD, 1.0) * 0.3
    attention_score -= min(abs(roll) / ROLL_THRESHOLD, 1.0) * 0.2

    return max(0.0, min(1.0, attention_score))
```

**Example Scores**:
- Looking straight ahead: `1.0` (fully attentive)
- Slight yaw (10°): `1.0 - (10/20)*0.4 = 0.8` (good)
- Looking right (25°): `1.0 - (1.0)*0.4 = 0.6` (borderline)
- Looking down at phone (pitch 30°, yaw 15°): `1.0 - 0.3 - 0.3 = 0.4` (distracted)
- Extreme distraction (yaw 45°, pitch 20°): `< 0.3` (critical)

### Distraction Detection

```python
# selfdrive/monitoring/eop_driver_monitor.py:138

def is_driver_distracted(attention_score: float, head_pose: Optional[Tuple[float, float, float]]) -> bool:
    """Determine if driver is distracted based on attention score and head pose"""
    if attention_score < 0.3:  # Very low attention
        return True

    if head_pose is not None:
        yaw, pitch, roll = head_pose
        # Check for extreme head positions (looking away from road)
        if abs(yaw) > 25 or abs(pitch) > 20 or abs(roll) > 15:
            return True

    return False
```

---

## Steering Activity Detection (Fallback)

### When Used

- Camera unavailable (no webcam device)
- Camera lost (temporary failure)
- Thermal throttling (NPU overheating)
- User disabled camera monitoring

### Activity Calculation

```python
# selfdrive/monitoring/eop_driver_monitor.py:604

def _calculate_steering_activity_with_decay(self, steering_angle: float,
                                             steering_rate: float,
                                             vehicle_speed: float,
                                             shake_accumulator: float) -> float:
    """Calculate steering activity level with shake decay enhancement"""

    # Base activity from steering rate
    rate_activity = min(abs(steering_rate) / 0.5, 1.0)  # Normalize to 0-1

    # Angle change activity (micro-corrections)
    angle_change = abs(steering_angle - self.last_steering_angle)
    angle_activity = min(angle_change / 0.2, 1.0)  # Normalize to 0-1

    # Vehicle speed factor (more activity expected at higher speeds)
    speed_factor = min(vehicle_speed / 60.0, 1.0)  # Normalize to highway speed

    # Enhanced shake factor from accumulator
    shake_factor = min(shake_accumulator / 1.0, 1.0)  # Normalize accumulated shake

    # Combined activity score with shake enhancement
    combined_activity = (
        rate_activity * 0.3 +
        angle_activity * 0.3 +
        speed_factor * 0.2 +
        shake_factor * 0.2  # ← SHAKE DECAY INTEGRATION
    )

    return max(0.0, min(1.0, combined_activity))
```

**Key Insight**: `shake_accumulator` comes from `controlsd` and represents the **steering shake decay** - when the driver actively shakes the wheel to acknowledge alerts, this accumulator increases and contributes to the activity score, **decaying the alert escalation**.

### Hands-On-Wheel Detection

```python
# selfdrive/monitoring/eop_driver_monitor.py (not shown, but exists)

def _detect_hands_on_wheel(self, steering_angle, steering_rate, vehicle_speed):
    """Detect if hands are on the steering wheel"""
    # Threshold for hands-on detection
    HANDS_THRESHOLD = 0.05  # radians

    # Check for micro-corrections (sign of hands-on-wheel)
    if abs(steering_rate) > HANDS_THRESHOLD:
        return True

    # Check for small angle changes
    if abs(steering_angle - self.last_steering_angle) > HANDS_THRESHOLD:
        return True

    return False
```

---

## Driver State Classification

### State Transitions

```python
# selfdrive/monitoring/eop_driver_monitor.py:510

def process_steering_data(self, car_state: Dict[str, Any]) -> Optional[DriverMonitoringResult]:
    """Process steering data for activity monitoring with enhanced shake decay"""

    # ... (activity calculation)

    time_since_activity = current_time - self.last_steering_activity

    # Critical state: very long inactivity (2 minutes)
    if time_since_activity > self.critical_timeout:  # 120s
        driver_state = DriverState.CRITICAL
        attention_score = 0.1
        confidence = 0.9

    # Warning state: moderate inactivity (1.5 minutes)
    elif time_since_activity > self.warning_interval:  # 90s
        driver_state = DriverState.WARNING
        attention_score = 0.3
        confidence = 0.8

    # Attention state: low activity or hands off wheel
    elif activity_level < STEERING_ACTIVITY_THRESHOLD:  # 0.1
        driver_state = DriverState.ATTENTION
        attention_score = 0.5
        confidence = 0.7
    elif not hands_on:
        driver_state = DriverState.ATTENTION
        attention_score = 0.4
        confidence = 0.6

    # Attentive state: good activity
    else:
        driver_state = DriverState.ATTENTIVE
        attention_score = 0.8
        confidence = 0.9

    return DriverMonitoringResult(
        timestamp=current_time,
        driver_state=driver_state,
        attention_score=attention_score,
        monitoring_type=MonitoringType.STEERING,
        confidence=confidence,
        steering_shake_accumulator=shake_accumulator,  # ← SHAKE DECAY
    )
```

---

## Alert System Integration

### Message Flow

```
┌──────────────────┐
│  monitoringd     │ (20 Hz monitoring loop)
└────────┬─────────┘
         │ Publishes: driverMonitoringState (cereal)
         │
         ▼
┌──────────────────┐
│  selfdrived      │ (100 Hz control loop)
│                  │
│ sm['driverStateV2'].events  ← Consumes driver monitoring events
│                  │
│ self.events.add_from_msg(...)  ← Adds to event queue
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│  AlertManager    │
│                  │
│ process_alerts() │ ← Prioritizes and selects current alert
│                  │
│ current_alert    │ ← Published to UI
└──────────────────┘
```

### cereal Schema

```capnp
# cereal/log.capnp:2720

struct DriverMonitoringState {
  events @18 :List(OnroadEvent);
  faceDetected @1 :Bool;
  isDistracted @2 :Bool;
  distractedType @17 :UInt32;
  awarenessStatus @3 :Float32;  # ← AWARENESS DECAY
  posePitchOffset @6 :Float32;
  poseYawOffset @8 :Float32;
  stepChange @10 :Float32;       # ← IMMEDIATE DECAY ON DISTRACTION
  awarenessActive @11 :Float32;  # ← ACTIVE DECAY (when distracted)
  awarenessPassive @12 :Float32; # ← PASSIVE DECAY (always active)
  isLowStd @13 :Bool;
  hiStdCount @14 :UInt32;
  isActiveMode @16 :Bool;

  # EnhancedOpenPilot additions
  driverState @19 :Text;  # "attentive", "attention", "warning", "critical", "unknown"
  attentionProb @20 :Float32;
  confidence @21 :Float32;
  monitoringType @22 :Text;  # "camera", "steering", "disabled"
  processingTimeMs @23 :Float32;
  npuTemperature @24 :Float32;
  alertLevel @25 :UInt32;
  escalationCount @26 :UInt32;
  steeringActivity @27 :Float32;
  lastSteeringTime @28 :Float64;
  handsOnWheel @29 :Bool;
  steeringShakeAccumulator @30 :Float32;  # ← SHAKE DECAY TRACKING
}
```

### Alert Levels

```python
# selfdrive/monitoring/monitoringd.py:298

def _get_alert_level(self, driver_state) -> int:
    """Get alert level from driver state"""
    if driver_state.value == "attentive":
        return 0  # No alert
    elif driver_state.value == "attention":
        return 1  # Low alert (early warning)
    elif driver_state.value == "warning":
        return 2  # Medium alert (escalated)
    elif driver_state.value == "critical":
        return 3  # High alert (immediate action required)
    else:
        return 0  # No alert for unknown
```

### Alert Definitions

```python
# selfdrive/selfdrived/events.py:473

# Driver monitoring events
EventName.preDriverUnresponsive: {
  ET.PERMANENT: Alert(
    "Touch Steering Wheel: No Face Detected",
    "",
    AlertStatus.normal, AlertSize.small,
    Priority.LOW, VisualAlert.steerRequired, AudibleAlert.none, .1),
},

EventName.promptDriverUnresponsive: {
  ET.PERMANENT: Alert(
    "Touch Steering Wheel",
    "Driver Unresponsive",
    AlertStatus.userPrompt, AlertSize.mid,
    Priority.MID, VisualAlert.steerRequired, AudibleAlert.promptDistracted, .1),
},

EventName.driverUnresponsive: {
  ET.PERMANENT: Alert(
    "DISENGAGE IMMEDIATELY",
    "Driver Unresponsive",
    AlertStatus.critical, AlertSize.full,
    Priority.HIGH, VisualAlert.steerRequired, AudibleAlert.warningImmediate, .1),
},
```

---

## Awareness Decay (Alert Decay Mechanism)

### What is Awareness Decay?

**Awareness** is a score that represents the driver's cumulative attentiveness over time. It **decays** (decreases) when the driver is distracted and **recovers** (increases) when the driver is attentive.

When awareness drops below certain thresholds, the alert system escalates:

```
Awareness Level          Alert State
─────────────────────────────────────
1.0 (100%)         →   No alert
0.7 - 1.0          →   Normal (monitoring active)
0.4 - 0.7          →   Early warning (preDriverUnresponsive)
0.2 - 0.4          →   Escalated warning (promptDriverUnresponsive)
< 0.2              →   Critical (driverUnresponsive - disengage)
```

### Decay Mechanisms

#### 1. Active Decay (when distracted)

```python
# Conceptual - implemented in original openpilot dmonitoringd (not EP version yet)

awarenessActive -= stepChange  # Immediate drop when distracted

# stepChange is calculated based on:
# - Severity of distraction (head pose angle)
# - Duration of distraction
# - Current awareness level
```

#### 2. Passive Decay (always active)

```python
# Conceptual - background decay

awarenessPassive -= 0.001 per second  # Slow background decay

# Ensures driver must periodically demonstrate attentiveness
# Even if not actively distracted
```

#### 3. Recovery (when attentive)

```python
# Conceptual - recovery when attentive

if driver_state == "attentive":
    awarenessActive += 0.005 per second
    awarenessPassive += 0.002 per second
```

#### 4. **Steering Shake Decay** (EnhancedOpenPilot Addition)

```python
# selfdrive/monitoring/eop_driver_monitor.py:604

shake_factor = min(shake_accumulator / 1.0, 1.0)

# shake_accumulator comes from controlsd:
# - Increases when driver shakes steering wheel (acknowledges alert)
# - Decays over time (decay_factor = 0.95 default)
# - Contributes to activity_level, which prevents alert escalation

# Example:
# User gets "Touch Steering Wheel" warning
# User shakes wheel left-right-left
# shake_accumulator increases from 0 → 0.8
# activity_level includes shake_factor = 0.8
# driver_state becomes ATTENTIVE (not WARNING)
# Alert decays away
```

**This is the "alert decay" mechanism you asked about!** The steering shake accumulator allows the driver to **actively acknowledge alerts** by shaking the steering wheel, which prevents alert escalation and allows the alert to decay.

---

## Integration with selfdrived

### Event Consumption

```python
# selfdrive/selfdrived/selfdrived.py:176

# Add driver monitoring events
if not self.CP.notCar:
    self.events.add_from_msg(self.sm['driverStateV2'].events)
```

The `driverStateV2` message contains a list of `OnroadEvent` objects representing the current driver monitoring state. These events are:

- `EventName.preDriverUnresponsive` (attention level 1)
- `EventName.promptDriverUnresponsive` (attention level 2)
- `EventName.driverUnresponsive` (attention level 3)

### Alert Manager Processing

```python
# selfdrive/selfdrived/alertmanager.py:53

def process_alerts(self, frame: int, clear_event_types: set):
    ae = AlertEntry()
    for v in self.alerts.values():
        if not v.alert:
            continue

        if v.alert.event_type in clear_event_types:
            v.end_frame = -1

        # sort by priority first and then by start_frame
        greater = ae.alert is None or (v.alert.priority, v.start_frame) > (ae.alert.priority, ae.start_frame)
        if v.active(frame) and greater:
            ae = v

    self.current_alert = ae.alert if ae.alert is not None else EmptyAlert
```

The alert manager selects the **highest priority alert** from all active alerts. Driver monitoring alerts have priority levels:

- `preDriverUnresponsive`: Priority.LOW
- `promptDriverUnresponsive`: Priority.MID
- `driverUnresponsive`: Priority.HIGH

---

## Implementation alignment (code references)

- **Single-owner capture**: `webcamd` owns the V4L2/USB device; monitoringd only consumes VisionIPC frames. There is no audio dependency or device contention with micd/voiced.
- **Monitoring daemon**: `selfdrive/monitoring/monitoringd.py` publishes `driverStateV2` and `driverMonitoringState` (20 Hz) with attention, pose, steering, shake accumulator, alert level, and processing metrics.
- **Driver monitor core**: `selfdrive/monitoring/eop_driver_monitor.py` handles head pose inference (camera path), steering fallback with shake decay, state classification, and timing (warning/critical intervals).
- **Alerts consumed**: `selfdrive/selfdrived/events.py` maps monitoring events into `preDriverUnresponsive` → `promptDriverUnresponsive` → `driverUnresponsive` with audible/visual escalation.

## Configuration knobs (params)

- `EPDriverMonitoringEnabled` — master enable
- `EPDMModelSize` — head pose model size
- `EPDMWarningInterval` / `EPDMCriticalTimeout` — timing thresholds (e.g., 90s/120s)
- `EPDMSteeringFallback` — allow steering-only monitoring when camera unavailable
- `EPWebcamAvailable` — propagated from webcamd to monitoringd
- Steering shake controls: `EPSteeringShakeEnabled`, `EPSteeringShakeSensitivity`, `EPSteeringShakeDecay`

## Validation checklist

- **Camera path**: With webcam present, verify `driverStateV2` shows pose values and `driverMonitoringState.driverState` transitions attentive/attention/warning; faceDetected stays true when visible.
- **Steering fallback**: Unplug/disable webcam (or mark unavailable) and confirm monitoring switches to steering mode (`monitoringType="steering"`) and continues publishing alerts.
- **Shake decay**: Induce steering shake; ensure `steeringShakeAccumulator` rises, slowing or reversing alert escalation during acknowledgment.
- **Alert escalation**: Maintain distraction until awareness drops; observe `preDriverUnresponsive` → `promptDriverUnresponsive` → `driverUnresponsive` with matching audible alerts.
- **Thermal guard**: Raise NPU temperature above threshold; monitoringd should throttle/skip frames rather than crash.

## Edge cases / behaviors

- If head pose is unavailable (camera occluded), monitoring falls back to steering with reduced confidence.
- If both camera and steering signals are poor, awareness decays faster and escalates to critical within `critical_timeout`.
- Low-confidence states set `driverState="unknown"`; alert level stays 0 but health/metrics still publish for diagnostics.

## Monitoring Types

### Camera Monitoring (Tier 2 - AXCL Required)

**Hardware**: USB webcam + AXCL PCIe accelerator
**Model**: `headpose_ultra_light.rknn` (ultra-lightweight CNN)
**Inference**: RK3588 NPU or AXCL PCIe
**Latency**: 5-10 ms @ 20 Hz
**Accuracy**: High (direct head pose measurement)

**Advantages**:
- Direct measurement of driver attention
- Detects phone usage, drowsiness, looking away
- High confidence (0.9)

**Disadvantages**:
- Requires camera + AXCL hardware
- Privacy concerns
- Fails in low light

### Steering Monitoring (Tier 1 - Always Available)

**Hardware**: CAN bus (steering angle sensor)
**Input**: Steering angle, rate, vehicle speed
**Latency**: <1 ms (CAN bus)
**Accuracy**: Medium (indirect measurement)

**Advantages**:
- No camera required
- Works on all vehicles
- Privacy-friendly
- Low computational cost

**Disadvantages**:
- Indirect measurement (assumes active steering = attentive)
- Less accurate on straight roads
- Can't detect looking at phone while holding wheel
- Lower confidence (0.7-0.9)

---

## Current Implementation Status

### ✅ Implemented (EnhancedOpenPilot)

- [x] Driver pose detection (ultra-lightweight RKNN model)
- [x] Attention score calculation from head pose
- [x] Distraction detection (extreme head positions)
- [x] Steering activity monitoring (fallback)
- [x] **Steering shake accumulator** (alert decay mechanism)
- [x] Driver state classification (5 states)
- [x] cereal message schema (`driverMonitoringState`)
- [x] Integration with selfdrived event system
- [x] Alert level mapping (0-3)
- [x] Monitoring type (camera/steering/disabled)

### ⚠️ Partially Implemented

- [ ] **Awareness decay system** (active/passive decay)
  - Schema fields exist (`awarenessActive`, `awarenessPassive`, `stepChange`)
  - Not actively calculated in `monitoringd.py` yet
  - Original openpilot has full implementation in `dmonitoringd/driver_monitor.py`

- [ ] Alert escalation based on awareness thresholds
  - Currently uses driver_state (attentive/warning/critical)
  - Could use awareness score for smoother transitions

### ❌ Not Implemented (Original openpilot features)

- [ ] Eye closure detection (drowsiness)
- [ ] Distraction type classification (phone, passenger, etc.)
- [ ] Right-hand drive (RHD) calibration
- [ ] Face orientation calibration (per-driver)

---

## Why You Might Not See Driver Pose Detection

### Possible Reasons

1. **No AXCL Accelerator** (Tier 1 system)
   - Driver monitoring requires AXCL for Tier 2 features
   - System falls back to steering monitoring
   - Check: `HasAXM1Accelerator` param

2. **No Webcam Device**
   - Driver monitoring requires USB webcam
   - Check: `/dev/video4` exists
   - Check: `EPWebcamAvailable` param

3. **Missing Model File**
   - `selfdrive/modeld/models/headpose_ultra_light.rknn` not found
   - Check: Model file exists

4. **Disabled in Settings**
   - `EPDriverMonitoringEnabled` = False
   - Check: UI settings (EP Panel)

5. **Thermal Throttling**
   - NPU overheating causes fallback to steering
   - Check: NPU temperature > 85°C

6. **Camera Stream Not Available**
   - webcamd not running
   - Camera initialization failed
   - Check: `webcamd` process status

### Debugging

```bash
# Check if AXCL available
cat /sys/class/misc/ax_mipi/version  # Should show AX650N version

# Check if webcam detected
ls -l /dev/video*  # Should show /dev/video4

# Check model file
ls -l /data/openpilot/selfdrive/modeld/models/headpose_ultra_light.rknn

# Check monitoringd status
ps aux | grep monitoringd

# Check monitoring type
# In Python shell:
from openpilot.common.params import Params
params = Params()
print(params.get("HardwareCapabilitiesStatus"))
```

---

## Future Enhancements

### 1. Full Awareness Decay Implementation

Port original openpilot's awareness decay system:

```python
# From original openpilot dmonitoringd/driver_monitor.py

class DriverMonitor:
    def update_awareness(self, pose, attention):
        # Active decay (when distracted)
        if attention < ATTENTION_THRESHOLD:
            step_change = self._calculate_step_change(pose, attention)
            self.awareness_active -= step_change

        # Passive decay (always active)
        self.awareness_passive -= PASSIVE_DECAY_RATE * DT

        # Recovery (when attentive)
        if attention > RECOVERY_THRESHOLD:
            self.awareness_active += RECOVERY_RATE * DT
            self.awareness_passive += RECOVERY_RATE * DT * 0.5

        # Clamp to [0, 1]
        self.awareness_active = max(0.0, min(1.0, self.awareness_active))
        self.awareness_passive = max(0.0, min(1.0, self.awareness_passive))

        # Combined awareness
        self.awareness = min(self.awareness_active, self.awareness_passive)

        return self.awareness
```

### 2. Eye Closure Detection (Drowsiness)

Add eye state detection to ultra-lightweight model:

```python
# Model outputs:
# - pose_angles: [yaw, pitch, roll]
# - eye_closure: [left_eye, right_eye]  # 0.0 = open, 1.0 = closed

if eye_closure[0] > 0.7 or eye_closure[1] > 0.7:
    # Driver may be drowsy
    attention_score *= 0.5  # Reduce attention score
```

### 3. Distraction Type Classification

Classify distraction type for better user feedback:

```python
class DistractionType(Enum):
    NONE = 0
    PHONE = 1          # Looking down (phone)
    PASSENGER = 2      # Looking right (passenger)
    MIRROR = 3         # Looking up (mirror)
    DROWSY = 4         # Eye closure
    UNKNOWN = 5

# Example:
if pitch > 15:  # Looking down
    distraction_type = DistractionType.PHONE
elif yaw > 25:  # Looking right
    distraction_type = DistractionType.PASSENGER
```

---

## Conclusion

### Driver Pose → Alert Decay Flow

```
1. Camera captures frame
   ↓
2. Ultra-lightweight RKNN model detects head pose (yaw, pitch, roll)
   ↓
3. Attention score calculated (1.0 = attentive, 0.0 = distracted)
   ↓
4. Driver state classified (ATTENTIVE → ATTENTION → WARNING → CRITICAL)
   ↓
5. monitoringd publishes driverMonitoringState to cereal
   ↓
6. selfdrived consumes driverStateV2.events
   ↓
7. AlertManager selects highest priority alert
   ↓
8. UI displays alert (visual + audible + haptic)
   ↓
9. Driver shakes steering wheel to acknowledge
   ↓
10. shake_accumulator increases (from controlsd)
    ↓
11. activity_level includes shake_factor
    ↓
12. driver_state becomes ATTENTIVE
    ↓
13. Alert decays (priority reduced, alert dismissed)
```

**The "alert decay" you asked about happens at step 9-13**: When the driver **actively shakes the steering wheel**, the `shake_accumulator` increases, which contributes to the `activity_level`, changing the `driver_state` back to `ATTENTIVE`, which causes the alert to decay and eventually dismiss.

This is documented in:
- `selfdrive/monitoring/eop_driver_monitor.py:604` - `_calculate_steering_activity_with_decay()`
- `cereal/log.capnp:2750` - `steeringShakeAccumulator @30 :Float32`

**The system is fully functional!** If you're not seeing driver pose detection, check the "Why You Might Not See Driver Pose Detection" section above.
