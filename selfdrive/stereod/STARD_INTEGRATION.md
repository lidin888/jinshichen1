# STARD Integration with YOLOv8-seg Masks

**Date:** 2025-10-24
**Question:** Should we modify STARD longitudinal control for overlapping object handling?

**Answer:** YES! STARD needs updates to use mask-based depth for accurate distance estimation.

---

## Background

**STARD (Stereo-Assisted Radar Detection)** combines:
- Stereo camera 3D object tracking
- Radar detections
- Fusion for robust longitudinal control

**Problem:** Current STARD uses bbox-based depth → inaccurate for overlapping objects

**Solution:** Use mask-based depth from YOLOv8-seg → correct distance for overlapping objects

---

## Modifications Needed

### 1. **StereoCameraObjects Message Enhancement**

Add mask-aware depth to cereal schema:

```capnp
# In cereal/log.capnp
struct CameraObject {
  trackId @0 :Int32;
  dRel @1 :Float32;              # Distance (m) - NOW FROM MASK PIXELS
  yRel @2 :Float32;              # Lateral position (m)
  vRel @3 :Float32;              # Relative velocity (m/s)
  prob @4 :Float32;              # Detection confidence
  x @5 :List(Float32);           # Bbox [x1, x2]
  y @6 :List(Float32);           # Bbox [y1, y2]

  # NEW FIELDS:
  mask @7 :Data;                 # Compressed segmentation mask
  depthSource @8 :DepthSource;   # How depth was computed

  enum DepthSource {
    bboxCenter @0;               # Fallback: depth from bbox center
    maskMedian @1;               # PREFERRED: median depth from mask pixels
    stereoTriangulation @2;      # Future: triangulation from dual views
  }
}
```

### 2. **Stereod: Compute Mask-Based Depth**

Update `stereod.py` to compute depth from mask pixels:

```python
# In selfdrive/stereod/stereod.py

def _detections_to_camera_objects(self, detections: List[Detection], xyz_map: np.ndarray) -> List[log.CameraObject]:
    objects: List[log.CameraObject] = []

    for det in detections:
        x1, y1, x2, y2 = det.bbox
        x1_i, y1_i = int(max(0, min(self.left_cam.W - 1, math.floor(x1)))), int(max(0, min(self.left_cam.H - 1, math.floor(y1))))
        x2_i, y2_i = int(max(0, min(self.left_cam.W - 1, math.ceil(x2)))), int(max(0, min(self.left_cam.H - 1, math.ceil(y2))))

        if x2_i <= x1_i or y2_i <= y1_i:
            continue

        # NEW: Use mask pixels if available
        if det.has_mask:
            # Extract mask pixels within bbox
            mask_roi = det.mask[y1_i:y2_i, x1_i:x2_i]
            xyz_roi = xyz_map[y1_i:y2_i, x1_i:x2_i]

            # Get depth values ONLY from mask pixels
            z_vals = xyz_roi[:, :, 2]
            x_vals = xyz_roi[:, :, 0]

            # Mask out non-object pixels
            valid_mask = np.isfinite(z_vals) & (z_vals > 0.1) & mask_roi

            if not np.any(valid_mask):
                continue

            # Compute median depth from mask pixels (robust to outliers)
            depth = float(np.median(z_vals[valid_mask]))
            lateral = float(-np.median(x_vals[valid_mask]))

            depth_source = log.CameraObject.DepthSource.maskMedian
        else:
            # FALLBACK: Use weighted average of bbox (old method)
            roi_xyz = xyz_map[y1_i:y2_i, x1_i:x2_i]
            z_vals = roi_xyz[:, :, 2]
            x_vals = roi_xyz[:, :, 0]
            valid_mask = np.isfinite(z_vals) & (z_vals > 0.1)

            if not np.any(valid_mask):
                continue

            # Weighted average (old method)
            h_roi, w_roi = z_vals.shape
            yy, xx = np.meshgrid(np.linspace(0, 1, h_roi), np.linspace(0, 1, w_roi), indexing='ij')
            weights = np.exp(-(((xx - 0.5) ** 2 + (yy - 0.5) ** 2) / (2 * 0.25 ** 2)))
            weights[~valid_mask] = 0.0
            weight_sum = float(np.sum(weights))

            if weight_sum < 1e-3:
                continue

            depth = float(np.sum(weights * z_vals) / weight_sum)
            lateral = float(-np.sum(weights * x_vals) / weight_sum)

            depth_source = log.CameraObject.DepthSource.bboxCenter

        if depth <= 0.1 or depth > MAX_DEPTH_METERS:
            continue

        obj = log.CameraObject.new_message()
        obj.trackId = -1  # Will be assigned by tracker
        obj.dRel = depth
        obj.yRel = lateral
        obj.vRel = 0.0
        obj.prob = det.score
        obj.x = [float(x1), float(x2)]
        obj.y = [float(y1), float(y2)]
        obj.v = []
        obj.xStd = 0.5  # Uncertainty
        obj.yStd = 0.5
        obj.vStd = 1.0
        obj.depthSource = depth_source
        # obj.mask = compress_mask(det.mask) if det.has_mask else None  # Optional

        objects.append(obj)

    return objects
```

### 3. **STARD: Prioritize Mask-Based Detections**

Update `stard.py` to prefer mask-based depth:

```python
# In selfdrive/stard/stard.py (or wherever STARD lives)

def fuse_stereo_radar(stereo_objects, radar_points):
    """
    Fuse stereo camera objects with radar detections.
    Prioritize objects with mask-based depth (more accurate).
    """

    # Sort stereo objects by reliability
    stereo_objects_sorted = sorted(
        stereo_objects,
        key=lambda obj: (
            obj.depthSource == log.CameraObject.DepthSource.maskMedian,  # Prefer mask-based
            obj.prob  # Then by confidence
        ),
        reverse=True
    )

    fused_tracks = []

    for stereo_obj in stereo_objects_sorted:
        # Find matching radar point
        matching_radar = find_closest_radar_point(stereo_obj, radar_points)

        if matching_radar:
            # Fuse: Use radar for velocity, stereo for lateral position
            if stereo_obj.depthSource == log.CameraObject.DepthSource.maskMedian:
                # High confidence in stereo depth (from mask)
                # Use stereo depth, radar velocity
                fused_track = {
                    'dRel': stereo_obj.dRel,  # Stereo depth (accurate from mask)
                    'yRel': stereo_obj.yRel,  # Stereo lateral
                    'vRel': matching_radar.vRel,  # Radar velocity (Doppler)
                    'source': 'stereo_mask_radar'
                }
            else:
                # Lower confidence in stereo depth (bbox center)
                # Average stereo and radar depth
                fused_track = {
                    'dRel': (stereo_obj.dRel + matching_radar.dRel) / 2,
                    'yRel': stereo_obj.yRel,
                    'vRel': matching_radar.vRel,
                    'source': 'stereo_bbox_radar_avg'
                }
        else:
            # No radar match: use stereo only
            if stereo_obj.depthSource == log.CameraObject.DepthSource.maskMedian:
                # Trust mask-based depth even without radar
                fused_track = {
                    'dRel': stereo_obj.dRel,
                    'yRel': stereo_obj.yRel,
                    'vRel': stereo_obj.vRel,  # From temporal tracking
                    'source': 'stereo_mask_only'
                }
            else:
                # Lower confidence without radar
                fused_track = {
                    'dRel': stereo_obj.dRel,
                    'yRel': stereo_obj.yRel,
                    'vRel': 0.0,  # Unknown velocity
                    'source': 'stereo_bbox_only'
                }

        fused_tracks.append(fused_track)

    return fused_tracks
```

### 4. **Longitudinal Control: Use Fused Tracks**

Update `longitudinald.py` to consume STARD fused tracks:

```python
# In selfdrive/controls/lib/longitudinal_planner.py

def get_lead_vehicle(fused_tracks, v_ego):
    """
    Select lead vehicle for following.
    Prioritize mask-based detections (more reliable).
    """

    # Filter to in-lane objects only
    in_lane_tracks = [t for t in fused_tracks if is_in_lane(t, v_ego)]

    if not in_lane_tracks:
        return None

    # Sort by distance (closest first)
    in_lane_tracks.sort(key=lambda t: t['dRel'])

    # Return closest in-lane object
    lead = in_lane_tracks[0]

    # Log source for debugging
    if lead['source'] == 'stereo_mask_radar':
        print(f"📍 Lead vehicle at {lead['dRel']:.1f}m (mask+radar, high confidence)")
    elif lead['source'] == 'stereo_bbox_radar_avg':
        print(f"📍 Lead vehicle at {lead['dRel']:.1f}m (bbox+radar, medium confidence)")
    else:
        print(f"📍 Lead vehicle at {lead['dRel']:.1f}m (stereo only, source={lead['source']})")

    return lead
```

---

## Impact on Overlapping Objects

### Before (Bbox-Based Depth):
```
Truck (bbox) overlaps Car (bbox)
├─ Truck bbox: [100, 50, 400, 300]
├─ Car bbox:   [200, 150, 350, 280]  ← Overlaps!
│
├─ Depth computation (bbox center):
│  ├─ Truck: depth_map[175, 250] = 18m  ← WRONG (includes car pixels!)
│  └─ Car:   depth_map[215, 275] = 17m  ← WRONG (includes truck pixels!)
│
└─ STARD picks closest: 17m (car) ← Incorrect, should be 15m
```

### After (Mask-Based Depth):
```
Truck (mask) + Car (mask)
├─ Truck mask: [pixels only on truck]
├─ Car mask:   [pixels only on car]  ← SEPARATED!
│
├─ Depth computation (mask median):
│  ├─ Truck: median(depth_map[truck_mask]) = 25m  ← CORRECT!
│  └─ Car:   median(depth_map[car_mask])   = 15m  ← CORRECT!
│
└─ STARD picks closest: 15m (car) ✅ CORRECT
```

---

## Implementation Checklist

- [x] YOLOv8-seg mask parsing in `yolo_rknn.py` ✅
- [x] Detection dataclass with `mask` field ✅
- [ ] Update cereal schema: add `mask`, `depthSource` to `CameraObject`
- [ ] Stereod: compute mask-based depth in `_detections_to_camera_objects`
- [ ] STARD: prioritize mask-based detections in fusion
- [ ] Longitudinal control: use fused tracks with confidence weighting
- [ ] Test overlapping object scenarios (truck behind car, car behind bike)

---

## Testing Strategy

### Test 1: Overlapping Truck Behind Car
```python
# Route replay with known overlapping scene
route = "truck_behind_car_route_segment"
stereo_objects = replay_stereod(route)

# Find truck and car detections
truck = [obj for obj in stereo_objects if obj.label == "truck"][0]
car = [obj for obj in stereo_objects if obj.label == "car"][0]

# ASSERT: Both have mask-based depth
assert truck.depthSource == DepthSource.maskMedian
assert car.depthSource == DepthSource.maskMedian

# ASSERT: Car is closer
assert car.dRel < truck.dRel
assert car.dRel ≈ 15.0
assert truck.dRel ≈ 25.0

# STARD fusion
fused = stard_fuse(stereo_objects, radar_points)
lead = get_lead_vehicle(fused, v_ego=25.0)

# ASSERT: Following car, not truck
assert lead.dRel ≈ 15.0  ✅
```

---

## Summary

**Yes, modify STARD to use mask-based depth!**

### Changes:
1. **Cereal schema:** Add `depthSource` field
2. **Stereod:** Compute median depth from mask pixels (not bbox)
3. **STARD:** Prioritize mask-based detections (higher confidence)
4. **Longitudinal control:** Use fused tracks with proper lead selection

### Benefits:
- ✅ Correct distance for overlapping objects
- ✅ Improved safety (no false braking or insufficient braking)
- ✅ Better ACC performance (smooth following distance)
- ✅ Works with radar fusion (mask depth + radar velocity)

---

## References

- YOLOv8-seg: `selfdrive/modeld/vision/yolo_rknn.py`
- Stereod 3D projection: `selfdrive/stereod/stereod.py:314`
- STARD (if exists): `selfdrive/stard/` or integrated in `trackd`
- Longitudinal control: `selfdrive/controls/lib/longitudinal_planner.py`
