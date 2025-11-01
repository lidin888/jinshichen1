# Revised NPU Allocation - Move Stereod to AXCL

**Date:** 2025-10-25
**Decision:** Move stereod processing from RK3588 NPU to AX-M1 AXCL to free up main NPU

## Problem
RK3588 NPU is at 100% capacity (6.0 TOPS), preventing future expansion.

## Solution
**Move stereod (YOLOv8 + PP-LiteSeg) to AX-M1 PCIe accelerator via AXCL.**

## Revised Architecture

### RK3588 NPU (6.0 TOPS) - Dedicated to modeld
```
modeld (supercombo): 3.5 TOPS @ 20 Hz
  ├─ Vision model (temporal frames)
  └─ Policy model (driving commands)

Utilization: 58% (2.5 TOPS headroom)
```

### AX-M1 PCIe (24 TOPS) - All camera processing
```
stereod (front stereo):
  ├─ YOLOv8n-seg: 1.5 TOPS @ 20 Hz
  └─ PP-LiteSeg: 1.0 TOPS @ 20 Hz

leftd (rear-left blindspot):
  ├─ YOLOv8n-seg: 1.5 TOPS @ 20 Hz
  └─ Depth-Anything-V2: 1.0 TOPS @ 20 Hz

rightd (rear-right blindspot):
  ├─ YOLOv8n-seg: 1.5 TOPS @ 20 Hz
  └─ Depth-Anything-V2: 1.0 TOPS @ 20 Hz

Total: 7.5 TOPS (31% utilized, 16.5 TOPS free)
```

## Implementation Steps

### 1. Download ONNX Models
```bash
cd /home/vcar/nagaspilot/tools/axcl
./download_onnx_models.sh
# Downloads:
# - yolov8n-seg.onnx (6.2 MB)
# - pp_liteseg_cityscapes.onnx (~9 MB)
```

### 2. Convert ONNX → AXModel (on x86_64 PC with Pulsar2)
```bash
# Transfer ONNX files to x86_64 PC, then:
./convert_yolov8_to_axmodel.sh yolov8n-seg.onnx yolov8n_seg_ax650.axmodel
./convert_ppliteseg_to_axmodel.sh pp_liteseg_cityscapes.onnx pp_liteseg_ax650.axmodel
```

### 3. Deploy AXModel Files to Device
```bash
# Copy to shared blindspot directory on device:
scp yolov8n_seg_ax650.axmodel vcar@device:/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/
scp pp_liteseg_ax650.axmodel vcar@device:/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/

# Also use for stereod (shared models):
ln -s /home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/yolov8n_seg_ax650.axmodel \
      /home/vcar/nagaspilot/selfdrive/stereod/models/
ln -s /home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/pp_liteseg_ax650.axmodel \
      /home/vcar/nagaspilot/selfdrive/stereod/models/
```

### 4. Update stereod.py to Use AXCL
```python
# selfdrive/stereod/stereod.py

# OLD (RKNN):
from openpilot.selfdrive.modeld.vision.yolo_rknn import YoloRKNNDetector
from openpilot.selfdrive.modeld.vision.pp_liteseg_rknn import PPLiteSegRKNN

# NEW (AXCL):
from openpilot.selfdrive.modeld.vision.yolo_axcl import YoloAXCLDetector
from openpilot.selfdrive.modeld.vision.pp_liteseg_axcl import PPLiteSegAXCL

# Initialize with .axmodel files
yolo = YoloAXCLDetector(
    model_path="/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/yolov8n_seg_ax650.axmodel",
    model_format="yolov8",
    input_size=(640, 640)
)

ppliteseg = PPLiteSegAXCL(
    model_path="/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/pp_liteseg_ax650.axmodel",
    input_size=(512, 512)
)
```

## Benefits

| Metric | Before (RKNN) | After (AXCL) | Improvement |
|--------|---------------|--------------|-------------|
| **stereod FPS** | 15 Hz | 20 Hz | +33% |
| **Latency** | ~67ms | ~50ms | -25% |
| **RK3588 Usage** | 100% | 58% | 42% freed |
| **Parallel cameras** | 1 (stereo only) | 4 (full 360°) | +300% |
| **Future headroom** | 0 TOPS | 19 TOPS total | ∞ |

## Model Format Compatibility

| Source | Format | Runs On | Conversion Needed |
|--------|--------|---------|-------------------|
| RKNN Model Zoo ONNX | .onnx | Neither (intermediate) | → .rknn OR .axmodel |
| Converted RKNN | .rknn | RK3588 NPU only | ❌ Cannot use on AXCL |
| Converted AXCL | .axmodel | AX-M1 PCIe only | ❌ Cannot use on RKNN |

**Key insight:** RKNN Model Zoo provides ONNX models that can be converted to EITHER format!

## Conversion Tools

- **ONNX → RKNN:** rknn-toolkit2 (for RK3588 NPU)
- **ONNX → AXModel:** Pulsar2 (for AX-M1 PCIe)

Both start from same ONNX source from RKNN Model Zoo.

## Next Steps
1. ✅ Download ONNX models (use `download_onnx_models.sh`)
2. ⏳ Install Pulsar2 on x86_64 PC (https://pulsar2-docs.readthedocs.io/)
3. ⏳ Convert ONNX → AXModel
4. ⏳ Update stereod.py to use AXCL wrappers
5. ⏳ Test with actual camera hardware
6. ⏳ Benchmark FPS and latency improvements

## References
- AXCL wrappers: `selfdrive/modeld/vision/{yolo,pp_liteseg}_axcl.py`
- RKNN Model Zoo: `~/lubancat/rknn_model_zoo/`
- Pulsar2 docs: https://pulsar2-docs.readthedocs.io/
- AX-M1 guide: https://docs.radxa.com/en/aicore/ax-m1/axcl-smi
