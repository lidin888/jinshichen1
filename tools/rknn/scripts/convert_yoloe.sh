#!/bin/bash
# Convert YOLOE-L ONNX to AXModel INT8

set -e

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
REPO_ROOT="$( cd "$SCRIPT_DIR/../../.." && pwd )"

ONNX_PATH="$REPO_ROOT/tools/rknn/examples/yoloe-v8l-seg.onnx"
OUTPUT_PATH="$REPO_ROOT/selfdrive/modeld/models/yoloe_l_ax650n.axmodel"
CALIB_DIR="$REPO_ROOT/tools/rknn/dataset"

echo "========================================="
echo "Converting YOLOE-L to AXMODEL INT8"
echo "========================================="
echo "Input:  $ONNX_PATH"
echo "Output: $OUTPUT_PATH"
echo "Calib:  $CALIB_DIR"
echo ""

# Check if ONNX exists
if [ ! -f "$ONNX_PATH" ]; then
    echo "❌ Error: ONNX file not found at $ONNX_PATH"
    exit 1
fi

# Check if calibration data exists
if [ ! -d "$CALIB_DIR" ]; then
    echo "❌ Error: Calibration directory not found at $CALIB_DIR"
    exit 1
fi

# Count calibration files
CALIB_COUNT=$(ls -1 "$CALIB_DIR"/yolo_calib_*.npy 2>/dev/null | wc -l)
echo "Found $CALIB_COUNT calibration images"

if [ "$CALIB_COUNT" -lt 10 ]; then
    echo "⚠️  Warning: Less than 10 calibration images. Recommend 20+ for best results."
fi

# Create Pulsar2 config file
CONFIG_FILE="$REPO_ROOT/tools/rknn/yoloe_config.json"
cat > "$CONFIG_FILE" << 'EOF'
{
  "model_type": "ONNX",
  "npu_mode": "NPU3",
  "quant": {
    "input_configs": [
      {
        "tensor_name": "images",
        "calibration_dataset": "./dataset/yolo_calib_*.npy",
        "calibration_size": 20,
        "calibration_mean": [0, 0, 0],
        "calibration_std": [255, 255, 255]
      }
    ],
    "calibration_method": "MinMax",
    "precision_analysis": false,
    "precision_analysis_method": "PerLayer"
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

echo "Created Pulsar2 config: $CONFIG_FILE"
echo ""

# Run Pulsar2 Docker
echo "Starting Pulsar2 Docker conversion..."
echo ""

sudo docker run --rm \
  -v "$REPO_ROOT:/workspace" \
  pulsar2:4.2 \
  pulsar2 build \
    --input /workspace/tools/rknn/examples/yoloe-v8l-seg.onnx \
    --output_dir /workspace/selfdrive/modeld/models \
    --output_name yoloe_l_ax650n.axmodel \
    --config /workspace/tools/rknn/yoloe_config.json \
    --target_hardware AX650N

# Check if conversion succeeded
if [ -f "$OUTPUT_PATH" ]; then
    SIZE=$(ls -lh "$OUTPUT_PATH" | awk '{print $5}')
    echo ""
    echo "========================================="
    echo "✅ Conversion successful!"
    echo "========================================="
    echo "Output: $OUTPUT_PATH"
    echo "Size:   $SIZE"
    echo ""
    echo "Next steps:"
    echo "1. Copy to device: scp $OUTPUT_PATH vcar@device:/home/vcar/EnhancedPilot/selfdrive/modeld/models/"
    echo "2. Test inference with frontd daemon"
    echo "3. Validate detection accuracy"
else
    echo ""
    echo "❌ Conversion failed - output file not created"
    exit 1
fi
