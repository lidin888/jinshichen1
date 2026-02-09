# groundd Line Detection Refactor - Current Status

**Date**: 2025-11-09
**Status**: 🚧 In Progress (Phase 3)

## Completed

### ✅ Phase 1: Cereal Schema Updates (DONE)
- [x] Added `stopLines @7 :List(StopLine)` to `RoadGeometry` struct
- [x] Moved `StopLine` struct into `RoadGeometry`
- [x] Updated `DetectionSource` enum to include "hybrid" (segmentation + depth fusion + Hough)
- [x] Rebuilt cereal bindings: `scons -u -j$(nproc)` ✅

### ✅ Phase 2: Move Line Detection Code (DONE)
- [x] Moved `selfdrive/controls/lib/unified_line_detector.py` → `selfdrive/groundd/line_detector.py`
- [x] Moved `selfdrive/lined/controller.py` → `selfdrive/groundd/line_controller.py`
- [x] Updated imports in `line_detector.py` (removed old header, updated docs)
- [x] Updated imports in `line_controller.py` (changed to `from openpilot.selfdrive.groundd.line_detector`)

### ✅ Phase 3: Integrate into groundd Controller (PARTIAL)
- [x] Added imports for `UnifiedLineDetector`, `LineController`, `LaneLineData` in `controller.py`
- [x] Added `self.line_controller = None` to `GroundController.__init__()`
- [x] Added line controller initialization in `_initialize_models()`
- [ ] **TODO**: Add `detect_lines()` method to `GroundController`
- [ ] **TODO**: Add `extract_road_edges_from_segmentation()` method
- [ ] **TODO**: Wire up in groundd main loop

## Next Steps

### Phase 3 (Remaining): Add Detection Methods

Add these methods to `GroundController` (after `classify_traffic_lights` at line 552):

```python
def detect_lines(self, frame: np.ndarray, depth_map: Optional[np.ndarray] = None):
    """
    Detect stop lines and lane lines from camera frame.

    Returns:
        Tuple of (stop_lines, lane_lines_left, lane_lines_right)
    """
    if self.line_controller is None:
        return [], None, None

    try:
        # Run line detection (Hough + polynomial)
        result = self.line_controller.detect_lines(frame, depth_map)

        # Get stop lines (horizontal, 0-10°)
        stop_lines = self.line_controller.detector.filter_stop_lines(
            result.horizontal_lines,
            frame.shape[1]
        )

        # Get lane lines (polynomial fits)
        left_lane = self.line_controller.left_lane
        right_lane = self.line_controller.right_lane

        return stop_lines, left_lane, right_lane

    except Exception as e:
        logger.error(f"Line detection failed: {e}")
        return [], None, None

def extract_road_edges(self, seg_mask: np.ndarray, depth_map: np.ndarray):
    """
    Extract road edges from PP-LiteSeg segmentation mask boundaries.

    Process:
    1. Find leftmost/rightmost road pixels at each distance
    2. Fit polynomial curves (like lane lines!)
    3. Resample to 33 points (XYZTData format, compatible with modelV2.roadEdges)

    This makes road edges smooth curves instead of discrete points,
    enabling better comparison with modelV2.roadEdges.

    Returns:
        Tuple of (left_edge, right_edge) as 33-point XYZTData arrays
    """
    if seg_mask is None:
        return None, None

    try:
        from openpilot.selfdrive.groundd.ground_geometry import extract_road_edges

        # Extract boundary points from segmentation
        # Returns 33×3 arrays [x, y, z] at each distance
        left_edge, right_edge = extract_road_edges(
            seg_mask,
            depth_map,
            include_sidewalk=False
        )

        # Already returns 33 points in XYZTData-compatible format
        # ground_geometry.extract_road_edges() handles:
        # - Finding leftmost/rightmost road pixels
        # - Projecting to 3D using depth map
        # - Sampling at ModelConstants.X_IDXS distances

        return left_edge, right_edge

    except Exception as e:
        logger.error(f"Road edge extraction failed: {e}")
        return None, None
```

## User Insight: Polynomial Road Edges

**Question**: Should road edges be polynomial curves (like lane lines)?

**Answer**: YES! This is the right approach:

1. **PP-LiteSeg gives discrete boundary points** - leftmost/rightmost road pixels at each row
2. **Polynomial fitting smooths the curve** - removes noise from segmentation
3. **Compatible with modelV2.roadEdges** - both are 33-point curves
4. **Enables cross-checking** - can compare classical (PP-LiteSeg) vs neural (modelV2)

### Implementation Strategy

The existing `ground_geometry.extract_road_edges()` already:
- Samples 33 points at fixed distances (ModelConstants.X_IDXS)
- Projects to 3D using depth map
- Returns XYZTData-compatible format

**Enhancement**: Add polynomial fitting for smoother edges:

```python
def extract_road_edges_with_polynomial(seg_mask, depth_map):
    """
    Extract road edges and fit polynomial curves.

    Process:
    1. Find all road boundary pixels (leftmost/rightmost at each row)
    2. Fit 2nd-degree polynomial through boundary points
    3. Resample to 33 points (ModelConstants.X_IDXS)
    4. Project to 3D using depth map

    Same approach as lane lines - polynomial for smoothness!
    """
    h, w = seg_mask.shape
    road_mask = (seg_mask == 0)  # Class 0 = road

    # Collect all boundary points
    left_boundary_points = []
    right_boundary_points = []

    for y in range(h):
        road_pixels = np.where(road_mask[y, :])[0]
        if len(road_pixels) > 0:
            left_boundary_points.append((road_pixels[0], y))    # Leftmost
            right_boundary_points.append((road_pixels[-1], y))  # Rightmost

    # Fit polynomials (x = a*y² + b*y + c)
    left_xs = np.array([p[0] for p in left_boundary_points])
    left_ys = np.array([p[1] for p in left_boundary_points])
    left_poly = np.polyfit(left_ys, left_xs, degree=2)

    right_xs = np.array([p[0] for p in right_boundary_points])
    right_ys = np.array([p[1] for p in right_boundary_points])
    right_poly = np.polyfit(right_ys, right_xs, degree=2)

    # Resample to 33 points (ModelConstants.X_IDXS)
    from openpilot.selfdrive.modeld.constants import ModelConstants

    left_edge_33 = resample_polynomial(left_poly, ModelConstants.X_IDXS, depth_map)
    right_edge_33 = resample_polynomial(right_poly, ModelConstants.X_IDXS, depth_map)

    return left_edge_33, right_edge_33
```

### Phase 4: Update groundd Main Loop

In `groundd.py`, update the main loop (around line 200-300) to:

1. Get stereo data (left rectified + depth) - **already done via VisionIPC**
2. Run PP-LiteSeg segmentation - **already done**
3. **NEW**: Extract road edges from PP-LiteSeg mask
4. **NEW**: Detect lines (stop + lane)
5. Publish all ground geometry together

```python
# In groundd.py run() method:
def run(self):
    while True:
        self.rk.keep_time()
        self.sm.update(0)

        # ... existing code ...

        # Get stereo data
        left_frame, depth_map = self._get_stereo_data()  # Already implemented

        # Run PP-LiteSeg segmentation (existing)
        seg_mask = None
        if self.controller.pp_liteseg_runner:
            seg_mask = self.controller.pp_liteseg_runner.infer(left_frame)

        # NEW: Extract road edges from PP-LiteSeg boundaries
        road_edges = None
        if seg_mask is not None:
            left_edge, right_edge = self.controller.extract_road_edges(seg_mask, depth_map)
            if left_edge is not None:
                road_edges = (left_edge, right_edge)

        # NEW: Detect lines (stop + lane)
        stop_lines, left_lane, right_lane = self.controller.detect_lines(left_frame, depth_map)

        # Publish groundObjects with complete road geometry
        self._publish_ground_objects(
            static_objs,
            road_edges,
            (left_lane, right_lane),
            stop_lines
        )
```

### Phase 5: Update Publishing Method

Update `_publish_ground_objects()` in `groundd.py` to populate `roadGeometry`:

```python
def _publish_ground_objects(self, static_objs, road_edges, lane_lines, stop_lines):
    msg = messaging.new_message('groundObjects')

    # ... existing object publishing ...

    # NEW: Populate road geometry
    geom = msg.groundObjects.roadGeometry

    # Road edges from PP-LiteSeg
    if road_edges:
        left_edge, right_edge = road_edges
        geom.roadEdges = [
            self._to_xyztdata(left_edge),
            self._to_xyztdata(right_edge)
        ]
        geom.roadEdgeConfidence = 0.85  # High confidence from segmentation

    # Lane lines from Hough + polynomial
    if lane_lines:
        left_lane, right_lane = lane_lines
        if left_lane:
            geom.laneLines.append(self._lane_to_xyztdata(left_lane))
            geom.laneLineConfidence.append(left_lane.prob)
        if right_lane:
            geom.laneLines.append(self._lane_to_xyztdata(right_lane))
            geom.laneLineConfidence.append(right_lane.prob)

    # Stop lines from Hough
    if stop_lines:
        stop_list = geom.init('stopLines', len(stop_lines))
        for idx, line in enumerate(stop_lines):
            sl = stop_list[idx]
            sl.x1 = int(line.x1)
            sl.y1 = int(line.y1)
            sl.x2 = int(line.x2)
            sl.y2 = int(line.y2)
            sl.length = float(line.length)
            sl.prob = 1.0
            sl.distance = float(line.distance) if hasattr(line, 'distance') else 0.0
            sl.lateralOffset = float(line.lateral_offset) if hasattr(line, 'lateral_offset') else 0.0
            sl.trackId = 0

    # Set detection source
    geom.detectionSource = log.GroundObjects.RoadGeometry.DetectionSource.hybrid

    self.pm.send('groundObjects', msg)
```

### Phase 6: Update TLSC Integration

In `selfdrive/controls/lib/eop_tlsc_controller.py`:

```python
# Change subscription
self.sm = messaging.SubMaster(['groundObjects', 'carState'])  # was 'lineObjects'

# Update stop line access
if self.sm.updated['groundObjects']:
    stop_lines = self.sm['groundObjects'].roadGeometry.stopLines  # was lineObjects.stopLines
```

### Phase 7: Cleanup

- [ ] Remove `selfdrive/lined/` directory entirely
- [ ] Remove `LineObjects` message from `cereal/log.capnp`
- [ ] Update `.claude/CLAUDE.md` documentation
- [ ] Update tracking doc: `docs/tracking/groundd_line_detection_refactor.md`

## Summary

**What's Done**:
- ✅ Cereal schema updated (stopLines in RoadGeometry)
- ✅ Code moved to groundd
- ✅ Imports updated
- ✅ Line controller initialized in groundd

**What's Left**:
- Add `detect_lines()` and `extract_road_edges()` methods to GroundController
- Wire up in groundd main loop
- Update publishing to populate roadGeometry
- Update TLSC to use groundObjects
- Cleanup lined directory and old schema

**Estimated time remaining**: ~30 minutes
