#!/bin/bash
# Convert openpilot supercombo (vision + policy) to AXModel format for AX-M1 PCIe
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ONNX_DIR="${SCRIPT_DIR}/onnx_models"
OUTPUT_DIR="${SCRIPT_DIR}/axmodel_output"

echo "=================================================="
echo "Converting Supercombo Models to AXModel (AX650)"
echo "=================================================="
echo ""
echo "⚠️  IMPORTANT: This script must run on x86_64 PC with Pulsar2 installed!"
echo "    Install: https://pulsar2-docs.readthedocs.io/"
echo ""

# Check if running on x86_64
ARCH=$(uname -m)
if [ "$ARCH" != "x86_64" ]; then
    echo "❌ ERROR: This script must run on x86_64 PC, not ${ARCH}"
    echo "   Please run on your conversion PC with Pulsar2 installed"
    exit 1
fi

# Check if Pulsar2 is installed
if ! command -v pulsar2 &> /dev/null; then
    echo "❌ ERROR: pulsar2 command not found"
    echo "   Install Pulsar2 from: https://pulsar2-docs.readthedocs.io/"
    exit 1
fi

mkdir -p "${OUTPUT_DIR}"

# Check ONNX models exist
VISION_ONNX="${ONNX_DIR}/driving_vision.onnx"
POLICY_ONNX="${ONNX_DIR}/driving_policy.onnx"

if [ ! -f "${VISION_ONNX}" ]; then
    echo "❌ ERROR: Vision ONNX not found: ${VISION_ONNX}"
    echo "   Run: ./download_onnx_models.sh first"
    exit 1
fi

if [ ! -f "${POLICY_ONNX}" ]; then
    echo "❌ ERROR: Policy ONNX not found: ${POLICY_ONNX}"
    echo "   Run: ./download_onnx_models.sh first"
    exit 1
fi

echo "=================================================="
echo "1. Converting Vision Model to AXModel"
echo "=================================================="
echo ""
echo "Input:  ${VISION_ONNX}"
echo "Output: ${OUTPUT_DIR}/driving_vision_ax650.axmodel"
echo ""

pulsar2 build \
    --input "${VISION_ONNX}" \
    --output "${OUTPUT_DIR}/driving_vision_ax650.axmodel" \
    --target_hardware AX650 \
    --input_shapes "img:1x12x128x256,big_img:1x12x128x256" \
    --output_dir "${OUTPUT_DIR}/vision_build" \
    --model_type onnx

echo ""
echo "✅ Vision model converted successfully!"
echo ""

echo "=================================================="
echo "2. Converting Policy Model to AXModel"
echo "=================================================="
echo ""
echo "Input:  ${POLICY_ONNX}"
echo "Output: ${OUTPUT_DIR}/driving_policy_ax650.axmodel"
echo ""

pulsar2 build \
    --input "${POLICY_ONNX}" \
    --output "${OUTPUT_DIR}/driving_policy_ax650.axmodel" \
    --target_hardware AX650 \
    --input_shapes "desire:1x25x8,traffic_convention:1x2,lateral_control_params:1x2,prev_desired_curv:1x25x1,features_buffer:1x25x512" \
    --output_dir "${OUTPUT_DIR}/policy_build" \
    --model_type onnx

echo ""
echo "✅ Policy model converted successfully!"
echo ""

echo "=================================================="
echo "✅ All Supercombo Models Converted!"
echo "=================================================="
echo ""
echo "Output files:"
ls -lh "${OUTPUT_DIR}"/*.axmodel
echo ""
echo "Next steps:"
echo "1. Transfer to device:"
echo "   scp ${OUTPUT_DIR}/*.axmodel vcar@device:/home/vcar/nagaspilot/selfdrive/modeld/models/"
echo ""
echo "2. Test with supercombo_axcl.py wrapper"
echo ""
