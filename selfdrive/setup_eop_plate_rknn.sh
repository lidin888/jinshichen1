#!/bin/bash
# EOP Plate Controller Setup - RK3588 NPU Edition
# Simple setup for RKNN-based license plate detection

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

print_status() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

check_rk3588() {
    print_status "Checking RK3588 platform..."
    
    # Check CPU info
    if grep -q "RK3588" /proc/cpuinfo; then
        print_success "RK3588 platform detected"
        return 0
    else
        print_warning "RK3588 not detected - some features may not work"
        return 1
    fi
}

check_rknn() {
    print_status "Checking RKNN availability..."
    
    if python3 -c "import rknnlite.api" 2>/dev/null; then
        print_success "RKNNLite available"
        return 0
    else
        print_warning "RKNNLite not available - will use CPU fallback"
        return 1
    fi
}

check_rga() {
    print_status "Checking RGA availability..."
    
    if python3 -c "import rknnlite.rga" 2>/dev/null; then
        print_success "RGA acceleration available"
        return 0
    else
        print_warning "RGA not available - will use CPU fallback"
        return 1
    fi
}

install_rknn_dependencies() {
    print_status "Installing RKNN dependencies..."
    
    # Install RKNN toolkit lite
    if ! python3 -c "import rknnlite.api" 2>/dev/null; then
        print_status "Installing RKNN toolkit..."
        pip3 install rknn-toolkit2-lite || print_warning "Failed to install RKNN toolkit"
    fi
    
    # Install other dependencies
    pip3 install opencv-python numpy || print_warning "Failed to install Python dependencies"
}

create_model_directory() {
    print_status "Creating model directory..."
    
    MODEL_DIR="/data/params/d"
    mkdir -p "$MODEL_DIR"
    
    print_success "Model directory created: $MODEL_DIR"
}

deploy_builtin_model() {
    print_status "Deploying built-in license plate RKNN model..."
    
    SRC="/data/openpilot/selfdrive/modeld/models/tiny_yolov4_license_plate.rknn"
    DEST="/data/params/d/eop_plate_rk3588.rknn"
    
    if [[ -f "$SRC" ]]; then
        cp "$SRC" "$DEST"
        chmod 644 "$DEST"
        print_success "Deployed RKNN model to $DEST"
    else
        print_error "Built-in RKNN model not found at $SRC"
        print_error "Ensure the repository includes selfdrive/modeld/models/tiny_yolov4_license_plate.rknn"
        exit 1
    fi
}

create_test_script() {
    print_status "Creating test script..."
    
    cat > /tmp/test_eop_plate.py << 'EOF'
#!/usr/bin/env python3
import sys
sys.path.append('/data/openpilot')

from openpilot.selfdrive.plated import PlateController
import numpy as np
import cv2

def test_controller():
    print("Testing EOP Plate Controller...")
    
    controller = PlateController()
    
    # Create test frame
    test_frame = np.zeros((480, 640, 3), dtype=np.uint8)
    
    # Add simulated license plate
    cv2.rectangle(test_frame, (200, 200), (400, 250), (255, 255, 255), -1)
    cv2.putText(test_frame, "LICENSE", (210, 225), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
    cv2.putText(test_frame, "ABC123", (220, 245), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
    
    # Test detection
    detections = controller.detect_plates_rknn(test_frame, "test")
    
    print(f"Detected {len(detections)} license plates")
    for i, detection in enumerate(detections):
        print(f"  Plate {i+1}: {detection.bbox}, confidence: {detection.confidence:.2f}")
    
    # Test overlay
    if detections:
        overlay_frame = controller.create_overlay_frame(test_frame, detections)
        cv2.imwrite("/tmp/test_plate_detection.jpg", overlay_frame)
        print(f"💾 Test result saved to /tmp/test_plate_detection.jpg")
    
    controller.print_status()
    print("✅ Test complete!")

if __name__ == "__main__":
    test_controller()
EOF
    
    chmod +x /tmp/test_eop_plate.py
    print_success "Test script created: /tmp/test_eop_plate.py"
}

run_test() {
    print_status "Running test..."
    
    if python3 /tmp/test_eop_plate.py; then
        print_success "Test completed successfully!"
    else
        print_warning "Test failed - check error messages above"
    fi
}

setup_systemd_service() {
    print_status "Setting up systemd service..."
    
    cat > /etc/systemd/system/eop-plate.service << 'EOF'
[Unit]
Description=EOP Plate Controller - RK3588 NPU License Plate Detection
After=openpilot.service
Wants=openpilot.service

[Service]
Type=simple
ExecStart=/usr/bin/python3 /data/openpilot/selfdrive/plated/plated.py
Restart=always
RestartSec=10
User=comma
Environment=PYTHONPATH=/data/openpilot
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=default.target
EOF
    
    systemctl daemon-reload
    print_success "Systemd service created"
}

enable_service() {
    print_status "Enabling EOP Plate service..."
    
    # Enable via parameters
    python3 -c "
from openpilot.common.params import Params
params = Params()
params.put_bool('EOPPlateEnabled', True)
params.put_bool('EOPPlateShowZoom', True)
params.put_bool('EOPPlateUseWideCamera', True)
params.put_bool('EOPPlateUseRearCameras', True)
params.put('EOPPlateRoofRatio', '8.0')
params.put('EOPPlateWindshieldBias', '0.02')
params.put('EOPPlateFontScale', '1.0')
print('EOP Plate enabled in parameters')
" || print_warning "Failed to enable via parameters"
    
    # Enable service (but don't start yet)
    systemctl enable eop-plate.service
    
    print_success "EOP Plate service enabled"
}

show_status() {
    print_status "EOP Plate Status:"
    
    # Check if service is enabled
    if systemctl is-enabled eop-plate.service &>/dev/null; then
        print_success "Service is enabled"
    else
        print_warning "Service is not enabled"
    fi
    
    # Check parameters
    python3 -c "
from openpilot.common.params import Params
params = Params()
enabled = params.get_bool('EOPPlateEnabled')
print(f'EOP Plate enabled: {enabled}')
" || print_warning "Failed to check parameters"
    
    # Check model availability
    if [[ -f "/data/params/d/eop_plate_rk3588.rknn" ]]; then
        print_success "Detection model available"
    else
        print_warning "No detection model found"
    fi
}

main() {
    case "${1:-install}" in
        install)
            print_status "Installing EOP Plate Controller..."
            check_rk3588
            check_rknn
            check_rga
            install_rknn_dependencies
            create_model_directory
            deploy_builtin_model
            create_test_script
            run_test
            setup_systemd_service
            enable_service
            print_success "Installation complete!"
            ;;
        test)
            run_test
            ;;
        status)
            show_status
            ;;
        enable)
            enable_service
            systemctl start eop-plate.service
            print_success "EOP Plate service started"
            ;;
        disable)
            systemctl stop eop-plate.service
            systemctl disable eop-plate.service
            python3 -c "from openpilot.common.params import Params; Params().put_bool('EOPPlateEnabled', False)"
            print_success "EOP Plate service disabled"
            ;;
        *)
            echo "Usage: $0 {install|test|status|enable|disable}"
            echo ""
            echo "Commands:"
            echo "  install - Install and setup EOP Plate Controller"
            echo "  test    - Run detection test"
            echo "  status  - Show current status"
            echo "  enable  - Enable and start service"
            echo "  disable - Stop and disable service"
            exit 1
            ;;
    esac
}

# Show banner
echo ""
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║              EOP Plate Controller - RK3588 Edition           ║"
echo "║        Minimal License Plate Detection with RKNN NPU        ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""

# Run main function
main "$@"
