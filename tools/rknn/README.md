# RKNN Converter Toolkit

Complete toolkit for converting ONNX models to RKNN format for RK3588 NPU acceleration.

## Table of Contents
- [Quick Start](#quick-start)
- [Installation](#installation)
- [Usage](#usage)
- [Pipeline Steps](#pipeline-steps)
- [Troubleshooting](#troubleshooting)
- [Examples](#examples)

---

## Quick Start

### On a Fresh System

```bash
# 1. Clone or copy this toolkit
cd ~/EnhancedOpenPilot/tools/rknn_converter

# 2. Run setup (installs all dependencies)
bash setup.sh

# 3. Convert your model
python3 scripts/convert_all.py \
    /path/to/model.onnx \
    output.rknn \
    --type vision \
    --dataset dataset/vision_dataset.txt
```

### On an Already Configured System

```bash
# Just run the conversion
python3 scripts/convert_all.py model.onnx output.rknn --type vision
```

---

## Installation

### Prerequisites
- Ubuntu 20.04+ (or compatible Linux)
- Python 3.8 or higher
- At least 8GB RAM
- 10GB free disk space

### Automated Setup

```bash
cd ~/EnhancedOpenPilot/tools/rknn_converter
bash setup.sh
```

This will install:
- System dependencies (build tools, OpenCV)
- Python packages (ONNX, RKNN toolkit, etc.)
- Make scripts executable

### Manual Setup

If the automated setup fails:

```bash
# Install system packages
sudo apt-get update
sudo apt-get install -y python3-pip python3-dev libopencv-dev build-essential

# Install Python packages
pip3 install -r requirements.txt
```

### Verify Installation

```bash
python3 -c "from rknn.api import RKNN; print('RKNN Toolkit installed successfully')"
python3 -c "import onnx; print('ONNX version:', onnx.__version__)"
```

---

## Usage

### Option 1: All-in-One Script (Recommended)

Runs the complete pipeline automatically:

```bash
python3 scripts/convert_all.py <input.onnx> <output.rknn> [options]

Options:
  --type {vision,policy}     Model type (default: vision)
  --dataset DATASET          Dataset file for quantization (optional)

Examples:
  # Vision model with quantization
  python3 scripts/convert_all.py driving_vision.onnx vision.rknn \
      --type vision \
      --dataset dataset/vision_dataset.txt

  # Policy model with quantization
  python3 scripts/convert_all.py driving_policy.onnx policy.rknn \
      --type policy \
      --dataset dataset/policy_dataset.txt

  # Without quantization (faster, larger model)
  python3 scripts/convert_all.py model.onnx output.rknn --type vision
```

### Option 2: Step-by-Step Scripts

For more control, run each step individually:

```bash
# Step 1: Simplify ONNX (removes redundant ops)
python3 scripts/1_simplify_onnx.py model.onnx model_simplified.onnx

# Step 2: Downgrade opset (17 -> 14)
python3 scripts/2_downgrade_opset.py model_simplified.onnx model_opset14.onnx

# Step 3: Fix vision inputs (UINT8 -> FLOAT32) - only for vision models
python3 scripts/3_fix_vision_inputs.py model_opset14.onnx model_fp32.onnx

# Step 4: Convert to RKNN
python3 scripts/4_convert_to_rknn.py model_fp32.onnx output.rknn dataset.txt
```

---

## Pipeline Steps

### Step 1: ONNX Simplification
- Removes redundant operations
- Reduces model size by 10-20%
- Improves conversion success rate

**When to skip:** If model is already optimized

### Step 2: Opset Downgrade
- Converts opset 17 → 14
- Required for RKNN toolkit 2.3.2 compatibility

**When to skip:** If model is already opset ≤14

### Step 3: Fix Vision Inputs
- Converts UINT8 image inputs → FLOAT32
- Removes Cast nodes
- Required for vision models with UINT8 inputs

**When to skip:** For policy models or models with FLOAT inputs

### Step 4: RKNN Conversion
- Converts ONNX to RKNN format
- Quantizes to INT8 (if dataset provided)
- Optimizes for RK3588 NPU

**Options:**
- With quantization: Smaller, faster, needs dataset
- Without quantization: Larger, may be slower, no dataset needed

---

## Dataset Structure

### Vision Model Dataset
Contains calibration images for quantization:
```
dataset/
├── input_imgs_1.npy      # Shape: (1, 12, 128, 256)
├── big_input_imgs_1.npy  # Shape: (1, 12, 128, 256)
├── input_imgs_2.npy
├── ...
└── vision_dataset.txt    # Lists all .npy files
```

### Policy Model Dataset
Contains calibration data for policy network:
```
dataset/
├── desire_1.npy              # Shape: (1, 100, 8)
├── traffic_convention_1.npy  # Shape: (1, 2)
├── features_buffer_1.npy     # Shape: (1, 99, 512)
├── ...
└── policy_dataset.txt        # Lists all .npy files
```

### Using Custom Dataset

1. Generate .npy files with representative data
2. Create a .txt file listing the paths:
```
./dataset/input1.npy ./dataset/input2.npy
./dataset/input1_batch2.npy ./dataset/input2_batch2.npy
...
```
3. Pass the .txt file to conversion script

---

## Troubleshooting

### Error: "Unsupport onnx opset X, need <= 14"
**Solution:** Run opset downgrade:
```bash
python3 scripts/2_downgrade_opset.py model.onnx model_opset14.onnx
```

### Error: "Not Support Dtype: 2" (UINT8)
**Solution:** Fix vision inputs:
```bash
python3 scripts/3_fix_vision_inputs.py model.onnx model_fp32.onnx
```

### Error: "Input num mismatch"
**Solution:** Check your dataset file matches model inputs:
```bash
# Check model inputs
python3 -c "import onnx; m=onnx.load('model.onnx'); print([i.name for i in m.graph.input])"

# Update dataset.txt to match
```

### Error: "RKNN Toolkit not found"
**Solution:** Install RKNN toolkit:
```bash
pip3 install rknn-toolkit2==2.3.2
```

### Conversion takes too long (>30 min)
**Possible causes:**
- Large model size (simplify first)
- Low RAM (close other programs)
- Complex model architecture

**Solutions:**
```bash
# Try without quantization (faster)
python3 scripts/4_convert_to_rknn.py model.onnx output.rknn --no-quantize

# Reduce dataset size (edit dataset.txt, use fewer files)
```

### Model accuracy is low after conversion
**Solutions:**
- Use more calibration samples in dataset
- Try different quantization algorithm (modify script)
- Compare outputs on sample data

---

## Examples

### Example 1: OpenPilot Vision Model

```bash
cd ~/EnhancedOpenPilot/tools/rknn_converter

# Full pipeline with quantization
python3 scripts/convert_all.py \
    ~/openpilot/selfdrive/modeld/models/driving_vision.onnx \
    driving_vision.rknn \
    --type vision \
    --dataset dataset/vision_dataset.txt

# Output: driving_vision.rknn (~36 MB)
```

### Example 2: OpenPilot Policy Model

```bash
python3 scripts/convert_all.py \
    ~/openpilot/selfdrive/modeld/models/driving_policy.onnx \
    driving_policy.rknn \
    --type policy \
    --dataset dataset/policy_dataset.txt

# Output: driving_policy.rknn (~8 MB)
```

### Example 3: Custom Model Without Quantization

```bash
# Faster conversion, no dataset needed
python3 scripts/convert_all.py \
    my_model.onnx \
    my_model.rknn \
    --type vision

# Output: my_model.rknn (larger, but faster conversion)
```

### Example 4: Manual Step-by-Step

```bash
# 1. Simplify
python3 scripts/1_simplify_onnx.py model.onnx model_simp.onnx

# 2. Downgrade opset
python3 scripts/2_downgrade_opset.py model_simp.onnx model_op14.onnx

# 3. Fix inputs (vision only)
python3 scripts/3_fix_vision_inputs.py model_op14.onnx model_fp32.onnx

# 4. Convert
python3 scripts/4_convert_to_rknn.py model_fp32.onnx final.rknn dataset.txt
```

---

## Model Compatibility

### Supported Models
- ✓ OpenPilot driving_vision (44MB → 36MB)
- ✓ OpenPilot driving_policy (14MB → 8MB)
- ✓ ONNX opset 9-17 (auto-downgraded to 14)
- ✓ Vision models (CNN, ResNet, EfficientNet)
- ✓ Transformer models (with limitations)

### Known Limitations
- Some dynamic shapes may not be supported
- Custom operators need special handling
- Very large models (>500MB) may fail

### Testing Your Model

```bash
# Check model info
python3 -c "
import onnx
model = onnx.load('your_model.onnx')
print('Opset:', model.opset_import[0].version)
print('Inputs:', [(i.name, i.type.tensor_type.elem_type) for i in model.graph.input])
print('Outputs:', [(o.name, o.type.tensor_type.elem_type) for i in model.graph.output])
"
```

---

## Performance Benchmarks

### Conversion Time
- Small models (<50MB): 5-10 minutes
- Medium models (50-200MB): 10-20 minutes
- Large models (>200MB): 20-30+ minutes

### Size Reduction
- Vision models: ~20% reduction (with quantization)
- Policy models: ~40% reduction (with quantization)
- Without quantization: ~10% reduction

### Inference Speed (on RK3588)
- INT8 quantized: ~2-3x faster than FP32
- NPU vs CPU: ~5-10x faster

---

## Advanced Usage

### Custom Quantization

Edit `4_convert_to_rknn.py` and modify:
```python
rknn.config(
    target_platform='rk3588',
    optimization_level=3,
    quantized_algorithm='normal'  # or 'kl_divergence', 'mmse'
)
```

### Hybrid Quantization

Some layers in FP16, others in INT8:
```python
rknn.hybrid_quantization_step1(dataset='dataset.txt')
rknn.hybrid_quantization_step2(model_input='model.onnx')
```

### Multiple Platforms

Change target platform in config:
```python
rknn.config(target_platform='rk3568')  # or 'rk3588', 'rk1808'
```

---

## File Structure

```
rknn_converter/
├── README.md              # This file
├── requirements.txt       # Python dependencies
├── setup.sh              # Automated setup script
├── scripts/              # Conversion scripts
│   ├── 1_simplify_onnx.py
│   ├── 2_downgrade_opset.py
│   ├── 3_fix_vision_inputs.py
│   ├── 4_convert_to_rknn.py
│   └── convert_all.py    # All-in-one script
├── dataset/              # Calibration data
│   ├── vision_dataset.txt
│   ├── policy_dataset.txt
│   ├── input_imgs_*.npy
│   ├── desire_*.npy
│   └── ...
├── docs/                 # Additional documentation
└── examples/             # Example models/configs
```

---

## Support

### Get Help

1. Check [Troubleshooting](#troubleshooting) section
2. Review error logs in conversion output
3. Check RKNN toolkit documentation
4. Open an issue with:
   - Model details (size, opset, inputs)
   - Full error message
   - Python/package versions

### Useful Commands

```bash
# Check toolkit version
python3 -c "from rknn.api import RKNN; print(RKNN().version)"

# Validate ONNX model
python3 -c "import onnx; onnx.checker.check_model(onnx.load('model.onnx'))"

# View model graph
pip3 install netron
netron model.onnx
```

---

## References

- [RKNN Toolkit Documentation](https://github.com/rockchip-linux/rknn-toolkit2)
- [ONNX Documentation](https://onnx.ai/)
- [RK3588 NPU Specs](https://www.rock-chips.com/a/en/products/RK35_Series/2022/0926/1660.html)

---

**Version:** 1.0
**Last Updated:** November 2025
**Tested On:** Ubuntu 22.04, Python 3.10, RKNN Toolkit 2.3.2
