#!/bin/bash
# Master script to convert all models to AXModel format
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=================================================="
echo "Converting All Models to AXModel (AX-M1 PCIe)"
echo "=================================================="
echo ""
echo "⚠️  Running on x86_64 PC with Pulsar2 installed"
echo ""

# Check prerequisites
ARCH=$(uname -m)
if [ "$ARCH" != "x86_64" ]; then
    echo "❌ ERROR: Must run on x86_64 PC"
    exit 1
fi

if ! command -v pulsar2 &> /dev/null; then
    echo "❌ ERROR: Pulsar2 not installed"
    echo "   Install: https://pulsar2-docs.readthedocs.io/"
    exit 1
fi

# Run all conversions
echo "1. Converting Supercombo (Vision + Policy)..."
bash "${SCRIPT_DIR}/convert_supercombo_to_axmodel.sh"

echo ""
echo "2. Converting YOLOv8n-seg..."
bash "${SCRIPT_DIR}/convert_yolov8_to_axmodel.sh"

echo ""
echo "3. Converting PP-LiteSeg..."
bash "${SCRIPT_DIR}/convert_ppliteseg_to_axmodel.sh"

echo ""
echo "4. Converting Driver Monitoring..."
bash "${SCRIPT_DIR}/convert_dmonitoring_to_axmodel.sh"

echo ""
echo "5. Converting LPRNet..."
bash "${SCRIPT_DIR}/convert_lprnet_to_axmodel.sh"

echo ""
echo "6. Converting Whisper..."
bash "${SCRIPT_DIR}/convert_whisper_to_axmodel.sh"

echo ""
echo "=================================================="
echo "✅ All Models Converted to AXModel!"
echo "=================================================="
echo ""
echo "Summary:"
ls -lh "${SCRIPT_DIR}/axmodel_output/"*.axmodel
echo ""
echo "Deploy all to device:"
echo "  scp ${SCRIPT_DIR}/axmodel_output/*.axmodel vcar@device:/home/vcar/nagaspilot/selfdrive/modeld/models/"
echo ""
