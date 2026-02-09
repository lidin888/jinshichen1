# Convoy Safety Boundaries Implementation

**Status**: 🔴 **NOT IMPLEMENTED** - Critical Safety Gap Identified
**Priority**: 🔥 **HIGH** - Convoy can currently follow lead off-road or into oncoming traffic
**Estimated Effort**: 2-3 days
**Owner**: TBD
**Created**: 2025-11-09

---

## 🚨 Problem Statement

### Current Behavior (DANGEROUS)
Convoy mode blindly follows lead vehicle's lateral position without any awareness of:
- ❌ Lane boundaries (when lane lines exist)
- ❌ Drivable surface boundaries (road edges)
- ❌ Safe lateral limits

**Critical Risk**: If lead car makes a mistake (crosses into oncoming lane, drives onto shoulder, goes off-road), convoy will **blindly follow**.

### Example Dangerous Scenarios

#### Scenario 1: Lead Crosses into Oncoming Lane
```
Highway with lane lines:
├─ Lead car drifts left into oncoming traffic (yRel = +3.0m)
├─ Convoy currently: Blindly follows lead → CRASH! ❌
└─ Convoy should: Constrain to lane boundary, require turn signal ✅
```

#### Scenario 2: Lead Drives Onto Shoulder
```
Rural road without lane lines:
├─ Lead car drives onto dirt shoulder (yRel = -2.5m)
├─ Convoy currently: Follows lead off-road → LOSS OF CONTROL! ❌
└─ Convoy should: Constrain to drivable area from PP-LiteSeg ✅
```

#### Scenario 3: Lead Follows Wrong Path in Construction Zone
```
Construction zone with temporary lanes:
├─ Lead car follows wrong temporary lane into barriers
├─ Convoy currently: Follows lead → COLLISION! ❌
└─ Convoy should: Use drivable area detection, not blind following ✅
```

---

## ✅ Proposed Solution

### Two-Mode Safety System

#### Mode 1: Roads WITH Lane Lines (Priority)
```
Data source: modelV2.laneLines
├─ Extract left/right lane boundaries
├─ Constrain convoy offset within lane width
├─ Require turn signal when crossing lane line
├─ Standard lane change safety gating
└─ Higher confidence (precise boundaries)
```

#### Mode 2: Roads WITHOUT Lane Lines (Fallback)
```
Data source: groundSegmentation (PP-LiteSeg from groundd)
├─ Extract drivable area edges (road vs non-road)
├─ Constrain convoy offset within drivable surface
├─ Require driver torque for large lateral movements
├─ Prevent off-road following
└─ Lower confidence (segmentation-based)
```

---

## 🔍 Important: Vision Pipeline Clarification

### EnhancedOpenPilot has TWO Vision Pipelines

#### Pipeline 1: Stock Openpilot (modelV2)
```
camerad → model.onnx → modelV2 message
├─ Lane lines (laneLines)
├─ Lead detection (leadsV3)
├─ Path prediction (position)
└─ Road edges (roadEdges)
```
**Used by**: controlsd, lateral_planner, longitudinal_planner
**Status**: ✅ Running in parallel with stereod

#### Pipeline 2: EnhancedOpenPilot Multi-Camera (stereod/gridd)
```
stereod (YOLOv8n-seg) → stereoObjects → trackd → trackedObjects
leftd (YOLOv8n-seg) → leftObjects ↗
rightd (YOLOv8n-seg) → rightObjects ↗
                              ↓
                           gridd → occupancyGrid
                              ↓
                           pathd (convoy, collision avoidance)
```
**Used by**: pathd (convoy, emergency braking), gridd (obstacle fusion)
**Status**: ✅ Active - provides 360° multi-camera object detection

### For Convoy Safety Boundaries

**We use BOTH pipelines**:
1. ✅ **modelV2.laneLines** - Stock openpilot lane detection (already working)
2. ✅ **groundd PP-LiteSeg** - Our drivable area segmentation (NEW - to be added)
3. ✅ **trackedObjects** - Our multi-camera object detection (already in convoy)

**Why this is safe**:
- modelV2 runs independently in stock openpilot (always available)
- We don't modify modelV2, just consume its lane line data
- PP-LiteSeg provides fallback when modelV2 lane lines unavailable
- Both pipelines complement each other

---

## 🏗️ Architecture Design

### Data Flow
```
┌─────────────────────────────────────────────────────────────┐
│ INPUTS TO CONVOY SAFETY SYSTEM                              │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│ 1. Lead Vehicle Position (EXISTING)                         │
│    └─ trackedObjects → lead.yRel (target lateral position)  │
│                                                              │
│ 2. Lane Line Detection (EXISTING - stock openpilot)         │
│    └─ modelV2.laneLines[1] (left boundary)                  │
│    └─ modelV2.laneLines[2] (right boundary)                 │
│    NOTE: modelV2 is stock openpilot's vision model          │
│          (NOT our stereod - different pipeline)             │
│                                                              │
│ 3. Drivable Area Segmentation (NEW - from groundd)          │
│    └─ groundSegmentation.roadMask                           │
│    └─ Left edge of drivable area                            │
│    └─ Right edge of drivable area                           │
│                                                              │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ CONVOY SAFETY BOUNDARY CALCULATOR                           │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│ compute_safety_boundaries():                                │
│   1. Try lane lines first (higher precision)                │
│   2. Fallback to drivable area (PP-LiteSeg)                 │
│   3. Conservative defaults if both fail                     │
│                                                              │
│ Returns: SafetyBoundary {                                   │
│   left_limit: float,                                        │
│   right_limit: float,                                       │
│   source: 'lane_lines' | 'drivable_area' | 'default',      │
│   confidence: float                                         │
│ }                                                            │
│                                                              │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ CONVOY OFFSET CONSTRAINT                                    │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│ target_offset = lead.yRel                                   │
│ constrained_offset = clamp(                                 │
│   target_offset,                                            │
│   min=safety_boundary.right_limit,                          │
│   max=safety_boundary.left_limit                            │
│ )                                                            │
│                                                              │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ ADAPTIVE SAFETY GATING                                      │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│ IF boundary_source == 'lane_lines':                         │
│   ├─ Require turn signal when crossing lane boundary       │
│   ├─ Standard blind spot check (side cameras)              │
│   └─ Lane change protocol                                  │
│                                                              │
│ ELSE IF boundary_source == 'drivable_area':                 │
│   ├─ Require driver torque for large movements (>1.0m)     │
│   ├─ Blind spot check (side cameras)                       │
│   └─ Area-based safety protocol                            │
│                                                              │
│ ELSE (default):                                             │
│   ├─ Conservative constraints (±1.5m max)                  │
│   └─ Require both signal AND torque                        │
│                                                              │
└─────────────────────────────────────────────────────────────┘
                            ↓
                    Safe Convoy Offset
```

---

## 📋 Implementation Checklist

### Phase 1: Infrastructure (Day 1)
- [ ] Add `groundSegmentation` message subscription to pathd
- [ ] Create `SafetyBoundary` dataclass
- [ ] Implement `compute_safety_boundaries()` function
- [ ] Implement `_extract_lane_boundaries()` helper
- [ ] Implement `_extract_drivable_boundaries()` helper
- [ ] Add boundary extraction from PP-LiteSeg road mask

### Phase 2: Convoy Integration (Day 2)
- [ ] Update `ConvoyController.__init__()` to track safety boundaries
- [ ] Modify `ConvoyController.update()` to compute boundaries each cycle
- [ ] Add offset constraint logic (clamp within boundaries)
- [ ] Implement adaptive gating (lane vs area based)
- [ ] Update `ConvoyCommand` dataclass with boundary metadata

### Phase 3: Testing & Validation (Day 3)
- [ ] Unit tests for boundary extraction (lane lines)
- [ ] Unit tests for boundary extraction (drivable area)
- [ ] Unit tests for offset constraint logic
- [ ] Integration test: Highway with lane lines
- [ ] Integration test: Rural road without lines
- [ ] Integration test: Lead goes off-road (critical!)
- [ ] Integration test: Construction zone

### Phase 4: Documentation
- [ ] Update pathd README.md
- [ ] Update convoy.py docstrings
- [ ] Add boundary visualization to UI (optional)
- [ ] Create safety validation report

---

## 🔧 Technical Implementation Details

### 1. SafetyBoundary Dataclass

```python
# selfdrive/pathd/convoy.py

from dataclasses import dataclass
from typing import Literal

@dataclass
class SafetyBoundary:
  """
  Lateral safety boundaries for convoy offset constraint.

  Attributes:
    left_limit: Maximum safe left offset in meters (positive)
    right_limit: Maximum safe right offset in meters (negative)
    source: Data source used for boundary detection
    confidence: Confidence in boundary detection (0.0 - 1.0)
  """
  left_limit: float   # meters, positive
  right_limit: float  # meters, negative
  source: Literal['lane_lines', 'drivable_area', 'default']
  confidence: float   # 0.0 - 1.0
```

### 2. Boundary Extraction Functions

```python
def compute_safety_boundaries(
    model_v2,
    ground_segmentation,
    ego_position: float = 0.0
) -> SafetyBoundary:
  """
  Compute safe lateral boundaries for convoy offset.

  Priority:
  1. Lane lines (modelV2.laneLines) - most precise
  2. Drivable area (groundSegmentation.roadMask) - fallback
  3. Conservative defaults - last resort

  Args:
    model_v2: Stock openpilot model output (lane lines)
    ground_segmentation: PP-LiteSeg road segmentation from groundd
    ego_position: Current ego lateral position (default 0.0)

  Returns:
    SafetyBoundary with left/right limits and metadata
  """
  # Try lane lines first (higher precision, higher confidence)
  if model_v2 and hasattr(model_v2, 'laneLines'):
    lane_boundaries = _extract_lane_boundaries(model_v2)
    if lane_boundaries is not None:
      return lane_boundaries

  # Fallback to drivable area from PP-LiteSeg
  if ground_segmentation:
    drivable_boundaries = _extract_drivable_boundaries(ground_segmentation)
    if drivable_boundaries is not None:
      return drivable_boundaries

  # Conservative fallback (no data available)
  return SafetyBoundary(
    left_limit=1.5,
    right_limit=-1.5,
    source='default',
    confidence=0.3
  )


def _extract_lane_boundaries(model_v2) -> Optional[SafetyBoundary]:
  """
  Extract safe boundaries from lane line detections.

  Uses modelV2.laneLines[1] (left) and laneLines[2] (right).
  Adds safety margin (0.3m) to stay inside lane.

  Returns None if lane lines not detected or invalid.
  """
  LANE_MARGIN = 0.3  # Stay 0.3m inside lane boundaries

  try:
    # modelV2.laneLines: [0=left-left, 1=left, 2=right, 3=right-right]
    if len(model_v2.laneLines) < 3:
      return None

    left_line = model_v2.laneLines[1]   # Left boundary of current lane
    right_line = model_v2.laneLines[2]  # Right boundary of current lane

    # Get lane position at ~2s ahead (index 4 of 5s trajectory)
    if not (left_line and hasattr(left_line, 'y') and len(left_line.y) > 4):
      return None
    if not (right_line and hasattr(right_line, 'y') and len(right_line.y) > 4):
      return None

    left_y = left_line.y[4]
    right_y = right_line.y[4]

    if not (math.isfinite(left_y) and math.isfinite(right_y)):
      return None

    # Confidence from lane line probability
    left_prob = getattr(left_line, 'prob', 0.5)
    right_prob = getattr(right_line, 'prob', 0.5)
    confidence = (left_prob + right_prob) / 2.0

    # Only use if both lines have reasonable confidence
    if confidence < 0.4:
      return None

    return SafetyBoundary(
      left_limit=left_y - LANE_MARGIN,
      right_limit=right_y + LANE_MARGIN,
      source='lane_lines',
      confidence=confidence
    )

  except (AttributeError, IndexError, TypeError):
    return None


def _extract_drivable_boundaries(ground_segmentation) -> Optional[SafetyBoundary]:
  """
  Extract safe boundaries from PP-LiteSeg drivable area segmentation.

  Finds left/right edges of road surface from segmentation mask.
  Adds safety margin (0.5m) to stay on drivable surface.

  Returns None if segmentation data invalid or missing.
  """
  DRIVABLE_MARGIN = 0.5  # Stay 0.5m inside drivable area

  try:
    # Check for required fields
    if not hasattr(ground_segmentation, 'roadMask'):
      return None

    road_mask = ground_segmentation.roadMask
    resolution = float(getattr(ground_segmentation, 'resolution', 0.1))
    origin_x = float(getattr(ground_segmentation, 'originX', 0.0))

    if road_mask is None or len(road_mask) == 0:
      return None

    # Find lateral edges of drivable area at 10m ahead
    # (Closer than lane lines for safety on narrow roads)
    TARGET_DISTANCE = 10.0  # meters

    left_edge, right_edge = _find_road_edges_at_distance(
      road_mask,
      TARGET_DISTANCE,
      resolution,
      origin_x
    )

    if left_edge is None or right_edge is None:
      return None

    # Confidence based on segmentation quality
    # (Could be enhanced with segmentation confidence scores)
    confidence = 0.7  # Lower than lane lines

    return SafetyBoundary(
      left_limit=left_edge - DRIVABLE_MARGIN,
      right_limit=right_edge + DRIVABLE_MARGIN,
      source='drivable_area',
      confidence=confidence
    )

  except (AttributeError, TypeError):
    return None


def _find_road_edges_at_distance(
    road_mask: np.ndarray,
    distance: float,
    resolution: float,
    origin_x: float
) -> tuple[Optional[float], Optional[float]]:
  """
  Find left and right edges of drivable road at specified distance.

  Args:
    road_mask: 2D binary mask (height × width) where 1 = road, 0 = non-road
    distance: Target distance ahead in meters
    resolution: Meters per pixel
    origin_x: Lateral origin offset in meters

  Returns:
    (left_edge, right_edge) in meters, or (None, None) if not found
  """
  try:
    # Convert distance to row index
    row_idx = int(distance / resolution)

    if row_idx >= road_mask.shape[0]:
      return None, None

    # Get row at target distance
    row = road_mask[row_idx, :]

    # Find leftmost and rightmost road pixels
    road_pixels = np.where(row == 1)[0]

    if len(road_pixels) == 0:
      return None, None

    left_pixel = road_pixels[0]
    right_pixel = road_pixels[-1]

    # Convert pixel indices to meters (relative to ego)
    width_meters = road_mask.shape[1] * resolution
    left_edge = origin_x + (left_pixel * resolution)
    right_edge = origin_x + (right_pixel * resolution)

    return left_edge, right_edge

  except (IndexError, ValueError):
    return None, None
```

### 3. Convoy Offset Constraint

```python
# ConvoyController.update() modification

def update(...) -> ConvoyCommand:
    # ... existing lead selection code ...

    # NEW: Compute safety boundaries
    safety_boundary = compute_safety_boundaries(
      model_v2=model_v2,
      ground_segmentation=ground_segmentation,
      ego_position=0.0
    )

    # Calculate target offset from lead
    if active:
      target_offset = lead_y if lead_y is not None else 0.0

      # CRITICAL: Constrain offset within safety boundaries
      constrained_offset = max(
        safety_boundary.right_limit,
        min(target_offset, safety_boundary.left_limit)
      )

      # Apply rate limiting to constrained offset
      self._rate_limit_offset(constrained_offset, dt)
    else:
      self._rate_limit_offset(0.0, dt)

    # ... rest of existing code ...
```

### 4. Adaptive Safety Gating

```python
# Update lane change gating based on boundary source

if active and hint in ('followLeft', 'followRight'):
    direction = 'left' if hint == 'followLeft' else 'right'

    # Adaptive gating based on boundary source
    if safety_boundary.source == 'lane_lines':
        # Lane-based gating: require turn signal when crossing lane boundary
        crossing_threshold = abs(safety_boundary.left_limit) * 0.8
        crossing_lane = abs(self._current_offset) > crossing_threshold
        requires_signal = crossing_lane

    elif safety_boundary.source == 'drivable_area':
        # Area-based gating: require driver torque for large movements
        large_movement = abs(self._current_offset) > 1.0
        requires_torque = large_movement
        requires_signal = False  # No lane lines, no signal requirement

    else:  # default
        # Conservative: require both signal AND torque
        requires_signal = True
        requires_torque = True

    # Standard blind spot check (always required)
    gate = evaluate_lane_change_gate(
      direction=direction,
      car_state=car_state,
      tracked_objects=tracked_objects,
      predicted_objects=None,
      ego_velocity=ego_velocity,
    )

    # Combine adaptive requirements with standard gate
    gate.requires_signal = requires_signal or gate.requires_signal
    gate.requires_torque = requires_torque or gate.requires_torque
```

---

## 🧪 Test Cases

### Test 1: Lane Lines - Normal Following
```python
def test_convoy_lane_boundaries_normal():
    """Lead stays within lane, convoy follows normally."""
    model_v2 = create_lane_lines(left=1.8, right=-1.8)
    lead = create_lead(y_rel=0.5)  # Slightly left of center

    boundary = compute_safety_boundaries(model_v2, None)

    assert boundary.source == 'lane_lines'
    assert boundary.left_limit ≈ 1.5  # 1.8 - 0.3 margin
    assert boundary.right_limit ≈ -1.5

    # Target offset within lane
    constrained = constrain_offset(lead.yRel, boundary)
    assert constrained == 0.5  # No constraint needed
```

### Test 2: Lane Lines - Lead Crosses Into Adjacent Lane
```python
def test_convoy_lane_boundaries_prevent_crossing():
    """Lead crosses into adjacent lane, convoy constrained to lane boundary."""
    model_v2 = create_lane_lines(left=1.8, right=-1.8)
    lead = create_lead(y_rel=3.0)  # Far left, in adjacent lane!

    boundary = compute_safety_boundaries(model_v2, None)

    # Constrain offset to lane boundary
    constrained = constrain_offset(lead.yRel, boundary)
    assert constrained == 1.5  # Clamped to left_limit
    assert constrained < lead.yRel  # NOT following lead blindly!
```

### Test 3: Drivable Area - Narrow Road
```python
def test_convoy_drivable_area_narrow_road():
    """Narrow road without lane lines, use drivable area."""
    ground_seg = create_segmentation(
      road_mask=narrow_road_mask,  # 2.5m wide
      resolution=0.1
    )
    lead = create_lead(y_rel=1.0)

    boundary = compute_safety_boundaries(None, ground_seg)

    assert boundary.source == 'drivable_area'
    assert boundary.left_limit ≈ 0.75  # (1.25 - 0.5 margin)
    assert boundary.right_limit ≈ -0.75

    # Lead position valid
    constrained = constrain_offset(lead.yRel, boundary)
    assert constrained == 0.75  # Clamped to drivable area edge
```

### Test 4: Drivable Area - Lead Goes Off-Road (CRITICAL)
```python
def test_convoy_prevent_off_road_following():
    """Lead drives onto shoulder, convoy DOES NOT follow."""
    ground_seg = create_segmentation(
      road_mask=road_with_shoulder_mask,
      resolution=0.1
    )
    lead = create_lead(y_rel=-2.5)  # Off-road on right shoulder!

    boundary = compute_safety_boundaries(None, ground_seg)

    assert boundary.source == 'drivable_area'
    assert boundary.right_limit ≈ -1.0

    # CRITICAL: Convoy stays on road, does NOT follow lead
    constrained = constrain_offset(lead.yRel, boundary)
    assert constrained == -1.0  # Clamped to road edge
    assert constrained > lead.yRel  # Prevented off-road following!
```

### Test 5: Fallback to Conservative Defaults
```python
def test_convoy_fallback_conservative():
    """No lane lines, no segmentation → conservative defaults."""
    boundary = compute_safety_boundaries(None, None)

    assert boundary.source == 'default'
    assert boundary.left_limit == 1.5
    assert boundary.right_limit == -1.5
    assert boundary.confidence == 0.3
```

---

## 📊 Expected Behavior Changes

### Before Implementation
| Scenario | Current Behavior | Risk Level |
|----------|-----------------|------------|
| Lead crosses into oncoming lane | Blindly follows | 🔴 **CRITICAL** |
| Lead drives onto shoulder | Blindly follows | 🔴 **CRITICAL** |
| Lead follows wrong path in construction | Blindly follows | 🟠 **HIGH** |
| Narrow road without lines | Unconstrained following | 🟡 **MEDIUM** |

### After Implementation
| Scenario | New Behavior | Risk Level |
|----------|-------------|------------|
| Lead crosses into oncoming lane | Constrained to lane boundary, requires turn signal | 🟢 **LOW** |
| Lead drives onto shoulder | Constrained to drivable area, stays on road | 🟢 **LOW** |
| Lead follows wrong path in construction | Constrained to drivable area detection | 🟡 **MEDIUM** |
| Narrow road without lines | Constrained to PP-LiteSeg drivable area | 🟢 **LOW** |

---

## 🚀 Deployment Plan

### Pre-Deployment
1. Complete all unit tests
2. Run integration tests on test routes
3. Verify PP-LiteSeg groundd integration
4. Code review
5. Safety validation

### Deployment
1. Merge to dev/main
2. Deploy to test vehicle
3. Real-world validation (highway + rural roads)
4. Monitor for edge cases
5. Iterate based on findings

### Post-Deployment
1. Collect telemetry on boundary source usage
2. Monitor constraint activation frequency
3. Validate safety improvements
4. Document lessons learned

---

## 📝 Open Questions

1. **PP-LiteSeg Message Format**: What is the exact cereal message structure for groundSegmentation?
   - Need to verify: roadMask format, resolution, origin coordinates
   - Action: Review groundd output schema

2. **Boundary Confidence Thresholds**: What confidence levels require fallback?
   - Lane lines: confidence < 0.4 → fallback to drivable area?
   - Drivable area: confidence < 0.5 → fallback to conservative defaults?
   - Action: Determine through testing

3. **Rate Limiting Interaction**: How do safety boundaries interact with existing offset rate limiting?
   - Current: OFFSET_RATE = 0.45 m/s
   - Should boundary changes also be rate-limited?
   - Action: Design decision needed

4. **UI Feedback**: Should driver see boundary visualization?
   - Show lane boundaries on screen?
   - Show drivable area overlay?
   - Action: UX design consideration

---

## 🔗 Related Documents

- `selfdrive/pathd/README.md` - pathd architecture
- `selfdrive/pathd/convoy.py` - Convoy controller implementation
- `selfdrive/groundd/README.md` - PP-LiteSeg segmentation
- `docs/CONVOY_SAFETY_BOUNDARIES.md` - This document

---

## 📅 Timeline

| Phase | Duration | Target Completion |
|-------|----------|------------------|
| Phase 1: Infrastructure | 1 day | TBD |
| Phase 2: Integration | 1 day | TBD |
| Phase 3: Testing | 1 day | TBD |
| Phase 4: Documentation | 0.5 day | TBD |
| **Total** | **3.5 days** | **TBD** |

---

## ✅ Acceptance Criteria

- [ ] Convoy respects lane boundaries when lane lines detected
- [ ] Convoy respects drivable area when no lane lines
- [ ] Convoy DOES NOT follow lead off-road
- [ ] Convoy DOES NOT cross into oncoming lane without turn signal
- [ ] All unit tests pass
- [ ] All integration tests pass
- [ ] Real-world validation complete
- [ ] Documentation updated
- [ ] Code reviewed and approved

---

**Last Updated**: 2025-11-09
**Status**: 🔴 Planning Phase - Implementation Not Started
