#!/bin/bash
# Download ONNX models from RKNN Model Zoo for AXCL conversion
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ONNX_DIR="${SCRIPT_DIR}/onnx_models"
mkdir -p "${ONNX_DIR}"

echo "=================================================="
echo "Downloading ONNX models from RKNN Model Zoo"
echo "=================================================="

# YOLOv8n-seg
echo ""
echo "1. Downloading YOLOv8n-seg.onnx..."
cd "${ONNX_DIR}"
wget -O yolov8n-seg.onnx \
  https://ftrg.zbox.filez.com/v2/delivery/data/95f00b0fc900458ba134f8b180b3f7a1/examples/yolov8_seg/yolov8n-seg.onnx

# PP-LiteSeg
echo ""
echo "2. Downloading PP-LiteSeg (Cityscapes).onnx..."
wget -O pp_liteseg_cityscapes.onnx \
  https://ftzr.zbox.filez.com/v2/delivery/data/95f00b0fc900458ba134f8b180b3f7a1/examples/ppseg/pp_liteseg_cityscapes.onnx

echo ""
echo "=================================================="
echo "✅ Downloads complete!"
echo "=================================================="
echo ""
echo "ONNX models saved to: ${ONNX_DIR}/"
ls -lh "${ONNX_DIR}"
echo ""
echo "Next steps:"
echo "1. Transfer these ONNX files to x86_64 PC"
echo "2. Convert to AXModel using Pulsar2 (see convert_to_axmodel.sh)"
echo "3. Transfer .axmodel files back to device"
echo ""
