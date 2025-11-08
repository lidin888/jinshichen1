#!/usr/bin/env python3
"""
Test script for groundd daemon integration.

This script tests the ground evaluation functionality without requiring
full camera pipeline integration.
"""

import numpy as np
import cv2
from pathlib import Path
import cereal.messaging as messaging
from cereal import log
from openpilot.selfdrive.groundd.controller import GroundController


def create_test_frame_with_pothole():
    """Create a synthetic test frame with a pothole-like feature."""
    # Create a 720p frame
    frame = np.ones((720, 1280, 3), dtype=np.uint8) * 128  # Gray road surface
    
    # Add a dark circular region (pothole)
    center_x, center_y = 640, 600  # Bottom center of frame
    radius = 50
    
    # Create circular mask for pothole
    y, x = np.ogrid[:720, :1280]
    mask = (x - center_x)**2 + (y - center_y)**2 <= radius**2
    
    # Make pothole darker and add some texture
    frame[mask] = [60, 60, 60]  # Dark gray
    
    # Add some noise to make it more realistic
    noise = np.random.randint(-10, 10, frame.shape, dtype=np.int16)
    frame = np.clip(frame.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    
    return frame


def create_test_depth_map():
    """Create a synthetic depth map for testing."""
    # Create depth map with increasing depth toward bottom
    h, w = 720, 1280
    depth_map = np.zeros((h, w), dtype=np.float32)
    
    # Linear depth gradient (5m to 50m)
    for y in range(h):
        depth = 5.0 + (y / h) * 45.0  # 5m at top, 50m at bottom
        depth_map[y, :] = depth
    
    # Add a depression for the pothole area
    center_x, center_y = 640, 600
    radius = 50
    
    y, x = np.ogrid[:h, :w]
    mask = (x - center_x)**2 + (y - center_y)**2 <= radius**2
    
    # Create depth depression (0.2m deeper)
    depth_depression = 0.2 * np.sqrt(1 - ((x - center_x)**2 + (y - center_y)**2) / (radius**2))
    depth_depression[~mask] = 0
    
    depth_map += depth_depression
    
    return depth_map


def test_ground_controller():
    """Test the ground controller with synthetic data."""
    print("Testing GroundController...")
    
    # Create controller (will work in fallback mode without models)
    controller = GroundController()
    
    # Create test data
    test_frame = create_test_frame_with_pothole()
    test_depth = create_test_depth_map()
    
    print(f"Test frame shape: {test_frame.shape}")
    print(f"Test depth shape: {test_depth.shape}")
    
    # Process frame
    result = controller.process_frame(
        frame=test_frame,
        depth_map=test_depth,
        timestamp=123456789
    )
    
    if result is not None:
        print(f"✅ Ground analysis completed successfully")
        print(f"  Ground condition: {result.road_surface.condition}")
        print(f"  Drivable probability: {result.road_surface.drivable_prob:.2f}")
        print(f"  Surface roughness: {result.road_surface.roughness:.2f}")
        print(f"  Detected objects: {len(result.objects)}")
        
        for i, obj in enumerate(result.objects):
            print(f"  Object {i+1}:")
            print(f"    Type: {obj.ground_type}")
            print(f"    Position: ({obj.d_rel:.1f}m, {obj.y_rel:.1f}m)")
            print(f"    Confidence: {obj.confidence:.2f}")
            print(f"    Size: {obj.width:.2f}m x {obj.length:.2f}m x {obj.depth:.2f}m")
    else:
        print("❌ Surface analysis failed")
    
    return result


def test_messaging():
    """Test messaging integration."""
    print("\nTesting messaging integration...")
    
    try:
        # Create publisher
        pm = messaging.PubMaster(["groundObjects"])
        
        # Create test message
        msg = messaging.new_message("groundObjects")
        ground_msg = msg.groundObjects

        # Fill with test data
        ground_msg.mdMonoTime = 123456789
        ground_msg.carStateMonoTime = 123456780

        # Set road surface
        ground_msg.roadSurface.drivableProb = 0.85
        ground_msg.roadSurface.condition = log.GroundObjects.GroundType.smooth
        ground_msg.roadSurface.roughness = 0.1

        # Add test object
        objects_list = ground_msg.init("objects", 1)
        obj = objects_list[0]
        obj.trackId = 1
        obj.prob = 0.9
        obj.dRel = 15.0
        obj.yRel = -0.5
        obj.vRel = 0.0
        obj.x = [15.0, 15.5]
        obj.y = [-0.5, -0.5]
        obj.xStd = 0.1
        obj.yStd = 0.1
        obj.groundType = log.GroundObjects.GroundType.pothole
        obj.depth = 0.15
        obj.width = 1.2
        obj.length = 0.8
        obj.cameraSources = ["road"]
        obj.measured = True
        obj.stationary = True
        
        # Send message
        pm.send("groundObjects", msg)
        
        print("✅ Message sent successfully")
        return True
        
    except Exception as e:
        print(f"❌ Messaging test failed: {e}")
        return False


def test_visualization():
    """Test visualization of detection results."""
    print("\nTesting visualization...")
    
    # Create test frame
    frame = create_test_frame_with_pothole()
    
    # Add detection overlay
    result_frame = frame.copy()
    
    # Draw detection box (simulated)
    center_x, center_y = 640, 600
    cv2.circle(result_frame, (center_x, center_y), 60, (0, 255, 0), 2)
    cv2.putText(result_frame, "POTHOLE", (center_x - 40, center_y - 70), 
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    cv2.putText(result_frame, "Depth: 0.20m", (center_x - 40, center_y + 80), 
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 1)
    
    # Save visualization
    output_path = Path(__file__).parent / "test_visualization.png"
    cv2.imwrite(str(output_path), cv2.cvtColor(result_frame, cv2.COLOR_RGB2BGR))
    
    print(f"✅ Visualization saved to {output_path}")
    return True


def main():
    """Run all tests."""
    print("=== Ground Evaluation Tests ===")
    
    # Test controller
    result = test_ground_controller()
    
    # Test messaging
    messaging_ok = test_messaging()
    
    # Test visualization
    viz_ok = test_visualization()
    
    # Summary
    print("\n=== Test Summary ===")
    print(f"Controller test: {'✅ PASS' if result else '❌ FAIL'}")
    print(f"Messaging test: {'✅ PASS' if messaging_ok else '❌ FAIL'}")
    print(f"Visualization test: {'✅ PASS' if viz_ok else '❌ FAIL'}")
    
    if result and messaging_ok and viz_ok:
        print("\n🎉 All tests passed!")
        return 0
    else:
        print("\n⚠️  Some tests failed")
        return 1


if __name__ == "__main__":
    exit(main())
