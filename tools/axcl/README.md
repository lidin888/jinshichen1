# AXCL Model Conversion for AX-M1 PCIe Accelerator

This directory contains scripts to convert ONNX models to AXModel format for AX-M1 PCIe accelerator.

## Prerequisites

**⚠️ IMPORTANT**: Model conversion **MUST** run on x86_64 PC, not on ARM device!

### On x86_64 PC:
1. Install Docker: https://docs.docker.com/get-docker/
2. Install Pulsar2 toolchain: https://pulsar2-docs.readthedocs.io/
3. Prepare calibration dataset (100-1000 representative images)

## Available Scripts

### 1. YOLOv8n-seg Conversion
```bash
./convert_yolov8_to_axmodel.sh yolov8n-seg.onnx yolov8n_seg_ax650.axmodel
```

### 2. Depth-Anything-V2 Conversion
```bash
./convert_depth_anything_to_axmodel.sh depth_anything_v2.onnx depth_anything_v2_ax650.axmodel
```

## Quick Start (YOLOv8n-seg)

### Step 1: Export ONNX (on any machine with ultralytics)
```bash
pip install ultralytics
cd /tmp
python3 << 'PYTHON'
from ultralytics import YOLO
model = YOLO('yolov8n-seg.pt')
model.export(format='onnx', opset=13, imgsz=640)
print("✅ ONNX exported to: yolov8n-seg.onnx")
PYTHON
```

### Step 2: Prepare Calibration Data
```bash
mkdir -p calibration_data
# Add 100-1000 images representing your use case
# For vehicle/pothole detection: Thai road scenes
cp /path/to/thai/road/images/*.jpg calibration_data/
```

### Step 3: Convert to AXModel (x86_64 PC only)
```bash
./convert_yolov8_to_axmodel.sh yolov8n-seg.onnx yolov8n_seg_ax650.axmodel
```

### Step 4: Deploy to Device
```bash
scp yolov8n_seg_ax650.axmodel vcar@device:/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/
```

## Alternative: Use Pre-converted Models

### Depth-Anything-V2 (✅ Already Downloaded)
```bash
# Already available at:
# /home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/depth_anything_v2_vits_ax650.axmodel
```

### YOLOv8 (Check AXERA-TECH)
```bash
# Check for pre-converted models:
# https://huggingface.co/AXERA-TECH/YOLOv8
```

## Current Status

| Model | ONNX Available | AXModel Status | Location |
|-------|----------------|----------------|----------|
| Depth-Anything-V2 ViT-S | N/A | ✅ Downloaded | `selfdrive/modeld/models/blindspot/` |
| YOLOv8n-seg | ⏳ Exporting | ❌ Needs conversion | TBD |

## Next Steps

1. **Finish ultralytics installation** (currently installing)
2. **Export YOLOv8n-seg to ONNX** using ultralytics
3. **Transfer ONNX to x86_64 PC**
4. **Run Pulsar2 conversion** on x86_64
5. **Copy axmodel back to device**
6. **Test both models** on AX-M1 hardware

## References

- Pulsar2 Docs: https://pulsar2-docs.readthedocs.io/
- AXERA Models: https://huggingface.co/AXERA-TECH
- Integration Guide: `/home/vcar/nagaspilot/docs/AX_M1_AXCL_INTEGRATION.md`
