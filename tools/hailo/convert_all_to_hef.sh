#!/bin/bash
# Master script to convert ALL models to Hailo HEF format
# Converts supercombo, yolov8seg, ppliteseg, dmonitoring, lprnet, whisper
# Requires: Hailo Dataflow Compiler (licensed package)
# Usage: ./convert_all_to_hef.sh [hardware]

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HW_ARCH="${1:-HAILO10H}"

echo "=========================================="
echo "Hailo HEF Model Conversion Suite"
echo "=========================================="
echo "Target hardware: $HW_ARCH"
echo ""

# Check for Hailo Dataflow Compiler
if ! command -v hailomz &> /dev/null; then
    echo "ERROR: Hailo Dataflow Compiler not found."
    echo ""
    echo "To install:"
    echo "  1. Visit https://hailo.ai/company-overview/contact-us/"
    echo "  2. Download Hailo Dataflow Compiler"
    echo "  3. Follow installation instructions"
    echo "  4. Verify with: hailomz --version"
    exit 1
fi

echo "✓ Hailo Dataflow Compiler found: $(hailomz --version)"
echo ""

# Track results
FAILED=()
SUCCEEDED=()

# Convert each model
echo "Converting models..."
echo ""

# Supercombo (vision + policy)
echo "1/6 Converting supercombo..."
if bash "$SCRIPT_DIR/convert_supercombo_to_hef.sh" all "$HW_ARCH"; then
    SUCCEEDED+=("supercombo")
else
    FAILED+=("supercombo")
fi
echo ""

# YOLOv8n-seg
echo "2/6 Converting YOLOv8n-seg..."
if bash "$SCRIPT_DIR/convert_yolov8seg_to_hef.sh" "$HW_ARCH"; then
    SUCCEEDED+=("yolov8seg")
else
    FAILED+=("yolov8seg")
fi
echo ""

# PP-LiteSeg
echo "3/6 Converting PP-LiteSeg..."
if bash "$SCRIPT_DIR/convert_ppliteseg_to_hef.sh" "$HW_ARCH"; then
    SUCCEEDED+=("ppliteseg")
else
    FAILED+=("ppliteseg")
fi
echo ""

# Driver monitoring
echo "4/6 Converting driver monitoring..."
if bash "$SCRIPT_DIR/convert_dmonitoring_to_hef.sh" "$HW_ARCH"; then
    SUCCEEDED+=("dmonitoring")
else
    FAILED+=("dmonitoring")
fi
echo ""

# LPRNet
echo "5/6 Converting LPRNet..."
if bash "$SCRIPT_DIR/convert_lprnet_to_hef.sh" "$HW_ARCH"; then
    SUCCEEDED+=("lprnet")
else
    FAILED+=("lprnet")
fi
echo ""

# Whisper
echo "6/6 Converting Whisper..."
if bash "$SCRIPT_DIR/convert_whisper_to_hef.sh" all "$HW_ARCH"; then
    SUCCEEDED+=("whisper")
else
    FAILED+=("whisper")
fi
echo ""

# Summary
echo "=========================================="
echo "Conversion Summary"
echo "=========================================="
echo ""
echo "Succeeded (${#SUCCEEDED[@]}):"
for model in "${SUCCEEDED[@]}"; do
    echo "  ✓ $model"
done
echo ""

if [ ${#FAILED[@]} -gt 0 ]; then
    echo "Failed (${#FAILED[@]}):"
    for model in "${FAILED[@]}"; do
        echo "  ✗ $model"
    done
    echo ""
    exit 1
else
    echo "All models converted successfully!"
fi

echo ""
echo "Output locations:"
echo "  Vision/Policy: selfdrive/modeld/models/*_${HW_ARCH,,}.hef"
echo "  YOLOv8n-seg:   selfdrive/stereod/models/yolov8n_seg_${HW_ARCH,,}.hef"
echo "  PP-LiteSeg:    selfdrive/stereod/models/pp_liteseg_${HW_ARCH,,}.hef"
echo "  Driver Mon:    selfdrive/driverd/models/dmonitoring_${HW_ARCH,,}.hef"
echo "  LPRNet:        selfdrive/lprd/models/lprnet_${HW_ARCH,,}.hef"
echo "  Whisper:       selfdrive/modeld/models/whisper_*_${HW_ARCH,,}.hef"
echo ""
echo "Deployment:"
echo "  1. Copy all HEF files to Hailo device"
echo "  2. Update modeld/stereod/driverd/lprd configs to use Hailo runtime"
echo "  3. Verify: python -c \"import hailo; print(hailo.Device.list_available_devices())\""
