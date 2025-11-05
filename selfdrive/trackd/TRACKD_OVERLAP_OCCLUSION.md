# TrackD Overlap & Occlusion Handling Analysis

**Date:** 2025-10-24
**Purpose:** Analyze trackd architecture and design modifications for overlapping object handling with mask-based depth from stereod.

---

## Current TrackD Architecture

### 1. **Data Flow**
```
stereoObjects  ──┐
rear_leftObjects ─┼──> TrackD._collect_detections()
rear_rightObjects ┘       │
modelV2.leadsV3 ───────────────┘
         │
         ▼
   _find_match() - Association via laplacian_pdf
         │
         ├─> Matched → update existing Track (Kalman filter)
         └─> No match → create new Track
         │
         ▼
   Prune stale tracks (TRACK_TIMEOUT = 0.5s)
         │
         ▼
   Publish trackedObjects
```

### 2. **Track Association Algorithm** (`_find_match()` at line 142)

Uses **Laplacian PDF** (exponential decay) to match detections to existing tracks:

```python
def match_prob(track: Track) -> float:
    prob_distance = laplacian_pdf(track.dRel, camera_obj.dRel, max(abs(camera_obj.dRel) * 0.1, 1.0))
    prob_lateral = laplacian_pdf(track.yRel, camera_obj.yRel, 0.5)
    prob_velocity = laplacian_pdf(track.vRel + self.v_ego, camera_obj.vRel + self.v_ego, 2.0)
    return prob_distance * prob_lateral * prob_velocity
```

**Key Insight:** Association uses `dRel` (depth), `yRel` (lateral), `vRel` (velocity).
**Problem:** If stereod sends inaccurate depth (bbox center for overlapping objects), trackd will:
- Mis-associate overlapping objects (e.g., assign truck detection to car track)
- Create spurious tracks when objects separate/merge
- Poor velocity/acceleration estimates due to flickering associations

**Solution:** Mask-based depth from stereod (already implemented) → accurate `dRel` → correct associations.

---

## 3. **Camera Source Prioritization** (line 138)

```python
priority = {"stereo": 0, "rear_left": 1, "rear_right": 1, "modelV2": 2}
detections.sort(key=lambda c: priority.get(c[0], 3))
```

**Stereo camera is HIGHEST priority** - excellent!
**Impact:** When stereod sends mask-based depth, it will dominate the track state.

### 4. **Bias Compensation** (lines 169-204)

For `rear_left` and `rear_right` cameras:
- Learns depth/lateral bias vs stereo camera
- Blends measurements (30% rear camera, 70% track state by default)
- Saves bias to persistent params every 30s

**Design Pattern:**
```python
if camera_source in ('rear_left', 'rear_right'):
    bias = self.camera_bias[camera_source]
    meas_d -= bias['d']  # Remove learned bias
    meas_y -= bias['y']

    # Blend measurement with track state
    blend_z = DEPTH_BLEND.get(camera_source, 0.3)
    meas_d = blend_z * meas_d + (1.0 - blend_z) * matched_track.dRel
```

**Stereo camera has NO blending** - measurements trusted directly.

---

## 5. **Occlusion Handling** (lines 226-238)

**Current Behavior:**
- If track not matched this frame → set `measured = False`
- Track kept alive for `TRACK_TIMEOUT = 0.5s`
- Probability decays linearly: `decay = max(0.0, 1.0 - age / TRACK_TIMEOUT)`
- Track deleted after 0.5s of no detections

**Code:**
```python
for track_id in list(self.tracks.keys()):
    if track_id not in matched_ids:
        age = current_time - self.track_last_updated.get(track_id, current_time)
        if age > TRACK_TIMEOUT:
            # Delete track
            self.tracks.pop(track_id, None)
            self.track_sources.pop(track_id, None)
        else:
            # Mark as unmeasured but keep predicting
            track.measured = False
            self.track_active_sources[track_id].clear()
```

**Problem with Overlapping Objects:**
- Car in front of truck → truck occluded
- Truck detection temporarily lost (stereod can't detect behind car)
- After 0.5s, truck track deleted
- When truck reappears (car changes lanes), **new track created** with different ID
- Longitudinal control sees "new object" instead of persistent truck → jerky braking

---

## Problems with Current Implementation for Overlapping Objects

### **Problem 1: Mis-Association Due to Inaccurate Depth**

**Before (bbox-based depth):**
```
Frame 1: Truck at 25m (bbox includes car pixels) → depth computed as 20m ❌
Frame 2: Truck at 24m (bbox includes car pixels) → depth computed as 19m ❌
Frame 3: Car changes lane, truck bbox no longer overlaps → depth jumps to 24m
```

**Association logic:**
```python
prob_distance = laplacian_pdf(track.dRel=19m, camera_obj.dRel=24m, sigma=2.4m)
# Large distance mismatch → low probability → might create NEW track!
```

**After (mask-based depth):**
```
Frame 1: Truck mask-based depth = 25m ✅
Frame 2: Truck mask-based depth = 24m ✅
Frame 3: Truck mask-based depth = 24m ✅
# Consistent depth → reliable association → stable track ID
```

### **Problem 2: Occlusion Timeout Too Short**

**Scenario:**
1. Car directly in front of truck (truck fully occluded)
2. stereod cannot detect truck (completely hidden)
3. After 0.5s, trackd deletes truck track
4. Car changes lanes slightly → truck partially visible
5. **New truck track created** with different ID

**Impact on Longitudinal Control:**
- Sudden "appearance" of truck at 25m
- Control system thinks it's a new object → may brake aggressively
- Previous velocity/acceleration history lost

**Solution:** Longer timeout for high-confidence tracks.

---

## Proposed Modifications for Overlap/Occlusion

### **Modification 1: Add depthSource to CameraObject Schema**

Update `cereal/log.capnp`:

```capnp
struct CameraObject @0xf3d1e4a9b2c5d6e7 {
  trackId @0 :UInt64;
  dRel @1 :Float32;
  yRel @2 :Float32;
  vRel @3 :Float32;
  prob @4 :Float32;
  x @5 :List(Float32);
  y @6 :List(Float32);
  v @7 :List(Float32);
  xStd @8 :Float32;
  yStd @9 :Float32;
  vStd @10 :Float32;

  # NEW FIELDS for mask-based depth
  depthSource @11 :DepthSource;

  enum DepthSource {
    bboxCenter @0;        # Fallback: bbox-based depth (legacy)
    maskMedian @1;        # Preferred: mask-based depth (accurate)
    stereoTriangulation @2;  # Future: dual-view triangulation
  }
}
```

**Purpose:** Track which detections have reliable depth (mask-based) vs unreliable (bbox-based).

### **Modification 2: Confidence-Weighted Association**

Update `_find_match()` to prefer mask-based detections:

```python
def _find_match(self, camera_obj: log.CameraObject, camera_source: str) -> Tuple[Track | None, float]:
    if not self.tracks:
        return None, 0.0

    def match_prob(track: Track) -> float:
        # Standard association
        prob_distance = laplacian_pdf(track.dRel, camera_obj.dRel, max(abs(camera_obj.dRel) * 0.1, 1.0))
        prob_lateral = laplacian_pdf(track.yRel, camera_obj.yRel, 0.5)
        prob_velocity = laplacian_pdf(track.vRel + self.v_ego, camera_obj.vRel + self.v_ego, 2.0)
        base_prob = prob_distance * prob_lateral * prob_velocity

        # NEW: Boost probability for mask-based detections (more reliable)
        if hasattr(camera_obj, 'depthSource') and camera_obj.depthSource == log.CameraObject.DepthSource.maskMedian:
            # Mask-based depth is more accurate → tighten association threshold
            # But boost overall probability to prefer mask-based associations
            return base_prob * 1.5  # 50% boost for mask-based detections
        else:
            # Bbox-based depth less reliable
            return base_prob

    best_track = max(self.tracks.values(), key=match_prob)
    probability = match_prob(best_track)
    return (best_track, probability) if probability > ASSOCIATION_THRESHOLD else (None, 0.0)
```

### **Modification 3: Adaptive Occlusion Timeout**

**Goal:** High-confidence tracks (stereo + mask-based) survive longer occlusions.

```python
# At top of file
TRACK_TIMEOUT_BASE = 0.5  # seconds (low confidence)
TRACK_TIMEOUT_HIGH_CONF = 2.0  # seconds (high confidence stereo + mask)

# In _update_tracks(), track metadata
self.track_confidence: Dict[int, str] = {}  # 'low', 'medium', 'high'

# When creating/updating tracks
if camera_source == 'stereo' and hasattr(camera_obj, 'depthSource') and \
   camera_obj.depthSource == log.CameraObject.DepthSource.maskMedian:
    self.track_confidence[track_id] = 'high'
elif camera_source == 'stereo':
    self.track_confidence[track_id] = 'medium'
else:
    self.track_confidence[track_id] = 'low'

# In pruning logic (line 228)
for track_id in list(self.tracks.keys()):
    if track_id not in matched_ids:
        # Adaptive timeout based on track confidence
        timeout = TRACK_TIMEOUT_HIGH_CONF if self.track_confidence.get(track_id) == 'high' else TRACK_TIMEOUT_BASE

        age = current_time - self.track_last_updated.get(track_id, current_time)
        if age > timeout:
            # Delete track
            self.tracks.pop(track_id, None)
            self.track_confidence.pop(track_id, None)
            # ... rest of cleanup
```

**Impact:**
- Car behind truck, truck fully occluded → truck track survives 2s (not 0.5s)
- When car changes lanes, truck reappears → same track ID restored
- Velocity/acceleration history preserved → smooth longitudinal control

### **Modification 4: Occlusion State Tracking**

Add occlusion state to published `trackedObjects`:

```python
# In update() method (line 264)
obj.occluded = track_id not in self.last_matched_ids  # NEW field

# Confidence decay during occlusion
if obj.occluded:
    obj.prob = max(0.1, base_prob * decay)  # Decay probability
else:
    obj.prob = base_prob
```

**Cereal schema update:**
```capnp
struct TrackedObject {
  trackId @0 :UInt64;
  # ... existing fields ...
  occluded @11 :Bool;  # NEW: True if not detected this frame but track alive
}
```

**Downstream impact:**
- Longitudinal control can see `obj.occluded = True` for truck behind car
- Can choose to: (a) maintain following distance, or (b) trust prediction, or (c) increase caution
- Better than "object disappeared" → sudden deletion

---

## Implementation Checklist

### **Phase 1: Cereal Schema Updates**
- [ ] Add `depthSource` enum to `CameraObject` in `cereal/log.capnp`
  - Extend the `CameraObject` struct with a new nested enum:
    ```capnp
    struct CameraObject {
      # existing fields...
      enum DepthSource {
        unknown @0;
        bboxCenter @1;
        maskMedian @2;
      }
      depthSource @19 :DepthSource = unknown;
    }
    ```
  - Default to `unknown` so older daemons remain compatible until stereod publishes explicit values.
- [ ] Add `occluded` field to `TrackedObject` in `cereal/log.capnp`
  - Append a boolean to the end of the struct to preserve field numbering for downstream consumers:
    ```capnp
    struct TrackedObject {
      # existing fields...
      occluded @11 :Bool = false;
    }
    ```
  - Regenerate pycapnp outputs if any bindings are checked in.
- [ ] Rebuild: `scons -u -j$(nproc)`
  - Run the build from the repository root so the updated schema is compiled into `cereal`.
  - Fix any compile errors in `selfdrive/trackd` stemming from the new fields before committing.

### **Phase 2: Stereod Outputs depthSource**
- [x] Compute mask-based depth in stereod (DONE in previous step)
- [ ] Set `depthSource = maskMedian` when mask available
  - In `selfdrive/stereod/some_module.py` (double-check actual filename handling YOLO detections), set the outgoing `CameraObject.depthSource` before publishing:
    ```python
    if detection.has_mask:
        cam_obj.depthSource = log.CameraObject.DepthSource.maskMedian
        cam_obj.dRel = compute_mask_depth(detection.mask)
    ```
  - Ensure the helper gracefully skips if the enum is missing on older schema builds.
- [ ] Set `depthSource = bboxCenter` when no mask (fallback)
  - Leave the existing bbox-derived depth path untouched, but explicitly mark the enum to avoid `unknown` default:
    ```python
    else:
        cam_obj.depthSource = log.CameraObject.DepthSource.bboxCenter
        cam_obj.dRel = detection.depth_from_bbox
    ```
  - Update any unit tests or replay scripts (`selfdrive/stereod/tests/`) to expect the new enum values.

### **Phase 3: TrackD Modifications**
- [ ] Update `_find_match()` to boost mask-based detections
- [ ] Add adaptive timeout: `TRACK_TIMEOUT_HIGH_CONF = 2.0s`
- [ ] Add `self.track_confidence` dict
- [ ] Update pruning logic to use adaptive timeout
- [ ] Set `obj.occluded` flag in published `trackedObjects`

### **Phase 4: Testing**
- [ ] Test overlapping truck behind car scenario
- [ ] Verify track ID persistence during occlusion
- [ ] Verify smooth transition when truck reappears
- [ ] Check longitudinal control behavior with `occluded` flag

---

## Expected Behavior After Implementation

### **Scenario: Truck Behind Car**

**Initial State:**
```
Frame 0: Car at 15m (track ID 1, mask-based depth, confidence=high)
Frame 0: Truck at 25m (track ID 2, mask-based depth, confidence=high)
```

**Overlapping Bboxes (car partially occludes truck):**
```
Frame 10: Car at 12m (track ID 1, mask-based, updated)
Frame 10: Truck at 22m (track ID 2, mask-based, updated)
# Masks separate objects → accurate depth for both ✅
```

**Full Occlusion (truck completely behind car):**
```
Frame 20: Car at 10m (track ID 1, mask-based, updated)
Frame 20: Truck NOT DETECTED (fully occluded)
# trackd keeps track ID 2 alive, sets occluded=True
# Prediction: truck at ~20m (from last velocity)
# Timeout: 2.0s (high confidence track)
```

**Truck Reappears (car changes lanes):**
```
Frame 50 (1s later): Car at 9m (track ID 1, lateral shift)
Frame 50: Truck detected at 19m (track ID 2 re-associated ✅)
# Same track ID → longitudinal control sees continuous object
# Velocity/acceleration history preserved
```

**Control System View:**
```
Longitudinal Planner:
- Lead vehicle: track ID 1 (car at 9m)
- Secondary object: track ID 2 (truck at 19m, previously occluded)
- No sudden "new object" → smooth acceleration/braking ✅
```

---

## Integration with STARD (If Exists)

**STARD (Stereo-Assisted Radar Detection)** would fuse:
- Stereo camera tracks (from trackd)
- Radar points (velocity from Doppler)

**Modifications for Overlap Handling:**
1. Prioritize mask-based stereo depth over radar depth (radar can't separate overlapping objects)
2. Use radar velocity (Doppler) for occluded tracks (stereo can't see velocity when occluded)
3. Fused track confidence = stereo confidence × radar confidence

**Pseudocode:**
```python
def fuse_stereo_radar(stereo_tracks, radar_points):
    for track in stereo_tracks:
        matching_radar = find_closest_radar(track, radar_points)

        if track.occluded and matching_radar:
            # Occluded in stereo, but radar sees it → trust radar velocity
            fused_track = {
                'dRel': track.dRel,  # Predicted from last stereo
                'vRel': matching_radar.vRel,  # Radar Doppler (accurate)
                'confidence': 'medium'
            }
        elif not track.occluded and matching_radar:
            # Both see it → high confidence
            fused_track = {
                'dRel': track.dRel,  # Stereo mask-based depth (accurate)
                'vRel': matching_radar.vRel,  # Radar velocity
                'confidence': 'high'
            }
        else:
            # Stereo only
            fused_track = {
                'dRel': track.dRel,
                'vRel': track.vRel,
                'confidence': 'medium' if not track.occluded else 'low'
            }

    return fused_tracks
```

---

## Summary

**Current TrackD Issues:**
1. Mis-association due to inaccurate bbox-based depth from stereod
2. Short occlusion timeout (0.5s) → track ID churn during occlusion
3. No differentiation between high-confidence (mask) vs low-confidence (bbox) detections

**Solutions:**
1. ✅ **Mask-based depth in stereod** (already implemented) → accurate association
2. **Add `depthSource` to cereal schema** → trackd knows which detections are reliable
3. **Confidence-weighted association** → prefer mask-based detections
4. **Adaptive occlusion timeout** → high-confidence tracks survive 2s (not 0.5s)
5. **Occlusion state tracking** → publish `occluded` flag for downstream control

**Key Insight:**
> Overlapping object problem is fundamentally a **depth accuracy** problem.
> Mask-based depth (stereod) + smart association (trackd) = correct tracking.

**Next Steps:**
1. Update cereal schema
2. Modify stereod to output `depthSource`
3. Implement trackd modifications
4. Test with overlapping object scenarios
