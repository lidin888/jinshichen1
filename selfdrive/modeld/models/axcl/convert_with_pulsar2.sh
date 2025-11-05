#!/bin/bash
# AXCL Model Conversion Script
# Generated: $(date)
# 
# This script shows how to convert ONNX models to AXCL format
# using the Pulsar2 toolchain.

set -e

echo "=== AXCL Model Conversion Setup ==="

# Configuration
PULSAR2_PATH="${PULSAR2_PATH:-/opt/pulsar2}"  # Set your Pulsar2 path
MODEL_DIR="/home/vcar/EnhancedOpenpilot/selfdrive/modeld/models/axcl"
ONNX_DIR="/path/to/onnx/models"  # Set your ONNX models path

echo "Pulsar2 path: $PULSAR2_PATH"
echo "Model directory: $MODEL_DIR"
echo "ONNX directory: $ONNX_DIR"

# Check if Pulsar2 is available
if ! command -v pulsar2 &> /dev/null; then
    echo "⚠️  Pulsar2 not found. Please install Pulsar2:"
    echo "   wget https://github.com/AXERA-TECH/Pulsar2/releases/latest/download/pulsar2-linux-x86_64.tar.gz"
    echo "   tar -xzf pulsar2-linux-x86_64.tar.gz"
    echo "   export PATH=$PATH:$(pwd)/pulsar2/bin"
    exit 1
fi

echo "✅ Pulsar2 found"

# Conversion functions
convert_yolo() {
    local onnx_file="$1"
    local output_file="$2"
    
    echo "Converting YOLO: $onnx_file → $output_file"
    
    pulsar2 build         --input "$onnx_file"         --output "$output_file"         --config yolo_config.json         --target ax650         --optimize level3
}

convert_depth() {
    local onnx_file="$1"  
    local output_file="$2"
    
    echo "Converting Depth: $onnx_file → $output_file"
    
    pulsar2 build         --input "$onnx_file"         --output "$output_file"         --config depth_config.json         --target ax650         --optimize level3
}

# Example conversion commands
echo "=== Example Conversions ==="

# YOLOv8-seg conversion
echo "1. YOLOv8-seg conversion:"
echo "convert_yolo "$ONNX_DIR/yolov8n-seg.onnx" "$MODEL_DIR/yolov8n_seg_ax650.axmodel""

# Depth-Anything-V2 conversion  
echo "2. Depth-Anything-V2 conversion:"
echo "convert_depth "$ONNX_DIR/depth_anything_v2_vits.onnx" "$MODEL_DIR/depth_anything_v2_vits_ax650.axmodel""

# Example config files
cat > yolo_config.json << 'EOF'
{
  "model_type": "YOLO",
  "input_size": [640, 640, 3],
  "input_format": "RGB", 
  "quantization": {
    "enabled": true,
    "bitwidth": 8,
    "calibration_dataset": "coco_subset"
  },
  "optimization": {
    "layer_fusion": true,
    "tensor_reuse": true
  }
}
EOF

cat > depth_config.json << 'EOF'
{
  "model_type": "DEPTH_ESTIMATION",
  "input_size": [518, 518, 3],
  "input_format": "RGB",
  "quantization": {
    "enabled": true,
    "bitwidth": 8
  }
}
EOF

echo ""
echo "=== Next Steps ==="
echo "1. Download ONNX models from RKNN Model Zoo"
echo "2. Create calibration datasets"
echo "3. Run Pulsar2 conversion commands above"
echo "4. Deploy AXModel files to $MODEL_DIR"
echo ""
echo "For more information, see:"
echo "- Pulsar2 documentation: https://pulsar2-docs.readthedocs.io/"
echo "- AXCL documentation: https://axcl-docs.readthedocs.io/"
