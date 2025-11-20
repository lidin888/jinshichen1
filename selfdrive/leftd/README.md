# Left/Right Camera Segmentation & Overlap Handling

**Date:** 2025-10-24
**Purpose:** Document YOLOv8-seg + DepthAnythingV2 integration for left/right blind-spot cameras running on the AX-M1 PCIe accelerator (AX650N, 18 TOPS INT8).

---

## Architecture Overview

### Hardware Platform

- **Device:** PCIe accelerator (pcie2.0_2)
- **Compute:** 18 TOPS (much more powerful than RK3588 NPU's 6 TOPS)
- **Cameras:** Left & right USB cameras (1280×720 @ 20 Hz)
- **Daemons:** `leftd.py`, `rightd.py` in `selfdrive/leftd` and `selfdrive/rightd`
- **Models:** Shared binaries live in `selfdrive/modeld/models/blindspot/`

### Model Pipeline

```
USB Camera (1280×720)
    │
    ├──> YOLOv8-seg (instance segmentation)
    │    ├─ Detections: vehicles, potholes, hazards
    │    └─ Masks: pixel-precise object boundaries
    │
    ├──> DepthAnythingV2 (monocular depth estimation)
    │    └─ Depth map: per-pixel depth (0.5m - 80m)
    │
    └──> Fusion: mask pixels + depth map
         └─ 3D objects with accurate depth/lateral position
```

### Key Difference from Stereod

**Stereod (stereo cameras):**
- Depth from **stereo matching** (dual camera triangulation)
- SGBM algorithm on CPU
- Inherently more accurate depth (physical baseline)

**Leftd/Rightd (monocular cameras):**
- Depth from **DepthAnythingV2** (learned monocular depth)
- Neural network inference on PCIe accelerator
- Less accurate absolute depth, but still benefits from mask-based relative depth

**Both use same mask-based depth strategy:**
- Median depth from mask pixels (accurate for overlapping objects)
- Fallback to bbox-based depth (non-segmentation models)
- Set `depthSource` field for trackd prioritization

---

## Implementation Details

### 1. **Mask-Based Depth Computation** (leftd.py:293-311, rightd.py:292-310)

Same algorithm as stereod:

```python
if det.has_mask:
    # Resize mask to match camera resolution
    mask_resized = det.mask
    if det.mask.shape != (self.height, self.width):
        mask_resized = cv2.resize(det.mask.astype(np.uint8),
                                  (self.width, self.height),
                                  interpolation=cv2.INTER_NEAREST).astype(bool)

    # Extract mask region within bbox
    mask_roi = mask_resized[y1_i:y2_i, x1_i:x2_i]

    # Combine mask with monocular depth validity
    valid_mask = np.isfinite(depth_roi) & (depth_roi > 0.1) & mask_roi

    # Compute median depth from mask pixels
    depth = float(np.median(depth_roi[valid_mask]))
    depth_source = log.CameraObject.DepthSource.maskMedian
```

**Key Insight:** Even though DepthAnythingV2's absolute depth may be less accurate than stereo, the **relative depth between mask-separated objects** is still more accurate than bbox-based.

### 2. **Weighted Centroid from Mask** (leftd.py:342-350, rightd.py:341-349)

For 3D camera-to-road projection, use mask pixels for centroid:

```python
if det.has_mask:
    # Use mask pixels for weighted centroid (pixel-precise location)
    mask_weights = valid_mask.astype(np.float32)
    mask_weight_sum = float(np.sum(mask_weights))
    u_weighted = float(np.sum(mask_weights * uu) / mask_weight_sum)
    v_weighted = float(np.sum(mask_weights * vv) / mask_weight_sum)
else:
    # Use Gaussian weights for weighted centroid (bbox-based)
    u_weighted = float(np.sum(weights * uu) / weight_sum)
    v_weighted = float(np.sum(weights * vv) / weight_sum)
```

### 3. **depthSource Field** (leftd.py:386, rightd.py:385)

```python
obj.depthSource = depth_source  # maskMedian (accurate) or bboxCenter (fallback)
```

TrackD will use this to:
- **Boost** mask-based detections in association (50% higher probability)
- **Extend** occlusion timeout to 2.0s for high-confidence tracks
- **Prioritize** mask-based detections over bbox-based in fusion

---

## Overlapping Object Scenarios

### **Scenario 1: Motorcycle Behind Car (Left Blind Spot)**

**Without Masks (bbox-based depth):**
```
Car bbox:   [150, 200, 400, 450]
Bike bbox:  [300, 250, 500, 420]  ← Overlaps!

DepthAnythingV2 depth map:
├─ Car region: 8m average
├─ Bike region: 12m average
└─ Overlap region: Mixed 8-12m

Bbox-based depth:
├─ Car:  depth_map[325, 275] = 9m  ❌ (includes bike pixels!)
└─ Bike: depth_map[335, 360] = 11m ❌ (includes car pixels!)
```

**With Masks (mask-based depth):**
```
Car mask:  [pixels only on car]
Bike mask: [pixels only on bike]  ← SEPARATED!

Mask-based depth:
├─ Car:  median(depth_map[car_mask])  = 8m  ✅ CORRECT
└─ Bike: median(depth_map[bike_mask]) = 12m ✅ CORRECT
```

**TrackD Result:**
- Car at 8m → Lead vehicle (closer)
- Bike at 12m → Secondary object (farther)
- Both tracks stable with correct IDs
- Longitudinal control follows car, not bike

### **Scenario 2: Truck Occludes Car (Right Blind Spot)**

**Timeline:**
```
Frame 1-20:  Truck + Car both visible (both mask-based, high confidence)
Frame 21-40: Truck fully occludes car (car track alive via prediction, occluded=True)
Frame 41:    Truck moves, car reappears (car track restored, same ID)
```

**TrackD Behavior:**
- Car track confidence: `high` (mask-based depth)
- Occlusion timeout: 2.0s (not 0.5s)
- After 1s occlusion (frame 21-40), car track still alive
- Frame 41: Car re-detected → same track ID restored
- **No spurious "new object" appearance**

---

## Configuration

### Environment Variables

**Left Camera:**
```bash
# YOLOv8-seg segmentation model (on PCIe accelerator)
export LEFT_YOLO_MODEL="/path/to/yolov8n_seg_pcie.onnx"  # Or RKNN for accelerator
export LEFT_YOLO_FORMAT="yolov8"
export LEFT_YOLO_INPUT="640x640"
export LEFT_YOLO_CONF="0.25"
export LEFT_YOLO_NMS="0.45"

# DepthAnythingV2 monocular depth (on PCIe accelerator)
export LEFT_DEPTH_MODEL="/path/to/depth_anything_v2_pcie.onnx"
export LEFT_DEPTH_INPUT="512x288"
export LEFT_DEPTH_SCALE="1.0"
export LEFT_DEPTH_MIN="0.5"
export LEFT_DEPTH_MAX="80.0"
export LEFT_DEPTH_INTERVAL="1"  # Run depth every frame (18 TOPS headroom can handle it)
```

**Right Camera (similar):**
```bash
export RIGHT_YOLO_MODEL="/path/to/yolov8n_seg_pcie.onnx"
export RIGHT_YOLO_FORMAT="yolov8"
export RIGHT_DEPTH_MODEL="/path/to/depth_anything_v2_pcie.onnx"
# ... (rest same as left)
```

**Or use shared settings:**
```bash
export SIDE_YOLO_MODEL="/path/to/yolov8n_seg_pcie.onnx"
export SIDE_YOLO_FORMAT="yolov8"
export SIDE_DEPTH_MODEL="/path/to/depth_anything_v2_pcie.onnx"
# ... (applies to both left and right)
```

### Model Requirements

**YOLOv8-seg:**
- Input: 640×640 RGB
- Output: 13 tensors (12 detection + 1 proto)
- Format: ONNX or accelerator-specific
- Classes: Vehicles (car, truck, bus, motorcycle, bicycle) + potholes/hazards
- **Note:** Needs retraining for vehicle classes (current models may be TACO/COCO)

**DepthAnythingV2:**
- Input: 512×288 (or 518×518 for higher accuracy)
- Output: Depth map (normalized 0-1, scaled to meters)
- Format: ONNX or accelerator-specific
- Pre-trained on diverse datasets (better generalization than stereo)

---

## Comparison: Stereo vs Monocular Depth

### Stereod (Stereo Matching)

**Advantages:**
- **Accurate absolute depth** (physical baseline + triangulation)
- **Reliable at all ranges** (0.5m - 80m)
- **No learning bias** (pure geometry)

**Limitations:**
- Requires **two cameras** with calibration
- **Compute-intensive** SGBM algorithm on CPU
- **Fails on textureless** surfaces (e.g., white wall)

### Leftd/Rightd (DepthAnythingV2)

**Advantages:**
- **Single camera** (simpler hardware)
- **GPU/NPU accelerated** (fast inference)
- **Handles textureless** surfaces (learned priors)
- **Runs on powerful accelerator** (AX650N 18 TOPS)

**Limitations:**
- **Less accurate absolute depth** (learned, not measured)
- **Scale ambiguity** without external cues
- **Domain shift** if training data differs from deployment

### Why Mask-Based Depth Still Helps

Even with less accurate monocular depth, **masks solve overlapping object problem**:

```
Monocular depth map (DepthAnythingV2):
├─ Car region:  8m  (±20% error → 6.4m - 9.6m)
├─ Bike region: 12m (±20% error → 9.6m - 14.4m)
└─ No overlap: ranges don't overlap! ✅

Bbox-based depth (mixed pixels):
├─ Car bbox:  9.5m  (±30% error → 6.7m - 12.4m)  ← INCLUDES BIKE!
└─ Bike bbox: 10.5m (±30% error → 7.4m - 13.7m)  ← INCLUDES CAR!
└─ Ranges overlap → ambiguous! ❌
```

**Key insight:** Mask-based depth reduces **variance** (more precise), even if monocular depth has higher **bias** (less accurate).

---

## Integration with TrackD

TrackD already updated to handle mask-based detections from all cameras:

```python
# In trackd.py:144-162
def _find_match(self, camera_obj: log.CameraObject, camera_source: str):
    # ...
    # Boost probability for mask-based detections (more reliable)
    if camera_source in ('stereo', 'leftRear', 'rightRear') and \
       hasattr(camera_obj, 'depthSource') and \
       camera_obj.depthSource == log.CameraObject.DepthSource.maskMedian:
        return base_prob * 1.5  # 50% boost for mask-based detections
    return base_prob
```

**All cameras treated equally:**
- Stereo (mask + stereo depth): HIGH confidence
- Left/Right (mask + monocular depth): HIGH confidence
- Stereo (bbox + stereo depth): MEDIUM confidence
- Left/Right (bbox + monocular depth): MEDIUM confidence
- Vision-only (no depth): LOW confidence

**Adaptive timeout:**
- HIGH confidence: 2.0s occlusion timeout
- MEDIUM confidence: 0.5s occlusion timeout
- Enables stable tracking during temporary occlusion

---

## Benefits for Blind-Spot Detection

### **1. Accurate Lateral Position**

Blind-spot cameras see objects at **steep angles** (±90° from ego vehicle):

```
Ego vehicle: ═══════════════
             ║             ║
Left camera: ║  ←─ Bike    ║
             ║             ║
             ═══════════════
```

**Problem:** Bbox center may be skewed by perspective distortion.

**Solution:** Mask centroid provides **pixel-precise lateral position** → accurate `yRel` (lateral distance).

### **2. Multi-Object Separation**

Blind spots often have **multiple overlapping objects**:
- Motorcycle behind car
- Pedestrian near bike
- Truck partially occluding car

**Masks separate all objects** → trackd maintains stable IDs → longitudinal control selects correct lead.

### **3. Occlusion Robustness**

Blind-spot objects frequently **enter/exit** field of view:
- Car changing lanes → occludes bike temporarily
- 2.0s timeout keeps bike track alive → smooth re-association

---

## Testing Checklist

### Unit Tests
- [ ] Mask-based depth computation (median from mask pixels)
- [ ] Weighted centroid from mask (vs Gaussian from bbox)
- [ ] depthSource field set correctly (maskMedian vs bboxCenter)

### Integration Tests
- [ ] LeftD + YOLOv8-seg + DepthAnythingV2 on PCIe accelerator
- [ ] RightD + YOLOv8-seg + DepthAnythingV2 on PCIe accelerator
- [ ] TrackD fusion of stereo + left + right detections
- [ ] Confidence-weighted association (mask-based boosted)

### Scenario Tests
- [ ] Motorcycle behind car (left blind spot) → both tracked separately
- [ ] Truck occludes car (right blind spot) → car track survives 2s
- [ ] Pedestrian near bike → correct lateral separation
- [ ] Lane change with multiple overlapping objects → stable track IDs

### Health Monitoring & Fail-safes
- Automatic camera reconnection with cooldown (`LEFT_RESTART_COOLDOWN_SEC`, `RIGHT_RESTART_COOLDOWN_SEC`).
- Depth maps expire after `LEFT_DEPTH_STALE_SEC` / `RIGHT_DEPTH_STALE_SEC` to avoid replaying stale perceptions.
- Params publish camera/model health: `RearLeftCameraReady`, `RearLeftYoloReady`, `RearLeftDepthReady` and the corresponding `RearRight*` keys.
- Health flags stay false until the first successful frame/model inference, providing reliable readiness signals for higher-level monitors.

---

## Summary

**Key Changes:**
1. ✅ YOLOv8-seg support in leftd/rightd (same as stereod)
2. ✅ Mask-based depth from DepthAnythingV2 (monocular)
3. ✅ depthSource field set (maskMedian vs bboxCenter)
4. ✅ TrackD already handles mask-based detections from all cameras

**Benefits:**
- Accurate blind-spot object detection
- Correct handling of overlapping objects (motorcycle behind car)
- Robust to occlusion (2.0s timeout for high-confidence tracks)
- Better lane change safety (precise lateral position)

**Hardware:**
- PCIe accelerator (18 TOPS) can easily run YOLOv8-seg + DepthAnythingV2 at 20 Hz
- No NPU budget impact (runs on separate accelerator)
- DepthAnythingV2 already integrated (just needed mask-based depth)

**Next Steps:**
1. Deploy YOLOv8-seg models to PCIe accelerator (ONNX or accelerator format)
2. Test on real hardware with overlapping object scenarios
3. Tune DepthAnythingV2 scale factor for accurate absolute depth
4. Validate trackd fusion with all 3 camera sources (stereo + left + right)
