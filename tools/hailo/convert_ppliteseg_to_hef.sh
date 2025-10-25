#!/bin/bash
# Convert PP-LiteSeg model to Hailo HEF format
# Requires: Hailo Dataflow Compiler (licensed package)
# Usage: ./convert_ppliteseg_to_hef.sh [hardware]

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"
HAILO_MODELS_DIR="$PROJECT_ROOT/selfdrive/stereod/models"
ONNX_MODELS_DIR="$SCRIPT_DIR/onnx_models"

# Check for Hailo Dataflow Compiler
if ! command -v hailomz &> /dev/null; then
    echo "ERROR: Hailo Dataflow Compiler not found."
    echo "Install instructions:"
    echo "  1. Visit https://hailo.ai/company-overview/contact-us/ to get the SDK"
    echo "  2. Install hailo-dataflow-compiler package in virtualenv"
    echo "  3. Run: hailomz --version to verify installation"
    exit 1
fi

# Hardware target (default: HAILO10H)
HW_ARCH="${1:-HAILO10H}"

# Validate hardware
case "$HW_ARCH" in
    HAILO8 | HAILO8L | HAILO8R | HAILO10H | HAILO15H)
        ;;
    *)
        echo "ERROR: Unsupported hardware: $HW_ARCH"
        echo "Supported: HAILO8, HAILO8L, HAILO8R, HAILO10H, HAILO15H"
        exit 1
        ;;
esac

echo "Target hardware: $HW_ARCH"

# Download ONNX model if needed
if [ ! -f "$ONNX_MODELS_DIR/pp_liteseg_cityscapes.onnx" ]; then
    echo "Downloading PP-LiteSeg ONNX model..."
    bash "$SCRIPT_DIR/download_onnx_models.sh" || exit 1
fi

ONNX_PATH="$ONNX_MODELS_DIR/pp_liteseg_cityscapes.onnx"
HEF_PATH="$HAILO_MODELS_DIR/pp_liteseg_${HW_ARCH,,}.hef"

if [ ! -f "$ONNX_PATH" ]; then
    echo "ERROR: PP-LiteSeg ONNX not found: $ONNX_PATH"
    exit 1
fi

mkdir -p "$HAILO_MODELS_DIR"

echo "Converting PP-LiteSeg to HEF..."
echo "  Input:  $ONNX_PATH"
echo "  Output: $HEF_PATH"
echo "  Target: $HW_ARCH"
echo ""

# Hailo compile workflow
echo "[1/3] Parsing ONNX model..."
hailomz parse "$ONNX_PATH" --output-dir "$HAILO_MODELS_DIR" || {
    echo "ERROR: Parse failed"
    exit 1
}

echo "[2/3] Optimizing model (quantization)..."
hailomz optimize "$ONNX_PATH" \
    --model-name pp_liteseg \
    --hw-arch "$HW_ARCH" \
    --output-dir "$HAILO_MODELS_DIR" || {
    echo "ERROR: Optimization failed"
    exit 1
}

echo "[3/3] Compiling to HEF..."
hailomz compile \
    pp_liteseg \
    --hw-arch "$HW_ARCH" \
    --results-dir "$HAILO_MODELS_DIR" || {
    echo "ERROR: Compilation failed"
    exit 1
}

if [ -f "$HEF_PATH" ]; then
    SIZE=$(ls -lh "$HEF_PATH" | awk '{print $5}')
    echo ""
    echo "✓ PP-LiteSeg HEF created successfully"
    echo "  Path: $HEF_PATH"
    echo "  Size: $SIZE"
else
    echo "ERROR: HEF file not created at $HEF_PATH"
    exit 1
fi

echo ""
echo "Deployment instructions:"
echo "  1. Copy to device: selfdrive/stereod/models/pp_liteseg_${HW_ARCH,,}.hef"
echo "  2. Update stereod config to use Hailo when available"
echo "  3. Input shape: 1x3x512x512 (road image)"
echo "  4. Output: semantic segmentation masks (road, lane, background)"
