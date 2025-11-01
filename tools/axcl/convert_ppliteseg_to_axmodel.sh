#!/bin/bash
# Convert PP-LiteSeg to AXModel format for AX-M1 PCIe
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ONNX_DIR="${SCRIPT_DIR}/onnx_models"
OUTPUT_DIR="${SCRIPT_DIR}/axmodel_output"

echo "=================================================="
echo "Converting PP-LiteSeg to AXModel (AX650)"
echo "=================================================="

ARCH=$(uname -m)
if [ "$ARCH" != "x86_64" ]; then
    echo "❌ ERROR: Must run on x86_64 PC with Pulsar2"
    exit 1
fi

if ! command -v pulsar2 &> /dev/null; then
    echo "❌ ERROR: pulsar2 not found"
    exit 1
fi

mkdir -p "${OUTPUT_DIR}"

PPLITE_ONNX="${ONNX_DIR}/pp_liteseg_cityscapes.onnx"
if [ ! -f "${PPLITE_ONNX}" ]; then
    echo "❌ ERROR: PP-LiteSeg ONNX not found: ${PPLITE_ONNX}"
    echo "   Run: ./download_onnx_models.sh first"
    exit 1
fi

echo ""
echo "Input:  ${PPLITE_ONNX}"
echo "Output: ${OUTPUT_DIR}/pp_liteseg_ax650.axmodel"
echo ""

pulsar2 build \
    --input "${PPLITE_ONNX}" \
    --output "${OUTPUT_DIR}/pp_liteseg_ax650.axmodel" \
    --target_hardware AX650 \
    --input_shapes "x:1x3x512x512" \
    --output_dir "${OUTPUT_DIR}/ppliteseg_build" \
    --model_type onnx

echo ""
echo "✅ PP-LiteSeg converted successfully!"
echo ""
echo "Output: ${OUTPUT_DIR}/pp_liteseg_ax650.axmodel"
ls -lh "${OUTPUT_DIR}/pp_liteseg_ax650.axmodel"
echo ""
echo "Deploy to device:"
echo "  scp ${OUTPUT_DIR}/pp_liteseg_ax650.axmodel vcar@device:/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/"
echo ""
