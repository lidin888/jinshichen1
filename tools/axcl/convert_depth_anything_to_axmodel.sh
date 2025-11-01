#!/usr/bin/env bash
#
# Convert Depth-Anything-V2 ONNX model to AX format (.axmodel) using Pulsar2 toolchain.
# Must run on x86_64 PC with Docker and Pulsar2 installed.
#
# Usage:
#   ./convert_depth_anything_to_axmodel.sh depth_anything_v2.onnx depth_anything_v2_ax650.axmodel
#
# Model source: https://huggingface.co/AXERA-TECH/Depth-Anything-V2

set -e

if [ "$#" -ne 2 ]; then
  echo "Usage: $0 <input.onnx> <output.axmodel>"
  echo "Example: $0 depth_anything_v2_vitb.onnx depth_anything_v2_ax650.axmodel"
  exit 1
fi

INPUT_ONNX="$1"
OUTPUT_AXMODEL="$2"

if [ ! -f "$INPUT_ONNX" ]; then
  echo "Error: Input ONNX file not found: $INPUT_ONNX"
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CALIBRATION_DIR="${SCRIPT_DIR}/calibration_data"

if [ ! -d "$CALIBRATION_DIR" ]; then
  echo "Warning: Calibration dataset not found at: $CALIBRATION_DIR"
  echo "Using default calibration (may reduce accuracy)"
  mkdir -p "$CALIBRATION_DIR"
fi

echo "========================================="
echo "Depth-Anything-V2 ONNX → AXModel"
echo "========================================="
echo "Input ONNX:       $INPUT_ONNX"
echo "Output AXModel:   $OUTPUT_AXMODEL"
echo ""

# Generate Pulsar2 configuration file
CONFIG_FILE="${SCRIPT_DIR}/depth_anything_config.json"

cat > "$CONFIG_FILE" <<EOF
{
  "model_type": "ONNX",
  "npu_mode": "NPU3",
  "quant": {
    "input_configs": [
      {
        "tensor_name": "image",
        "calibration_dataset": "$CALIBRATION_DIR",
        "calibration_size": 256,
        "calibration_mean": [123.675, 116.28, 103.53],
        "calibration_std": [58.395, 57.12, 57.375]
      }
    ],
    "calibration_method": "MinMax",
    "precision_analysis": false
  },
  "input_processors": [
    {
      "tensor_name": "image",
      "tensor_format": "RGB",
      "src_format": "BGR",
      "src_dtype": "U8",
      "src_layout": "NHWC"
    }
  ],
  "compiler": {
    "check": 0
  }
}
EOF

echo "✅ Generated Pulsar2 config: $CONFIG_FILE"
echo ""
echo "🔧 Running Pulsar2 conversion (this may take 10-20 minutes)..."
echo ""

# Run Pulsar2 conversion
if command -v pulsar2 &> /dev/null; then
  pulsar2 build \
    --input "$INPUT_ONNX" \
    --output "$OUTPUT_AXMODEL" \
    --config "$CONFIG_FILE" \
    --target_hardware AX650
else
  echo "⚠️  pulsar2 command not found!"
  echo ""
  echo "Please install Pulsar2 toolchain:"
  echo "  https://pulsar2-docs.readthedocs.io/en/latest/"
  echo ""
  echo "Alternative: Download pre-converted model:"
  echo "  https://huggingface.co/AXERA-TECH/Depth-Anything-V2"
  echo ""
  echo "Manual conversion command:"
  echo "  pulsar2 build --input $INPUT_ONNX --output $OUTPUT_AXMODEL --config $CONFIG_FILE --target_hardware AX650"
  exit 1
fi

if [ -f "$OUTPUT_AXMODEL" ]; then
  echo ""
  echo "========================================="
  echo "✅ Conversion complete!"
  echo "========================================="
  echo "Output model: $OUTPUT_AXMODEL"
  echo "Model size:   $(du -h "$OUTPUT_AXMODEL" | cut -f1)"
  echo ""
  echo "Next steps:"
  echo "  1. Copy model to device:"
  echo "     scp $OUTPUT_AXMODEL vcar@device:/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/"
  echo "  2. Set environment variable:"
  echo "     export SIDE_DEPTH_MODEL=/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/$(basename "$OUTPUT_AXMODEL")"
  echo "  3. Test inference:"
  echo "     python3 -c 'from selfdrive.modeld.vision.depth_anything_axcl import DepthAnythingAXCL; d = DepthAnythingAXCL(\"$OUTPUT_AXMODEL\")'"
else
  echo ""
  echo "❌ Conversion failed - output file not created"
  exit 1
fi
