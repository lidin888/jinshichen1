# Lateral Road Segmentation Refactoring Plan

**Date:** 2025-11-10
**Status:** Design Phase
**Priority:** High (Safety-Critical for Lane Changes)

---

## Executive Summary

This document outlines the refactoring plan to add PP-LiteSeg road segmentation to `leftd` and `rightd` daemons, enabling 360° road surface understanding for safe lane changes, intersection navigation, and ramp exit/entry scenarios.

**Current State:** Only `stereod` has PP-LiteSeg road segmentation
**Target State:** All camera daemons (stereod, leftd, rightd, future frontleftd/frontrightd) provide road segmentation
**Key Benefit:** Lane change safety validation - know if adjacent lane exists and is drivable

---

## Problem Statement

### Current Gaps

**1. Blind Spot Safety**
```
leftd/rightd currently provide:
✅ Object depth (DepthAnythingAXCL)
✅ Object bboxes (YOLOv8n)
❌ Road surface segmentation
❌ Drivable area boundaries
❌ Curb/shoulder detection
```

**2. Critical Scenarios Without Lateral Segmentation**

| Scenario | Problem | Impact |
|----------|---------|--------|
| **Lane change** | Can't verify adjacent lane exists | May steer into shoulder/parking |
| **Ramp exit** | No road vs. grass distinction | May exit onto non-drivable surface |
| **Intersection** | Multiple paths, which is road? | Wrong path selection at complex intersections |
| **Construction** | Shifted lanes not detected | May follow old markings into cones |
| **Emergency vehicle** | No shoulder identification | Can't safely pull over |

**3. Integration Gaps**
- `groundd`: Only processes forward `stereoGround` geometry
- `gridd`: No lateral road boundaries from side cameras
- `pathd`: Convoy mode lacks lateral safety validation

---

## Architecture Design

### Unified Segmentation Pattern

**Before (Inconsistent):**
```
stereod:  ✅ Depth + YOLO + PP-LiteSeg
leftd:    ✅ Depth + YOLO  ❌ No segmentation
rightd:   ✅ Depth + YOLO  ❌ No segmentation
```

**After (Unified):**
```python
# Common pattern for ALL camera daemons
class CameraDaemon:
    self.depth_model: DepthAnythingAXCL  # Monocular depth
    self.yolo_model: InferenceClient      # Object detection
    self.seg_model: PPLiteSegRKNN         # Road segmentation (UNIFIED)
```

### Data Flow Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                     Camera Layer (Input)                      │
├────────────┬─────────────────┬───────────────┬───────────────┤
│  stereod   │     leftd       │    rightd     │ frontleftd/   │
│  (forward) │  (rear-left)    │ (rear-right)  │ frontrightd   │
│            │                 │               │  (future)     │
│ • Depth    │  • Depth        │ • Depth       │ • Depth       │
│ • YOLO     │  • YOLO         │ • YOLO        │ • YOLO        │
│ • PP-LiteSeg│ • PP-LiteSeg   │ • PP-LiteSeg  │ • PP-LiteSeg  │
│            │     (NEW)       │    (NEW)      │    (NEW)      │
└────────────┴─────────────────┴───────────────┴───────────────┘
      ↓               ↓                 ↓                ↓
┌──────────────────────────────────────────────────────────────┐
│                   Processing Layer (Fusion)                   │
├────────────┬─────────────────┬───────────────────────────────┤
│  trackd    │    groundd      │           gridd               │
│            │                 │                               │
│ Multi-cam  │ Road geometry   │ Occupancy/cost grid           │
│ tracking   │ • Lane lines    │ • Drivable area cost          │
│            │ • Road edges    │ • Non-road = high cost        │
│            │ • 360° fusion   │ • Lateral boundaries          │
└────────────┴─────────────────┴───────────────────────────────┘
      ↓               ↓                 ↓
┌──────────────────────────────────────────────────────────────┐
│                   Control Layer (Output)                      │
├──────────────────────────────────────────────────────────────┤
│                          pathd                               │
│                                                              │
│ • Lane change safety validation                             │
│ • Convoy mode lateral boundaries                            │
│ • Trajectory drivability checks                             │
│ • Emergency maneuver planning                               │
└──────────────────────────────────────────────────────────────┘
```

### Message Schema Extensions

**New cereal structures:**

```capnp
# cereal/log.capnp additions

struct RearLeftObjects {
  objects @0 :List(CameraObject);
  timestamp @1 :UInt64;
  frameId @2 :UInt32;
  roadSegmentation @3 :RoadSegmentation;  # NEW
}

struct RearRightObjects {
  objects @0 :List(CameraObject);
  timestamp @1 :UInt64;
  frameId @2 :UInt32;
  roadSegmentation @3 :RoadSegmentation;  # NEW
}

struct RoadSegmentation {
  # Raw segmentation mask (Cityscapes classes)
  segmentationMask @0 :Data;           # H×W uint8 (class IDs: 0=road, 1=sidewalk, etc.)
  segmentationMaskShape @1 :List(UInt16);  # [height, width]

  # Extracted road geometry (3D coordinates)
  roadEdges @2 :List(XYZTData);        # [left_edge, right_edge] in camera frame
  roadEdgeConfidence @3 :Float32;      # Confidence score [0-1]

  # Drivable area mask (binary)
  drivableAreaMask @4 :Data;           # H×W bool (True = drivable)
  drivableAreaConfidence @5 :Float32;  # Overall confidence [0-1]

  # Metadata
  detectionSource @6 :DetectionSource;
  validRange @7 :Float32;              # Max reliable distance (meters)
  hasDepthFusion @8 :Bool;             # True if depth map was used

  enum DetectionSource {
    none @0;
    segmentation @1;  # PP-LiteSeg only
    hybrid @2;        # Segmentation + depth fusion
  }
}

# Extension to GroundObjects for multi-camera fusion
struct GroundObjects {
  # ... existing fields ...

  struct RoadGeometry {
    # ... existing fields ...

    # NEW: Multi-camera road edge sources
    roadEdgeSources @X :List(EdgeSource);

    struct EdgeSource {
      camera @0 :Text;           # "stereo", "left", "right", "front_left", "front_right"
      edges @1 :List(XYZTData);  # Road edges in ego frame
      confidence @2 :Float32;
      validRange @3 :Float32;
    }
  }
}
```

---

## Implementation Plan

### Phase 1: Core Infrastructure (2-3 days)

**Goal:** Add PP-LiteSeg to leftd/rightd with existing stereod pattern

#### 1.1 Shared Segmentation Module
```python
# selfdrive/modeld/vision/pp_liteseg_common.py (NEW FILE)

from dataclasses import dataclass
import numpy as np
from selfdrive.modeld.vision.pp_liteseg_rknn import PPLiteSegRKNN

@dataclass
class RoadSegmentationResult:
    """Output from road segmentation processing."""
    mask: np.ndarray              # H×W uint8 (Cityscapes class IDs)
    road_mask: np.ndarray          # H×W bool (True = road)
    left_edge: np.ndarray          # Nx3 float32 (X, Y, Z in camera frame)
    right_edge: np.ndarray         # Nx3 float32
    confidence: float              # Overall confidence [0-1]
    valid_range: float             # Max reliable distance (meters)

class RoadSegmentationProcessor:
    """Shared segmentation logic for all camera daemons."""

    def __init__(self, model_path: str, input_size: tuple[int, int],
                 include_sidewalk: bool = False):
        self.seg_model = PPLiteSegRKNN(model_path, input_size)
        self.road_labels = {0}  # Cityscapes road class
        if include_sidewalk:
            self.road_labels.add(1)  # Sidewalk class

    def process_frame(self, frame: np.ndarray, depth_map: np.ndarray) -> RoadSegmentationResult:
        """
        Run segmentation + extract road edges from depth.

        Args:
            frame: BGR image (H×W×3 uint8)
            depth_map: Depth map (H×W float32) in meters

        Returns:
            RoadSegmentationResult with mask, edges, and metadata
        """
        # Run PP-LiteSeg inference
        seg_mask = self.seg_model.infer(frame)

        # Extract road mask
        road_mask = np.isin(seg_mask, list(self.road_labels))

        # Extract road edges using existing groundd logic
        from selfdrive.groundd.ground_geometry import extract_road_edges, compute_edge_confidence
        left_edge, right_edge = extract_road_edges(seg_mask, depth_map)
        confidence = compute_edge_confidence(left_edge, right_edge)

        # Compute valid range (max depth with road detection)
        if len(left_edge) > 0 and len(right_edge) > 0:
            valid_range = float(max(left_edge[:, 2].max(), right_edge[:, 2].max()))
        else:
            valid_range = 0.0

        return RoadSegmentationResult(
            mask=seg_mask,
            road_mask=road_mask,
            left_edge=left_edge,
            right_edge=right_edge,
            confidence=confidence,
            valid_range=valid_range,
        )
```

#### 1.2 Modify leftd/leftd.py
```python
# selfdrive/leftd/leftd.py modifications

from selfdrive.modeld.vision.pp_liteseg_common import RoadSegmentationProcessor

class LeftDFinal:
    def __init__(self):
        # ... existing depth + YOLO initialization ...

        # NEW: Add PP-LiteSeg road segmentation
        seg_model_path = os.getenv("LEFT_SEG_MODEL", "/path/to/pp_liteseg_rk3588.rknn")
        seg_input_size = tuple(int(v) for v in os.getenv("LEFT_SEG_INPUT", "512x512").split("x"))
        seg_interval = int(os.getenv("LEFT_SEG_INTERVAL", "2"))  # Run every 2nd frame (10Hz @ 20fps)

        if Path(seg_model_path).exists():
            try:
                self.seg_processor = RoadSegmentationProcessor(
                    model_path=seg_model_path,
                    input_size=seg_input_size,
                    include_sidewalk=False,  # Only road surface
                )
                self.seg_interval = seg_interval
                self._seg_frame_counter = 0
                self._last_seg_result = None
                logger.info(f"PP-LiteSeg enabled: {seg_model_path} @ {seg_input_size}, interval={seg_interval}")
            except Exception as e:
                logger.warning(f"Failed to initialize PP-LiteSeg: {e}")
                self.seg_processor = None
        else:
            logger.warning(f"PP-LiteSeg model not found: {seg_model_path}")
            self.seg_processor = None

    def _process_frame_axcl(self, frame: np.ndarray) -> Dict[str, Any]:
        """Process frame using the centralized inference stack."""
        start_time = time.time()

        # Existing YOLO inference
        yolo_start = time.time()
        detections = self._infer_yolo(frame)
        yolo_time = (time.time() - yolo_start) * 1000

        # Existing depth inference
        depth_start = time.time()
        depth_map = self._infer_depth(frame)
        depth_time = (time.time() - depth_start) * 1000

        # NEW: Road segmentation inference
        seg_result = None
        seg_time = 0.0
        if self.seg_processor is not None:
            seg_start = time.time()
            try:
                if self._seg_frame_counter % self.seg_interval == 0:
                    seg_result = self.seg_processor.process_frame(frame, depth_map)
                    self._last_seg_result = seg_result
                else:
                    seg_result = self._last_seg_result  # Reuse last result
            except Exception as e:
                logger.warning(f"PP-LiteSeg inference failed: {e}")
                seg_result = None
            finally:
                self._seg_frame_counter = (self._seg_frame_counter + 1) % 1_000_000
                seg_time = (time.time() - seg_start) * 1000

        # Existing object fusion
        fused_objects = self._fuse_detections_with_depth(detections, depth_map)
        total_time = (time.time() - start_time) * 1000

        return {
            'objects': fused_objects,
            'depth_map': depth_map,
            'road_segmentation': seg_result,  # NEW
            'processing_time_ms': total_time,
            'detection_count': len(detections),
            'yolo_time_ms': yolo_time,
            'depth_time_ms': depth_time,
            'seg_time_ms': seg_time,  # NEW
            'yolo_backend': self._yolo_model_id if self._inference_client else 'disabled',
            'depth_backend': 'axcl' if self._depth_runner is not None else 'disabled',
            'seg_backend': 'rknn' if self.seg_processor is not None else 'disabled',  # NEW
        }
```

#### 1.3 Modify rightd/rightd.py
```python
# selfdrive/rightd/rightd.py modifications
# (Same pattern as leftd - copy from 1.2 and adjust naming)
```

#### 1.4 Update cereal schemas
```bash
# cereal/log.capnp modifications
# Add RoadSegmentation struct and extend RearLeftObjects/RearRightObjects

# Rebuild bindings
scons -u -j$(nproc)
```

---

### Phase 2: Message Publishing (1 day)

**Goal:** Publish lateral road segmentation data via cereal messages

#### 2.1 Publish from leftd
```python
# selfdrive/leftd/leftd.py

def _publish_results(self, frame: np.ndarray, result: Dict[str, Any]) -> None:
    """Publish detection results via messaging."""
    try:
        # Existing: Publish camera frame
        self.vipc.send(VisionStreamType.VISION_STREAM_REAR_LEFT, frame, self.frame_id)

        # Create objects message
        objects_msg = messaging.new_message('rearLeftObjects')
        objects_msg.rearLeftObjects.objects = result['objects']
        objects_msg.rearLeftObjects.timestamp = time.time()
        objects_msg.rearLeftObjects.frameId = self.frame_id

        # NEW: Add road segmentation data
        seg_result = result.get('road_segmentation')
        if seg_result is not None:
            road_seg = objects_msg.rearLeftObjects.roadSegmentation

            # Raw segmentation mask
            road_seg.segmentationMask = seg_result.mask.tobytes()
            road_seg.segmentationMaskShape = [seg_result.mask.shape[0], seg_result.mask.shape[1]]

            # Extracted road edges (in left camera frame)
            from selfdrive.groundd.ground_geometry import edge_to_xyzdata
            road_seg.roadEdges = [
                edge_to_xyzdata(seg_result.left_edge),
                edge_to_xyzdata(seg_result.right_edge),
            ]
            road_seg.roadEdgeConfidence = seg_result.confidence

            # Drivable area mask
            road_seg.drivableAreaMask = seg_result.road_mask.tobytes()
            road_seg.drivableAreaConfidence = seg_result.confidence

            # Metadata
            road_seg.detectionSource = log.RoadSegmentation.DetectionSource.hybrid
            road_seg.validRange = seg_result.valid_range
            road_seg.hasDepthFusion = True

        self.pm.send('rearLeftObjects', objects_msg)

    except Exception as e:
        logger.warning(f"Publishing failed: {e}")
```

#### 2.2 Publish from rightd
```python
# selfdrive/rightd/rightd.py
# (Same pattern as leftd - adjust message name to 'rearRightObjects')
```

---

### Phase 3: groundd Fusion (1-2 days)

**Goal:** Fuse multi-camera road geometry into unified road model

#### 3.1 Subscribe to lateral cameras
```python
# selfdrive/groundd/groundd.py

class GroundDaemon:
    def __init__(self):
        self.sm = messaging.SubMaster([
            "stereoGround",
            "rearLeftObjects",   # NEW
            "rearRightObjects",  # NEW
            "deviceState",
            "selfdriveState",
            "carState",
            # ...
        ])
```

#### 3.2 Transform side camera edges to ego frame
```python
# selfdrive/groundd/ground_geometry.py (NEW FUNCTIONS)

def transform_left_camera_to_ego(edges: List[np.ndarray],
                                 camera_pose: CameraPose) -> List[np.ndarray]:
    """
    Transform road edges from left camera frame to ego vehicle frame.

    Args:
        edges: [left_edge, right_edge] in left camera frame
        camera_pose: Camera extrinsics (position, rotation)

    Returns:
        Transformed edges in ego frame
    """
    # Apply rotation + translation from camera calibration
    # Camera pose: typically 90° left, ~1.5m lateral offset
    transformed = []
    for edge in edges:
        # Homogeneous transform: [R|t] * [X Y Z 1]^T
        edge_homo = np.hstack([edge, np.ones((len(edge), 1))])
        edge_ego = (camera_pose.R @ edge_homo.T + camera_pose.t).T
        transformed.append(edge_ego[:, :3])  # Drop homogeneous coordinate
    return transformed

def transform_right_camera_to_ego(edges: List[np.ndarray],
                                  camera_pose: CameraPose) -> List[np.ndarray]:
    """Transform road edges from right camera frame to ego frame."""
    # Similar to left camera, but mirrored
    # Camera pose: typically 90° right, ~1.5m lateral offset
    # (Implementation similar to transform_left_camera_to_ego)
    pass
```

#### 3.3 Fuse multi-camera geometry
```python
# selfdrive/groundd/groundd.py

def _fuse_lateral_geometry(self) -> List[EdgeSource]:
    """
    Fuse road geometry from all cameras into unified road model.

    Returns:
        List of EdgeSource with camera name, edges, confidence, range
    """
    edge_sources = []

    # Forward geometry (existing - stereod)
    if self.sm.updated["stereoGround"]:
        stereo_ground = self.sm["stereoGround"]
        if stereo_ground.hasSegmentation and stereo_ground.roadEdges:
            edge_sources.append({
                'camera': 'stereo',
                'edges': stereo_ground.roadEdges,  # Already in ego frame
                'confidence': stereo_ground.roadEdgeConfidence,
                'validRange': stereo_ground.validRange,
            })

    # Left lateral geometry (NEW)
    if self.sm.updated["rearLeftObjects"]:
        left_objects = self.sm["rearLeftObjects"]
        road_seg = left_objects.roadSegmentation
        if road_seg and road_seg.roadEdges:
            # Transform from left camera frame to ego frame
            left_edges_ego = transform_left_camera_to_ego(
                edges=road_seg.roadEdges,
                camera_pose=self.left_camera_pose,  # From calibration
            )
            edge_sources.append({
                'camera': 'left',
                'edges': left_edges_ego,
                'confidence': road_seg.roadEdgeConfidence,
                'validRange': road_seg.validRange,
            })

    # Right lateral geometry (NEW)
    if self.sm.updated["rearRightObjects"]:
        right_objects = self.sm["rearRightObjects"]
        road_seg = right_objects.roadSegmentation
        if road_seg and road_seg.roadEdges:
            # Transform from right camera frame to ego frame
            right_edges_ego = transform_right_camera_to_ego(
                edges=road_seg.roadEdges,
                camera_pose=self.right_camera_pose,  # From calibration
            )
            edge_sources.append({
                'camera': 'right',
                'edges': right_edges_ego,
                'confidence': road_seg.roadEdgeConfidence,
                'validRange': road_seg.validRange,
            })

    return edge_sources

def _publish_ground_objects(self, static_objs: List[log.CameraObject]) -> None:
    """Publish ground objects message with multi-camera fusion."""
    msg = messaging.new_message("groundObjects")
    ground_msg = msg.groundObjects

    # ... existing object publishing ...

    # NEW: Multi-camera road geometry fusion
    edge_sources = self._fuse_lateral_geometry()
    if edge_sources:
        ground_msg.roadGeometry.roadEdgeSources = edge_sources

        # Compute unified road edges (weighted average by confidence)
        fused_edges = self._compute_fused_edges(edge_sources)
        ground_msg.roadGeometry.roadEdges = fused_edges

    self.pm.send("groundObjects", msg)
```

---

### Phase 4: gridd Cost Map Integration (1 day)

**Goal:** Mark non-drivable areas in occupancy grid using lateral segmentation

#### 4.1 Subscribe to lateral cameras
```python
# selfdrive/gridd/gridd.py

class GridFusion:
    def __init__(self):
        self.sm = messaging.SubMaster([
            "stereoObjects",
            "rearLeftObjects",   # Already subscribed for objects
            "rearRightObjects",  # Already subscribed for objects
            "trackedObjects",
            "predictedObjects",
            "stereoGround",
            "navigationData",
            "voxelObjects",
        ])
```

#### 4.2 Mark lateral non-drivable zones
```python
# selfdrive/gridd/gridd.py

def _mark_lateral_non_drivable(self) -> int:
    """
    Mark non-road areas as high cost using side camera segmentation.

    Returns:
        Source flag if any lateral segmentation was applied
    """
    applied_sources = 0

    # Left camera non-drivable zones
    if self.sm.updated["rearLeftObjects"]:
        left_objects = self.sm["rearLeftObjects"]
        road_seg = left_objects.roadSegmentation
        if road_seg and road_seg.drivableAreaMask:
            # Parse drivable mask
            mask = np.frombuffer(road_seg.drivableAreaMask, dtype=bool)
            H, W = road_seg.segmentationMaskShape
            drivable_mask = mask.reshape(H, W)
            non_drivable_mask = ~drivable_mask

            # Apply to grid (transform to ego frame, mark as high cost)
            self._apply_segmentation_mask_to_grid(
                mask=non_drivable_mask,
                camera='left',
                cost=self.config.non_drivable_cost,  # High cost
            )
            applied_sources |= SOURCE_REAR_LEFT

    # Right camera non-drivable zones
    if self.sm.updated["rearRightObjects"]:
        right_objects = self.sm["rearRightObjects"]
        road_seg = right_objects.roadSegmentation
        if road_seg and road_seg.drivableAreaMask:
            # Parse drivable mask
            mask = np.frombuffer(road_seg.drivableAreaMask, dtype=bool)
            H, W = road_seg.segmentationMaskShape
            drivable_mask = mask.reshape(H, W)
            non_drivable_mask = ~drivable_mask

            # Apply to grid
            self._apply_segmentation_mask_to_grid(
                mask=non_drivable_mask,
                camera='right',
                cost=self.config.non_drivable_cost,
            )
            applied_sources |= SOURCE_REAR_RIGHT

    return applied_sources

def run(self) -> None:
    rk = Ratekeeper(20, warning=False)
    self._set_available(True)
    try:
        while True:
            # ... existing fusion logic ...

            # NEW: Apply lateral segmentation to grid
            source_flags |= self._mark_lateral_non_drivable()

            msg = self.grid.to_message(int(time.time() * 1e9), self.frame_id, source_flags)
            self.pm.send("gridObjects", msg)
            self.frame_id += 1

            rk.keep_time()
    # ... error handling ...
```

#### 4.3 Add grid configuration
```python
# selfdrive/gridd/grid/grid_map.py

class GridConfig:
    # ... existing fields ...

    # NEW: Non-drivable area cost (higher than obstacles)
    non_drivable_cost: float = 200.0  # Very high cost (obstacles are 100.0)
```

---

### Phase 5: pathd Lateral Safety Validation (1-2 days)

**Goal:** Validate lane change trajectories stay on drivable surface

#### 5.1 Subscribe to lateral cameras
```python
# selfdrive/pathd/pathd.py

class StarD:
    def __init__(self):
        self.sm = messaging.SubMaster([
            'trackedObjects',
            'predictedObjects',
            'carState',
            'gridObjects',
            'groundObjects',
            'rearLeftObjects',   # NEW
            'rearRightObjects',  # NEW
        ])
```

#### 5.2 Add lateral drivability check
```python
# selfdrive/pathd/pathd.py

def _check_lateral_drivability(self, trajectory_y: list[float],
                                left_objects, right_objects) -> tuple[bool, str]:
    """
    Check if lateral trajectory stays on drivable surface.

    Uses side camera segmentation to validate lane change safety.

    Args:
        trajectory_y: Lateral positions (meters from center, negative=left)
        left_objects: rearLeftObjects message
        right_objects: rearRightObjects message

    Returns:
        (is_drivable: bool, reason: str)
    """
    LATERAL_THRESHOLD = 1.0  # meters (beyond this, check side cameras)

    for traj_y in trajectory_y:
        if not math.isfinite(traj_y):
            continue

        # Moving left - check left camera segmentation
        if traj_y < -LATERAL_THRESHOLD and left_objects:
            road_seg = left_objects.roadSegmentation
            if not road_seg or not road_seg.drivableAreaMask:
                return (False, "left_no_segmentation")

            # Check if trajectory position is on drivable surface
            if not self._is_lateral_position_drivable(traj_y, road_seg, camera='left'):
                return (False, f"left_non_drivable y={traj_y:.2f}")

        # Moving right - check right camera segmentation
        if traj_y > LATERAL_THRESHOLD and right_objects:
            road_seg = right_objects.roadSegmentation
            if not road_seg or not road_seg.drivableAreaMask:
                return (False, "right_no_segmentation")

            # Check if trajectory position is on drivable surface
            if not self._is_lateral_position_drivable(traj_y, road_seg, camera='right'):
                return (False, f"right_non_drivable y={traj_y:.2f}")

    return (True, "drivable")

def _is_lateral_position_drivable(self, lateral_y: float, road_seg, camera: str) -> bool:
    """
    Check if a lateral position is on drivable surface using segmentation mask.

    Args:
        lateral_y: Lateral offset in ego frame (meters)
        road_seg: RoadSegmentation message from side camera
        camera: 'left' or 'right'

    Returns:
        True if position is drivable
    """
    # Parse drivable mask
    mask = np.frombuffer(road_seg.drivableAreaMask, dtype=bool)
    H, W = road_seg.segmentationMaskShape
    drivable_mask = mask.reshape(H, W)

    # Transform lateral_y to camera frame pixel coordinates
    # (This requires camera intrinsics/extrinsics - simplified here)
    pixel_x, pixel_y = self._ego_to_camera_pixel(lateral_y, camera)

    if 0 <= pixel_y < H and 0 <= pixel_x < W:
        return drivable_mask[pixel_y, pixel_x]
    else:
        return False  # Out of camera view = not drivable
```

#### 5.3 Integrate into trajectory validation
```python
# selfdrive/pathd/pathd.py

def _validate_trajectory_safety(self, trajectory_x: list[float], trajectory_y: list[float],
                                 ground_objects, grid_view,
                                 left_objects, right_objects) -> tuple[bool, str, str]:
    """
    Multi-layer safety validation for trajectories.

    Safety hierarchy (most to least restrictive):
    1. Road edges (groundd) - CRITICAL
    2. Grid obstacles (gridd) - CRITICAL
    3. Lane lines (groundd) - WARNING
    4. Lateral drivability (leftd/rightd segmentation) - CRITICAL (NEW)
    """
    # Layer 1: Road edge violation
    edge_violation, edge_reason = self._check_road_edges(trajectory_y, ground_objects)
    if edge_violation:
        return (False, f"road_edge: {edge_reason}", "critical")

    # Layer 2: Grid obstacle collision
    grid_collision, grid_reason = self._check_grid_collision(trajectory_x, trajectory_y, grid_view)
    if grid_collision:
        return (False, f"grid_obstacle: {grid_reason}", "critical")

    # Layer 3: Lane line violation
    lane_violation, lane_reason = self._check_lane_boundaries(trajectory_y, ground_objects)
    if lane_violation:
        return (False, f"lane_boundary: {lane_reason}", "warning")

    # Layer 4: Lateral drivability (NEW)
    lateral_ok, lateral_reason = self._check_lateral_drivability(trajectory_y, left_objects, right_objects)
    if not lateral_ok:
        return (False, f"lateral_drivability: {lateral_reason}", "critical")

    return (True, "safe", "none")
```

---

## NPU Budget Analysis

### Current NPU Load
```
Main NPU (RK3588):
├─ modeld (vision + policy): 3.5 TOPS @ 20Hz
├─ stereod YOLOv8n-seg:      1.5 TOPS @ 15Hz
└─ stereod PP-LiteSeg:       1.0 TOPS @ 15Hz
───────────────────────────────────────────
   Total:                    6.0 TOPS (100% utilization) ✅

PCIe NPU (AX650N):
├─ driverd (driver monitor): 0.5 TOPS @ 10Hz
├─ leftd DepthAnything:      1.0 TOPS @ 20Hz
├─ leftd YOLOv8n:            0.75 TOPS @ 20Hz
├─ rightd DepthAnything:     1.0 TOPS @ 20Hz
└─ rightd YOLOv8n:           0.75 TOPS @ 20Hz
───────────────────────────────────────────
   Total:                    4.0 TOPS (67% utilization)
```

### After Adding PP-LiteSeg to leftd/rightd

**Option 1: Full Rate (20Hz)**
```
PCIe NPU:
├─ driverd:                  0.5 TOPS @ 10Hz
├─ leftd DepthAnything:      1.0 TOPS @ 20Hz
├─ leftd YOLOv8n:            0.75 TOPS @ 20Hz
├─ leftd PP-LiteSeg:         1.0 TOPS @ 20Hz  ⚠️ NEW
├─ rightd DepthAnything:     1.0 TOPS @ 20Hz
├─ rightd YOLOv8n:           0.75 TOPS @ 20Hz
└─ rightd PP-LiteSeg:        1.0 TOPS @ 20Hz  ⚠️ NEW
───────────────────────────────────────────
   Total:                    6.0 TOPS (100% utilization) ⚠️ TIGHT
```

**Option 2: Half Rate (10Hz) - RECOMMENDED**
```
PCIe NPU:
├─ driverd:                  0.5 TOPS @ 10Hz
├─ leftd DepthAnything:      1.0 TOPS @ 20Hz
├─ leftd YOLOv8n:            0.75 TOPS @ 20Hz
├─ leftd PP-LiteSeg:         0.5 TOPS @ 10Hz  ✅ NEW (interval=2)
├─ rightd DepthAnything:     1.0 TOPS @ 20Hz
├─ rightd YOLOv8n:           0.75 TOPS @ 20Hz
└─ rightd PP-LiteSeg:        0.5 TOPS @ 10Hz  ✅ NEW (interval=2)
───────────────────────────────────────────
   Total:                    5.0 TOPS (83% utilization) ✅ SAFE
```

**Option 3: Alternating (10Hz each, never same frame) - OPTIMAL**
```python
# leftd runs segmentation on even frames
if frame_id % 2 == 0:
    leftd_seg = True
    rightd_seg = False
else:
    leftd_seg = False
    rightd_seg = True

# Effective load: 0.5 TOPS total (not 1.0) ✅
# Visual coverage: Always have one side segmented (no blind spots)
```

### Recommendation

**Use Option 2 (Half Rate)** for simplicity:
- 10Hz segmentation is sufficient for lane changes (human reaction time ~200ms)
- 83% PCIe NPU utilization leaves headroom for spikes
- No complex alternating logic needed

---

## Testing Strategy

### Unit Tests

```python
# selfdrive/modeld/vision/test_pp_liteseg_common.py

def test_segmentation_processor():
    """Test RoadSegmentationProcessor with dummy data."""
    processor = RoadSegmentationProcessor(
        model_path="/path/to/test_model.rknn",
        input_size=(512, 512),
    )

    # Create test frame + depth
    frame = np.random.randint(0, 255, (720, 1280, 3), dtype=np.uint8)
    depth = np.random.uniform(1.0, 50.0, (720, 1280)).astype(np.float32)

    # Run processing
    result = processor.process_frame(frame, depth)

    # Validate output
    assert result.mask.shape == (720, 1280)
    assert result.road_mask.shape == (720, 1280)
    assert len(result.left_edge) > 0
    assert len(result.right_edge) > 0
    assert 0.0 <= result.confidence <= 1.0
```

### Integration Tests

```python
# selfdrive/test/test_lateral_segmentation.py

def test_leftd_segmentation_publishing():
    """Test that leftd publishes road segmentation correctly."""
    # Start leftd daemon
    # Subscribe to rearLeftObjects
    # Verify roadSegmentation field is populated
    pass

def test_groundd_multi_camera_fusion():
    """Test groundd fuses stereo + left + right geometry."""
    # Publish mock stereoGround, rearLeftObjects, rearRightObjects
    # Subscribe to groundObjects
    # Verify roadGeometry.roadEdgeSources contains all 3 cameras
    pass

def test_pathd_lateral_safety_validation():
    """Test pathd rejects unsafe lateral trajectories."""
    # Publish tracked objects with lateral movement
    # Publish mock segmentation showing non-drivable right side
    # Verify pathd blocks right lane change
    pass
```

### On-Vehicle Validation

**Scenario 1: Lane Change Safety**
```
Setup: Two-lane highway with shoulder
Test: Activate turn signal right, verify pathd checks right segmentation
Expected: Lane change allowed if shoulder is far, blocked if shoulder is close
```

**Scenario 2: Ramp Exit**
```
Setup: Highway exit ramp with grass shoulder
Test: Follow lead vehicle exiting, verify groundd identifies road boundaries
Expected: System maintains trajectory on paved surface, not grass
```

**Scenario 3: Intersection Navigation**
```
Setup: 4-way intersection with multiple possible paths
Test: Turn left, verify groundd fuses forward + left camera geometry
Expected: System follows correct path, ignores adjacent straight-through lane
```

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| **NPU budget overflow** | Medium | High | Use interval=2 (10Hz) for leftd/rightd segmentation |
| **Coordinate transform errors** | Medium | Critical | Extensive unit tests for camera-to-ego transforms |
| **Side camera segmentation quality** | Low | Medium | Side cameras have suboptimal angle, but 10Hz is forgiving |
| **Cereal schema breaking changes** | Low | Medium | Version schema carefully, maintain backward compatibility |
| **Integration bugs (groundd/gridd)** | Medium | High | Comprehensive integration tests before deployment |

---

## Timeline

| Phase | Duration | Dependencies | Deliverables |
|-------|----------|--------------|--------------|
| **Phase 1: Core Infrastructure** | 2-3 days | None | PP-LiteSeg in leftd/rightd, shared module |
| **Phase 2: Message Publishing** | 1 day | Phase 1 | Cereal schema + message publishing |
| **Phase 3: groundd Fusion** | 1-2 days | Phase 2 | Multi-camera road geometry fusion |
| **Phase 4: gridd Integration** | 1 day | Phase 2 | Lateral non-drivable zone marking |
| **Phase 5: pathd Safety** | 1-2 days | Phases 3-4 | Lateral drivability validation |
| **Phase 6: Testing** | 2-3 days | Phase 5 | Unit + integration + on-vehicle tests |
| **Total** | **8-12 days** | | **Production-ready lateral segmentation** |

---

## Future Enhancements

### Phase 7: Front Camera Segmentation (Optional)

**When:** After proving lateral segmentation value on rear cameras

**What:** Add PP-LiteSeg to future front-left/front-right cameras

**Why:** Complete 360° road topology for complex intersections

```
Current (6 cameras):
├─ road (forward)
├─ wide_road (forward-wide)
├─ driver (interior)
├─ stereo_left (forward-stereo)
├─ stereo_right (forward-stereo)
└─ (rear-left/rear-right externally)

Future (8 cameras):
├─ ... (existing 6)
├─ front_left (forward-left blind spot)
└─ front_right (forward-right blind spot)
```

### Phase 8: 360° Road Topology Model

**Goal:** Unified road surface model for all scenarios

```python
# selfdrive/groundd/topology.py (NEW)

class RoadTopologyModel:
    """360° road surface model from all cameras."""

    def fuse_all_cameras(self):
        """
        Fuse 8-camera segmentation into unified model.

        Outputs:
        - All drivable surfaces (lanes, shoulders, parking)
        - All non-drivable surfaces (curbs, grass, barriers)
        - Lane topology (which lanes connect at intersections)
        - Ramp/exit geometry (merge points, split points)
        """
        pass
```

---

## Success Metrics

### Functional Metrics
- ✅ leftd/rightd publish road segmentation at 10Hz
- ✅ groundd fuses 3+ camera geometry sources
- ✅ gridd marks lateral non-drivable zones
- ✅ pathd validates lane change drivability

### Performance Metrics
- ✅ PCIe NPU utilization < 85%
- ✅ Segmentation latency < 50ms @ 10Hz
- ✅ End-to-end pipeline < 100ms (camera → pathd decision)

### Safety Metrics
- ✅ Zero false-negative lane changes (always validate when needed)
- ✅ < 5% false-positive blocks (acceptable inconvenience vs. safety)
- ✅ Ramp exit safety: 100% stay on paved surface

---

## Conclusion

This refactoring enables **360° road surface understanding** critical for safe autonomous lane changes, intersection navigation, and ramp exit/entry. By adding PP-LiteSeg to lateral cameras (leftd/rightd), we gain:

1. **Lane change safety**: Validate adjacent lane exists and is drivable
2. **Intersection handling**: Distinguish multiple possible paths
3. **Ramp exit safety**: Stay on paved surface, avoid shoulders/grass
4. **Construction zones**: Adapt to shifted lane markings

The architecture is **modular** (add cameras incrementally), **performant** (fits in NPU budget), and **extensible** (ready for future 360° topology).

**Next Steps:**
1. Review this plan with team
2. Get approval on cereal schema changes
3. Begin Phase 1 implementation (PP-LiteSeg integration)
4. Validate NPU budget on hardware
5. Iterate based on on-vehicle testing

---

**Document Version:** 1.0
**Last Updated:** 2025-11-10
**Author:** EnhancedOpenpilot Development Team
