# Refactor Plan: Move Line Detection to groundd

## Problem Statement

**Current architecture (WRONG)**:
- `lined` is a separate daemon for line detection
- Lines (stop lines, lane lines) are static ground objects
- Violates architectural principle: groundd handles ALL static ground objects

**Correct architecture**:
- Lines should be detected and published by `groundd`
- `groundObjects.roadGeometry` already has fields for lane lines and road edges
- PP-LiteSeg boundaries can provide road edges (compare with modelV2.roadEdges)

## Current State

### groundd responsibilities (cereal/log.capnp)
```capnp
struct GroundObjects {
  objects @2 :List(GroundObject);      # Potholes, traffic lights, etc.
  roadSurface @3 :RoadSurface;         # Surface quality
  roadGeometry @4 :RoadGeometry;       # ✅ Lines should go here!

  struct RoadGeometry {
    roadEdges @0 :List(XYZTData);        # [left, right] boundaries
    roadEdgeConfidence @1 :Float32;

    laneLines @2 :List(XYZTData);        # [left, right] lane lines
    laneLineConfidence @3 :List(Float32);

    detectionSource @4 :DetectionSource; # segmentation/depth/hybrid
  }
}
```

### lined daemon (WRONG - separate daemon)
```capnp
struct LineObjects {
  stopLines @4 :List(StopLine);        # Stop lines for TLSC
  laneLines @5 :List(XYZTData);        # Lane lines
  laneLinesProb @6 :List(Float32);
}
```

## Refactoring Strategy

### 1. Add Stop Lines to RoadGeometry

**cereal/log.capnp changes**:
```capnp
struct RoadGeometry {
  # Road edges (from PP-LiteSeg boundaries)
  roadEdges @0 :List(XYZTData);        # [left, right] boundaries
  roadEdgeConfidence @1 :Float32;

  # Lane lines (from Hough + polynomial)
  laneLines @2 :List(XYZTData);        # [left, right] lane lines
  laneLineConfidence @3 :List(Float32);

  # Stop lines (from Hough horizontal lines)
  stopLines @7 :List(StopLine);        # NEW: Stop lines for TLSC

  # Metadata
  detectionSource @4 :DetectionSource;
  validRange @5 :Float32;
  visionAgreement @6 :Float32;
}

struct StopLine {
  # 2D line geometry (pixel coordinates)
  x1 @0 :Int32; y1 @1 :Int32;
  x2 @2 :Int32; y2 @3 :Int32;
  length @4 :Float32;
  prob @5 :Float32;

  # 3D position (meters in vehicle frame)
  distance @6 :Float32;         # Forward distance to line
  lateralOffset @7 :Float32;    # Lateral offset from center

  trackId @8 :UInt64;            # Persistent tracking
}
```

### 2. Move Line Detection to groundd

**File moves**:
```bash
# Move line detection modules into groundd
selfdrive/controls/lib/unified_line_detector.py → selfdrive/groundd/line_detector.py
selfdrive/lined/controller.py → selfdrive/groundd/line_controller.py

# Remove lined daemon entirely
rm -rf selfdrive/lined/
```

**groundd/controller.py integration**:
```python
from openpilot.selfdrive.groundd.line_detector import UnifiedLineDetector
from openpilot.selfdrive.groundd.line_controller import LineController

class GroundController:
  def __init__(self):
    # Existing groundd components
    self.traffic_light_classifier = TrafficLightClassifier(cfg)
    self.pp_liteseg = PPLiteSegRKNN(...)

    # NEW: Line detection
    self.line_controller = LineController()
    self.line_detector = UnifiedLineDetector()
```

### 3. Integrate Line Detection in groundd Pipeline

**groundd.py main loop**:
```python
def run(self):
  while True:
    self.sm.update(0)

    # Get stereo data (left rectified + depth)
    left_frame, depth_map = self._get_stereo_data()

    # 1. Detect static objects (existing)
    static_objs = filter_static_objects(self.sm['stereoObjects'])

    # 2. Classify traffic lights (existing)
    self.controller.classify_traffic_lights(left_frame, static_objs)

    # 3. Run PP-LiteSeg segmentation (existing)
    seg_mask = self.controller.segment_road(left_frame)

    # 4. Extract road edges from PP-LiteSeg boundaries (NEW)
    road_edges = extract_road_edges(seg_mask, depth_map)

    # 5. Detect lane lines + stop lines (NEW)
    line_result = self.controller.detect_lines(left_frame, depth_map)

    # Publish groundObjects with ALL ground geometry
    self._publish_ground_objects(
      static_objs,
      road_edges,
      line_result.lane_lines,
      line_result.stop_lines
    )
```

### 4. Road Edge Extraction from PP-LiteSeg

**Already implemented in ground_geometry.py**:
```python
def extract_road_edges(seg_mask, depth_map):
  """
  Extract left/right road edges from PP-LiteSeg boundaries.

  Process:
  1. Find leftmost/rightmost road pixels (class 0) at each distance
  2. Project to 3D using depth map
  3. Return 33-point curves (compatible with modelV2.roadEdges)
  """
  # For each of 33 distances (X_IDXS)
  for distance in X_IDXS:
    # Find road boundary pixels at this distance
    left_edge_pixel = find_leftmost_road_pixel(seg_mask, distance)
    right_edge_pixel = find_rightmost_road_pixel(seg_mask, distance)

    # Project to 3D
    left_3d = project_to_world(left_edge_pixel, depth_map)
    right_3d = project_to_world(right_edge_pixel, depth_map)

    left_edges.append(left_3d)
    right_edges.append(right_3d)

  return left_edges, right_edges
```

**Benefits**:
- ✅ Uses PP-LiteSeg boundaries (already running in groundd)
- ✅ No extra CPU cost (reuse segmentation mask)
- ✅ Compatible with modelV2.roadEdges (33 points, XYZTData)
- ✅ Can cross-check: `groundd.roadEdges` vs `modelV2.roadEdges`

### 5. Lane Line Detection (Hough + Polynomial)

**Use existing unified_line_detector.py**:
```python
# Detect ALL lines once (Hough transform)
result = self.line_detector.detect_lines(left_frame)

# Separate by type
stop_lines = result.horizontal_lines    # 0-10° angle
lane_lines = result.vertical_lines + result.diagonal_lines  # 45-90°

# Fit polynomials to lane lines (modelV2 compatible)
left_lane, right_lane = self.line_controller.fit_lane_polynomials(
  lane_lines, left_frame, depth_map
)

# Project stop lines to 3D (distance for TLSC)
for stop_line in stop_lines:
  stop_line.distance = depth_map[stop_line.center_y, stop_line.center_x]
```

### 6. Publishing

**groundd publishes ONE message with everything**:
```python
def _publish_ground_objects(self, static_objs, road_edges, lane_lines, stop_lines):
  msg = messaging.new_message('groundObjects')

  # Static objects (potholes, traffic lights, etc.)
  msg.groundObjects.objects = static_objs

  # Road geometry (NEW: complete ground geometry)
  geom = msg.groundObjects.roadGeometry

  # Road edges from PP-LiteSeg boundaries
  geom.roadEdges = [left_edge, right_edge]  # XYZTData format
  geom.roadEdgeConfidence = compute_edge_confidence(seg_mask)

  # Lane lines from Hough + polynomial
  geom.laneLines = [left_lane, right_lane]  # XYZTData format
  geom.laneLineConfidence = [left_prob, right_prob]

  # Stop lines from Hough horizontal lines
  geom.stopLines = stop_lines  # StopLine structs

  # Detection source
  geom.detectionSource = log.GroundObjects.RoadGeometry.DetectionSource.hybrid

  self.pm.send('groundObjects', msg)
```

## Benefits of Refactoring

### 1. Architectural Consistency
- ✅ groundd handles ALL static ground objects (including lines)
- ✅ No separate daemon for lines
- ✅ Single source of truth for ground geometry

### 2. CPU Efficiency
- ✅ Reuse PP-LiteSeg segmentation (already running in groundd)
- ✅ Reuse stereo depth map (already accessed by groundd)
- ✅ Reuse VisionIPC connection (already open in groundd)
- ✅ No duplicate preprocessing (grayscale, blur, edges)

### 3. Data Consistency
- ✅ All ground geometry in ONE message (groundObjects)
- ✅ Same timestamp for road edges + lane lines + stop lines
- ✅ Consistent coordinate frame

### 4. Cross-Checking with modelV2
```python
# Now we can compare ALL geometry at once:
ground_road_edges = groundObjects.roadGeometry.roadEdges  # [left, right]
model_road_edges = modelV2.roadEdges                     # [left, right]

ground_lane_lines = groundObjects.roadGeometry.laneLines  # [left, right]
model_lane_lines = modelV2.laneLines[1:3]                # [left, right]

# High confidence when ALL agree
if all_geometry_agrees(ground, model):
  steering_confidence = 0.95
  lateral_control_mode = "confident"
```

### 5. PP-LiteSeg Road Edges
- ✅ Already implemented in `ground_geometry.py`
- ✅ Extracts boundaries of segmentation mask (class 0 = road)
- ✅ Projects to 3D using depth map
- ✅ 33 points (compatible with modelV2.roadEdges)
- ✅ Can cross-check with neural network road edges

## Implementation Steps

### Phase 1: Cereal Schema (5 min)
1. Add `stopLines @7 :List(StopLine)` to RoadGeometry
2. Move `StopLine` struct into GroundObjects
3. Rebuild cereal bindings: `scons -u -j$(nproc)`

### Phase 2: Move Code (10 min)
1. Move `unified_line_detector.py` → `groundd/line_detector.py`
2. Move `lined/controller.py` → `groundd/line_controller.py`
3. Update imports in moved files

### Phase 3: Integrate into groundd (20 min)
1. Add `LineController` to `GroundController.__init__()`
2. Call `detect_lines()` in groundd main loop (after PP-LiteSeg)
3. Update `_publish_ground_objects()` to include road geometry

### Phase 4: Enable Road Edge Detection (10 min)
1. Call `extract_road_edges()` with PP-LiteSeg mask
2. Populate `roadGeometry.roadEdges` in publish method
3. Set `detectionSource = hybrid` (segmentation + Hough)

### Phase 5: Update TLSC (5 min)
1. Change TLSC to subscribe to `groundObjects` instead of `lineObjects`
2. Read stop lines from `groundObjects.roadGeometry.stopLines`

### Phase 6: Cleanup (5 min)
1. Remove `selfdrive/lined/` directory
2. Remove `lineObjects` message from cereal schema
3. Update documentation

**Total time**: ~1 hour

## Result

**Before (WRONG)**:
```
stereod → VisionIPC → lined (separate daemon)
                        ↓
                   lineObjects (separate message)
                        ↓
                      TLSC

stereod → VisionIPC → groundd
                        ↓
                   groundObjects (incomplete, no lines)
```

**After (CORRECT)**:
```
stereod → VisionIPC → groundd (single daemon)
                        ↓
                   groundObjects (complete ground geometry)
                        ├─→ roadEdges (PP-LiteSeg boundaries)
                        ├─→ laneLines (Hough + polynomial)
                        └─→ stopLines (Hough horizontal)
                        ↓
                      TLSC + lateral control
```

## Cross-Checking Benefits

**Can now compare ALL ground geometry**:

```python
# Road edges: PP-LiteSeg vs modelV2 neural net
ground_left_edge = groundObjects.roadGeometry.roadEdges[0]
model_left_edge = modelV2.roadEdges[0]

# Lane lines: Hough+poly vs modelV2 neural net
ground_left_lane = groundObjects.roadGeometry.laneLines[0]
model_left_lane = modelV2.laneLines[1]

# High confidence when ALL agree
if geometry_agreement(ground, model) > 0.8:
  # Both classical CV and neural net agree
  steering_confidence = "VERY HIGH"
  enable_higher_speed_turns()
else:
  # Disagreement - be careful
  steering_confidence = "LOW"
  reduce_lateral_acceleration()
  alert_driver("Lane detection uncertain")
```

This is the correct architecture! 🎯
