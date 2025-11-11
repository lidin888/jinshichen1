#!/bin/bash
# Download ibaiGorordo's ONNX models

echo "=== Downloading CREStereo ONNX ==="
wget -O crestereo_480x640.onnx \
  "https://github.com/ibaiGorordo/ONNX-CREStereo-Depth-Estimation/raw/main/models/crestereo_init_iter2_480x640.onnx" \
  || echo "Failed CREStereo"

echo ""
echo "=== Downloading RAFT Optical Flow ONNX ==="
wget -O raft_480x640.onnx \
  "https://github.com/ibaiGorordo/ONNX-RAFT-Optical-Flow-Estimation/raw/main/models/raft-things_480x640.onnx" \
  || echo "Failed RAFT"

echo ""
echo "=== Downloading NeuFlow Optical Flow ONNX ==="
wget -O neuflow_480x640.onnx \
  "https://github.com/ibaiGorordo/ONNX-NeuFlowV2-Optical-Flow/raw/main/models/neuflow_sintel_480x640.onnx" \
  || echo "Failed NeuFlow"

echo ""
echo "✅ Downloads complete!"
ls -lh *.onnx
