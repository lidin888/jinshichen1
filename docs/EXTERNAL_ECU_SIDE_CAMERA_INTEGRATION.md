# External ECU Side Camera Integration

## Overview

The side camera system has been refactored to support external ECU integration via Ethernet instead of USB cameras. This document describes the architecture and integration points for providing side camera data from an external ECU.

## Architecture

### Previous Architecture (USB)
```
USB Cameras (left/right) → sided daemon → leftObjects/rightObjects topics → trackd → Controllers
```

### New Architecture (External ECU)
```
External ECU (Ethernet) → leftObjects/rightObjects topics → trackd → Controllers
```

## External ECU Capabilities

The external ECU will provide:
- **AVM (Around View Monitoring)** camera data
- **Side backward cameras** (left and right)
- **Car position detection**
- **Driveable area detection**

## Integration Points

### 1. Message Topics

The external ECU should publish to these cereal message topics:

#### leftObjects Topic
```capnp
struct CameraObject {
  trackId @0 :UInt64;          # Unique ID for tracking
  dRel @1 :Float32;             # Forward distance (meters)
  yRel @2 :Float32;             # Lateral distance (meters)
  vRel @3 :Float32;             # Relative velocity (m/s)
  prob @4 :Float32;             # Detection confidence (0.0-1.0)
  cameraSources @5 :List(Text); # Set to ["leftFront", "leftRear"] or ["leftSide"]
}
```

#### rightObjects Topic
```capnp
struct CameraObject {
  # Same structure as leftObjects
  cameraSources: ["rightFront", "rightRear"] or ["rightSide"]
}
```

### 2. Camera Source Identifiers

The external ECU should use these `cameraSources` identifiers:

| Identifier | Description |
|---|---|
| `leftFront` | Left side front camera |
| `leftRear` | Left side rear camera |
| `leftSide` | Left side camera (generic) |
| `rightFront` | Right side front camera |
| `rightRear` | Right side rear camera |
| `rightSide` | Right side camera (generic) |

### 3. trackd Integration

The `trackd` daemon will automatically consume leftObjects/rightObjects and fuse them with stereo camera data:

**File:** `selfdrive/trackd/trackd.py`

**Constants:**
```python
CAMERA_LEFT = "camera_left"
CAMERA_RIGHT = "camera_right"

CAMERA_TOPIC_MAP = {
  CAMERA_LEFT: 'leftObjects',
  CAMERA_RIGHT: 'rightObjects',
}

PRIORITY_ORDER = [CAMERA_STEREO, CAMERA_LEFT, CAMERA_RIGHT, RADAR_LEFT, RADAR_RIGHT, VISION_MODEL]
```

**Blending Parameters:**
- `LEFT_DEPTH_BLEND`: Depth measurement blending factor (default: 0.3)
- `RIGHT_DEPTH_BLEND`: Depth measurement blending factor (default: 0.3)
- `LEFT_LATERAL_BLEND`: Lateral measurement blending factor (default: 0.5)
- `RIGHT_LATERAL_BLEND`: Lateral measurement blending factor (default: 0.5)

### 4. Controller Integration

Controllers automatically use side camera data from trackd:

#### Lane Change Assist (LCA)
**File:** `selfdrive/controls/lib/eop_lca_controller.py`

Uses side camera detections for:
- Adjacent lane vehicle detection
- Blind spot monitoring
- Lane change safety validation

**Key method:** `analyze_cameras()`
- Filters objects with `cameraSources` containing leftFront/leftRear/rightFront/rightRear
- Lateral range: -6.0 to -2.5m (left), 2.5 to 6.0m (right)
- Distance range: -15.0 to 15.0m

#### Smart Offset Controller (SOC)
**File:** `selfdrive/controls/lib/eop_soc_controller.py`

Uses side camera detections for:
- Adjacent vehicle offset calculation
- Lateral position optimization

**Key method:** `_compute_our_offset_from_trackd()`
- Prefers side camera detections over stereo
- Adjacent lane range: 2.0 to 4.5m lateral distance

#### Blind Spot Safety
**File:** `selfdrive/pathd/blindspot.py`

**Function:** `check_lane_change_safety()`
- Validates lane change safety using side camera detections
- Gap thresholds: min_rear_gap = max(10.0, ego_velocity * 1.5)
- Gap thresholds: min_front_gap = max(15.0, ego_velocity * 2.0)
- Target lateral range: 2.5 to 4.0m (left), -4.0 to -2.5m (right)

#### Lane Change Gate
**File:** `selfdrive/pathd/lane_change.py`

**Function:** `_has_side_camera_coverage()`
- Checks if side camera coverage is available
- If available, skips driver torque requirement
- If not available, requires driver steering torque confirmation

## Configuration Parameters

### Parameters (params_keys.h)

| Parameter | Type | Default | Description |
|---|---|---|---|
| `EOPLeftCameraEnabled` | BOOL | 1 | Enable left side camera from external ECU |
| `EOPLeftCameraAvailable` | BOOL | 0 | Runtime availability (set by external ECU) |
| `EOPRightCameraEnabled` | BOOL | 1 | Enable right side camera from external ECU |
| `EOPRightCameraAvailable` | BOOL | 0 | Runtime availability (set by external ECU) |

**Note:** USB-specific parameters removed (DevicePath, HardwareSwap)

## Implementation Guidelines for External ECU

### 1. Initialization
```python
from openpilot.common.params import Params

params = Params()
# Indicate side cameras are available
params.put_bool("EOPLeftCameraAvailable", True)
params.put_bool("EOPRightCameraAvailable", True)
```

### 2. Publishing Objects
```python
import cereal.messaging as messaging

# Create publisher
pm = messaging.PubMaster(['leftObjects', 'rightObjects'])

# Publish left side objects
left_objects = [
  {
    'trackId': 1,
    'dRel': 5.0,  # 5 meters ahead
    'yRel': -3.5,  # 3.5 meters to the left
    'vRel': -2.0,  # Approaching at 2 m/s
    'prob': 0.95,
    'cameraSources': ['leftFront', 'leftRear'],
  }
]

# Convert to cereal message and publish
# (actual implementation depends on cereal bindings)
```

### 3. Object Detection Requirements

**Minimum requirements:**
- Detection confidence threshold: 0.5 (50%)
- Update rate: 10-20 Hz recommended
- Track ID stability: Maintain consistent IDs across frames
- Distance range: -20m to +50m (rear to front)
- Lateral range: -6m to +6m
- Velocity estimation: Relative velocity in m/s

**Recommended classes:**
- Vehicles (cars, trucks, buses, motorcycles)
- Vulnerable road users (pedestrians, cyclists)

### 4. Coordinate System

**Reference frame:** Ego vehicle center

**Axes:**
- **dRel (forward):** Positive = ahead, Negative = behind
- **yRel (lateral):** Positive = right, Negative = left
- **vRel (velocity):** Positive = moving away, Negative = approaching

**Units:** Meters, meters/second

## Communication Protocol

### Ethernet Integration

The external ECU should:
1. Connect to the main compute unit via Ethernet
2. Use the cereal messaging protocol (built on ZMQ)
3. Publish to standard topic names (leftObjects, rightObjects)
4. Handle network latency and buffering

### Message Timing

- Synchronize with main system timing (20 Hz)
- Include timestamps in messages
- Handle message drops gracefully

## Testing and Validation

### Unit Tests
- Verify message parsing in trackd
- Test controller logic with simulated side camera data
- Validate blending factors

### Integration Tests
- End-to-end lane change with side camera data
- Blind spot detection accuracy
- Multi-camera fusion performance

### Field Tests
- Real-world lane change scenarios
- Adjacent vehicle tracking consistency
- System latency measurements

## Future Enhancements

### AVM Integration
- Publish driveable area from AVM analysis
- Top-down view fusion with bird's eye view
- Parking assistance features

### Enhanced Perception
- Multi-camera calibration for external ECU
- Time-synchronized fusion across all cameras
- 360-degree object tracking

## Contact and Support

For integration support or questions:
- Review cereal message schemas: `cereal/log.capnp`
- Review trackd implementation: `selfdrive/trackd/trackd.py`
- Test with simulated data before external ECU integration

## Change Log

### 2026-02-09
- Removed USB-based sided daemon
- Preserved data structures and processing logic
- Added documentation for external ECU integration
- Removed USB-specific parameters (DevicePath, HardwareSwap)
- Kept Enable/Available parameters for external ECU configuration
