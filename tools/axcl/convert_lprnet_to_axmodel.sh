#!/bin/bash
# Convert LPRNet to AXModel format
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ONNX_DIR="${SCRIPT_DIR}/onnx_models"
OUTPUT_DIR="${SCRIPT_DIR}/axmodel_output"

echo "=================================================="
echo "Converting LPRNet to AXModel (AX650)"
echo "=================================================="

LPRNET_ONNX="${ONNX_DIR}/lprnet.onnx"
if [ ! -f "${LPRNET_ONNX}" ]; then
    echo "❌ ERROR: LPRNet ONNX not found: ${LPRNET_ONNX}"
    exit 1
fi

mkdir -p "${OUTPUT_DIR}"

echo ""
echo "Input:  ${LPRNET_ONNX}"
echo "Output: ${OUTPUT_DIR}/lprnet_ax650.axmodel"
echo ""

pulsar2 build \
    --input "${LPRNET_ONNX}" \
    --output "${OUTPUT_DIR}/lprnet_ax650.axmodel" \
    --target_hardware AX650 \
    --output_dir "${OUTPUT_DIR}/lprnet_build" \
    --model_type onnx

echo ""
echo "✅ LPRNet converted successfully!"
echo ""
echo "Deploy: scp ${OUTPUT_DIR}/lprnet_ax650.axmodel vcar@device:/home/vcar/nagaspilot/selfdrive/lprd/models/"
echo ""
