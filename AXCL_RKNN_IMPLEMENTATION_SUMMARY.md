# AXCL + RKNN Implementation Summary

Complete implementation of dual-accelerator architecture for NagasPilot.

## Architecture Overview

### Main RK3588 NPU (6.0 TOPS) - Stereo Front Cameras
**Models (RKNN format):**
- YOLOv8n-seg: 1.5 TOPS @ 15 Hz (instance segmentation)
- PP-LiteSeg: 1.0 TOPS @ 15 Hz (semantic road segmentation)
- modeld (vision + policy): 3.5 TOPS @ 20 Hz

**Output:** `stereoObjects` + `stereoGround`

### AX-M1 PCIe NPU (~6.0 TOPS) - Blindspot Rear Cameras
**Models (AXModel format):**
- YOLOv8n-seg: ~1.5 TOPS @ 20 Hz per camera (instance segmentation)
- Depth-Anything-V2: ~1.0 TOPS @ 20 Hz per camera (monocular depth)

**Output:** `leftObjects` + `rightObjects`

## Implementation Status

### ✅ Completed

1. **AXCL Wrappers (AX-M1 PCIe)**
   - `selfdrive/modeld/vision/yolo_axcl.py` - YOLOv8n-seg with segmentation masks
   - `selfdrive/modeld/vision/depth_anything_axcl.py` - Depth-Anything-V2

2. **RKNN Wrappers (RK3588 NPU)**
   - `selfdrive/modeld/vision/yolo_rknn.py` - Already supports YOLOv8-seg ✅
   - Need: `selfdrive/modeld/vision/pp_liteseg_rknn.py` - PP-LiteSeg wrapper

3. **Daemon Updates**
   - `selfdrive/leftd/leftd.py` - Uses AXCL wrappers
   - `selfdrive/rightd/rightd.py` - Uses AXCL wrappers
   - `selfdrive/stereod/stereod.py` - Needs PP-LiteSeg integration
   - Models stored in `selfdrive/modeld/models/blindspot/`

4. **Message Schema**
   - Renamed to shorter names (stereoObjects, leftObjects, rightObjects)
   - TrackD updated to subscribe to new names
   - Services registry updated

5. **Documentation**
   - `docs/AX_M1_AXCL_INTEGRATION.md` - Complete AX-M1 guide
   - `tools/axcl/README.md` - Model conversion guide
   - Models stored in `selfdrive/modeld/models/blindspot/`

6. **Git Commits**
   - `a9abd85` - Message rename
   - `c4a048e` - AXCL implementation
   - `9fdafda` - Cleanup

### ⏳ In Progress

1. **Model Downloads**
   - ✅ Depth-Anything-V2 (axmodel) - Downloaded (27MB)
   - ⏳ PP-LiteSeg (ONNX) - Downloading from RKNN Model Zoo
   - ⏳ YOLOv8n-seg (ONNX) - Downloading from RKNN Model Zoo

2. **Model Conversions Needed**
   - ONNX → RKNN for RK3588:
     - YOLOv8n-seg → yolov8n_seg_rk3588.rknn (for stereod)
     - PP-LiteSeg → pp_liteseg_rk3588.rknn (for stereod)

   - ONNX → AXModel for AX-M1:
     - YOLOv8n-seg → yolov8n_seg_ax650.axmodel (for leftd/rightd)

### 📋 Pending

1. **Create PP-LiteSeg RKNN Wrapper**
   ```python
   # selfdrive/modeld/vision/pp_liteseg_rknn.py
   class PPLiteSegRKNN:
       def __init__(self, model_path, input_size=(512, 512))
       def infer(self, frame_bgr) -> np.ndarray  # Returns segmentation mask
   ```

2. **Update stereod.py**
   - Initialize YoloRKNNDetector (already done)
   - Initialize PPLiteSegRKNN (new)
   - Implement 4-way ground fusion:
     ```python
     ground = road_mask & valid_depth & height_check & ~obstacles
     ```

3. **Convert Models**
   ```bash
   # RKNN conversions (on device or x86_64 with rknn-toolkit2):
   cd /tmp/rknn_model_zoo/examples/yolov8_seg/python
   python convert.py ../model/yolov8n-seg.onnx rk3588

   cd /tmp/rknn_model_zoo/examples/ppseg/python
   python convert.py ../model/pp_liteseg_cityscapes.onnx rk3588

   # AXCL conversions (requires x86_64 PC with Pulsar2):
   cd /home/vcar/nagaspilot/tools/axcl
   ./convert_yolov8_to_axmodel.sh yolov8n-seg.onnx yolov8n_seg_ax650.axmodel
   ```

4. **Deploy Models**
   ```bash
   # RKNN models → stereod
   cp yolov8n_seg_rk3588.rknn /home/vcar/nagaspilot/selfdrive/stereod/models/
   cp pp_liteseg_rk3588.rknn /home/vcar/nagaspilot/selfdrive/stereod/models/

   # AXModel → shared blindspot directory
   mkdir -p /home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/
   cp yolov8n_seg_ax650.axmodel /home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/
   cp pp_liteseg_ax650.axmodel /home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/
   ```

5. **Configuration**
   ```bash
   # Stereo (RK3588 NPU)
   export STEREO_YOLO_MODEL="/home/vcar/nagaspilot/selfdrive/stereod/models/yolov8n_seg_rk3588.rknn"
   export STEREO_YOLO_FORMAT="yolov8"
   export STEREO_PPLITESEG_MODEL="/home/vcar/nagaspilot/selfdrive/stereod/models/pp_liteseg_rk3588.rknn"
   export STEREO_REFERENCE_CAMERA="left"

   # Blindspot (AX-M1 PCIe)
   export SIDE_YOLO_MODEL="/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/yolov8n_seg_ax650.axmodel"
   export SIDE_DEPTH_MODEL="/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/depth_anything_v2_vits_ax650.axmodel"
   ```

## Model Sources

| Model | Source | Platform | Format | Status |
|-------|--------|----------|--------|--------|
| YOLOv8n-seg | RKNN Model Zoo | RK3588 | RKNN | ⏳ Converting |
| YOLOv8n-seg | AXERA-TECH (convert) | AX-M1 | AXModel | ⏳ Need ONNX |
| PP-LiteSeg | RKNN Model Zoo | RK3588 | RKNN | ⏳ Converting |
| Depth-Anything-V2 | AXERA-TECH HF | AX-M1 | AXModel | ✅ Downloaded |

## Next Steps

1. Wait for model downloads to complete
2. Convert ONNX → RKNN using RKNN Model Zoo scripts
3. Create PP-LiteSeg RKNN wrapper
4. Integrate PP-LiteSeg into stereod.py
5. Export YOLOv8n-seg ONNX for AXCL conversion (requires x86_64 PC)
6. Test all 4 cameras with actual hardware
7. Benchmark FPS and latency
8. Retrain models on Thai dataset

## References

- RKNN Model Zoo: https://github.com/airockchip/rknn_model_zoo
- AXERA-TECH Models: https://huggingface.co/AXERA-TECH
- Integration Guide: `docs/AX_M1_AXCL_INTEGRATION.md`
