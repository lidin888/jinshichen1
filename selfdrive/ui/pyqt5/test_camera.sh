#!/bin/bash
# Test PyQt5 camera widget
# Run this to verify Phase 4A works

echo "╔════════════════════════════════════════════════════════════╗"
echo "║         Phase 4A - Camera Widget Test                      ║"
echo "╚════════════════════════════════════════════════════════════╝"
echo ""

# Check if camerad is running
echo "1. Checking if camerad is running..."
if pgrep -x "camerad" > /dev/null; then
    echo "   ✅ camerad is running"
else
    echo "   ⚠️  camerad not running - start it first:"
    echo "      cd /home/vcar/nagaspilot && ./launch_chffrplus.sh &"
    echo ""
    read -p "   Continue anyway? (y/n) " -n 1 -r
    echo ""
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi
echo ""

# Test standalone camera widget
echo "2. Testing standalone camera widget..."
echo "   (This should show road camera in a window)"
echo "   Press Ctrl+C to stop"
echo ""
sleep 2

cd /home/vcar/nagaspilot
python3 selfdrive/ui/pyqt5/widgets/camera/vision_camera.py

echo ""
echo "╔════════════════════════════════════════════════════════════╗"
echo "║         Test complete                                       ║"
echo "║         Next: python3 selfdrive/ui/pyqt5/main.py            ║"
echo "╚════════════════════════════════════════════════════════════╝"
