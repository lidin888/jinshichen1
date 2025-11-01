#!/usr/bin/env bash
#
# Convert YOLOv8n-seg ONNX model to AX format (.axmodel) using Pulsar2 toolchain.
# Must run on x86_64 PC with Docker and Pulsar2 installed.
#
# Usage:
#   ./convert_yolov8_to_axmodel.sh yolov8n-seg.onnx yolov8n_seg_ax650.axmodel
#
# Prerequisites:
#   1. Install Docker: https://docs.docker.com/get-docker/
#   2. Install Pulsar2 toolchain: https://pulsar2-docs.readthedocs.io/
#   3. Prepare calibration dataset (100-1000 images) in ./calibration_data/

set -e

if [ "$#" -ne 2 ]; then
  echo "Usage: $0 <input.onnx> <output.axmodel>"
  echo "Example: $0 yolov8n-seg.onnx yolov8n_seg_ax650.axmodel"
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
  echo "Error: Calibration dataset not found at: $CALIBRATION_DIR"
  echo "Please create the directory and add 100-1000 representative images"
  exit 1
fi

NUM_IMAGES=$(find "$CALIBRATION_DIR" -type f \( -iname "*.jpg" -o -iname "*.png" \) | wc -l)
if [ "$NUM_IMAGES" -lt 10 ]; then
  echo "Error: Insufficient calibration images ($NUM_IMAGES found, need at least 10)"
  echo "Add more images to: $CALIBRATION_DIR"
  exit 1
fi

echo "========================================="
echo "YOLOv8n-seg ONNX → AXModel Conversion"
echo "========================================="
echo "Input ONNX:       $INPUT_ONNX"
echo "Output AXModel:   $OUTPUT_AXMODEL"
echo "Calibration data: $CALIBRATION_DIR ($NUM_IMAGES images)"
echo ""

# Generate Pulsar2 configuration file
CONFIG_FILE="${SCRIPT_DIR}/yolov8_config.json"

cat > "$CONFIG_FILE" <<EOF
{
  "model_type": "ONNX",
  "npu_mode": "NPU3",
  "quant": {
    "input_configs": [
      {
        "tensor_name": "images",
        "calibration_dataset": "$CALIBRATION_DIR",
        "calibration_size": 256,
        "calibration_mean": [0, 0, 0],
        "calibration_std": [255.0, 255.0, 255.0]
      }
    ],
    "calibration_method": "MinMax",
    "precision_analysis": false
  },
  "input_processors": [
    {
      "tensor_name": "images",
      "tensor_format": "BGR",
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
echo "🔧 Running Pulsar2 conversion (this may take 5-15 minutes)..."
echo ""

# Run Pulsar2 conversion
# Note: Replace 'pulsar2' with actual command from Pulsar2 installation
# Typical usage: pulsar2 build --input model.onnx --output model.axmodel --config config.json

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
  echo "Then run the conversion manually:"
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
  echo "     export SIDE_YOLO_MODEL=/home/vcar/nagaspilot/selfdrive/modeld/models/blindspot/$(basename "$OUTPUT_AXMODEL")"
  echo "  3. Test inference:"
  echo "     python3 -c 'from selfdrive.modeld.vision.yolo_axcl import YoloAXCLDetector; d = YoloAXCLDetector(\"$OUTPUT_AXMODEL\")'"
else
  echo ""
  echo "❌ Conversion failed - output file not created"
  exit 1
fi
