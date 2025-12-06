"""Migration example: From scattered V4L2 code to unified Camera HAL.

This demonstrates how camera daemons can be updated to use the new
unified camera HAL instead of scattered V4L2 implementations.
"""

import sys
import os
import numpy as np
from typing import Optional

# Add project root to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))

# Import our new camera HAL
import importlib.util

# Load V4L2 module
v4l2_path = os.path.join(os.path.dirname(__file__), '..', 'v4l2.py')
v4l2_spec = importlib.util.spec_from_file_location("v4l2", v4l2_path)
v4l2 = importlib.util.module_from_spec(v4l2_spec)
v4l2_spec.loader.exec_module(v4l2)

# Load CSI module
csi_path = os.path.join(os.path.dirname(__file__), '..', 'csi.py')
csi_spec = importlib.util.spec_from_file_location("csi", csi_path)
csi = importlib.util.module_from_spec(csi_spec)
csi_spec.loader.exec_module(csi)

# Load exposure module
exposure_path = os.path.join(os.path.dirname(__file__), '..', 'exposure.py')
exposure_spec = importlib.util.spec_from_file_location("exposure", exposure_path)
exposure = importlib.util.module_from_spec(exposure_spec)
exposure_spec.loader.exec_module(exposure)

# Extract classes
V4L2Camera = v4l2.V4L2Camera
V4L2Config = v4l2.V4L2Config
V4L2PixelFormat = v4l2.V4L2PixelFormat
CSICamera = csi.CSICamera
CSICameraConfig = csi.CSICameraConfig
ExposureController = exposure.ExposureController
AutoExposure = exposure.AutoExposure


def demonstrate_old_vs_new():
    """Demonstrate the migration from old scattered code to new unified HAL."""
    
    print("🔄 Camera HAL Migration Example")
    print("=" * 60)
    
    # Simulate a camera daemon (like camerad) that needs to be updated
    device_path = "/dev/video0"
    cam_id = "road_camera"
    
    print(f"📹 Migrating {cam_id} camera on {device_path}")
    print()
    
    # BEFORE: Scattered V4L2 code (current implementation)
    print("❌ BEFORE: Scattered V4L2 Code")
    print("-" * 40)
    
    print("Current approach (multiple files):")
    print("1. selfdrive/camerad/v4l2.py - Basic V4L2 operations")
    print("2. common/v4l2/v4l2_core.py - DMA-BUF support")  
    print("3. common/v4l2/usb.py - USB camera helpers")
    print("4. common/v4l2/exposure.py - Exposure control")
    print("5. Each daemon reimplements V4L2 logic")
    print()
    
    print("Problems with current approach:")
    print("- Code duplication across daemons")
    print("- Inconsistent V4L2 implementations")
    print("- No unified zero-copy support")
    print("- Scattered hardware-specific code")
    print("- Difficult to add new sensors/cameras")
    print()
    
    # AFTER: Unified Camera HAL (new implementation)
    print("✅ AFTER: Unified Camera HAL")
    print("-" * 40)
    
    print("New approach (single unified interface):")
    
    # 1. Create CSI camera configuration
    csi_config = CSICameraConfig(
        device_path=device_path,
        width=1920,
        height=1080,
        pixel_format=V4L2PixelFormat.NV12,
        fps=30,
        sensor_type="ox03c10",  # Hardware-specific optimization
        lane_config="4lane",
        mipi_freq=1500000000,
        memory_type="dmabuf",  # Zero-copy mode
    )
    
    print(f"1️⃣ Configure camera: {csi_config.width}x{csi_config.height} @ {csi_config.fps}fps")
    print(f"   Sensor: {csi_config.sensor_type}, Memory: {csi_config.memory_type}")
    print()
    
    # 2. Create CSI camera with hardware optimization
    camera = CSICamera(csi_config)
    print("2️⃣ Create CSI camera with hardware optimization")
    print(f"   Camera type: {type(camera).__name__}")
    print()
    
    # 3. Initialize camera (includes sensor-specific setup)
    success = camera.full_initialize()
    print("3️⃣ Initialize camera (includes sensor-specific setup)")
    print(f"   Initialization: {'SUCCESS' if success else 'FAILED'}")
    print()
    
    # 4. Setup exposure control
    exposure_ctrl = AutoExposure(device_path)
    print("4️⃣ Setup exposure control with scene detection")
    print(f"   Exposure controller: {type(exposure_ctrl).__name__}")
    print()
    
    # 5. Demonstrate frame capture loop
    print("5️⃣ Frame capture with zero-copy DMA-BUF")
    print("   (Simulated capture loop)")
    
    # Simulate a few frames
    for frame_num in range(3):
        # This would be the actual capture in a real daemon
        print(f"   Frame {frame_num}: Simulated DMA-BUF capture")
        
        # Simulate frame processing
        test_frame = np.random.randint(0, 255, (1080, 1920, 3), dtype=np.uint8)
        
        # Process with exposure control
        adjusted, result = exposure_ctrl.process_frame(test_frame)
        if adjusted:
            print(f"   → Exposure adjusted: {result['exposure_params']['exposure_time']:.1f}ms")
    
    print()
    
    # 6. Cleanup
    camera.close_device()
    print("6️⃣ Cleanup and resource management")
    print("   Camera closed, resources released")
    print()
    
    # Benefits of new approach
    print("✅ Benefits of unified Camera HAL:")
    print("- Single interface for all camera types")
    print("- Hardware-specific optimizations (OX03C10, IMX415, OS04C10)")
    print("- Zero-copy DMA-BUF support")
    print("- Scene-aware exposure control")
    print("- Automatic format conversion")
    print("- Comprehensive error handling")
    print("- Easy to extend for new sensors/cameras")
    print("- Clean separation of concerns")


def demonstrate_migration_steps():
    """Show step-by-step migration process."""
    
    print("\n📋 Migration Steps for Camera Daemons")
    print("=" * 60)
    
    steps = [
        {
            "step": 1,
            "title": "Update Imports",
            "description": "Replace scattered V4L2 imports with unified camera HAL",
            "old_code": """
# OLD - Multiple imports from different locations
from selfdrive.camerad.v4l2 import V4L2Camera, V4L2Config
from common.hardware.rk3588.camera.exposure import ExposureController
from common.hwaccel import RGABackend
            """,
            "new_code": """
# NEW - Single unified import
from common.hardware.rk3588.camera import (
    V4L2Camera, V4L2Config, V4L2PixelFormat,
    CSICamera, CSICameraConfig,
    ExposureController, AutoExposure
)
            """
        },
        {
            "step": 2,
            "title": "Update Camera Creation",
            "description": "Replace generic camera with sensor-specific optimization",
            "old_code": """
# OLD - Generic camera setup
self.camera = LubancatV4L2CameraFixed(
    device_path=device_path,
    width=1920,
    height=1080,
    fps=30,
    use_dmabuf=True,
)
            """,
            "new_code": """
# NEW - Sensor-specific camera setup
config = CSICameraConfig(
    device_path=device_path,
    width=1920,
    height=1080,
    pixel_format=V4L2PixelFormat.NV12,
    fps=30,
    sensor_type="ox03c10",  # Hardware optimization
    memory_type="dmabuf",   # Zero-copy
)
self.camera = CSICamera(config)
            """
        },
        {
            "step": 3,
            "title": "Update Initialization",
            "description": "Replace manual setup with unified initialization",
            "old_code": """
# OLD - Manual setup steps
self.camera.open()
self.camera.set_format()
self.camera.setup_buffers()
# Manual sensor configuration
            """,
            "new_code": """
# NEW - Unified initialization
self.camera.full_initialize()  # Includes sensor-specific setup
            """
        },
        {
            "step": 4,
            "title": "Update Exposure Control",
            "description": "Replace basic exposure with scene-aware control",
            "old_code": """
# OLD - Basic exposure control
self.exposure_controller = ExposureController(device_path)
# Manual brightness calculation
            """,
            "new_code": """
# NEW - Scene-aware exposure control
self.auto_exposure = AutoExposure(device_path)
# Automatic scene detection and adjustment
            """
        },
        {
            "step": 5,
            "title": "Update Frame Processing",
            "description": "Update frame capture and processing loop",
            "old_code": """
# OLD - Manual frame processing
frame = self.camera.capture_frame()
if frame is not None:
    # Manual exposure calculation
    # Manual format conversion
    # Manual error handling
            """,
            "new_code": """
# NEW - Automated frame processing
for dmabuf_fd in self.camera.capture_loop():
    # Zero-copy processing
    adjusted, result = self.auto_exposure.process_frame(frame)
    if adjusted:
        # Exposure automatically optimized
    # Hardware-accelerated processing
            """
        },
        {
            "step": 6,
            "title": "Update Cleanup",
            "description": "Ensure proper resource cleanup",
            "old_code": """
# OLD - Manual cleanup
self.camera.stop_streaming()
# Manual buffer cleanup
# Manual resource cleanup
            """,
            "new_code": """
# NEW - Automatic cleanup
self.camera.close_device()  # Handles all cleanup
            """
        }
    ]
    
    for step_info in steps:
        print(f"\n🔧 Step {step_info['step']}: {step_info['title']}")
        print(f"   {step_info['description']}")
        print("\n   OLD CODE:")
        print(step_info['old_code'])
        print("\n   NEW CODE:")
        print(step_info['new_code'])
        print("-" * 50)


def demonstrate_compatibility():
    """Show backward compatibility and migration path."""
    
    print("\n🔄 Backward Compatibility")
    print("=" * 60)
    
    print("✅ Migration maintains compatibility:")
    print("- Same device paths (/dev/video0, /dev/video1, etc.)")
    print("- Same resolution and frame rate support")
    print("- Same VisionIPC integration")
    print("- Same cereal message formats")
    print("- Same external APIs")
    print()
    
    print("✅ Gradual migration possible:")
    print("- Update one daemon at a time")
    print("- Keep old code as fallback")
    print("- Test thoroughly before removing old code")
    print("- Validate zero-copy functionality")
    print()
    
    print("✅ Validation steps:")
    print("1. Update camerad first (main camera)")
    print("2. Test zero-copy DMA-BUF functionality")
    print("3. Update webcamd (driver camera)")
    print("4. Update leftd/rightd (adjacent cameras)")
    print("5. Remove old V4L2 code after validation")
    print("6. Performance benchmarking")


def main():
    """Run the migration demonstration."""
    
    # Demonstrate the migration
    demonstrate_old_vs_new()
    
    # Show migration steps
    demonstrate_migration_steps()
    
    # Show compatibility
    demonstrate_compatibility()
    
    print("\n" + "=" * 60)
    print("🎯 Migration Summary:")
    print("- Camera HAL provides unified interface")
    print("- Hardware-specific optimizations enabled")
    print("- Zero-copy DMA-BUF support")
    print("- Scene-aware exposure control")
    print("- Clean migration path with compatibility")
    print("- Ready for Phase 2 completion: daemon updates")


if __name__ == '__main__':
    main()
