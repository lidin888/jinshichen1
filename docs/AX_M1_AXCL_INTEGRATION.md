# AX-M1 PCIe Accelerator Integration

This document describes the integration of Radxa AICore AX-M1 PCIe accelerator for blindspot camera inference in NagasPilot.

## Hardware Architecture

### Main RK3588 NPU (6.0 TOPS)
- **Location**: On-board SoC
- **Purpose**: Front camera vision + stereo depth
- **Workload**:
  - modeld (vision + policy): 3.5 TOPS @ 20 Hz
  - stereod YOLOv8n-seg: 1.5 TOPS @ 15 Hz (stereo left camera)
  - stereod PP-LiteSeg: 1.0 TOPS @ 15 Hz (stereo left camera)
- **Runtime**: RKNN-Toolkit-Lite2 (.rknn models)

### AX-M1 PCIe Accelerator (~3-4 TOPS)
- **Location**: PCIe 2.0 x2 slot (M.2 form factor)
- **Purpose**: Blindspot camera inference (rear left + right USB cameras)
- **Chip**: AXera AX650N (3 TOPS INT8)
- **Workload**:
  - leftd YOLOv8n-seg: ~1.5 TOPS @ 20 Hz
  - leftd Depth-Anything-V2: ~1.0 TOPS @ 20 Hz
  - rightd YOLOv8n-seg: ~1.5 TOPS @ 20 Hz
  - rightd Depth-Anything-V2: ~1.0 TOPS @ 20 Hz
- **Runtime**: AXCL (pyaxengine Python API, .axmodel models)

**Key benefit**: Separate NPU budget for blindspot cameras - no competition with main vision pipeline.

## Software Stack

### AXCL Runtime
- **Library**: `pyaxengine` (Python bindings for AXCL Runtime)
- **Installation**:
  ```bash
  wget https://github.com/AXERA-TECH/pyaxengine/releases/download/0.1.3.rc1/axengine-0.1.3-py3-none-any.whl
  pip install axengine-0.1.3-py3-none-any.whl
  ```
- **Provider**: `AXCLRTExecutionProvider` (for M.2 PCIe compute cards)

### Pulsar2 Toolchain
- **Purpose**: Convert ONNX → .axmodel format
- **Platform**: x86_64 PC with Docker (cannot run on ARM)
- **Documentation**: https://pulsar2-docs.readthedocs.io/
- **Target**: `--target_hardware AX650`

## Model Conversion

### YOLOv8n-seg ONNX → axmodel
```bash
cd /home/vcar/nagaspilot/tools/axcl
./convert_yolov8_to_axmodel.sh yolov8n-seg.onnx yolov8n_seg_ax650.axmodel
```

**Requirements**:
1. Calibration dataset: 100-1000 representative images in `./calibration_data/`
2. ONNX model with input shape `[1, 3, 640, 640]`
3. Export from ultralytics: `yolo export model=yolov8n-seg.pt format=onnx opset=13`

### Depth-Anything-V2 ONNX → axmodel
```bash
cd /home/vcar/nagaspilot/tools/axcl
./convert_depth_anything_to_axmodel.sh depth_anything_v2_vitb.onnx depth_anything_v2_ax650.axmodel
```

**Pre-converted models**:
- Download from: https://huggingface.co/AXERA-TECH/Depth-Anything-V2
- Variants: ViT-B (best accuracy), ViT-S (faster)

## Configuration

### Environment Variables

**Left blindspot camera:**
```bash
export LEFT_YOLO_MODEL="/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/yolov8n_seg_ax650.axmodel"
export LEFT_YOLO_FORMAT="yolov8"
export LEFT_YOLO_INPUT="640x640"
export LEFT_YOLO_CONF="0.25"
export LEFT_YOLO_NMS="0.45"

export LEFT_DEPTH_MODEL="/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/depth_anything_v2_ax650.axmodel"
export LEFT_DEPTH_INPUT="518x518"
export LEFT_DEPTH_SCALE="1.0"
export LEFT_DEPTH_MIN="0.5"
export LEFT_DEPTH_MAX="80.0"
export LEFT_DEPTH_INTERVAL="1"
```

**Right blindspot camera:**
```bash
export RIGHT_YOLO_MODEL="/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/yolov8n_seg_ax650.axmodel"
export RIGHT_YOLO_FORMAT="yolov8"
export RIGHT_DEPTH_MODEL="/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/depth_anything_v2_ax650.axmodel"
# ... same as left camera
```

**Fallback (both cameras):**
```bash
export SIDE_YOLO_MODEL="/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/yolov8n_seg_ax650.axmodel"
export SIDE_DEPTH_MODEL="/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/depth_anything_v2_ax650.axmodel"
```

## Implementation Files

### AXCL Wrappers
- `selfdrive/modeld/vision/yolo_axcl.py` - YOLOv8n-seg detector for AX-M1
- `selfdrive/modeld/vision/depth_anything_axcl.py` - Depth-Anything-V2 for AX-M1

### Daemons
- `selfdrive/leftd/leftd.py` - Left blindspot camera daemon (uses AXCL)
- `selfdrive/rightd/rightd.py` - Right blindspot camera daemon (uses AXCL)

### Conversion Tools
- `tools/axcl/convert_yolov8_to_axmodel.sh` - YOLO conversion script
- `tools/axcl/convert_depth_anything_to_axmodel.sh` - Depth model conversion script

## Message Flow

```
leftd (AX-M1 PCIe) → leftObjects → trackd
rightd (AX-M1 PCIe) → rightObjects → trackd
stereod (RK3588 NPU) → stereoObjects → trackd
trackd → trackedObjects → controlsd/plannerd
```

Each daemon publishes `CameraObject` messages with:
- Bounding boxes (x1, y1, x2, y2)
- Segmentation masks (pixel-precise, YOLOv8-seg only)
- Monocular depth estimates (Depth-Anything-V2)
- Class labels (COCO 80 classes)
- Confidence scores

TrackD fuses all detections with:
- Temporal tracking (stable track IDs)
- Camera bias compensation
- Occlusion handling

## Monitoring

### Check AX-M1 Status
```bash
axcl-smi  # Dashboard with NPU utilization, temperature, memory
axcl-smi info --npu  # Detailed NPU usage
axcl-smi info --temp  # Chip temperature (÷1000 for °C)
```

### Check Process Health
```bash
ps aux | grep -E "leftd|rightd"
journalctl -u leftd -f  # Live logs
```

### Verify Models Loaded
```python
from selfdrive.modeld.vision.yolo_axcl import YoloAXCLDetector
from selfdrive.modeld.vision.depth_anything_axcl import DepthAnythingAXCL

# Test YOLO
detector = YoloAXCLDetector("/path/to/yolov8n_seg_ax650.axmodel")
# ✅ YOLO AXCL model loaded: yolov8n_seg_ax650.axmodel

# Test Depth-Anything
depth_model = DepthAnythingAXCL("/path/to/depth_anything_v2_ax650.axmodel")
# ✅ Depth-Anything AXCL model loaded: depth_anything_v2_ax650.axmodel
```

## Performance Targets

| Component | Model | TOPS | FPS | Latency | Device |
|-----------|-------|------|-----|---------|--------|
| leftd YOLO | YOLOv8n-seg | 1.5 | 20 | <50ms | AX-M1 |
| leftd Depth | Depth-Anything-V2 | 1.0 | 20 | <50ms | AX-M1 |
| rightd YOLO | YOLOv8n-seg | 1.5 | 20 | <50ms | AX-M1 |
| rightd Depth | Depth-Anything-V2 | 1.0 | 20 | <50ms | AX-M1 |
| **Total** | | **~6.0** | **20** | **<100ms** | **AX-M1** |

**Note**: AX-M1 runs independently from main RK3588 NPU - no shared resources.

## Troubleshooting

### Problem: `ImportError: No module named 'axengine'`
**Solution**: Install pyaxengine wheel:
```bash
pip install https://github.com/AXERA-TECH/pyaxengine/releases/download/0.1.3.rc1/axengine-0.1.3-py3-none-any.whl
```

### Problem: `FileNotFoundError: AXCL model not found`
**Solution**: Convert ONNX to .axmodel or download pre-converted models from Hugging Face.

### Problem: `axcl-smi: command not found`
**Solution**: Install AXCL host package:
```bash
sudo apt install axcl_host_aarch64_V3.6.2_20250603154858_NO4873.deb
```

### Problem: Low NPU utilization on AX-M1
**Check**:
1. Verify PCIe link: `lspci | grep -i axera`
2. Check inference provider: Should be `AXCLRTExecutionProvider`
3. Verify model format: Must be .axmodel (not .rknn)

## References

- **AXCL-SMI Documentation**: https://docs.radxa.com/en/aicore/ax-m1/axcl-smi
- **Pulsar2 Toolchain**: https://docs.radxa.com/en/aicore/ax-m1/pulsar2
- **Pulsar2 Full Docs**: https://pulsar2-docs.readthedocs.io/
- **pyaxengine GitHub**: https://github.com/AXERA-TECH/pyaxengine
- **Depth-Anything-V2 Models**: https://huggingface.co/AXERA-TECH/Depth-Anything-V2
- **AX-M1 Hardware**: https://docs.radxa.com/en/aicore/ax-m1/

## Next Steps

1. **Model Retraining**: Retrain YOLOv8n-seg on Thai dataset (vehicles, potholes, debris)
2. **Calibration**: Optimize quantization with representative Thai road scenes
3. **Benchmarking**: Measure actual FPS and latency on hardware
4. **Tuning**: Adjust confidence thresholds for Thai driving conditions
