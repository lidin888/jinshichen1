# voxeld - Voxel-based Unknown Obstacle Detection and Tracking

## Overview

`voxeld` is a dedicated daemon for detecting and tracking **unknown obstacles** that are not recognized by YOLO (YOLOv8n-seg). It combines:

1. **Spatial Detection**: Voxel clustering on 3D point clouds from stereo depth
2. **YOLO Fusion**: Suppresses voxel clusters that overlap with known YOLO detections
3. **Temporal Tracking**: SORT-based tracking for stable `trackId` assignment across frames
4. **Geometry Classification**: Heuristic-based obstacle type classification (unknown, tollGate, bump, debris, speedBump)

## Architecture

```
stereo depth (XYZ) → voxel clustering → YOLO suppression → SORT tracking → classification → voxelObjects
```

### Data Flow

```
stereod:
  ├─ Publishes: stereoObjects (YOLO detections)
  └─ Publishes: VisionIPC STEREO_DEPTH (depth visualization)
  └─ TODO: Publish XYZ point cloud via VisionIPC or stereoGround message

voxeld:
  ├─ Subscribes: stereoObjects (for YOLO suppression)
  ├─ Subscribes: XYZ point cloud (TODO: from stereod)
  ├─ Clusters: 3D voxel flood-fill (0.4×0.4×0.4 m cells)
  ├─ Suppresses: Overlapping YOLO detections (IOU > 0.2)
  ├─ Tracks: SORT with 3D IOU + centroid distance
  └─ Publishes: voxelObjects (tracked unknown obstacles)

gridd:
  ├─ Subscribes: voxelObjects (dynamic unknowns)
  └─ Projects to occupancy grid

groundd:
  ├─ Subscribes: voxelObjects (static ground obstacles)
  └─ Filters by obstacleType (bump, speedBump, debris)
```

## Configuration (Environment Variables)

| Variable | Default | Description |
|----------|---------|-------------|
| `VOXEL_SIZE` | `0.4,0.4,0.4` | Voxel cell size (x, y, z) in meters |
| `VOXEL_MAX_DISTANCE` | `30.0` | Maximum detection distance (meters) |
| `VOXEL_MIN_POINTS` | `80` | Minimum points per cluster |
| `VOXEL_GROUND_Y_MAX` | `2.0` | Maximum height above ground (meters) |
| `VOXEL_SKY_Y_MIN` | `-0.2` | Minimum height (catches potholes) |
| `VOXEL_LATERAL_LIMIT` | `12.0` | Maximum lateral distance (meters) |
| `VOXEL_IOU_SUPPRESS` | `0.2` | IOU threshold for YOLO suppression |
| `VOXEL_PROB` | `0.45` | Detection confidence |
| `VOXEL_TRACKER_MAX_AGE` | `5` | Max frames without update before track deletion |
| `VOXEL_TRACKER_MIN_HITS` | `3` | Min detections before publishing track |
| `VOXEL_TRACKER_IOU_THRESHOLD` | `0.1` | Min 3D IOU for track association |
| `VOXEL_TRACKER_MAX_DISTANCE` | `5.0` | Max centroid distance for association (m) |

## Parameters (openpilot Params)

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `EPVoxelEnabled` | bool | `True` | Enable/disable voxeld daemon |
| `EPVoxelAvailable` | bool | - | Health status (set by daemon) |

## Enable/Disable

```python
from openpilot.common.params import Params

params = Params()

# Disable voxeld
params.put_bool("EPVoxelEnabled", False)

# Enable voxeld
params.put_bool("EPVoxelEnabled", True)

# Check if available
available = params.get_bool("EPVoxelAvailable")
```

## Message Schema

### `VoxelObjects` (published at 15 Hz)

```capnp
struct VoxelObject {
  trackId: Int32              # Stable ID (-1 = untracked)
  dRel: Float32               # Longitudinal distance (meters)
  yRel: Float32               # Lateral distance (meters, left positive)
  vRel: Float32               # Relative velocity (m/s, approaching negative)
  prob: Float32               # Confidence (0.0-1.0)
  extent: List(Float32)       # [width_x, height_y, length_z] in meters
  x: List(Float32)            # [x_min, x_max] pixels
  y: List(Float32)            # [y_min, y_max] pixels
  age: UInt32                 # Frames since first detection
  hits: UInt32                # Total detections
  timeSinceUpdate: Float32    # Seconds since last update
  xStd: Float32               # Longitudinal uncertainty
  yStd: Float32               # Lateral uncertainty
  vStd: Float32               # Velocity uncertainty
  obstacleType: ObstacleType  # Geometry-based classification
  suppressedByYolo: Bool      # True if overlaps YOLO (not published)
}

struct VoxelObjects {
  timestamp: UInt64           # Monotonic time (nanoseconds)
  objects: List(VoxelObject)  # Tracked clusters
  totalClusters: UInt32       # Raw clusters detected
  yoloSuppressed: UInt32      # Suppressed by YOLO overlap
  tracked: UInt32             # Confirmed tracks (age >= min_hits)
}
```

## Classification Logic

Voxel clusters are classified by 3D geometry:

| Condition | ObstacleType | Downstream |
|-----------|--------------|------------|
| `y > 1.5m && width > 2.0m` | `tollGate` | gridd (dynamic) |
| `y < 0.3m && width > 2.0m && 0.05 < height < 0.25m` | `speedBump` | groundd (static) |
| `y < 0.3m && height < 0.2m` | `bump` | groundd (static) |
| `y < 0.3m && height > 0.4m` | `debris` | groundd (static) |
| Default | `unknown` | gridd (dynamic) |

## SORT Tracking

Voxel clusters are tracked using **Simple Online and Realtime Tracking (SORT)**:

1. **Prediction**: Constant velocity model updates track positions
2. **Association**: 3D IOU + centroid distance matching
3. **Update**: Matched tracks update position, velocity, confidence
4. **Birth**: Unmatched detections create new tracks
5. **Death**: Tracks without updates for `max_age` frames are deleted
6. **Confirmation**: Only tracks with `hits >= min_hits` are published

## TODO

- [ ] **XYZ Streaming**: Add XYZ point cloud to VisionIPC or stereoGround message
- [ ] **Multi-camera Fusion**: Fuse rear-left/rear-right voxel detections
- [ ] **DeepSORT**: Upgrade to appearance-based re-identification
- [ ] **Learning-based Classification**: Train model on voxel sequences
- [ ] **Occlusion Handling**: Track occluded clusters (predict through gaps)

## Testing

```bash
# Run voxeld tests
pytest selfdrive/voxeld/test/

# Test with route replay
tools/replay/replay <route> --voxeld
```

## Integration

### gridd

```python
self.sm = messaging.SubMaster([
  "voxelObjects",  # Add to existing subscriptions
  ...
])

if self.sm.updated["voxelObjects"]:
  for obj in self.sm["voxelObjects"].objects:
    # Filter by obstacleType (dynamic only)
    if obj.obstacleType in [unknown, tollGate]:
      self.grid.mark_box(obj.dRel, obj.yRel, ...)
```

### groundd

```python
self.sm = messaging.SubMaster([
  "voxelObjects",  # Add to existing subscriptions
  ...
])

if self.sm.updated["voxelObjects"]:
  for obj in self.sm["voxelObjects"].objects:
    # Filter by obstacleType (static only)
    if obj.obstacleType in [bump, speedBump, debris]:
      # Process ground obstacle
      ...
```

## References

- **SORT Paper**: https://arxiv.org/abs/1602.00763
- **Voxel Clustering**: `selfdrive/stereod/voxel.py` (to be migrated here)
- **YOLO Detection**: `selfdrive/modeld/vision/yolo_rknn.py`
