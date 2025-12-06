#!/bin/bash
# Convert Whisper encoder/decoder to AXModel format
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ONNX_DIR="${SCRIPT_DIR}/onnx_models"
OUTPUT_DIR="${SCRIPT_DIR}/axmodel_output"
DEFAULT_OUTPUT_DEVICE="/data/models"

echo "=================================================="
echo "Converting Whisper to AXModel (AX650)"
echo "=================================================="

mkdir -p "${OUTPUT_DIR}"

# Encoder
ENCODER_ONNX="${ONNX_DIR}/whisper_encoder_base_20s.onnx"
if [ -f "${ENCODER_ONNX}" ]; then
    echo ""
    echo "Converting Whisper Encoder..."
    pulsar2 build \
        --input "${ENCODER_ONNX}" \
        --output "${OUTPUT_DIR}/whisper_encoder_ax650.axmodel" \
        --target_hardware AX650 \
        --output_dir "${OUTPUT_DIR}/whisper_encoder_build" \
        --model_type onnx
    echo "✅ Encoder converted"
else
    echo "⚠️  Encoder ONNX not found, skipping"
fi

# Decoder
DECODER_ONNX="${ONNX_DIR}/whisper_decoder_base_20s.onnx"
if [ -f "${DECODER_ONNX}" ]; then
    echo ""
    echo "Converting Whisper Decoder..."
    pulsar2 build \
        --input "${DECODER_ONNX}" \
        --output "${OUTPUT_DIR}/whisper_decoder_ax650.axmodel" \
        --target_hardware AX650 \
        --output_dir "${OUTPUT_DIR}/whisper_decoder_build" \
        --model_type onnx
    echo "✅ Decoder converted"
else
    echo "⚠️  Decoder ONNX not found, skipping"
fi

echo ""
echo "✅ Whisper models converted!"
echo ""
echo "Copy to device (example):"
echo "  scp ${OUTPUT_DIR}/whisper_encoder_ax650.axmodel user@device:${DEFAULT_OUTPUT_DEVICE}/"
echo "  scp ${OUTPUT_DIR}/whisper_decoder_ax650.axmodel user@device:${DEFAULT_OUTPUT_DEVICE}/"
