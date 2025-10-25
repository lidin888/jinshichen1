#!/bin/bash
# Master script to convert all models to RKNN format for RK3588 NPU
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=================================================="
echo "Converting All Models to RKNN (RK3588 NPU)"
echo "=================================================="
echo ""
echo "Platform: RK3588 NPU (6.0 TOPS)"
echo ""

# Check if rknn-toolkit2 is available
python3 -c "from rknn.api import RKNN" 2>/dev/null || {
    echo "❌ ERROR: rknn-toolkit2 not installed"
    echo ""
    echo "Install with:"
    echo "  pip install ~/lubancat/lubancat_ai_manual_code/dev_env/rknn_toolkit2/packages/rknn_toolkit2-*.whl"
    echo ""
    exit 1
}

echo "✅ rknn-toolkit2 found"
echo ""

# Convert all models
echo "1. Converting Supercombo (Vision + Policy)..."
python3 "${SCRIPT_DIR}/convert_supercombo.py" all

echo ""
echo "2. Converting YOLOv8n-seg..."
python3 "${SCRIPT_DIR}/convert_yolov8seg.py"

echo ""
echo "3. Converting PP-LiteSeg..."
python3 "${SCRIPT_DIR}/convert_ppliteseg.py"

echo ""
echo "4. Converting Driver Monitoring..."
python3 "${SCRIPT_DIR}/convert_dmonitoring.py"

echo ""
echo "5. Converting LPRNet..."
python3 "${SCRIPT_DIR}/convert_lprnet.py"

echo ""
echo "6. Converting Whisper..."
python3 "${SCRIPT_DIR}/convert_whisper.py"

echo ""
echo "=================================================="
echo "✅ All Models Converted to RKNN!"
echo "=================================================="
echo ""
echo "Models saved to:"
echo "  /home/vcar/nagaspilot/selfdrive/modeld/models/*.rknn"
echo ""
