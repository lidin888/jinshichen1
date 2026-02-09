# Example Models

This directory contains example OpenPilot models and their converted RKNN versions.

## Models Included

### 1. driving_vision
**Original ONNX:**
- File: `driving_vision.onnx`
- Size: ~45 MB
- Opset: 17
- Inputs: img (UINT8), big_img (UINT8)
- Purpose: Visual perception for autonomous driving

**Converted RKNN:**
- File: `driving_vision_new.rknn`
- Size: ~36 MB (20% reduction)
- Quantization: INT8
- Target: RK3588 NPU
- Conversion time: ~10 minutes

### 2. driving_policy
**Original ONNX:**
- File: `driving_policy.onnx`
- Size: ~14 MB
- Opset: 17
- Inputs: desire_pulse, traffic_convention, features_buffer
- Purpose: Driving policy decisions

**Converted RKNN:**
- File: `driving_policy_new.rknn`
- Size: ~8.2 MB (41% reduction)
- Quantization: INT8
- Target: RK3588 NPU
- Conversion time: ~5 minutes

## How These Were Converted

### Vision Model Pipeline:
```bash
# 1. Simplify
onnxsim driving_vision.onnx driving_vision_simplified.onnx

# 2. Downgrade opset 17→14
python3 ../scripts/2_downgrade_opset.py \
    driving_vision_simplified.onnx \
    driving_vision_opset14.onnx

# 3. Fix UINT8 inputs → FLOAT32
python3 ../scripts/3_fix_vision_inputs.py \
    driving_vision_opset14.onnx \
    driving_vision_opset14_fp32.onnx

# 4. Convert to RKNN
python3 ../scripts/4_convert_to_rknn.py \
    driving_vision_opset14_fp32.onnx \
    driving_vision_new.rknn \
    ../dataset/vision_dataset.txt
```

### Policy Model Pipeline:
```bash
# 1. Simplify
onnxsim driving_policy.onnx driving_policy_simplified.onnx

# 2. Downgrade opset 17→14
python3 ../scripts/2_downgrade_opset.py \
    driving_policy_simplified.onnx \
    driving_policy_opset14.onnx

# 3. Convert to RKNN (no input fix needed)
python3 ../scripts/4_convert_to_rknn.py \
    driving_policy_opset14.onnx \
    driving_policy_new.rknn \
    ../dataset/policy_dataset.txt
```

### Or Use the All-in-One Script:
```bash
# Vision
python3 ../scripts/convert_all.py \
    driving_vision.onnx \
    driving_vision_new.rknn \
    --type vision \
    --dataset ../dataset/vision_dataset.txt

# Policy
python3 ../scripts/convert_all.py \
    driving_policy.onnx \
    driving_policy_new.rknn \
    --type policy \
    --dataset ../dataset/policy_dataset.txt
```

## Using These Examples

### Test the Conversion Pipeline
```bash
cd ~/EnhancedOpenPilot/tools/rknn_converter/examples

# Convert the example models yourself
python3 ../scripts/convert_all.py \
    driving_vision.onnx \
    my_vision.rknn \
    --type vision \
    --dataset ../dataset/vision_dataset.txt

# Compare with provided output
ls -lh my_vision.rknn driving_vision_new.rknn
```

### Load and Test RKNN Models
```python
from rknn.api import RKNN
import numpy as np

# Load model
rknn = RKNN()
ret = rknn.load_rknn('driving_vision_new.rknn')
print(f'Load: {"Success" if ret == 0 else "Failed"}')

# Initialize runtime
ret = rknn.init_runtime()
print(f'Init: {"Success" if ret == 0 else "Failed"}')

# Create dummy input (batch=1, channels=12, height=128, width=256)
img = np.random.rand(1, 12, 128, 256).astype(np.float32)
big_img = np.random.rand(1, 12, 128, 256).astype(np.float32)

# Run inference
outputs = rknn.inference(inputs=[img, big_img])
print(f'Outputs: {len(outputs)} tensors')
print(f'Shapes: {[o.shape for o in outputs]}')

# Cleanup
rknn.release()
```

### Compare ONNX vs RKNN
```python
import onnxruntime as ort
import numpy as np
from rknn.api import RKNN

# Create test input
img = np.random.rand(1, 12, 128, 256).astype(np.float32)
big_img = np.random.rand(1, 12, 128, 256).astype(np.float32)

# ONNX inference
sess = ort.InferenceSession('driving_vision.onnx')
onnx_out = sess.run(None, {'img': img, 'big_img': big_img})

# RKNN inference
rknn = RKNN()
rknn.load_rknn('driving_vision_new.rknn')
rknn.init_runtime()
rknn_out = rknn.inference(inputs=[img, big_img])

# Compare
print('ONNX output shape:', onnx_out[0].shape)
print('RKNN output shape:', rknn_out[0].shape)

# Calculate difference (accounting for quantization)
diff = np.abs(onnx_out[0] - rknn_out[0])
print(f'Mean difference: {diff.mean():.6f}')
print(f'Max difference: {diff.max():.6f}')
```

## Model Specifications

### driving_vision_new.rknn
```
Platform: RK3588
Format: RKNN
Quantization: INT8
Inputs:
  - img: [1, 12, 128, 256] FLOAT32
  - big_img: [1, 12, 128, 256] FLOAT32
Outputs:
  - outputs: [1, ...] INT8 (dequantized to FLOAT32)
Optimization: Level 3
Algorithm: KL divergence
```

### driving_policy_new.rknn
```
Platform: RK3588
Format: RKNN
Quantization: INT8
Inputs:
  - desire_pulse: [1, 100, 8] FLOAT16
  - traffic_convention: [1, 2] FLOAT16
  - features_buffer: [1, 99, 512] FLOAT16
Outputs:
  - outputs: [1, 4954] INT8 (dequantized to FLOAT32)
Optimization: Level 3
Algorithm: KL divergence
```

## Benchmarks

### Conversion Performance
```
Model           | ONNX Size | RKNN Size | Reduction | Time
----------------|-----------|-----------|-----------|--------
driving_vision  | 45 MB     | 36 MB     | 20%       | ~10min
driving_policy  | 14 MB     | 8.2 MB    | 41%       | ~5min
```

### Expected Inference Speed (RK3588 NPU)
```
Model           | NPU (INT8) | CPU (FP32) | Speedup
----------------|------------|------------|--------
driving_vision  | ~15ms      | ~80ms      | 5.3x
driving_policy  | ~5ms       | ~25ms      | 5.0x
```

*Note: Actual speeds may vary based on system configuration*

## File Hashes (for verification)

```bash
# Generate checksums
md5sum driving_vision.onnx driving_vision_new.rknn
md5sum driving_policy.onnx driving_policy_new.rknn
```

## Reference

These models were successfully converted using:
- RKNN Toolkit: 2.3.2
- ONNX: 1.16.1
- ONNXRuntime: 1.19.2
- Python: 3.10
- Ubuntu: 22.04

For detailed conversion process, see:
- [../QUICKSTART.md](../QUICKSTART.md) - Quick start guide
- [../README.md](../README.md) - Full documentation
- [../docs/CONVERSION_GUIDE.md](../docs/CONVERSION_GUIDE.md) - Detailed walkthrough

---

**Last Updated:** November 2025
**Source:** OpenPilot (openpilot/selfdrive/modeld/models/)
**Status:** ✓ Verified Working on RK3588
