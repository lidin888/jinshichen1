#!/usr/bin/env python3
"""
Test script for migrated camerad with unified camera HAL.
Validates that the migration works correctly without actual hardware.
"""

import sys
import os
import numpy as np
from typing import Optional

# Add project root to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

# Import the migrated camerad
import importlib.util

# Load the migrated camerad module
camerad_path = os.path.join(os.path.dirname(__file__), 'camerad_migrated.py')
camerad_spec = importlib.util.spec_from_file_location("camerad_migrated", camerad_path)
camerad_module = importlib.util.module_from_spec(camerad_spec)
camerad_spec.loader.exec_module(camerad_module)

# Extract classes
RK3588CameradMigrated = camerad_module.RK3588CameradMigrated
CameraState = camerad_module.CameraState
CameraType = camerad_module.CameraType
VisionStreamType = camerad_module.VisionStreamType


def test_camera_state_creation():
    """Test camera state creation with unified HAL."""
    print("🧪 Testing camera state creation...")
    
    # Create a test camera configuration
    test_config = CameraType(
        msg_name="testCameraState",
        stream_type=VisionStreamType.VISION_STREAM_ROAD,
        device_path="/dev/video99",  # Non-existent for testing
        cam_id="test_camera"
    )
    
    # Create camera state (this will test the initialization logic)
    health_param = "test_camera_healthy"
    state = CameraState(
        config=test_config,
        health_param=health_param,
        camera=None,
        generator=None,
        frame_id=0,
        buffers_created=False,
        restart_time=0.0,
        healthy=False,
        auto_exposure=None
    )
    
    print(f"✅ Camera state created successfully")
    print(f"   Config: {state.config.cam_id} on {state.config.device_path}")
    print(f"   Health param: {state.health_param}")
    print(f"   Initial state: healthy={state.healthy}, frame_id={state.frame_id}")
    
    assert state.config.cam_id == "test_camera"
    assert state.config.device_path == "/dev/video99"
    assert state.health_param == "test_camera_healthy"
    assert state.healthy is False  # Should start unhealthy
    assert state.frame_id == 0
    
    print("✅ Camera state creation test passed")
    return True


def test_camerad_initialization():
    """Test camerad daemon initialization."""
    print("\n🧪 Testing camerad daemon initialization...")
    
    try:
        # Create the daemon (this will test imports and initialization)
        daemon = RK3588CameradMigrated()
        print("✅ Camerad daemon created successfully")
        
        # Check that camera states were created
        if hasattr(daemon, 'camera_states'):
            print(f"   Camera states created: {len(daemon.camera_states)}")
            for i, state in enumerate(daemon.camera_states):
                print(f"   Camera {i}: {state.config.cam_id} on {state.config.device_path}")
        
        # Check that other attributes exist
        if hasattr(daemon, 'params'):
            print("✅ Params object available")
        if hasattr(daemon, 'pm'):
            print("✅ PubMaster available")
        if hasattr(daemon, 'vipc_server'):
            print("✅ VisionIPC server available")
        if hasattr(daemon, '_stop_event'):
            print("✅ Stop event available")
        
        print("✅ Camerad daemon initialization test passed")
        return True
        
    except Exception as e:
        print(f"❌ Camerad daemon initialization failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_camera_configurations():
    """Test that camera configurations are loaded correctly."""
    print("\n🧪 Testing camera configurations...")
    
    # Import the camera configurations
    configs = camerad_module.RK3588_CAMERAS
    
    print(f"✅ Found {len(configs)} camera configurations")
    
    for i, config in enumerate(configs):
        print(f"   Camera {i}:")
        print(f"     ID: {config.cam_id}")
        print(f"     Device: {config.device_path}")
        print(f"     Stream: {config.stream_type}")
        print(f"     Message: {config.msg_name}")
        
        # Validate the configuration
        assert config.cam_id in ["road_camera", "wide_camera"]
        assert "/dev/video" in config.device_path
        assert "CameraState" in config.msg_name
    
    print("✅ Camera configurations test passed")
    return True


def test_unified_hal_integration():
    """Test that unified HAL components are properly integrated."""
    print("\n🧪 Testing unified HAL integration...")
    
    # Test that we can import the unified HAL components
    try:
        # Import camera HAL components
        camera_hal_path = os.path.join(os.path.dirname(__file__), '..', '..', 'common', 'hardware', 'rk3588', 'camera', '__init__.py')
        
        # Read the exports to verify they're available
        with open(camera_hal_path, 'r') as f:
            content = f.read()
        
        expected_exports = [
            'OX03C10Camera',
            'CSICameraConfig', 
            'V4L2PixelFormat',
            'AutoExposure',
            'ExposureController'
        ]
        
        missing_exports = []
        for export in expected_exports:
            if export not in content:
                missing_exports.append(export)
        
        if missing_exports:
            print(f"❌ Missing exports: {missing_exports}")
            return False
        
        print(f"✅ All expected exports found: {expected_exports}")
        
        # Test that the daemon uses the new camera types
        if hasattr(camerad_module, 'OX03C10Camera'):
            print("✅ OX03C10Camera class available")
        else:
            print("❌ OX03C10Camera class not found")
            return False
            
        if hasattr(camerad_module, 'CSICameraConfig'):
            print("✅ CSICameraConfig class available")
        else:
            print("❌ CSICameraConfig class not found")
            return False
        
        print("✅ Unified HAL integration test passed")
        return True
        
    except Exception as e:
        print(f"❌ Unified HAL integration test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_exposure_control_integration():
    """Test that exposure control is properly integrated."""
    print("\n🧪 Testing exposure control integration...")
    
    # Create a test camera state
    test_config = CameraType(
        msg_name="testCameraState",
        stream_type=VisionStreamType.VISION_STREAM_ROAD,
        device_path="/dev/video99",
        cam_id="test_camera"
    )
    
    state = CameraState(
        config=test_config,
        health_param="test_camera_healthy",
        camera=None,
        generator=None,
        frame_id=0,
        buffers_created=False,
        restart_time=0.0,
        healthy=False,
        auto_exposure=None
    )
    
    # Test that auto_exposure can be set
    try:
        # Import exposure module
        exposure_path = os.path.join(os.path.dirname(__file__), '..', '..', 'common', 'hardware', 'rk3588', 'camera', 'exposure.py')
        exposure_spec = importlib.util.spec_from_file_location("exposure", exposure_path)
        exposure_module = importlib.util.module_from_spec(exposure_spec)
        exposure_spec.loader.exec_module(exposure_module)
        
        # Create auto exposure controller
        auto_exposure = exposure_module.AutoExposure("/dev/video99")
        state.auto_exposure = auto_exposure
        
        print("✅ Auto exposure controller created and assigned")
        print(f"   Auto exposure type: {type(state.auto_exposure).__name__}")
        
        print("✅ Exposure control integration test passed")
        return True
        
    except Exception as e:
        print(f"❌ Exposure control integration test failed: {e}")
        return False


def main():
    """Run all camerad migration tests."""
    
    print("🚀 Testing Migrated camerad with Unified Camera HAL")
    print("=" * 60)
    
    tests = [
        test_camera_state_creation,
        test_camerad_initialization,
        test_camera_configurations,
        test_unified_hal_integration,
        test_exposure_control_integration,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            if test():
                passed += 1
            else:
                failed += 1
                print(f"❌ Test {test.__name__} failed")
        except Exception as e:
            failed += 1
            print(f"❌ Test {test.__name__} failed with exception: {e}")
            import traceback
            traceback.print_exc()
    
    print("\n" + "=" * 60)
    print(f"Tests completed: {passed} passed, {failed} failed")
    
    if failed == 0:
        print("🎉 All camerad migration tests passed!")
        print("\n📊 Migration Summary:")
        print("- ✅ Camera state creation working")
        print("- ✅ Camerad daemon initialization successful")
        print("- ✅ Camera configurations loaded correctly")
        print("- ✅ Unified HAL properly integrated")
        print("- ✅ Exposure control integrated")
        print("\n🔄 Next Steps:")
        print("- Test with actual OX03C10 hardware")
        print("- Validate zero-copy DMA-BUF functionality")
        print("- Test 20fps frame rate maintenance")
        print("- Validate hardware-specific optimizations")
        print("- Compare performance with original implementation")
        
        return True
    else:
        print("❌ Some tests failed. Please check the implementation.")
        return False


if __name__ == '__main__':
    success = main()
    exit(0 if success else 1)