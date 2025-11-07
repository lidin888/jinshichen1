# RKNN Model Conversion for RK3588

## Overview

EnhancedOpenpilot on RK3588 uses **RKNN (Rockchip Neural Network)** models for NPU-accelerated inference. ONNX models must be converted to `.rknn` format before deployment.

## Prerequisites

### PC-Side Conversion Tool (x86_64 Linux required)
```bash
# Download rknn-toolkit2 from Rockchip
# https://github.com/rockchip-linux/rknn-toolkit2
pip install rknn-toolkit2
```

### Device-Side Runtime (already in repo)
```bash
# On RK3588 device - install from lubancat packages
pip install ~/lubancat/.../rknn_toolkit_lite2-*.whl
```

## Required Models

Convert these ONNX models to RKNN:
1. `driving_vision.onnx` → `driving_vision.rknn`
2. `driving_policy.onnx` → `driving_policy.rknn`
3. `dmonitoring_model.onnx` → `dmonitoring_model.rknn`
4. `tiny_yolov4_license_plates.onnx` → `tiny_yolov4_license_plate.rknn` (already generated and tracked in repo)

## Conversion Script

Use the provided conversion script:

```bash
# On x86_64 PC with rknn-toolkit2 installed
python3 tools/rknn/convert_models.py
```

Or convert manually:

```python
from rknn.api import RKNN

rknn = RKNN(verbose=True)

# Configure for RK3588
rknn.config(target_platform='rk3588')

# Load ONNX
rknn.load_onnx(model='driving_vision.onnx')

# Build (with or without quantization)
rknn.build(do_quantization=False)

# Export
rknn.export_rknn('driving_vision.rknn')
rknn.release()
```

## Quantization

For better NPU performance, use quantization:

```python
# Prepare calibration dataset (representative inputs)
rknn.build(do_quantization=True, dataset='calibration_data.txt')
```

Dataset format (text file with image paths):
```
path/to/sample1.jpg
path/to/sample2.jpg
...
```

## Validation

After conversion, test on device:

```bash
# Check model info
python3 -m openpilot.selfdrive.modeld.runners.rknn_runner \
    --info selfdrive/modeld/models/driving_vision.rknn

# Run inference test
python3 selfdrive/modeld/modeld.py
```

## Build Pipeline Integration

Add to CI/CD:

1. **Build stage** (x86_64 with rknn-toolkit2):
   - Convert all ONNX → RKNN
   - Store `.rknn` files as artifacts

2. **Deploy stage** (RK3588 device):
   - Copy `.rknn` files to `selfdrive/modeld/models/`
   - Install rknn-toolkit-lite2
   - Launch EnhancedOpenpilot

## References

- Lubancat examples: `~/lubancat/lubancat_rk_code_storage/python_lubancat_RK_tutorial_code/ai/`
- RKNN docs: https://github.com/rockchip-linux/rknn-toolkit2
- Model runner: `selfdrive/modeld/runners/rknn_runner.py`
### Rebuilding the License Plate Detector

```python
from pathlib import Path
from rknn.api import RKNN

onnx = Path('/home/vcar/AXCL/tiny_yolov4_license_plates.onnx')
output = Path('selfdrive/modeld/models/tiny_yolov4_license_plate.rknn')
output.parent.mkdir(parents=True, exist_ok=True)

rknn = RKNN(verbose=False)
rknn.config(target_platform='rk3588', optimization_level=3)
rknn.load_onnx(str(onnx))
rknn.build(do_quantization=False)
rknn.export_rknn(str(output))
rknn.release()
```

Deploy to device:

```bash
cp selfdrive/modeld/models/tiny_yolov4_license_plate.rknn /data/params/d/eop_plate_rk3588.rknn
```
