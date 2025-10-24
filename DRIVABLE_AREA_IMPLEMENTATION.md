# Drivable Area Implementation Summary

**Date:** 2025-10-24
**Status:** Implemented, pending PP-LiteSeg integration and real hardware testing

---

## What Was Implemented

### 1. Cereal Schema Changes ✅

**File:** `cereal/log.capnp`

**Added:**
- `Point2D` struct for 2D coordinates
- `StereoDrivableArea` message with:
  - Lateral boundaries at 7 fixed distances (0-30m)
  - Forward distance constraints (min/max drivable distance)
  - Confidence map (downsampled 4x)
  - Data source flags
- `CameraObject.ObstacleType` enum (unknown, vehicle, bump, speedBump, debris)
- `CameraObject.obstacleType` field

**Schema rebuilt:** ✅ `scons -u -j$(nproc) cereal/`

### 2. Stereod Drivable Area Computation ✅

**File:** `selfdrive/stereod/stereod.py`

**Added Methods:**

```python
def _estimate_ground_plane(xyz_map, road_mask) -> (ground_height, ground_plane_map)
```
- Estimates ground plane height from road surface points
- Fallback: lower 60% of frame if no road mask
- Uses median for robustness (outlier rejection)

```python
def _create_yolo_exclusion_mask(detections) -> exclusion_mask
```
- Creates pixel mask of YOLO-detected vehicles
- Uses segmentation masks when available (pixel-precise)
- Falls back to bounding boxes
- Note: Currently empty (TACO model has no vehicles)

```python
def _compute_drivable_area(xyz_map, seg_mask, yolo_detections, ground_plane_map) -> (drivable_mask, metadata)
```
- 4-way fusion logic:
  1. Road mask (from PP-LiteSeg OR lower 60% fallback)
  2. Valid stereo depth (missing depth = pothole)
  3. Height deviation < 15cm (no major bumps)
  4. No YOLO vehicles
- Morphological cleanup (closing with 7x7 ellipse kernel)
- Extracts metadata (boundaries, distances, width)

```python
def _extract_drivable_metadata(drivable_mask, xyz_map) -> metadata_dict
```
- Extracts lateral boundaries at [0,5,10,15,20,25,30]m
- Computes min/max drivable distance
- Calculates average drivable width

**Main Loop Integration:**
- Computes ground plane after stereo matching
- Computes drivable area after YOLO inference
- Publishes `stereoDrivableArea` message at 15 Hz
- Logs drivable area stats every 4 seconds

**Publisher Added:**
- `PubMaster(['stereoCameraObjects', 'stereoDrivableArea'])`

### 3. Documentation ✅

**Created:**
- `selfdrive/stereod/DRIVABLE_AREA_ARCHITECTURE.md` - Complete architecture design

**Removed (superseded):**
- `VOXEL_VS_YOLO_ANALYSIS.md`
- `EFFICIENT_UNKNOWN_DETECTION.md`
- `POTHOLE_BUMP_DETECTION.md`
- `REALTIME_VOXEL_OPTIMIZATION.md`
- `UNIFIED_UNEVEN_GROUND_DETECTION.md`

---

## Current Functionality

### Inputs
- **Stereo depth map** (`xyz_map`): 3D coordinates from SGBM stereo matching
- **YOLO detections**: Currently TACO model (garbage, not vehicles)
- **Road mask**: Currently fallback (lower 60% of frame)

### Processing
1. **Ground plane estimation:** Median height of road surface points
2. **Drivable area fusion:**
   - Road mask (geometric fallback)
   - Valid depth (excludes potholes as missing depth)
   - Height check (allows up to 15cm bumps)
   - Vehicle exclusion (currently no vehicles detected)
3. **Metadata extraction:** Boundaries, distances, width

### Outputs
- **`stereoDrivableArea` message** (15 Hz):
  - `leftBoundary` / `rightBoundary`: Lateral edges at 7 distances
  - `minDrivableDistance`: Closest non-drivable obstacle
  - `maxDrivableDistance`: Farthest visible drivable surface
  - `drivableWidth`: Average lane width
  - `hasStereoDepth`: True
  - `hasSegmentation`: False (pending PP-LiteSeg)
  - `hasGroundPlane`: True if ground estimation succeeded

---

## Pending Integrations

### 1. PP-LiteSeg Road Segmentation
**Status:** Not yet integrated

**Required:**
- Convert PP-LiteSeg ONNX → RKNN for RK3588 NPU
- Create `roadSegmentation` publisher (similar to modelV2)
- Subscribe in stereod: `self.seg_sock = messaging.sub_sock("roadSegmentation")`
- Update `_compute_drivable_area` to use actual seg_mask

**When integrated:**
- Set `hasSegmentation = True`
- More accurate road boundaries (vs geometric fallback)
- Handles intersections, parking lots, complex geometry

### 2. YOLO Model Retraining
**Status:** Current model is TACO (garbage detection)

**Required:**
- Retrain YOLOv8-seg on vehicle dataset (car, truck, bus, motorcycle, bicycle)
- Update `VEHICLE_CLASSES` in `_create_yolo_exclusion_mask`
- Optionally add road hazard classes (debris, pothole)

**When retrained:**
- Vehicles correctly excluded from drivable area
- Better obstacle detection for trackd

### 3. STARD Integration
**Status:** Not yet implemented

**Required:**
- Subscribe to `stereoDrivableArea` in `selfdrive/navd/stard.py`
- Use lateral boundaries for trajectory constraint checking
- Use `minDrivableDistance` for emergency braking distance
- Implement drivable area violation warnings

**Example:**
```python
# stard.py
self.drivable_sock = messaging.sub_sock("stereoDrivableArea")

# In update loop
drivable_msg = messaging.recv_one_or_none(self.drivable_sock)
if drivable_msg:
    # Check if trajectory stays within boundaries
    for i, d in enumerate([0, 5, 10, 15, 20, 25, 30]):
        left = drivable_msg.stereoDrivableArea.leftBoundary[i]
        right = drivable_msg.stereoDrivableArea.rightBoundary[i]
        # Validate ego trajectory at distance d
```

---

## Testing Plan

### Phase 1: Unit Testing (Can Do Now)
- [ ] Ground plane estimation with synthetic depth map
- [ ] Drivable area computation with perfect inputs
- [ ] Metadata extraction (boundaries, distances)
- [ ] Edge cases (no valid depth, empty detections)

### Phase 2: Integration Testing (After PP-LiteSeg)
- [ ] Real stereo depth + PP-LiteSeg road mask fusion
- [ ] Drivable area boundaries match road edges
- [ ] Missing depth correctly marks non-drivable (potholes)
- [ ] Height deviations correctly filtered (bumps > 15cm)

### Phase 3: Real-World Testing
- [ ] Straight road: stable boundaries, consistent width
- [ ] Curved road: boundaries follow curvature
- [ ] Pothole: missing depth → non-drivable area
- [ ] Speed bump: height > 15cm → non-drivable or slow zone
- [ ] STARD responds to drivable area constraints

---

## Performance Analysis

### Computational Cost (Estimated)
| Operation | Time | Notes |
|-----------|------|-------|
| Ground plane estimation | 0.2ms | Median of road points |
| Height deviation map | 0.5ms | Vectorized array ops |
| YOLO exclusion mask | 0.5ms | Currently empty (no vehicles) |
| Drivable area fusion | 1.5ms | 4-way bitwise AND + morphology |
| Metadata extraction | 0.5ms | Boundary extraction at 7 distances |
| **Total overhead** | **3.2ms** | ✅ 4.8% of 66ms budget |

**Current stereo loop timing:**
- Stereo matching: ~25ms
- YOLO inference: ~8ms
- Object detection: ~2ms
- **Drivable area: ~3ms** (NEW)
- Total: ~38ms / 66ms = **58% utilization** ✅

### Memory Overhead
- Ground plane map: 1280×720×4 bytes = 3.7 MB (temporary)
- Drivable mask: 1280×720×1 byte = 0.9 MB (temporary)
- Metadata: ~200 bytes (published)
- Total: ~4.6 MB peak (acceptable)

---

## Configuration

**Environment Variables** (not yet added, can be added later):
```bash
# Drivable area parameters
export STEREO_DRIVABLE_ENABLE="1"
export STEREO_DRIVABLE_MAX_HEIGHT="0.15"      # 15cm max bump height
export STEREO_DRIVABLE_MIN_DEPTH="0.5"        # 0.5m min valid depth
export STEREO_DRIVABLE_MAX_DEPTH="50.0"       # 50m max depth

# Ground plane estimation
export STEREO_GROUND_PLANE_METHOD="median"    # median | ransac | adaptive
```

---

## Next Steps

### Immediate (No Hardware Needed)
1. ✅ Cereal schema implemented
2. ✅ Stereod drivable area computation implemented
3. ✅ Documentation created
4. ⏳ Unit tests for drivable area methods

### Short Term (After PP-LiteSeg Conversion)
5. Convert PP-LiteSeg ONNX → RKNN on x86_64 PC
6. Create `roadSegmentation` publisher daemon
7. Integrate PP-LiteSeg output into stereod
8. Test drivable area with real road segmentation

### Medium Term (After YOLO Retraining)
9. Retrain YOLOv8-seg on vehicle dataset
10. Update VEHICLE_CLASSES in stereod
11. Test vehicle exclusion from drivable area

### Long Term (STARD Integration)
12. Implement STARD drivable area consumption
13. Add trajectory constraint checking
14. Add emergency braking based on minDrivableDistance
15. Real-world validation on test routes

---

## Summary

**Implemented:**
- ✅ Cereal schema for `StereoDrivableArea` message
- ✅ Ground plane estimation from stereo depth
- ✅ 4-way drivable area fusion (depth + height + road mask + vehicles)
- ✅ Metadata extraction (boundaries, distances, width)
- ✅ Publishing at 15 Hz in stereod main loop
- ✅ Logging for debugging

**Pending:**
- ⏳ PP-LiteSeg integration (need ONNX→RKNN conversion)
- ⏳ YOLO model retraining for vehicles
- ⏳ STARD integration for trajectory planning
- ⏳ Real hardware testing

**Performance:**
- Overhead: 3.2ms per frame (4.8% of budget)
- Total stereo loop: 38ms / 66ms = 58% utilization
- Memory: 4.6 MB peak (temporary buffers)

**Key Insight:**
Potholes don't need explicit detection - they're implicitly non-drivable due to missing stereo depth (stereo matching fails on dark/textureless holes). This is more reliable than trying to classify depressions directly.
