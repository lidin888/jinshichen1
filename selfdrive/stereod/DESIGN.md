# Stereod Enhancement Design

**Date:** 2025-10-24
**Status:** Approved Architecture
**NPU Target:** RK3588 (6 TOPS), driverd runs on PCIe accelerator

---

## Overview

Enhanced stereod for multi-object tracking with road surface segmentation, using stereo depth maps for accurate 3D positioning. Targets vehicle detection, pothole/hazard identification, and drivable area computation.

---

## Architecture

```
┌────────────────────────────────────────────────────────────┐
│                   Enhanced stereod                          │
│                                                             │
│  Left + Right Cameras ──▶ Stereo Match ──▶ Depth Map (XYZ) │
│                                                 ║           │
│  Left Rectified ──▶ YOLOv8n-seg ──▶ Detections ╣           │
│                                      (masks)    ║           │
│                                                 ║           │
│  [Optional] Left ──▶ PP-LiteSeg ──▶ Road Masks ╣           │
│                                                 ║           │
│                                                 ▼           │
│                          3D Projection                      │
│                          (depth lookup per mask pixel)      │
│                                    │                        │
│                                    ▼                        │
│                    Object Classification                    │
│                    - Height > 1m → Vehicle                  │
│                    - Ground blob → Pothole/Hazard           │
│                    - Road mask → Drivable area              │
│                                    │                        │
│                                    ▼                        │
│                    Temporal Tracking (SORT)                 │
│                    - Vehicle tracker                        │
│                    - Hazard tracker                         │
│                                    │                        │
│                                    ▼                        │
│                    stereoCameraObjects {                    │
│                      vehicles: [trackId, 3D pos, velocity]  │
│                      hazards: [trackId, 3D pos, type]       │
│                      roadSurface: [3D polygons]             │
│                    }                                        │
└────────────────────────────────────────────────────────────┘
```

---

## Key Design Decisions

### 1. **Single Camera for Detection (LEFT)**
- **Rationale:** Depth map already computed from both cameras via stereo matching
- **Efficiency:** No redundant inference; depth lookup at detection coordinates
- **Choice:** LEFT camera chosen as reference (standard stereo convention)
- **No LHD/RHD bias:** Works for Thailand (RHD) and other markets

### 2. **YOLOv8n-seg for Instance Segmentation**
- **Model:** `yolov8n_seg_rk3588.rknn` (available in ~/lubancat)
- **Output:** Bounding boxes + pixel-precise masks (blobs) per object
- **Classes:** Vehicles (car, truck, bus, motorcycle, bicycle) + potholes/hazards
- **Benefits:**
  - Pixel-accurate 3D positioning (median depth across mask pixels)
  - Separate overlapping objects (e.g., bike next to car)
  - Shape analysis for hazard classification (circular pothole vs crack)
  - Better free-space computation (remove exact object pixels)
- **NPU Cost:** ~1.5 TOPS @ 15 Hz

### 3. **PP-LiteSeg for Road Segmentation (Optional)**
- **Model:** PP-LiteSeg ONNX → convert to RKNN (requires x86_64 PC)
- **Output:** Semantic road/lane/background masks
- **Use case:** Continuous drivable surface detection
- **NPU Cost:** ~1.0 TOPS @ 15 Hz
- **Status:** Optional enhancement; can compute free-space from depth map + YOLO initially

### 4. **Temporal Tracking**
- **Algorithm:** SORT (Simple Online Realtime Tracking)
- **Implementation:** CPU-based (no NPU cost)
- **Features:**
  - Separate trackers for vehicles and hazards
  - Stable trackIds across frames
  - Velocity estimation for vehicles
- **Fallback:** ByteTrack if better occlusion handling needed

### 5. **3D Projection Strategy**
- **With segmentation masks:**
  ```python
  mask_pixels = detection.mask > 0.5
  depth_values = depth_map[mask_pixels]
  obj_depth = np.median(depth_values[depth_values > 0.1])
  ```
- **Without masks (bbox fallback):**
  ```python
  center_x, center_y = bbox_center(detection.bbox)
  obj_depth = depth_map[center_y, center_x]
  ```

### 6. **Free-Space Computation**
- **Method 1:** Depth-based (if no PP-LiteSeg)
  - Extract ground plane from depth map
  - Remove YOLO-detected obstacle regions
  - Compute largest connected free-space component
- **Method 2:** Semantic segmentation (with PP-LiteSeg)
  - Use road mask directly + depth for 3D coordinates

---

## NPU Budget

| Component | Model | TOPS | FPS | Notes |
|-----------|-------|------|-----|-------|
| **modeld** | vision + policy | 3.5 | 20 Hz | Main driving model |
| **driverd** | driver monitoring | 0.0 | 10 Hz | Runs on PCIe accelerator |
| **stereod** | YOLOv8n-seg | 1.5 | 15 Hz | Instance segmentation |
| **stereod** | PP-LiteSeg (opt) | 1.0 | 15 Hz | Road segmentation |
| **Total (without PP-LiteSeg)** | | **5.0** | | ✅ 1.0 TOPS headroom |
| **Total (with PP-LiteSeg)** | | **6.0** | | ✅ Perfect fit |

---

## Implementation Phases

### **Phase 1: YOLOv8n-seg + Tracking** (Priority)
1. Extend `yolo_rknn.py` to parse segmentation masks
2. Enable YOLOv8n-seg in stereod via environment variables
3. Implement 3D projection using depth map + masks
4. Add object classification (vehicles vs hazards by 3D properties)
5. Implement SORT tracking for stable trackIds
6. Update `stereoCameraObjects` cereal message schema
7. Compute depth-based free-space

**NPU:** 5.0 TOPS ✅

### **Phase 2: PP-LiteSeg Integration** (Optional Enhancement)
1. Obtain PP-LiteSeg ONNX model (Paddle export)
2. Convert to RKNN on x86_64 PC with quantization
3. Add PP-LiteSeg inference wrapper in stereod
4. Fuse semantic road masks with depth map
5. Replace heuristic free-space with semantic approach

**NPU:** 6.0 TOPS ✅

---

## Model Requirements

### **YOLOv8n-seg**
- **Location:** `~/lubancat/lubancat_ai_manual_code/example/garbage_detection/model/yolov8n_seg_rk3588.rknn`
- **Status:** ✅ Available
- **Input:** 640×640 RGB
- **Output:** Bounding boxes + 32×32 mask prototypes → upsampled to bbox size
- **Classes:** Need retraining/fine-tuning for:
  - Vehicles: car, truck, bus, motorcycle, bicycle, person (COCO base)
  - Hazards: pothole, bump, crack, road damage (custom)

### **PP-LiteSeg (Optional)**
- **Location:** Need to convert from ONNX
- **Status:** ⏳ Conversion required (x86_64 PC + rknn-toolkit2)
- **Input:** 512×512 RGB
- **Output:** Semantic segmentation map (road, lane, background)
- **Source:** Paddle model pretrained on Cityscapes/CULane

---

## Configuration

### **Environment Variables**

```bash
# Enable YOLOv8n-seg
export STEREO_YOLO_MODEL="/home/vcar/lubancat/.../yolov8n_seg_rk3588.rknn"
export STEREO_YOLO_FORMAT="yolov8"
export STEREO_YOLO_INPUT="640x640"
export STEREO_YOLO_CONF="0.25"
export STEREO_YOLO_NMS="0.45"

# Reference camera (left or right)
export STEREO_REFERENCE_CAMERA="left"  # default

# Optional: PP-LiteSeg
export STEREO_PPLITESEG_MODEL="/path/to/pp_liteseg_rk3588.rknn"
export STEREO_PPLITESEG_INPUT="512x512"
```

---

## Cereal Message Schema Updates

### **Enhanced stereoCameraObjects**

```capnp
struct StereoCameraObjects {
  objects @0 :List(CameraObject);  # All tracked objects

  # Additional fields for enhanced output:
  vehicleObjects @1 :List(CameraObject);     # Filtered vehicles
  hazardObjects @2 :List(CameraObject);      # Filtered hazards (potholes, etc.)
  freeSpacePolygon @3 :List(Point2D);        # Drivable area boundary
  roadSurfaceMask @4 :Data;                  # Optional: PP-LiteSeg output
}

struct CameraObject {
  trackId @0 :Int32;
  dRel @1 :Float32;      # Distance (m)
  yRel @2 :Float32;      # Lateral position (m)
  vRel @3 :Float32;      # Relative velocity (m/s)
  prob @4 :Float32;      # Detection confidence
  x @5 :List(Float32);   # Bbox [x1, x2]
  y @6 :List(Float32);   # Bbox [y1, y2]

  # New fields for segmentation:
  mask @7 :Data;         # Compressed segmentation mask
  objectType @8 :ObjectType;

  enum ObjectType {
    unknown @0;
    vehicle @1;
    pothole @2;
    bump @3;
    crack @4;
  }
}
```

---

## Testing Strategy

1. **Unit tests:**
   - YOLO mask parsing
   - 3D projection accuracy
   - Tracking association

2. **Integration tests:**
   - Full stereod pipeline with test frames
   - Depth map + detection fusion
   - Message publishing

3. **Real-world validation:**
   - Route replay with stereo camera data
   - NPU utilization monitoring
   - Detection quality metrics (mAP, tracking stability)

---

## Future Enhancements

1. **Model optimization:**
   - INT8 quantization for faster inference
   - Prune PP-LiteSeg for <0.8 TOPS
   - Multi-task model (single network for detection + segmentation)

2. **Advanced tracking:**
   - Kalman filter for velocity smoothing
   - Re-identification across occlusions
   - Multi-camera fusion (stereo + road camera)

3. **Pothole-specific features:**
   - Depth-based severity estimation (pothole depth calculation)
   - Shape-based classification (circular vs linear cracks)
   - Temporal aggregation (build pothole map)

---

## References

- Current stereod: `selfdrive/stereod/stereod.py`
- YOLO detector: `selfdrive/modeld/vision/yolo_rknn.py`
- Lubancat examples: `~/lubancat/lubancat_ai_manual_code/example/`
- RKNN conversion: `tools/rknn/convert_models.py`
