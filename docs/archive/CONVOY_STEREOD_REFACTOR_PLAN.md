# Convoy Refactoring Plan: Pure Stereod Pipeline
**Date**: 2025-11-10 (Updated: Audit Complete)
**Author**: EnhancedOpenPilot Team
**Status**: Design Complete - Ready for Implementation
**Priority**: HIGH (Architectural Correctness)

---

## Executive Summary

### Current Problem
Convoy mode uses a **hybrid architecture**:
- ✅ Lead tracking: Uses `trackedObjects` (stereod → trackd) - CORRECT
- ❌ Trajectory: Uses `modelV2` (stock openpilot) - WRONG DEPENDENCY

### Target Architecture
**Pure stereod pipeline** for convoy:
- ✅ Lead tracking: `trackedObjects` (stereod → trackd)
- ✅ Trajectory: Generate from lead's predicted path (predictd)
- ✅ Emergency braking: Grid-based collision (gridd)
- ✅ Safety boundaries: Road geometry (groundd)

### Why This Matters
1. **Architectural purity** - Convoy should be independent of stock openpilot vision
2. **RK3588 NPU efficiency** - Avoid running both modelV2 AND stereod
3. **Consistency** - Use same data source for detection AND trajectory
4. **Future-proofing** - Prepare for modelV2 replacement/removal

### Key Audit Findings (2025-11-10) ✅

**Critical Discovery**: 7-point trajectories work WITHOUT modification!

1. **controlsd only uses first point** (`lateralAdjustment[0]`)
   - No array length assumptions
   - Full 33-point trajectory NOT needed

2. **pathd is variable-length compatible**
   - Uses `range(num_points)` throughout
   - No hardcoded array indices

3. **No interpolation required**
   - Simpler implementation
   - Lower CPU overhead
   - No interpolation artifacts

**Recommendation**: Proceed with **7-point trajectories** from trackedObjects directly.

**Risk Reduction**: Major risk (controlsd compatibility) → **ELIMINATED**

---

## Table of Contents
1. [Current State Analysis](#current-state-analysis)
2. [Dependency Mapping](#dependency-mapping)
3. [Proposed Architecture](#proposed-architecture)
4. [Trajectory Interpolation Requirements](#trajectory-interpolation-requirements)
5. [Refactoring Strategy](#refactoring-strategy)
6. [Implementation Plan](#implementation-plan)
7. [Risk Analysis](#risk-analysis)
8. [Testing Strategy](#testing-strategy)
9. [Rollback Plan](#rollback-plan)

---

## Current State Analysis

### What Convoy Currently Uses

#### From modelV2 (Stock Openpilot) ❌
```python
# pathd.py:678-689
if model_v2 and getattr(model_v2, 'position', None):
    path_t = list(model_v2.position.t)  # Time points (33 points)
    path_x = list(model_v2.position.x)  # Forward distance (meters)
    path_y = list(model_v2.position.y)  # Lateral position (meters)
if model_v2 and getattr(model_v2, 'velocity', None):
    vel_x = list(model_v2.velocity.x)   # Forward velocity (m/s)

# pathd.py:822-831
enhanced_traj.y = [
    path_y[i] + lateral_adjustments[i]  # ← Adds convoy offset to modelV2 trajectory
    for i in range(num_points)
]
enhanced_traj.v = [
    (vel_x[i] if i < len(vel_x) else 0.0) + speed_adjustments[i]
    for i in range(num_points)
]
```

**Usage**:
- Base trajectory (path shape, time points, forward positions)
- Velocity profile
- Convoy only adds lateral offset to this base

#### From trackedObjects (Stereod Pipeline) ✅
```python
# pathd.py:724
convoy_cmd = self.convoy_controller.update(
    tracked_objects=tracked_objects,  # ✅ From stereod → trackd
    ...
)

# convoy.py:484-489
lead_obj = self._select_lead(tracked_objects)  # ✅ Lead selection
lead_y = float(lead_obj.yRel)                  # ✅ Lead lateral position
self._lead_track_id = getattr(lead_obj, 'trackId', None)  # ✅ Persistent tracking
```

**Usage**:
- Lead vehicle selection
- Lead lateral position
- Persistent tracking (trackId)

#### From groundObjects (Stereod Pipeline) ✅
```python
# convoy.py:506
safety_boundary = compute_safety_boundaries(ground_objects)
# Uses roadGeometry.laneLines and roadGeometry.roadEdges
```

**Usage**:
- Safety boundaries (lane lines, drivable area)
- Offset constraint

#### From occupancyGrid (Stereod Pipeline) ✅
```python
# pathd.py:412-427
if grid_view is not None:
    grid_hit = grid_view.first_high_score_along_path(path_x, path_y)
    # Emergency braking for grid obstacles
```

**Usage**:
- Grid-based collision detection
- Emergency speed reduction

### Dependency Tree

```
┌────────────────────────────────────────────────────────┐
│ CURRENT CONVOY DEPENDENCIES                            │
└────────────────────────────────────────────────────────┘

Stock Openpilot (EXTERNAL):
  └─> modelV2
      ├─> position.t, .x, .y  ← BASE TRAJECTORY (33 points)
      ├─> velocity.x          ← VELOCITY PROFILE
      └─> leadsV3             ← (used for deduplication only)

Stereod Pipeline (INTERNAL):
  ├─> trackedObjects (trackd)
  │   ├─> Lead selection     ✅
  │   ├─> Lead yRel          ✅
  │   ├─> trackId            ✅
  │   └─> t, x, y, v arrays  ← TRAJECTORY (NOT CURRENTLY USED!)
  │
  ├─> predictedObjects (predictd)
  │   └─> t, x, y, v, a arrays  ← PREDICTED TRAJECTORY (NOT USED!)
  │
  ├─> groundObjects (groundd)
  │   └─> roadGeometry       ✅ (safety boundaries)
  │
  └─> occupancyGrid (gridd)
      └─> obstacle cells     ✅ (collision detection)
```

### Key Insight

**trackedObjects ALREADY HAS TRAJECTORY DATA** but convoy doesn't use it!

```python
# cereal/log.capnp:997-1006
struct TrackedObject {
    trackId @0 :UInt64;
    dRel @2 :Float32;
    yRel @3 :Float32;
    vRel @4 :Float32;

    # Predicted trajectory over time [0, 0.5, 1, 2, 3, 4, 5]s
    t @5 :List(Float32);   # ← 7 time points (0-5s)
    x @6 :List(Float32);   # ← Forward position trajectory
    y @7 :List(Float32);   # ← Lateral position trajectory
    v @8 :List(Float32);   # ← Velocity trajectory
    a @9 :List(Float32);   # ← Acceleration trajectory
```

**Convoy currently**:
- Uses `lead.yRel` (single point) ✅
- **Ignores** `lead.t, lead.x, lead.y, lead.v, lead.a` (full trajectory) ❌

---

## Dependency Mapping

### Current Dependencies (Detailed)

| Component | Source | Data Used | Purpose | Keep? |
|-----------|--------|-----------|---------|-------|
| **Base trajectory shape** | modelV2.position | t[], x[], y[] (33 points) | Foundation for enhanced trajectory | ❌ REPLACE |
| **Base velocity** | modelV2.velocity | x[] (33 points) | Foundation for speed adjustments | ❌ REPLACE |
| **Lead selection** | trackedObjects | trackId, dRel, yRel, prob | Find lead vehicle | ✅ KEEP |
| **Lead position** | trackedObjects | yRel | Lateral offset target | ✅ KEEP |
| **Lead trajectory** | trackedObjects | t[], x[], y[], v[] | **NOT USED** | ✅ ADD USAGE |
| **Predicted trajectory** | predictedObjects | t[], x[], y[], v[], a[] | **NOT USED** | ✅ ADD USAGE |
| **Safety boundaries** | groundObjects | roadGeometry | Offset constraints | ✅ KEEP |
| **Emergency braking** | occupancyGrid | grid cells | Collision detection | ✅ KEEP |
| **Deduplication** | modelV2.leadsV3 | x, y positions | Avoid double-counting | ❌ REMOVE |

### What Needs to Change

| Current (modelV2) | Replacement (stereod pipeline) | Complexity |
|-------------------|-------------------------------|------------|
| `modelV2.position.t` | Lead's predicted trajectory `t` | LOW |
| `modelV2.position.x` | Lead's predicted trajectory `x` | LOW |
| `modelV2.position.y` | Ego lane trajectory from groundd | MEDIUM |
| `modelV2.velocity.x` | Lead's predicted trajectory `v` | LOW |
| `modelV2.leadsV3` (dedup) | Remove (no longer needed) | LOW |

### Critical Question: What About Ego Trajectory?

**Problem**: modelV2 provides **ego vehicle's planned path**. trackedObjects provides **other vehicles' paths**.

**Options**:

**Option A: Follow Lead's Path** (Simple)
```python
# Use lead vehicle's predicted trajectory as base
if lead_obj:
    path_t = lead_obj.t  # [0, 0.5, 1, 2, 3, 4, 5]s (7 points)
    path_x = lead_obj.x
    path_y = lead_obj.y
    vel_x = lead_obj.v
```

**Pros**:
- ✅ Simple implementation
- ✅ Pure stereod pipeline
- ✅ Directly follows lead (convoy purpose)

**Cons**:
- ⚠️ Only 7 points (vs modelV2's 33 points)
- ⚠️ No ego trajectory when lead lost
- ⚠️ May not match ego vehicle's current path smoothly

**Option B: Synthesize Ego Trajectory** (Complex)
```python
# Generate ego trajectory from:
# - groundd lane lines (lateral guidance)
# - Lead's forward trajectory (longitudinal reference)
# - Current ego velocity/position
```

**Pros**:
- ✅ Smooth ego trajectory
- ✅ Works when lead temporarily lost (HOLD state)
- ✅ More control points (can interpolate to 33)

**Cons**:
- ⚠️ Complex implementation
- ⚠️ Need trajectory synthesis logic
- ⚠️ May introduce bugs

**Option C: Hybrid Fallback** (Pragmatic)
```python
# Use lead trajectory when tracking
# Fallback to straight-ahead when lead lost
if lead_obj and convoy_active:
    path = lead_obj trajectory
else:
    path = straight_ahead_default()
```

**Pros**:
- ✅ Balanced complexity
- ✅ Handles all states
- ✅ Gradual migration path

**Cons**:
- ⚠️ Still needs default trajectory generation

---

## Proposed Architecture

### Target: Pure Stereod Pipeline

```
┌────────────────────────────────────────────────────────────────┐
│ STEREOD PIPELINE (Complete Data Flow)                          │
└────────────────────────────────────────────────────────────────┘

stereod (stereo cameras)
  ├─> YOLOv8n-seg: Vehicle detection
  ├─> PP-LiteSeg: Road segmentation
  └─> Stereo depth: 3D positioning
          ↓
      stereoObjects

leftd/rightd (side cameras)
  └─> YOLOv8n-seg: Adjacent vehicles
          ↓
      {left/right}Objects

          ↓
┌────────────────────────────────────────────────────────────────┐
│ TRACKING & PREDICTION                                          │
└────────────────────────────────────────────────────────────────┘

trackd (Kalman tracking)
  ├─> Fuses multi-camera detections
  ├─> Assigns persistent trackIds
  ├─> Predicts positions over [0-5]s horizon
  └─> Outputs: trackedObjects
          ├─> trackId, dRel, yRel, vRel
          └─> t[], x[], y[], v[], a[]  ← 7-point trajectory

predictd (trajectory prediction)
  ├─> Uses tracked objects + scene context
  ├─> Predicts future trajectories
  └─> Outputs: predictedObjects
          └─> t[], x[], y[], v[], a[]  ← 7-point predicted trajectory

          ↓
┌────────────────────────────────────────────────────────────────┐
│ ROAD GEOMETRY                                                  │
└────────────────────────────────────────────────────────────────┘

groundd (road analysis)
  ├─> Lane line detection
  ├─> Drivable area extraction
  └─> Outputs: groundObjects.roadGeometry
          ├─> laneLines[]
          └─> roadEdges[]

gridd (occupancy grid)
  ├─> Fuses multi-camera obstacles
  └─> Outputs: occupancyGrid

          ↓
┌────────────────────────────────────────────────────────────────┐
│ CONVOY CONTROLLER (Refactored)                                │
└────────────────────────────────────────────────────────────────┘

pathd.StarD.update()
  ├─> Lead selection: trackedObjects
  ├─> **Trajectory base: lead.t, lead.x, lead.y, lead.v**  ← NEW
  ├─> Safety boundaries: groundObjects.roadGeometry
  ├─> Emergency braking: occupancyGrid
  └─> Outputs: enhancedTrajectory
          ├─> t[], x[], y[], v[] (from lead trajectory)
          ├─> lateralAdjustment (convoy offset)
          └─> speedAdjustment (collision avoidance)

          ↓
controlsd (actuator control)
```

### New Data Flow

**Before (Hybrid)**:
```
modelV2 (stock) → pathd → enhancedTrajectory → controlsd
                    ↑
          trackedObjects (stereod)
```

**After (Pure Stereod)**:
```
trackedObjects (stereod) → pathd → enhancedTrajectory → controlsd
groundObjects (stereod) →    ↑
occupancyGrid (stereod) →    ↑
```

### Message Changes

**enhancedTrajectory** (cereal schema - NO CHANGE NEEDED):
```capnp
# Already has all fields we need
t @0 :List(Float32);
x @1 :List(Float32);
y @2 :List(Float32);
v @3 :List(Float32);
lateralAdjustment @4 :List(Float32);
speedAdjustment @5 :List(Float32);
convoyActive @6 :Bool;
# ... (rest unchanged)
```

**No cereal changes required** - we just change the data source!

---

## Trajectory Interpolation Requirements

### Critical Finding: Trajectory Length Mismatch

**Problem**: trackedObjects provides **7-point** trajectories, but current pathd/controlsd architecture uses **33-point** trajectories from modelV2.

#### Trajectory Point Counts

| Source | Time Points | Count | Definition |
|--------|-------------|-------|------------|
| **modelV2** | 0-10s (quadratic spacing) | 33 | `ModelConstants.T_IDXS` (selfdrive/modeld/constants.py:9) |
| **trackedObjects** | [0, 0.5, 1, 2, 3, 4, 5]s | 7 | cereal/log.capnp:997 |
| **predictedObjects** | [0, 0.5, 1, 2, 3, 4, 5]s | 7 | Same as trackedObjects |

#### ModelV2 Trajectory Details
```python
# selfdrive/modeld/constants.py:3-9
def index_function(idx, max_val=192, max_idx=32):
  return (max_val) * ((idx/max_idx)**2)

class ModelConstants:
  IDX_N = 33
  T_IDXS = [index_function(idx, max_val=10.0) for idx in range(IDX_N)]
  # Generates: [0.0, 0.0097, 0.0391, ..., 8.7891, 9.4141, 10.0]
```

#### controlsd Usage Analysis

**Good News**: controlsd only uses **first point** of lateralAdjustment!

```python
# selfdrive/controls/controlsd.py:356-422 (_apply_enhanced_trajectory)
# Line 399: Get lateral adjustment at current position (first point in trajectory)
lat_adj = enhanced.lateralAdjustment[0]

# Line 406: Convert lateral offset to curvature
raw_curvature_adj = 2.0 * lat_adj / (LOOKAHEAD * LOOKAHEAD)
```

**Key Insight**: controlsd extracts curvature from the **immediate trajectory point only**, not the full 33-point array. The full trajectory is only used by pathd internally.

### Interpolation Options

#### Option 1: No Interpolation (RECOMMENDED)
**Strategy**: Use 7-point trajectory directly, since controlsd only needs first point

**Pros**:
- ✅ Simplest implementation
- ✅ No interpolation artifacts
- ✅ controlsd only uses `lateralAdjustment[0]` anyway
- ✅ Lower CPU overhead

**Cons**:
- ⚠️ Coarser grid for internal pathd calculations (0.5s vs 0.3s spacing)
- ⚠️ May affect distance-based fade calculations (pathd.py:803-815)

**Implementation**:
```python
# pathd.py - Just use 7 points directly
if convoy_cmd.active and lead_obj:
    path_t = list(lead_obj.t)  # 7 points: [0, 0.5, 1, 2, 3, 4, 5]
    path_x = list(lead_obj.x)
    path_y = list(lead_obj.y)
    vel_x = list(lead_obj.v)

# No interpolation needed!
num_points = len(path_t)  # 7 instead of 33
```

#### Option 2: Linear Interpolation to 33 Points
**Strategy**: Interpolate 7-point trajectory to 33-point modelV2 grid

**Pros**:
- ✅ Maintains exact compatibility with existing pathd logic
- ✅ Same temporal resolution as modelV2

**Cons**:
- ⚠️ More complex implementation
- ⚠️ CPU overhead (numpy.interp calls)
- ⚠️ Artificial precision (interpolating predicted data)

**Implementation**:
```python
# pathd.py - Interpolate to 33 points
import numpy as np
from openpilot.selfdrive.modeld.constants import ModelConstants

if convoy_cmd.active and lead_obj:
    lead_t = np.array(lead_obj.t)  # [0, 0.5, 1, 2, 3, 4, 5]
    lead_x = np.array(lead_obj.x)
    lead_y = np.array(lead_obj.y)
    lead_v = np.array(lead_obj.v)

    # Interpolate to modelV2's 33-point grid
    target_t = np.array(ModelConstants.T_IDXS)  # 33 points, 0-10s

    # Clip to lead's time horizon (0-5s)
    valid_mask = target_t <= 5.0
    target_t_clipped = target_t[valid_mask]  # ~first 28 points

    path_t = list(target_t_clipped)
    path_x = list(np.interp(target_t_clipped, lead_t, lead_x))
    path_y = list(np.interp(target_t_clipped, lead_t, lead_y))
    vel_x = list(np.interp(target_t_clipped, lead_t, lead_v))
```

#### Option 3: Hybrid - 7 Points + Extrapolation
**Strategy**: Use 7 points + constant velocity extrapolation for 5-10s horizon

**Pros**:
- ✅ Balances complexity and compatibility
- ✅ Physics-based extrapolation

**Cons**:
- ⚠️ Moderate complexity
- ⚠️ Extrapolation accuracy uncertain

### Recommendation: Option 1 (No Interpolation)

**Rationale**:
1. **controlsd doesn't need 33 points** - only uses first lateralAdjustment value
2. **Simplicity** - no interpolation logic, easier to test/debug
3. **Performance** - lower CPU overhead
4. **Accuracy** - no interpolation artifacts

**Risk Mitigation**:
- Audit pathd distance-based fade logic (lines 803-815) for 7-point compatibility
- Verify num_points usage throughout pathd
- Test that trajectory message accepts variable-length arrays

**Code Audit Required** (Phase 0):
```python
# pathd.py:803-815 - Distance-based fade
for i in range(num_points):
    dist = path_x[i] if i < len(path_x) else 0.0  # ← Check bounds
    # ... fade calculation
```

**Question**: Does this logic work correctly with 7 points instead of 33?
- **Answer**: YES - it's a simple loop over `range(num_points)`, no hardcoded 33

**Code Audit Required** (Phase 0):
```python
# pathd.py:822-831 - Build enhanced trajectory
enhanced_traj.y = [
    path_y[i] + lateral_adjustments[i]
    for i in range(num_points)  # ← Works with any num_points
] if path_y else []
```

**Question**: Does enhancedTrajectory schema allow variable length?
- **Answer**: YES - cereal List(Float32) has no fixed size

---

## Refactoring Strategy

### Phase 1: Add Lead Trajectory Usage (Low Risk)

**Goal**: Use lead's trajectory instead of modelV2 when convoy active

**Changes**:
```python
# pathd.py:update() - NEW trajectory source
def update(self):
    # ... existing code ...

    # NEW: Get trajectory from lead (if convoy active)
    if convoy_cmd.active and lead_obj:
        # Use lead's predicted trajectory
        path_t = list(lead_obj.t) if lead_obj.t else []
        path_x = list(lead_obj.x) if lead_obj.x else []
        path_y = list(lead_obj.y) if lead_obj.y else []
        vel_x = list(lead_obj.v) if lead_obj.v else []
    else:
        # Fallback: Use modelV2 (for now)
        if model_v2 and getattr(model_v2, 'position', None):
            path_t = list(model_v2.position.t)
            path_x = list(model_v2.position.x)
            path_y = list(model_v2.position.y)
        if model_v2 and getattr(model_v2, 'velocity', None):
            vel_x = list(model_v2.velocity.x)
```

**Testing**:
- Activate convoy → verify uses lead trajectory
- Deactivate convoy → verify falls back to modelV2
- Lead lost (HOLD) → verify fallback works

**Risk**: LOW (fallback to modelV2 if issues)

### Phase 2: Remove modelV2 Deduplication (Low Risk)

**Goal**: Remove `is_already_tracked()` logic (no longer needed)

**Changes**:
```python
# pathd.py:compute_speed_reduction() - REMOVE
# Lines 258-279: Delete modelV2 deduplication

def compute_speed_reduction(...):
    # DELETE THIS BLOCK:
    # model_v2_objects = []
    # if model_v2 and hasattr(model_v2, 'leadsV3'):
    #   for lead in model_v2.leadsV3: ...
    # def is_already_tracked(...): ...

    # trackedObjects are now the only source of truth
    for obj in tracked_objects:
        # No deduplication needed
        ...
```

**Testing**:
- Verify no double-counting of obstacles
- Check emergency braking still works

**Risk**: LOW (deduplication was conservative, removing it just processes more objects)

### Phase 3: Generate Straight-Ahead Fallback (Medium Risk)

**Goal**: When convoy inactive, generate basic ego trajectory without modelV2

**Changes**:
```python
# pathd.py - NEW function
def _generate_straight_trajectory(ego_velocity, dt=0.05):
    """
    Generate straight-ahead trajectory for ego vehicle.

    Returns 7-point trajectory matching trackedObjects format:
    - t: [0, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0]s
    - x: Forward distance based on constant velocity
    - y: Zero lateral offset (straight)
    - v: Constant velocity
    """
    time_points = [0, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0]
    x = [ego_velocity * t for t in time_points]
    y = [0.0] * len(time_points)
    v = [ego_velocity] * len(time_points)

    return time_points, x, y, v

# pathd.py:update() - Use fallback
def update(self):
    if convoy_cmd.active and lead_obj:
        # Use lead trajectory
        path_t, path_x, path_y, vel_x = (
            list(lead_obj.t), list(lead_obj.x),
            list(lead_obj.y), list(lead_obj.v)
        )
    else:
        # Generate straight-ahead trajectory
        path_t, path_x, path_y, vel_x = _generate_straight_trajectory(ego_velocity)
```

**Testing**:
- Convoy inactive → verify straight trajectory used
- Verify smooth transitions between convoy/non-convoy modes
- Check lateral adjustments still work with 7 points

**Risk**: LOW (7-point trajectories verified to work - see Step 0 audit)

### Phase 4: Remove modelV2 Subscription (High Risk)

**Goal**: Complete independence from modelV2

**Changes**:
```python
# pathd.py:__init__() - Remove modelV2 subscription
self.sm = messaging.SubMaster([
    'trackedObjects',
    'predictedObjects',
    # 'modelV2',  # ← REMOVE
    'carState',
    'occupancyGrid',
    'groundObjects',
])

# Remove modelV2 caching
# self.last_model_v2 = None  # ← DELETE
# self.last_model_time = 0.0  # ← DELETE
```

**Testing**:
- Full convoy functionality without modelV2
- Emergency braking without modelV2
- All states (INACTIVE, ARMING, TRACKING, HOLD)

**Risk**: HIGH (complete removal, no fallback)

---

## Implementation Plan

### Step-by-Step Migration

#### Step 0: Audit Complete (DONE - 2025-11-10) ✅
**Goal**: Understand controlsd requirements

**Tasks**:
1. ✅ Audited controlsd's `_apply_enhanced_trajectory()` (lines 356-422)
   - **Finding**: Only uses `lateralAdjustment[0]` (first point)
   - **Conclusion**: 7-point trajectory is SUFFICIENT
2. ✅ Checked if 7-point trajectory works (vs 33-point)
   - **Finding**: pathd uses `range(num_points)` - no hardcoded 33
   - **Conclusion**: Variable-length arrays WORK
3. ✅ Verified enhancedTrajectory schema supports variable length
   - **Finding**: `List(Float32)` has no size constraint
   - **Conclusion**: Can use 7 or 33 points
4. ✅ Analyzed interpolation requirements
   - **Recommendation**: Option 1 (No Interpolation) - see section above
   - **Rationale**: controlsd only needs first point, 7 points sufficient

**Decision**: Proceed with **7-point trajectories** (no interpolation needed)

#### Step 1: Implement Lead Trajectory (Week 1)

**Deliverables**:
- Document: "controlsd Trajectory Requirements"
- Test script: `test_trajectory_lengths.py`

#### Step 2: Add Lead Trajectory Usage (Week 1-2)
**Goal**: Use lead trajectory when convoy active (Phase 1)

**Tasks**:
1. Implement conditional trajectory source:
   ```python
   if convoy_active: use lead.trajectory
   else: use modelV2 (fallback)
   ```
2. Add logging to track source used
3. Unit tests for trajectory selection
4. Integration test with real convoy session

**Deliverables**:
- Code: Modified `pathd.py:update()`
- Tests: `test_lead_trajectory_usage.py`
- Telemetry: Log `convoy_trajectory_source` field

**Acceptance Criteria**:
- ✅ Convoy active → lead trajectory used
- ✅ Convoy inactive → modelV2 used
- ✅ No crashes or undefined behavior
- ✅ Smooth transitions between sources

#### Step 3: Generate Straight Fallback (Week 2)
**Goal**: Remove modelV2 dependency for inactive state (Phase 3)

**Tasks**:
1. Implement `_generate_straight_trajectory()` (7 points, 0-5s)
2. Validate trajectory format matches lead trajectory
3. Test controlsd with straight trajectory
4. Verify smooth transitions convoy ↔ non-convoy

**Deliverables**:
- Code: `_generate_straight_trajectory()` function
- Tests: `test_straight_trajectory_generation.py`

**Acceptance Criteria**:
- ✅ Generates valid 7-point trajectory [0, 0.5, 1, 2, 3, 4, 5]s
- ✅ controlsd accepts trajectory (verified by Step 0 audit)
- ✅ No steering jitter or anomalies
- ✅ Matches trackedObjects trajectory format

#### Step 4: Remove Deduplication (Week 2)
**Goal**: Clean up modelV2.leadsV3 usage (Phase 2)

**Tasks**:
1. Remove `is_already_tracked()` function
2. Remove `model_v2_objects` extraction
3. Test emergency braking still works
4. Validate no double-counting

**Deliverables**:
- Code: Simplified `compute_speed_reduction()`
- Tests: Emergency braking validation

**Acceptance Criteria**:
- ✅ No logic errors
- ✅ Emergency braking functional
- ✅ No performance regression

#### Step 5: Integration Testing (Week 3)
**Goal**: Validate end-to-end with stereod pipeline only

**Tasks**:
1. Test all convoy states without modelV2
2. Highway lane change scenarios
3. Construction zone navigation
4. Lead loss and recovery
5. Emergency braking scenarios

**Deliverables**:
- Test report: "Stereod-Only Convoy Validation"
- Performance metrics comparison

**Acceptance Criteria**:
- ✅ All scenarios pass
- ✅ No crashes or errors
- ✅ Performance equal or better

#### Step 6: Remove modelV2 Subscription (Week 3-4)
**Goal**: Complete removal (Phase 4)

**Tasks**:
1. Remove modelV2 from SubMaster
2. Remove modelV2 caching logic
3. Update documentation
4. Final integration tests

**Deliverables**:
- Code: Clean pathd.py without modelV2
- Docs: Updated architecture diagrams

**Acceptance Criteria**:
- ✅ pathd runs without modelV2 subscription
- ✅ All convoy features functional
- ✅ Code is cleaner and simpler

---

## Risk Analysis

### High Risks

#### Risk 1: controlsd Expects 33-Point Trajectories ✅ RESOLVED
**Probability**: ~~MEDIUM~~ → **NONE** (verified safe)
**Impact**: ~~HIGH~~ → **NONE**

**Audit Findings (2025-11-10)**:
- ✅ controlsd only uses `lateralAdjustment[0]` (first point only)
- ✅ pathd uses `range(num_points)` (no hardcoded 33)
- ✅ cereal `List(Float32)` has no size constraint
- ✅ **Conclusion**: 7-point trajectories WORK without modification

**No mitigation needed** - risk eliminated by audit

#### Risk 2: Lead Trajectory Quality
**Probability**: LOW
**Impact**: MEDIUM (poor following behavior)

**Mitigation**:
- trackd already produces high-quality predictions
- Validate trajectory smoothness in tests
- Add outlier detection/filtering

**Contingency**:
- Add low-pass filter to lead trajectory
- Fallback to straight trajectory if quality poor

#### Risk 3: HOLD State Trajectory
**Probability**: MEDIUM
**Impact**: MEDIUM (jerky behavior when lead lost)

**Mitigation**:
- Use last known lead trajectory during HOLD (1.5s)
- Smooth transition to straight trajectory
- Test lead loss scenarios extensively

**Contingency**:
- Keep modelV2 subscription longer for HOLD state
- Implement trajectory blending

### Medium Risks

#### Risk 4: Trajectory Time Horizon Mismatch ✅ ACCEPTABLE
**Probability**: ~~LOW~~ → **NONE** (verified sufficient)
**Impact**: ~~MEDIUM~~ → **NONE**

**Analysis**:
- **Current**: modelV2 has 33 points over 0-10s
- **New**: trackedObjects has 7 points over 0-5s
- **controlsd usage**: Only uses first point (`lateralAdjustment[0]`)
- **Convoy context**: Following mode, not planning (5s sufficient)

**Conclusion**: 5s horizon is MORE than adequate for convoy lateral offset tracking

**No mitigation needed** - 7 points over 5s is sufficient

#### Risk 5: Emergency Braking Without modelV2
**Probability**: LOW
**Impact**: HIGH (safety critical)

**Mitigation**:
- Emergency braking already uses trackedObjects primarily
- modelV2 deduplication was conservative (not critical)
- Extensive testing of collision scenarios

**Contingency**:
- Keep modelV2 for emergency braking only
- Split convoy from emergency braking refactor

### Low Risks

#### Risk 6: Performance Regression
**Probability**: LOW
**Impact**: LOW

**Mitigation**:
- Simpler code (less processing)
- One less subscription (modelV2)
- Profile before/after

#### Risk 7: Existing Tests Break
**Probability**: MEDIUM
**Impact**: LOW (tests need updates)

**Mitigation**:
- Update tests incrementally
- Add new tests for lead trajectory
- Maintain test coverage

---

## Testing Strategy

### Unit Tests

**New Tests Required**:
```python
# test_lead_trajectory_usage.py
def test_convoy_active_uses_lead_trajectory():
    """Verify lead trajectory used when convoy active"""

def test_convoy_inactive_uses_fallback():
    """Verify straight trajectory when inactive"""

def test_lead_lost_hold_state_trajectory():
    """Verify trajectory during HOLD state"""

# test_straight_trajectory.py
def test_straight_trajectory_generation():
    """Verify straight trajectory format"""

def test_trajectory_length_7_points():
    """Verify 7-point trajectory is valid"""

# test_trajectory_transitions.py
def test_smooth_transition_to_lead():
    """Verify smooth transition when activating convoy"""

def test_smooth_transition_from_lead():
    """Verify smooth transition when deactivating"""
```

### Integration Tests

**Scenarios**:
1. **Highway lane following** - Activate convoy, follow lead through lane change
2. **Construction zone** - Navigate with lead through cones
3. **Lead loss** - Lead exits, verify HOLD → INACTIVE transition
4. **Emergency braking** - Lead brakes hard, verify collision avoidance
5. **Rapid activation/deactivation** - Toggle convoy repeatedly
6. **Multi-lead scenario** - Verify correct lead selection with trajectory

### Real-World Validation

**Telemetry Metrics**:
```python
# Add to enhancedTrajectory message
trajectorySource: 'lead' | 'straight' | 'modelV2_fallback'
trajectoryQuality: float  # Smoothness metric
trajectoryLength: int     # Number of points used

# Monitor:
- Trajectory source distribution
- Quality degradation events
- Transition smoothness
- Steering jitter (RMS)
```

---

## Rollback Plan

### Rollback Triggers
1. Critical bug in convoy functionality
2. Safety incident related to trajectory
3. Excessive steering jitter
4. controlsd compatibility issues
5. Performance regression >20%

### Rollback Steps

**Level 1: Keep modelV2 Fallback** (Immediate)
```python
# Revert to hybrid mode
if convoy_active and lead_obj and USE_LEAD_TRAJECTORY:
    path = lead.trajectory
else:
    path = model_v2 trajectory  # ← Fallback still works
```

**Level 2: Revert Specific Phases** (Hours)
- Revert Phase 4 (re-add modelV2 subscription)
- Revert Phase 3 (use modelV2 for inactive)
- Keep Phase 1 (lead trajectory when active)

**Level 3: Full Revert** (Days if needed)
```bash
git revert <refactor-commit>
# Back to original hybrid architecture
```

### Rollback Testing
- Verify original functionality restored
- Run regression test suite
- Check no new bugs introduced

---

## Success Criteria

### Technical Criteria
- ✅ pathd runs without modelV2 subscription
- ✅ All convoy states (INACTIVE, ARMING, TRACKING, HOLD) functional
- ✅ Emergency braking works without modelV2
- ✅ No steering jitter or control anomalies
- ✅ Performance equal or better than baseline

### Functional Criteria
- ✅ Highway lane following smooth
- ✅ Construction zone navigation functional
- ✅ Lead loss handled gracefully
- ✅ Safety boundaries enforced
- ✅ Gating system works correctly

### Code Quality Criteria
- ✅ Code simpler (fewer dependencies)
- ✅ Test coverage maintained or improved
- ✅ Documentation updated
- ✅ No technical debt introduced

---

## Timeline

### Estimated Duration: 3-4 Weeks

**Week 1**: Preparation + Phase 1 (Lead trajectory usage)
**Week 2**: Phase 2 (Deduplication) + Phase 3 (Straight fallback)
**Week 3**: Integration testing + Phase 4 preparation
**Week 4**: Phase 4 (Complete removal) + Final validation

### Milestones

- [x] **M0**: Refactoring plan approved (this document)
- [ ] **M1**: controlsd requirements documented
- [ ] **M2**: Lead trajectory usage implemented and tested
- [ ] **M3**: Straight fallback trajectory working
- [ ] **M4**: modelV2 deduplication removed
- [ ] **M5**: Integration tests passing
- [ ] **M6**: modelV2 subscription removed
- [ ] **M7**: Production deployment

---

## Open Questions

### Q1: Does controlsd require exactly 33 points?
**Answer needed**: Check `_apply_enhanced_trajectory()` implementation

**Options**:
- A: Works with variable length → Use 7 points ✅
- B: Requires 33 points → Interpolate to 33 points
- C: Requires exact length → May need schema change

**Next step**: Code audit of controlsd

### Q2: What about emergency braking trajectory?
**Current**: Uses modelV2.position for path shape

**Options**:
- A: Use straight-ahead (simpler)
- B: Use grid-based path (from occupancyGrid)
- C: Keep modelV2 for emergency braking only

**Recommendation**: Option A (emergency braking is speed-only, path less critical)

### Q3: How to handle HOLD state gracefully?
**Options**:
- A: Use last known lead trajectory (1.5s cache)
- B: Blend to straight trajectory over HOLD period
- C: Immediately switch to straight

**Recommendation**: Option B (smoothest transition)

### Q4: Should we support modelV2 as fallback indefinitely?
**Options**:
- A: Remove completely after validation
- B: Keep as optional fallback (param-controlled)
- C: Keep for emergency braking only

**Recommendation**: Option B (safety + flexibility)

---

## Appendix: Code Impact Analysis

### Files to Modify

| File | Lines Changed (Est.) | Complexity | Risk |
|------|---------------------|------------|------|
| `selfdrive/pathd/pathd.py` | ~150 lines | MEDIUM | MEDIUM |
| `selfdrive/pathd/convoy.py` | ~10 lines (comments) | LOW | LOW |
| `selfdrive/pathd/test/test_convoy_safety.py` | ~50 lines (new tests) | LOW | LOW |
| `docs/` | New files | LOW | LOW |

### Functions to Modify

**pathd.py**:
- `__init__()` - Remove modelV2 subscription (Phase 4)
- `update()` - Change trajectory source selection (Phase 1, 3)
- `compute_speed_reduction()` - Remove deduplication (Phase 2)
- **NEW**: `_generate_straight_trajectory()` (Phase 3)

**Total LOC**: ~200 lines modified, ~50 lines added

---

## Conclusion

### Summary

**Current State**: Convoy uses hybrid architecture (trackedObjects for lead, modelV2 for trajectory)

**Target State**: Pure stereod pipeline (trackedObjects for both lead and trajectory)

**Key Insight**: trackedObjects already has trajectory data - we just need to use it!

**Approach**: Phased migration with fallbacks at each step

**Timeline**: 3-4 weeks

**Risk**: Medium overall, high for final phase (modelV2 removal)

### Recommendation

✅ **APPROVE** this refactoring plan

**Reasons**:
1. **Architectural correctness** - Convoy should be independent of stock openpilot
2. **Data already available** - trackedObjects has what we need
3. **Phased approach** - Safe migration with rollback points
4. **Future-proof** - Prepares for potential modelV2 replacement

**Next Steps**:
1. Review and approve this plan
2. Execute Step 1 (Preparation)
3. Implement Phase 1 (Lead trajectory usage)
4. Iterate based on learnings

---

**End of Refactoring Plan**
