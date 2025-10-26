# Blindspot Camera Models (AX-M1 PCIe Accelerator)

Model assets for the left/right blind-spot daemons live here.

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

## Environment Configuration

```bash
# Shared defaults (override per camera if needed)
export SIDE_YOLO_MODEL="/home/vcar/nagaspilot/selfdrive/leftd/models/yolov8n_seg_ax650.axmodel"
export SIDE_YOLO_FORMAT="yolov8"
export SIDE_YOLO_INPUT="640x640"

export SIDE_DEPTH_MODEL="/home/vcar/nagaspilot/selfdrive/leftd/models/depth_anything_v2_vits_ax650.axmodel"
export SIDE_DEPTH_INPUT="518x518"
export SIDE_DEPTH_SCALE="1.0"
export SIDE_DEPTH_MIN="0.5"
export SIDE_DEPTH_MAX="80.0"
```

Set `LEFT_*`/`RIGHT_*` environment variables to override for individual cameras.
