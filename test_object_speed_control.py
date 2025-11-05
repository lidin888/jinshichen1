#!/usr/bin/env python3
"""
Test script for object-based speed control integration

Tests the new _apply_object_based_speed_adjustment method in longitudinal_planner
"""

import sys
import numpy as np
from cereal import log
from openpilot.selfdrive.controls.lib.longitudinal_planner import LongitudinalPlanner


def create_mock_tracked_object(d_rel, y_rel, threat_level, ttc):
    """Create a mock tracked object for testing"""
    obj = log.TrackedObject.new_message()
    obj.dRel = d_rel
    obj.yRel = y_rel
    obj.vRel = -5.0  # Approaching at 5 m/s
    obj.timeToCollision = ttc
    obj.collisionThreatLevel = threat_level
    return obj


def create_mock_sm(tracked_objects=None, v_ego=15.0):
    """Create a mock state manager for testing"""
    class MockSM:
        def __init__(self, tracked_objects, v_ego):
            self.updated = {'trackedObjects': tracked_objects is not None}
            self._tracked_objects = tracked_objects
            self._v_ego = v_ego
            
        def __getitem__(self, key):
            if key == 'trackedObjects':
                return self._tracked_objects
            elif key == 'carState':
                class MockCarState:
                    vEgo = self._v_ego
                return MockCarState()
            raise KeyError(key)
    
    return MockSM(tracked_objects, v_ego)


def test_object_speed_control():
    """Test various object-based speed control scenarios"""
    print("Testing object-based speed control integration...")
    
    # Create a longitudinal planner instance
    planner = LongitudinalPlanner()
    
    test_cases = [
        # (description, tracked_objects, v_ego, expected_behavior)
        ("No objects", None, 15.0, "No speed reduction"),
        ("Safe object ahead", [create_mock_tracked_object(50, 0, 0, 10.0)], 15.0, "No speed reduction"),
        ("Warning threat close", [create_mock_tracked_object(30, 0, 1, 4.0)], 15.0, "Moderate speed reduction"),
        ("Critical threat close", [create_mock_tracked_object(20, 0, 2, 3.0)], 15.0, "Significant speed reduction"),
        ("Critical threat very close", [create_mock_tracked_object(10, 0, 2, 1.5)], 15.0, "Major speed reduction"),
        ("Object in adjacent lane", [create_mock_tracked_object(30, 3.0, 1, 4.0)], 15.0, "No speed reduction"),
        ("Multiple objects", [
            create_mock_tracked_object(50, 0, 0, 8.0),
            create_mock_tracked_object(25, 0, 1, 3.5),
            create_mock_tracked_object(15, 0, 2, 2.0)
        ], 15.0, "Reduction based on most critical"),
    ]
    
    for description, tracked_objects, v_ego, expected in test_cases:
        print(f"\nTest: {description}")
        print(f"  Initial speed: {v_ego} m/s")
        
        # Create trackedObjects message
        if tracked_objects:
            tracked_msg = log.TrackedObjects.new_message()
            tracked_msg.objects = tracked_objects
        else:
            tracked_msg = None
        
        # Create mock state manager
        sm = create_mock_sm(tracked_msg, v_ego)
        
        # Test the speed adjustment
        speed_limit = planner._apply_object_based_speed_adjustment(sm)
        
        if speed_limit is None:
            print(f"  Result: No speed reduction (None returned)")
            print(f"  Expected: {expected}")
        else:
            reduction_percent = (1 - speed_limit / v_ego) * 100
            print(f"  Result: Speed limit {speed_limit:.1f} m/s ({reduction_percent:.0f}% reduction)")
            print(f"  Expected: {expected}")
        
        print(f"  ✓ Test completed")


if __name__ == "__main__":
    try:
        test_object_speed_control()
        print("\n✅ All tests completed successfully!")
    except Exception as e:
        print(f"\n❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)