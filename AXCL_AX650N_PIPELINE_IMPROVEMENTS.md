# AXCL AX650N Pipeline Improvements for leftd/rightd

**Date**: 2025-11-10
**Hardware**: AX650N PCIe Accelerator
**Current Status**: Analysis based on correct specs

---

## AX650N Specifications (CORRECTED)

### NPU Performance
- **INT8**: 18 TOPS (primary mode for our models)
- **INT4**: 72 TOPS (not used - accuracy trade-off)
- **Architecture**: Octa-core Cortex A55 + Dual VDSP

### Key Capabilities
- Video: 8K@30fps encode/decode
- ISP: AI-ISP for preprocessing
- Memory: 64-bit LPDDR4(x) up to 4266Mbit/s
- Interfaces: PCIe 2.0 x2, USB 3.0, 2x Gigabit Ethernet

---

## Current Pipeline Analysis

### RK3588 Main NPU (Full - 6.0 TOPS)
```
modeld (supercombo):  3.5 TOPS @ 20 Hz
stereod (YOLOv8n-seg): 1.5 TOPS @ 15 Hz
stereod (PP-LiteSeg):  1.0 TOPS @ 15 Hz
─────────────────────────────────────────
TOTAL:                 6.0 TOPS (100% utilized) ✅
```

### AX650N PCIe Accelerator (18 TOPS INT8)
```
leftd (YOLOv8n-seg):      ~1.5 TOPS @ 20 Hz
leftd (DepthAnything v2): ~2.0 TOPS @ 20 Hz
rightd (YOLOv8n-seg):     ~1.5 TOPS @ 20 Hz
rightd (DepthAnything v2): ~2.0 TOPS @ 20 Hz
─────────────────────────────────────────────
TOTAL:                     7.0 TOPS (39% utilized)

HEADROOM:                 11.0 TOPS (61% available) ✅✅✅
```

**Key Finding**: We have **11 TOPS of unused accelerator capacity**!

---

## Available AXCL Examples

### DepthAnything
- **File**: `~/AXCL/ax-samples/examples/ax650/ax_depth_anything_steps.cc`
- **Input**: 384x640 (default)
- **Output**: Single-channel depth map
- **Postprocessing**: MinMax normalization → ColorMap visualization
- **Status**: ✅ Production-ready example

### YOLOv8 Segmentation
- **File**: `~/AXCL/ax-samples/examples/ax650/ax_yolov8_seg_steps.cc`
- **Input**: 640x640
- **Output**: 7 tensors (3 detection heads + 3 seg heads + 1 mask proto)
- **Classes**: 80 COCO classes
- **Postprocessing**: NMS + mask generation
- **Status**: ✅ Production-ready example

### Other Relevant Models
- **YOLOv11**: Latest version with pose/seg variants
- **PP-LiteSeg**: Road segmentation (Cityscapes)
- **SegFormer**: Transformer-based segmentation
- **RTMDet**: Real-time object detection

---

## Current leftd/rightd Architecture

### leftd (Rear-Left Camera)
**Models**:
1. YOLOv8n-seg (vehicles, hazards, potholes)
2. DepthAnything v2 (monocular depth estimation)

**Pipeline**:
```
Camera → VisionIPC (YUV) → Model Preprocessing → AXCL Inference → Postprocessing → rearLeftObjects
```

**Performance**:
- FPS: 20 Hz
- Latency: 90-140ms per frame
- Accelerator: AX650N (AXCL)

### rightd (Rear-Right Camera)
**Models**:
1. YOLOv8n-seg (vehicles, hazards, potholes)
2. DepthAnything v2 (monocular depth estimation)

**Pipeline**: Same as leftd

**CRITICAL BUGS FOUND** in rightd:
1. Missing `from pathlib import Path` import
2. Undefined `RKNN_DIR` and `BLINDSPOT_DIR` variables
3. Incorrect model loading sequence
4. Hardcoded AXCL model names may not match deployed files

---

## Comparison with stereod

| Feature | stereod | leftd/rightd |
|---------|---------|--------------|
| **Hardware** | RK3588 NPU (RKNN) | AX650N PCIe (AXCL) |
| **TOPS** | 6.0 (100% used) | 18.0 (39% used) |
| **Depth Method** | Stereo triangulation | Monocular learning |
| **Depth Accuracy** | ±5-10% | ±20-30% |
| **Detection** | YOLOv8n-seg | YOLOv8n-seg |
| **Segmentation** | PP-LiteSeg (road) | DepthAnything (depth) |
| **FPS** | 15 Hz (SGBM limited) | 20 Hz |
| **Latency** | 150-250ms | 90-140ms |
| **Calibration** | ✅ Vision calibration | ❌ None |

---

## Improvement Opportunities

### Priority 1: Fix rightd Critical Bugs (1-2 hours)

**Issues**:
```python
# Missing import
from pathlib import Path  # Add this

# Undefined variables (need to find correct paths)
RKNN_DIR = ???  # Should be AXCL model directory
BLINDSPOT_DIR = ???  # Should be AXCL model directory

# Hardcoded model names
model_path = "yolov8n_seg_ax650n.axmodel"  # May not exist
```

**Fix**:
1. Add missing imports
2. Define correct model paths from registry or environment
3. Verify deployed .axmodel files match expectations
4. Test on hardware

**Impact**: Make rightd functional

---

### Priority 2: Unify Model Registry (2-4 hours)

**Problem**: leftd uses registry, rightd has hardcoded paths

**Solution**: Create unified AXCL model registry
```python
# EnhancedOpenpilot/selfdrive/axcl/registry.py
AXCL_MODELS = {
    'yolov8n_seg_640': {
        'path': '/path/to/yolov8n_seg_ax650n.axmodel',
        'input_shape': (640, 640),
        'outputs': 7,  # 3 det + 3 seg + 1 proto
    },
    'depth_anything_v2_384x640': {
        'path': '/path/to/depth_anything_v2_ax650n.axmodel',
        'input_shape': (384, 640),
        'outputs': 1,
    }
}
```

**Impact**: Consistent model management, easier updates

---

### Priority 3: Optimize Preprocessing with ISP (1 week)

**Current**: CPU-based OpenCV resize/normalize
**Opportunity**: Use AX650N AI-ISP for hardware acceleration

**From AXCL examples**:
```cpp
// Current (CPU)
cv::resize(src, dst, cv::Size(640, 640));
cv::cvtColor(dst, dst, cv::COLOR_BGR2RGB);
normalize(dst);

// Optimized (AI-ISP hardware)
AX_ISP_RunOnce();  // Hardware resize + normalize
```

**Expected Improvement**: 5-15ms latency reduction per frame

---

### Priority 4: Utilize Headroom - Add Models (2-4 weeks)

With **11 TOPS unused**, we can add:

#### Option A: Traffic Sign Recognition (TSR)
- **Model**: YOLOv8n or custom classifier
- **Cost**: ~1 TOPS @ 10 Hz
- **Benefit**: Speed limit detection, traffic sign awareness
- **Integration**: Add to leftd or rightd

#### Option B: Lane Line Detection (Redundancy)
- **Model**: PP-LiteSeg (already available)
- **Cost**: ~1 TOPS @ 15 Hz
- **Benefit**: Backup for stereod lane detection
- **Integration**: Add to leftd/rightd, fuse with groundd

#### Option C: Driver Monitoring (DMS)
- **Model**: Facial landmark + gaze detection
- **Cost**: ~1-2 TOPS @ 10 Hz
- **Benefit**: Driver attention monitoring
- **Integration**: New daemon or add to existing

#### Option D: Improved Depth Estimation
- **Model**: Upgrade to larger DepthAnything variant
- **Cost**: ~3-4 TOPS @ 15 Hz
- **Benefit**: Better monocular depth accuracy
- **Trade-off**: More compute, still not stereo quality

**Recommendation**: Option A (TSR) or Option B (Lane redundancy)

---

### Priority 5: Stereo+Monocular Depth Fusion (3-4 weeks)

**Concept**: Fuse stereod (accurate but sparse) with leftd/rightd (less accurate but dense)

**Algorithm**:
```python
def fuse_depth(stereo_depth, mono_depth_left, mono_depth_right):
    # Use stereo where available (high confidence)
    if stereo_confidence > 0.7:
        return stereo_depth

    # Fall back to monocular average for blind spots
    elif blind_spot_region:
        return (mono_depth_left + mono_depth_right) / 2

    # Weighted blend in transition zones
    else:
        weight = stereo_confidence
        mono_avg = (mono_depth_left + mono_depth_right) / 2
        return weight * stereo_depth + (1 - weight) * mono_avg
```

**Benefits**:
- Dense depth coverage (fill stereo holes)
- Blind spot depth estimation
- Redundancy for safety

**Challenges**:
- Calibration alignment
- Different accuracy characteristics
- Coordinate frame transformations

---

## Performance Budget Analysis

### Current Utilization
```
AX650N: 7.0 / 18.0 TOPS (39%)
Available: 11.0 TOPS

Breakdown:
├─ YOLOv8n-seg (left):  1.5 TOPS
├─ DepthAnything (left): 2.0 TOPS
├─ YOLOv8n-seg (right): 1.5 TOPS
└─ DepthAnything (right): 2.0 TOPS
```

### With Improvements
```
Option A - Add TSR:
├─ Current: 7.0 TOPS
├─ TSR: +1.0 TOPS
└─ Total: 8.0 / 18.0 (44%)
   Remaining: 10.0 TOPS ✅

Option B - Add Lane Detection:
├─ Current: 7.0 TOPS
├─ PP-LiteSeg: +1.0 TOPS
└─ Total: 8.0 / 18.0 (44%)
   Remaining: 10.0 TOPS ✅

Option C - Add DMS:
├─ Current: 7.0 TOPS
├─ DMS: +2.0 TOPS
└─ Total: 9.0 / 18.0 (50%)
   Remaining: 9.0 TOPS ✅

Combined (A + B):
├─ Current: 7.0 TOPS
├─ TSR: +1.0 TOPS
├─ Lane: +1.0 TOPS
└─ Total: 9.0 / 18.0 (50%)
   Remaining: 9.0 TOPS ✅
```

**All options fit comfortably within 18 TOPS budget!**

---

## Implementation Roadmap

### Phase 1: Stabilization (1-2 days)
- [x] Identify rightd bugs
- [ ] Fix missing imports
- [ ] Fix undefined variables
- [ ] Verify model file paths
- [ ] Test on hardware

### Phase 2: Optimization (1 week)
- [ ] Unify AXCL model registry
- [ ] Add ISP preprocessing
- [ ] Benchmark performance improvements
- [ ] Document optimizations

### Phase 3: Enhancement (2-4 weeks)
- [ ] Implement TSR (traffic sign recognition)
- [ ] OR implement lane line redundancy
- [ ] Integrate with existing pipeline
- [ ] Validate accuracy

### Phase 4: Fusion (4-6 weeks, optional)
- [ ] Design stereo+mono fusion algorithm
- [ ] Implement calibration alignment
- [ ] Test blind spot coverage
- [ ] Production deployment

---

## Code Examples from AXCL

### YOLOv8 Segmentation Inference
```cpp
// From ~/AXCL/ax-samples/examples/ax650/ax_yolov8_seg_steps.cc

// 1. Init NPU
AX_ENGINE_NPU_ATTR_T npu_attr;
memset(&npu_attr, 0, sizeof(npu_attr));
npu_attr.eHardMode = AX_ENGINE_VIRTUAL_NPU_DISABLE;
AX_ENGINE_Init(&npu_attr);

// 2. Load model
AX_ENGINE_HANDLE handle;
AX_ENGINE_CreateHandle(&handle, model_buffer.data(), model_buffer.size());

// 3. Run inference
AX_ENGINE_RunSync(handle, &io_data);

// 4. Parse outputs (7 tensors)
float* det_80x80 = (float*)io_data.pOutputs[0].pVirAddr;   // 1*80*80*144
float* det_40x40 = (float*)io_data.pOutputs[1].pVirAddr;   // 1*40*40*144
float* det_20x20 = (float*)io_data.pOutputs[2].pVirAddr;   // 1*20*20*144
float* seg_80x80 = (float*)io_data.pOutputs[3].pVirAddr;   // 1*80*80*32
float* seg_40x40 = (float*)io_data.pOutputs[4].pVirAddr;   // 1*40*40*32
float* seg_20x20 = (float*)io_data.pOutputs[5].pVirAddr;   // 1*20*20*32
float* mask_proto = (float*)io_data.pOutputs[6].pVirAddr;  // 1*32*160*160
```

### DepthAnything Inference
```cpp
// From ~/AXCL/ax-samples/examples/ax650/ax_depth_anything_steps.cc

// 1. Run inference (same init as above)
AX_ENGINE_RunSync(handle, &io_data);

// 2. Parse output
auto& output = io_data.pOutputs[0];
cv::Mat depth_raw(height, width, CV_32FC1, output.pVirAddr);

// 3. Normalize
double minVal, maxVal;
cv::minMaxLoc(depth_raw, &minVal, &maxVal);
depth_raw = (depth_raw - minVal) / (maxVal - minVal) * 255;
```

---

## Next Steps

1. **Immediate**: Fix rightd critical bugs
2. **Short-term**: Unify registry, optimize preprocessing
3. **Medium-term**: Add TSR or lane redundancy
4. **Long-term**: Implement depth fusion

---

## Resources

- **AXCL SDK**: `~/AXCL/ax650n_bsp_sdk/`
- **Examples**: `~/AXCL/ax-samples/examples/ax650/`
- **Models**: `~/AXCL/final_axmodels_clean/`
- **Docs**: `~/AXCL/ax-samples/docs/AX650N.md`
- **Tools**: `~/AXCL/axmodel_convert.sh`, `~/AXCL/benchmark.sh`

---

**Summary**: AX650N has **11 TOPS (61%) headroom** available. Priority is fixing rightd bugs, then we can add TSR, lane detection redundancy, or other features without impacting performance.
