# Camera Pipeline Quick Reference

## Architecture at a Glance

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        ENHANCED OPENPILOT VISION                        │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  RK3588 NPU (6.0 TOPS Budget):                                         │
│  ├─ modeld (vision + policy)              3.5 TOPS  20 Hz ✅          │
│  ├─ stereod (stereo cameras)                                            │
│  │  ├─ SGBM stereo matching              CPU       15 Hz                │
│  │  ├─ YOLOv8n-seg (YOLO)                1.5 TOPS  15 Hz               │
│  │  └─ PP-LiteSeg (road seg, optional)   1.0 TOPS  7.5 Hz              │
│  └─ Total RK3588: 6.0 TOPS (PERFECT FIT) ✅                           │
│                                                                          │
│  PCIe Accelerator (AX-M1, 18 TOPS Shared INT8):                       │
│  ├─ leftd (rear-left USB camera)                                        │
│  │  ├─ YOLOv8n-seg (YOLO)                1-2 TOPS  20 Hz               │
│  │  └─ DepthAnythingV2 (AXCL preferred)  1-2 TOPS  20 Hz               │
│  ├─ rightd (rear-right USB camera)                                      │
│  │  ├─ YOLOv8n-seg (YOLO)                1-2 TOPS  20 Hz               │
│  │  └─ DepthAnythingV2 (AXCL preferred)  1-2 TOPS  20 Hz               │
│  ├─ driverd (driver monitoring)          1-2 TOPS  10 Hz               │
│  └─ Total PCIe: ~8-10 TOPS (~45-55% utilization) ✅ PLENTY HEADROOM   │
│                                                                          │
└─────────────────────────────────────────────────────────────────────────┘
```

## Three Camera Systems

### 1. STEREOD (Factory Stereo Pair)
- **Cameras:** Left + Right stereo cameras (640×480)
- **FPS:** 15 Hz target (depth limited by SGBM)
- **Depth Method:** Stereo matching (SGBM on CPU, 80-150ms)
- **Accuracy:** High (±5-10% with calibration)
- **Output:** 
  - Stereo depth map (monocular depth equivalent)
  - XYZ point cloud (for voxeld)
  - Optional: YOLOv8n-seg detections, PP-LiteSeg road segmentation
- **Hardware:** RK3588 CPU (SGBM) + NPU (YOLO/PP-LiteSeg)

**Key Files:**
- Implementation: `/selfdrive/stereod/stereod.py` (1165 lines)
- Design: `/selfdrive/stereod/DESIGN.md`
- Calibration: `/selfdrive/stereod/calibration.py`

### 2. LEFTD (Rear-Left Blind-Spot)
- **Camera:** USB rear-left camera (1280×720)
- **FPS:** 20 Hz (lightweight models)
- **Depth Method:** Monocular (DepthAnythingV2 via AXCL)
- **Accuracy:** Moderate (±20-30% monocular)
- **Benefits:** Handles textureless surfaces, 2 TOPS on PCIe
- **Output:**
  - rearLeftObjects: YOLOv8n-seg detections + monocular depth
  - rearLeftCameraState: health/performance info
  - VisionIPC: raw frames for debugging
- **Hardware:** PCIe accelerator (AXCL runtime)

**Key Files:**
- Implementation: `/selfdrive/leftd/leftd.py` (617 lines)
- Architecture: `/selfdrive/leftd/README.md`
- Tests: `/selfdrive/leftd/tests/test_detections.py`

### 3. RIGHTD (Rear-Right Blind-Spot)
- **Camera:** USB rear-right camera (1280×720)
- **FPS:** 20 Hz (lightweight models)
- **Depth Method:** Monocular (DepthAnythingV2)
- **Status:** Similar to leftd but has implementation issues (see below)
- **Output:**
  - rearRightObjects: detections + depth
  - rearRightCameraState: health info
- **Hardware:** PCIe accelerator (AXCL or RKNN fallback)

**Key Files:**
- Implementation: `/selfdrive/rightd/rightd.py` (839 lines)
- Tests: `/selfdrive/rightd/tests/test_detections.py`

## Performance Summary

| Metric | Stereod | Leftd | Rightd |
|--------|---------|-------|--------|
| **FPS** | 15 Hz | 20 Hz | 20 Hz |
| **Resolution** | 640×480 | 1280×720 | 1280×720 |
| **Depth Latency** | 80-150ms | 30-50ms | 30-60ms |
| **Total Latency** | 150-250ms | 90-140ms | 90-170ms |
| **Accelerator** | RK3588 NPU | PCIe AXCL | PCIe AXCL/RKNN |
| **Depth Accuracy** | High (5-10%) | Moderate (20-30%) | Moderate (20-30%) |

## Critical Issues Found

### Rightd Bugs (Need Immediate Fix)
1. **Missing import:** `from pathlib import Path` (line 1-15)
2. **Undefined variables:**
   - `RKNN_DIR` (line 253, used but never defined)
   - `BLINDSPOT_DIR` (referenced but only AXCL_DIR defined)
3. **Undefined attributes at initialization:**
   - `self._yolo_backend`, `self._depth_backend` logged before `_init_models()` sets them
4. **Hardcoded AXCL model name:** `yolov8n_seg_ax650.axmodel` (line 230)
   - Problem: May not match actual deployed model name
   - Solution: Use registry or fallback path list

### Leftd Strengths
- Clean registry-driven architecture (InferenceClient)
- Proper error handling + fallback mechanisms
- Memory pressure monitoring
- Frame ID persistence for sync
- **Status: PRODUCTION READY**

### Stereod Strengths
- Mature stereo matching (SGBM with OpenCV)
- Comprehensive calibration system
- Mask-based 3D projection (accurate for overlapping objects)
- Road segmentation support (PP-LiteSeg)
- XYZ point cloud publishing
- **Status: PRODUCTION READY**

## Optimization Opportunities

### Quick Wins (1-2 weeks)

1. **Fix Rightd Bugs**
   - Add missing `pathlib` import
   - Define missing variables
   - Initialize `_yolo_backend`, `_depth_backend` in `__init__`
   - **Impact:** Functional correctness

2. **Deploy AXCL YOLOv8n-seg to Rightd**
   - Requires: `yolov8n_seg_ax650.axmodel` on PCIe
   - **Impact:** 20-50ms latency reduction if available

3. **Add RGA Preprocessing to Leftd**
   - Use RGA hardware for YOLO input resize (640×640)
   - **Impact:** 5-10ms savings per frame (5-25% improvement)

4. **Unify Model Registry**
   - Extract AXCL/RKNN loading logic to centralized utility
   - **Impact:** DRY, easier maintenance, reduced bugs

### Medium-Term (2-4 weeks)

5. **Enable YOLO Every Frame in Stereod**
   - Currently: 15 Hz stereo match + 15 Hz YOLO
   - Target: 15 Hz stereo + 20 Hz YOLO
   - **Tradeoff:** Need to reduce PP-LiteSeg interval or disable
   - **NPU Budget Check:** 3.5T + 2.0T + 1.0T = 6.5T ❌ OVER BUDGET
   - **Solution:** Skip PP-LiteSeg or enable/disable dynamically

6. **Stereo + Monocular Fusion (Stereod)**
   - Run DepthAnythingV2 on PCIe as backup depth
   - Fuse: 70% stereo + 30% monocular
   - **Benefits:** Robustness (textureless surfaces), better coverage
   - **Cost:** +1.5 TOPS on PCIe, +30-50ms latency

### Long-Term (1-2 months)

7. **GPU-Accelerated SGBM (Risky)**
   - Evaluate OpenVINO or NCNN for CPU→GPU SGBM
   - **Risk:** Different algorithm, must recalibrate depth
   - **Recommendation:** Benchmark only, don't deploy without testing

8. **Multi-Task Detection Model**
   - Single YOLOv8n-seg for all 3 cameras (batch inference)
   - **Challenge:** Requires model retraining, may hurt per-camera accuracy
   - **Feasibility:** Low ROI

## Configuration Reference

### Environment Variables (Leftd)
```bash
# Camera
export REAR_LEFT_CAMERA="/dev/video2"
export REAR_LEFT_CAMERA_WIDTH="1280"
export REAR_LEFT_CAMERA_HEIGHT="720"
export REAR_LEFT_CAMERA_FPS="20"

# Models (registry-driven)
export LEFTD_YOLO_MODEL_ID="blindspot_yolo"
export LEFTD_DEPTH_MODEL_ID="blindspot_depth"

# Tuning
export LEFT_YOLO_CONF="0.25"
export LEFT_YOLO_NMS="0.45"
export LEFT_DEPTH_MIN="0.1"
export LEFT_DEPTH_MAX="80.0"
export LEFT_RESTART_COOLDOWN_SEC="1.0"
export LEFT_DEPTH_STALE_SEC="0.5"
```

### Environment Variables (Stereod)
```bash
# Stereo depth
export STEREO_DOWNSCALE="2"           # Reduce resolution for speed
export STEREO_NUM_DISPARITIES="160"
export STEREO_BLOCK_SIZE="5"
export STEREO_MATCHER="SGBM"          # or "BM"

# YOLO detection (on RK3588 NPU)
export STEREO_YOLO_MODEL="/path/to/yolov8n_seg_rk3588.rknn"
export STEREO_YOLO_FORMAT="yolov8"
export STEREO_YOLO_INPUT="640x640"
export STEREO_YOLO_CONF="0.25"
export STEREO_YOLO_NMS="0.45"

# PP-LiteSeg (optional, on RK3588 NPU)
export STEREO_SEG_MODEL="/path/to/pp_liteseg_rk3588.rknn"
export STEREO_SEG_INPUT="512x512"
export STEREO_SEG_INTERVAL="2"        # Every 2 frames
```

## Model Specifications

### YOLOv8n-seg (Instance Segmentation)
- **Input:** 640×640 RGB
- **Output:** Bounding boxes + segmentation masks
- **Latency:** 50-80ms (AXCL) vs 50-100ms (RKNN)
- **Backend:** InferenceClient (managed registry)
- **Model Path:** `selfdrive/modeld/models/blindspot/yolov8n_seg*.rknn`

### DepthAnythingV2 (Monocular Depth)
- **Input:** 518×518 RGB (or full resolution with resize)
- **Output:** Depth map (H, W) in meters [0.1m - 80m]
- **Latency:** 30-50ms (AXCL) vs 50-100ms (RKNN)
- **Backend:** DepthAnythingAXCL (AXCL Runtime)
- **Model Path:** `selfdrive/modeld/models/blindspot/depth_anything_v2_vits_ax650.axmodel`
- **Scale Factor:** 1.0 (adjust for absolute depth accuracy)

### PP-LiteSeg (Road Segmentation)
- **Input:** 512×512 RGB
- **Output:** Semantic segmentation map (road/lane/background)
- **Latency:** 30-60ms per frame
- **Backend:** PPLiteSegRKNN (RKNN Runtime)
- **Execution:** Every 2 frames (7.5 Hz effective)
- **Model Path:** `selfdrive/stereod/models/pp_liteseg_rk3588.rknn`

## Messaging Protocol

### Stereod Topics
- **stereoObjects:** List of CameraObject (detections with 3D pose)
- **stereoGround:** Road boundaries, drivable surface, segmentation mask
- **VisionIPC Streams:**
  - VISION_STREAM_STEREO_LEFT: Raw left frame
  - VISION_STREAM_STEREO_RIGHT: Raw right frame
  - VISION_STREAM_STEREO_DEPTH: Depth map (grayscale)
  - VISION_STREAM_STEREO_XYZ: Point cloud (3×float32 channels)

### Leftd Topics
- **rearLeftObjects:** List of detections (class, bbox, depth)
- **rearLeftCameraState:** Health/performance metrics
- **VisionIPC Streams:**
  - VISION_STREAM_REAR_LEFT: Raw left frame

### Rightd Topics
- **rearRightObjects:** List of detections
- **rearRightCameraState:** Health/performance metrics
- **VisionIPC Streams:**
  - VISION_STREAM_REAR_RIGHT: Raw right frame

## Debugging & Monitoring

### Health Parameters (Params)
```python
# Stereod
StereoLeftCameraReady      # Left camera status
StereoRightCameraReady     # Right camera status
EPStereoEnabled            # Enable/disable stereod
EPStereoAvailable          # Overall availability

# Leftd
RearLeftCameraReady        # Left USB camera status
RearLeftDepthReady         # Depth model status
RearLeftYoloReady          # YOLO detection status
EPLeftCameraEnabled        # Enable/disable leftd
EPLeftCameraAvailable      # Overall availability

# Rightd
RearRightCameraReady       # Right USB camera status
RearRightDepthReady        # Depth model status
RearRightYoloReady         # YOLO detection status
EPRightCameraEnabled       # Enable/disable rightd
EPRightCameraAvailable     # Overall availability
```

### Frame ID Persistence
```python
# Each daemon saves frame IDs in Params for continuity across restarts
StereoLeftFrameId          # stereod left frame counter
StereoRightFrameId         # stereod right frame counter
StereoDepthFrameId         # stereod depth frame counter
LeftCameraFrameId          # leftd frame counter
RightCameraFrameId         # rightd frame counter
```

### Performance Metrics
- **Inference latency:** Logged every 100 frames
- **Detection count:** Averaged per frame
- **Backend selection:** Logged at startup
- **Memory pressure:** Checked every 5 seconds
- **Camera restart:** Only after cooldown period

## Testing

### Unit Tests
```bash
pytest selfdrive/leftd/tests/
pytest selfdrive/rightd/tests/
pytest selfdrive/stereod/test/
```

### Test Coverage
- Mask-based depth extraction (leftd, rightd)
- Bbox-based depth fallback (leftd, rightd)
- Stereo calibration & rectification (stereod)
- Ground plane estimation (stereod)
- Obstacle classification (stereod)

### Integration Testing
- Full pipeline with real camera frames
- Route replay with recorded video
- Cross-camera fusion (trackd)
- Message publishing & VisionIPC

## References

- **Full Analysis:** `LEFTD_RIGHTD_STEREOD_ANALYSIS.md` (1183 lines)
- **Leftd:** `/selfdrive/leftd/leftd.py`
- **Rightd:** `/selfdrive/rightd/rightd.py`
- **Stereod:** `/selfdrive/stereod/stereod.py`
- **Model Runners:**
  - `/selfdrive/modeld/vision/yolo_rknn.py` (YOLO detector)
  - `/selfdrive/modeld/vision/depth_anything_axcl.py` (Depth AXCL)
  - `/selfdrive/modeld/vision/pp_liteseg_rknn.py` (Road segmentation)
- **Inference:** `/common/inference/client.py`, `registry.py`, `scheduler.py`

---

**Last Updated:** 2025-11-10  
**Status:** Analysis Complete (Ready for Implementation Planning)
