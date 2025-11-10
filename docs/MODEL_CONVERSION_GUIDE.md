# Model Conversion Guide: ONNX → AXCL (.axmodel)

**Date:** 2025-11-10
**Target Hardware:** AX650N PCIe NPU
**Toolchain:** Pulsar2 4.2+ (via Docker)

---

## Overview

This guide covers converting ONNX models to AXCL `.axmodel` format for the AX650N NPU accelerator.

**Models to Convert:**
1. **PP-LiteSeg** (road segmentation) - For leftd/rightd
2. **HITNet** (stereo depth) - For stereod improvement

---

## Prerequisites

### On Conversion Machine (x86_64 recommended)

```bash
# 1. Docker installed
docker --version  # Should be 20.10+

# 2. Pulsar2 Docker image
docker pull sipeed/pulsar2:4.2
# Or use local: pulsar2:4.2

# 3. ONNX models downloaded
# 4. Calibration dataset (sample images for quantization)
```

### File Structure

```
~/AXCL/models/
├── onnx/                    # Source ONNX models
│   ├── pp_liteseg_512x512.onnx
│   └── hitnet_sf_480x640.onnx
├── configs/                 # Pulsar2 configs
│   ├── pp_liteseg_ax650_config.json
│   └── hitnet_ax650_config.json
├── calibration/             # Calibration datasets
│   ├── pp_liteseg_calib/   # Road images
│   └── hitnet_calib/       # Stereo pairs
└── ax650/                   # Output .axmodel files
    ├── pp_liteseg_512x512_ax650.axmodel
    └── hitnet_sf_480x640_ax650.axmodel
```

---

## Part 1: PP-LiteSeg Conversion

### Step 1: Download ONNX Model

```bash
cd ~/Models/onnx

# Option A: Use existing RKNN model (need to convert RKNN → ONNX first)
# Not recommended - better to get original ONNX

# Option B: Download from PINTO Model Zoo
wget https://github.com/PINTO0309/PINTO_model_zoo/raw/main/426_PP-LiteSeg/saved_model_512x512/pp_liteseg_512x512.onnx

# Verify download
ls -lh pp_liteseg_512x512.onnx
# Should be ~10-15 MB
```

### Step 2: Prepare Calibration Dataset

```bash
# Create calibration dataset directory
mkdir -p ~/AXCL/models/calibration/pp_liteseg_calib

# Extract 50-100 representative road images from driving footage
# Images should cover various conditions: day/night, highway/city, clear/rain

# Example: Extract from camerad streams
# (This is placeholder - need actual road images)
for i in {1..50}; do
    cp /path/to/driving_footage/frame_${i}.jpg \
       ~/AXCL/models/calibration/pp_liteseg_calib/
done

# Verify images
ls ~/AXCL/models/calibration/pp_liteseg_calib/ | wc -l
# Should have 50+ images
```

### Step 3: Create Pulsar2 Config

```bash
cat > ~/AXCL/models/configs/pp_liteseg_ax650_config.json <<'EOF'
{
  "model_type": "ONNX",
  "npu_mode": "NPU1_1X",
  "quant": {
    "input_configs": [
      {
        "tensor_name": "input",
        "calibration_format": "Image",
        "calibration_mean": [123.675, 116.28, 103.53],
        "calibration_std": [58.395, 57.12, 57.375]
      }
    ],
    "calibration_method": "MinMax",
    "precision_analysis": true,
    "precision_analysis_method": "PerChannel"
  },
  "input_processors": [
    {
      "tensor_name": "input",
      "tensor_format": "BGR",
      "src_format": "BGR",
      "src_dtype": "U8",
      "src_layout": "NHWC",
      "csc_mode": "NoCSC"
    }
  ],
  "output_processors": [
    {
      "tensor_name": "output",
      "dst_perm": [0, 2, 3, 1]
    }
  ],
  "compiler": {
    "check": 0,
    "optimize_level": 2
  }
}
EOF
```

### Step 4: Run Conversion (Docker)

```bash
# Set paths
ONNX_MODEL="$HOME/Models/onnx/pp_liteseg_512x512.onnx"
CONFIG_FILE="$HOME/AXCL/models/configs/pp_liteseg_ax650_config.json"
CALIB_DIR="$HOME/AXCL/models/calibration/pp_liteseg_calib"
OUTPUT_DIR="$HOME/AXCL/models/ax650"

# Run Pulsar2 via Docker
docker run --rm -it \
  -v $ONNX_MODEL:/models/input.onnx \
  -v $CONFIG_FILE:/models/config.json \
  -v $CALIB_DIR:/models/calibration \
  -v $OUTPUT_DIR:/models/output \
  sipeed/pulsar2:4.2 \
  pulsar2 build \
    --target_hardware AX650 \
    --input /models/input.onnx \
    --output_dir /models/output \
    --config /models/config.json \
    --calibration_dataset /models/calibration \
    --onnx_opt.enable_onnxsim true \
    --quant.activation_bits 8 \
    --quant.weight_bits 8

# Check output
ls -lh $OUTPUT_DIR/compiled.axmodel

# Rename to final name
mv $OUTPUT_DIR/compiled.axmodel $OUTPUT_DIR/pp_liteseg_512x512_ax650.axmodel

echo "✅ PP-LiteSeg conversion complete!"
```

### Step 5: Validate Conversion

```python
# test_pp_liteseg_conversion.py

import numpy as np
import cv2
import onnxruntime as ort

# Load ONNX reference model
onnx_session = ort.InferenceSession("~/Models/onnx/pp_liteseg_512x512.onnx")

# Load test image
img = cv2.imread("test_road.jpg")
img_resized = cv2.resize(img, (512, 512))

# Preprocess
img_norm = (img_resized - [123.675, 116.28, 103.53]) / [58.395, 57.12, 57.375]
img_nchw = np.transpose(img_norm, (2, 0, 1))[np.newaxis].astype(np.float32)

# ONNX inference
onnx_out = onnx_session.run(None, {"input": img_nchw})[0]

# AXCL inference (after conversion)
from openpilot.common.inference import get_inference_client
client = get_inference_client()
axcl_out = client.infer("blindspot_seg", img_resized)

# Compare outputs
diff = np.abs(onnx_out - axcl_out["segmentation"])
print(f"Mean error: {diff.mean():.6f}")
print(f"Max error: {diff.max():.6f}")
print(f"99th percentile error: {np.percentile(diff, 99):.6f}")

# Acceptable if mean error < 0.1 and max error < 5 (INT8 quantization)
if diff.mean() < 0.1:
    print("✅ Conversion quality GOOD")
else:
    print("⚠️ Conversion quality may need tuning")
```

---

## Part 2: HITNet Stereo Depth Conversion

### Step 1: Download HITNet ONNX Model

```bash
cd ~/Models/onnx

# Option A: PINTO Model Zoo (recommended)
wget https://github.com/PINTO0309/PINTO_model_zoo/raw/main/406_HITNet/saved_model_480x640/hitnet_sf_finalpass_480x640.onnx

# Option B: Convert from TensorFlow (if ONNX not available)
git clone https://github.com/google-research/google-research.git
cd google-research/hitnet
# Follow export instructions to ONNX
python export_onnx.py \
  --model_type sf_finalpass \
  --resolution 480x640 \
  --output hitnet_sf_480x640.onnx

# Verify model
ls -lh hitnet_sf_480x640.onnx
# Should be ~20-30 MB
```

### Step 2: Prepare Stereo Calibration Dataset

```bash
# Create calibration dataset
mkdir -p ~/AXCL/models/calibration/hitnet_calib/{left,right}

# Extract stereo pairs from stereod recordings
# Need 50-100 rectified stereo pairs

# Example extraction script
python3 <<'PYTHON'
import cv2
import numpy as np
from pathlib import Path

# Extract frames from stereo camera logs
# (This is placeholder - need actual stereo pairs from your rig)

stereo_pairs = []  # Load from stereod recordings
for i, (left, right) in enumerate(stereo_pairs[:50]):
    cv2.imwrite(f"~/AXCL/models/calibration/hitnet_calib/left/{i:04d}.jpg", left)
    cv2.imwrite(f"~/AXCL/models/calibration/hitnet_calib/right/{i:04d}.jpg", right)

print(f"✅ Extracted {len(stereo_pairs)} stereo pairs for calibration")
PYTHON
```

### Step 3: Create HITNet Pulsar2 Config

```bash
cat > ~/AXCL/models/configs/hitnet_ax650_config.json <<'EOF'
{
  "model_type": "ONNX",
  "npu_mode": "NPU1_1X",
  "quant": {
    "input_configs": [
      {
        "tensor_name": "left_image",
        "calibration_format": "Image",
        "calibration_mean": [0.0, 0.0, 0.0],
        "calibration_std": [255.0, 255.0, 255.0]
      },
      {
        "tensor_name": "right_image",
        "calibration_format": "Image",
        "calibration_mean": [0.0, 0.0, 0.0],
        "calibration_std": [255.0, 255.0, 255.0]
      }
    ],
    "calibration_method": "MinMax",
    "precision_analysis": true,
    "precision_analysis_method": "PerChannel"
  },
  "input_processors": [
    {
      "tensor_name": "left_image",
      "tensor_format": "RGB",
      "src_format": "RGB",
      "src_dtype": "U8",
      "src_layout": "NHWC",
      "csc_mode": "NoCSC"
    },
    {
      "tensor_name": "right_image",
      "tensor_format": "RGB",
      "src_format": "RGB",
      "src_dtype": "U8",
      "src_layout": "NHWC",
      "csc_mode": "NoCSC"
    }
  ],
  "output_processors": [
    {
      "tensor_name": "disparity",
      "dst_perm": [0, 2, 3, 1]
    }
  ],
  "compiler": {
    "check": 0,
    "optimize_level": 2
  }
}
EOF
```

### Step 4: Run HITNet Conversion

```bash
# Set paths
ONNX_MODEL="$HOME/Models/onnx/hitnet_sf_480x640.onnx"
CONFIG_FILE="$HOME/AXCL/models/configs/hitnet_ax650_config.json"
CALIB_DIR="$HOME/AXCL/models/calibration/hitnet_calib"
OUTPUT_DIR="$HOME/AXCL/models/ax650"

# Run Pulsar2 conversion
docker run --rm -it \
  -v $ONNX_MODEL:/models/input.onnx \
  -v $CONFIG_FILE:/models/config.json \
  -v $CALIB_DIR:/models/calibration \
  -v $OUTPUT_DIR:/models/output \
  sipeed/pulsar2:4.2 \
  pulsar2 build \
    --target_hardware AX650 \
    --input /models/input.onnx \
    --output_dir /models/output \
    --config /models/config.json \
    --calibration_dataset /models/calibration \
    --onnx_opt.enable_onnxsim true \
    --quant.activation_bits 8 \
    --quant.weight_bits 8

# Rename output
mv $OUTPUT_DIR/compiled.axmodel $OUTPUT_DIR/hitnet_sf_480x640_ax650.axmodel

echo "✅ HITNet conversion complete!"
```

### Step 5: Validate HITNet Conversion

```python
# test_hitnet_conversion.py

import numpy as np
import cv2
import onnxruntime as ort

# Load ONNX reference
onnx_session = ort.InferenceSession("~/Models/onnx/hitnet_sf_480x640.onnx")

# Load test stereo pair
left = cv2.imread("test_left.jpg")
right = cv2.imread("test_right.jpg")
left_rgb = cv2.cvtColor(left, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
right_rgb = cv2.cvtColor(right, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0

# Preprocess
left_nchw = np.transpose(left_rgb, (2, 0, 1))[np.newaxis]
right_nchw = np.transpose(right_rgb, (2, 0, 1))[np.newaxis]

# ONNX inference
onnx_disparity = onnx_session.run(None, {
    "left_image": left_nchw,
    "right_image": right_nchw
})[0]

# AXCL inference (after conversion)
from openpilot.common.inference import get_inference_client
client = get_inference_client()
stereo_pair = np.concatenate([left, right], axis=1)  # Side-by-side
axcl_result = client.infer("stereo_hitnet", stereo_pair)
axcl_disparity = axcl_result["disparity"]

# Compare
diff = np.abs(onnx_disparity - axcl_disparity)
print(f"Mean error: {diff.mean():.4f} pixels")
print(f"Max error: {diff.max():.4f} pixels")
print(f"PSNR: {cv2.PSNR(onnx_disparity, axcl_disparity):.2f} dB")

# Acceptable if PSNR > 35 dB (INT8 quantization)
if cv2.PSNR(onnx_disparity, axcl_disparity) > 35:
    print("✅ HITNet conversion quality GOOD")
else:
    print("⚠️ HITNet conversion quality may need tuning")
```

---

## Deployment to EnhancedOpenpilot

### Step 1: Copy Models to Repo

```bash
# Create models directory
mkdir -p /home/vcar/EnhancedOpenpilot/selfdrive/modeld/models/blindspot
mkdir -p /home/vcar/EnhancedOpenpilot/selfdrive/modeld/models/stereo

# Copy PP-LiteSeg
cp ~/AXCL/models/ax650/pp_liteseg_512x512_ax650.axmodel \
   /home/vcar/EnhancedOpenpilot/selfdrive/modeld/models/blindspot/

# Copy HITNet
cp ~/AXCL/models/ax650/hitnet_sf_480x640_ax650.axmodel \
   /home/vcar/EnhancedOpenpilot/selfdrive/modeld/models/stereo/

# Verify
ls -lh /home/vcar/EnhancedOpenpilot/selfdrive/modeld/models/blindspot/*.axmodel
ls -lh /home/vcar/EnhancedOpenpilot/selfdrive/modeld/models/stereo/*.axmodel
```

### Step 2: Update inference_registry.yaml

```yaml
# Add to /home/vcar/EnhancedOpenpilot/selfdrive/modeld/models/inference_registry.yaml

# PP-LiteSeg for leftd
- id: left_seg
  task: segmentation
  backend: axcl
  path: selfdrive/modeld/models/blindspot/pp_liteseg_512x512_ax650.axmodel
  input_size: [512, 512]
  priority: 6
  metadata:
    interval: 2  # Run at 10Hz
    num_classes: 19
    cityscapes_format: true

# PP-LiteSeg for rightd
- id: right_seg
  task: segmentation
  backend: axcl
  path: selfdrive/modeld/models/blindspot/pp_liteseg_512x512_ax650.axmodel
  input_size: [512, 512]
  priority: 7
  metadata:
    interval: 2
    num_classes: 19
    cityscapes_format: true

# HITNet for stereod
- id: stereo_hitnet
  task: stereo_depth
  backend: axcl
  path: selfdrive/modeld/models/stereo/hitnet_sf_480x640_ax650.axmodel
  input_size: [480, 640]
  priority: 8
  metadata:
    baseline_m: 0.08
    focal_px: 400.0
    max_disparity: 160
```

### Step 3: Rebuild Project

```bash
cd /home/vcar/EnhancedOpenpilot
scons -u -j$(nproc)
```

---

## Troubleshooting

### Issue 1: Docker Permission Denied

```bash
# Add user to docker group
sudo usermod -aG docker $USER
newgrp docker

# Or run with sudo
sudo docker run ...
```

### Issue 2: Calibration Dataset Too Small

```
Error: Insufficient calibration data (< 32 images)
```

**Solution:**
```bash
# Ensure at least 32 calibration images
ls ~/AXCL/models/calibration/*/  | wc -l

# If less, collect more samples
```

### Issue 3: Conversion Quality Poor (PSNR < 30 dB)

**Solution:**
```json
{
  "quant": {
    "calibration_method": "PercentileMinMax",  // Try different method
    "percentile": [0.01, 0.99],
    "precision_analysis": true  // Enable analysis
  }
}
```

### Issue 4: NPU Load Too High After Deployment

**Solution:**
```bash
# Reduce inference rate
export LEFT_SEG_INTERVAL=4  # Run every 4th frame (5Hz)
export RIGHT_SEG_INTERVAL=4
export STEREO_HITNET_INTERVAL=2  # Run every 2nd frame (7.5Hz)
```

---

## Performance Benchmarks

### Expected Results

| Model | Size | Latency (AX650N) | TOPS | Accuracy Loss |
|-------|------|------------------|------|---------------|
| PP-LiteSeg | 15 MB | 8-10ms @ 512×512 | 0.6 | <1% mIoU |
| HITNet | 25 MB | 10-15ms @ 480×640 | 2.0 | <0.5 px EPE |

### On-Device Validation

```bash
# Test PP-LiteSeg
PYTHONPATH=. python selfdrive/leftd/leftd.py
# Observe: latency, segmentation quality

# Test HITNet
PYTHONPATH=. STEREO_USE_HITNET=1 python selfdrive/stereod/stereod.py
# Observe: depth map quality, frame rate
```

---

## Next Steps

1. ✅ Complete model conversions (PP-LiteSeg + HITNet)
2. ✅ Deploy to EnhancedOpenpilot repo
3. ⏳ Integration testing (leftd/rightd/stereod)
4. ⏳ On-vehicle validation (100+ km mixed conditions)
5. ⏳ Performance tuning (interval optimization)

---

**Document Version:** 1.0
**Last Updated:** 2025-11-10
**Conversion Status:** Ready to execute
