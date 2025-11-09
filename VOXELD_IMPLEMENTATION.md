# voxeld Implementation - Complete Separation of Voxel Tracking

## Summary

Successfully separated voxel-based unknown obstacle detection from `stereod` into a dedicated `voxeld` daemon with:
- **Spatial detection**: 3D voxel clustering on point clouds
- **Temporal tracking**: SORT-based multi-frame tracking with stable `trackId`
- **YOLO fusion**: Suppresses voxel clusters overlapping with known YOLO detections
- **Enable/disable**: Param-based on/off control (`EPVoxelEnabled`)
- **Geometry classification**: Heuristic-based obstacle type detection

---

## Architecture Changes

### Before (Coupled)
```
stereod:
  ├─ Stereo depth computation
  ├─ YOLO detection (YOLOv8n-seg)
  ├─ PP-LiteSeg segmentation
  └─ Voxel clustering (mixed with YOLO detections)
       ↓
  stereoObjects (YOLO + voxel combined)
       ↓
  ┌────┴─────┐
  ↓          ↓
gridd      groundd
```

**Problems:**
- No temporal tracking for voxel clusters (new trackId every frame)
- Voxel processing tightly coupled to stereod
- No way to disable voxel detection independently

### After (Separated)
```
stereod:
  ├─ Stereo depth computation
  ├─ YOLO detection (YOLOv8n-seg)
  ├─ PP-LiteSeg segmentation
  └─ Publishes: stereoObjects (YOLO only), VisionIPC depth

voxeld (NEW):
  ├─ Subscribes: VisionIPC depth (XYZ point cloud)
  ├─ Subscribes: stereoObjects (for YOLO suppression)
  ├─ Spatial: Voxel clustering (flood-fill 0.4×0.4×0.4m)
  ├─ Fusion: Suppress YOLO overlaps (IOU > 0.2)
  ├─ Temporal: SORT tracking (3D IOU + centroid distance)
  ├─ Classification: Geometry-based obstacle types
  └─ Publishes: voxelObjects

gridd:
  ├─ Subscribes: stereoObjects (YOLO vehicles)
  ├─ Subscribes: voxelObjects (dynamic unknowns)
  └─ Filters: unknown, tollGate → occupancyGrid

groundd:
  ├─ Subscribes: stereoObjects (YOLO static obstacles)
  ├─ Subscribes: voxelObjects (ground obstacles)
  └─ Filters: bump, speedBump, debris → groundObjects
```

**Benefits:**
✅ Stable `trackId` across frames (SORT tracking)
✅ Independent enable/disable (`EPVoxelEnabled` param)
✅ Clean separation of concerns
✅ YOLO suppression prevents duplicate detections
✅ Geometry-based classification routes to correct consumer

---

## Files Created

### 1. `/selfdrive/voxeld/voxeld.py`
Main daemon implementation:
- Subscribes to stereo depth and YOLO detections
- Performs voxel clustering + YOLO suppression
- Tracks clusters with SORT algorithm
- Publishes `voxelObjects` message

### 2. `/selfdrive/voxeld/voxel_tracker.py`
SORT-based tracker:
- `VoxelDetection`: Single-frame cluster
- `VoxelTrack`: Multi-frame track with velocity
- `VoxelTracker`: SORT implementation with 3D IOU matching
- Hyperparameters: `max_age`, `min_hits`, `iou_threshold`

### 3. `/selfdrive/voxeld/__init__.py`
Package exports

### 4. `/selfdrive/voxeld/README.md`
Complete documentation (architecture, configuration, integration)

---

## Files Modified

### 1. `cereal/log.capnp`
Added new message schemas:
```capnp
struct VoxelObject {
  trackId: Int32           # Stable ID across frames
  dRel, yRel, vRel: Float32
  extent: List(Float32)    # [width_x, height_y, length_z]
  age, hits: UInt32        # Tracking metadata
  obstacleType: ObstacleType
  suppressedByYolo: Bool
}

struct VoxelObjects {
  timestamp: UInt64
  objects: List(VoxelObject)
  totalClusters, yoloSuppressed, tracked: UInt32
}
```

Added to event union:
```capnp
voxelObjects @207 :VoxelObjects;
```

### 2. `selfdrive/stereod/stereod.py`
Removed:
- `from .voxel import voxel_obstacles`
- `_unknown_obstacles_from_depth()` method
- Voxel clustering code (lines 919-996)
- Voxel environment variables (UNKNOWN_*, lines 93-108)

Now only publishes **YOLO detections** in `stereoObjects`.

### 3. `selfdrive/gridd/gridd.py`
Added:
- Subscribe to `voxelObjects`
- `_fuse_voxel()` method to process dynamic voxel obstacles
- Filters for `unknown` and `tollGate` types only

### 4. `selfdrive/groundd/groundd.py`
Added:
- Subscribe to `voxelObjects`
- `_extract_voxel_ground_objects()` method
- Filters for `bump`, `speedBump`, `debris` types only

---

## Configuration

### Parameters (Params)

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `EPVoxelEnabled` | bool | `True` | Enable/disable voxeld daemon |
| `EPVoxelAvailable` | bool | - | Health status (read-only) |

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `VOXEL_SIZE` | `0.4,0.4,0.4` | Voxel cell size (x,y,z) in meters |
| `VOXEL_MAX_DISTANCE` | `30.0` | Max detection distance (meters) |
| `VOXEL_MIN_POINTS` | `80` | Min points per cluster |
| `VOXEL_IOU_SUPPRESS` | `0.2` | IOU threshold for YOLO suppression |
| `VOXEL_TRACKER_MAX_AGE` | `5` | Max frames without update |
| `VOXEL_TRACKER_MIN_HITS` | `3` | Min detections before publishing |
| `VOXEL_TRACKER_IOU_THRESHOLD` | `0.1` | Min 3D IOU for association |
| `VOXEL_TRACKER_MAX_DISTANCE` | `5.0` | Max centroid distance (meters) |

---

## Enable/Disable voxeld

### Via Python (Params)
```python
from openpilot.common.params import Params

params = Params()

# Disable voxeld
params.put_bool("EPVoxelEnabled", False)

# Enable voxeld
params.put_bool("EPVoxelEnabled", True)

# Check availability
available = params.get_bool("EPVoxelAvailable")
print(f"voxeld available: {available}")
```

### Via UI (TODO)
Add toggle to `selfdrive/ui/qt/offroad/settings.cc`:
```cpp
ParamControl* voxel_toggle = new ParamControl(
  "EPVoxelEnabled",
  "Enable Voxel Unknown Obstacle Detection",
  "Detect and track unknown obstacles not recognized by YOLO using voxel clustering",
  "",
  this
);
```

---

## Classification Logic

Voxel clusters are classified by 3D geometry and routed to correct consumer:

| Condition | Type | Consumer | Reason |
|-----------|------|----------|--------|
| `y > 1.5m && width > 2.0m` | `tollGate` | gridd | Overhead dynamic obstacle |
| `y < 0.3m && wide && low` | `speedBump` | groundd | Static ground hazard |
| `y < 0.3m && height < 0.2m` | `bump` | groundd | Small ground irregularity |
| `y < 0.3m && height > 0.4m` | `debris` | groundd | Road debris (static) |
| Default | `unknown` | gridd | Assume dynamic for safety |

---

## SORT Tracking Algorithm

### Overview
**SORT** = Simple Online and Realtime Tracking

1. **Prediction**: Constant velocity model updates track positions
2. **Association**: Match detections to tracks using 3D IOU + centroid distance
3. **Update**: Matched tracks update position, velocity, confidence
4. **Birth**: Unmatched detections create new tracks
5. **Death**: Tracks without updates for `max_age` frames are deleted
6. **Confirmation**: Only tracks with `hits >= min_hits` are published

### Cost Function
```python
cost = -iou_3d(detection, track) + 0.1 * centroid_distance(detection, track)
```

Lower cost = better match. Greedy matching selects lowest cost pairs.

### Track Lifecycle
```
Detection → New Track (age=1, hits=1)
  ↓ (matched next frame)
Track Update (age=2, hits=2)
  ↓ (matched again)
Track Update (age=3, hits=3) → CONFIRMED (published)
  ↓ (no match for max_age frames)
Track Deleted
```

---

## Integration Examples

### gridd (Dynamic Voxel Obstacles)
```python
if self.sm.updated.get("voxelObjects", False):
  for obj in self.sm["voxelObjects"].objects:
    # Only process dynamic types
    if obj.obstacleType in [unknown, tollGate]:
      self.grid.mark_box(
        obj.dRel, obj.yRel,
        length=obj.extent[2], width=obj.extent[0],
        prob=obj.prob, cost=obstacle_cost
      )
```

### groundd (Static Ground Obstacles)
```python
if self.sm.updated.get("voxelObjects", False):
  for obj in self.sm["voxelObjects"].objects:
    # Only process static ground types
    if obj.obstacleType in [bump, speedBump, debris]:
      # Process as ground hazard
      ground_objects.append(convert_voxel_to_ground(obj))
```

---

## TODO / Future Enhancements

### Critical (Blocking)
- [ ] **XYZ Streaming**: Add XYZ point cloud to VisionIPC or stereoGround message
  - Current: Depth visualization only (NV12 grayscale)
  - Needed: Full XYZ coordinates (H×W×3 float32)
  - Options:
    1. Add `VISION_STREAM_STEREO_XYZ` to VisionIPC
    2. Embed XYZ in `stereoGround.xyzMap` field

### High Priority
- [ ] **Launch Integration**: Add voxeld to `launch_openpilot.sh` and manager
- [ ] **UI Toggle**: Add enable/disable control to settings panel
- [ ] **Multi-camera Fusion**: Fuse rear-left/rear-right voxel detections
- [ ] **DeepSORT Upgrade**: Add appearance-based re-identification
- [ ] **Learning-based Classification**: Train model on voxel sequences

### Medium Priority
- [ ] **Occlusion Handling**: Predict through occlusions (track hidden objects)
- [ ] **Velocity Validation**: Compare voxel velocity with ego motion
- [ ] **Route Replay Testing**: Validate on real routes with ground truth

---

## Testing

### Unit Tests (TODO)
```bash
pytest selfdrive/voxeld/test/test_voxel_tracker.py
pytest selfdrive/voxeld/test/test_yolo_suppression.py
pytest selfdrive/voxeld/test/test_classification.py
```

### Integration Tests (TODO)
```bash
# Test with route replay
tools/replay/replay <route> --voxeld

# Test enable/disable
python -c "from openpilot.common.params import Params; Params().put_bool('EPVoxelEnabled', False)"
# Verify voxeld exits gracefully

# Test YOLO suppression
# Verify voxel clusters overlapping YOLO detections are not published
```

---

## Build & Deploy

### 1. Build cereal schemas
```bash
scons -u -j$(nproc) cereal/
```

### 2. Test import
```python
from cereal import log
from selfdrive.voxeld import VoxelD

# Verify VoxelObject schema exists
msg = log.VoxelObject.new_message()
print(msg.schema.node.displayName)  # Should print "VoxelObject"
```

### 3. Run voxeld
```bash
python selfdrive/voxeld/voxeld.py
```

---

## Migration Checklist

- [x] Create `selfdrive/voxeld/` directory
- [x] Implement `voxel_tracker.py` (SORT tracking)
- [x] Implement `voxeld.py` (main daemon)
- [x] Add cereal schemas (`VoxelObject`, `VoxelObjects`)
- [x] Update `gridd` to subscribe to `voxelObjects`
- [x] Update `groundd` to subscribe to `voxelObjects`
- [x] Remove voxel code from `stereod`
- [x] Build cereal schemas
- [ ] **Add XYZ streaming to stereod** (CRITICAL - voxeld cannot run without this)
- [ ] Add voxeld to launch config
- [ ] Add UI toggle for enable/disable
- [ ] Write unit tests
- [ ] Write integration tests
- [ ] Test on real routes

---

## Known Issues

### 1. XYZ Streaming Not Implemented (CRITICAL)
**Problem**: voxeld needs XYZ point cloud, but stereod only publishes depth visualization (NV12 grayscale).

**Solution Options**:
1. **VisionIPC XYZ stream** (recommended):
   ```python
   # In stereod:
   self.vipc.create_buffers(VisionStreamType.VISION_STREAM_STEREO_XYZ, 20, W, H)
   xyz_bytes = xyz_map.astype(np.float32).tobytes()
   self.vipc.send(VisionStreamType.VISION_STREAM_STEREO_XYZ, xyz_bytes, frame_id, ts, ts)

   # In voxeld:
   xyz_client = VisionIpcClient("stereod", VisionStreamType.VISION_STREAM_STEREO_XYZ, True, None)
   buf = xyz_client.recv()
   xyz_map = np.frombuffer(buf.data, dtype=np.float32).reshape((H, W, 3))
   ```

2. **Embed in stereoGround message**:
   ```capnp
   # Add to StereoGround struct:
   xyzMap @13 :Data;              # Flattened float32 XYZ (H×W×3)
   xyzMapShape @14 :List(UInt16);  # [height, width]
   ```

### 2. Daemon Not Auto-Launched
**Problem**: voxeld not added to launch config yet.

**Solution**: Add to `launch_openpilot.sh` or manager daemon list.

---

## Performance Benchmarks (TODO)

Target: **15 Hz** processing rate

| Component | Time Budget | Actual |
|-----------|-------------|--------|
| Voxel clustering | 20 ms | TBD |
| YOLO suppression | 5 ms | TBD |
| SORT tracking | 10 ms | TBD |
| Total | 35 ms | TBD |

---

## References

- **SORT Paper**: https://arxiv.org/abs/1602.00763
- **Voxel Clustering**: `selfdrive/stereod/voxel.py`
- **YOLO Detection**: `selfdrive/modeld/vision/yolo_rknn.py`
- **SORT Implementation**: `selfdrive/voxeld/voxel_tracker.py`

---

## Conclusion

Successfully separated voxel-based unknown obstacle detection into a dedicated daemon with:
- ✅ Temporal tracking (SORT)
- ✅ YOLO fusion (no duplicates)
- ✅ Enable/disable control
- ✅ Geometry-based classification
- ✅ Clean architecture

**Next Step**: Implement XYZ streaming from stereod to make voxeld operational.
