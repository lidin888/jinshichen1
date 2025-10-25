# Blindspot Camera Models (AX-M1 PCIe Accelerator)

This directory contains `.axmodel` files for inference on AX-M1 PCIe accelerator.

## Downloaded Models

### Depth-Anything-V2 (✅ Ready)
- **File**: `depth_anything_v2_vits_ax650.axmodel`
- **Size**: 27 MB
- **Variant**: ViT-S (Small, fastest)
- **Input**: 518×518 RGB
- **Inference**: 33ms @ AX650
- **Source**: https://huggingface.co/AXERA-TECH/Depth-Anything-V2
- **Status**: ✅ Downloaded and ready to use

### YOLOv8n-seg (⚠️ Needs Conversion)
- **Required file**: `yolov8n_seg_ax650.axmodel`
- **Current status**: ❌ Not yet converted
- **Available**: RKNN format at `/home/vcar/nagaspilot/selfdrive/modeld/models/yolov8n_seg_rk3588.rknn`
- **Action needed**: Convert ONNX → axmodel using Pulsar2

## Model Conversion Required

YOLOv8n-seg must be converted from ONNX to .axmodel format:

### Option 1: Convert Locally (requires x86_64 PC)
```bash
# On x86_64 PC with Pulsar2 installed:
cd /home/vcar/nagaspilot/tools/axcl
./convert_yolov8_to_axmodel.sh yolov8n-seg.onnx yolov8n_seg_ax650.axmodel
scp yolov8n_seg_ax650.axmodel vcar@device:/home/vcar/nagaspilot/selfdrive/sided/models/
```

### Option 2: Export from Ultralytics + Convert
```bash
# Export to ONNX first:
pip install ultralytics
yolo export model=yolov8n-seg.pt format=onnx opset=13 imgsz=640

# Then convert with Pulsar2 (on x86_64):
pulsar2 build \
  --input yolov8n-seg.onnx \
  --output yolov8n_seg_ax650.axmodel \
  --config yolov8_config.json \
  --target_hardware AX650
```

### Option 3: Download Pre-converted (if available)
Check https://huggingface.co/AXERA-TECH/YOLOv8 for pre-converted models.

## Environment Configuration

Once models are ready, set:

```bash
# For both left and right cameras (fallback):
export SIDE_YOLO_MODEL="/home/vcar/nagaspilot/selfdrive/sided/models/yolov8n_seg_ax650.axmodel"
export SIDE_YOLO_FORMAT="yolov8"
export SIDE_YOLO_INPUT="640x640"

export SIDE_DEPTH_MODEL="/home/vcar/nagaspilot/selfdrive/sided/models/depth_anything_v2_vits_ax650.axmodel"
export SIDE_DEPTH_INPUT="518x518"
export SIDE_DEPTH_SCALE="1.0"
export SIDE_DEPTH_MIN="0.5"
export SIDE_DEPTH_MAX="80.0"
```

## Testing Models

```python
# Test Depth-Anything (should work now)
from selfdrive.modeld.vision.depth_anything_axcl import DepthAnythingAXCL
depth = DepthAnythingAXCL("/home/vcar/nagaspilot/selfdrive/sided/models/depth_anything_v2_vits_ax650.axmodel")
# ✅ Depth-Anything AXCL model loaded: depth_anything_v2_vits_ax650.axmodel

# Test YOLO (will fail until converted)
from selfdrive.modeld.vision.yolo_axcl import YoloAXCLDetector
yolo = YoloAXCLDetector("/home/vcar/nagaspilot/selfdrive/sided/models/yolov8n_seg_ax650.axmodel")
# ❌ FileNotFoundError: AXCL model not found
```

## Performance Targets

| Model | Format | Device | TOPS | FPS | Latency |
|-------|--------|--------|------|-----|---------|
| Depth-Anything-V2 ViT-S | .axmodel | AX-M1 | ~1.0 | 20 | 33ms |
| YOLOv8n-seg | .axmodel | AX-M1 | ~1.5 | 20 | <50ms |
| **Total per camera** | | **AX-M1** | **~2.5** | **20** | **<100ms** |

With 2 cameras (left + right), total AX-M1 usage: ~5.0 TOPS (within 6.0 TOPS budget).

## Next Steps

1. **Convert YOLOv8n-seg to axmodel** - Priority task
2. Test both models with actual camera input
3. Benchmark FPS and latency on hardware
4. Retrain YOLOv8n-seg on Thai dataset (vehicles, potholes)

## References

- **AX-M1 Integration Guide**: `/home/vcar/nagaspilot/docs/AX_M1_AXCL_INTEGRATION.md`
- **Conversion Scripts**: `/home/vcar/nagaspilot/tools/axcl/`
- **Pulsar2 Docs**: https://pulsar2-docs.readthedocs.io/
- **AXERA Models**: https://huggingface.co/AXERA-TECH
