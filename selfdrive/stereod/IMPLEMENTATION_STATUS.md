# Stereod Enhancement - Implementation Status

**Date:** 2025-10-24
**Status:** Design Confirmed, Ready for Implementation

---

## ✅ Confirmed Design

### Architecture
- **Left camera only** for model inference (depth map uses both cameras)
- **YOLOv8n-seg** for instance segmentation (vehicles + potholes with masks)
- **PP-LiteSeg** for semantic road segmentation
- **SORT tracking** for temporal object association
- **NPU Budget:** 6.0 TOPS (perfect fit with driverd on PCIe)

### NPU Allocation
| Component | Model | TOPS | FPS | Device |
|-----------|-------|------|-----|--------|
| modeld | vision + policy | 3.5 | 20 Hz | RK3588 NPU |
| driverd | driver monitoring | 0.0 | 10 Hz | PCIe accelerator ✅ |
| stereod | YOLOv8n-seg | 1.5 | 15 Hz | RK3588 NPU (left camera) |
| stereod | PP-LiteSeg | 1.0 | 15 Hz | RK3588 NPU (left camera) |
| **Total** | | **6.0** | | **Perfect fit** ✅ |

---

## 📋 Implementation Phases

### Phase 1: YOLOv8n-seg + Tracking (Priority)
- [ ] 1.1. Extend `yolo_rknn.py` to parse segmentation masks
  - Current: Only extracts bboxes
  - Need: Parse mask proto outputs and decode per-object masks
- [ ] 1.2. Enable YOLOv8n-seg in stereod
  - Set `STEREO_YOLO_MODEL` environment variable
  - Test detection output with existing model
- [ ] 1.3. Implement 3D projection with masks
  - Use median depth across mask pixels (not bbox center)
  - Project to vehicle coordinates (X, Y, Z)
- [ ] 1.4. Add object classification
  - Classify by 3D properties (height, position, shape)
  - Separate vehicles from hazards
- [ ] 1.5. Implement SORT tracking
  - Add `sort.py` tracker implementation
  - Separate trackers for vehicles and hazards
  - Stable trackIds across frames
- [ ] 1.6. Update cereal schema
  - Add `mask` field to `CameraObject`
  - Add `objectType` enum
  - Add filtered lists: `vehicleObjects`, `hazardObjects`
- [ ] 1.7. Compute free-space
  - Depth-based approach (remove object regions)
  - Output as `freeSpacePolygon`
- [ ] 1.8. Write tests
  - Unit tests for mask parsing, 3D projection, tracking
  - Integration test with test frames

**Deliverable:** Working vehicle/pothole detection with tracking @ 5.0 TOPS

### Phase 2: PP-LiteSeg Integration (Enhancement)
- [ ] 2.1. Obtain PP-LiteSeg ONNX model
  - Download from Paddle ModelZoo or export from trained model
  - Verify input/output shapes
- [ ] 2.2. Convert ONNX → RKNN
  - Run on x86_64 PC with rknn-toolkit2
  - Use quantization dataset for INT8
  - Test on RK3588 device
- [ ] 2.3. Add PP-LiteSeg wrapper
  - Create `ppliteseg_rknn.py` similar to `yolo_rknn.py`
  - Handle preprocessing/postprocessing
- [ ] 2.4. Integrate into stereod
  - Run PP-LiteSeg inference on left camera
  - Fuse with depth map for 3D road surface
- [ ] 2.5. Update output messages
  - Add `roadSurfaceMask` field
  - Replace heuristic free-space with semantic approach
- [ ] 2.6. Write tests
  - Unit test for PP-LiteSeg inference
  - Integration test with YOLO + PP-LiteSeg together

**Deliverable:** Full semantic road segmentation @ 6.0 TOPS

---

## 🔧 Technical Decisions Log

### 1. Why left camera only?
**Decision:** Run models on left camera only, not both
**Rationale:**
- Depth map already computed from both cameras via stereo matching
- Running models on both would be redundant (2× NPU cost)
- Depth lookup at detection coordinates gives accurate 3D position
- No LHD/RHD bias (works in Thailand and other markets)

### 2. Why YOLOv8-seg over normal YOLO?
**Decision:** Use YOLOv8n-seg (with masks) instead of YOLOv8n (bbox only)
**Rationale:**
- Pixel-precise masks → accurate 3D position (median depth across mask pixels)
- Separates overlapping objects (bike next to car)
- Shape analysis for hazard classification (circular pothole vs linear crack)
- Better free-space computation (remove exact object pixels, not bbox)
- Cost: +25% NPU (+0.3 TOPS) but worth the accuracy gain

### 3. Why PP-LiteSeg?
**Decision:** Add PP-LiteSeg for semantic road segmentation (optional Phase 2)
**Rationale:**
- Continuous road/lane surface detection (better than heuristics)
- Trained on Cityscapes/CULane (road scenarios)
- Lightweight: 1.0 TOPS @ 512×512
- Fits NPU budget with driverd on PCIe accelerator
- Can skip initially and use depth-based free-space

### 4. Why SORT tracking?
**Decision:** Use SORT (not DeepSORT/ByteTrack) for temporal tracking
**Rationale:**
- Simple, CPU-based (no NPU cost)
- Sufficient for stereo with accurate 3D positions
- Fast: ~2ms per frame on ARM CPU
- Easy to implement (< 300 lines)
- Can upgrade to ByteTrack later if needed (better occlusion handling)

### 5. Why NOT run both cameras?
**Question:** Why not run YOLO on both left AND right cameras for consensus?
**Answer:** Redundant and wasteful
- Would cost 2× NPU (3.0 TOPS for dual YOLO)
- Depth map already uses both cameras
- No accuracy benefit: depth lookup is already precise
- If one camera fails, depth map would fail anyway

---

## 📦 Model Requirements

### YOLOv8n-seg
- **Status:** ✅ Available
- **Location:** `~/lubancat/lubancat_ai_manual_code/example/garbage_detection/model/yolov8n_seg_rk3588.rknn`
- **Input:** 640×640 RGB
- **Output:**
  - Bounding boxes: [N, 6] (x1, y1, x2, y2, conf, cls)
  - Mask protos: [32, 160, 160]
  - Mask coeffs: [N, 32]
- **Classes:** Need retraining for vehicles + potholes (currently trained on TACO garbage dataset)

### PP-LiteSeg
- **Status:** ⏳ Need ONNX → RKNN conversion
- **Source:** Paddle ModelZoo or custom training
- **Input:** 512×512 RGB
- **Output:** [H, W] semantic mask (per-pixel class ID)
- **Classes:** road, lane, background
- **Conversion:** Requires x86_64 PC with rknn-toolkit2

---

## 🧪 Testing Strategy

### Unit Tests
- `test_yolo_segmentation_parsing.py` - Mask decoding from RKNN output
- `test_3d_projection.py` - Depth lookup and coordinate transform
- `test_sort_tracking.py` - Track association and ID stability
- `test_object_classification.py` - Vehicle vs hazard classification

### Integration Tests
- `test_stereod_pipeline.py` - Full pipeline with test frames
- `test_depth_fusion.py` - YOLO detections + depth map → 3D objects
- `test_message_publishing.py` - Cereal message format validation

### Performance Tests
- `test_npu_utilization.py` - Monitor NPU load (should be ~6.0 TOPS)
- `test_fps_stability.py` - Verify 15 Hz sustained rate
- `test_tracking_latency.py` - End-to-end latency measurement

### Real-World Validation
- Route replay with stereo camera data
- Detection quality metrics (precision, recall, mAP)
- Tracking stability (ID switches, fragmentation)
- 3D accuracy validation (compare with LIDAR ground truth if available)

---

## 📚 Documentation Updated

- ✅ `.claude/CLAUDE.md` - Added stereod enhancement section
- ✅ `selfdrive/stereod/README.md` - Full rewrite with new architecture
- ✅ `selfdrive/stereod/DESIGN.md` - Detailed design document
- ✅ `selfdrive/stereod/IMPLEMENTATION_STATUS.md` - This file

---

## 🚀 Next Steps

1. **Immediate:** Extend `yolo_rknn.py` to parse segmentation masks
2. **Then:** Enable YOLOv8n-seg in stereod and test detection output
3. **Then:** Implement 3D projection with depth map
4. **Then:** Add SORT tracking for stable object IDs
5. **Later:** Get PP-LiteSeg ONNX and convert to RKNN

---

## 💬 Questions & Answers

### Q: Does the NPU have enough power for both models?
**A:** Yes! With driverd on PCIe accelerator:
- modeld: 3.5 TOPS
- stereod (YOLO + PP-LiteSeg): 2.5 TOPS
- Total: 6.0 TOPS = perfect fit ✅

### Q: Why left camera, not right? (Thailand = RHD)
**A:** No functional difference. Depth map is aligned to left camera by convention in stereo systems. Works equally well in LHD and RHD markets.

### Q: Can we match detections between left and right cameras for better accuracy?
**A:** No need - depth map already uses both cameras. Running models on both would be redundant and waste 2× NPU.

### Q: What if we skip PP-LiteSeg?
**A:** Still works! Use depth-based free-space computation instead. PP-LiteSeg is optional enhancement for better road surface understanding.
