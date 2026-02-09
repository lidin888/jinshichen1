# Road Segmentation Integration for ADAS Control System

**Date:** 2025-01-08
**Status:** Design Document
**Authors:** Enhanced Openpilot Team

---

## Executive Summary

This document outlines the integration strategy for PP-LiteSeg semantic road segmentation into the EnhancedOpenPilot ADAS control system. While PP-LiteSeg inference is already operational in `stereod` (running at 15 Hz on RK3588 NPU), the segmentation data is currently only used for ground surface detection and not leveraged by the control/planning layers.

**Key Findings:**
- ✅ PP-LiteSeg is **fully operational** (9.4 MB RKNN model, ~1.0 TOPS @ 15 Hz)
- ✅ Data flow exists: camera → inference → class mask → ground fusion
- ❌ Control system **does not consume** segmentation data for path planning or safety constraints
- ❌ Rich semantic information (19 Cityscapes classes) is **underutilized** (only road/sidewalk classes used)

**Objective:**
Enable safety-critical control decisions using pixel-precise drivable area boundaries, improving:
1. **Lane keeping accuracy** (especially when lane lines are faded/absent)
2. **Collision avoidance** (hard road boundaries vs. traversable areas)
3. **Emergency maneuver safety** (ensure evasive actions stay on-road)
4. **Degraded condition robustness** (dirt roads, construction zones, night driving)

---

## Table of Contents

1. [Current Implementation Status](#1-current-implementation-status)
2. [Industry Context & Best Practices](#2-industry-context--best-practices)
3. [EnhancedOpenPilot Control Architecture](#3-enhancedopenpilot-control-architecture)
4. [Integration Design Options](#4-integration-design-options)
5. [Recommended Architecture](#5-recommended-architecture)
6. [Implementation Roadmap](#6-implementation-roadmap)
7. [Safety & Validation Requirements](#7-safety--validation-requirements)
8. [References](#8-references)

---

## 1. Current Implementation Status

### 1.1 PP-LiteSeg Inference Pipeline

**Operational Components:**
- **Model:** `/home/vcar/eop/selfdrive/stereod/models/pp_liteseg_rk3588.rknn` (9.4 MB, INT8 quantized)
- **Wrapper:** `selfdrive/modeld/vision/pp_liteseg_rknn.py` (complete preprocessing/inference/post-processing)
- **Integration:** `selfdrive/stereod/stereod.py` (lines 251-273, 1203-1215)
- **Performance:** ~15-20ms inference @ 15 Hz, 1.0 TOPS NPU budget

**Data Flow:**
```
Camera (NV12) → BGR conversion → Rectification
    ↓
PP-LiteSeg inference (every 2nd frame, cached)
    ↓
Class mask (512×512 uint8, 19 Cityscapes classes)
    ↓
Road mask extraction (class 0 + optional sidewalk class 1)
    ↓
Fusion with stereo depth + height analysis + YOLO exclusion
    ↓
Ground mask → stereoGround message (hasSegmentation flag only)
```

**What's Published:**
- `stereoGround.hasSegmentation` = True (boolean flag)
- `stereoGround.leftBoundary` / `rightBoundary` (derived from fused ground mask, not pure segmentation)

**What's NOT Published:**
- Raw segmentation class mask
- Per-pixel confidence scores
- Segmentation-derived road boundaries (pure, not fused)
- Additional semantic classes (vehicle, person, traffic signs)

### 1.2 Current Control System Usage

**Lane Keeping:**
- **Data source:** `modelV2.laneLines` (vision model predictions)
- **Usage:** `controlsd.py:318-328` uses `desiredCurvature` for steering
- **Path constraints:** `pathd.py:702-753` extracts road edges from `modelV2.roadEdges`
- **Segmentation influence:** ❌ **NONE** (control system unaware of PP-LiteSeg data)

**Collision Avoidance:**
- **Data source:** `stereoObjects` (YOLO detections + SORT tracking)
- **Usage:** `pathd.py` Smart Offset Controller (SOC) adds lateral offsets to avoid objects
- **Road boundaries:** Limited to vision model predictions (not segmentation)
- **Segmentation influence:** ❌ **NONE**

**Gap Analysis:**
| Feature | Current State | Segmentation Potential |
|---------|---------------|------------------------|
| Lane line detection | Vision model only | ✅ Redundancy check, faded line fallback |
| Road edge detection | Vision model predictions | ✅ Pixel-precise boundaries from segmentation |
| Drivable area | Implicit from lane geometry | ✅ Explicit binary mask (road vs. non-road) |
| Obstacle exclusion | YOLO bounding boxes | ✅ Pixel-precise masks from instance segmentation |
| Surface type awareness | None | ✅ Sidewalk, terrain, crosswalk detection |

---

## 2. Industry Context & Best Practices

### 2.1 Autoware (Open-Source ADS Platform)

**Status (2025):** Free space segmentation models achieve ~80% IoU on benchmark datasets.

**Architecture:**
- **Multi-task learning:** Single network outputs traffic objects, drivable area, and lane lines simultaneously
- **Fusion approach:** Semantic segmentation + LiDAR pointcloud fusion
  - Removes non-drivable pointclouds (vegetation, background objects)
  - Validates LiDAR detections against semantic classes
- **Models used:** YOLOPv2 (halves inference time vs. benchmarks), TwinLiteNet (lightweight for embedded)

**Key Insight:**
> Autoware treats segmentation as a **validation layer** for other sensors, not standalone. Confidence-based fusion prevents over-reliance on vision in degraded conditions.

### 2.2 Tesla FSD (Occupancy Networks)

**Evolution:**
1. **Phase 1 (2019-2021):** Image segmentation per camera → 2D drivable space
   - **Problem:** Horizon artifacts, depth ambiguity, inconsistent multi-camera fusion
2. **Phase 2 (2022+):** 3D Occupancy Networks (BEVNet)
   - Volumetric voxel grid (0.5m resolution) in bird's-eye view
   - Each voxel classified: free, occupied (static), occupied (dynamic)
   - Runs >100 FPS, enables "evasive action without recognizing obstacle"

**Key Insight:**
> Tesla abandoned 2D segmentation masks due to **depth ambiguity**. EnhancedOpenPilot has an advantage: stereo depth provides absolute 3D positioning, enabling robust 2D→3D projection.

### 2.3 Academic Research (2024-2025)

**State-of-the-Art Performance:**
- **Cityscapes (urban):** PP-LiteSeg achieves 72-77.5% mIoU @ 100-273 FPS
- **Unstructured roads (ORFD):** Recent models achieve 93.89% mIoU @ 62.49 FPS
- **Real-time embedded:** PP-LiteSeg optimized for mobile/edge devices (our use case)

**Safety-Critical Applications:**
- **Lane departure warning:** Semantic segmentation improves robustness vs. lane line detection alone
- **Collision avoidance:** Pixel-precise obstacle masks enable tighter path planning tolerances
- **Emergency braking:** Drivable area detection reduces false positives (e.g., roadside poles not in path)

**Consensus:**
> Segmentation **complements** but does not **replace** traditional lane detection. Best results from **sensor fusion** with confidence-weighted blending.

---

## 3. EnhancedOpenPilot Control Architecture

### 3.1 Process Tree (Hierarchical Pipeline)

```
┌──────────────────────────────────────────────────────────────┐
│ PERCEPTION (20 Hz)                                           │
├──────────────────────────────────────────────────────────────┤
│ modeld       → modelV2 (lane lines, road edges, path pred)   │
│ stereod      → stereoObjects (vehicles, hazards)             │
│              → stereoGround (road surface, boundaries)       │
│ leftd/rightd → side camera objects                           │
│ trackd       → trackedObjects (fused multi-camera tracking)  │
└────────┬─────────────────────────────────────────────────────┘
         ↓
┌──────────────────────────────────────────────────────────────┐
│ PLANNING (20 Hz)                                             │
├──────────────────────────────────────────────────────────────┤
│ pathd        → enhancedTrajectory (lateral offset, corridor) │
│              → Uses: modelV2.roadEdges + stereoObjects       │
│ plannerd     → longitudinalPlan (speed, accel, stop)         │
│              → Uses: radar lead + modelV2.path + VTSC/MTSC   │
└────────┬─────────────────────────────────────────────────────┘
         ↓
┌──────────────────────────────────────────────────────────────┐
│ CONTROL (100 Hz)                                             │
├──────────────────────────────────────────────────────────────┤
│ controlsd    → Lateral: desiredCurvature → steering angle    │
│              → Longitudinal: aTarget → accel/brake           │
│              → Safety clipping (jerk, accel, road bounds)    │
└────────┬─────────────────────────────────────────────────────┘
         ↓
┌──────────────────────────────────────────────────────────────┐
│ ACTUATION                                                    │
│ CAN messages → Vehicle (steering, throttle, brake)          │
└──────────────────────────────────────────────────────────────┘
```

### 3.2 Current Road Geometry Flow

**Source:** `modelV2` message from `modeld` (vision transformer model)

```capnp
struct ModelDataV2 {
  laneLines @8 :List(XYZTData);        # 4 lines: [left-left, left, right, right-right]
  laneLineProbs @9 :List(Float32);     # Confidence per lane line
  roadEdges @10 :List(XYZTData);       # [left edge, right edge] trajectories
  position @4 :XYZTData;               # Predicted ego path (x, y over time)
  action @26: Action;                  # desiredCurvature, desiredAcceleration
}

struct XYZTData {
  x @0 :List(Float32);  # Longitudinal positions [0, 0.5, 1.0, ..., 100m]
  y @1 :List(Float32);  # Lateral positions relative to camera
  z @2 :List(Float32);  # Height (usually 0 for road features)
  t @3 :List(Float32);  # Time horizon [0, 0.1, 0.2, ..., 10s]
}
```

**Consumer:** `pathd.py` (lines 702-753)

```python
def _extract_road_geometry(model_v2):
  """Extract hard constraints from vision model."""
  left_edge = model_v2.roadEdges[0].y   # Left boundary trajectory
  right_edge = model_v2.roadEdges[1].y  # Right boundary trajectory

  # Safety margin: stay 0.5m away from edges
  max_offset_left = min(left_edge) - ROAD_SAFETY_MARGIN   # e.g., 3.0m - 0.5m = 2.5m
  max_offset_right = max(right_edge) + ROAD_SAFETY_MARGIN # e.g., -3.0m + 0.5m = -2.5m

  return (max_offset_left, max_offset_right)
```

**Usage in Control:** `controlsd.py` (line 320)

```python
# Apply enhanced trajectory from pathd (includes road boundary clipping)
enhanced_traj = self.sm['enhancedTrajectory']
if enhanced_traj.lateralAdjustment:
  # Already clipped to road boundaries by pathd
  adjusted_curvature = compute_curvature(enhanced_traj.y)
```

### 3.3 Safety Constraints (ISO 26262 Compliance)

**Lateral Safety:**
- Max jerk: 5.0 m/s³ (EU comfort guidelines)
- Max lateral accel: 3.0 m/s² (no roll compensation assumed)
- Road edge margin: 0.5m (hard limit, pathd.py:720)

**Longitudinal Safety:**
- Variable max accel by speed: 1.6 m/s² @ 0 km/h → 0.6 m/s² @ 40 km/h
- Turn-limiting: Reduce accel during high curvature steering
- TTC-based emergency braking: Direct override in controlsd (bypasses planning)

**Graceful Degradation:**
- If `modelV2` unavailable → disable lateral control, audible warning
- If `stereoObjects` unavailable → widen safety margins, reduce max speed
- If radar lead lost → fall back to vision-only ACC

---

## 4. Integration Design Options

### 4.1 Option 1: Augment modelV2 (Minimal Changes)

**Concept:** Replace or augment `modelV2.roadEdges` with segmentation-derived boundaries.

**Implementation:**
```capnp
struct ModelDataV2 {
  # Existing fields...
  roadEdges @10 :List(XYZTData);              # HYBRID: fusion of vision + segmentation
  roadEdgeSource @30 :RoadEdgeSource;         # NEW: enum {vision, segmentation, hybrid}
  drivableAreaMask @31 :Data;                 # NEW: binary mask (H×W, 1=drivable)
  segmentationConfidence @32 :Float32;        # NEW: overall quality score
}

enum RoadEdgeSource {
  vision @0;          # Pure vision model predictions
  segmentation @1;    # Pure PP-LiteSeg boundaries
  hybrid @2;          # Confidence-weighted fusion
}
```

**Processing in modeld:**
```python
def _fuse_road_edges(vision_edges, seg_edges, seg_confidence):
  """Fuse vision model and segmentation boundaries."""
  if seg_confidence > 0.8:
    # High confidence segmentation: 80% seg, 20% vision
    return 0.8 * seg_edges + 0.2 * vision_edges
  elif seg_confidence > 0.5:
    # Medium confidence: 50/50 blend
    return 0.5 * seg_edges + 0.5 * vision_edges
  else:
    # Low confidence: fall back to vision only
    return vision_edges
```

**Pros:**
- ✅ **Zero changes to control code** (pathd/controlsd unaware of source)
- ✅ Graceful fallback if segmentation fails
- ✅ Improves lane keeping in degraded marking conditions
- ✅ Drop-in replacement (can A/B test easily)

**Cons:**
- ❌ Mixes concerns (modeld becomes fusion point, not pure vision output)
- ❌ Loses separate confidence metrics for vision vs. segmentation
- ❌ Cannot differentiate between road types (paved road vs. sidewalk)

**Use Case:** Quick validation of segmentation benefit with minimal risk.

---

### 4.2 Option 2: Extend enhancedTrajectory (Production-Ready)

**Concept:** Publish segmentation-derived drivable corridor in `enhancedTrajectory` message.

**Implementation:**
```capnp
struct EnhancedTrajectory {
  # Existing fields (t, x, y, v, lateralAdjustment, speedAdjustment...)

  # NEW: Segmentation-derived corridor boundaries
  leftBoundary @20 :List(Float32);      # Left corridor edge (m, lateral offset per x point)
  rightBoundary @21 :List(Float32);     # Right corridor edge (m, lateral offset per x point)
  boundarySource @22 :BoundarySource;   # vision | segmentation | stereo | hybrid
  corridorConfidence @23 :Float32;      # Quality score [0.0, 1.0]
}

enum BoundarySource {
  vision @0;          # modelV2.roadEdges
  segmentation @1;    # PP-LiteSeg boundaries
  stereoDepth @2;     # Stereo-derived ground boundaries
  hybrid @3;          # Multi-source fusion
}
```

**Processing in pathd:**
```python
def _compute_enhanced_trajectory(model_v2, stereo_ground, seg_mask):
  """Fuse vision, stereo depth, and segmentation for trajectory planning."""

  # 1. Extract boundaries from all sources
  vision_bounds = _extract_vision_boundaries(model_v2)
  seg_bounds = _extract_segmentation_boundaries(seg_mask, stereo_ground.depth)
  stereo_bounds = stereo_ground.leftBoundary, stereo_ground.rightBoundary

  # 2. Confidence-weighted fusion
  weights = _compute_fusion_weights(
    vision_conf=model_v2.action.confidence,
    seg_conf=stereo_ground.hasSegmentation and _compute_seg_confidence(seg_mask),
    stereo_conf=stereo_ground.hasStereoDepth and 0.9
  )

  left_boundary = (
    weights['vision'] * vision_bounds[0] +
    weights['seg'] * seg_bounds[0] +
    weights['stereo'] * stereo_bounds[0]
  )
  right_boundary = (...)  # Similar for right

  # 3. Compute trajectory within corridor
  trajectory = _plan_trajectory(
    base_path=model_v2.position,
    obstacles=stereo_objects,
    corridor=(left_boundary, right_boundary)
  )

  return EnhancedTrajectory(
    ...,
    leftBoundary=left_boundary,
    rightBoundary=right_boundary,
    boundarySource=BoundarySource.hybrid,
    corridorConfidence=min(weights.values())
  )
```

**Consumer in controlsd:**
```python
def _apply_enhanced_trajectory(self):
  """Apply trajectory with corridor-aware safety checks."""
  enhanced = self.sm['enhancedTrajectory']

  # 1. Compute curvature from planned trajectory
  base_curvature = compute_curvature(enhanced.y)

  # 2. Safety check: ensure future positions stay in corridor
  if enhanced.corridorConfidence > 0.5:
    for i, (x, y) in enumerate(zip(enhanced.x, enhanced.y)):
      left_limit = enhanced.leftBoundary[i]
      right_limit = enhanced.rightBoundary[i]

      # Clip trajectory to stay within corridor
      if y > left_limit - CORRIDOR_MARGIN:
        # Adjust curvature to steer back into corridor
        base_curvature = _reduce_curvature(base_curvature, safety_factor=1.5)
      elif y < right_limit + CORRIDOR_MARGIN:
        base_curvature = _reduce_curvature(base_curvature, safety_factor=1.5)

  return clip_curvature(base_curvature, ...)
```

**Pros:**
- ✅ **Clean separation of concerns** (pathd owns fusion, controlsd owns safety)
- ✅ Multi-source fusion (vision + segmentation + stereo)
- ✅ Explicit confidence tracking per boundary source
- ✅ Enables advanced use cases (sidewalk navigation, dirt roads)
- ✅ Backward compatible (controlsd can ignore boundaries if missing)

**Cons:**
- ❌ Requires changes to both pathd and controlsd
- ❌ More complex testing (fusion logic validation required)
- ❌ Higher computational cost in pathd (3 boundary sources to fuse)

**Use Case:** Production deployment with robust multi-sensor fusion.

---

### 4.3 Option 3: New groundSegmentation Message (Future-Proof)

**Concept:** Dedicated message for rich semantic segmentation data, consumed by multiple planning layers.

**Implementation:**
```capnp
struct GroundSegmentation @0xXXXXXXXXXXXXXXXX {
  timestamp @0 :UInt64;

  # Segmentation masks (H×W binary masks, RLE-compressed)
  roadMask @1 :Data;                  # 1=paved road, 0=non-road
  laneMask @2 :Data;                  # 1=lane marking, 0=other
  sidewalkMask @3 :Data;              # 1=sidewalk, 0=other
  crosswalkMask @4 :Data;             # 1=crosswalk, 0=other (future)

  # 3D-projected boundaries in vehicle frame (XYZTData format)
  leftRoadEdge @5 :XYZTData;          # Projected from roadMask + stereo depth
  rightRoadEdge @6 :XYZTData;         # Projected from roadMask + stereo depth
  laneWidth @7 :Float32;              # Detected lane width (m)

  # Confidence metrics
  overallConfidence @8 :Float32;      # Global segmentation quality
  roadEdgeConfidence @9 :Float32;     # Boundary detection confidence

  # Metadata
  inputResolution @10 :ImageSize;     # Original seg mask size (512×512)
  hasStereoDepth @11 :Bool;           # Depth data available for projection
  model @12 :Text;                    # "pp_liteseg_rk3588.rknn"
}
```

**Processing in stereod:**
```python
def _publish_ground_segmentation(seg_mask, depth_map, camera_matrix):
  """Publish rich segmentation data for multi-consumer use."""

  # 1. Extract semantic masks
  road_mask = (seg_mask == ROAD_ID) | (seg_mask == SIDEWALK_ID)  # Classes 0, 1
  lane_mask = _extract_lane_markings(seg_mask)                   # Custom heuristic
  sidewalk_mask = (seg_mask == SIDEWALK_ID)

  # 2. Project boundaries to 3D vehicle frame
  left_edge_3d = _project_boundary(road_mask, depth_map, camera_matrix, side='left')
  right_edge_3d = _project_boundary(road_mask, depth_map, camera_matrix, side='right')

  # 3. Compute confidence (based on edge sharpness + depth validity)
  road_conf = _compute_road_confidence(seg_mask, depth_map)
  edge_conf = _compute_edge_confidence(left_edge_3d, right_edge_3d)

  # 4. Publish message
  msg = messaging.new_message('groundSegmentation')
  msg.groundSegmentation = {
    'roadMask': _compress_rle(road_mask),
    'laneMask': _compress_rle(lane_mask),
    'sidewalkMask': _compress_rle(sidewalk_mask),
    'leftRoadEdge': left_edge_3d,
    'rightRoadEdge': right_edge_3d,
    'laneWidth': _estimate_lane_width(lane_mask, depth_map),
    'overallConfidence': road_conf,
    'roadEdgeConfidence': edge_conf,
    'hasStereoDepth': True,
    'model': 'pp_liteseg_rk3588.rknn'
  }
  pm.send('groundSegmentation', msg)
```

**Consumer in pathd:**
```python
def run(self):
  while True:
    sm.update()

    # Multi-source input
    model_v2 = sm['modelV2']
    ground_seg = sm['groundSegmentation']  # NEW
    stereo_obj = sm['stereoObjects']

    # Fusion logic
    if ground_seg and ground_seg.roadEdgeConfidence > 0.7:
      # Use segmentation boundaries
      corridor = (ground_seg.leftRoadEdge, ground_seg.rightRoadEdge)
    else:
      # Fall back to vision model
      corridor = (model_v2.roadEdges[0], model_v2.roadEdges[1])

    # Plan trajectory within corridor
    trajectory = _plan_trajectory(model_v2.position, stereo_obj, corridor)
    self._publish_enhanced_trajectory(trajectory, corridor)
```

**Consumer in groundd (pothole detection):**
```python
# Use sidewalk mask to improve pothole detection near curbs
if ground_seg.sidewalkMask:
  # Filter false positives: potholes unlikely on sidewalks
  pothole_candidates = [p for p in candidates if not _on_sidewalk(p, ground_seg.sidewalkMask)]
```

**Consumer in UI (driver visualization):**
```python
# Overlay drivable area on camera feed
overlay = cv2.addWeighted(
  camera_frame,
  0.7,
  _colorize_mask(ground_seg.roadMask, color=GREEN),
  0.3
)
```

**Pros:**
- ✅ **Maximum flexibility** (multiple consumers, rich semantic data)
- ✅ Clean architecture (single source of truth for segmentation)
- ✅ Future-proof (supports crosswalks, construction zones, etc.)
- ✅ Enables advanced features (sidewalk navigation, pothole context)
- ✅ UI visualization without reprocessing

**Cons:**
- ❌ Highest implementation cost (new message schema, multiple consumers)
- ❌ Bandwidth overhead (masks + boundaries, even if RLE-compressed)
- ❌ Requires updates to all consumers (pathd, groundd, UI)

**Use Case:** Long-term scalability, research platform, multi-feature roadmap.

---

## 5. Recommended Architecture

### 5.1 Decision Matrix

| Criteria | Option 1 (Augment modelV2) | Option 2 (Extend enhancedTrajectory) | Option 3 (New Message) |
|----------|----------------------------|--------------------------------------|------------------------|
| **Implementation Effort** | Low (1-2 days) | Medium (1 week) | High (2-3 weeks) |
| **Code Churn** | Minimal (modeld only) | Moderate (pathd + controlsd) | High (stereod + pathd + groundd + UI) |
| **Robustness** | Medium (single fusion point) | High (multi-source fusion) | High (single source of truth) |
| **Future Scalability** | Low (limited to road edges) | Medium (supports corridor planning) | High (supports arbitrary semantics) |
| **Performance Overhead** | Low | Medium (fusion in pathd) | Medium (RLE compression) |
| **Testing Complexity** | Low (A/B test vision vs. hybrid) | Medium (fusion validation) | High (multi-consumer integration) |
| **Graceful Degradation** | Excellent (automatic fallback) | Good (requires explicit logic) | Good (requires explicit logic) |

### 5.2 Phased Rollout Plan

**Phase 1: Validation (Option 1) - 1-2 weeks**
- **Goal:** Prove segmentation provides value vs. vision-only
- **Deliverables:**
  - Hybrid fusion in `modeld` (vision + segmentation roadEdges)
  - A/B testing infrastructure (enable/disable via params)
  - Metrics: lane keeping error, road departure rate, false positive edges
- **Success Criteria:**
  - 10% improvement in lane keeping accuracy (degraded marking scenarios)
  - No increase in false positive rate
  - Graceful degradation validated (model failure → vision fallback)

**Phase 2: Production Integration (Option 2) - 3-4 weeks**
- **Goal:** Multi-source fusion for robust corridor planning
- **Deliverables:**
  - Extend `enhancedTrajectory` with segmentation-derived corridor
  - Update `pathd` fusion logic (vision + stereo + segmentation)
  - Update `controlsd` corridor-aware safety checks
  - Route replay validation (100+ hours diverse conditions)
- **Success Criteria:**
  - 15% improvement in lane keeping accuracy (all scenarios)
  - 20% reduction in false positive road departures
  - No safety regressions (ISO 26262 validation suite)

**Phase 3: Advanced Features (Option 3) - 2-3 months**
- **Goal:** Enable next-generation features (sidewalk nav, pothole context, UI overlay)
- **Deliverables:**
  - New `groundSegmentation` message schema
  - Update `stereod` to publish rich semantic data
  - Integrate in `pathd`, `groundd`, `ui`
  - Add crosswalk detection, construction zone handling
- **Success Criteria:**
  - Support for 5+ semantic classes (road, sidewalk, crosswalk, etc.)
  - UI overlay with <5ms latency
  - Pothole detection false positive rate reduced by 30%

---

## 6. Implementation Roadmap

### 6.1 Phase 1: Validation (Weeks 1-2)

**Week 1: Infrastructure**

**Task 1.1:** Add segmentation boundary extraction to `stereod`
```python
# File: selfdrive/stereod/stereod.py
def _extract_road_boundaries(seg_mask, depth_map, camera_matrix):
  """Extract left/right road edges from segmentation mask."""
  road_mask = (seg_mask == ROAD_ID)

  # Find boundary pixels (road → non-road transition)
  edges = cv2.Canny(road_mask.astype(np.uint8) * 255, 100, 200)
  contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

  # Separate left/right based on image midpoint
  left_contour = [pt for pt in contours if pt[0][0] < W/2]
  right_contour = [pt for pt in contours if pt[0][0] >= W/2]

  # Project to 3D using stereo depth
  left_edge_3d = _project_contour_to_3d(left_contour, depth_map, camera_matrix)
  right_edge_3d = _project_contour_to_3d(right_contour, depth_map, camera_matrix)

  # Fit polynomial curves (match modelV2.XYZTData format)
  left_trajectory = _fit_trajectory_polynomial(left_edge_3d, deg=3)
  right_trajectory = _fit_trajectory_polynomial(right_edge_3d, deg=3)

  return left_trajectory, right_trajectory
```

**Task 1.2:** Extend `stereoGround` message schema
```capnp
# File: cereal/log.capnp (line 845)
struct StereoGround {
  # Existing fields...

  # NEW: Segmentation-derived road boundaries
  segLeftBoundary @11 :List(Float32);   # Pure segmentation left edge
  segRightBoundary @12 :List(Float32);  # Pure segmentation right edge
  segBoundaryConfidence @13 :Float32;   # Edge detection quality
}
```

**Task 1.3:** Publish segmentation boundaries in `stereod`
```python
# File: selfdrive/stereod/stereod.py (in main loop)
if self._last_seg_mask is not None:
  left_traj, right_traj = _extract_road_boundaries(
    self._last_seg_mask,
    depth_map,
    self.camera_matrix
  )

  msg.stereoGround.segLeftBoundary = left_traj.y.tolist()
  msg.stereoGround.segRightBoundary = right_traj.y.tolist()
  msg.stereoGround.segBoundaryConfidence = _compute_boundary_confidence(left_traj, right_traj)
```

**Week 2: Fusion & Testing**

**Task 2.1:** Implement hybrid fusion in `modeld`
```python
# File: selfdrive/modeld/modeld.py
def _fuse_road_edges(vision_edges, stereo_ground, sm):
  """Fuse vision model and segmentation road edges."""
  seg_conf = stereo_ground.segBoundaryConfidence if stereo_ground.hasSegmentation else 0.0

  # Confidence-based weighting (sigmoid blend)
  seg_weight = 1.0 / (1.0 + np.exp(-10 * (seg_conf - 0.7)))  # Steep transition at 0.7
  vision_weight = 1.0 - seg_weight

  fused_left = (
    vision_weight * vision_edges[0].y +
    seg_weight * stereo_ground.segLeftBoundary
  )
  fused_right = (
    vision_weight * vision_edges[1].y +
    seg_weight * stereo_ground.segRightBoundary
  )

  return fused_left, fused_right
```

**Task 2.2:** Add A/B testing params
```python
# Enable hybrid fusion (default: False for safety)
USE_SEGMENTATION_EDGES = Params().get_bool("UseSegmentationEdges")

if USE_SEGMENTATION_EDGES and stereo_ground.hasSegmentation:
  road_edges = _fuse_road_edges(vision_edges, stereo_ground, sm)
else:
  road_edges = vision_edges  # Vision-only fallback
```

**Task 2.3:** Route replay validation
```bash
# Compare vision-only vs. hybrid fusion on 100 hours of routes
tools/replay/compare.py \
  --routes ~/comma_routes/diverse_conditions.txt \
  --params "UseSegmentationEdges=0" \
  --params "UseSegmentationEdges=1" \
  --metrics lane_keeping_error,road_departure_rate,edge_detection_fps

# Expected results:
# - Lane keeping error: -10% (improvement)
# - Road departure rate: 0% (no change, safety validation)
# - Edge detection FPS: ~15 Hz (segmentation inference rate)
```

---

### 6.2 Phase 2: Production Integration (Weeks 3-6)

**Week 3: Schema & Message Updates**

**Task 3.1:** Extend `enhancedTrajectory` schema
```capnp
# File: cereal/log.capnp
struct EnhancedTrajectory {
  # Existing fields (t, x, y, v, lateralAdjustment, speedAdjustment)...

  # NEW: Multi-source corridor boundaries
  leftBoundary @20 :List(Float32);
  rightBoundary @21 :List(Float32);
  boundarySource @22 :BoundarySource;
  corridorConfidence @23 :Float32;
}

enum BoundarySource {
  vision @0;
  segmentation @1;
  stereoDepth @2;
  hybrid @3;
}
```

**Task 3.2:** Rebuild cereal bindings
```bash
scons -u -j$(nproc)  # Regenerate Python bindings
```

**Week 4: Pathd Fusion Logic**

**Task 4.1:** Multi-source boundary fusion in `pathd`
```python
# File: selfdrive/pathd/pathd.py
def _compute_corridor_boundaries(sm):
  """Fuse vision, stereo depth, and segmentation boundaries."""
  model_v2 = sm['modelV2']
  stereo_ground = sm['stereoGround']

  # Extract boundaries from all sources
  vision_left = model_v2.roadEdges[0].y if model_v2.roadEdges else None
  vision_right = model_v2.roadEdges[1].y if model_v2.roadEdges else None

  seg_left = stereo_ground.segLeftBoundary if stereo_ground.hasSegmentation else None
  seg_right = stereo_ground.segRightBoundary if stereo_ground.hasSegmentation else None

  stereo_left = stereo_ground.leftBoundary if stereo_ground.hasStereoDepth else None
  stereo_right = stereo_ground.rightBoundary if stereo_ground.hasStereoDepth else None

  # Compute fusion weights based on confidence
  weights = {
    'vision': 0.4 if vision_left else 0.0,
    'seg': stereo_ground.segBoundaryConfidence if seg_left else 0.0,
    'stereo': 0.9 if stereo_left else 0.0  # Stereo depth most reliable
  }
  weights = {k: v / sum(weights.values()) for k, v in weights.items()}  # Normalize

  # Fused boundaries (weighted average)
  left_boundary = (
    weights['vision'] * (vision_left or 0) +
    weights['seg'] * (seg_left or 0) +
    weights['stereo'] * (stereo_left or 0)
  )
  right_boundary = (...)  # Similar

  # Determine source label
  if weights['stereo'] > 0.6:
    source = BoundarySource.stereoDepth
  elif weights['seg'] > 0.3:
    source = BoundarySource.hybrid
  else:
    source = BoundarySource.vision

  return left_boundary, right_boundary, source, min(weights.values())
```

**Task 4.2:** Publish enhanced corridor in trajectory
```python
# File: selfdrive/pathd/pathd.py (in main loop)
left_boundary, right_boundary, source, confidence = _compute_corridor_boundaries(sm)

msg.enhancedTrajectory.leftBoundary = left_boundary.tolist()
msg.enhancedTrajectory.rightBoundary = right_boundary.tolist()
msg.enhancedTrajectory.boundarySource = source
msg.enhancedTrajectory.corridorConfidence = confidence
```

**Week 5: Controlsd Safety Checks**

**Task 5.1:** Corridor-aware trajectory validation
```python
# File: selfdrive/controls/controlsd.py
CORRIDOR_MARGIN = 0.3  # Stay 0.3m away from corridor edges (safety buffer)

def _validate_trajectory_in_corridor(self, enhanced_traj):
  """Ensure planned trajectory stays within drivable corridor."""
  if enhanced_traj.corridorConfidence < 0.5:
    return True  # Low confidence → skip corridor checks

  for i, (x, y) in enumerate(zip(enhanced_traj.x, enhanced_traj.y)):
    left_limit = enhanced_traj.leftBoundary[i] if i < len(enhanced_traj.leftBoundary) else 10.0
    right_limit = enhanced_traj.rightBoundary[i] if i < len(enhanced_traj.rightBoundary) else -10.0

    # Check if trajectory point is inside corridor
    if y > left_limit - CORRIDOR_MARGIN:
      cloudlog.warning(f"Trajectory outside left corridor at x={x:.1f}m: y={y:.2f} > {left_limit:.2f}")
      return False
    if y < right_limit + CORRIDOR_MARGIN:
      cloudlog.warning(f"Trajectory outside right corridor at x={x:.1f}m: y={y:.2f} < {right_limit:.2f}")
      return False

  return True
```

**Task 5.2:** Integrate validation in control loop
```python
# File: selfdrive/controls/controlsd.py (in update method)
enhanced_traj = self.sm['enhancedTrajectory']

if not self._validate_trajectory_in_corridor(enhanced_traj):
  # Safety fallback: reduce lateral offset, limit curvature
  cloudlog.error("Trajectory violates corridor constraints, applying safety limits")
  enhanced_traj.lateralAdjustment = [0.0] * len(enhanced_traj.lateralAdjustment)
  enhanced_traj.y = self.sm['modelV2'].position.y  # Use pure vision path
```

**Week 6: Testing & Validation**

**Task 6.1:** Route replay validation (100+ hours)
```bash
# Test scenarios:
# 1. Normal conditions (well-marked highways)
# 2. Degraded markings (faded lane lines, dirt roads)
# 3. Night driving (reduced visibility)
# 4. Construction zones (cones, barriers)
# 5. Edge cases (sharp curves, merges, exits)

tools/replay/batch_replay.py \
  --routes ~/routes/validation_set.txt \
  --params "UseSegmentationEdges=1" \
  --output ~/results/phase2_validation/
```

**Task 6.2:** Safety validation (ISO 26262)
```bash
# Run automated safety test suite
pytest selfdrive/test/safety/ -v --log-cli-level=INFO

# Expected passing tests:
# - test_lane_departure_warning (no false negatives)
# - test_road_departure_prevention (corridor constraints respected)
# - test_graceful_degradation (segmentation failure → vision fallback)
# - test_emergency_braking (no corridor-related delays)
```

**Task 6.3:** Performance benchmarking
```python
# Log latency at each pipeline stage
# Expected latencies (95th percentile):
# - PP-LiteSeg inference: <20ms
# - Boundary extraction: <5ms
# - Pathd fusion: <10ms
# - Controlsd validation: <2ms
# - Total added latency: <40ms (acceptable for 100Hz control loop)
```

---

### 6.3 Phase 3: Advanced Features (Months 2-3)

**Month 2: New Message Schema**

**Task 7.1:** Define `groundSegmentation` schema
```capnp
# File: cereal/log.capnp
struct GroundSegmentation @0x9a8b7c6d5e4f3a2b {
  timestamp @0 :UInt64;

  # Compressed semantic masks (RLE encoding)
  roadMask @1 :Data;                  # H×W binary (1=road)
  laneMask @2 :Data;                  # H×W binary (1=lane marking)
  sidewalkMask @3 :Data;              # H×W binary (1=sidewalk)
  crosswalkMask @4 :Data;             # H×W binary (1=crosswalk, future)

  # 3D-projected boundaries (vehicle frame, XYZTData format)
  leftRoadEdge @5 :XYZTData;
  rightRoadEdge @6 :XYZTData;
  laneWidth @7 :Float32;

  # Confidence metrics
  overallConfidence @8 :Float32;      # Global segmentation quality
  roadEdgeConfidence @9 :Float32;     # Boundary detection confidence

  # Metadata
  inputResolution @10 :ImageSize;
  hasStereoDepth @11 :Bool;
  model @12 :Text;                    # "pp_liteseg_rk3588.rknn"
}

struct ImageSize {
  width @0 :UInt16;
  height @1 :UInt16;
}
```

**Task 7.2:** Implement RLE compression
```python
# File: common/mask_utils.py
def rle_encode(mask):
  """Run-length encoding for binary masks (memory-efficient)."""
  # Example: [1,1,1,0,0,1,1] → "3 2 2" (3 ones, 2 zeros, 2 ones)
  pixels = mask.flatten()
  runs = np.where(pixels[1:] != pixels[:-1])[0] + 1
  runs = np.insert(runs, 0, 0)
  runs = np.append(runs, len(pixels))
  lengths = np.diff(runs)
  values = pixels[runs[:-1]]
  return {'lengths': lengths.tolist(), 'values': values.tolist()}

def rle_decode(rle_data, shape):
  """Decode RLE to binary mask."""
  lengths = rle_data['lengths']
  values = rle_data['values']
  pixels = np.repeat(values, lengths)
  return pixels.reshape(shape)
```

**Task 7.3:** Update `stereod` to publish rich segmentation
```python
# File: selfdrive/stereod/stereod.py
def _publish_ground_segmentation(self, seg_mask, depth_map):
  """Publish comprehensive segmentation data."""
  road_mask = (seg_mask == ROAD_ID)
  lane_mask = self._extract_lane_markings(seg_mask)  # Custom heuristic
  sidewalk_mask = (seg_mask == SIDEWALK_ID)

  # Project boundaries
  left_edge, right_edge = _extract_road_boundaries(road_mask, depth_map, self.camera_matrix)

  # Compute confidences
  overall_conf = self._compute_segmentation_confidence(seg_mask)
  edge_conf = self._compute_edge_confidence(left_edge, right_edge, depth_map)

  msg = messaging.new_message('groundSegmentation')
  msg.groundSegmentation = {
    'roadMask': rle_encode(road_mask),
    'laneMask': rle_encode(lane_mask),
    'sidewalkMask': rle_encode(sidewalk_mask),
    'leftRoadEdge': left_edge,
    'rightRoadEdge': right_edge,
    'laneWidth': self._estimate_lane_width(lane_mask, depth_map),
    'overallConfidence': overall_conf,
    'roadEdgeConfidence': edge_conf,
    'inputResolution': {'width': 512, 'height': 512},
    'hasStereoDepth': self.has_stereo_depth,
    'model': 'pp_liteseg_rk3588.rknn'
  }
  self.pm.send('groundSegmentation', msg)
```

**Month 3: Multi-Consumer Integration**

**Task 8.1:** Update `pathd` to consume `groundSegmentation`
```python
# File: selfdrive/pathd/pathd.py
def run(self):
  sm = messaging.SubMaster(['modelV2', 'groundSegmentation', 'stereoObjects'])

  while True:
    sm.update()

    # Use groundSegmentation if available, fall back to modelV2
    if sm.updated['groundSegmentation'] and sm['groundSegmentation'].roadEdgeConfidence > 0.7:
      corridor = (
        sm['groundSegmentation'].leftRoadEdge,
        sm['groundSegmentation'].rightRoadEdge
      )
    else:
      corridor = (
        sm['modelV2'].roadEdges[0],
        sm['modelV2'].roadEdges[1]
      )

    trajectory = self._plan_trajectory(sm['modelV2'].position, sm['stereoObjects'], corridor)
    self._publish(trajectory, corridor)
```

**Task 8.2:** Update `groundd` for pothole context
```python
# File: selfdrive/groundd/controller.py
def _filter_pothole_candidates(self, candidates, sm):
  """Filter false positives using sidewalk segmentation."""
  ground_seg = sm['groundSegmentation']

  if not ground_seg or not ground_seg.sidewalkMask:
    return candidates  # No filtering if segmentation unavailable

  sidewalk_mask = rle_decode(ground_seg.sidewalkMask, (H, W))

  filtered = []
  for pothole in candidates:
    u, v = self._project_to_image(pothole.x, pothole.y, pothole.z)

    # Skip if pothole is on sidewalk (likely false positive)
    if sidewalk_mask[v, u]:
      cloudlog.debug(f"Filtered pothole at ({pothole.x:.1f}, {pothole.y:.1f}) - on sidewalk")
      continue

    filtered.append(pothole)

  return filtered
```

**Task 8.3:** Add UI overlay visualization
```python
# File: selfdrive/ui/ui.py
def _draw_segmentation_overlay(self, frame, sm):
  """Overlay drivable area on camera feed."""
  ground_seg = sm['groundSegmentation']

  if not ground_seg or not ground_seg.roadMask:
    return frame  # No overlay if segmentation unavailable

  road_mask = rle_decode(ground_seg.roadMask, (H, W))

  # Colorize: green for drivable, red for non-drivable
  overlay = np.zeros((H, W, 3), dtype=np.uint8)
  overlay[road_mask == 1] = [0, 255, 0]  # Green

  # Alpha blend with camera frame
  blended = cv2.addWeighted(frame, 0.7, overlay, 0.3, 0)

  return blended
```

---

## 7. Safety & Validation Requirements

### 7.1 Functional Safety (ISO 26262)

**ASIL Rating:** ASIL-B (lane keeping assistance)
- Road segmentation failures must not cause unsafe vehicle behavior
- Graceful degradation required (fall back to vision-only mode)
- Diagnostic coverage: detect and report segmentation failures within 100ms

**Safety Mechanisms:**

**1. Plausibility Checks:**
```python
def _validate_segmentation_plausibility(seg_bounds, vision_bounds):
  """Cross-check segmentation vs. vision boundaries."""

  # Check 1: Boundaries should be within 2m of each other
  max_deviation = 2.0  # meters
  left_diff = abs(seg_bounds[0] - vision_bounds[0])
  right_diff = abs(seg_bounds[1] - vision_bounds[1])

  if left_diff > max_deviation or right_diff > max_deviation:
    cloudlog.error(f"Segmentation/vision mismatch: left_diff={left_diff:.2f}, right_diff={right_diff:.2f}")
    return False

  # Check 2: Lane width should be reasonable (2.5m - 4.5m)
  lane_width = seg_bounds[0] - seg_bounds[1]
  if not (2.5 < lane_width < 4.5):
    cloudlog.error(f"Implausible lane width: {lane_width:.2f}m")
    return False

  return True
```

**2. Confidence Monitoring:**
```python
# Track rolling window of segmentation confidence
SEG_CONFIDENCE_WINDOW = 100  # frames
seg_confidence_history = deque(maxlen=SEG_CONFIDENCE_WINDOW)

if seg_confidence < 0.5:
  cloudlog.warning("Low segmentation confidence, falling back to vision")
  use_vision_only = True

# Alert if confidence degraded over time
if np.mean(seg_confidence_history) < 0.6:
  cloudlog.error("Persistent low segmentation quality, disabling feature")
  Params().put_bool("UseSegmentationEdges", False)
```

**3. Watchdog Timer:**
```python
# Detect stuck/frozen segmentation inference
SEGMENTATION_TIMEOUT = 0.1  # 100ms max latency

if (time.monotonic() - last_seg_update) > SEGMENTATION_TIMEOUT:
  cloudlog.error("Segmentation inference timeout, disabling")
  use_vision_only = True
```

### 7.2 Validation Test Plan

**Test Categories:**

**1. Functional Tests (Unit):**
```python
# File: selfdrive/stereod/test/test_segmentation_boundaries.py
def test_boundary_extraction_basic():
  """Test basic road boundary extraction from segmentation mask."""
  # Create synthetic mask: road in center, non-road on edges
  mask = np.zeros((512, 512), dtype=np.uint8)
  mask[:, 100:400] = ROAD_ID  # Road in center 300 pixels

  depth = np.ones((512, 512), dtype=np.float32) * 10.0  # 10m depth

  left_edge, right_edge = _extract_road_boundaries(mask, depth, CAMERA_MATRIX)

  # Expected: left edge ~1.5m left, right edge ~1.5m right (3m lane)
  assert 1.0 < left_edge.y[0] < 2.0
  assert -2.0 < right_edge.y[0] < -1.0

def test_boundary_fusion_confidence_weighting():
  """Test multi-source fusion with varying confidence."""
  vision_left = 2.0  # meters
  seg_left = 2.5

  # High segmentation confidence → mostly seg
  fused = _fuse_boundaries(vision_left, seg_left, seg_conf=0.9)
  assert 2.3 < fused < 2.5

  # Low segmentation confidence → mostly vision
  fused = _fuse_boundaries(vision_left, seg_left, seg_conf=0.3)
  assert 2.0 < fused < 2.2
```

**2. Integration Tests (Route Replay):**
```bash
# Test diverse scenarios
scenarios=(
  "highway_good_markings"      # Baseline performance
  "urban_faded_lines"           # Segmentation should help
  "dirt_road_no_markings"       # Segmentation should handle
  "night_low_visibility"        # Confidence should degrade gracefully
  "construction_cones_barriers" # Edge detection robustness
  "sharp_curves"                # Boundary tracking accuracy
  "highway_merge"               # Dynamic boundary changes
)

for scenario in "${scenarios[@]}"; do
  tools/replay/replay.py \
    --route "~/routes/${scenario}.txt" \
    --params "UseSegmentationEdges=1" \
    --metrics lane_keeping_error,boundary_detection_accuracy
done
```

**3. Safety Regression Tests:**
```python
# File: selfdrive/test/safety/test_corridor_constraints.py
@pytest.mark.safety
def test_corridor_violation_detection():
  """Ensure controlsd detects and prevents corridor violations."""
  # Create trajectory that exits corridor
  trajectory = EnhancedTrajectory(
    x=[0, 10, 20],
    y=[0, 1.0, 3.0],  # Drifting left
    leftBoundary=[2.5, 2.5, 2.5],  # Corridor limit at 2.5m
    corridorConfidence=0.9
  )

  # Validation should fail
  assert not _validate_trajectory_in_corridor(trajectory)

@pytest.mark.safety
def test_graceful_degradation_on_segmentation_failure():
  """Ensure system falls back to vision-only if segmentation fails."""
  # Simulate segmentation inference crash
  seg_mask = None

  # Control system should still function (vision-only)
  boundaries = _compute_corridor_boundaries(sm)
  assert boundaries.source == BoundarySource.vision
```

**4. Performance Benchmarks:**
```python
# File: selfdrive/test/performance/test_segmentation_latency.py
def test_end_to_end_latency():
  """Measure added latency from segmentation pipeline."""
  # Baseline: vision-only mode
  t0 = time.monotonic()
  run_control_loop(use_segmentation=False)
  baseline_latency = time.monotonic() - t0

  # With segmentation
  t0 = time.monotonic()
  run_control_loop(use_segmentation=True)
  segmentation_latency = time.monotonic() - t0

  added_latency = segmentation_latency - baseline_latency

  # Requirement: <50ms added latency (95th percentile)
  assert added_latency < 0.050, f"Excessive latency: {added_latency*1000:.1f}ms"
```

### 7.3 Acceptance Criteria

**Before Production Deployment:**

| Metric | Baseline (Vision-Only) | Target (With Segmentation) | Validation Method |
|--------|------------------------|----------------------------|-------------------|
| Lane keeping error (normal) | 0.15m RMSE | <0.15m (no regression) | Route replay (100h) |
| Lane keeping error (degraded markings) | 0.35m RMSE | <0.25m (30% improvement) | Route replay (20h) |
| False positive road departures | 0.5 per 100km | <0.5 (no increase) | Safety test suite |
| Segmentation inference latency | N/A | <20ms (95th percentile) | Profiling |
| End-to-end added latency | N/A | <50ms (95th percentile) | Integration tests |
| Graceful degradation coverage | N/A | 100% (all failure modes) | Fault injection tests |
| Safety regression pass rate | 100% | 100% (all tests pass) | pytest safety/ |

---

## 8. References

### 8.1 Internal Documentation

- **Stereod Design:** `selfdrive/stereod/DESIGN.md`
- **NPU Budget:** `docs/design/rk3588_inference_resource_manager.md`
- **Control System:** `selfdrive/controls/README.md`
- **Testing Closet:** `tools/replay/README.md`

### 8.2 External Research

**PP-LiteSeg:**
- Paper: "PP-LiteSeg: A Superior Real-Time Semantic Segmentation Model" (2022)
- GitHub: https://github.com/PaddlePaddle/PaddleSeg
- Performance: 72-77.5% mIoU @ 100-273 FPS (Cityscapes)

**Autoware:**
- Free space segmentation: ~80% IoU (2025)
- YOLOPv2: State-of-the-art multi-task model (BDD100K dataset)
- Fusion approach: LiDAR + semantic segmentation

**Tesla FSD:**
- Occupancy Networks: 3D voxel grid @ >100 FPS
- Evolution from 2D segmentation due to depth ambiguity
- BEVNet: Multi-camera → bird's-eye view end-to-end

**Academic (2024-2025):**
- Unstructured roads: 93.89% mIoU @ 62.49 FPS (ORFD dataset)
- Lane detection: Semantic segmentation improves robustness vs. traditional methods
- Collision avoidance: Pixel-precise masks enable tighter tolerances

### 8.3 Standards

- **ISO 26262:** Automotive functional safety (ASIL-B for lane keeping)
- **NHTSA:** Federal Motor Vehicle Safety Standards (lane departure warning)
- **EU:** General Safety Regulation 2022/1426 (lane keeping assist)

---

## Appendix A: PP-LiteSeg Class Mapping

**Cityscapes Classes (19 total):**

| ID | Class Name | RGB Color | Drivable | Current Usage | Potential Usage |
|----|------------|-----------|----------|---------------|-----------------|
| 0 | road | [128, 64, 128] | ✅ Yes | ✅ Primary drivable surface | Same |
| 1 | sidewalk | [244, 35, 232] | ⚠️ Optional | ⚠️ Configurable (STEREO_SEG_INCLUDE_SIDEWALK) | Emergency maneuvers, parking |
| 2 | building | [70, 70, 70] | ❌ No | ❌ Unused | Collision avoidance context |
| 3 | wall | [102, 102, 156] | ❌ No | ❌ Unused | Hard boundary detection |
| 4 | fence | [190, 153, 153] | ❌ No | ❌ Unused | Soft boundary detection |
| 5 | pole | [153, 153, 153] | ❌ No | ❌ Unused | Obstacle exclusion |
| 6 | traffic light | [250, 170, 30] | ❌ No | ❌ Unused | Traffic light detection (future) |
| 7 | traffic sign | [220, 220, 0] | ❌ No | ❌ Unused | Sign recognition (future) |
| 8 | vegetation | [107, 142, 35] | ❌ No | ❌ Unused | Edge softness (grass vs. curb) |
| 9 | terrain | [152, 251, 152] | ⚠️ Maybe | ❌ Unused | Off-road capability |
| 10 | sky | [70, 130, 180] | ❌ No | ❌ Unused | Horizon detection |
| 11 | person | [220, 20, 60] | ❌ No | ❌ Unused | Redundancy check vs. YOLO |
| 12 | rider | [255, 0, 0] | ❌ No | ❌ Unused | Redundancy check vs. YOLO |
| 13 | car | [0, 0, 142] | ❌ No | ❌ Unused | Redundancy check vs. YOLO |
| 14 | truck | [0, 0, 70] | ❌ No | ❌ Unused | Redundancy check vs. YOLO |
| 15 | bus | [0, 60, 100] | ❌ No | ❌ Unused | Redundancy check vs. YOLO |
| 16 | train | [0, 80, 100] | ❌ No | ❌ Unused | Railroad crossing detection |
| 17 | motorcycle | [0, 0, 230] | ❌ No | ❌ Unused | Redundancy check vs. YOLO |
| 18 | bicycle | [119, 11, 32] | ❌ No | ❌ Unused | Redundancy check vs. YOLO |

**Future Enhancements:**
- Use vehicle classes (13-15, 17-18) to validate YOLO detections
- Use pole/sign classes (5-7) for landmark-based localization
- Use terrain class (9) for off-road mode detection

---

## Appendix B: Configuration Reference

**Environment Variables:**

```bash
# PP-LiteSeg Model
export STEREO_SEG_MODEL="/home/vcar/eop/selfdrive/stereod/models/pp_liteseg_rk3588.rknn"
export STEREO_SEG_INPUT="512x512"           # Input resolution (WxH)
export STEREO_SEG_INTERVAL="2"              # Run every Nth frame (default: 2 = 15 Hz)
export STEREO_SEG_INCLUDE_SIDEWALK="0"      # 0=road only, 1=road+sidewalk

# Integration Flags
export USE_SEGMENTATION_EDGES="1"           # Enable hybrid fusion (Phase 1)
export CORRIDOR_SAFETY_MARGIN="0.3"         # Stay 0.3m from corridor edges (Phase 2)
export SEGMENTATION_CONFIDENCE_THRESHOLD="0.7"  # Min confidence to use segmentation
```

**Params (Persistent Storage):**

```python
# Enable/disable at runtime (no restart required)
Params().put_bool("UseSegmentationEdges", True)
Params().put_bool("EnableCorridorValidation", True)

# Performance tuning
Params().put_int("SegmentationInterval", 2)  # Frames between inferences
Params().put_float("SegmentationConfidenceThreshold", 0.7)
```

---

**Document Version:** 1.0
**Last Updated:** 2025-01-08
**Next Review:** After Phase 1 completion (validation results)
