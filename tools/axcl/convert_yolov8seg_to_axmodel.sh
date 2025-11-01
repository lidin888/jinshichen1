#!/bin/bash
# Convert YOLOv8n-seg to AXModel format for AX-M1 PCIe
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ONNX_DIR="${SCRIPT_DIR}/onnx_models"
OUTPUT_DIR="${SCRIPT_DIR}/axmodel_output"

echo "=================================================="
echo "Converting YOLOv8n-seg to AXModel (AX650)"
echo "=================================================="

# Check architecture
ARCH=$(uname -m)
if [ "$ARCH" != "x86_64" ]; then
    echo "❌ ERROR: Must run on x86_64 PC with Pulsar2"
    exit 1
fi

if ! command -v pulsar2 &> /dev/null; then
    echo "❌ ERROR: pulsar2 not found. Install from https://pulsar2-docs.readthedocs.io/"
    exit 1
fi

mkdir -p "${OUTPUT_DIR}"

YOLO_ONNX="${ONNX_DIR}/yolov8n-seg.onnx"
if [ ! -f "${YOLO_ONNX}" ]; then
    echo "❌ ERROR: YOLOv8n-seg ONNX not found: ${YOLO_ONNX}"
    echo "   Run: ./download_onnx_models.sh first"
    exit 1
fi

echo ""
echo "Input:  ${YOLO_ONNX}"
echo "Output: ${OUTPUT_DIR}/yolov8n_seg_ax650.axmodel"
echo ""

pulsar2 build \
    --input "${YOLO_ONNX}" \
    --output "${OUTPUT_DIR}/yolov8n_seg_ax650.axmodel" \
    --target_hardware AX650 \
    --input_shapes "images:1x3x640x640" \
    --output_dir "${OUTPUT_DIR}/yolov8_seg_build" \
    --model_type onnx

echo ""
echo "✅ YOLOv8n-seg converted successfully!"
echo ""
echo "Output: ${OUTPUT_DIR}/yolov8n_seg_ax650.axmodel"
ls -lh "${OUTPUT_DIR}/yolov8n_seg_ax650.axmodel"
echo ""
echo "Deploy to device:"
echo "  scp ${OUTPUT_DIR}/yolov8n_seg_ax650.axmodel vcar@device:/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/"
echo ""
