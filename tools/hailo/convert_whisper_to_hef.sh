#!/bin/bash
# Convert Whisper (speech-to-text) encoder and decoder to Hailo HEF format
# Requires: Hailo Dataflow Compiler (licensed package)
# Usage: ./convert_whisper_to_hef.sh [encoder|decoder|all] [hardware]

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"
HAILO_MODELS_DIR="$PROJECT_ROOT/selfdrive/modeld/models"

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

mkdir -p "$HAILO_MODELS_DIR"

# Convert encoder
convert_encoder() {
    ONNX_PATH="$PROJECT_ROOT/whisper_encoder_base_20s.onnx"
    HEF_PATH="$HAILO_MODELS_DIR/whisper_encoder_${HW_ARCH,,}.hef"

    if [ ! -f "$ONNX_PATH" ]; then
        echo "ERROR: Whisper encoder ONNX not found: $ONNX_PATH"
        exit 1
    fi

    echo "Converting Whisper encoder to HEF..."
    echo "  Input:  $ONNX_PATH"
    echo "  Output: $HEF_PATH"
    echo "  Target: $HW_ARCH"
    echo ""

    echo "[1/3] Parsing ONNX model..."
    hailomz parse "$ONNX_PATH" --output-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Parse failed for encoder"
        exit 1
    }

    echo "[2/3] Optimizing model..."
    hailomz optimize "$ONNX_PATH" \
        --model-name whisper_encoder \
        --hw-arch "$HW_ARCH" \
        --output-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Optimization failed for encoder"
        exit 1
    }

    echo "[3/3] Compiling to HEF..."
    hailomz compile \
        whisper_encoder \
        --hw-arch "$HW_ARCH" \
        --results-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Compilation failed for encoder"
        exit 1
    }

    if [ -f "$HEF_PATH" ]; then
        SIZE=$(ls -lh "$HEF_PATH" | awk '{print $5}')
        echo "✓ Whisper encoder HEF created: $SIZE"
    else
        echo "ERROR: HEF file not created at $HEF_PATH"
        exit 1
    fi
}

# Convert decoder
convert_decoder() {
    ONNX_PATH="$PROJECT_ROOT/whisper_decoder_base_20s.onnx"
    HEF_PATH="$HAILO_MODELS_DIR/whisper_decoder_${HW_ARCH,,}.hef"

    if [ ! -f "$ONNX_PATH" ]; then
        echo "ERROR: Whisper decoder ONNX not found: $ONNX_PATH"
        exit 1
    fi

    echo "Converting Whisper decoder to HEF..."
    echo "  Input:  $ONNX_PATH"
    echo "  Output: $HEF_PATH"
    echo "  Target: $HW_ARCH"
    echo ""

    echo "[1/3] Parsing ONNX model..."
    hailomz parse "$ONNX_PATH" --output-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Parse failed for decoder"
        exit 1
    }

    echo "[2/3] Optimizing model..."
    hailomz optimize "$ONNX_PATH" \
        --model-name whisper_decoder \
        --hw-arch "$HW_ARCH" \
        --output-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Optimization failed for decoder"
        exit 1
    }

    echo "[3/3] Compiling to HEF..."
    hailomz compile \
        whisper_decoder \
        --hw-arch "$HW_ARCH" \
        --results-dir "$HAILO_MODELS_DIR" || {
        echo "ERROR: Compilation failed for decoder"
        exit 1
    }

    if [ -f "$HEF_PATH" ]; then
        SIZE=$(ls -lh "$HEF_PATH" | awk '{print $5}')
        echo "✓ Whisper decoder HEF created: $SIZE"
    else
        echo "ERROR: HEF file not created at $HEF_PATH"
        exit 1
    fi
}

# Main
case "${1:-all}" in
    encoder)
        convert_encoder
        ;;
    decoder)
        convert_decoder
        ;;
    all)
        convert_encoder
        echo ""
        convert_decoder
        ;;
    *)
        echo "Usage: $0 [encoder|decoder|all] [hardware]"
        echo "Hardware: HAILO8, HAILO8L, HAILO8R, HAILO10H (default), HAILO15H"
        exit 1
        ;;
esac

echo ""
echo "Deployment instructions:"
echo "  1. Copy HEF files to device: selfdrive/modeld/models/"
echo "  2. Whisper encoder processes mel spectrograms from audio"
echo "  3. Whisper decoder generates text tokens from encoder output"
