# `lined` - Line Detection Daemon Design

## Overview

**`lined`** is a dedicated daemon in the stereod pipeline that detects both **stop lines** (for TLSC) and **lane lines** (for lateral control cross-checking). It follows the same architectural pattern as `groundd` and `voxeld`.

## Why a Separate Daemon?

### Problem: CPU Waste + Incompatibility
- **Before**: TLSC runs Hough lines, lane keeping might run separate detection
- **Issue 1**: Running line detection multiple times wastes CPU
- **Issue 2**: Hough lines (straight segments) incompatible with openpilot's polynomial lane lines (modelV2.laneLines)

### Solution: Unified Detection with Hybrid Approach
- **Run ONCE**: Single detection pipeline for all line types
- **Publish**: Other processes subscribe to `lineObjects`
- **Hybrid Format**:
  - **Stop lines**: Hough lines (straight, perfect for TLSC)
  - **Lane lines**: Polynomial curves (compatible with modelV2 for cross-checking)

## Architecture

```
stereod pipeline (existing):
  Left Camera + Right Camera → Stereo Match → Depth Map
  Left Rectified → YOLOv8n-seg → Objects
         ↓
    stereoObjects + Depth Map
         ↓
   ┌─────────────┐
   │   lined     │ 20 Hz daemon (subscribes to stereod output)
   │  (big core) │
   └─────────────┘
         │
         ├─→ Hough Line Transform (on left rectified)
         │   └─→ Detect horizontal lines (stop lines)
         │   └─→ Project to 3D using depth map
         │
         └─→ Polynomial Curve Fitting
             └─→ Fit vertical edge points (lane lines)
             └─→ Project to 3D using depth map
         ↓
   lineObjects message (3D coordinates)
         ↓
    ┌────┴────┐
    ↓         ↓
  TLSC   Lane Keeping
  (uses   (cross-checks
   stop    with modelV2
   lines)  lane lines)

Key: Uses stereod's rectified left frame + depth map for 3D projection
```

## Message Format (cereal)

### lineObjects
```capnp
struct LineObjects {
  # Stop lines (Hough lines - STRAIGHT)
  stopLines: List(StopLine)
    - x1, y1, x2, y2 (pixel coordinates)
    - distance (meters, forward)
    - lateralOffset (meters, lateral)
    - prob (confidence)
    - trackId (persistent tracking)

  # Lane lines (Polynomial curves - COMPATIBLE)
  laneLines: List(XYZTData)  # [left, right]
    - x, y, z, t arrays (33 points)
    - Compatible with modelV2.laneLines
    - Can cross-check with vision model

  laneLinesProb: List(Float32)  # [left, right]
}
```

## Detection Strategy

### Stop Lines (Hough Lines)
**Why Hough?** Stop lines ARE straight - no need for polynomial fitting

1. **ROI**: 60%-80% of frame (road surface only)
2. **Filter**: Horizontal lines only (0-10° angle)
3. **Validate**: Wide (≥40% frame width), centered
4. **Output**: Straight line segments with 3D distance estimate

**Use Case**: TLSC precise stopping

### Lane Lines (Polynomial Curves) ✅ IMPLEMENTED
**Why Polynomial?** Compatible with openpilot's modelV2.laneLines format

**Implementation Strategy**:
1. **Hough Detection**: Use same Hough transform to detect vertical/diagonal lines
2. **Point Extraction**: Sample points along detected line segments (every 10 pixels)
3. **Polynomial Fit**: Fit 2nd degree polynomial (x = a*y² + b*y + c)
4. **Resample**: Generate 33 points from near to far (same as modelV2)
5. **3D Projection**: Project to 3D using depth map (XYZTData format)
6. **Confidence**: R² score from polynomial fit quality

**Use Case**: Cross-check with vision model, backup lateral control

**Key Benefits**:
- Uses existing Hough line segments (no extra CPU cost)
- Polynomial fitting adds ~4ms (still under 20ms total)
- Output format identical to modelV2.laneLines
- Can cross-check: `if lined.laneLinesProb[0] > 0.8 and modelV2.laneLineProbs[0] > 0.8: high_confidence_steering()`

## Benefits

### 1. CPU Efficiency
- **Single detection**: Run Hough + polynomial fitting ONCE
- **Shared preprocessing**: Grayscale, blur, edges computed once
- **Batch processing**: Process both line types in same pass

### 2. Data Compatibility
- **Stop lines**: Simple straight lines (perfect for TLSC)
- **Lane lines**: Polynomial curves (same format as modelV2)
- **Cross-checking**: Can compare lined.laneLines vs modelV2.laneLines for reliability

### 3. Architecture Consistency
- **Follows groundd pattern**: Subscribe to camera, publish objects
- **Real-time**: Runs on big cores at 20 Hz
- **Messaging**: Standard cereal pub/sub
- **Tracking**: Can add trackIds for persistent line tracking

## Integration

### TLSC (Traffic Light Speed Controller)
```python
# Subscribe to lineObjects
sm = messaging.SubMaster(['lineObjects', 'groundObjects'])

# Get nearest stop line
if sm.updated['lineObjects']:
  stop_lines = sm['lineObjects'].stopLines
  if stop_lines:
    nearest = min(stop_lines, key=lambda l: l.distance)
    stop_distance = nearest.distance
    # Use for precise stopping
```

### Lane Keeping (Future)
```python
# Cross-check vision vs classical
vision_lanes = sm['modelV2'].laneLines  # Neural network
classical_lanes = sm['lineObjects'].laneLines  # Hough + polynomial

# If vision confident, use vision
# If vision uncertain, use classical as backup
# If both agree, high confidence steering
```

## Performance

| Metric | Value | Notes |
|--------|-------|-------|
| **Frequency** | 20 Hz | Same as groundd |
| **Processing Time** | ~15ms | Hough + polynomial fitting |
| **CPU Impact** | Low | Only when vehicle moving |
| **Core Allocation** | Big cores | Priority 54 |

### Breakdown:
- ROI extraction (RGA): ~0.5ms
- Grayscale + blur: ~2ms
- Canny edges: ~3ms
- Hough lines: ~5ms
- Polynomial fit: ~4ms
- **Total**: ~15ms (non-blocking, 20Hz = 50ms period)

## Future Enhancements

### 1. Persistent Line Tracking
- Assign trackIds to stop lines
- Track lane lines across frames
- Smooth transitions, reduce jitter

### 2. Sensor Fusion
- Combine lined.laneLines + modelV2.laneLines
- Weighted average based on confidence
- Fallback when vision model uncertain

### 3. Road Edge Detection
- Detect curbs, road boundaries
- Useful for narrow roads without lane markings
- Extend XYZTData to include road edges

## Comparison: Hough vs Polynomial

| Line Type | Method | Format | Reason |
|-----------|--------|--------|--------|
| **Stop lines** | Hough | Straight segments | Stop lines ARE straight |
| **Lane lines** | Polynomial | XYZTData (33 points) | Lanes curve, need polynomial |

**Key Insight**: Don't force polynomial fitting on straight lines, and don't use straight lines for curves!

## Summary

`lined` daemon provides **efficient, compatible line detection** for both stop lines and lane lines:

✅ **Stop lines**: Hough lines (straight) → TLSC
✅ **Lane lines**: Polynomial curves (XYZTData) → Lane keeping cross-check
✅ **CPU efficient**: Single detection pass
✅ **Compatible**: Works with existing openpilot formats
✅ **Reliable**: Can cross-check with modelV2 for confidence

This hybrid approach gives the best of both worlds! 🎯
