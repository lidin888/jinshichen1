#!/bin/bash
# Convert supercombo (vision + policy) models to Hailo HEF format
# Requires: Hailo Dataflow Compiler (licensed package)
# Usage: ./convert_supercombo_to_hef.sh [vision|policy|all] [hardware]

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"
HAILO_MODELS_DIR="$PROJECT_ROOT/selfdrive/modeld/models"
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
HW_ARCH="${2:-HAILO10H}"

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

# Download ONNX models if needed
if [ ! -f "$ONNX_MODELS_DIR/driving_vision.onnx" ] || [ ! -f "$ONNX_MODELS_DIR/driving_policy.onnx" ]; then
    echo "Downloading ONNX models..."
    bash "$SCRIPT_DIR/download_onnx_models.sh" || exit 1
fi

# Convert vision model
convert_vision() {
    local onnx_path="$ONNX_MODELS_DIR/driving_vision.onnx"
    local hef_path="$HAILO_MODELS_DIR/driving_vision_${HW_ARCH,,}.hef"

    if [ ! -f "$onnx_path" ]; then
        echo "ERROR: Vision ONNX not found: $onnx_path"
        exit 1
    fi

    echo "Converting vision model to HEF..."
    echo "  Input:  $onnx_path"
    echo "  Output: $hef_path"
    echo "  Target: $HW_ARCH"

    # Hailo compile workflow:
    # 1. Parse ONNX
    hailomz parse "$onnx_path" --output-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Parse failed for vision model"
        exit 1
    }

    # 2. Optimize (quantization)
    hailomz optimize "$onnx_path" \
        --model-name driving_vision \
        --hw-arch "$HW_ARCH" \
        --output-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Optimization failed for vision model"
        exit 1
    }

    # 3. Compile to HEF
    hailomz compile \
        driving_vision \
        --hw-arch "$HW_ARCH" \
        --results-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Compilation failed for vision model"
        exit 1
    }

    if [ -f "$hef_path" ]; then
        echo "✓ Vision HEF created: $(ls -lh "$hef_path" | awk '{print $5, $NF}')"
    else
        echo "ERROR: HEF file not created at $hef_path"
        exit 1
    fi
}

# Convert policy model
convert_policy() {
    local onnx_path="$ONNX_MODELS_DIR/driving_policy.onnx"
    local hef_path="$HAILO_MODELS_DIR/driving_policy_${HW_ARCH,,}.hef"

    if [ ! -f "$onnx_path" ]; then
        echo "ERROR: Policy ONNX not found: $onnx_path"
        exit 1
    fi

    echo "Converting policy model to HEF..."
    echo "  Input:  $onnx_path"
    echo "  Output: $hef_path"
    echo "  Target: $HW_ARCH"

    # Hailo compile workflow
    hailomz parse "$onnx_path" --output-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Parse failed for policy model"
        exit 1
    }

    hailomz optimize "$onnx_path" \
        --model-name driving_policy \
        --hw-arch "$HW_ARCH" \
        --output-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Optimization failed for policy model"
        exit 1
    }

    hailomz compile \
        driving_policy \
        --hw-arch "$HW_ARCH" \
        --results-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Compilation failed for policy model"
        exit 1
    }

    if [ -f "$hef_path" ]; then
        echo "✓ Policy HEF created: $(ls -lh "$hef_path" | awk '{print $5, $NF}')"
    else
        echo "ERROR: HEF file not created at $hef_path"
        exit 1
    fi
}

# Main
case "${1:-all}" in
    vision)
        convert_vision
        ;;
    policy)
        convert_policy
        ;;
    all)
        convert_vision
        convert_policy
        ;;
    *)
        echo "Usage: $0 [vision|policy|all] [hardware]"
        echo "Hardware: HAILO8, HAILO8L, HAILO8R, HAILO10H (default), HAILO15H"
        exit 1
        ;;
esac

echo ""
echo "Compilation complete!"
echo "HEF files location: $HAILO_MODELS_DIR"
echo ""
echo "Deployment instructions:"
echo "  1. Copy .hef files to device: selfdrive/modeld/models/"
echo "  2. Update config to select HAILO runtime when available"
echo "  3. Verify with: python -c \"import hailo; print(hailo.Device.list_available_devices())\""
