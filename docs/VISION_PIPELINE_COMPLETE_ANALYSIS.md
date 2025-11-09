# EnhancedOpenpilot Vision Pipeline - Complete Technical Analysis

**Date:** 2025-01-09
**Status:** Production System Architecture
**Scope:** Camera Input → Trajectory Control

---

## Executive Summary

This document provides a comprehensive analysis of the complete vision processing pipeline in EnhancedOpenpilot, tracing data flow from camera pixels through stereo depth estimation, semantic segmentation, object detection, road geometry extraction, corridor fusion, trajectory planning, and finally to lateral control adjustments.

**Key Pipeline:**
```
OX03C10 Cameras (camerad)
    ↓ VisionIPC
Stereo Depth + YOLO + PP-LiteSeg (stereod)
    ↓ stereoObjects, stereoGround messages
Static Object Extraction + Road Geometry (groundd)
    ↓ groundObjects message
Multi-Source Corridor Fusion (pathd)
    ↓ enhancedTrajectory message
Lateral Control Nudging (controlsd)
    ↓ carControl (steering angle)
```

---

## Table of Contents

1. [Module 1: camerad - Camera Capture](#module-1-camerad)
2. [Module 2: stereod - Stereo Vision Processing](#module-2-stereod)
3. [Module 3: leftd/rightd - Rear Camera Processing](#module-3-leftdrightd)
4. [Module 4: groundd - Static Object & Road Geometry](#module-4-groundd)
5. [Module 5: pathd - Corridor Fusion & Planning](#module-5-pathd)
6. [Module 6: controlsd - Lateral Control](#module-6-controlsd)
7. [Data Flow Summary](#data-flow-summary)
8. [Message Schema Reference](#message-schema-reference)

---

## Module 1: camerad - Camera Capture

### Purpose
Captures raw image frames from dual OX03C10 MIPI CSI cameras and publishes them via VisionIPC for downstream processing.

### Hardware
- **Sensors:** 2x OX03C10 CMOS sensors
- **Resolution:** 1928x1208 @ 20fps
- **Interface:** MIPI CSI-2 (4-lane per camera)
- **Platform:** RK3588 SoC

### Input Sources
- **Hardware:** `/dev/video0` (road camera, CSI lanes 0-1)
- **Hardware:** `/dev/video1` (wide road camera, CSI lanes 2-3)

### Processing Steps
1. **Camera initialization**
   - `RK3588Camera` opens V4L2 device
   - Configures 1928x1208 YUV422 capture
   - Allocates DMA buffers (zero-copy)

2. **Frame capture loop** @ 20Hz
   - `camera.read()` → raw YUV422 frame
   - Convert to BGR using cv2 (CPU)
   - Frame ID increment for sync

3. **VisionIPC publishing**
   - `VisionIpcServer.send()` → shared memory buffers
   - Streams: `VISION_STREAM_ROAD`, `VISION_STREAM_WIDE_ROAD`
   - Zero-copy access for subscribers

### Output
**VisionIPC Streams:**
- `roadCameraState` → VISION_STREAM_ROAD (1928x1208 BGR)
- `wideRoadCameraState` → VISION_STREAM_WIDE_ROAD (1928x1208 BGR)

**Cereal Messages:**
- `roadCameraState` - frame metadata (timestamp, frame ID)
- `wideRoadCameraState` - frame metadata

**Data Format:**
- **Type:** BGR uint8 (H×W×3)
- **Coordinate System:** Image plane (origin top-left)
- **Timing:** 20 Hz (50ms period)

### Dependencies
- **Hardware:** OX03C10 cameras functional
- **Drivers:** V4L2, RK ISP drivers loaded
- **Calibration:** None (raw capture only)

### Configuration
```bash
export CSI_LANE01_DEVICE="/dev/video0"  # Road camera
export CSI_LANE23_DEVICE="/dev/video1"  # Wide road camera
export CSI_RESTART_COOLDOWN_SEC="1.0"   # Restart delay on failure
```

---

## Module 2: stereod - Stereo Vision Processing

### Purpose
Performs stereo depth estimation, YOLOv8n-seg object detection, PP-LiteSeg semantic segmentation, and traffic light classification on stereo camera pairs.

### Input Sources
**VisionIPC Streams:**
- `VISION_STREAM_STEREO_LEFT` (from dedicated stereo left camera)
- `VISION_STREAM_STEREO_RIGHT` (from dedicated stereo right camera)

**Note:** Uses separate stereo camera pair, NOT the road/wide cameras from camerad

### Processing Pipeline

#### Step 1: Stereo Rectification
```python
# selfdrive/stereod/stereod.py:1200
left_bgr_rect = cv2.remap(left_bgr, left_map1, left_map2, cv2.INTER_LINEAR)
right_bgr_rect = cv2.remap(right_bgr, right_map1, right_map2, cv2.INTER_LINEAR)
```
- **Input:** Raw stereo pair (BGR)
- **Algorithm:** cv2.remap with precomputed undistortion maps
- **Output:** Rectified stereo pair (epipolar lines horizontal)
- **Calibration:** Loaded from stereo calibration file

#### Step 2: Disparity Computation
```python
# Default: SGBM stereo matching
matcher = cv2.StereoSGBM_create(
  numDisparities=160,  # Max disparity range
  blockSize=5,         # Matching window size
  ...
)
disparity = matcher.compute(left_gray, right_gray)
```
- **Algorithm:** Semi-Global Block Matching (SGBM)
- **Parameters:** 160 disparities, 5×5 block size, downscale 2x
- **Output:** Disparity map (H×W float32, units: pixels)

#### Step 3: Depth Reprojection
```python
# Convert disparity → 3D XYZ
xyz_map = cv2.reprojectImageTo3D(disparity, Q_matrix)
```
- **Input:** Disparity map + Q matrix (from calibration)
- **Output:** XYZ map (H×W×3 float32, units: meters)
- **Coordinate System:** Camera frame (Z=forward, X=right, Y=down)

#### Step 4: PP-LiteSeg Semantic Segmentation
```python
# selfdrive/stereod/stereod.py:1203-1215
if seg_model and (frame_counter % seg_interval == 0):
  seg_result = seg_model.infer(left_bgr_rect)  # 512x512 input
  last_seg_mask = seg_result  # Cache result
seg_mask = last_seg_mask  # Use cached mask between intervals
```
- **Model:** PP-LiteSeg RKNN (Cityscapes-trained)
- **Input:** Rectified left BGR (512×512 resized)
- **Output:** Segmentation mask (H×W uint8, class IDs)
- **Classes:** 0=road, 1=sidewalk, 2=building, ...
- **Frequency:** Every 2 frames (configurable via `STEREO_SEG_INTERVAL`)
- **Device:** RK3588 NPU core 0
- **Caching:** Reuses last result to maintain 15 Hz depth while reducing NPU load

#### Step 5: YOLOv8n-seg Object Detection
```python
# selfdrive/stereod/stereod.py:1220-1244
yolo_input = rga_backend.process(..., target_size=(640, 640))  # RGA hw resize
yolo_detections = yolo_model.infer(yolo_input)
camera_objects = detections_to_camera_objects(yolo_detections, xyz_map)
```
- **Model:** YOLOv8n-seg RKNN
- **Input:** Rectified left BGR (640×640)
- **Preprocessing:** RGA hardware accelerated resize
- **Output:** Detections (bbox + segmentation mask + class + confidence)
- **Classes:** vehicles, potholes, cones, traffic lights
- **Device:** RK3588 NPU core 1
- **3D Positioning:** Uses depth map to get real-world coordinates

#### Step 6: Traffic Light Classification
```python
# selfdrive/stereod/stereod.py:1241
classify_traffic_lights(detection_pairs, left_bgr_rect)
```
- **Trigger:** Only runs on YOLO detections classified as traffic lights
- **Model:** Autoware traffic light classifier (96×96 input)
- **Output:** Color (red/yellow/green) + confidence
- **Device:** RK3588 NPU core 2

#### Step 7: Ground Plane Estimation
```python
# selfdrive/stereod/stereod.py:1252-1253
ground_height, ground_plane_map = estimate_ground_plane(xyz_map, seg_mask)
ground_mask, metadata = compute_ground(xyz_map, seg_mask, yolo_detections, ground_plane_map)
```
- **Algorithm:** RANSAC plane fitting on road-class pixels (from seg_mask)
- **Input:** XYZ map + segmentation mask (class 0 = road)
- **Output:** Ground plane coefficients, drivable surface mask
- **Metadata:** left/right boundaries (7 points @ 0,5,10,15,20,25,30m)

#### Step 8: Unknown Obstacle Detection
```python
# Voxel-based clustering on depth map
unknown_objects = unknown_obstacles_from_depth(xyz_map, existing_yolo_boxes)
```
- **Algorithm:** 3D voxel grid clustering
- **Purpose:** Detect obstacles missed by YOLO (debris, unclassified objects)
- **Output:** CameraObject instances marked as "unknown"

### Output Messages

#### stereoObjects
**Published:** Every frame @ 15 Hz
**Content:**
```capnp
struct CameraObject {
  trackId: UInt64        # Temporal tracking ID
  prob: Float32          # Detection confidence
  dRel: Float32          # Forward distance (meters)
  yRel: Float32          # Lateral offset (meters, positive=left)
  vRel: Float32          # Relative velocity
  x, y: List(Float32)    # Trajectory prediction points
  obstacleType: Enum     # car, truck, pothole, cone, trafficLight, unknown
  trafficLightState: Enum  # red, yellow, green, unknown
}
```

**Sources:**
1. **YOLO detections** → vehicles, potholes, cones, traffic lights
2. **Voxel clustering** → unknown obstacles

**3D Position Calculation:**
```python
# For each YOLO detection bbox:
mask_pixels = detection.segmentation_mask  # Pixel-level mask from YOLOv8n-seg
depths = xyz_map[mask_pixels, 2]  # Z-coordinates (forward distance)
median_depth = np.median(depths[depths > 0])  # Robust depth estimate
lateral_offset = xyz_map[mask_center_y, mask_center_x, 0]  # X-coord (lateral)
```

#### stereoGround
**Published:** Every frame @ 15 Hz
**Content:**
```capnp
struct StereoGround {
  timestamp: UInt64
  leftBoundary: List(Float32)   # 7 points: lateral offset @ 0,5,10,15,20,25,30m
  rightBoundary: List(Float32)  # 7 points
  minGroundDistance: Float32    # Min valid depth (meters)
  maxGroundDistance: Float32    # Max valid depth (meters)
  groundWidth: Float32          # Road width (meters)
  hasStereoDepth: Bool          # Depth map available
  hasSegmentation: Bool         # PP-LiteSeg mask available
  hasGroundPlane: Bool          # Ground plane fitted successfully

  # NEW: Phase 1 Road Segmentation Integration
  segmentationMask: Data        # H×W uint8 array (compressed bytes)
  segmentationMaskShape: List(Int32)  # [height, width]
}
```

**Segmentation Mask Publishing:**
```python
# selfdrive/stereod/stereod.py:1270-1276
if seg_mask is not None:
  ground_msg.stereoGround.segmentationMask = seg_mask.tobytes()
  ground_msg.stereoGround.segmentationMaskShape = [seg_mask.shape[0], seg_mask.shape[1]]
```
- **Format:** Raw bytes (uint8 class IDs, row-major order)
- **Size:** 512×512 = 262 KB per frame
- **Compression:** None (future: use zlib or omit redundant frames)

**VisionIPC Streams:**
- `VISION_STREAM_STEREO_DEPTH` → Depth map (H×W float32)

### NPU Budget Allocation

| Task | Model | NPU Core | TOPS | FPS | Load |
|------|-------|----------|------|-----|------|
| PP-LiteSeg | Segmentation | Core 0 | 1.0 | 7.5 Hz* | 15% |
| YOLOv8n-seg | Detection | Core 1 | 1.5 | 15 Hz | 30% |
| Traffic Light | Classification | Core 2 | 0.3 | 1-5 Hz** | 5% |
| **Total** | | | **2.8** | | **50%** |

\* Runs every 2 frames (15 Hz depth / 2 = 7.5 Hz segmentation)
\** Only runs when traffic lights detected

### Configuration
```bash
# Stereo matching
export STEREO_NUM_DISPARITIES="160"
export STEREO_BLOCK_SIZE="5"
export STEREO_MATCHER="SGBM"
export STEREO_DOWNSCALE="2"

# YOLO detection
export STEREO_YOLO_MODEL="/path/to/yolov8n_seg_rk3588.rknn"
export STEREO_YOLO_FORMAT="yolov8"
export STEREO_YOLO_INPUT="640x640"
export STEREO_YOLO_CONF="0.25"
export STEREO_YOLO_NMS="0.45"

# PP-LiteSeg segmentation
export STEREO_SEG_MODEL="/path/to/pp_liteseg_rk3588.rknn"
export STEREO_SEG_INPUT="512x512"
export STEREO_SEG_INTERVAL="2"  # Run every N frames

# Traffic light classification
export STEREO_TL_CLASSIFIER="autoware"
export STEREO_TL_INPUT="96x96"
export STEREO_TL_CONF_NORM="20.0"
```

---

## Module 3: leftd/rightd - Rear Camera Processing

### Status
**Currently:** NOT YET IMPLEMENTED in production codebase

### Planned Architecture
Similar to stereod but for rear-facing cameras:
- **leftd:** Rear-left camera (blind spot monitoring)
- **rightd:** Rear-right camera (blind spot monitoring)

### Expected Outputs
- `leftCameraObjects` - detections from rear-left
- `rightCameraObjects` - detections from rear-right

**Note:** For this analysis, focus is on front-facing pipeline (stereod → groundd → pathd → controlsd)

---

## Module 4: groundd - Static Object Extraction & Road Geometry

### Purpose
Extracts static ground-level objects (potholes, speed bumps) and road geometry (lane boundaries, road edges) from stereod output for trajectory planning.

### Input Sources

**Cereal Messages:**
- `stereoObjects` - All camera objects from stereod
- `stereoGround` - Road surface metadata + segmentation mask
- `carState` - Vehicle velocity for motion filtering

### Processing Pipeline

#### Step 1: Static Object Filtering
```python
# selfdrive/groundd/groundd.py:110-125
def _extract_static_objects():
  stereo_objs = sm["stereoObjects"].objects

  # Filter for static obstacle types only
  STATIC_TYPES = {bump, speedBump, debris, cone, trafficLight}
  static_objs = [obj for obj in stereo_objs if obj.obstacleType in STATIC_TYPES]

  return static_objs
```
- **Logic:** Keep only ground-anchored objects (not vehicles)
- **Types Kept:** potholes, speed bumps, debris, cones, traffic lights
- **Types Filtered:** cars, trucks, motorcycles (handled by trackd)

#### Step 2: Segmentation Mask Parsing
```python
# selfdrive/groundd/groundd.py:186-215
def _parse_segmentation_mask(stereo_ground):
  if not stereo_ground.hasSegmentation:
    return None

  h, w = stereo_ground.segmentationMaskShape
  mask = np.frombuffer(stereo_ground.segmentationMask, dtype=np.uint8)
  return mask.reshape(h, w)
```
- **Input:** Compressed bytes from stereoGround
- **Output:** H×W uint8 numpy array (Cityscapes class IDs)
- **Validation:** Checks size consistency, returns None on error

#### Step 3: Road Geometry Extraction (Phase 3)
```python
# selfdrive/groundd/groundd.py:244-266
seg_mask = parse_segmentation_mask(stereo_ground)
depth_map = get_depth_map()  # From VisionIPC

if seg_mask and depth_map:
  # Extract road edges using ground_geometry module
  left_edge, right_edge = extract_road_edges(seg_mask, depth_map)
  confidence = compute_edge_confidence(left_edge, right_edge)

  # Convert to XYZTData format (33 points, 0-192m)
  ground_msg.roadGeometry.roadEdges = [
    edge_to_xyzdata(left_edge),
    edge_to_xyzdata(right_edge)
  ]
  ground_msg.roadGeometry.roadEdgeConfidence = confidence
  ground_msg.roadGeometry.detectionSource = hybrid
  ground_msg.roadGeometry.validRange = max(left_edge[:, 0])
```

**Algorithm (ground_geometry.py):**
1. **Road mask extraction:** `road_mask = (seg_mask == 0)`
2. **Distance sampling:** Sample at 33 standard distances (X_IDXS: 0-192m)
3. **Edge detection:** For each distance bin:
   - Find all road pixels at that distance (±1m tolerance)
   - Left edge = max lateral position (leftmost point)
   - Right edge = min lateral position (rightmost point)
4. **3D projection:** Use depth map to convert pixel coords → world coords
5. **XYZTData formatting:** 33×3 array [x, y, z] → cereal message

**Output Format:**
```capnp
struct RoadGeometry {
  roadEdges: List(XYZTData)  # [left_edge, right_edge]
  roadEdgeConfidence: Float32  # 0.0-1.0
  laneLines: List(XYZTData)    # Empty for now (future)
  detectionSource: Enum        # segmentation/depth/hybrid
  validRange: Float32          # Max reliable distance (meters)
}

struct XYZTData {
  x: List(Float32)  # 33 longitudinal positions (meters)
  y: List(Float32)  # 33 lateral offsets (meters, positive=left)
  z: List(Float32)  # 33 vertical offsets (meters)
  xStd, yStd, zStd  # Uncertainty estimates
}
```

### Output Messages

#### groundObjects
**Published:** Every frame @ 20 Hz
**Content:**
```capnp
struct GroundObjects {
  mdMonoTime: UInt64
  carStateMonoTime: UInt64

  objects: List(GroundObject)      # Static obstacles
  roadSurface: RoadSurface         # Surface quality
  roadGeometry: RoadGeometry       # Lane boundaries (NEW - Phase 3)
}

struct GroundObject {
  trackId: UInt64
  prob: Float32
  dRel, yRel, vRel: Float32
  x, y: List(Float32)
  groundType: Enum  # bump, pothole, debris, ...
  depth, width, length: Float32
  cameraSources: List(Text)  # ["stereo"]
  measured: Bool  # true (direct stereo measurement)
  stationary: Bool  # true (all ground objects static)
}
```

### Data Transformations

**Coordinate System Conversion:**
```
Stereo Camera Frame → Ground Frame
  X (camera right) → Y (vehicle left, positive=left)
  Y (camera down)  → Z (vehicle up)
  Z (camera forward) → X (vehicle forward)
```

**Distance Sampling:**
```python
# Standard openpilot distance indices (quadratic spacing)
X_IDXS = [0.0, 2.4, 4.8, ..., 192.0]  # 33 points
# Provides higher resolution close to vehicle, lower far away
```

### Dependencies
- **stereod:** Must publish stereoObjects + stereoGround
- **Segmentation:** PP-LiteSeg mask required for road geometry
- **Depth:** Stereo depth map required for 3D positioning
- **Calibration:** Stereo calibration affects depth accuracy

---

## Module 5: pathd - Corridor Fusion & Trajectory Planning

### Purpose
Fuses road boundaries from multiple sources (segmentation, vision, depth) and plans collision-free trajectories considering obstacles.

### Input Sources

**Cereal Messages:**
- `modelV2` - Vision model predictions (lane lines, road edges, trajectory)
- `trackedObjects` - Tracked dynamic obstacles (from trackd)
- `predictedObjects` - Predicted future positions (from trackd)
- `groundObjects` - Static obstacles + road geometry (NEW - Phase 3)
- `stereoGround` - Depth-only boundaries (fallback)
- `carState` - Ego vehicle state (velocity, acceleration)

**Note:** `groundObjects` subscription NOT YET IMPLEMENTED in production pathd.py

### Processing Pipeline

#### Step 1: Multi-Source Corridor Fusion (Planned - Phase 4)
```python
# selfdrive/pathd/path_corridor_fusion.py (ready, not yet integrated)
from selfdrive.pathd.path_corridor_fusion import fuse_corridor_boundaries

left_boundary, right_boundary, source, confidence = fuse_corridor_boundaries(
  model_v2=sm['modelV2'],
  ground_objects=sm['groundObjects'],  # NEW
  stereo_ground=sm['stereoGround']
)
```

**Priority Logic:**
1. **groundObjects.roadGeometry** (conf ≥ 0.7) → Use segmentation edges
2. **modelV2.roadEdges** (always available) → Use vision edges
3. **stereoGround.boundaries** (7-point depth) → Interpolate to 33 points
4. **Default corridor (±3m)** → Last resort fallback

**Confidence Weighting:**
```python
SEGMENTATION_HIGH_CONFIDENCE = 0.7  # Use if >= 0.7
VISION_DEFAULT_CONFIDENCE = 0.8     # Assumed vision reliability
STEREO_DEPTH_CONFIDENCE = 0.6       # Depth-only (no segmentation)
```

**Output:**
- `left_boundary`: 33 floats (lateral offset in meters)
- `right_boundary`: 33 floats
- `source`: Enum (vision/stereoDepth/segmentation/hybrid)
- `confidence`: 0.0-1.0

#### Step 2: Object Avoidance Planning
```python
# Current implementation (simplified view)
tracked_objects = sm['trackedObjects'].objects
predicted_objects = sm['predictedObjects'].objects

# Compute lateral adjustments to avoid obstacles
lateral_adjustments = compute_obstacle_avoidance(
  tracked_objects,
  predicted_objects,
  left_boundary,
  right_boundary
)
```

**Algorithm:**
- Checks for obstacles in future trajectory path
- Computes lateral nudge to maintain safe clearance
- Respects corridor boundaries (stays within drivable area)
- Smooths adjustments with exponential filter

#### Step 3: Trajectory Message Assembly
```python
# selfdrive/pathd/pathd.py:1220-1270
msg = messaging.new_message('enhancedTrajectory')
enhanced_traj = msg.enhancedTrajectory

# Base trajectory from vision model
enhanced_traj.t = model_v2.position.t  # Time points
enhanced_traj.x = model_v2.position.x  # Longitudinal
enhanced_traj.y = model_v2.position.y  # Lateral
enhanced_traj.v = model_v2.velocity.x  # Speed

# Obstacle avoidance adjustments
enhanced_traj.lateralAdjustment = lateral_adjustments
enhanced_traj.speedAdjustment = speed_adjustments

# Corridor boundaries (Phase 4 - ready but not integrated)
# enhanced_traj.leftBoundary = left_boundary.tolist()
# enhanced_traj.rightBoundary = right_boundary.tolist()
# enhanced_traj.boundarySource = source
# enhanced_traj.corridorConfidence = confidence

# Convoy/NOO features
enhanced_traj.convoyActive = convoy_active
enhanced_traj.nooActive = noo_active
```

### Output Messages

#### enhancedTrajectory
**Published:** Every update @ 20 Hz
**Content:**
```capnp
struct EnhancedTrajectory {
  # Base trajectory (from modelV2)
  t, x, y, z, v: List(Float32)
  orientation: List(Float32)

  # Obstacle avoidance adjustments
  lateralAdjustment: List(Float32)   # Lateral nudge (meters)
  speedAdjustment: List(Float32)     # Speed adjustment (m/s)
  numObjectsConsidered: UInt32

  # Convoy mode (follow lead vehicle)
  convoyActive: Bool
  convoyLaneChangeHint: Enum
  convoyConfidence: Float32

  # NOO mode (Navigation On Openpilot)
  nooActive: Bool
  nooLaneChangeHint: Text

  # NEW: Multi-source corridor boundaries (Phase 4 schema - not yet populated)
  leftBoundary: List(Float32)   # 33 points
  rightBoundary: List(Float32)  # 33 points
  boundarySource: Enum          # vision/stereoDepth/segmentation/hybrid
  corridorConfidence: Float32
}
```

**Current Status:**
- ✅ Base trajectory from modelV2
- ✅ Obstacle avoidance (lateralAdjustment)
- ✅ Convoy/NOO features
- ⏳ Corridor boundaries (schema ready, integration pending)

### Dependencies
- **modelV2:** Required (primary trajectory source)
- **trackedObjects:** Optional (improves obstacle avoidance)
- **groundObjects:** Optional (enhances corridor detection - Phase 4)
- **carState:** Required (ego velocity for filtering)

---

## Module 6: controlsd - Lateral Control

### Purpose
Executes lateral control (steering) based on planned trajectory, applying adjustments for obstacles and road geometry.

### Input Sources

**Cereal Messages:**
- `enhancedTrajectory` - Planned trajectory with obstacle avoidance
- `modelV2` - Vision model (fallback if enhancedTrajectory missing)
- `carState` - Current vehicle state (speed, steering angle)
- `liveCalibration` - Camera calibration for coordinate transforms
- `selfdriveState` - Openpilot engagement state

### Processing Pipeline

#### Step 1: Trajectory Consumption
```python
# selfdrive/controls/controlsd.py:370-375
enhanced = sm['enhancedTrajectory']

# Check if trajectory has object-based adjustments
if enhanced.numObjectsConsidered == 0:
  # No obstacles detected - fade out previous adjustments
  curvature_adj_filtered *= 0.8
else:
  # Extract lateral adjustment for current position
  lateral_nudge = enhanced.lateralAdjustment[current_idx]
  curvature_adj_filtered = apply_filter(lateral_nudge)
```

**Filtering:**
- Exponential smoothing to prevent jerky steering
- Gradual fade-out when obstacles disappear
- Saturation limits (max ±X meters lateral offset)

#### Step 2: Corridor Boundary Enforcement (Future - Phase 5)
```python
# Planned integration (Phase 5)
if enhanced.corridorConfidence > 0.7:
  left_limit = enhanced.leftBoundary[lookahead_idx]
  right_limit = enhanced.rightBoundary[lookahead_idx]

  # Clamp trajectory to stay within corridor
  if trajectory_y > left_limit - SAFETY_MARGIN:
    trajectory_y = left_limit - SAFETY_MARGIN
  elif trajectory_y < right_limit + SAFETY_MARGIN:
    trajectory_y = right_limit + SAFETY_MARGIN
```

**Safety Margins:**
- Default: 0.3m from corridor edges
- Increases with speed (more margin at highway speeds)
- Reduces aggressiveness if corridor uncertain

#### Step 3: Steering Angle Calculation
```python
# Simplified view - actual implementation more complex
target_curvature = compute_path_curvature(trajectory_y, lookahead_distance)
target_curvature += curvature_adj_filtered  # Add obstacle avoidance nudge

# Convert curvature → steering angle (vehicle-specific)
steering_angle = VM.get_steer_from_curvature(target_curvature, car_speed)
```

**Vehicle Model:**
- Uses `VehicleModel` for kinematics
- Accounts for steering ratio, wheelbase
- Speed-dependent steering response

#### Step 4: Control Signal Publishing
```python
# Publish to car CAN bus
car_control = messaging.new_message('carControl')
car_control.actuators.steeringAngleDeg = steering_angle
pm.send('carControl', car_control)
```

### Output Messages

#### carControl
**Published:** Every cycle @ 100 Hz (control loop rate)
**Content:**
```capnp
struct Actuators {
  steeringAngleDeg: Float32      # Target steering angle (degrees)
  steeringTorque: Float32        # Target torque (Nm)
  accel: Float32                 # Longitudinal acceleration (m/s²)
  # ... brake, gas, etc.
}
```

### Data Flow Impact

**How Road Geometry Affects Steering:**
```
PP-LiteSeg Segmentation (stereod)
    ↓
Road Edges Extracted (groundd)
    ↓
Corridor Fusion (pathd) ← also uses modelV2 vision edges
    ↓
enhancedTrajectory.leftBoundary/rightBoundary
    ↓
Corridor Enforcement (controlsd) ← clamps trajectory
    ↓
Target Curvature Adjustment
    ↓
Steering Angle Calculation
    ↓
Car CAN Bus (steering actuator)
```

**Nudge Magnitude:**
- **Obstacle avoidance:** ±0.5m typical, up to ±2m emergency
- **Corridor enforcement:** Hard limit at boundary - SAFETY_MARGIN
- **Combined:** Nudges add, but corridor provides hard limit

### Dependencies
- **enhancedTrajectory:** Primary control source
- **modelV2:** Fallback if enhancedTrajectory timeout
- **carState:** Required for feedback control
- **liveCalibration:** Required for coordinate transforms

---

## Data Flow Summary

### Complete Pipeline (Pixel to Steering)

```
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 1: CAMERA CAPTURE                                         │
├─────────────────────────────────────────────────────────────────┤
│ OX03C10 Stereo Cameras @ 20 Hz                                  │
│   ├─ Left: 1928x1208 BGR → VisionIPC                            │
│   └─ Right: 1928x1208 BGR → VisionIPC                           │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 2: STEREO PROCESSING (stereod) @ 15 Hz                    │
├─────────────────────────────────────────────────────────────────┤
│ 1. Rectification: Remove lens distortion                        │
│ 2. Disparity: SGBM stereo matching (160 disparities)            │
│ 3. Depth: Reproject to XYZ (0-60m range)                        │
│ 4. PP-LiteSeg: Semantic segmentation (512x512, every 2 frames)  │
│    ├─ Class 0: Road surface                                     │
│    └─ Class 1: Sidewalk, 2: Building, etc.                      │
│ 5. YOLOv8n-seg: Object detection (640x640)                      │
│    └─ Outputs: bbox + segmentation mask per object              │
│ 6. Traffic Light: Classify detected lights (96x96)              │
│ 7. Voxel Cluster: Detect unknown obstacles from depth           │
│                                                                  │
│ Outputs:                                                         │
│   ├─ stereoObjects: All detections (YOLO + unknown)             │
│   ├─ stereoGround: Road boundaries + segmentation mask          │
│   └─ VisionIPC: Depth map (H×W×3 XYZ)                           │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 3: STATIC OBJECT EXTRACTION (groundd) @ 20 Hz             │
├─────────────────────────────────────────────────────────────────┤
│ 1. Filter Static Objects:                                       │
│    └─ Keep: potholes, bumps, debris (from stereoObjects)        │
│ 2. Parse Segmentation Mask:                                     │
│    └─ Decompress PP-LiteSeg output (512x512 uint8)              │
│ 3. Extract Road Geometry:                                       │
│    ├─ Sample at 33 distances (0-192m)                           │
│    ├─ Detect left/right road edges (class 0 boundary)           │
│    ├─ Project to 3D using depth map                             │
│    └─ Convert to XYZTData format                                │
│ 4. Compute Confidence:                                          │
│    └─ Based on edge sharpness, depth validity                   │
│                                                                  │
│ Output:                                                          │
│   └─ groundObjects:                                             │
│       ├─ objects: Static obstacles                              │
│       ├─ roadSurface: Quality metrics                           │
│       └─ roadGeometry: Road edges (33 points each)              │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 4: CORRIDOR FUSION (pathd) @ 20 Hz                        │
├─────────────────────────────────────────────────────────────────┤
│ 1. Fuse Road Boundaries (path_corridor_fusion.py):              │
│    Priority:                                                     │
│    ├─ groundObjects.roadGeometry (if conf >= 0.7)               │
│    ├─ modelV2.roadEdges (vision fallback)                       │
│    ├─ stereoGround.boundaries (depth fallback)                  │
│    └─ Default ±3m corridor (last resort)                        │
│                                                                  │
│ 2. Object Avoidance Planning:                                   │
│    ├─ trackedObjects: Dynamic obstacles                         │
│    ├─ predictedObjects: Future positions                        │
│    └─ Compute lateral nudges to avoid collisions                │
│                                                                  │
│ 3. Trajectory Assembly:                                         │
│    ├─ Base: modelV2.position (vision trajectory)                │
│    ├─ Adjustments: lateralAdjustment, speedAdjustment           │
│    └─ Corridors: leftBoundary, rightBoundary (Phase 4)          │
│                                                                  │
│ Output:                                                          │
│   └─ enhancedTrajectory:                                        │
│       ├─ t, x, y, v: Trajectory points                          │
│       ├─ lateralAdjustment: Obstacle nudges                     │
│       ├─ leftBoundary/rightBoundary: Safe corridor (33 pts)     │
│       └─ boundarySource: segmentation/vision/depth              │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 5: LATERAL CONTROL (controlsd) @ 100 Hz                   │
├─────────────────────────────────────────────────────────────────┤
│ 1. Read Trajectory:                                             │
│    └─ enhancedTrajectory → extract current target point         │
│                                                                  │
│ 2. Apply Adjustments:                                           │
│    ├─ Obstacle avoidance: lateralAdjustment                     │
│    └─ Corridor enforcement: clamp to boundaries (Phase 5)       │
│                                                                  │
│ 3. Compute Curvature:                                           │
│    └─ target_curvature = f(trajectory_y, lookahead_distance)    │
│                                                                  │
│ 4. Calculate Steering Angle:                                    │
│    └─ VehicleModel.get_steer_from_curvature()                   │
│                                                                  │
│ 5. Filter & Smooth:                                             │
│    └─ Exponential filter to prevent jerky steering              │
│                                                                  │
│ Output:                                                          │
│   └─ carControl.actuators.steeringAngleDeg                      │
│       └─ Sent to car CAN bus → steering motor                   │
└─────────────────────────────────────────────────────────────────┘
```

### Latency Budget

| Stage | Processing Time | Cumulative |
|-------|----------------|------------|
| Camera Capture | 50ms (20 Hz) | 50ms |
| Stereo Processing | 67ms (15 Hz) | 117ms |
| Ground Extraction | 50ms (20 Hz) | 167ms |
| Path Planning | 50ms (20 Hz) | 217ms |
| Control Execution | 10ms (100 Hz) | **227ms** |

**Total Latency:** ~230ms (camera shutter to steering command)

### Throughput

- **Camera:** 20 Hz (1928×1208 BGR, ~7 MB/frame)
- **Stereo:** 15 Hz (depth map ~3.7 MB, segmentation ~0.3 MB)
- **Messages:** 20 Hz (stereoObjects ~10 KB, groundObjects ~15 KB)
- **Control:** 100 Hz (carControl ~1 KB)

---

## Message Schema Reference

### Key Messages

#### stereoObjects
```capnp
struct StereoObjects {
  objects: List(CameraObject)
}

struct CameraObject {
  trackId @0 :UInt64;
  prob @1 :Float32;
  dRel @2 :Float32;         # Forward distance (m)
  yRel @3 :Float32;         # Lateral offset (m, positive=left)
  vRel @4 :Float32;         # Relative velocity (m/s)
  x @5 :List(Float32);      # Future X positions
  y @6 :List(Float32);      # Future Y positions
  obstacleType @7 :ObstacleType;
  trafficLightState @8 :TrafficLightState;
}
```

#### stereoGround
```capnp
struct StereoGround {
  timestamp @0 :UInt64;
  leftBoundary @1 :List(Float32);   # 7 points @ 0,5,10,15,20,25,30m
  rightBoundary @2 :List(Float32);
  minGroundDistance @3 :Float32;
  maxGroundDistance @4 :Float32;
  groundWidth @5 :Float32;
  hasStereoDepth @6 :Bool;
  hasSegmentation @7 :Bool;
  hasGroundPlane @8 :Bool;
  segmentationMask @9 :Data;         # H×W uint8 (Phase 1)
  segmentationMaskShape @10 :List(Int32);  # [height, width]
}
```

#### groundObjects
```capnp
struct GroundObjects {
  mdMonoTime @0 :UInt64;
  carStateMonoTime @1 :UInt64;
  objects @2 :List(GroundObject);
  roadSurface @3 :RoadSurface;
  roadGeometry @4 :RoadGeometry;  # Phase 3
}

struct RoadGeometry {
  roadEdges @0 :List(XYZTData);        # [left, right]
  roadEdgeConfidence @1 :Float32;
  laneLines @2 :List(XYZTData);        # Future
  laneLineConfidence @3 :List(Float32);
  detectionSource @4 :DetectionSource;  # segmentation/depth/hybrid
  validRange @5 :Float32;
  visionAgreement @6 :Float32;          # Phase 4
}

struct XYZTData {
  x @0 :List(Float32);  # 33 longitudinal points (m)
  y @1 :List(Float32);  # 33 lateral offsets (m)
  z @2 :List(Float32);  # 33 vertical offsets (m)
  t @3 :List(Float32);  # Time (empty for static)
  xStd @4 :List(Float32);  # X uncertainty
  yStd @5 :List(Float32);  # Y uncertainty
  zStd @6 :List(Float32);  # Z uncertainty
}
```

#### enhancedTrajectory
```capnp
struct EnhancedTrajectory {
  t @0 :List(Float32);
  x @1 :List(Float32);
  y @2 :List(Float32);
  z @3 :List(Float32);
  v @4 :List(Float32);
  orientation @5 :List(Float32);

  lateralAdjustment @6 :List(Float32);
  speedAdjustment @7 :List(Float32);
  numObjectsConsidered @8 :UInt32;

  convoyActive @9 :Bool;
  nooActive @14 :Bool;

  # Phase 4 - Multi-source corridors
  leftBoundary @22 :List(Float32);      # 33 points
  rightBoundary @23 :List(Float32);     # 33 points
  boundarySource @24 :BoundarySource;
  corridorConfidence @25 :Float32;
}
```

---

## Implementation Status

### Completed (Production)
- ✅ camerad: Camera capture
- ✅ stereod: Depth + YOLO + PP-LiteSeg
- ✅ stereod: Segmentation mask publishing
- ✅ groundd: Static object filtering
- ✅ groundd: Segmentation mask parsing
- ✅ groundd: Road geometry extraction (Phase 3)
- ✅ pathd: Basic trajectory planning
- ✅ path_corridor_fusion: Multi-source fusion module (Phase 4)
- ✅ controlsd: Lateral control with adjustments

### In Progress
- ⏳ pathd: Corridor fusion integration (Phase 4 complete, integration pending)
- ⏳ controlsd: Corridor enforcement (Phase 5 planned)

### Planned
- 🔜 leftd/rightd: Rear camera processing
- 🔜 pathd: Subscribe to groundObjects
- 🔜 controlsd: Hard corridor limits
- 🔜 Vision cross-validation (Phase 4)

---

## Configuration Summary

### Critical Environment Variables

```bash
# Stereo Processing
export STEREO_NUM_DISPARITIES="160"        # Disparity range (affects max depth)
export STEREO_DOWNSCALE="2"                # Reduce resolution (2x faster)
export STEREO_MAX_DEPTH_M="60.0"           # Clip far depths

# PP-LiteSeg Segmentation
export STEREO_SEG_MODEL="/path/to/pp_liteseg_rk3588.rknn"
export STEREO_SEG_INPUT="512x512"          # Input size
export STEREO_SEG_INTERVAL="2"             # Run every N frames (save NPU)

# YOLOv8n-seg Detection
export STEREO_YOLO_MODEL="/path/to/yolov8n_seg_rk3588.rknn"
export STEREO_YOLO_INPUT="640x640"
export STEREO_YOLO_CONF="0.25"             # Confidence threshold
export STEREO_YOLO_NMS="0.45"              # NMS threshold

# Road Geometry Extraction (groundd)
export EOP_GROUND_ENABLED="1"              # Enable groundd processing

# Corridor Fusion (pathd)
# (No env vars yet - hardcoded thresholds in path_corridor_fusion.py)
```

---

## Performance Characteristics

### NPU Utilization (RK3588)
- **Core 0:** PP-LiteSeg @ 7.5 Hz → 15% load
- **Core 1:** YOLOv8n-seg @ 15 Hz → 30% load
- **Core 2:** Traffic Light @ 1-5 Hz → 5% load
- **Total:** ~50% NPU usage (headroom for future models)

### CPU Utilization
- **stereod:** ~40% (disparity matching, rectification)
- **groundd:** ~15% (road geometry extraction)
- **pathd:** ~20% (trajectory planning)
- **controlsd:** ~10% (control loop)

### Memory Footprint
- **Depth map:** 3.7 MB (H×W×3 float32)
- **Segmentation mask:** 0.3 MB (512×512 uint8)
- **Messages:** ~25 KB/frame total
- **Total RAM:** ~500 MB for vision pipeline

---

## Debugging & Monitoring

### Key Log Messages
```python
# stereod
"Stereo depth stats: min=%.2fm max=%.2fm mean=%.2fm detections=%d (YOLO %d / unknown %d)"
"PP-LiteSeg inference failed, disabling segmentation"
"Ground plane: height=%.3fm confidence=%.2f boundaries=[%.2f, %.2f]"

# groundd
"Received segmentation mask: shape, unique classes"
"Road geometry extracted: confidence=%.2f, range=%.1fm"

# pathd
"Using segmentation boundaries (conf=%.2f)"
"No road boundary data available, using default corridor"

# controlsd
"Enhanced trajectory: objects=%d lateral_adj=%.2f"
```

### Visualization Tools
- **VisionIPC viewer:** Display depth map, segmentation mask
- **Cereal logger:** Record all messages for replay
- **UI overlay:** Show road edges, object boxes, trajectory

---

## Safety Considerations

### Critical Failure Modes

1. **Segmentation Failure**
   - **Impact:** No road geometry → pathd uses vision-only
   - **Mitigation:** Fallback to modelV2 road edges
   - **Detection:** hasSegmentation flag in stereoGround

2. **Depth Failure**
   - **Impact:** No 3D positioning → objects lack accurate distance
   - **Mitigation:** Fall back to monocular vision estimates
   - **Detection:** hasStereoDepth flag in stereoGround

3. **Vision Model Timeout**
   - **Impact:** No base trajectory
   - **Mitigation:** controlsd uses last known good trajectory
   - **Detection:** sm.updated['modelV2'] == False

4. **Corridor Mismatch**
   - **Impact:** Segmentation disagrees with vision
   - **Mitigation:** Use higher-confidence source, log anomaly
   - **Detection:** visionAgreement < 0.7

### Graceful Degradation Path
```
PP-LiteSeg fails → Use vision road edges only
YOLO fails → Use voxel clustering only
Stereo fails → Use monocular vision
Vision fails → Disengage openpilot (safe fallback)
```

---

## Future Enhancements

### Phase 5: Control Integration
- [ ] Hard corridor limits in controlsd
- [ ] Speed-dependent safety margins
- [ ] Anomaly logging (vision vs segmentation disagreement)

### Phase 6: Multi-Camera Fusion
- [ ] leftd/rightd rear camera processing
- [ ] 360° object tracking fusion
- [ ] Blind spot corridor validation

### Phase 7: Advanced Segmentation
- [ ] Lane marking detection (PP-LiteSeg fine-tuning)
- [ ] Temporal filtering (Kalman smoothing)
- [ ] Map integration (validate against OSM)

---

## Glossary

- **XYZ Map:** 3D point cloud (H×W×3 float32, coordinates in meters)
- **Disparity:** Pixel offset between stereo pair (inversely proportional to depth)
- **Rectification:** Geometric correction to align stereo images
- **Segmentation Mask:** Per-pixel class labels (uint8, 0=road, 1=sidewalk, etc.)
- **XYZTData:** Openpilot standard trajectory format (33 points, quadratic spacing)
- **Corridor:** Drivable road boundaries (left/right edges)
- **Lateral Adjustment:** Trajectory nudge to avoid obstacles (meters)
- **Curvature:** Path curvature (1/radius, used for steering calculation)

---

**Document Version:** 1.0
**Last Updated:** 2025-01-09
**Authors:** EnhancedOpenpilot Team
**Status:** Complete Technical Reference

