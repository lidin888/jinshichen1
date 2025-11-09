# Coordinate Frame Analysis - Issue #6

**Date**: 2025-11-10
**Status**: ✅ **BUG CONFIRMED** - Coordinate frame transformation missing

---

## Frame Definitions (Openpilot Standard)

### Device Frame
```
x → forward (longitudinal)
y → right (lateral)
z → down (vertical)
```

### View/Camera Frame
```
x → right (lateral)
y → down (vertical)
z → forward (longitudinal)
```

### Transformation Matrix
From `common/transformations/camera.py:95-99`:
```python
device_frame_from_view_frame = [
  [0, 0, 1],  # device_x = view_z
  [1, 0, 0],  # device_y = view_x
  [0, 1, 0]   # device_z = view_y
]
```

Meaning:
- `device_x (forward) = view_z (forward)` ✓
- `device_y (right) = view_x (right)` ✓
- `device_z (down) = view_y (down)` ✓

---

## Current Code Analysis

### Step 1: Pixel to Camera Ray (calibration.py:172-175)
```python
ray_x = (pixel_x - cx) / focal_length  # Horizontal pixel → view_x (RIGHT)
ray_y = (pixel_y - cy) / focal_length  # Vertical pixel → view_y (DOWN)
ray_z = 1.0                            # Depth direction → view_z (FORWARD)
```

**Status**: ✅ CORRECT - This is in view/camera frame

### Step 2: Pitch Rotation (lines 183-185)
```python
# Rotate around X-axis (affects Y-Z plane)
ray_y_corrected = ray_y * cos_pitch - ray_z * sin_pitch
ray_z_corrected = ray_y * sin_pitch + ray_z * cos_pitch
```

**Status**: ✅ CORRECT - Standard pitch rotation in view frame

### Step 3: Yaw Rotation (lines 191-193)
```python
# Rotate around Z-axis (affects X-Y plane)
ray_x_corrected = ray_x * cos_yaw - ray_y_corrected * sin_yaw
ray_y_final = ray_x * sin_yaw + ray_y_corrected * cos_yaw
```

**Status**: ✅ CORRECT - Standard yaw rotation in view frame

### Step 4: Scale by Depth (lines 198-200)
```python
X = ray_x_corrected * depth_raw  # ❌ Treating as device_x (forward)
Y = ray_y_final * depth_raw      # ❌ Treating as device_y (right)
Z = ray_z_corrected * depth_raw  # ❌ Treating as device_z (down)
```

**Status**: ❌ **BUG** - Output is still in VIEW FRAME, not DEVICE FRAME!

---

## The Bug

### What We Have (View Frame)
```
X = ray_x_corrected * depth  → view_x (RIGHT)
Y = ray_y_final * depth      → view_y (DOWN)
Z = ray_z_corrected * depth  → view_z (FORWARD)
```

### What We Need (Device Frame)
```
device_x = view_z  → FORWARD
device_y = view_x  → RIGHT
device_z = view_y  → DOWN
```

### Current Assignment (WRONG)
```python
return X, Y, Z  # Returns (RIGHT, DOWN, FORWARD) but caller expects (FORWARD, RIGHT, DOWN)
```

---

## Impact Assessment

### Downstream Consumers
All code that uses `correct_depth_point()` expects device frame:
- `apply_calibration()` - Expects X=lateral, Y=forward ❌
- `depth_to_point_cloud()` - Returns XYZ to VisionIPC ❌
- `get_calibrated_point()` - Used by groundd/gridd ❌

### Symptoms
1. **Lateral measurements appear as forward distance**
2. **Forward measurements appear as lateral position**
3. **Height measurements appear as forward distance**

**Example**: A lane line 2m to the right should be:
- `device_y = 2.0` (lateral)
- But current code returns `device_x = 2.0` (forward!)

---

## The Fix

### Option 1: Apply Transformation Matrix (CORRECT)
```python
# Step 4: Scale by depth (still in view frame)
view_x = ray_x_corrected * depth_raw  # RIGHT
view_y = ray_y_final * depth_raw      # DOWN (after pitch rotation)
view_z = ray_z_corrected * depth_raw  # FORWARD (after pitch rotation)

# Step 5: Transform to device frame
device_x = view_z  # FORWARD
device_y = view_x  # RIGHT
device_z = view_y  # DOWN

return device_x, device_y, device_z
```

### Option 2: Direct Assignment (SIMPLER)
```python
# Step 4: Scale and transform in one step
X_device = ray_z_corrected * depth_raw      # FORWARD (was Z)
Y_device = ray_x_corrected * depth_raw      # RIGHT (was X)
Z_device = ray_y_final * depth_raw          # DOWN (was Y after pitch)

return X_device, Y_device, Z_device
```

---

## Calibration Parameter Impact

### Current Parameter Names
```python
lateral_scale    # Applied to X (which is actually RIGHT) ✓ CORRECT
lateral_offset   # Applied to X (which is actually RIGHT) ✓ CORRECT

forward_scale    # Applied to Y (which is actually DOWN) ❌ WRONG
forward_offset   # Applied to Y (which is actually DOWN) ❌ WRONG
```

### After Fix
The parameter names are actually **CORRECT**:
- `lateral_*` applies to lateral (Y in device frame, X in view frame) ✓
- `forward_*` applies to forward (X in device frame, Z in view frame) ✓

**BUT** the code is applying them to the wrong axes because we never did the view→device transformation!

---

## Root Cause

The comment on line 163 claims:
```python
Returns:
  (X, Y, Z) in device frame (x=forward, y=right, z=down)
```

But the code never actually transforms from view frame to device frame. It just returns the view frame coordinates and **claims** they're in device frame.

---

## Verification

### Test Case: Pixel at Center, 10m depth
**Input**: pixel_x=cx, pixel_y=cy, depth=10m (no pitch/yaw)

**Current Code Returns**:
```
X = 0 (actually view_x = RIGHT)
Y = 0 (actually view_y = DOWN)
Z = 10 (actually view_z = FORWARD)
```

**Expected Device Frame**:
```
device_x = 10 (FORWARD)
device_y = 0 (RIGHT)
device_z = 0 (DOWN)
```

**Current code is WRONG**: Returns (0, 0, 10) instead of (10, 0, 0)

---

## Fix Implementation

### File: calibration.py:198-202
```python
# BEFORE (WRONG):
X = ray_x_corrected * depth_raw
Y = ray_y_final * depth_raw
Z = ray_z_corrected * depth_raw
return X, Y, Z

# AFTER (CORRECT):
# Step 4: Scale by depth (view frame)
view_x = ray_x_corrected * depth_raw      # RIGHT
view_y = ray_y_final * depth_raw          # DOWN
view_z = ray_z_corrected * depth_raw      # FORWARD

# Step 5: Transform to device frame
device_x = view_z  # FORWARD = view_z
device_y = view_x  # RIGHT = view_x
device_z = view_y  # DOWN = view_y

return device_x, device_y, device_z
```

### Same Fix Needed in correct_depth_map() (lines 240-245)

---

## Severity: CRITICAL

This bug affects **ALL depth measurements**. Every XYZ coordinate is swapped:
- Lane lines appear in wrong position
- Lead vehicles have wrong coordinates
- Object detection is unreliable

**Impact**: System appears to work but all spatial reasoning is incorrect.

**Priority**: FIX IMMEDIATELY before any testing

---

## Recommendation

Apply fix to both methods:
1. `correct_depth_point()` (line 198-202)
2. `correct_depth_map()` (line 240-245)

Then verify all downstream code still works correctly.
