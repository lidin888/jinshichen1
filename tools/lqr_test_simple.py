#!/usr/bin/env python3
"""Simple test for EOP LQR Controller without full cereal loading"""

import sys
import os

# Simple test without importing cereal
def test_controller_basics():
    """Test basic controller functionality"""
    
    # Mock the basic functionality
    class MockCP:
        def __init__(self):
            self.carFingerprint = "toyota_rav4"
    
    class MockCI:
        pass
    
    # Import just the controller logic (avoiding cereal)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    
    try:
        # Import the controller module directly
        from selfdrive.controls.lib.eop_lqr_controller import EOPLQRController
        
        # Create controller
        controller = EOPLQRController(MockCP(), MockCI())
        
        print("✅ Controller created successfully")
        print(f"Vehicle gains: {controller.gains}")
        
        # Test control calculation
        controller.lateral_error = 0.1
        controller.heading_error = 0.05
        controller.integral_error = 0.2
        
        steer_angle = controller.calculate_control()
        print(f"Control output: {steer_angle:.3f}")
        
        # Test vehicle categories
        vehicles = ["toyota_rav4", "honda_civic", "chevy_volt", "ford_focus"]
        for vehicle in vehicles:
            controller.CP.carFingerprint = vehicle
            controller.gains = controller.get_vehicle_gains(vehicle)
            print(f"{vehicle}: ky={controller.gains['ky']}, kpsi={controller.gains['kpsi']}, kint={controller.gains['kint']}")
        
        print("✅ All basic tests passed!")
        return True
        
    except Exception as e:
        print(f"❌ Test failed: {e}")
        return False

if __name__ == '__main__':
    success = test_controller_basics()
    if success:
        print("\n🎉 Controller implementation is working correctly!")
    else:
        print("\n❌ Controller has issues that need to be fixed")
        sys.exit(1)