#!/bin/bash
# RKNN Converter Setup Script
# Sets up all dependencies for ONNX to RKNN conversion on a fresh system

set -e

echo "=================================="
echo "RKNN Converter Setup"
echo "=================================="
echo ""

# Check Python version
PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}' | cut -d. -f1,2)
echo "Python version: $PYTHON_VERSION"

if (( $(echo "$PYTHON_VERSION < 3.8" | bc -l) )); then
    echo "Error: Python 3.8 or higher required"
    exit 1
fi

# Install system dependencies
echo ""
echo "Step 1: Installing system dependencies..."
sudo apt-get update
sudo apt-get install -y \
    python3-pip \
    python3-dev \
    libopencv-dev \
    build-essential \
    bc

# Upgrade pip
echo ""
echo "Step 2: Upgrading pip..."
python3 -m pip install --upgrade pip

# Install Python packages
echo ""
echo "Step 3: Installing Python packages..."
pip3 install -r "$(dirname "$0")/requirements.txt"

# Verify installation
echo ""
echo "Step 4: Verifying installation..."
python3 -c "import onnx; print('✓ ONNX:', onnx.__version__)" || echo "✗ ONNX not installed"
python3 -c "import onnxruntime; print('✓ ONNXRuntime:', onnxruntime.__version__)" || echo "✗ ONNXRuntime not installed"
python3 -c "from rknn.api import RKNN; print('✓ RKNN Toolkit: 2.3.2')" || echo "✗ RKNN Toolkit not installed"
python3 -c "import numpy; print('✓ NumPy:', numpy.__version__)" || echo "✗ NumPy not installed"

# Make scripts executable
echo ""
echo "Step 5: Making scripts executable..."
chmod +x "$(dirname "$0")/scripts/"*.py

echo ""
echo "=================================="
echo "✓ Setup Complete!"
echo "=================================="
echo ""
echo "Next steps:"
echo "1. Place your ONNX models in the working directory"
echo "2. (Optional) Add calibration dataset to ./dataset/"
echo "3. Run: python3 scripts/convert_all.py <model.onnx> <output.rknn>"
echo ""
echo "For help: python3 scripts/convert_all.py --help"
echo ""
