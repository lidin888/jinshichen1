#!/usr/bin/env python3
"""Test for balanced EOP LQR Controller enhancements"""

import numpy as np
from cereal import car
from selfdrive.controls.lib.eop_lqr_controller import EOPLQRController


def test_balanced_enhancements():
    """Test the balanced enhancements to EOP LQR Controller"""
    
    print("🧪 Testing EOP LQR Controller Balanced Enhancements")
    print("=" * 60)
    
    # Create test controller
    CP = car.CarParams()
    CP.carFingerprint = "toyota_rav4"
    controller = EOPLQRController(CP, None)
    controller.enabled = True
    
    # Test 1: Enhanced Vehicle Detection
    print("\n1. Testing Enhanced Vehicle Detection")
    vehicles = [
        ("toyota_rav4", "Toyota RAV4", -0.9),
        ("honda_civic", "Honda Civic", -0.85),
        ("chevy_volt", "Chevy Volt", -0.75),
        ("ford_focus", "Ford Focus", -0.8),
        ("hyundai_elantra", "Hyundai Elantra", -0.7),
        ("generic_car", "Generic Vehicle", -0.8)
    ]
    
    for fingerprint, name, expected_ky in vehicles:
        controller.CP.carFingerprint = fingerprint
        controller.gains = controller.get_vehicle_gains(fingerprint)
        print(f"  {name}: ky={controller.gains['ky']} (expected {expected_ky})")
        assert abs(controller.gains['ky'] - expected_ky) < 0.01, f"{name} gains incorrect"
    print("  ✅ Enhanced vehicle detection working")
    
    # Test 2: Performance Metrics
    print("\n2. Testing Performance Metrics")
    
    # Simulate some performance data
    controller.lateral_error = 0.1
    controller.heading_error = 0.05
    controller.integral_error = 0.2
    controller.control_history = [0.1, 0.2, 0.15, 0.18, 0.12, 0.16, 0.14, 0.17, 0.13, 0.15]
    controller.saturation_history = [False, False, True, False, False, False, True, False, False, False]
    
    # Update performance metrics
    controller.update_performance_metrics()
    controller.update_safety_monitoring()
    
    # Check performance metrics
    if hasattr(controller, 'performance_metrics'):
        print(f"  Performance metrics: {controller.performance_metrics}")
        assert 'lateral_error_rms' in controller.performance_metrics
        assert 'control_variance' in controller.performance_metrics
        assert 'saturation_rate' in controller.performance_metrics
        print("  ✅ Performance metrics working")
    
    # Check safety monitoring
    health_status = controller.health_check()
    print(f"  Health status: {health_status}")
    assert health_status in ["excellent", "good", "fair", "poor"]
    print("  ✅ Health monitoring working")
    
    print("\n🎉 All balanced enhancement tests passed!")
    print("The EOP LQR Controller balanced enhancements are working correctly.")

if __name__ == '__main__':
    test_balanced_enhancements()