# EP Curve Speed Calibration Design

**Status**: Ready for Implementation
**Created**: 2025-11-09
**Pattern Source**: FrogPilot's `curve_speed_controller.py` (proven, field-tested)

## Overview

Self-calibrating lateral acceleration learning system that enhances both EP_MTSC (map-based) and EP_VTSC (vision-based) curve speed controllers.

**Problem**: Current MTSC/VTSC use fixed `TARGET_LAT_A_DEFAULT = 1.9 m/s²` which doesn't adapt to driver comfort, vehicle capability, or road conditions.

**Solution**: Learn actual lateral acceleration during real curve driving, then use 90th percentile as conservative safe limit.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                   EP_CSC_CONTROLLER.PY                          │
│                 (Curve Speed Calibrator)                        │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Data Collection (Training Mode)                        │   │
│  │  - Trigger: v_ego > 8.0 m/s, not tracking lead         │   │
│  │  - Sample: Every DT_MDL in stable curves               │   │
│  │  - Store: curvature → [lateral_accel samples]          │   │
│  └─────────────────────────────────────────────────────────┘   │
│                            ↓                                    │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Calibration (Percentile-based)                         │   │
│  │  - Compute: 90th percentile across all curvatures      │   │
│  │  - Fallback: 1.9 m/s² if insufficient data             │   │
│  │  - Progress: 0-100% based on sample coverage           │   │
│  └─────────────────────────────────────────────────────────┘   │
│                            ↓                                    │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Storage (Persistent Params)                            │   │
│  │  - CurvatureData: JSON map of curvature → stats        │   │
│  │  - CalibratedLateralAcceleration: float                │   │
│  │  - CalibrationProgress: 0.0 - 100.0                    │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
                            ↓
        ┌───────────────────┴───────────────────┐
        ↓                                       ↓
┌──────────────────┐                  ┌──────────────────┐
│   EP_MTSC        │                  │   EP_VTSC        │
│  (Map-based)     │                  │  (Vision-based)  │
│                  │                  │                  │
│  Uses calibrated │                  │  Uses calibrated │
│  lat_accel for   │                  │  lat_accel for   │
│  map curve speed │                  │  vision curves   │
└──────────────────┘                  └──────────────────┘
```

## Key Components

### 1. Data Collection (FrogPilot Pattern)

**Training Trigger**:
```python
enable_training = True
enable_training &= v_ego > CRUISING_SPEED  # 8.0 m/s
enable_training &= not tracking_lead       # No lead vehicle interference
enable_training &= training_timer >= PLANNER_TIME  # Stable for 2.0s
enable_training &= driving_in_curve        # Active curvature detected
enable_training &= not (left_blinker or right_blinker)  # No lane changes
```

**Data Structure**:
```json
{
  "0.001": {"average": 1.2, "count": 45},
  "0.002": {"average": 1.5, "count": 78},
  "0.010": {"average": 2.1, "count": 23},
  ...
}
```

**Collection Algorithm**:
```python
key = str(round(curvature, 5))  # 5 decimal precision
if key in curvature_data:
    data = curvature_data[key]
    new_avg = ((data["average"] * data["count"]) + lateral_accel) / (data["count"] + 1)
    curvature_data[key] = {"average": new_avg, "count": data["count"] + 1}
else:
    curvature_data[key] = {"average": lateral_accel, "count": 1}
```

### 2. Calibration Algorithm

**Percentile-based Conservative Estimate**:
```python
if curvature_data:
    all_samples = [data["average"] for data in curvature_data.values()]
    calibrated_lat_accel = np.percentile(all_samples, 90)  # 90th percentile
else:
    calibrated_lat_accel = DEFAULT_LATERAL_ACCELERATION  # 1.9 m/s²
```

**Progress Tracking**:
```python
required_curvatures = [0.001, 0.002, ..., 0.100]  # 100 bins
CALIBRATION_THRESHOLD = 10 samples per bin

progress = 0.0
for key in required_curvatures:
    if key in curvature_data:
        progress += min(curvature_data[key]["count"] / CALIBRATION_THRESHOLD, 1.0)

calibration_progress = (progress / len(required_curvatures)) * 100  # 0-100%
```

### 3. Integration Points

**EP_MTSC Enhancement**:
```python
class EopMtscController:
    def __init__(self, params=None):
        self.csc = EopCscController(params)  # Add calibrator
        ...

    def update(self, gps, v_ego, model_v2, t_since_boot):
        # Train calibrator
        self.csc.log_data(v_ego, model_v2, tracking_lead=False)

        # Use calibrated lateral accel (instead of fixed 1.9)
        self.target_lat_a = self.csc.get_calibrated_lat_accel()

        # Rest of MTSC logic unchanged
        ...
```

**EP_VTSC Enhancement** (identical pattern):
```python
class EopVtscController:
    def __init__(self, params=None):
        self.csc = EopCscController(params)  # Add calibrator
        ...

    def update(self, model_v2, v_ego, t_since_boot):
        # Train calibrator
        self.csc.log_data(v_ego, model_v2, tracking_lead=False)

        # Use calibrated lateral accel (instead of fixed 1.9)
        self.target_lat_a = self.csc.get_calibrated_lat_accel()

        # Rest of VTSC logic unchanged
        ...
```

## Parameters

**New Parameters** (add to `common/params_keys.h`):
```c
{"CurvatureData", {PERSISTENT, STRING, "{}"}},  // JSON map
{"CalibratedLateralAcceleration", {PERSISTENT, FLOAT, "1.9"}},  // m/s²
{"CalibrationProgress", {PERSISTENT, FLOAT, "0.0"}},  // 0-100%
{"EPCSCEnabled", {PERSISTENT, BOOL, "1"}},  // Enable self-calibration
```

**Existing Parameters** (reused):
- `EPMTSCEnabled` - Enable map-based curve speed
- `EPVTSCEnabled` - Enable vision-based curve speed

## Constants

```python
# FrogPilot-compatible
CRUISING_SPEED = 8.0           # m/s minimum speed for training
DEFAULT_LATERAL_ACCELERATION = 1.9  # m/s² fallback
PLANNER_TIME = 2.0             # seconds stable before sampling
CALIBRATION_PROGRESS_THRESHOLD = 10  # samples per curvature bin
MAX_CURVATURE = 0.1            # 1/m maximum trackable
MIN_CURVATURE = 0.001          # 1/m minimum trackable
PERCENTILE = 90                # Conservative estimate
ROUNDING_PRECISION = 5         # Decimal places for curvature keys
STEP = 0.001                   # Curvature bin resolution
```

## Safety Features

1. **Conservative Percentile**: 90th percentile ensures 90% of actual curves are safer than prediction
2. **Fallback Default**: Always falls back to 1.9 m/s² if insufficient data
3. **Training Guards**:
   - No training while tracking lead (interference)
   - No training during blinker/lane changes (not curve driving)
   - Requires 2.0s stability before sampling (transients)
   - Minimum speed 8.0 m/s (avoid parking lots)
4. **Data Validation**: JSON deserialization with error handling
5. **Bounds Checking**: Curvature capped at [0.001, 0.1] range

## Testing Strategy

### Unit Tests (`test_ep_csc_controller.py`)

1. **Data Collection**:
   - Test training trigger conditions
   - Test curvature binning and averaging
   - Test sample accumulation
   - Test training guards (lead, blinker, speed)

2. **Calibration**:
   - Test percentile calculation
   - Test fallback to default
   - Test progress tracking
   - Test insufficient data handling

3. **Persistence**:
   - Test JSON serialization/deserialization
   - Test parameter storage/retrieval
   - Test empty data handling
   - Test corrupted data recovery

4. **Integration**:
   - Test MTSC integration
   - Test VTSC integration
   - Test concurrent calibration from both controllers
   - Test weather adjustment (if implemented)

### Integration Tests

1. **Route Replay**: Use `tools/replay/` to validate on real driving data
2. **Curve Scenarios**: Test various curvature ranges (gentle, moderate, sharp)
3. **Multi-Session**: Test data accumulation across multiple drives
4. **Reset/Clear**: Test calibration reset functionality

## Implementation Checklist

- [ ] Create `selfdrive/controls/lib/eop_csc_controller.py`
- [ ] Add calibration parameters to `common/params_keys.h`
- [ ] Enhance `eop_mtsc_controller.py` with CSC integration
- [ ] Enhance `eop_vtsc_controller.py` with CSC integration
- [ ] Create `selfdrive/controls/lib/tests/test_ep_csc_controller.py`
- [ ] Update MTSC tests for calibration
- [ ] Update VTSC tests for calibration
- [ ] Run full test suite
- [ ] Document in `docs/EP_CURVE_SPEED_CALIBRATION_DESIGN.md`
- [ ] Add UI display for calibration progress (future)

## Best-in-Class Features

| Feature | FrogPilot | EnhancedOpenPilot (After) |
|---------|-----------|----------------------|
| Self-Calibrating Lat Accel | ✅ | ✅ |
| Percentile-based Safety | ✅ (90th) | ✅ (90th) |
| Progress Tracking | ✅ (0-100%) | ✅ (0-100%) |
| Persistent Storage | ✅ (JSON) | ✅ (JSON) |
| Weather Adjustment | ✅ | ⚠️ (Future) |
| Map-based Curves | ❌ | ✅ (MTSC) |
| Vision-based Curves | ✅ | ✅ (VTSC) |

## Differences from FrogPilot

**What we keep**:
- 90th percentile conservative estimate
- Curvature → lat_accel data mapping
- Training trigger logic
- JSON persistent storage
- Progress tracking 0-100%

**What we simplify**:
- No weather adjustment (FrogPilot has separate weather system)
- No `frogpilot_planner` dependency (use direct model_v2)
- Shared calibrator for BOTH map and vision (FrogPilot only has vision)

**What we enhance**:
- Dual controller support (MTSC + VTSC using same calibration)
- Map-based curve speed (MTSC unique to EP)

## References

- **FrogPilot Source**: `/home/vcar/FrogPilot/frogpilot/controls/lib/curve_speed_controller.py`
- **EP_MTSC**: `selfdrive/controls/lib/eop_mtsc_controller.py`
- **EP_VTSC**: `selfdrive/controls/lib/eop_vtsc_controller.py`
- **Gap Analysis**: `docs/FEATURE_GAP_ANALYSIS.md`
