# Pulsar2 Toolchain: YOLO Model Conversion for AX-M1

**Date**: 2025-10-24
**Toolchain**: Pulsar2 v3.2+ (AXERA official)
**Target Hardware**: AX650N / AX8850 (Radxa AICore AX-M1)
**Purpose**: Convert YOLOv5/YOLOv8 ONNX models to .axmodel for PCIe accelerator

---

## Overview

**Pulsar2** is AXERA's official toolchain for converting neural network models to `.axmodel` format for deployment on AX650/AX8850 NPUs. It handles:
- ONNX → .axmodel conversion
- INT8 quantization with calibration datasets
- Simulation and validation on x86 PC
- Performance profiling

**Supported Platforms**: AX650, AX650A, AX650N, AX8850, M76H (all use same toolchain)

---

## Installation

### Method 1: Docker (Recommended)

Pulsar2 is distributed as a Docker image for consistent environment:

```bash
# Pull Pulsar2 Docker image (ARM64 version for RK3588)
docker pull axera/pulsar2:v3.2-aarch64

# Run container with model directory mounted
docker run -it --rm \
  -v $(pwd)/models:/workspace/models \
  -v $(pwd)/output:/workspace/output \
  axera/pulsar2:v3.2-aarch64 bash
```

### Method 2: Native Installation

For development on x86 PC (model conversion):

```bash
# Download from AXERA GitHub or Radxa docs
wget https://github.com/AXERA-TECH/pulsar2-toolchain/releases/download/v3.2/pulsar2-v3.2-x86_64.tar.gz

# Extract
tar -xzf pulsar2-v3.2-x86_64.tar.gz
cd pulsar2-v3.2

# Add to PATH
export PATH=$(pwd)/bin:$PATH
export LD_LIBRARY_PATH=$(pwd)/lib:$LD_LIBRARY_PATH

# Verify installation
pulsar2 version
```

---

## YOLO Model Preparation

### Step 1: Export ONNX from PyTorch

**YOLOv8 (Ultralytics)**:
```python
from ultralytics import YOLO

# Load trained model
model = YOLO('yolov8s.pt')  # or yolov8n.pt, yolov8m.pt

# Export to ONNX with optimizations
model.export(
    format='onnx',
    imgsz=640,  # Input size
    simplify=True,  # Simplify graph
    opset=11,  # ONNX opset version
    dynamic=False  # Static batch size
)
# Output: yolov8s.onnx
```

**YOLOv5**:
```bash
cd yolov5/
python export.py --weights yolov5s.pt --include onnx --img 640 --simplify
# Output: yolov5s.onnx
```

### Step 2: Optimize ONNX (Required)

Use `onnxsim` to simplify graph before Pulsar2 conversion:

```bash
# Install onnxsim
pip install onnxsim

# Simplify model
onnxsim yolov8s.onnx yolov8s_sim.onnx

# Verify
onnx inspect -m yolov8s_sim.onnx
```

**Why required**: Pulsar2 requires optimized ONNX graphs. Without `onnxsim`, add `--onnx_opt.enable_onnxsim true` to build command.

---

## Pulsar2 Conversion Workflow

### Step 3: Create Calibration Dataset

INT8 quantization requires representative images for calibration:

```bash
# Create dataset directory
mkdir -p calibration_data/

# Copy 100-500 representative images
# - Should cover typical use cases (day/night, different objects)
# - Same resolution as model input (640×640 for YOLO)
cp /path/to/images/*.jpg calibration_data/

# Create image list
ls calibration_data/*.jpg > calib_list.txt
```

**Tip**: More images = better quantization accuracy, but slower conversion (~20-50 images sufficient for YOLO).

### Step 4: Create Pulsar2 Config JSON

**yolov8_config.json**:
```json
{
  "model_type": "ONNX",
  "npu_mode": "NPU1",
  "quant": {
    "input_configs": [
      {
        "tensor_name": "images",
        "calibration_dataset": "calibration_data/",
        "calibration_size": 32,
        "calibration_mean": [0, 0, 0],
        "calibration_std": [255.0, 255.0, 255.0]
      }
    ],
    "calibration_method": "MinMax",
    "precision_analysis": false
  },
  "input_processors": [
    {
      "tensor_name": "images",
      "tensor_format": "BGR",
      "src_format": "BGR",
      "src_dtype": "U8",
      "src_layout": "NHWC"
    }
  ],
  "output_processors": [
    {
      "tensor_name": "output0",
      "dst_perm": [0, 1, 2]
    }
  ],
  "compiler": {
    "check": 0
  }
}
```

**Key Fields**:
- `tensor_name`: Must match ONNX model node name (use `onnx inspect -n` to find)
- `calibration_dataset`: Path to calibration images
- `calibration_mean/std`: Normalization (YOLO uses [0,0,0] mean, [255,255,255] std)
- `npu_mode`: "NPU1" for single-core, "NPU2" for dual-core, "NPU3" for triple-core

### Step 5: Run Pulsar2 Build

```bash
# Convert ONNX to .axmodel
pulsar2 build \
  --target_hardware AX650N \
  --input yolov8s_sim.onnx \
  --output_dir output_ax650n \
  --config yolov8_config.json \
  --onnx_opt.enable_onnxsim true

# Expected output:
# Building... [====================] 100%
# Compilation time: ~11 seconds
# Output: output_ax650n/compiled.axmodel
```

**Hardware Targets**:
- `AX650` - Base platform
- `AX650N` - Enhanced variant (use for AX-M1)
- `AX8850` - High-end variant (also compatible with AX-M1)

**Tip**: Start with `AX650N`, then try `AX8850` for comparison.

### Step 6: Verify Output

```bash
# Check output structure
ls -lh output_ax650n/
# compiled.axmodel  <- Main deployable file
# compiler/         <- Debug info
# frontend/         <- Graph optimization
# quant/            <- Quantization data

# Inspect model metadata
onnx inspect -m -n -t output_ax650n/compiled.axmodel

# Rename for visualization (optional)
cp output_ax650n/compiled.axmodel yolov8s.axmodel.onnx
# Open in Netron: https://netron.app
```

---

## Simulation and Testing

### Step 7: Test on PC (x86 Simulation)

Pulsar2 can simulate inference on PC for validation:

```bash
# Install helper tools
pip install pulsar2-run-helper

# Prepare input
python3 -m pulsar2_run_helper.cli_classification \
  --pre_processing \
  --image_path test_image.jpg \
  --axmodel_path output_ax650n/compiled.axmodel \
  --intermediate_path sim_inputs/0

# Run inference simulation
pulsar2 run \
  --model output_ax650n/compiled.axmodel \
  --input_dir sim_inputs \
  --output_dir sim_outputs \
  --list input_list.txt

# Post-process output
python3 -m pulsar2_run_helper.cli_classification \
  --post_processing \
  --axmodel_path output_ax650n/compiled.axmodel \
  --intermediate_path sim_outputs/0
```

**Note**: Simulation is for validation only. Actual performance measured on hardware.

### Step 8: Deploy to AX-M1 Hardware

Copy model to device:
```bash
# Copy to RK3588 board
scp output_ax650n/compiled.axmodel root@rk3588:/data/models/yolov8s_blindspot.axmodel
```

Test on hardware:
```bash
# Performance benchmark
ax_run_model -m /data/models/yolov8s_blindspot.axmodel -w 3 -r 100
# -w 3: 3 warmup runs
# -r 100: 100 measurement runs
# Expected: ~4.5ms per inference

# Inference test with image
sample_npu_yolov8 -m /data/models/yolov8s_blindspot.axmodel -i test.jpg -r 10
```

---

## Configuration Guide

### NPU Mode Selection

| Mode | Description | Use Case |
|------|-------------|----------|
| `NPU1` | Single NPU core | Small models, lowest latency |
| `NPU2` | Dual NPU cores | Medium models, balanced |
| `NPU3` | Triple NPU cores | Large models, highest throughput |

**Recommendation for YOLO**:
- YOLOv8n/YOLOv5s: `NPU1` (sufficient, lowest latency)
- YOLOv8s: `NPU1` or `NPU2`
- YOLOv8m: `NPU2` or `NPU3`

### Quantization Methods

| Method | Description | Accuracy | Speed |
|--------|-------------|----------|-------|
| `MinMax` | Min/max range per tensor | Good | Fast |
| `Percentile` | Outlier-robust | Better | Slower |
| `MSE` | Mean squared error | Best | Slowest |

**Recommendation**: Start with `MinMax`, use `Percentile` if accuracy drops.

### Input/Output Formats

**YOLO typically uses**:
- Input: BGR, NHWC, U8 (0-255)
- Normalization: mean=[0,0,0], std=[255,255,255] (divide by 255)
- Output: Float32, shape depends on model (e.g., [1, 84, 8400] for YOLOv8)

---

## Common Issues and Solutions

### Issue 1: "Tensor name not found"

**Error**: `tensor_name 'images' not found in model`

**Solution**: Check actual tensor names
```bash
onnx inspect -n yolov8s_sim.onnx | grep input
# Use actual name found, or use "DEFAULT" in config
```

### Issue 2: Calibration dataset format

**Error**: `Failed to load calibration image`

**Solution**: Ensure images are:
- Same size as model input (640×640)
- BGR format (not RGB)
- JPEG or PNG

### Issue 3: Quantization accuracy loss

**Symptom**: Model works on PC but poor accuracy on hardware

**Solution**:
1. Use more calibration images (100+)
2. Try `Percentile` calibration method
3. Check normalization parameters match training

### Issue 4: Model too large for NPU

**Error**: `Model size exceeds NPU memory`

**Solution**:
- Use smaller model variant (YOLOv8n instead of YOLOv8m)
- Enable model splitting (multi-stage inference)
- Reduce input size (512×512 instead of 640×640)

---

## Performance Expectations

### AX8850 (AX-M1) Benchmarks

| Model | Input Size | NPU Mode | Latency | TOPS Usage |
|-------|------------|----------|---------|------------|
| YOLOv8n | 640×640 | NPU1 | ~3.5ms | ~8 TOPS |
| YOLOv8s | 640×640 | NPU1 | ~4.5ms | ~10 TOPS |
| YOLOv8m | 640×640 | NPU2 | ~8ms | ~15 TOPS |
| YOLOv5s | 640×640 | NPU1 | ~4ms | ~9 TOPS |

**Total NPU Capacity**: 18 TOPS (AX650N INT8)
**Expected Usage**: 3-4 models can run concurrently (leftd + rightd + webcamd)

---

## Integration with EnhancedOpenPilot

### Final Directory Structure

```
/data/models/
├── yolov8s_blindspot.axmodel        # For leftd/rightd
├── yolov8n_driver_monitor.axmodel   # For webcamd/driverd
└── yolov8s_validation.axmodel       # Backup/test model
```

### Python Integration (Preview)

```python
# In leftd.py
from openpilot.common.axcl_runner import AXCLRunner

# Initialize
detector = AXCLRunner(
    model_path="/data/models/yolov8s_blindspot.axmodel",
    device_id=0  # AX-M1 PCIe device
)
detector.init_runtime()

# Inference
yolo_input = rga_pool.resize_for_yolo(frame)  # 640×640 BGR
detections = detector.infer(yolo_input)  # ~4.5ms
```

---

## Next Steps

1. **Phase 1**: Convert YOLOv8s model for blind-spot detection
   ```bash
   python export_yolo.py  # Export ONNX
   pulsar2 build ...      # Convert to .axmodel
   ```

2. **Phase 2**: Test on PC simulation
   ```bash
   pulsar2 run ...        # Validate accuracy
   ```

3. **Phase 3**: Deploy to AX-M1 hardware
   ```bash
   ax_run_model ...       # Benchmark latency
   ```

4. **Phase 4**: Integrate with leftd/rightd
   - Create AXCL Python wrapper
   - Replace RKNN detector with AXCL detector

---

## References

- **Pulsar2 Docs**: https://pulsar2-docs.readthedocs.io/en/latest/
- **AX650 Quick Start**: https://pulsar2-docs.readthedocs.io/en/latest/user_guides_quick/quick_start_ax650.html
- **AXERA GitHub**: https://github.com/AXERA-TECH
- **ax-pipeline Examples**: https://github.com/AXERA-TECH/ax-pipeline
- **Model Hub**: https://huggingface.co/AXERA-TECH

---

**Status**: 📋 Ready for model conversion
**Toolchain Version**: Pulsar2 v3.2+
**Target Hardware**: AX650N / AX8850 (Radxa AICore AX-M1)
