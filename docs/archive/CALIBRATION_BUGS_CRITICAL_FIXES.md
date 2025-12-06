# Critical Calibration Bugs - Priority Fixes

**Date**: 2025-11-10
**Scope**: Stereo vision calibration pipeline audit
**Status**: 16 issues found, 6 CRITICAL

---

## CRITICAL Priority (Fix Immediately)

### 🔴 Issue #1: Params Race Condition - Multiple Writers
**Files**: `stereod.py:1144`, `groundd.py:506`, `trackd.py:255`
**Severity**: CRITICAL - Data corruption
**Impact**: Calibration loss when multiple daemons write simultaneously

**Problem**:
- stereod saves calibration every 10s
- groundd saves calibration after collection
- trackd saves calibration after collection
- All write to same key `"StereoCalibrationParams"`
- Last writer wins → data loss

**Fix**: Designate **stereod as single writer**, others only collect samples

```python
# In groundd.py - REMOVE line 506:
# self.vision_calibrator.save_to_params(self.params)  # DELETE THIS

# In trackd.py - REMOVE line 255:
# self.vision_calibrator.save_to_params(self.params)  # DELETE THIS

# Only stereod should save (stereod.py:1144) - KEEP AS IS
```

**Alternative**: Use shared memory or separate Params keys per daemon.

---

### 🔴 Issue #2: Division by Zero in apply_calibration
**File**: `calibration.py:472-473`
**Severity**: CRITICAL - Crash
**Impact**: ZeroDivisionError if scale parameters are 0 or corrupted

**Problem**:
```python
def apply_calibration(self, x_raw: float, y_raw: float) -> Tuple[float, float]:
    if not self.params.is_calibrated:
        return x_raw, y_raw

    x_cal = (x_raw - self.params.lateral_offset) / self.params.lateral_scale  # ← No zero check
    y_cal = (y_raw - self.params.forward_offset) / self.params.forward_scale  # ← No zero check
    return x_cal, y_cal
```

**Fix**:
```python
def apply_calibration(self, x_raw: float, y_raw: float) -> Tuple[float, float]:
    if not self.params.is_calibrated:
        return x_raw, y_raw

    # Prevent division by zero
    if abs(self.params.lateral_scale) < 1e-6 or abs(self.params.forward_scale) < 1e-6:
        cloudlog.error(f"Invalid calibration scale: lateral={self.params.lateral_scale}, forward={self.params.forward_scale}")
        return x_raw, y_raw

    x_cal = (x_raw - self.params.lateral_offset) / self.params.lateral_scale
    y_cal = (y_raw - self.params.forward_offset) / self.params.forward_scale
    return x_cal, y_cal
```

---

### 🔴 Issue #3: Missing Parameter Validation
**File**: `calibration.py:49-55`, `calibration.py:468`
**Severity**: CRITICAL - Accuracy degradation
**Impact**: Bad calibration activates and makes depth worse

**Problem**:
- `is_valid()` method exists but is NEVER CALLED
- `apply_calibration()` only checks `is_calibrated`, not `is_valid()`
- No validation of scale/offset bounds
- No NaN/Inf checks

**Fix 1 - Strengthen is_valid()**:
```python
def is_valid(self) -> bool:
    """Check if calibration parameters are valid and safe to use."""
    # Basic checks
    if not (self.is_calibrated and
            self.lateral_r2 > 0.9 and
            self.forward_r2 > 0.9 and
            self.lateral_samples >= 50 and
            self.forward_samples >= 50):
        return False

    # Validate scale factors are reasonable (near 1.0)
    if not (0.5 < self.lateral_scale < 2.0):
        return False
    if not (0.5 < self.forward_scale < 2.0):
        return False

    # Validate offsets are small (<2m)
    if abs(self.lateral_offset) > 2.0:
        return False
    if abs(self.forward_offset) > 2.0:
        return False

    # Validate no NaN/Inf
    import math
    if not (math.isfinite(self.lateral_scale) and math.isfinite(self.forward_scale) and
            math.isfinite(self.lateral_offset) and math.isfinite(self.forward_offset)):
        return False

    return True
```

**Fix 2 - Use is_valid() in apply_calibration()**:
```python
def apply_calibration(self, x_raw: float, y_raw: float) -> Tuple[float, float]:
    # Use is_valid() instead of just is_calibrated
    if not self.params.is_valid():  # ← CHANGE THIS LINE
        return x_raw, y_raw

    # ... rest of code ...
```

---

### 🔴 Issue #4: Dead Code - groundd Lane Detection Never Runs
**File**: `groundd.py:401-407` (sample collection), line 372 (condition)
**Severity**: HIGH - Feature disabled
**Impact**: Lateral calibration NEVER improves (samples never collected)

**Problem**:
```python
# groundd.py:372-413
if controller.line_controller is not None:
    all_lanes = controller.detect_lines(...)  # ← line_controller is NEVER initialized
    # ...
    self._collect_lane_calibration_samples(all_lanes, self.sm["modelV2"])  # ← NEVER EXECUTES
```

**`line_controller` is never set** → calibration sample collection is dead code!

**Fix - Option 1 (Remove Dead Code)**:
```python
# Delete lines 371-413 in groundd.py
# Keep only the parts that work
```

**Fix - Option 2 (Implement Line Detection)** - Requires more work:
```python
# In groundd.py __init__ (around line 73):
from openpilot.selfdrive.groundd.line_detector import LineDetector
self.controller.line_controller = LineDetector()
```

**Recommendation**: Use trackd for forward calibration, remove groundd lateral calibration (since we have trackd collecting lead samples which include lateral component).

---

### 🔴 Issue #5: No Outlier Rejection
**File**: `calibration.py:261-273` (add_lane_sample), `275-307` (add_lead_sample)
**Severity**: HIGH - Accuracy degradation
**Impact**: Single glitch corrupts entire calibration

**Problem**:
```python
def add_lane_sample(self, model_lane_x: float, stereo_lane_x: float, confidence: float):
    if confidence < self.MIN_LANE_CONFIDENCE:
        return

    # No outlier rejection! If stereo glitches to 50m lateral, sample is added
    self.lane_samples.append((model_lane_x, stereo_lane_x, confidence))
```

**Fix - Add 3-sigma outlier rejection**:
```python
def add_lane_sample(self, model_lane_x: float, stereo_lane_x: float, confidence: float):
    if confidence < self.MIN_LANE_CONFIDENCE:
        return

    # Outlier rejection: Check if sample is within 3-sigma of existing distribution
    if len(self.lane_samples) >= self.MIN_SAMPLES_FOR_CALIBRATION and self.params.lateral_r2 > 0.5:
        # Compute expected stereo value from model using current calibration
        expected_stereo = model_lane_x * self.params.lateral_scale + self.params.lateral_offset
        residual = abs(stereo_lane_x - expected_stereo)

        # Compute 3-sigma threshold from sample distribution
        stereo_values = np.array([s[1] for s in self.lane_samples])
        model_values = np.array([s[0] for s in self.lane_samples])
        residuals = stereo_values - (model_values * self.params.lateral_scale + self.params.lateral_offset)
        threshold = 3.0 * np.std(residuals)

        if residual > max(threshold, 1.0):  # At least 1m threshold
            cloudlog.warning(f"Rejecting lane outlier: residual={residual:.2f}m > threshold={threshold:.2f}m")
            return

    self.lane_samples.append((model_lane_x, stereo_lane_x, confidence))
```

---

### 🔴 Issue #6: Potential Coordinate Frame Confusion
**File**: `calibration.py:33-43`, `calibration.py:139`, `calibration.py:174-176`
**Severity**: MEDIUM-HIGH - Needs verification
**Impact**: Possible X/Y axis swap (lateral vs forward)

**Problem**: Comments and variable names are inconsistent

```python
# Line 33-43: Comments say:
# Lateral calibration (X-axis, from lane lines)  ← Says X is lateral
# Forward calibration (Y-axis, from lead vehicle) ← Says Y is forward

# Line 139: Comment says:
# (X, Y, Z) in device frame (x=forward, y=right, z=down)  ← Says X is forward!

# Line 174-176: Code does:
X = ray_x_corrected * depth_raw  # ray_x comes from pixel_x (lateral)
Y = ray_y_final * depth_raw      # ray_y comes from pixel_y + rotation

# Openpilot standard (camera.py):
# device frame is x->forward, y->right, z->down
```

**ANALYSIS NEEDED**: The code might actually be correct because `ray_y_final` includes yaw rotation which mixes axes. But the parameter naming is backwards:
- `lateral_scale` should apply to device Y (right)
- `forward_scale` should apply to device X (forward)

**Fix**: Rename parameters for clarity:
```python
@dataclass
class CalibrationParameters:
    # RIGHT calibration (Y-axis in device frame, from lane lines)
    right_scale: float = 1.0      # Renamed from lateral_scale
    right_offset: float = 0.0     # Renamed from lateral_offset
    right_r2: float = 0.0
    right_samples: int = 0

    # FORWARD calibration (X-axis in device frame, from lead vehicles)
    forward_scale: float = 1.0
    forward_offset: float = 0.0
    forward_r2: float = 0.0
    forward_samples: int = 0
```

**OR** verify that the rotation math is correct and document it clearly.

---

## HIGH Priority (Fix Soon)

### 🟡 Issue #7: Missing Shape Validation
**File**: `stereod.py:1034`
**Severity**: MEDIUM
**Impact**: Crash if xyz_map has unexpected shape

**Fix**:
```python
# Before line 1034, add:
if xyz_map_raw.shape[2] != 3:
    cloudlog.error(f"Invalid xyz_map shape: {xyz_map_raw.shape}, expected (H, W, 3)")
    continue

depth_raw = xyz_map_raw[:, :, 1]
```

---

### 🟡 Issue #8: Type Confusion in groundd
**File**: `groundd.py:494`
**Severity**: MEDIUM
**Impact**: Silent failure if lane types don't match

**Fix**:
```python
try:
    if hasattr(model_lane, 'x') and hasattr(stereo_lane, 'x'):
        if len(model_lane.x) > sample_idx and len(stereo_lane.x) > sample_idx:
            model_x = float(model_lane.x[sample_idx])
            stereo_x = float(stereo_lane.x[sample_idx])

            if abs(model_x) < 10.0 and abs(stereo_x) < 10.0:
                self.vision_calibrator.add_lane_sample(model_x, stereo_x, model_prob)
except (AttributeError, TypeError, IndexError) as e:
    cloudlog.warning(f"Lane calibration sample failed: {e}")
```

---

## Summary Statistics

| Severity | Count | Files Affected |
|----------|-------|----------------|
| CRITICAL | 6 | calibration.py, stereod.py, groundd.py, trackd.py |
| HIGH | 2 | stereod.py, groundd.py |
| MEDIUM | 6 | calibration.py, groundd.py, trackd.py |
| LOW | 2 | stereod.py, calibration.py |

**Total Issues**: 16
**Lines of Code Affected**: ~150 lines need changes
**Estimated Fix Time**: 2-3 hours

---

## Recommended Fix Order

1. **Issue #1** - Remove duplicate Params writers (5 min)
2. **Issue #2** - Add division by zero checks (10 min)
3. **Issue #3** - Add parameter validation (15 min)
4. **Issue #4** - Remove dead code in groundd (5 min) OR implement properly (1 hour)
5. **Issue #5** - Add outlier rejection (30 min)
6. **Issue #6** - Verify coordinate frames and rename if needed (1 hour)

**Critical path**: Issues #1, #2, #3 must be fixed before deployment.

---

## Files Requiring Changes

1. `selfdrive/stereod/calibration.py` - Issues #2, #3, #5, #6
2. `selfdrive/stereod/stereod.py` - Issue #7
3. `selfdrive/groundd/groundd.py` - Issues #1, #4, #8
4. `selfdrive/trackd/trackd.py` - Issue #1

---

**Next Step**: Apply fixes in priority order, starting with Issue #1 (race condition).
