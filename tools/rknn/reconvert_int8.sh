#!/bin/bash
# Reconvert driving models with proper INT8 quantization
#
# This script reconverts driving_vision and driving_policy models
# with INT8 quantization to reduce TOPS consumption from 4.5 to ~2.3

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================"
echo "INT8 Model Reconversion Script"
echo "========================================"
echo ""
echo "This will:"
echo "  1. Convert driving_vision.onnx with INT8 quantization"
echo "  2. Convert driving_policy.onnx with INT8 quantization"
echo "  3. Expected size reduction: 43.8 MB → ~12-15 MB"
echo "  4. Expected TOPS reduction: 4.5 → ~2.3 TOPS"
echo ""
echo "Current models will be backed up to *.rknn.fp16_backup"
echo ""

# Check if FP32 ONNX files exist (required for proper INT8 quantization)
if [ ! -f "examples/driving_vision_fp32.onnx" ]; then
    echo "ERROR: examples/driving_vision_fp32.onnx not found!"
    echo "Run: python3 scripts/convert_fp16_to_fp32.py examples/driving_vision.onnx examples/driving_vision_fp32.onnx"
    exit 1
fi

if [ ! -f "examples/driving_policy_fp32.onnx" ]; then
    echo "ERROR: examples/driving_policy_fp32.onnx not found!"
    echo "Run: python3 scripts/convert_fp16_to_fp32.py examples/driving_policy.onnx examples/driving_policy_fp32.onnx"
    exit 1
fi

# Check if datasets exist
if [ ! -f "dataset/vision_dataset.txt" ]; then
    echo "ERROR: dataset/vision_dataset.txt not found!"
    exit 1
fi

if [ ! -f "dataset/policy_dataset.txt" ]; then
    echo "ERROR: dataset/policy_dataset.txt not found!"
    exit 1
fi

# Backup current models
echo "Backing up current models..."
if [ -f "../../selfdrive/modeld/models/driving_vision.rknn" ]; then
    cp ../../selfdrive/modeld/models/driving_vision.rknn ../../selfdrive/modeld/models/driving_vision.rknn.fp16_backup
    echo "  ✓ Backed up driving_vision.rknn"
fi

if [ -f "../../selfdrive/modeld/models/driving_policy.rknn" ]; then
    cp ../../selfdrive/modeld/models/driving_policy.rknn ../../selfdrive/modeld/models/driving_policy.rknn.fp16_backup
    echo "  ✓ Backed up driving_policy.rknn"
fi

echo ""
echo "========================================"
echo "Converting Vision Model with INT8"
echo "========================================"
echo "Using FP32 ONNX for proper INT8 quantization..."
python3 scripts/convert_all.py \
    examples/driving_vision_fp32.onnx \
    ../../selfdrive/modeld/models/driving_vision.rknn \
    --type vision \
    --dataset dataset/vision_dataset.txt

echo ""
echo "========================================"
echo "Converting Policy Model with INT8"
echo "========================================"
echo "Using FP32 ONNX for proper INT8 quantization..."
python3 scripts/convert_all.py \
    examples/driving_policy_fp32.onnx \
    ../../selfdrive/modeld/models/driving_policy.rknn \
    --type policy \
    --dataset dataset/policy_dataset.txt

echo ""
echo "========================================"
echo "Conversion Complete!"
echo "========================================"
echo ""

# Check sizes
VISION_SIZE=$(stat -c%s "../../selfdrive/modeld/models/driving_vision.rknn" 2>/dev/null || stat -f%z "../../selfdrive/modeld/models/driving_vision.rknn" 2>/dev/null)
POLICY_SIZE=$(stat -c%s "../../selfdrive/modeld/models/driving_policy.rknn" 2>/dev/null || stat -f%z "../../selfdrive/modeld/models/driving_policy.rknn" 2>/dev/null)

VISION_MB=$(echo "scale=1; $VISION_SIZE / 1048576" | bc)
POLICY_MB=$(echo "scale=1; $POLICY_SIZE / 1048576" | bc)
TOTAL_MB=$(echo "scale=1; ($VISION_SIZE + $POLICY_SIZE) / 1048576" | bc)

echo "New model sizes:"
echo "  driving_vision.rknn: ${VISION_MB} MB"
echo "  driving_policy.rknn: ${POLICY_MB} MB"
echo "  Total: ${TOTAL_MB} MB"
echo ""

# Validate size reduction
if (( $(echo "$TOTAL_MB < 20" | bc -l) )); then
    echo "✅ SUCCESS! Model size indicates INT8 quantization"
    echo ""
    echo "Expected improvements:"
    echo "  • TOPS consumption: 4.5 → ~2.3 TOPS (50% reduction)"
    echo "  • NPU headroom: 1.5 → 3.7 TOPS (147% increase)"
    echo "  • Model size: 43.8 MB → ${TOTAL_MB} MB ($(echo "scale=0; 100 * (43.8 - $TOTAL_MB) / 43.8" | bc)% reduction)"
    echo ""
    echo "Next steps:"
    echo "  1. Test models with: tools/replay/test_models.sh"
    echo "  2. Validate accuracy on route replays"
    echo "  3. Deploy to device and monitor TOPS consumption"
else
    echo "⚠️  WARNING! Model size is still large (${TOTAL_MB} MB)"
    echo ""
    echo "Expected INT8 size: 12-15 MB"
    echo "Actual size: ${TOTAL_MB} MB"
    echo ""
    echo "Possible issues:"
    echo "  • Quantization may have failed"
    echo "  • Dataset files may be incorrect"
    echo "  • RKNN Toolkit may not support INT8 for this model"
    echo ""
    echo "Check conversion logs above for errors."
    echo ""
    echo "To restore original models:"
    echo "  cp ../../selfdrive/modeld/models/driving_*.rknn.fp16_backup ../../selfdrive/modeld/models/"
fi

echo ""
echo "Backup files:"
echo "  ../../selfdrive/modeld/models/driving_vision.rknn.fp16_backup"
echo "  ../../selfdrive/modeld/models/driving_policy.rknn.fp16_backup"
echo ""
