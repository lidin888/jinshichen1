# groundd Road Geometry Enhancement Design

**Date:** 2025-11-08
**Author:** System Architecture
**Status:** Design Phase - Ready for Implementation

---

## Executive Summary

This document proposes enhancing `groundd` to provide **road geometry detection** (lane lines, road edges) analogous to `camerad/modeld`'s polynomial lane detection, but using **PP-LiteSeg semantic segmentation + stereo depth** for 3D road surface reconstruction.

### Goals

1. **Road Geometry Detection:** Extract lane boundaries and road edges from stereo pipeline
2. **3D Accuracy:** Leverage stereo depth for true 3D positioning (not just 2D pixel projection)
3. **Complementary to Main Vision:** Provide independent validation of vision model lane detection
4. **Ground-Anchored:** All geometry is static, tied to ground plane (unlike dynamic vehicles)

### Key Insight

**camerad pipeline:**
- Main vision model (RK3588 NPU) → polynomial lane lines @ 20 Hz
- **Data:** 4 lane lines + 2 road edges, 33 distance points (0-192m)
- **Format:** `modelV2.laneLines[]` and `modelV2.roadEdges[]`
- **Method:** Dense CNN inference (NOT segmentation-based)

**groundd enhancement (proposed):**
- PP-LiteSeg (stereod NPU) → semantic road mask @ 15 Hz
- **Data:** Continuous road surface segmentation + depth
- **Format:** `groundObjects.roadGeometry` (new schema)
- **Method:** Semantic segmentation + 3D projection
- **Validation:** Cross-check main vision lanes for safety

---

## Current Architecture Analysis

### camerad/modeld Lane Detection

**Flow:**
```
Cameras → camerad (raw frames) → modeld (vision model) → modelV2 message
                                                            ├─ laneLines[4]
                                                            └─ roadEdges[2]
```

**Schema (cereal/log.capnp):**
```capnp
struct ModelDataV2 {
  laneLines @8 :List(XYZTData);        # 4 polynomial lane lines
  laneLineProbs @9 :List(Float32);     # Confidence (8 values, stride=2)
  laneLineStds @13 :List(Float32);     # Std deviation

  roadEdges @10 :List(XYZTData);       # 2 road edge boundaries
  roadEdgeStds @14 :List(Float32);     # Std deviation
}

struct XYZTData {
  x @0 :List(Float32);    # 33 points: 0-192m (quadratic spacing)
  y @1 :List(Float32);    # Lateral offset (meters)
  z @2 :List(Float32);    # Vertical offset (meters)
  xStd/yStd/zStd          # Uncertainty
}
```

**Consumers:**
1. **Lane Departure Warning** (`ldw.py`) - compares lane position
2. **Smart Offset Controller** (`eop_soc_controller.py`) - road edge safety margin
3. **Lane Change Assistant** (`eop_lca_controller.py`) - lane width validation
4. **RED Controller** (`eop_red_controller.py`) - confidence scoring

**Limitations:**
- Main vision is single-source (no validation)
- No 3D depth (relies on monocular projection)
- Polynomial fit may miss complex geometry (sharp curves, elevation changes)
- No semantic understanding (road vs sidewalk vs shoulder)

### stereod Current State

**Flow:**
```
Stereo Left + Right → Depth Map + PP-LiteSeg (optional)
                           ↓                    ↓
                      XYZ 3D map      Semantic road mask
                           ↓                    ↓
                      YOLO detect      (not yet fully integrated)
                           ↓
                      stereoObjects (vehicles + hazards)
                      stereoGround (road surface metadata)
```

**PP-LiteSeg Status:**
- ✅ Model wrapper exists (`pp_liteseg_rknn.py`)
- ✅ Inference code integrated (stereod.py:1202-1215)
- ⚠️ Road mask used only for ground plane estimation (stereod.py:1250)
- ⚠️ **NOT** used for lane/edge geometry extraction

**Current stereoGround Schema:**
```capnp
struct StereoGround {
  timestamp @0 :UInt64;
  leftBoundary @1 :List(Float32);    # 7 distance samples: 0, 5, 10, 15, 20, 25, 30m
  rightBoundary @2 :List(Float32);   # Lateral position (meters)
  minGroundDistance @3 :Float32;
  maxGroundDistance @4 :Float32;
  groundWidth @5 :Float32;
  hasStereoDepth @6 :Bool;
  hasSegmentation @7 :Bool;
  hasGroundPlane @8 :Bool;
}
```

**Gap:**
- Boundaries are sampled at only 7 points (vs 33 in vision model)
- No lane line detection (only road edges)
- No confidence/std deviation
- Not structured like `XYZTData` (incompatible with existing controllers)

---

## Proposed Solution: groundd Road Geometry Module

### Architecture

```
                   stereod Pipeline
                          │
        ├─────────────────┼─────────────────┐
        ↓                 ↓                 ↓
   stereoObjects    stereoGround    PP-LiteSeg Mask
   (vehicles +      (boundaries)    (semantic road)
    hazards)              │                 │
        │                 └─────────┬───────┘
        ↓                           ↓
     groundd                  Road Geometry Extractor
   (static obj)                     │
        │                           ├─ Lane Line Fitting
        │                           ├─ Road Edge Detection
        │                           ├─ 3D Depth Projection
        │                           └─ Confidence Scoring
        ↓                           ↓
   groundObjects ◄──────────────── roadGeometry
   (unified message)
        │
        ├─ Static hazards (bump, pothole, debris)
        ├─ Road surface metadata
        └─ Lane geometry (NEW)
              ↓
          trackd / controlsd
```

### Data Flow

1. **Input (from stereod):**
   - `stereoObjects` → static obstacles (already implemented ✅)
   - `stereoGround` → road boundaries (7-point sampling)
   - **NEW:** Subscribe to PP-LiteSeg mask directly (VisionIPC or new message)

2. **Processing (in groundd):**
   - **Lane Extraction:**
     - Parse PP-LiteSeg mask (class 0 = road, class 1 = sidewalk)
     - Identify lane markings (via edge detection or Hough transform)
     - Fit polynomial curves to lane boundaries
     - Project to 3D using stereo depth map
   - **Road Edge Detection:**
     - Find transition from road → non-road in segmentation mask
     - Sample at 33 distances (match vision model format)
     - Compute lateral position + std deviation
   - **Validation:**
     - Cross-check with `modelV2.laneLines` for anomaly detection
     - Flag discrepancies (e.g., vision sees lane but stereo doesn't)

3. **Output (from groundd):**
   - Enhanced `groundObjects` message with `roadGeometry` field

---

## Schema Design

### Extend groundObjects Message

```capnp
struct GroundObjects {
  mdMonoTime @0 :UInt64;
  carStateMonoTime @1 :UInt64;
  objects @2 :List(GroundObject);
  roadSurface @3 :RoadSurface;
  roadGeometry @4 :RoadGeometry;  # NEW
}

struct RoadGeometry {
  # Lane lines (analogous to modelV2.laneLines)
  laneLines @0 :List(XYZTData);        # 4 lanes (or variable count)
  laneLineProbs @1 :List(Float32);     # Confidence per lane
  laneLineStds @2 :List(Float32);      # Std deviation

  # Road edges (analogous to modelV2.roadEdges)
  roadEdges @3 :List(XYZTData);        # Left/right boundaries
  roadEdgeStds @4 :List(Float32);      # Std deviation

  # Metadata
  detectionSource @5 :DetectionSource;  # segmentation, depth, hybrid
  validRange @6 :Float32;               # Max reliable distance (meters)

  # Validation against main vision
  visionAgreement @7 :Float32;          # 0.0 = disagree, 1.0 = perfect match
  anomalyFlags @8 :List(AnomalyType);   # Detected discrepancies

  enum DetectionSource {
    segmentation @0;    # PP-LiteSeg only
    depth @1;           # Depth-based edge detection
    hybrid @2;          # Segmentation + depth fusion
    unknown @3;
  }

  enum AnomalyType {
    none @0;
    visionLaneMissing @1;     # Vision sees lane, stereo doesn't
    stereoLaneMissing @2;     # Stereo sees lane, vision doesn't
    widthMismatch @3;         # Lane width disagrees
    positionMismatch @4;      # Lateral position disagrees (>0.5m)
  }
}
```

### Reuse XYZTData Structure

**Benefit:** Controllers already consume this format from `modelV2.laneLines`

```capnp
struct XYZTData {
  x @0 :List(Float32);    # 33 distance indices (0-192m, quadratic spacing)
  y @1 :List(Float32);    # Lateral offset (meters, positive = left)
  z @2 :List(Float32);    # Vertical offset (meters, from ground plane)
  t @3 :List(Float32);    # Time (empty for static geometry)
  xStd @4 :List(Float32); # Uncertainty in distance
  yStd @5 :List(Float32); # Uncertainty in lateral position
  zStd @6 :List(Float32); # Uncertainty in vertical position
}
```

**Why 33 points?**
- Matches `selfdrive/modeld/constants.py::X_IDXS` (quadratic spacing 0-192m)
- Existing controllers expect this granularity
- Allows direct comparison with vision model output

---

## Implementation Plan

### Phase 1: PP-LiteSeg Road Mask Integration (Foundation)

**Goal:** Get PP-LiteSeg mask into groundd pipeline

**Tasks:**
1. ✅ **Already done:** stereod runs PP-LiteSeg inference (stereod.py:1202-1215)
2. ⏭️ **Publish mask:** Add segmentation mask to `stereoGround` message
   - Schema: `stereoGround.segmentationMask @9 :Data;` (compressed H×W uint8 array)
   - Alternative: Use VisionIPC stream (like depth map)
3. ⏭️ **groundd subscribe:** Read segmentation mask alongside stereoObjects

**Code Changes:**
```python
# stereod.py - publish segmentation mask
if seg_mask is not None:
    ground_msg.stereoGround.segmentationMask = seg_mask.tobytes()
    ground_msg.stereoGround.segmentationMaskShape = [seg_mask.shape[0], seg_mask.shape[1]]

# groundd.py - subscribe to stereoGround.segmentationMask
seg_mask = None
if self.sm.updated["stereoGround"]:
    stereo_ground = self.sm["stereoGround"]
    if stereo_ground.segmentationMask:
        h, w = stereo_ground.segmentationMaskShape
        seg_mask = np.frombuffer(stereo_ground.segmentationMask, dtype=np.uint8).reshape(h, w)
```

**NPU Impact:** Zero (PP-LiteSeg already running in stereod @ 1.0 TOPS)

---

### Phase 2: Lane Line Extraction (Core Algorithm)

**Goal:** Extract lane markings from PP-LiteSeg mask

**Algorithm:**

```python
def extract_lane_lines(seg_mask: np.ndarray, depth_map: np.ndarray) -> List[np.ndarray]:
    """
    Extract lane line boundaries from semantic segmentation.

    Args:
        seg_mask: H×W uint8, class labels (0=road, 1=sidewalk, ...)
        depth_map: H×W float32, stereo depth in meters

    Returns:
        List of lane line polylines (each is Nx2 array of [x, y] points)
    """
    # 1. Isolate road surface (class 0)
    road_mask = (seg_mask == 0)

    # 2. Detect edges (lane markings are boundaries within road surface)
    # Option A: Canny edge detection on road mask
    edges = cv2.Canny((road_mask * 255).astype(np.uint8), 50, 150)

    # Option B: Morphological gradient (better for thick lane lines)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    edges = cv2.morphologyEx(road_mask.astype(np.uint8), cv2.MORPH_GRADIENT, kernel)

    # 3. Hough line detection to find lane markings
    lines = cv2.HoughLinesP(edges, rho=1, theta=np.pi/180, threshold=50,
                            minLineLength=30, maxLineGap=10)

    # 4. Group lines by slope/position → lane clusters
    lane_clusters = cluster_lines_by_lane(lines)

    # 5. Fit polynomial to each lane cluster
    lane_polynomials = []
    for cluster in lane_clusters:
        poly = fit_polynomial_3d(cluster, depth_map)
        lane_polynomials.append(poly)

    return lane_polynomials
```

**Challenges:**
- Lane markings may be faint or absent (Thailand roads often lack clear markings)
- PP-LiteSeg trained on Cityscapes (Western roads) - may need fine-tuning

**Fallback Strategy:**
- If lane markings not detected → use road edge boundaries instead
- Cross-check with vision model lanes for validation

---

### Phase 3: Road Edge Detection (Robust Fallback)

**Goal:** Detect drivable road boundaries (even without lane markings)

**Algorithm:**

```python
def extract_road_edges(seg_mask: np.ndarray, xyz_map: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """
    Extract left/right road edges from segmentation mask + 3D depth.

    Args:
        seg_mask: H×W uint8, class labels (0=road, others=non-road)
        xyz_map: H×W×3 float32, 3D coordinates [x, y, z] in meters

    Returns:
        left_edge: 33×3 array [x, y, z] (left boundary at 33 distances)
        right_edge: 33×3 array [x, y, z] (right boundary at 33 distances)
    """
    # 1. Find road vs non-road boundary
    road_mask = (seg_mask == 0)  # Assuming class 0 = drivable road

    # 2. Morphological closing to fill gaps
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    road_mask = cv2.morphologyEx(road_mask.astype(np.uint8), cv2.MORPH_CLOSE, kernel).astype(bool)

    # 3. Sample at 33 distance bins (match vision model format)
    from selfdrive.modeld.constants import X_IDXS  # [0, 2.4, ..., 192m]

    left_edge = []
    right_edge = []

    for target_distance in X_IDXS:
        # Find all road pixels at this distance (±1m tolerance)
        dist_mask = (xyz_map[:, :, 2] >= target_distance - 1) & \
                    (xyz_map[:, :, 2] <= target_distance + 1) & \
                    road_mask & \
                    np.isfinite(xyz_map[:, :, 2])

        if np.sum(dist_mask) < 10:  # Not enough data
            left_edge.append([target_distance, 0.0, 0.0])  # Default
            right_edge.append([target_distance, 0.0, 0.0])
            continue

        # Extract lateral positions (X coordinate, negative = left)
        lateral_positions = xyz_map[dist_mask, 0]  # X values
        vertical_positions = xyz_map[dist_mask, 1]  # Y values (height)

        # Left edge = maximum X (leftmost point)
        left_idx = np.argmax(lateral_positions)
        left_edge.append([
            target_distance,  # x (longitudinal)
            -lateral_positions[left_idx],  # y (lateral, positive = left)
            vertical_positions[left_idx]   # z (vertical)
        ])

        # Right edge = minimum X (rightmost point)
        right_idx = np.argmin(lateral_positions)
        right_edge.append([
            target_distance,
            -lateral_positions[right_idx],
            vertical_positions[right_idx]
        ])

    return np.array(left_edge), np.array(right_edge)
```

**Confidence Scoring:**
```python
def compute_edge_confidence(edge_points: np.ndarray, seg_mask: np.ndarray) -> float:
    """
    Confidence = (% of points with valid depth) × (segmentation consistency)
    """
    valid_ratio = np.sum(edge_points[:, 0] > 0) / len(edge_points)
    # TODO: Add segmentation boundary sharpness metric
    return min(1.0, valid_ratio)
```

---

### Phase 4: 3D Projection and Polynomial Fitting

**Goal:** Convert pixel detections to 3D world coordinates + polynomial format

**Code:**
```python
def project_to_xyz(lane_pixels: List[Tuple[int, int]], xyz_map: np.ndarray) -> np.ndarray:
    """
    Project 2D lane pixels to 3D world coordinates using depth map.

    Args:
        lane_pixels: List of (u, v) pixel coordinates
        xyz_map: H×W×3 stereo depth map

    Returns:
        Nx3 array of [x, y, z] world coordinates
    """
    xyz_points = []
    for u, v in lane_pixels:
        if 0 <= v < xyz_map.shape[0] and 0 <= u < xyz_map.shape[1]:
            point_3d = xyz_map[v, u]  # [x, y, z]
            if np.isfinite(point_3d).all():
                xyz_points.append(point_3d)

    return np.array(xyz_points)

def fit_to_xyzdata_format(xyz_points: np.ndarray, x_idxs: np.ndarray) -> log.XYZTData:
    """
    Fit 3D points to XYZTData polynomial format.

    Args:
        xyz_points: Nx3 array of [x, y, z] coordinates
        x_idxs: 33 distance samples (0-192m)

    Returns:
        XYZTData message with polynomial fit
    """
    # Fit polynomial: y = f(x), z = g(x)
    poly_lateral = np.polyfit(xyz_points[:, 0], xyz_points[:, 1], deg=3)  # 3rd order
    poly_vertical = np.polyfit(xyz_points[:, 0], xyz_points[:, 2], deg=2)  # 2nd order

    # Evaluate at 33 standard distances
    y_values = np.polyval(poly_lateral, x_idxs)
    z_values = np.polyval(poly_vertical, x_idxs)

    # Compute std deviation (residuals)
    y_residuals = xyz_points[:, 1] - np.polyval(poly_lateral, xyz_points[:, 0])
    z_residuals = xyz_points[:, 2] - np.polyval(poly_vertical, xyz_points[:, 0])
    y_std = np.std(y_residuals)
    z_std = np.std(z_residuals)

    msg = log.XYZTData.new_message()
    msg.x = list(x_idxs)
    msg.y = list(y_values)
    msg.z = list(z_values)
    msg.t = []  # Empty for static geometry
    msg.xStd = [0.5] * len(x_idxs)  # Stereo depth uncertainty (~0.5m typical)
    msg.yStd = [y_std] * len(x_idxs)
    msg.zStd = [z_std] * len(x_idxs)

    return msg
```

---

### Phase 5: Validation Against Main Vision

**Goal:** Cross-check stereo geometry with `modelV2.laneLines` for safety

**Algorithm:**
```python
def validate_against_vision(
    stereo_lanes: List[log.XYZTData],
    vision_lanes: List[log.XYZTData]
) -> Tuple[float, List[str]]:
    """
    Compare stereo-detected lanes with main vision model lanes.

    Returns:
        agreement_score: 0.0 (total mismatch) to 1.0 (perfect match)
        anomalies: List of detected issues
    """
    if len(vision_lanes) == 0:
        return 0.0, ["vision_model_unavailable"]

    anomalies = []
    agreement_scores = []

    for i, stereo_lane in enumerate(stereo_lanes):
        if i >= len(vision_lanes):
            anomalies.append(f"stereo_lane_{i}_no_vision_match")
            continue

        vision_lane = vision_lanes[i]

        # Compare lateral positions at key distances (10m, 30m, 50m)
        key_indices = [4, 10, 15]  # Indices in X_IDXS array

        for idx in key_indices:
            stereo_y = stereo_lane.y[idx]
            vision_y = vision_lane.y[idx]

            lateral_diff = abs(stereo_y - vision_y)

            if lateral_diff > 0.5:  # >0.5m mismatch
                anomalies.append(f"lane_{i}_position_mismatch_at_{idx}")

            # Agreement score: exponential decay with distance
            agreement_scores.append(np.exp(-lateral_diff / 0.3))

    avg_agreement = np.mean(agreement_scores) if agreement_scores else 0.0

    return avg_agreement, anomalies
```

**Use Cases:**
1. **Safety Validation:** If stereo + vision disagree → warn driver
2. **Confidence Boosting:** If stereo + vision agree → increase lane confidence
3. **Degradation Detection:** If vision suddenly disagrees → possible camera obstruction

---

## Integration with Existing Controllers

### Modify groundd Main Loop

```python
# selfdrive/groundd/groundd.py

class GroundDaemon:
    def __init__(self):
        # ... existing init ...

        # NEW: Subscribe to modelV2 for validation
        self.sm = messaging.SubMaster([
            "deviceState", "selfdriveState", "carState",
            "liveCalibration",
            "stereoObjects",
            "stereoGround",
            "modelV2",  # NEW: for vision lane validation
        ])

        # NEW: Lane geometry processor
        self.lane_processor = LaneGeometryProcessor()

    def _extract_road_geometry(self) -> log.GroundObjects.RoadGeometry:
        """Extract lane lines and road edges from stereo segmentation + depth."""
        if not self.sm.updated["stereoGround"]:
            return None

        stereo_ground = self.sm["stereoGround"]

        # Get segmentation mask (from stereod)
        seg_mask = self._parse_segmentation_mask(stereo_ground)
        if seg_mask is None:
            return None

        # Get depth map (from VisionIPC or stereoGround)
        xyz_map = self._get_depth_map()
        if xyz_map is None:
            return None

        # Extract road geometry
        geometry = self.lane_processor.process(seg_mask, xyz_map)

        # Validate against main vision
        if self.sm.updated["modelV2"]:
            vision_lanes = self.sm["modelV2"].laneLines
            geometry.visionAgreement, geometry.anomalyFlags = \
                validate_against_vision(geometry.laneLines, vision_lanes)

        return geometry

    def run(self):
        while True:
            self.rk.keep_time()
            self.sm.update(0)

            # Extract static objects (already implemented)
            static_objs = self._extract_static_objects()

            # NEW: Extract road geometry
            road_geometry = self._extract_road_geometry()

            # Publish unified groundObjects
            self._publish_ground_objects(static_objs, road_geometry)
```

### Update Controllers to Consume groundObjects.roadGeometry

**Example: Smart Offset Controller**
```python
# selfdrive/controls/lib/eop_soc_controller.py

class SmartOffsetController:
    def update(self, CS, sm, lateral_active):
        # Existing: Use modelV2.roadEdges
        if sm.updated["modelV2"]:
            vision_edges = sm["modelV2"].roadEdges
            self._compute_offset_from_edges(vision_edges)

        # NEW: Validate with groundObjects.roadGeometry
        if sm.updated["groundObjects"]:
            ground_geom = sm["groundObjects"].roadGeometry
            if ground_geom and ground_geom.roadEdges:
                stereo_edges = ground_geom.roadEdges

                # Cross-validation
                if ground_geom.visionAgreement < 0.7:
                    logger.warning("Vision-stereo road edge mismatch!")
                    # Use more conservative offset
                    self.safety_margin = 1.0  # Increase from 0.5m
```

---

## Testing and Validation

### Unit Tests

```python
# selfdrive/groundd/test/test_road_geometry.py

def test_road_edge_extraction():
    """Test road edge detection from synthetic seg mask."""
    seg_mask = create_synthetic_road_mask(width=640, height=480)
    xyz_map = create_synthetic_depth_map()

    left_edge, right_edge = extract_road_edges(seg_mask, xyz_map)

    assert left_edge.shape == (33, 3), "Left edge should have 33 points"
    assert right_edge.shape == (33, 3), "Right edge should have 33 points"
    assert np.all(left_edge[:, 1] > right_edge[:, 1]), "Left should be > right"

def test_lane_line_fitting():
    """Test polynomial fitting to XYZTData format."""
    xyz_points = np.array([
        [10.0, 1.5, 0.0],  # 10m ahead, 1.5m left
        [20.0, 1.6, 0.1],
        [30.0, 1.8, 0.2],
    ])

    from selfdrive.modeld.constants import X_IDXS
    xyzdata = fit_to_xyzdata_format(xyz_points, X_IDXS)

    assert len(xyzdata.x) == 33
    assert len(xyzdata.y) == 33
    assert all(np.isfinite(xyzdata.y))

def test_vision_validation():
    """Test validation against vision model lanes."""
    stereo_lanes = [create_dummy_xyzdata(offset=1.5)]
    vision_lanes = [create_dummy_xyzdata(offset=1.6)]

    agreement, anomalies = validate_against_vision(stereo_lanes, vision_lanes)

    assert 0.8 < agreement < 1.0, "Small offset should have high agreement"
    assert len(anomalies) == 0
```

### Integration Tests

1. **Route Replay:**
   - Play back recorded routes with known lane geometry
   - Compare groundd output with ground truth annotations
   - Metrics: Lateral position error, edge detection rate

2. **Vision Correlation:**
   - Run simultaneously with main vision model
   - Measure agreement score distribution
   - Flag routes with frequent disagreement (camera obstruction, calibration issues)

3. **Thailand Road Validation:**
   - Test on roads with poor lane markings
   - Verify road edge detection works when lanes absent
   - Validate on complex intersections, roundabouts

---

## Performance Budget

### NPU Allocation (No Change)

| Component | Model | TOPS | FPS | Device |
|-----------|-------|------|-----|--------|
| modeld | vision + policy | 3.5 | 20 Hz | RK3588 NPU |
| stereod | YOLOv8n-seg | 1.5 | 15 Hz | RK3588 NPU (stereo left) |
| stereod | PP-LiteSeg | 1.0 | 15 Hz | RK3588 NPU (stereo left) |
| **Main NPU** | | **6.0** | | **Perfect fit** ✅ |

**groundd Impact:** Zero NPU cost (uses existing PP-LiteSeg mask from stereod)

### CPU Budget (groundd Processing)

- **Lane extraction:** ~5ms (Canny + Hough + clustering)
- **Edge detection:** ~2ms (morphology + sampling)
- **Polynomial fitting:** ~3ms (33 points × 4 lanes)
- **Validation:** ~1ms (comparison with vision)
- **Total:** ~11ms @ 15 Hz = 16.5% CPU usage (acceptable)

### Memory Budget

- Segmentation mask: 640×480 uint8 = 307 KB
- XYZ depth map: 640×480×3 float32 = 3.7 MB (shared with stereod)
- Lane polynomials: 33 points × 4 lanes × 3 coords × 4 bytes = 1.6 KB
- **Total:** ~4 MB (negligible)

---

## Rollout Plan

### Phase 1 (Week 1-2): Foundation ✅ **Ready Now**
- [x] groundd subscribes to stereoObjects (done)
- [ ] Publish PP-LiteSeg mask in stereoGround message
- [ ] groundd parses segmentation mask

### Phase 2 (Week 3-4): Core Algorithm
- [ ] Implement `extract_road_edges()` function
- [ ] Implement `extract_lane_lines()` function
- [ ] 3D projection with depth map
- [ ] Unit tests (edge detection, polynomial fitting)

### Phase 3 (Week 5-6): Integration
- [ ] Add `roadGeometry` field to groundObjects schema
- [ ] groundd publishes lane/edge geometry
- [ ] Update Smart Offset Controller to consume stereo edges
- [ ] Integration tests (route replay)

### Phase 4 (Week 7-8): Validation
- [ ] Implement vision-stereo cross-validation
- [ ] Anomaly detection and logging
- [ ] Thailand road field testing
- [ ] Performance profiling and optimization

### Phase 5 (Week 9+): Refinement
- [ ] Lane marking detection (if markings present)
- [ ] Confidence scoring calibration
- [ ] Controller tuning based on dual-source geometry
- [ ] Documentation and training

---

## Expected Benefits

### 1. Safety Improvements
- **Dual-source validation:** Vision + stereo cross-check reduces false lane detections
- **3D accuracy:** True depth improves road edge distance estimation (vs monocular projection)
- **Degradation detection:** Anomaly flags alert to camera obstruction or calibration drift

### 2. Robustness Improvements
- **No lane markings:** Road edge detection works even without painted lines (common in Thailand)
- **Complex geometry:** Stereo captures elevation changes, steep curves
- **Night/shadows:** Segmentation less affected by lighting than pixel-based detection

### 3. Control Improvements
- **Smart Offset:** More accurate road edge → tighter safety margins → smoother driving
- **Lane Change:** Better lane width estimation → safer lane change timing
- **Emergency Maneuvers:** Drivable surface boundaries for evasive actions

### 4. Debugging/Validation
- **Vision model validation:** Continuous comparison identifies when vision degrades
- **Calibration monitoring:** Persistent disagreement flags stereo calibration issues
- **Data logging:** Record lane geometry for offline analysis and model improvement

---

## Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| **PP-LiteSeg not trained on Thailand roads** | High | Fine-tune on local dataset, use road edge fallback |
| **Lane markings detection unreliable** | Medium | Prioritize road edge detection (more robust) |
| **CPU overhead slows groundd** | Medium | Profile and optimize hotspots, reduce resolution if needed |
| **Vision-stereo mismatch causes confusion** | High | Use weighted fusion (higher weight to higher-confidence source) |
| **Calibration drift causes 3D projection errors** | High | Monitor anomaly flags, trigger recalibration alerts |

---

## Future Enhancements

### 1. Multi-Task Model
- Train single model for segmentation + lane detection (reduce NPU cost)
- Example: Hybrid YOLO-Seg that outputs road mask + lane polynomials

### 2. Temporal Filtering
- Track lane geometry over time (Kalman filter)
- Smooth out frame-to-frame jitter
- Predict lane position when temporarily occluded

### 3. Map Integration
- Fuse stereo lanes with OpenStreetMap lane data
- Validate detected geometry against map priors
- Fill in gaps where detection fails

### 4. Advanced Segmentation
- Train PP-LiteSeg on Thailand road dataset
- Add classes: shoulder, bike lane, parking area
- Improve lane marking detection accuracy

---

## Conclusion

This design provides a **professional, production-ready** enhancement to `groundd` that:

1. **Reuses existing infrastructure** (PP-LiteSeg already running in stereod)
2. **Maintains compatibility** (uses standard XYZTData format)
3. **Provides validation** (cross-checks main vision model)
4. **Enables new capabilities** (road edge detection without lane markings)
5. **Zero NPU overhead** (all processing on CPU, using existing segmentation)

The implementation is **phased and testable**, with clear rollback points at each stage.

**Recommendation:** Proceed with Phase 1 (foundation) immediately - minimal risk, high value.

---

**Document Status:** Ready for Engineering Review
**Next Step:** Approve schema changes and begin Phase 1 implementation
