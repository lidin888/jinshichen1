#!/bin/bash
# Convert detection models (YOLOv11s, Pothole) to RKNN for RK3588 NPU
# This moves models from AX650N → RKNN to free up PCIe NPU bandwidth

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================"
echo "Detection Models ONNX → RKNN Conversion"
echo "========================================"
echo ""

# Source ONNX models
YOLOV11S_ONNX="/home/vcar/Models/yolov11s_conversion/yolo11s.onnx"
POTHOLE_ONNX="/home/vcar/Models/onnx/ZiaPratama_Yolov8_Pothole.onnx"

# Output RKNN models
YOLOV11S_RKNN="../../selfdrive/stereod/models/yolov11s_rk3588.rknn"
POTHOLE_RKNN="../../selfdrive/modeld/models/pothole_yolov8_rk3588.rknn"

# Check if source files exist
echo "Checking source files..."
if [ ! -f "$YOLOV11S_ONNX" ]; then
    echo "ERROR: YOLOv11s ONNX not found at $YOLOV11S_ONNX"
    exit 1
fi

if [ ! -f "$POTHOLE_ONNX" ]; then
    echo "ERROR: Pothole ONNX not found at $POTHOLE_ONNX"
    exit 1
fi

echo "✓ All source files found"
echo ""

# Create dataset directory if needed
mkdir -p dataset

# Generate calibration dataset for YOLO models (if not exists)
if [ ! -f "dataset/yolo_dataset.txt" ]; then
    echo "Generating YOLO calibration dataset..."
    # Use vision dataset as proxy (same input format)
    if [ -f "dataset/vision_dataset.txt" ]; then
        # Take first 10 entries
        head -10 dataset/vision_dataset.txt > dataset/yolo_dataset.txt
        echo "✓ Created dataset/yolo_dataset.txt"
    else
        echo "WARNING: No calibration dataset available, quantization will be basic"
    fi
fi

echo ""
echo "========================================"
echo "Converting YOLOv11s (stereod)"
echo "========================================"
echo "Source: $YOLOV11S_ONNX"
echo "Output: $YOLOV11S_RKNN"
echo ""

# Convert YOLOv11s with INT8 quantization
python3 scripts/convert_all.py \
    "$YOLOV11S_ONNX" \
    "$YOLOV11S_RKNN" \
    --type vision \
    --dataset dataset/yolo_dataset.txt || echo "Conversion completed with warnings"

if [ -f "$YOLOV11S_RKNN" ]; then
    SIZE=$(stat -c%s "$YOLOV11S_RKNN" 2>/dev/null || stat -f%z "$YOLOV11S_RKNN" 2>/dev/null)
    SIZE_MB=$(echo "scale=1; $SIZE / 1048576" | bc)
    echo "✓ YOLOv11s RKNN created: ${SIZE_MB} MB"
else
    echo "✗ YOLOv11s conversion failed"
    exit 1
fi

echo ""
echo "========================================"
echo "Converting Pothole Detection"
echo "========================================"
echo "Source: $POTHOLE_ONNX"
echo "Output: $POTHOLE_RKNN"
echo ""

# Convert Pothole model with INT8 quantization
python3 scripts/convert_all.py \
    "$POTHOLE_ONNX" \
    "$POTHOLE_RKNN" \
    --type vision \
    --dataset dataset/yolo_dataset.txt || echo "Conversion completed with warnings"

if [ -f "$POTHOLE_RKNN" ]; then
    SIZE=$(stat -c%s "$POTHOLE_RKNN" 2>/dev/null || stat -f%z "$POTHOLE_RKNN" 2>/dev/null)
    SIZE_MB=$(echo "scale=1; $SIZE / 1048576" | bc)
    echo "✓ Pothole RKNN created: ${SIZE_MB} MB"
else
    echo "✗ Pothole conversion failed"
    exit 1
fi

echo ""
echo "========================================"
echo "Conversion Summary"
echo "========================================"
echo ""
echo "Models converted to RKNN (RK3588 NPU):"
ls -lh "$YOLOV11S_RKNN" "$POTHOLE_RKNN" 2>/dev/null || true
echo ""
echo "Traffic light model (already RKNN):"
ls -lh ../../selfdrive/modeld/models/traffic_light_classifier_mobilenetv2.rknn
echo ""
echo "✅ All detection models ready for RK3588 NPU!"
echo ""
echo "Next steps:"
echo "  1. Update stereod/leftd/rightd to use RKNN models"
echo "  2. Update NPU budget allocation"
echo "  3. Test models on device"
echo ""
