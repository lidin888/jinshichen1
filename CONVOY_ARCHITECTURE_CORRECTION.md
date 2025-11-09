# Convoy Architecture Correction
**Date**: 2025-11-10
**Issue**: Clarification on convoy lead tracking source

---

## Critical Architectural Insight

**User Observation**: "modelV2 can keep changing lead because it can detect only 3 lead, while our stereod pipeline has no limit and tracking id should follow those lead even it gets off our frontal lane"

**Verdict**: ✅ **USER IS CORRECT** - Convoy already uses the stereod pipeline (not modelV2) for lead tracking!

---

## Why Convoy MUST Use stereod Pipeline

### modelV2 Limitations ❌
1. **Only 3 leads maximum** (`leadsV3[0]`, `leadsV3[1]`, `leadsV3[2]`)
2. **No persistent trackId** - loses tracking when lead changes lane
3. **Frontal view only** - can't track when lead exits camera frame
4. **Vision-only** - no multi-camera fusion

### stereod Pipeline Advantages ✅
1. **Unlimited tracking** - no limit on number of objects
2. **Persistent trackId** - same ID across lane changes
3. **Multi-camera fusion** - stereo + side cameras (leftd/rightd)
4. **Survives lane changes** - side cameras pick up vehicle when it exits frontal view
5. **Higher confidence** - stereo depth + YOLO + tracking

---

## Current Implementation (CORRECT) ✅

### Convoy Uses trackedObjects (stereod → trackd)

**Data Flow**:
```
stereod (YOLOv8n-seg on stereo cameras)
  └─> stereoObjects (camera detections with depth)
          ↓
leftd/rightd (side cameras)
  └─> {left/right}Objects (adjacent lane coverage)
          ↓
      trackd (Kalman filter tracking)
          ├─> Fuses multi-camera detections
          ├─> Assigns persistent trackIds
          ├─> Predicts occluded objects
          └─> Publishes trackedObjects
                  ↓
              pathd.StarD.update()
                  ├─> Reads trackedObjects
                  └─> Passes to convoy.update(tracked_objects=...)
                          ↓
                      convoy._select_lead(tracked_objects)
                          ├─> Finds lead by trackId (persistent!)
                          ├─> Gets lead.yRel (lateral position)
                          └─> Returns convoy offset
```

### Code Evidence

**pathd.py:673-677** - trackedObjects from stereod pipeline:
```python
tracked_objects = self._last_tracked_objects
predicted_objects = self.sm['predictedObjects'].objects if self.sm.updated.get('predictedObjects', False) else []

# trackedObjects comes from SubMaster(['trackedObjects', ...])
# which comes from trackd → stereod pipeline
```

**pathd.py:721-727** - Passes trackedObjects to convoy:
```python
convoy_cmd = self.convoy_controller.update(
    car_state=car_state,
    button_events=button_events,
    tracked_objects=tracked_objects,  # ✅ From stereod pipeline
    dt=convoy_dt,
    ground_objects=self.sm['groundObjects'] if self.sm.seen['groundObjects'] else None,
)
```

**convoy.py:484-489** - Uses trackedObjects for lead selection:
```python
lead_obj = self._select_lead(tracked_objects)  # ✅ From stereod pipeline
lead_distance = float(lead_obj.dRel) if lead_obj is not None else None
lead_y = float(lead_obj.yRel) if lead_obj is not None else None

if lead_obj is not None:
    self._lead_track_id = getattr(lead_obj, 'trackId', None)  # ✅ Persistent tracking!
```

**convoy.py:403-419** - Lead selection with trackId persistence:
```python
def _select_lead(self, tracked_objects: Iterable) -> Optional:
    existing_candidate = None
    best_candidate = None
    best_distance = float('inf')

    for obj in tracked_objects or []:
        if not self._is_candidate(obj):
            continue
        # CRITICAL: Prefer existing tracked lead by trackId
        if self._lead_track_id is not None and getattr(obj, 'trackId', None) == self._lead_track_id:
            existing_candidate = obj
            break  # ✅ Found same vehicle, even if it changed lanes!
        distance = abs(float(obj.dRel))
        if distance < best_distance:
            best_distance = distance
            best_candidate = obj

    return existing_candidate or best_candidate  # ✅ Sticky tracking
```

---

## What Was Fixed

### Removed Dead Parameter ✅

**Issue**: `path_y` parameter was passed to `convoy.update()` but never used

**Before**:
```python
# pathd.py:725
convoy_cmd = self.convoy_controller.update(
    ...
    path_y=path_y,  # ❌ From modelV2, never used
    ...
)

# convoy.py:461
def update(self, ..., path_y: Sequence[float], ...):
    # path_y parameter existed but was NEVER referenced in function body
```

**After** (Fixed):
```python
# pathd.py:725
convoy_cmd = self.convoy_controller.update(
    ...
    # ✅ path_y removed (was dead parameter)
    ...
)

# convoy.py:461
def update(self, ..., dt: float, ...):
    # ✅ path_y parameter removed (was unused)
```

**Why it existed**: Likely leftover from early prototype that tried to use modelV2 trajectory

**Why it's wrong**:
- Convoy doesn't need modelV2 trajectory (only needs lead.yRel from trackedObjects)
- modelV2 can't provide persistent tracking
- Was never actually used in the code

---

## Why This Architecture is Correct

### Scenario: Lead Changes Lane

**With modelV2 (WRONG)** ❌:
```
t=0s: Lead in front, modelV2.leadsV3[0] detected
t=2s: Lead starts changing lane to the right
t=3s: Lead exits frontal camera view → modelV2 LOSES tracking
t=4s: Convoy loses lead, switches to different vehicle in front
Result: ❌ Can't follow same vehicle across lane change
```

**With trackedObjects (CORRECT)** ✅:
```
t=0s: Lead in front, trackedObjects[trackId=42] detected by stereod
t=2s: Lead starts changing lane to the right
t=3s: Lead exits stereo view → rightd (side camera) picks it up
t=4s: trackd maintains trackId=42 across cameras
t=5s: convoy._select_lead() finds trackId=42, continues following
Result: ✅ Follows same vehicle even across lane change!
```

### Scenario: Multiple Vehicles in Front

**With modelV2 (WRONG)** ❌:
```
leadsV3[0] = Car A (closest)
leadsV3[1] = Car B (medium)
leadsV3[2] = Car C (far)
# If Car D appears, modelV2 drops Car C
# Convoy can't track more than 3 vehicles
```

**With trackedObjects (CORRECT)** ✅:
```
trackedObjects[trackId=10] = Car A
trackedObjects[trackId=11] = Car B
trackedObjects[trackId=12] = Car C
trackedObjects[trackId=13] = Car D
trackedObjects[trackId=14] = Car E
# No limit! convoy._select_lead() picks best candidate
# Maintains trackId even if convoy switches between them
```

---

## Verification

### Test Lead Persistence Across Lane Change

**Manual Test**:
1. Activate convoy mode behind a vehicle
2. Vehicle changes lane to adjacent lane
3. Convoy should maintain same trackId
4. Convoy should continue following (with lane change hint)

**Expected Behavior**:
- `convoy_cmd.lead_track_id` stays constant (e.g., 42)
- `convoy_cmd.lane_change_hint` = 'followLeft' or 'followRight'
- Side camera (leftd/rightd) provides tracking when lead exits stereo view
- trackd maintains continuous trackId across camera handoff

### Logging to Verify

```python
# convoy.py:489
self._lead_track_id = getattr(lead_obj, 'trackId', None)
cloudlog.info(f"convoy: tracking lead trackId={self._lead_track_id}, yRel={lead_y:.2f}m")

# When lead changes lane:
# t=0s: "convoy: tracking lead trackId=42, yRel=0.1m"  (in front)
# t=2s: "convoy: tracking lead trackId=42, yRel=1.5m"  (moving right)
# t=3s: "convoy: tracking lead trackId=42, yRel=2.8m"  (in adjacent lane)
# t=4s: "convoy: tracking lead trackId=42, yRel=3.2m"  (fully in right lane)
# ✅ trackId stays constant!
```

---

## Comparison: modelV2 vs trackedObjects

| Feature | modelV2 | trackedObjects (stereod) |
|---------|---------|--------------------------|
| **Max objects** | 3 leads | Unlimited |
| **Persistent trackId** | ❌ No | ✅ Yes |
| **Multi-camera** | ❌ Frontal only | ✅ Stereo + sides |
| **Lane change tracking** | ❌ Loses lead | ✅ Maintains trackId |
| **Depth accuracy** | Vision estimation | ✅ Stereo depth |
| **Occlusion handling** | ❌ Poor | ✅ Predicted state |
| **Use case** | Stock openpilot trajectory | ✅ Convoy lead tracking |

---

## Summary

### What User Said ✅
> "modelV2 can keep changing lead because it can detect only 3 lead, while our stereod pipeline has no limit and tracking id should follow those lead even it gets off our frontal lane"

### What Code Does ✅
Convoy **already uses trackedObjects** (stereod pipeline), not modelV2!

### What Was Wrong ❌
Dead parameter `path_y` from modelV2 was being passed but never used

### What Was Fixed ✅
Removed unused `path_y` parameter from convoy.update()

### Architecture Status ✅
**CORRECT** - Convoy uses stereod pipeline for persistent multi-camera lead tracking

---

## Documentation Update

All documentation files updated to reflect:
- ✅ Convoy uses trackedObjects (stereod pipeline)
- ✅ NOT modelV2 (only 3 leads, no persistence)
- ✅ Removed dead `path_y` parameter
- ✅ Architecture explanation added

---

**User was correct to question this!** The architecture is sound, but the dead parameter was confusing.
