#!/bin/bash
# Convert driver monitoring model to AXModel format
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ONNX_DIR="${SCRIPT_DIR}/onnx_models"
OUTPUT_DIR="${SCRIPT_DIR}/axmodel_output"

echo "=================================================="
echo "Converting Driver Monitoring to AXModel (AX650)"
echo "=================================================="

if [ "$#" -eq 0 ]; then
    # Default path
    DMON_ONNX="${ONNX_DIR}/dmonitoring_model.onnx"
else
    DMON_ONNX="$1"
fi

if [ ! -f "${DMON_ONNX}" ]; then
    echo "❌ ERROR: Driver monitoring ONNX not found: ${DMON_ONNX}"
    exit 1
fi

mkdir -p "${OUTPUT_DIR}"

echo ""
echo "Input:  ${DMON_ONNX}"
echo "Output: ${OUTPUT_DIR}/dmonitoring_ax650.axmodel"
echo ""

pulsar2 build \
    --input "${DMON_ONNX}" \
    --output "${OUTPUT_DIR}/dmonitoring_ax650.axmodel" \
    --target_hardware AX650 \
    --output_dir "${OUTPUT_DIR}/dmonitoring_build" \
    --model_type onnx

echo ""
echo "✅ Driver monitoring converted successfully!"
echo ""
echo "Deploy: scp ${OUTPUT_DIR}/dmonitoring_ax650.axmodel vcar@device:/home/vcar/nagaspilot/selfdrive/driverd/models/"
echo ""
