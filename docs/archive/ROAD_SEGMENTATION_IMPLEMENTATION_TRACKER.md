# Road Segmentation Integration - Implementation Tracker

**Date:** 2025-01-08
**Status:** Planning → Implementation
**Target:** Production-Ready Road Geometry Integration for RK3588

---

## Executive Summary

This document consolidates the comprehensive road segmentation integration strategy, combining insights from:
- **ROAD_SEGMENTATION_INTEGRATION.md:** Industry research, control system architecture, integration design options
- **GROUNDD_ROAD_GEOMETRY_DESIGN.md:** Detailed groundd enhancement for lane/edge geometry extraction

**Unified Architecture:**
```
┌──────────────────────────────────────────────────────────────┐
│ PERCEPTION LAYER (stereod)                                   │
│ - Stereo depth (existing)                                    │
│ - YOLO objects (existing)                                    │
│ - PP-LiteSeg segmentation (operational, underutilized)       │
└────────┬─────────────────────────────────────────────────────┘
         ↓
┌──────────────────────────────────────────────────────────────┐
│ GEOMETRY EXTRACTION (groundd)                                │
│ - Road edge boundaries (33-point XYZTData format)            │
│ - Lane line polynomials (when markings present)              │
│ - Vision cross-validation                                    │
└────────┬─────────────────────────────────────────────────────┘
         ↓
┌──────────────────────────────────────────────────────────────┐
│ PLANNING LAYER (pathd)                                       │
│ - Multi-source corridor fusion (vision + stereo + seg)       │
│ - Confidence-weighted boundary selection                     │
│ - Trajectory planning within safe corridor                   │
└────────┬─────────────────────────────────────────────────────┘
         ↓
┌──────────────────────────────────────────────────────────────┐
│ CONTROL LAYER (controlsd)                                    │
│ - Corridor-aware safety validation                           │
│ - Graceful degradation on sensor failures                    │
└──────────────────────────────────────────────────────────────┘
```

**Key Principles:**
1. **Clean Module Boundaries:** Each layer has single responsibility
2. **Professional Patterns:** Use proven software engineering practices
3. **Resource-Conscious:** Fit within RK3588 budget (6.0 TOPS NPU, ~20% CPU)
4. **Safety-First:** ISO 26262 compliance, graceful degradation, validation
5. **Incremental:** Phased rollout with clear rollback points

---

## Module Architecture & Boundaries

### Module 1: Perception (stereod)
**Responsibility:** Low-level sensor fusion and inference
**Inputs:** Camera frames (left/right stereo pair)
**Outputs:** `stereoObjects`, `stereoGround` (enhanced with segmentation data)
**Dependencies:** None (leaf node)

### Module 2: Geometry Processing (groundd)
**Responsibility:** Extract road geometry from perception data
**Inputs:** `stereoObjects`, `stereoGround`, `modelV2` (for validation)
**Outputs:** `groundObjects` (with `roadGeometry` field)
**Dependencies:** stereod, modeld (read-only)

### Module 3: Planning (pathd)
**Responsibility:** Multi-source fusion and trajectory planning
**Inputs:** `modelV2`, `groundObjects`, `stereoObjects`
**Outputs:** `enhancedTrajectory` (with corridor boundaries)
**Dependencies:** modeld, groundd

### Module 4: Control (controlsd)
**Responsibility:** Safety validation and actuation
**Inputs:** `enhancedTrajectory`, all sensor messages
**Outputs:** CAN commands
**Dependencies:** pathd, all perception modules

**Interface Contract:**
- Each module publishes cereal messages only (no direct function calls)
- Downstream modules may read upstream messages (read-only, no writes)
- Upstream modules never depend on downstream modules
- All processing is idempotent (can replay messages for testing)

---

## Resource Budget & Constraints

### NPU Budget (RK3588 - 6.0 TOPS total)
| Component | Model | TOPS | FPS | Status |
|-----------|-------|------|-----|--------|
| modeld | SuperCombo | 3.5 | 20 Hz | ✅ Allocated |
| stereod | YOLOv8n-seg | 1.5 | 15 Hz | ✅ Allocated |
| stereod | PP-LiteSeg | 1.0 | 15 Hz | ✅ Allocated |
| **Total** | | **6.0** | | **100% utilized** ✅ |
| groundd | CPU only | 0.0 | 15 Hz | ✅ No NPU cost |

**Constraint:** Zero additional NPU allocation available. All new processing must be CPU-only.

### CPU Budget (Per-Module)
| Module | Processing | Estimated | Target | Status |
|--------|-----------|-----------|--------|--------|
| stereod | Seg mask publish | ~1ms | <2ms | ✅ Acceptable |
| groundd | Edge extraction | ~5ms | <10ms | ✅ Acceptable |
| groundd | Lane fitting | ~3ms | <5ms | ✅ Acceptable |
| groundd | Validation | ~1ms | <2ms | ✅ Acceptable |
| pathd | Corridor fusion | ~3ms | <5ms | ✅ Acceptable |
| controlsd | Corridor check | ~1ms | <2ms | ✅ Acceptable |
| **Total Added** | | **~14ms** | **<25ms** | ✅ Within budget |

**Constraint:** Total control loop latency must stay <30ms (100 Hz requirement).

### Memory Budget
| Data Structure | Size | Frequency | Status |
|----------------|------|-----------|--------|
| Seg mask (H×W uint8) | 307 KB | 15 Hz | ✅ Shared with stereod |
| XYZ depth map (H×W×3 float32) | 3.7 MB | 15 Hz | ✅ Already exists |
| Road geometry (4 lanes × 33 pts) | 1.6 KB | 15 Hz | ✅ Negligible |
| Corridor boundaries (2 × 33 pts) | 0.8 KB | 20 Hz | ✅ Negligible |
| **Total New Allocation** | | | **<5 KB** ✅ |

**Constraint:** Total RAM usage must stay <500 MB (system-wide).

---

## Implementation Phases

### Phase 0: Pre-Implementation (Current)
**Goal:** Validate current state and finalize design
**Duration:** 1 day
**Status:** ✅ COMPLETE

**Checklist:**
- [x] Confirm PP-LiteSeg is operational in stereod
- [x] Verify NPU budget allocation
- [x] Document control system architecture
- [x] Research industry best practices (Autoware, Tesla)
- [x] Design unified integration strategy
- [x] Create implementation tracker (this document)

---

### Phase 1: Foundation (Segmentation Data Plumbing)
**Goal:** Publish segmentation mask from stereod → groundd
**Duration:** 2-3 days
**Status:** 🟡 READY TO START

**Module:** stereod (Perception)

**Tasks:**
- [ ] **Task 1.1:** Extend `stereoGround` schema to include segmentation mask
  - **File:** `cereal/log.capnp` (line ~845)
  - **Changes:**
    ```capnp
    struct StereoGround {
      # Existing fields...

      # NEW: Segmentation data
      segmentationMask @11 :Data;              # Flattened uint8 array (H×W)
      segmentationMaskShape @12 :List(UInt16); # [height, width]
      hasSegmentation @13 :Bool;               # Already exists, reuse
    }
    ```
  - **Validation:** Run `scons -u -j$(nproc)` to regenerate bindings

- [ ] **Task 1.2:** Publish segmentation mask in stereod
  - **File:** `selfdrive/stereod/stereod.py` (lines ~1260-1270)
  - **Changes:**
    ```python
    # Existing hasSegmentation flag (line 1264)
    ground_msg.stereoGround.hasSegmentation = (seg_mask is not None)

    # NEW: Publish mask data
    if seg_mask is not None:
      ground_msg.stereoGround.segmentationMask = seg_mask.tobytes()
      ground_msg.stereoGround.segmentationMaskShape = [seg_mask.shape[0], seg_mask.shape[1]]
    else:
      ground_msg.stereoGround.segmentationMask = b''
      ground_msg.stereoGround.segmentationMaskShape = []
    ```
  - **Performance:** <1ms overhead (memcpy), acceptable

- [ ] **Task 1.3:** Subscribe to segmentation mask in groundd
  - **File:** `selfdrive/groundd/controller.py` (in `update()` method)
  - **Changes:**
    ```python
    def _parse_segmentation_mask(self, stereo_ground):
      """Parse segmentation mask from stereoGround message."""
      if not stereo_ground.hasSegmentation:
        return None

      if not stereo_ground.segmentationMask or len(stereo_ground.segmentationMaskShape) != 2:
        return None

      h, w = stereo_ground.segmentationMaskShape
      mask = np.frombuffer(stereo_ground.segmentationMask, dtype=np.uint8)

      if mask.size != h * w:
        cloudlog.error(f"Segmentation mask size mismatch: {mask.size} != {h}×{w}")
        return None

      return mask.reshape(h, w)

    # In update() method:
    seg_mask = self._parse_segmentation_mask(sm['stereoGround'])
    if seg_mask is not None:
      cloudlog.debug(f"Received segmentation mask: {seg_mask.shape}")
    ```
  - **Testing:** Log mask shape, verify non-None when PP-LiteSeg enabled

- [ ] **Task 1.4:** Unit test for segmentation mask round-trip
  - **File:** `selfdrive/groundd/test/test_segmentation_parsing.py` (new file)
  - **Test:**
    ```python
    def test_segmentation_mask_serialization():
      """Test segmentation mask survives stereod → groundd round-trip."""
      # Create synthetic mask
      mask_orig = np.random.randint(0, 19, size=(512, 512), dtype=np.uint8)

      # Serialize (stereod side)
      msg = messaging.new_message('stereoGround')
      msg.stereoGround.segmentationMask = mask_orig.tobytes()
      msg.stereoGround.segmentationMaskShape = list(mask_orig.shape)
      msg.stereoGround.hasSegmentation = True

      # Deserialize (groundd side)
      h, w = msg.stereoGround.segmentationMaskShape
      mask_decoded = np.frombuffer(msg.stereoGround.segmentationMask, dtype=np.uint8).reshape(h, w)

      # Validate
      assert np.array_equal(mask_orig, mask_decoded)
    ```
  - **Run:** `pytest selfdrive/groundd/test/test_segmentation_parsing.py -v`

**Success Criteria:**
- ✅ Segmentation mask successfully received in groundd
- ✅ No performance regression (stereod latency <20ms)
- ✅ Unit test passes
- ✅ No crashes or memory leaks after 1-hour run

**Rollback Plan:** If issues arise, set `STEREO_SEG_MODEL=""` to disable PP-LiteSeg inference.

---

### Phase 2: Road Geometry Extraction (Core Algorithm)
**Goal:** Extract road edges and lane lines from segmentation + depth
**Duration:** 5-7 days
**Status:** 🟡 PENDING (blocked on Phase 1)

**Module:** groundd (Geometry Processing)

**Tasks:**
- [ ] **Task 2.1:** Implement road edge extraction
  - **File:** `selfdrive/groundd/road_geometry.py` (new module)
  - **Function:**
    ```python
    def extract_road_edges(
      seg_mask: np.ndarray,
      depth_map: np.ndarray,
      x_idxs: np.ndarray = X_IDXS
    ) -> Tuple[np.ndarray, np.ndarray]:
      """
      Extract left/right road edges from segmentation mask + depth.

      Args:
        seg_mask: H×W uint8, Cityscapes class labels (0=road)
        depth_map: H×W float32, stereo depth in meters
        x_idxs: 33 distance samples (default: 0-192m)

      Returns:
        left_edge: 33×3 array [x, y, z] (left boundary)
        right_edge: 33×3 array [x, y, z] (right boundary)
      """
      # 1. Extract road mask (class 0 = road)
      road_mask = (seg_mask == ROAD_ID)

      # 2. Morphological cleanup (close small gaps)
      kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
      road_mask = cv2.morphologyEx(road_mask.astype(np.uint8), cv2.MORPH_CLOSE, kernel).astype(bool)

      # 3. Sample at 33 distance bins
      left_edge = []
      right_edge = []

      for target_dist in x_idxs:
        # Find road pixels at this distance (±1m tolerance)
        dist_mask = (
          (depth_map >= target_dist - 1.0) &
          (depth_map <= target_dist + 1.0) &
          road_mask &
          np.isfinite(depth_map)
        )

        if np.sum(dist_mask) < 10:  # Insufficient data
          left_edge.append([target_dist, 0.0, 0.0])
          right_edge.append([target_dist, 0.0, 0.0])
          continue

        # Get pixel coordinates
        ys, xs = np.where(dist_mask)

        # Find leftmost and rightmost pixels
        left_idx = xs.argmin()   # Minimum X = left in image
        right_idx = xs.argmax()  # Maximum X = right in image

        # Project to 3D (assume depth_map has corresponding XYZ data)
        # TODO: Replace with actual 3D projection using camera matrix
        left_edge.append([
          target_dist,
          -_pixel_to_lateral(xs[left_idx], depth_map[ys[left_idx], xs[left_idx]]),
          0.0  # Z coordinate (ground plane assumption)
        ])
        right_edge.append([
          target_dist,
          -_pixel_to_lateral(xs[right_idx], depth_map[ys[right_idx], xs[right_idx]]),
          0.0
        ])

      return np.array(left_edge), np.array(right_edge)
    ```
  - **Dependencies:** `selfdrive/modeld/constants.py::X_IDXS`
  - **Performance Target:** <5ms per frame

- [ ] **Task 2.2:** Implement 3D projection helper
  - **File:** `selfdrive/groundd/road_geometry.py`
  - **Function:**
    ```python
    def _pixel_to_lateral(pixel_x: int, depth: float, camera_matrix: np.ndarray = None) -> float:
      """
      Convert pixel X coordinate to lateral offset in meters.

      Args:
        pixel_x: Horizontal pixel coordinate
        depth: Depth in meters (from stereo)
        camera_matrix: 3×3 camera intrinsics (default: use config)

      Returns:
        Lateral offset in meters (positive = left of camera)
      """
      if camera_matrix is None:
        # Default for stereo left camera (TODO: load from calibration)
        fx = 910.0  # Focal length X (pixels)
        cx = 582.0  # Principal point X (pixels)
      else:
        fx = camera_matrix[0, 0]
        cx = camera_matrix[0, 2]

      # Pinhole camera model: lateral_offset = (pixel_x - cx) * depth / fx
      lateral_offset = (pixel_x - cx) * depth / fx

      return lateral_offset
    ```
  - **Note:** Must use actual camera calibration from `liveCalibration` message

- [ ] **Task 2.3:** Implement XYZTData conversion
  - **File:** `selfdrive/groundd/road_geometry.py`
  - **Function:**
    ```python
    def edge_to_xyzdata(edge_points: np.ndarray) -> log.XYZTData:
      """
      Convert 3D edge points to XYZTData format.

      Args:
        edge_points: 33×3 array [x, y, z]

      Returns:
        XYZTData message with polynomial fit
      """
      msg = log.XYZTData.new_message()

      # Extract x, y, z coordinates
      msg.x = edge_points[:, 0].tolist()
      msg.y = edge_points[:, 1].tolist()
      msg.z = edge_points[:, 2].tolist()
      msg.t = []  # Empty for static geometry

      # Compute uncertainty (std deviation of lateral positions)
      y_std = np.std(edge_points[:, 1]) if len(edge_points) > 1 else 0.5
      z_std = np.std(edge_points[:, 2]) if len(edge_points) > 1 else 0.1

      msg.xStd = [0.5] * 33  # Stereo depth uncertainty (~0.5m typical)
      msg.yStd = [y_std] * 33
      msg.zStd = [z_std] * 33

      return msg
    ```
  - **Design Choice:** No polynomial fitting (preserve raw 3D points for accuracy)

- [ ] **Task 2.4:** Unit tests for edge extraction
  - **File:** `selfdrive/groundd/test/test_road_geometry.py` (new file)
  - **Tests:**
    ```python
    def test_extract_road_edges_synthetic():
      """Test road edge extraction with synthetic data."""
      # Create straight road (class 0) in center 300 pixels
      seg_mask = np.zeros((480, 640), dtype=np.uint8)
      seg_mask[:, 170:470] = ROAD_ID  # 300 pixel wide road

      # Flat depth map (10m everywhere)
      depth_map = np.full((480, 640), 10.0, dtype=np.float32)

      left_edge, right_edge = extract_road_edges(seg_mask, depth_map)

      # Validate shape
      assert left_edge.shape == (33, 3)
      assert right_edge.shape == (33, 3)

      # Validate left > right (left edge should be more positive)
      assert np.all(left_edge[:, 1] > right_edge[:, 1])

    def test_pixel_to_lateral_conversion():
      """Test pixel → lateral offset conversion."""
      # Center pixel at 10m depth → 0.0m offset
      offset = _pixel_to_lateral(pixel_x=582, depth=10.0)
      assert abs(offset) < 0.1

      # Left pixel (x=200) at 10m → positive offset
      offset = _pixel_to_lateral(pixel_x=200, depth=10.0)
      assert offset > 0
    ```
  - **Run:** `pytest selfdrive/groundd/test/test_road_geometry.py -v`

- [ ] **Task 2.5:** Integrate into groundd controller
  - **File:** `selfdrive/groundd/controller.py`
  - **Changes:**
    ```python
    from selfdrive.groundd.road_geometry import extract_road_edges, edge_to_xyzdata

    class GroundObjectsController:
      def update(self, sm, ...):
        # ... existing code ...

        # NEW: Extract road geometry
        seg_mask = self._parse_segmentation_mask(sm['stereoGround'])
        depth_map = self._get_depth_map(sm)  # TODO: implement depth map access

        if seg_mask is not None and depth_map is not None:
          left_edge_3d, right_edge_3d = extract_road_edges(seg_mask, depth_map)

          # Convert to XYZTData format
          left_xyzdata = edge_to_xyzdata(left_edge_3d)
          right_xyzdata = edge_to_xyzdata(right_edge_3d)

          # Store for publishing (Phase 3)
          self._road_edges = [left_xyzdata, right_xyzdata]
        else:
          self._road_edges = None
    ```
  - **Note:** Depth map access via VisionIPC or stereoGround extension (TBD)

**Success Criteria:**
- ✅ Road edges extracted at 33 distance points
- ✅ 3D projection matches stereo depth
- ✅ Processing time <10ms per frame
- ✅ Unit tests pass with >95% coverage
- ✅ No crashes on edge cases (empty mask, no depth)

**Rollback Plan:** Disable road geometry extraction, publish empty `roadGeometry` field.

---

### Phase 3: Schema Extension & Publishing
**Goal:** Extend `groundObjects` schema and publish road geometry
**Duration:** 2-3 days
**Status:** 🟡 PENDING (blocked on Phase 2)

**Module:** groundd (Geometry Processing) + cereal (Schema)

**Tasks:**
- [ ] **Task 3.1:** Extend `groundObjects` schema
  - **File:** `cereal/log.capnp` (find `GroundObjects` struct)
  - **Changes:**
    ```capnp
    struct GroundObjects {
      mdMonoTime @0 :UInt64;
      carStateMonoTime @1 :UInt64;
      objects @2 :List(GroundObject);
      roadSurface @3 :RoadSurface;
      roadGeometry @4 :RoadGeometry;  # NEW
    }

    struct RoadGeometry {
      # Road edges (analogous to modelV2.roadEdges)
      roadEdges @0 :List(XYZTData);        # [left, right]
      roadEdgeConfidence @1 :Float32;      # 0.0 - 1.0

      # Lane lines (future - leave empty for now)
      laneLines @2 :List(XYZTData);        # [left-left, left, right, right-right]
      laneLineConfidence @3 :List(Float32);

      # Metadata
      detectionSource @4 :DetectionSource;
      validRange @5 :Float32;              # Max reliable distance (meters)

      # Vision cross-validation (future)
      visionAgreement @6 :Float32;

      enum DetectionSource {
        unknown @0;
        segmentation @1;    # PP-LiteSeg only
        depth @2;           # Depth-based edge detection
        hybrid @3;          # Segmentation + depth fusion
      }
    }
    ```
  - **Validation:** `scons -u -j$(nproc)`

- [ ] **Task 3.2:** Publish road geometry in groundd
  - **File:** `selfdrive/groundd/controller.py`
  - **Changes:**
    ```python
    def update(self, sm, ...):
      # ... extract road edges (Phase 2) ...

      # Publish groundObjects with roadGeometry
      msg = messaging.new_message('groundObjects')
      msg.groundObjects.mdMonoTime = ...
      msg.groundObjects.carStateMonoTime = ...
      msg.groundObjects.objects = self._static_objects  # Existing
      msg.groundObjects.roadSurface = self._road_surface  # Existing

      # NEW: Publish road geometry
      if self._road_edges is not None:
        msg.groundObjects.roadGeometry.roadEdges = self._road_edges
        msg.groundObjects.roadGeometry.roadEdgeConfidence = self._compute_edge_confidence()
        msg.groundObjects.roadGeometry.detectionSource = log.RoadGeometry.DetectionSource.hybrid
        msg.groundObjects.roadGeometry.validRange = self._compute_valid_range()
        msg.groundObjects.roadGeometry.laneLines = []  # Empty for now
        msg.groundObjects.roadGeometry.laneLineConfidence = []
        msg.groundObjects.roadGeometry.visionAgreement = 0.0  # Phase 4
      else:
        # Empty geometry (no data available)
        msg.groundObjects.roadGeometry.roadEdges = []
        msg.groundObjects.roadGeometry.roadEdgeConfidence = 0.0

      self.pm.send('groundObjects', msg)
    ```

- [ ] **Task 3.3:** Implement confidence scoring
  - **File:** `selfdrive/groundd/road_geometry.py`
  - **Function:**
    ```python
    def compute_edge_confidence(
      left_edge: np.ndarray,
      right_edge: np.ndarray,
      seg_mask: np.ndarray
    ) -> float:
      """
      Compute confidence score for road edge detection.

      Factors:
      - Valid data ratio (% of 33 points with actual measurements)
      - Segmentation mask sharpness (edge gradient strength)
      - Lane width consistency (variance in width)

      Returns:
        Confidence score [0.0, 1.0]
      """
      # Factor 1: Valid data ratio
      valid_left = np.sum(left_edge[:, 1] != 0.0) / len(left_edge)
      valid_right = np.sum(right_edge[:, 1] != 0.0) / len(right_edge)
      valid_ratio = (valid_left + valid_right) / 2.0

      # Factor 2: Lane width consistency
      widths = left_edge[:, 1] - right_edge[:, 1]
      valid_widths = widths[widths > 0]
      if len(valid_widths) > 3:
        width_std = np.std(valid_widths)
        width_consistency = np.exp(-width_std / 1.0)  # Penalize variance >1m
      else:
        width_consistency = 0.0

      # Combined score (weighted average)
      confidence = 0.7 * valid_ratio + 0.3 * width_consistency

      return np.clip(confidence, 0.0, 1.0)
    ```

- [ ] **Task 3.4:** Integration test (message flow)
  - **File:** `selfdrive/groundd/test/test_message_flow.py` (new file)
  - **Test:**
    ```python
    def test_groundd_publishes_road_geometry():
      """Test that groundd publishes roadGeometry in groundObjects."""
      # Setup mock inputs
      sm = MockSubMaster({
        'stereoGround': create_mock_stereo_ground(has_seg=True),
        'stereoObjects': create_mock_stereo_objects(),
      })

      controller = GroundObjectsController()
      controller.update(sm)

      # Verify message published
      msg = controller.pm.messages['groundObjects']
      assert msg is not None
      assert len(msg.groundObjects.roadGeometry.roadEdges) == 2  # Left + right
      assert 0.0 <= msg.groundObjects.roadGeometry.roadEdgeConfidence <= 1.0
    ```
  - **Run:** `pytest selfdrive/groundd/test/test_message_flow.py -v`

**Success Criteria:**
- ✅ `groundObjects.roadGeometry` published with valid data
- ✅ Confidence score computed correctly
- ✅ Message schema validates (scons build succeeds)
- ✅ Integration test passes
- ✅ No downstream consumers crash (pathd, controlsd still functional)

**Rollback Plan:** Publish empty `roadGeometry` field, downstream consumers ignore it.

---

### Phase 4: Planning Integration (pathd)
**Goal:** Fuse road geometry into trajectory planning corridor
**Duration:** 4-5 days
**Status:** 🟡 PENDING (blocked on Phase 3)

**Module:** pathd (Planning)

**Tasks:**
- [ ] **Task 4.1:** Extend `enhancedTrajectory` schema
  - **File:** `cereal/log.capnp` (find `EnhancedTrajectory` struct)
  - **Changes:**
    ```capnp
    struct EnhancedTrajectory {
      # Existing fields (t, x, y, v, lateralAdjustment, speedAdjustment)...

      # NEW: Multi-source corridor boundaries
      leftBoundary @20 :List(Float32);      # 33 points, lateral offset (m)
      rightBoundary @21 :List(Float32);     # 33 points, lateral offset (m)
      boundarySource @22 :BoundarySource;
      corridorConfidence @23 :Float32;

      enum BoundarySource {
        vision @0;          # modelV2.roadEdges only
        stereoDepth @1;     # stereoGround boundaries
        segmentation @2;    # groundObjects.roadGeometry
        hybrid @3;          # Multi-source fusion
      }
    }
    ```
  - **Validation:** `scons -u -j$(nproc)`

- [ ] **Task 4.2:** Implement multi-source corridor fusion
  - **File:** `selfdrive/pathd/corridor_fusion.py` (new module)
  - **Function:**
    ```python
    def fuse_corridor_boundaries(
      model_v2,
      ground_objects,
      stereo_ground
    ) -> Tuple[np.ndarray, np.ndarray, BoundarySource, float]:
      """
      Fuse road boundaries from multiple sources.

      Priority (highest to lowest):
      1. groundObjects.roadGeometry (if high confidence)
      2. modelV2.roadEdges (always available)
      3. stereoGround.leftBoundary/rightBoundary (fallback)

      Returns:
        left_boundary: 33 float array (lateral offset in meters)
        right_boundary: 33 float array (lateral offset in meters)
        source: Enum indicating which source was used
        confidence: Combined confidence score [0.0, 1.0]
      """
      # Source 1: groundObjects.roadGeometry (stereo + segmentation)
      if ground_objects and ground_objects.roadGeometry.roadEdges:
        geom = ground_objects.roadGeometry
        if geom.roadEdgeConfidence > 0.7:  # High confidence threshold
          left = np.array(geom.roadEdges[0].y)
          right = np.array(geom.roadEdges[1].y)
          return left, right, BoundarySource.segmentation, geom.roadEdgeConfidence

      # Source 2: modelV2.roadEdges (vision model)
      if model_v2 and model_v2.roadEdges:
        left = np.array(model_v2.roadEdges[0].y)
        right = np.array(model_v2.roadEdges[1].y)
        confidence = 0.8  # Default vision confidence
        return left, right, BoundarySource.vision, confidence

      # Source 3: stereoGround (depth-only fallback)
      if stereo_ground and stereo_ground.hasStereoDepth:
        # Interpolate 7-point boundaries to 33 points
        left = np.interp(X_IDXS, [0, 5, 10, 15, 20, 25, 30], stereo_ground.leftBoundary)
        right = np.interp(X_IDXS, [0, 5, 10, 15, 20, 25, 30], stereo_ground.rightBoundary)
        confidence = 0.6
        return left, right, BoundarySource.stereoDepth, confidence

      # No data available → default wide corridor
      cloudlog.warning("No road boundary data available, using default corridor")
      left = np.full(33, 3.0)   # 3m left
      right = np.full(33, -3.0)  # 3m right
      return left, right, BoundarySource.vision, 0.0
    ```
  - **Design Pattern:** Strategy pattern with confidence-based selection

- [ ] **Task 4.3:** Integrate corridor fusion into pathd
  - **File:** `selfdrive/pathd/pathd.py`
  - **Changes:**
    ```python
    from selfdrive.pathd.corridor_fusion import fuse_corridor_boundaries

    class PathPlanner:
      def __init__(self):
        # ... existing init ...

        # NEW: Subscribe to groundObjects
        self.sm = messaging.SubMaster([
          'modelV2',
          'stereoObjects',
          'stereoGround',
          'groundObjects',  # NEW
          'carState',
          'liveCalibration',
        ])

      def update(self):
        self.sm.update()

        # ... existing trajectory planning ...

        # NEW: Fuse corridor boundaries
        left_boundary, right_boundary, source, confidence = fuse_corridor_boundaries(
          self.sm['modelV2'],
          self.sm['groundObjects'],
          self.sm['stereoGround']
        )

        # Apply corridor constraints to trajectory
        trajectory = self._plan_trajectory_with_corridor(
          base_path=self.sm['modelV2'].position,
          obstacles=self.sm['stereoObjects'],
          left_limit=left_boundary,
          right_limit=right_boundary
        )

        # Publish enhanced trajectory with corridor
        msg = messaging.new_message('enhancedTrajectory')
        msg.enhancedTrajectory.x = trajectory.x
        msg.enhancedTrajectory.y = trajectory.y
        msg.enhancedTrajectory.leftBoundary = left_boundary.tolist()
        msg.enhancedTrajectory.rightBoundary = right_boundary.tolist()
        msg.enhancedTrajectory.boundarySource = source
        msg.enhancedTrajectory.corridorConfidence = confidence
        self.pm.send('enhancedTrajectory', msg)
    ```

- [ ] **Task 4.4:** Unit tests for corridor fusion
  - **File:** `selfdrive/pathd/test/test_corridor_fusion.py` (new file)
  - **Tests:**
    ```python
    def test_corridor_fusion_priority_segmentation():
      """High-confidence segmentation should override vision."""
      model_v2 = create_mock_modelv2(road_edges=[[2.0], [-2.0]])
      ground_objs = create_mock_ground_objects(
        road_edges=[[2.5], [-2.5]],
        confidence=0.9  # High confidence
      )

      left, right, source, conf = fuse_corridor_boundaries(model_v2, ground_objs, None)

      assert source == BoundarySource.segmentation
      assert left[0] == 2.5  # Uses segmentation, not vision
      assert conf == 0.9

    def test_corridor_fusion_fallback_vision():
      """Low-confidence segmentation should fall back to vision."""
      model_v2 = create_mock_modelv2(road_edges=[[2.0], [-2.0]])
      ground_objs = create_mock_ground_objects(
        road_edges=[[2.5], [-2.5]],
        confidence=0.4  # Low confidence
      )

      left, right, source, conf = fuse_corridor_boundaries(model_v2, ground_objs, None)

      assert source == BoundarySource.vision  # Falls back to vision
      assert left[0] == 2.0  # Uses vision edges
    ```
  - **Run:** `pytest selfdrive/pathd/test/test_corridor_fusion.py -v`

**Success Criteria:**
- ✅ Corridor boundaries fused from multiple sources
- ✅ High-confidence segmentation overrides vision
- ✅ Graceful fallback on missing/low-confidence data
- ✅ Unit tests pass with >90% coverage
- ✅ No trajectory planning regressions

**Rollback Plan:** Disable corridor fusion, use vision-only boundaries.

---

### Phase 5: Control Safety Validation
**Goal:** Add corridor-aware safety checks in controlsd
**Duration:** 3-4 days
**Status:** 🟡 PENDING (blocked on Phase 4)

**Module:** controlsd (Control)

**Tasks:**
- [ ] **Task 5.1:** Implement corridor validation
  - **File:** `selfdrive/controls/lib/corridor_validator.py` (new module)
  - **Function:**
    ```python
    CORRIDOR_SAFETY_MARGIN = 0.3  # Stay 0.3m away from corridor edges (m)

    def validate_trajectory_in_corridor(
      trajectory,
      left_boundary: np.ndarray,
      right_boundary: np.ndarray,
      corridor_confidence: float
    ) -> Tuple[bool, str]:
      """
      Validate that planned trajectory stays within safe corridor.

      Args:
        trajectory: EnhancedTrajectory message
        left_boundary: 33 floats, left corridor limit (m)
        right_boundary: 33 floats, right corridor limit (m)
        corridor_confidence: 0.0 - 1.0

      Returns:
        is_valid: True if trajectory is safe
        reason: Error message if invalid
      """
      if corridor_confidence < 0.5:
        return True, "Low corridor confidence, skipping validation"

      # Check each trajectory point
      for i, (x, y) in enumerate(zip(trajectory.x, trajectory.y)):
        if i >= len(left_boundary):
          break  # Trajectory extends beyond corridor data

        left_limit = left_boundary[i] - CORRIDOR_SAFETY_MARGIN
        right_limit = right_boundary[i] + CORRIDOR_SAFETY_MARGIN

        if y > left_limit:
          return False, f"Trajectory exits left corridor at x={x:.1f}m: y={y:.2f} > {left_limit:.2f}"

        if y < right_limit:
          return False, f"Trajectory exits right corridor at x={x:.1f}m: y={y:.2f} < {right_limit:.2f}"

      return True, "Trajectory within corridor"
    ```

- [ ] **Task 5.2:** Integrate corridor validation in controlsd
  - **File:** `selfdrive/controls/controlsd.py` (in main control loop)
  - **Changes:**
    ```python
    from selfdrive.controls.lib.corridor_validator import validate_trajectory_in_corridor

    class Controls:
      def update(self, CS, now_nanos):
        # ... existing control logic ...

        # Get enhanced trajectory with corridor
        enhanced_traj = self.sm['enhancedTrajectory']

        # NEW: Validate trajectory stays in corridor
        if enhanced_traj.corridorConfidence > 0.5:
          is_valid, reason = validate_trajectory_in_corridor(
            enhanced_traj,
            np.array(enhanced_traj.leftBoundary),
            np.array(enhanced_traj.rightBoundary),
            enhanced_traj.corridorConfidence
          )

          if not is_valid:
            cloudlog.warning(f"Trajectory corridor violation: {reason}")
            # Apply safety override: reduce lateral offset
            self.lateral_offset = 0.0  # Cancel any smart offset
            self.events.add(EventName.corridorViolation)

        # ... rest of control logic ...
    ```
  - **Safety Event:** Add `EventName.corridorViolation` to alert driver

- [ ] **Task 5.3:** Unit tests for corridor validation
  - **File:** `selfdrive/controls/lib/test/test_corridor_validator.py` (new file)
  - **Tests:**
    ```python
    def test_trajectory_within_corridor():
      """Valid trajectory should pass validation."""
      traj = create_mock_trajectory(y_values=[0.5, 0.6, 0.7])  # Slight left drift
      left_boundary = np.full(33, 2.0)  # 2m left limit
      right_boundary = np.full(33, -2.0)  # 2m right limit

      is_valid, reason = validate_trajectory_in_corridor(traj, left_boundary, right_boundary, 0.9)

      assert is_valid
      assert "within corridor" in reason.lower()

    def test_trajectory_exits_left_corridor():
      """Trajectory exiting left should fail validation."""
      traj = create_mock_trajectory(y_values=[0.5, 1.5, 2.8])  # Exits left at 2.8m
      left_boundary = np.full(33, 2.5)  # 2.5m left limit
      right_boundary = np.full(33, -2.5)

      is_valid, reason = validate_trajectory_in_corridor(traj, left_boundary, right_boundary, 0.9)

      assert not is_valid
      assert "exits left corridor" in reason.lower()

    def test_low_confidence_skips_validation():
      """Low corridor confidence should skip validation."""
      traj = create_mock_trajectory(y_values=[5.0, 10.0, 15.0])  # Way outside corridor
      left_boundary = np.full(33, 2.0)
      right_boundary = np.full(33, -2.0)

      is_valid, reason = validate_trajectory_in_corridor(traj, left_boundary, right_boundary, 0.3)

      assert is_valid  # Skipped due to low confidence
      assert "low corridor confidence" in reason.lower()
    ```
  - **Run:** `pytest selfdrive/controls/lib/test/test_corridor_validator.py -v`

**Success Criteria:**
- ✅ Corridor violations detected and logged
- ✅ Safety override applied (lateral offset canceled)
- ✅ Driver alerted via event system
- ✅ Unit tests pass with 100% coverage (safety-critical)
- ✅ No false positives in normal driving (route replay validation)

**Rollback Plan:** Disable corridor validation, use existing safety checks only.

---

### Phase 6: Vision Cross-Validation (Future Enhancement)
**Goal:** Compare stereo geometry with vision model for anomaly detection
**Duration:** 3-4 days
**Status:** 🔵 FUTURE (nice-to-have, not critical path)

**Tasks:**
- [ ] **Task 6.1:** Implement vision agreement scoring
  - **File:** `selfdrive/groundd/vision_validator.py` (new module)
  - **Function:**
    ```python
    def compute_vision_agreement(
      stereo_edges: List[XYZTData],
      vision_edges: List[XYZTData]
    ) -> Tuple[float, List[str]]:
      """
      Compare stereo-detected road edges with vision model edges.

      Returns:
        agreement_score: 0.0 (total mismatch) to 1.0 (perfect match)
        anomalies: List of detected issues
      """
      if not vision_edges or not stereo_edges:
        return 0.0, ["missing_data"]

      anomalies = []
      diffs = []

      # Compare at key distances (10m, 30m, 50m)
      key_indices = [4, 10, 15]  # Indices in X_IDXS

      for idx in key_indices:
        stereo_left = stereo_edges[0].y[idx]
        vision_left = vision_edges[0].y[idx]

        diff = abs(stereo_left - vision_left)
        diffs.append(diff)

        if diff > 0.5:  # >0.5m mismatch
          anomalies.append(f"position_mismatch_at_{idx}_points_{diff:.2f}m")

      # Agreement score: exponential decay with distance
      agreement = np.mean([np.exp(-d / 0.3) for d in diffs])

      return agreement, anomalies
    ```

- [ ] **Task 6.2:** Integrate into groundd
  - **File:** `selfdrive/groundd/controller.py`
  - **Changes:** Add vision validation in `update()`, publish in `roadGeometry.visionAgreement`

- [ ] **Task 6.3:** Add alerting for persistent disagreement
  - **File:** `selfdrive/controls/controlsd.py`
  - **Logic:** If `visionAgreement < 0.5` for >10 seconds → alert driver (possible calibration issue)

**Success Criteria:**
- ✅ Vision agreement score computed correctly
- ✅ Anomaly detection flags calibration issues
- ✅ Driver alerted on persistent disagreement

---

## Testing Strategy

### Unit Tests (Per-Module)
- **stereod:** Segmentation mask serialization round-trip
- **groundd:** Road edge extraction, 3D projection, XYZTData conversion
- **pathd:** Corridor fusion logic, source priority
- **controlsd:** Corridor validation, safety overrides

**Target Coverage:** >90% for new code

### Integration Tests (Cross-Module)
- **Message flow:** stereod → groundd → pathd → controlsd
- **Graceful degradation:** Disable each sensor, verify fallback behavior
- **Performance:** End-to-end latency <30ms (95th percentile)

### Route Replay Tests
- **Scenarios:**
  - Highway with clear markings (baseline performance)
  - Urban with faded lane lines (segmentation should help)
  - Dirt roads without markings (edge detection only)
  - Night driving (low visibility)
  - Construction zones (cones, barriers)

**Metrics:**
- Lane keeping error (RMSE)
- Road departure rate (per 100km)
- Corridor validation false positive rate

### Safety Validation (ISO 26262)
- **Fault injection:** Simulate sensor failures, verify graceful degradation
- **Boundary testing:** Extreme corridor widths, missing data
- **Regression suite:** Ensure no existing safety tests fail

---

## Performance Monitoring

### Key Metrics

| Metric | Target | Measurement Method |
|--------|--------|-------------------|
| Stereod seg mask publish latency | <2ms | Timestamp delta |
| Groundd edge extraction time | <10ms | Function profiler |
| Pathd corridor fusion time | <5ms | Function profiler |
| Controlsd corridor validation time | <2ms | Function profiler |
| End-to-end added latency | <25ms | Pipeline timestamp tracking |
| CPU usage (groundd) | <20% | `top` monitoring |
| Memory footprint (new allocations) | <5 MB | Memory profiler |

### Continuous Monitoring
- Add `cloudlog.debug` timing statements at each phase
- Log to `/data/media/0/groundd_performance.csv` for offline analysis
- Alert if any metric exceeds target by 50%

---

## Rollout & Deployment

### Phased Rollout Plan

**Week 1-2:** Phase 1 (Foundation)
- Enable segmentation mask publishing in stereod
- Verify groundd receives data
- **Gate:** `Params().get_bool("EnableRoadGeometryPhase1")`

**Week 3-4:** Phase 2-3 (Geometry Extraction + Publishing)
- Enable road edge extraction in groundd
- Publish `roadGeometry` field
- **Gate:** `Params().get_bool("EnableRoadGeometryPhase2")`

**Week 5-6:** Phase 4-5 (Planning + Control Integration)
- Enable corridor fusion in pathd
- Enable corridor validation in controlsd
- **Gate:** `Params().get_bool("EnableRoadGeometryPhase3")`

**Week 7+:** Phase 6 (Vision Validation - Future)
- Enable vision cross-validation
- Add anomaly alerting
- **Gate:** `Params().get_bool("EnableVisionValidation")`

### Feature Gates (Params)
All features default to **disabled** for safety. Enable incrementally:

```python
# Phase 1
Params().put_bool("EnableRoadGeometryPhase1", False)  # Seg mask publishing

# Phase 2
Params().put_bool("EnableRoadGeometryPhase2", False)  # Edge extraction

# Phase 3 (Production)
Params().put_bool("EnableRoadGeometryPhase3", False)  # Full integration

# Phase 4 (Future)
Params().put_bool("EnableVisionValidation", False)   # Cross-validation
```

### Validation Before Production
- [ ] 100+ hours route replay with no regressions
- [ ] Safety test suite 100% pass rate
- [ ] Field testing in Thailand roads (diverse conditions)
- [ ] Performance benchmarks within targets
- [ ] Code review approval from 2+ senior engineers

---

## Risk Mitigation

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| PP-LiteSeg fails on Thailand roads | High | High | Prioritize road edge detection (works without markings) |
| CPU overhead slows control loop | Medium | High | Profile hotspots, optimize critical paths, reduce resolution if needed |
| Vision-stereo mismatch confuses planning | Medium | Medium | Use confidence-weighted fusion, flag anomalies, fall back to vision-only |
| Calibration drift causes 3D errors | Low | High | Monitor vision agreement, alert on persistent disagreement |
| Message bandwidth exceeds limits | Low | Medium | Use RLE compression for masks, reduce publishing rate if needed |
| Downstream consumers crash on new schema | Low | High | Add backward compatibility checks, extensive integration testing |

---

## Success Criteria (Overall)

**Phase 1-3 (MVP):**
- ✅ Road edges extracted from PP-LiteSeg + stereo depth
- ✅ Published in `groundObjects.roadGeometry` (XYZTData format)
- ✅ No NPU overhead (0.0 TOPS added)
- ✅ CPU overhead <20% in groundd
- ✅ No safety regressions

**Phase 4-5 (Production):**
- ✅ Corridor boundaries fused in pathd (vision + stereo + seg)
- ✅ Trajectory planning respects corridor limits
- ✅ Control validates trajectory stays in corridor
- ✅ Graceful degradation on sensor failures
- ✅ 10%+ improvement in lane keeping accuracy (degraded markings)
- ✅ Zero increase in false positive road departures

**Phase 6 (Future):**
- ✅ Vision-stereo cross-validation operational
- ✅ Anomaly detection flags calibration issues
- ✅ Driver alerted on persistent disagreement

---

## Conclusion

This implementation plan provides a **phased, testable, and resource-efficient** strategy for integrating PP-LiteSeg road segmentation into the EnhancedOpenPilot control system.

**Key Strengths:**
1. **Clean module boundaries:** Perception → Geometry → Planning → Control
2. **Professional patterns:** Strategy selection, confidence weighting, graceful degradation
3. **Resource-conscious:** Zero NPU overhead, <20% CPU added, <5 MB memory
4. **Safety-first:** ISO 26262 compliance, extensive validation, rollback points
5. **Incremental:** Each phase delivers value, can stop at any stage

**Recommendation:** Begin Phase 1 implementation immediately. Low risk, high value, clear rollback.

---

**Next Steps:**
1. Review this plan with team
2. Approve cereal schema changes (Phase 1, 3, 4)
3. Assign tasks to engineers
4. Create GitHub project board for tracking
5. Begin Phase 1 implementation

**Document Status:** Ready for Implementation ✅
**Owner:** Engineering Team
**Target Completion:** 6-8 weeks (all phases)
